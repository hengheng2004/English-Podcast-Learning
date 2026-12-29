import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  AlertTriangle,
  ArrowLeft,
  BookOpenText,
  ChevronDown,
  Download,
  FileText,
  Loader2,
  Package,
  Pencil,
  RefreshCw,
  Scissors,
  Trash2,
} from 'lucide-react'
import {
  addFavorite,
  deleteEpisode,
  deleteNoteItem,
  exportUrl,
  getEpisode,
  getNotes,
  getTranscript,
  listFavorites,
  patchEpisode,
  regenerateNote,
  removeFavorite,
  resegmentEpisode,
  retryEpisode,
} from '@/lib/api'
import { cn, formatTime, safeStorageGet, safeStorageSet } from '@/lib/utils'
import { player } from '@/lib/player'
import {
  MODULE_KEYS,
  MODULE_TITLES,
  PHASE_LABELS,
  type Episode,
  type NoteModuleKey,
} from '@/types'
import { Button, buttonVariants } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Segmented } from '@/components/ui/segmented'
import { useEpisodeEvents } from '@/hooks/useEpisodeEvents'
import { PlayerPanel } from '@/features/player/PlayerPanel'
import { MiniPlayer } from '@/features/player/MiniPlayer'
import { usePlayerLoop } from '@/features/player/usePlayerLoop'
import { usePlayerStore } from '@/features/player/playerStore'
import {
  nextCue,
  replayCurrentCue,
  seekBy,
  seekToCueIndex,
  setSelectionMode,
  stepRate,
  toggleLoopCue,
  togglePlay,
  toggleShadowing,
  prevCue,
} from '@/features/player/playerActions'
import { NotesPane } from '@/features/notes/NotesPane'
import { findCueIndexAt } from '@/lib/lyrics'
import type { AnyItem } from '@/features/notes/ItemCards'

function StatusBadge({ episode }: { episode: Episode }) {
  switch (episode.status) {
    case 'queued':
      return <Badge variant="neutral">排队中</Badge>
    case 'processing':
      return (
        <Badge variant="accent">
          <Loader2 className="size-3 animate-spin" />
          {PHASE_LABELS[episode.phase || ''] || '处理中'} {Math.round((episode.progress || 0) * 100)}%
        </Badge>
      )
    case 'ready':
      return <Badge variant="moss">已完成</Badge>
    case 'partial':
      return <Badge variant="amber">部分完成</Badge>
    case 'failed':
      return <Badge variant="danger">处理失败</Badge>
    default:
      return <Badge variant="neutral">{episode.status}</Badge>
  }
}

function EpisodeSkeleton() {
  return (
    <div className="min-h-screen">
      <div className="h-[60px] border-b border-line/70" />
      <div className="mx-auto grid max-w-[1680px] gap-5 px-4 pt-5 lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)] lg:px-6">
        <div className="h-[70vh] animate-pulse rounded-[28px] bg-ink/[0.08]" />
        <div className="space-y-4">
          <div className="shimmer h-24 rounded-3xl" />
          <div className="shimmer h-5 w-40 rounded-full" />
          <div className="shimmer h-28 rounded-2xl" />
          <div className="shimmer h-28 rounded-2xl" />
        </div>
      </div>
    </div>
  )
}

function doneCountFor(module: NoteModuleKey, status: string, item: AnyItem): { front: string; back: string } {
  if (module === 'vocabulary') {
    const v = item as any
    return { front: v.word, back: `${v.phonetic ? v.phonetic + ' ' : ''}${v.meaning_zh}` }
  }
  if (module === 'phrases') {
    const p = item as any
    return { front: p.phrase, back: p.meaning_zh }
  }
  if (module === 'expressions') {
    const e = item as any
    return { front: e.expression, back: e.meaning_zh }
  }
  if (module === 'hard_sentences') {
    const h = item as any
    return { front: h.quote, back: h.translation_zh || h.breakdown_zh || '' }
  }
  if (module === 'culture') {
    const c = item as any
    return { front: c.title, back: c.background_zh || c.background_en || '' }
  }
  if (module === 'practice') {
    const p = item as any
    return { front: p.question_en, back: p.sample_answer_en || '' }
  }
  return { front: '', back: '' }
}

export default function EpisodePage() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()

  const [sseKey, setSseKey] = useState(0)
  const [mobileTab, setMobileTab] = useState<'lyrics' | 'notes'>('lyrics')
  const [renameOpen, setRenameOpen] = useState(false)
  const [renameValue, setRenameValue] = useState('')
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [resegmentOpen, setResegmentOpen] = useState(false)
  const [localRegenerating, setLocalRegenerating] = useState<Set<NoteModuleKey>>(new Set())
  const regenStartedAtRef = useRef(0)
  const resumedRef = useRef<string | null>(null)
  const prevCueCountRef = useRef(0)

  /* ------------------------------ queries ------------------------------ */
  const episodeQuery = useQuery({
    queryKey: ['episode', id],
    queryFn: () => getEpisode(id),
    enabled: !!id,
    retry: 1,
    refetchInterval: (query) => {
      const e = query.state.data
      if (!e) return false
      if (e.status === 'queued' || e.status === 'processing') return 4000
      if ((e.active_jobs || []).length > 0) return 2500
      return false
    },
  })
  const episode = episodeQuery.data

  const notesQuery = useQuery({
    queryKey: ['notes', id],
    queryFn: () => getNotes(id),
    enabled: !!id && !!episode,
    refetchInterval: (query) => {
      const mods = query.state.data?.modules || []
      if (mods.some((m) => m.status === 'generating')) return 3000
      return false
    },
  })

  const transcriptQuery = useQuery({
    queryKey: ['transcript', id],
    queryFn: () => getTranscript(id),
    enabled: !!id && !!episode?.has_transcript,
    retry: false,
    staleTime: 5 * 60 * 1000,
  })

  const favoritesQuery = useQuery({
    queryKey: ['favorites'],
    queryFn: () => listFavorites(),
    staleTime: 15_000,
  })

  useEpisodeEvents(id, sseKey)
  usePlayerLoop(Boolean(episode))

  const cues = transcriptQuery.data?.cues ?? []
  const modules = notesQuery.data?.modules ?? []
  const fallbackDuration = episode?.duration_ms || 0

  /* -------------------------- player store sync ------------------------- */
  useEffect(() => {
    if (!episode) return
    const store = usePlayerStore.getState()
    if (store.episodeId !== episode.id) {
      store.initEpisode(episode.id, cues, fallbackDuration)
      player.setRate(store.rate)
    } else {
      if (cues.length && store.cues !== cues) store.setCues(cues, fallbackDuration)
      else if (fallbackDuration && !store.durationMs) store.setDuration(fallbackDuration)
    }
  }, [episode, cues, fallbackDuration])

  // Reset the audio element when leaving the page.
  useEffect(() => {
    return () => {
      player.load(null)
      usePlayerStore.setState({
        episodeId: null,
        cues: [],
        durationMs: 0,
        isPlaying: false,
        activeCueIndex: -1,
        flashCueIndex: null,
        loopCue: false,
        loopRemaining: null,
        abLoop: null,
        shadowing: false,
        shadowPlaysDone: 0,
        shadowWait: null,
        playbackError: null,
        selectionMode: false,
      })
      window.getSelection()?.removeAllRanges()
    }
  }, [id])

  // Mobile: jump to notes while processing, flip to lyrics when captions arrive.
  useEffect(() => {
    const processing = episode?.status === 'queued' || episode?.status === 'processing'
    if (cues.length === 0 && processing) setMobileTab('notes')
    if (cues.length > 0 && prevCueCountRef.current === 0 && !episode?.has_transcript) return
    if (cues.length > 0 && prevCueCountRef.current === 0) setMobileTab('lyrics')
    prevCueCountRef.current = cues.length
  }, [cues.length, episode?.status, episode?.has_transcript])

  /* --------------------------- resume position -------------------------- */
  useEffect(() => {
    if (!episode || !cues.length) return
    if (resumedRef.current === episode.id) return
    resumedRef.current = episode.id

    const cueParam = searchParams.get('cue')
    if (cueParam) {
      const index = cues.findIndex((cue) => cue.id === cueParam)
      if (index >= 0) {
        seekToCueIndex(index, { flash: true })
        const next = new URLSearchParams(searchParams)
        next.delete('cue')
        setSearchParams(next, { replace: true })
        return
      }
    }
    const localRaw = safeStorageGet(`podcast-study:progress:${episode.id}`)
    const localMs = localRaw ? Number(localRaw) : NaN
    const resumeMs = Math.max(Number.isFinite(localMs) ? localMs : 0, episode.last_played_ms || 0)
    const duration = episode.duration_ms || player.durationMs
    if (resumeMs > 1500 && (!duration || resumeMs < duration - 1500)) {
      const index = findCueIndexAt(cues, resumeMs)
      seekToCueIndex(index)
    }
  }, [episode, cues, searchParams, setSearchParams])

  /* --------------------------- progress saving -------------------------- */
  useEffect(() => {
    if (!episode || !cues.length) return
    const epId = episode.id
    const key = `podcast-study:progress:${epId}`
    let lastServer = 0
    let wasPaused = player.isPaused

    const writeLocal = () => {
      const ms = Math.round(player.currentMs)
      if (ms > 0) safeStorageSet(key, String(ms))
      return ms
    }
    const save = (force = false) => {
      const ms = writeLocal()
      if (ms <= 0) return
      const now = Date.now()
      if (!force && now - lastServer < 4500) return
      lastServer = now
      void patchEpisode(epId, { last_played_ms: ms }, { keepalive: true }).catch(() => {})
    }

    const localTimer = window.setInterval(writeLocal, 1000)
    const off = player.on(() => {
      const paused = player.isPaused
      if (paused && !wasPaused) save(false)
      wasPaused = paused
    })
    const serverTimer = window.setInterval(() => {
      if (!player.isPaused) save(true)
    }, 5000)
    const onHide = () => {
      if (document.visibilityState === 'hidden') save(true)
    }
    const onPageHide = () => save(true)
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('pagehide', onPageHide)

    return () => {
      window.clearInterval(localTimer)
      window.clearInterval(serverTimer)
      off()
      document.removeEventListener('visibilitychange', onHide)
      window.removeEventListener('pagehide', onPageHide)
      save(true)
    }
  }, [episode?.id, cues.length])

  /* ---------------------------- keyboard keys --------------------------- */
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return
      const target = event.target as HTMLElement | null
      if (target) {
        const tag = target.tagName
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) return
      }
      if (document.querySelector('[role="dialog"]')) return
      if (event.key === 'Escape' && usePlayerStore.getState().selectionMode) {
        event.preventDefault()
        setSelectionMode(false)
        return
      }
      if (!usePlayerStore.getState().cues.length) return
      const key = event.key
      if (key === ' ' || key === 'Spacebar') {
        event.preventDefault()
        togglePlay()
      } else if (key === 'ArrowLeft') {
        event.preventDefault()
        seekBy(-5000)
      } else if (key === 'ArrowRight') {
        event.preventDefault()
        seekBy(5000)
      } else if (key === 'ArrowUp') {
        event.preventDefault()
        prevCue()
      } else if (key === 'ArrowDown') {
        event.preventDefault()
        nextCue()
      } else if (key === 'r' || key === 'R') {
        event.preventDefault()
        replayCurrentCue()
      } else if (key === 'l' || key === 'L') {
        event.preventDefault()
        toggleLoopCue()
      } else if (key === 's' || key === 'S') {
        event.preventDefault()
        toggleShadowing()
      } else if (key === '[') {
        event.preventDefault()
        stepRate(-1)
      } else if (key === ']') {
        event.preventDefault()
        stepRate(1)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Clear local regenerating markers once jobs finished and notes refreshed.
  useEffect(() => {
    if (!localRegenerating.size || !episode) return
    const generating = modules.some((m) => m.status === 'generating')
    const active = (episode.active_jobs || []).length > 0
    if (!generating && !active && Date.now() - regenStartedAtRef.current > 900) {
      setLocalRegenerating(new Set())
    }
  }, [localRegenerating, modules, episode])

  /* ------------------------------ favorites ----------------------------- */
  const favoriteKeys = useMemo(() => {
    const set = new Set<string>()
    for (const fav of favoritesQuery.data?.items || []) {
      if (fav.episode_id === id) set.add(`${fav.module}:${fav.item_id}`)
    }
    return set
  }, [favoritesQuery.data, id])

  const favoriteMutation = useMutation({
    mutationFn: async (vars: {
      module: string
      itemId: string
      add: boolean
      body?: { front: string; back: string; anchor_ms?: number | null; cue_id?: string | null }
    }) => {
      if (vars.add) {
        return addFavorite(id, {
          module: vars.module,
          item_id: vars.itemId,
          front: vars.body?.front || '—',
          back: vars.body?.back || '',
          anchor_ms: vars.body?.anchor_ms ?? null,
          cue_id: vars.body?.cue_id ?? null,
        })
      }
      return removeFavorite(id, vars.module, vars.itemId)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
    },
    onError: (error: Error) => toast.error(error.message || '收藏操作失败'),
  })

  const handleToggleFavorite = (module: NoteModuleKey, item: AnyItem) => {
    const active = favoriteKeys.has(`${module}:${item.id}`)
    const { front, back } = doneCountFor(module, '', item)
    favoriteMutation.mutate({
      module,
      itemId: item.id,
      add: !active,
      body: { front, back, anchor_ms: item.start_ms, cue_id: item.cue_id },
    })
  }

  const deleteItemMutation = useMutation({
    mutationFn: (vars: { module: NoteModuleKey; itemId: string }) =>
      deleteNoteItem(id, vars.module, vars.itemId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notes', id] })
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
      toast.success('已删除条目')
    },
    onError: (error: Error) => {
      toast.error(error.message || '删除条目失败')
      queryClient.invalidateQueries({ queryKey: ['notes', id] })
    },
  })

  const handleDeleteItem = (module: NoteModuleKey, item: AnyItem) => {
    deleteItemMutation.mutate({ module, itemId: item.id })
  }

  const activeCueIndex = usePlayerStore((s) => s.activeCueIndex)
  const activeCue = cues[Math.max(0, Math.min(activeCueIndex, cues.length - 1))]
  const favoriteCue = activeCue ? favoriteKeys.has(`cue:${activeCue.id}`) : false
  const handleToggleFavoriteCue = () => {
    if (!activeCue) return
    favoriteMutation.mutate({
      module: 'cue',
      itemId: activeCue.id,
      add: !favoriteCue,
      body: {
        front: activeCue.text,
        back: `第 ${activeCue.index} 句 · ${formatTime(activeCue.start_ms)}`,
        anchor_ms: activeCue.start_ms,
        cue_id: activeCue.id,
      },
    })
  }

  /* ----------------------------- mutations ------------------------------ */
  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['episode', id] })
    queryClient.invalidateQueries({ queryKey: ['notes', id] })
    queryClient.invalidateQueries({ queryKey: ['transcript', id] })
    queryClient.invalidateQueries({ queryKey: ['episodes'] })
  }

  const renameMutation = useMutation({
    mutationFn: (title: string) => patchEpisode(id, { title }),
    onSuccess: (updated) => {
      queryClient.setQueryData(['episode', id], updated)
      queryClient.invalidateQueries({ queryKey: ['episodes'] })
      setRenameOpen(false)
      toast.success('标题已更新')
    },
    onError: (error: Error) => toast.error(error.message),
  })

  const deleteMutation = useMutation({
    mutationFn: () => deleteEpisode(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['episodes'] })
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
      toast.success('已删除该剧集')
      navigate('/')
    },
    onError: (error: Error) => toast.error(error.message),
  })

  const retryMutation = useMutation({
    mutationFn: () => retryEpisode(id),
    onSuccess: () => {
      invalidateAll()
      setSseKey((k) => k + 1)
      toast.success('已重新加入处理队列')
    },
    onError: (error: Error) => {
      toast.error(error.message)
      queryClient.invalidateQueries({ queryKey: ['episode', id] })
    },
  })

  const regenerateMutation = useMutation({
    mutationFn: (module: NoteModuleKey) => regenerateNote(id, module),    onSuccess: (_data, module) => {
      regenStartedAtRef.current = Date.now()
      setLocalRegenerating((prev) => new Set(prev).add(module))
      queryClient.invalidateQueries({ queryKey: ['notes', id] })
      queryClient.invalidateQueries({ queryKey: ['episode', id] })
      setSseKey((k) => k + 1)
      toast.success(`已开始重新生成：${MODULE_TITLES[module]}`)
    },
    onError: (error: Error, module) => {
      setLocalRegenerating((prev) => {
        const next = new Set(prev)
        next.delete(module)
        return next
      })
      toast.error(error.message)
      queryClient.invalidateQueries({ queryKey: ['episode', id] })
    },
  })

  const regenerating = useMemo(() => {
    const set = new Set<NoteModuleKey>(localRegenerating)
    for (const m of modules) if (m.status === 'generating') set.add(m.module)
    return set
  }, [localRegenerating, modules])

  const resegmentMutation = useMutation({
    mutationFn: () => resegmentEpisode(id),
    onSuccess: (result) => {
      setResegmentOpen(false)
      invalidateAll()
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
      const parts = [`已重新切句（${result.version}）：${result.cues_before} → ${result.cues_after} 句`]
      if (result.notes_updated) {
        parts.push(`重映射 ${result.items_remapped} 条笔记原文锚点`)
      }
      if (result.items_unverified) {
        parts.push(`${result.items_unverified} 条未能精确匹配原文，已隐藏跳转`)
      }
      toast.success(parts.join('，'), { duration: 6000 })
    },
    onError: (error: Error) => {
      toast.error(error.message)
      queryClient.invalidateQueries({ queryKey: ['episode', id] })
    },
  })

  const activeJobs = episode?.active_jobs || []
  const canRegenerate =
    !!episode?.has_transcript &&
    !regenerating.size &&
    !activeJobs.length &&
    episode?.status !== 'queued' &&
    episode?.status !== 'processing'
  const canResegment = canRegenerate && !resegmentMutation.isPending
  const canExport = !!episode?.has_transcript

  if (episodeQuery.isLoading) return <EpisodeSkeleton />

  if (episodeQuery.isError || !episode) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center px-6 text-center">
        <div className="flex size-14 items-center justify-center rounded-3xl bg-danger/10 text-danger">
          <AlertTriangle className="size-6" />
        </div>
        <h1 className="mt-4 font-serif text-2xl font-semibold text-ink">找不到这期播客</h1>
        <p className="mt-2 max-w-sm text-sm text-ink-soft">
          {(episodeQuery.error as Error | null)?.message || '它可能已被删除，或者链接有误。'}
        </p>
        <Link to="/" className={cn(buttonVariants({ variant: 'default', size: 'md' }), 'mt-6')}>
          返回首页
        </Link>
      </div>
    )
  }

  const regenSpinning = regenerating.size > 0

  return (
    <div className="min-h-screen">
      {/* Header */}
      <header className="sticky top-0 z-40 border-b border-line/70 bg-paper/85 backdrop-blur-xl">
        <div className="mx-auto flex h-[60px] max-w-[1680px] items-center gap-2 px-3 sm:gap-3 sm:px-6">
          <Link
            to="/"
            className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full px-2.5 text-sm text-ink-soft transition hover:bg-ink/[0.06] hover:text-ink"
          >
            <ArrowLeft className="size-4" />
            <span className="hidden sm:inline">返回</span>
          </Link>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5">
              <h1 className="truncate font-serif text-[17px] font-semibold leading-tight text-ink">{episode.title}</h1>
              <button
                type="button"
                onClick={() => {
                  setRenameValue(episode.title)
                  setRenameOpen(true)
                }}
                className="shrink-0 rounded-full p-1 text-ink-faint transition hover:bg-ink/[0.06] hover:text-ink"
                title="重命名"
                aria-label="重命名"
              >
                <Pencil className="size-3.5" />
              </button>
            </div>
            <div className="mt-0.5 flex items-center gap-2 font-mono text-[11px] text-ink-faint">
              {episode.duration_ms > 0 && <span>{formatTime(episode.duration_ms)}</span>}
              <StatusBadge episode={episode} />
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1 sm:gap-1.5">
            <Button
              variant="outline"
              size="sm"
              disabled={!canResegment}
              onClick={() => setResegmentOpen(true)}
              title={
                canResegment
                  ? '按当前切句设置重新切分字幕与跟读句（不重新转写，笔记锚点自动重映射）'
                  : '转写完成且空闲时可用'
              }
              aria-label="重新切句"
            >
              <Scissors className="size-3.5" />
              <span className="hidden lg:inline">重新切句</span>
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="sm" disabled={!canRegenerate} title={canRegenerate ? '重新生成单个笔记模块' : '转写完成且空闲时可用'}>
                  <RefreshCw className={cn('size-3.5', regenSpinning && 'animate-spin')} />
                  <span className="hidden sm:inline">重新生成笔记</span>
                  <ChevronDown className="size-3.5 opacity-60" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="min-w-[13rem]">
                <DropdownMenuLabel>单模块重新生成（其它模块不动）</DropdownMenuLabel>
                {MODULE_KEYS.map((module) => (
                  <DropdownMenuItem
                    key={module}
                    disabled={regenerating.has(module)}
                    onSelect={() => regenerateMutation.mutate(module)}
                  >
                    {regenerating.has(module) ? (
                      <Loader2 className="size-3.5 animate-spin text-accent" />
                    ) : (
                      <RefreshCw className="size-3.5" />
                    )}
                    {MODULE_TITLES[module]}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>

            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="sm" disabled={!canExport} title={canExport ? '下载原稿，或导出字幕与笔记' : '转写完成后可下载原稿与导出'}>
                  <Download className="size-3.5" />
                  <span className="hidden sm:inline">导出</span>
                  <ChevronDown className="size-3.5 opacity-60" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="min-w-[15rem]">
                <DropdownMenuLabel>原稿（按句整理）</DropdownMenuLabel>
                <DropdownMenuItem asChild>
                  <a href={exportUrl(id, 'transcript-md')} download>
                    <BookOpenText className="size-4" />
                    <span className="flex-1">原稿 Markdown（.md）</span>
                  </a>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <a href={exportUrl(id, 'txt')} download>
                    <FileText className="size-4" />
                    <span className="flex-1">原稿 TXT（带时间戳）</span>
                  </a>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <a href={exportUrl(id, 'plain')} download>
                    <FileText className="size-4" />
                    <span className="flex-1">原稿 TXT（纯文本）</span>
                  </a>
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuLabel>字幕与学习资料</DropdownMenuLabel>
                <DropdownMenuItem asChild>
                  <a href={exportUrl(id, 'srt')} download>
                    <FileText className="size-4" />
                    SRT 字幕（跟读句）
                  </a>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <a href={exportUrl(id, 'vtt')} download>
                    <FileText className="size-4" />
                    WebVTT 字幕
                  </a>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <a href={exportUrl(id, 'md')} download>
                    <FileText className="size-4" />
                    Markdown 学习笔记
                  </a>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <a href={exportUrl(id, 'zip')} download>
                    <Package className="size-4" />
                    ZIP 打包（音频 + 原稿 + 笔记）
                  </a>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            <Button
              variant="ghost"
              size="icon"
              onClick={() => setDeleteOpen(true)}
              title="删除该剧集"
              aria-label="删除该剧集"
              className="text-ink-faint hover:text-danger"
            >
              <Trash2 className="size-4" />
            </Button>
          </div>
        </div>
      </header>

      {/* Mobile tab switch */}
      <div className="sticky top-[60px] z-30 flex justify-center border-b border-line/60 bg-paper/88 px-4 py-2 backdrop-blur-xl lg:hidden">
        <Segmented<'lyrics' | 'notes'>
          size="md"
          value={mobileTab}
          onChange={setMobileTab}
          options={[
            { value: 'lyrics', label: '字幕' },
            { value: 'notes', label: cueCountLabel(episode, cues.length) },
          ]}
        />
      </div>

      <main className="mx-auto w-full max-w-[1680px] px-3 pb-28 pt-3 sm:px-5 lg:px-6 lg:pb-6 lg:pt-4">
        <div className="grid gap-5 lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)] lg:gap-7">
          <div
            className={cn(
              'min-w-0 lg:sticky lg:top-[76px] lg:h-[calc(100vh-92px)]',
              mobileTab === 'lyrics' ? 'block' : 'hidden lg:block',
            )}
          >
            <PlayerPanel
              episode={episode}
              cues={cues}
              transcriptLoading={!!episode.has_transcript && transcriptQuery.isLoading}
              favoriteCue={favoriteCue}
              onToggleFavoriteCue={handleToggleFavoriteCue}
              favoriteBusy={favoriteMutation.isPending}
            />
          </div>
          <div className={cn('min-w-0', mobileTab === 'notes' ? 'block' : 'hidden lg:block')}>
            <NotesPane
              episode={episode}
              modules={modules}
              notesLoading={notesQuery.isLoading}
              favoriteKeys={favoriteKeys}
              regenerating={regenerating}
              onRegenerate={(module) => regenerateMutation.mutate(module)}
              onRetryEpisode={() => retryMutation.mutate()}
              retrying={retryMutation.isPending}
              onToggleFavorite={handleToggleFavorite}
              onDeleteItem={handleDeleteItem}
            />
          </div>
        </div>
      </main>

      <MiniPlayer title={episode.title} onOpenLyrics={() => setMobileTab('lyrics')} hidden={mobileTab === 'lyrics'} />

      {/* Rename dialog */}
      <Dialog open={renameOpen} onOpenChange={setRenameOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>重命名播客</DialogTitle>
            <DialogDescription>只修改显示标题，不会影响音频文件。</DialogDescription>
          </DialogHeader>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              const value = renameValue.trim()
              if (value) renameMutation.mutate(value)
            }}
          >
            <input
              autoFocus
              className="field-input"
              value={renameValue}
              maxLength={200}
              onChange={(event) => setRenameValue(event.target.value)}
              placeholder="输入新的标题"
            />
            <DialogFooter>
              <Button variant="ghost" onClick={() => setRenameOpen(false)}>
                取消
              </Button>
              <Button type="submit" disabled={!renameValue.trim() || renameMutation.isPending}>
                {renameMutation.isPending && <Loader2 className="size-4 animate-spin" />}
                保存
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Resegment dialog */}
      <Dialog
        open={resegmentOpen}
        onOpenChange={(open) => {
          if (!resegmentMutation.isPending) setResegmentOpen(open)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>按当前方案重新切句？</DialogTitle>
            <DialogDescription>
              使用设置页当前选择的切句方案与参数，只重新切分字幕和跟读句（不重新转写音频，也不调用 LLM）。当前{' '}
              {cues.length} 句可能变成不同的行数与编号；已有笔记的原文锚点会按逐字引用或时间自动重映射，极少数无法对应的条目会隐藏跳转按钮；收藏与播放进度也会按时间对齐。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" disabled={resegmentMutation.isPending} onClick={() => setResegmentOpen(false)}>
              取消
            </Button>
            <Button disabled={resegmentMutation.isPending} onClick={() => resegmentMutation.mutate()}>
              {resegmentMutation.isPending && <Loader2 className="size-4 animate-spin" />}
              重新切句
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Delete dialog */}
      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>删除这一期？</DialogTitle>
            <DialogDescription>
              将同时删除《{episode.title}》的音频、字幕、全部笔记与收藏，且无法恢复。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDeleteOpen(false)}>
              取消
            </Button>
            <Button variant="danger" disabled={deleteMutation.isPending} onClick={() => deleteMutation.mutate()}>
              {deleteMutation.isPending && <Loader2 className="size-4 animate-spin" />}
              删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

function cueCountLabel(episode: Episode, cueCount: number): string {
  if (cueCount > 0) return '笔记'
  if (episode.status === 'processing' || episode.status === 'queued') return '进度'
  return '笔记'
}
