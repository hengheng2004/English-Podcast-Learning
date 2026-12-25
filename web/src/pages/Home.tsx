import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  AlertCircle,
  ArrowRight,
  AudioLines,
  Check,
  CheckCircle2,
  Film,
  FolderOpen,
  Languages,
  Loader2,
  Music2,
  Pencil,
  RotateCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  UploadCloud,
  X,
} from 'lucide-react'
import {
  deleteEpisode,
  listEpisodes,
  patchEpisode,
  retryEpisode,
  getSettings,
  uploadEpisode,
} from '@/lib/api'
import { cn, fileStem, formatBytes, formatDate, formatTime } from '@/lib/utils'
import { BACKEND_LABELS, PHASE_LABELS, type Episode } from '@/types'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { EpisodeCover } from '@/components/EpisodeCover'

const ALLOWED_EXT = ['mp3', 'm4a', 'wav', 'aac', 'flac', 'ogg', 'mp4', 'mov', 'webm', 'mkv']
const VIDEO_EXT = new Set(['mp4', 'mov', 'webm', 'mkv'])

function extOf(name: string): string {
  const dot = name.lastIndexOf('.')
  return dot >= 0 ? name.slice(dot + 1).toLowerCase() : ''
}

function stop(event: React.SyntheticEvent) {
  event.stopPropagation()
}

function CardStatus({ episode }: { episode: Episode }) {
  const pct = Math.round((episode.progress || 0) * 100)
  if (episode.status === 'queued' || episode.status === 'processing') {
    return (
      <div className="space-y-1.5">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="inline-flex min-w-0 items-center gap-1.5 text-ink-soft">
            <Loader2 className="size-3.5 shrink-0 animate-spin text-accent" />
            <span className="truncate">
              {PHASE_LABELS[episode.phase || ''] || (episode.status === 'queued' ? '排队中' : '处理中')}
              {episode.phase === 'generating_notes' && `（${episode.notes_ready}/${episode.notes_total}）`}
            </span>
          </span>
          <span className="shrink-0 font-mono text-ink-faint">{pct}%</span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-ink/[0.07]">
          <div
            className="h-full rounded-full bg-gradient-to-r from-accent to-gold transition-all duration-500"
            style={{ width: `${Math.max(4, pct)}%` }}
          />
        </div>
      </div>
    )
  }
  if (episode.status === 'failed') {
    return (
      <div className="rounded-xl bg-danger/[0.07] px-2.5 py-2 text-[11.5px] leading-relaxed text-danger">
        <span className="line-clamp-2" title={episode.error || ''}>
          失败于{PHASE_LABELS[episode.failed_phase || ''] || episode.failed_phase || '处理'}：
          {episode.error || '未知错误'}
        </span>
      </div>
    )
  }
  if (episode.status === 'partial') {
    return (
      <div className="flex items-center gap-1.5 text-xs text-amber">
        <AlertCircle className="size-3.5" />
        部分笔记未完成（{episode.notes_ready}/{episode.notes_total} 个模块就绪）
      </div>
    )
  }
  return (
    <div className="flex items-center gap-1.5 text-xs text-moss">
      <CheckCircle2 className="size-3.5" />
      {episode.notes_total} 个笔记模块已完成
    </div>
  )
}

interface EpisodeCardProps {
  episode: Episode
  onDelete: (episode: Episode) => void
  onRetry: (id: string) => void
  retrying: boolean
  onRename: (id: string, title: string) => void
}

function EpisodeCard({ episode, onDelete, onRetry, retrying, onRename }: EpisodeCardProps) {
  const navigate = useNavigate()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(episode.title)
  const percent = episode.duration_ms > 0 ? Math.min(100, Math.round((episode.last_played_ms / episode.duration_ms) * 100)) : 0
  const processing = episode.status === 'queued' || episode.status === 'processing'
  const cta = processing
    ? '查看进度'
    : episode.status === 'failed'
      ? '查看并重试'
      : episode.last_played_ms > 12000
        ? '继续学习'
        : '开始学习'

  const saveRename = () => {
    const title = draft.trim()
    if (!title || title === episode.title) {
      setEditing(false)
      setDraft(episode.title)
      return
    }
    setEditing(false)
    onRename(episode.id, title)
  }

  return (
    <article
      role="link"
      tabIndex={0}
      onClick={() => navigate(`/episodes/${episode.id}`)}
      onKeyDown={(event) => {
        if (event.key === 'Enter' && !editing) navigate(`/episodes/${episode.id}`)
      }}
      className="group paper-card flex cursor-pointer flex-col overflow-hidden transition-all duration-300 hover:-translate-y-0.5 hover:border-line-strong hover:shadow-lift focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50"
    >
      <div className="relative">
        <EpisodeCover
          coverUrl={episode.cover_url}
          title={episode.title}
          seed={episode.id}
          className="aspect-[16/9] w-full"
        />
        <div className="absolute left-3 top-3">
          {episode.status === 'ready' && <Badge variant="paper" className="text-moss"><CheckCircle2 className="size-3" />已完成</Badge>}
          {episode.status === 'partial' && <Badge variant="paper" className="text-amber"><AlertCircle className="size-3" />部分完成</Badge>}
          {episode.status === 'failed' && <Badge variant="paper" className="text-danger"><AlertCircle className="size-3" />处理失败</Badge>}
          {processing && (
            <Badge variant="dark">
              <Loader2 className="size-3 animate-spin" />
              {episode.status === 'queued' ? '排队中' : PHASE_LABELS[episode.phase || ''] || '处理中'}
            </Badge>
          )}
        </div>
        {episode.duration_ms > 0 && (
          <span className="absolute bottom-3 right-3 rounded-full bg-black/55 px-2.5 py-0.5 font-mono text-[11px] tracking-wide text-white backdrop-blur-sm">
            {formatTime(episode.duration_ms)}
          </span>
        )}
      </div>

      <div className="flex flex-1 flex-col gap-3 p-4">
        <div>
          {editing ? (
            <div className="flex items-center gap-1" onClick={stop}>
              <input
                autoFocus
                className="field-input h-8 py-1 text-sm"
                value={draft}
                maxLength={200}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') saveRename()
                  if (event.key === 'Escape') {
                    setEditing(false)
                    setDraft(episode.title)
                  }
                }}
              />
              <button
                type="button"
                onClick={saveRename}
                className="rounded-full p-1.5 text-moss hover:bg-moss/10"
                title="保存"
              >
                <Check className="size-4" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setEditing(false)
                  setDraft(episode.title)
                }}
                className="rounded-full p-1.5 text-ink-faint hover:bg-ink/[0.06]"
                title="取消"
              >
                <X className="size-4" />
              </button>
            </div>
          ) : (
            <div className="flex items-start gap-1.5">
              <h3 className="line-clamp-2 flex-1 font-serif text-[17px] font-semibold leading-snug text-ink">
                {episode.title}
              </h3>
              <button
                type="button"
                onClick={(event) => {
                  stop(event)
                  setDraft(episode.title)
                  setEditing(true)
                }}
                className="mt-0.5 shrink-0 rounded-full p-1 text-ink-faint opacity-0 transition hover:bg-ink/[0.06] hover:text-ink focus:opacity-100 group-hover:opacity-100"
                title="重命名"
                aria-label="重命名"
              >
                <Pencil className="size-3.5" />
              </button>
            </div>
          )}
          <div className="mt-1 flex items-center gap-1.5 text-[11px] text-ink-faint">
            <span>{formatDate(episode.created_at)}</span>
            {episode.backend && (
              <>
                <span>·</span>
                <span className="truncate">{BACKEND_LABELS[episode.backend] || episode.backend}</span>
              </>
            )}
          </div>
        </div>

        <div className="mt-auto space-y-2.5">
          <CardStatus episode={episode} />
          {episode.duration_ms > 0 && (
            <div>
              <div className="flex items-center justify-between text-[11px] text-ink-faint">
                <span>
                  {episode.last_played_ms > 12000
                    ? `上次听到 ${formatTime(episode.last_played_ms)} / ${formatTime(episode.duration_ms)}`
                    : '尚未开始学习'}
                </span>
                {episode.last_played_ms > 12000 && <span className="font-mono">{percent}%</span>}
              </div>
              <div className="mt-1 h-1 overflow-hidden rounded-full bg-ink/[0.07]">
                <div className="h-full rounded-full bg-ink/40" style={{ width: `${percent}%` }} />
              </div>
            </div>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-line/70 pt-3">
          <span className="inline-flex items-center gap-1 text-xs font-medium text-accent">
            {cta}
            <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
          </span>
          <div className="flex items-center gap-1" onClick={stop}>
            {episode.status === 'failed' && (
              <Button
                variant="outline"
                size="xs"
                disabled={retrying}
                onClick={(event) => {
                  event.stopPropagation()
                  onRetry(episode.id)
                }}
              >
                <RotateCw className={cn('size-3', retrying && 'animate-spin')} />
                重试
              </Button>
            )}
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation()
                onDelete(episode)
              }}
              className="rounded-full p-2 text-ink-faint transition hover:bg-danger/10 hover:text-danger"
              title="删除"
              aria-label="删除"
            >
              <Trash2 className="size-4" />
            </button>
          </div>
        </div>
      </div>
    </article>
  )
}

export default function HomePage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const fileInputRef = useRef<HTMLInputElement>(null)

  const [query, setQuery] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [sort, setSort] = useState('newest')
  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(query.trim()), 250)
    return () => window.clearTimeout(timer)
  }, [query])

  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [dragOver, setDragOver] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Episode | null>(null)
  const [retryingId, setRetryingId] = useState<string | null>(null)

  const settingsQuery = useQuery({ queryKey: ['settings'], queryFn: getSettings, staleTime: 30_000 })
  const settings = settingsQuery.data
  const maxMb = settings?.upload.max_file_mb ?? 1024
  const maxMinutes = settings?.upload.max_duration_minutes ?? 180

  const episodesQuery = useQuery({
    queryKey: ['episodes', debouncedQuery, sort],
    queryFn: () => listEpisodes(debouncedQuery, sort),
    placeholderData: keepPreviousData,
    refetchInterval: (q) =>
      q.state.data?.items.some((e) => e.status === 'queued' || e.status === 'processing') ? 3000 : false,
  })
  const items = episodesQuery.data?.items ?? []
  const total = episodesQuery.data?.total ?? 0
  const searching = debouncedQuery.length > 0

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteEpisode(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['episodes'] })
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
      setDeleteTarget(null)
      toast.success('已删除')
    },
    onError: (error: Error) => toast.error(error.message),
  })

  const retryMutation = useMutation({
    mutationFn: (id: string) => retryEpisode(id),
    onMutate: (id) => setRetryingId(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['episodes'] })
      toast.success('已重新加入处理队列')
    },
    onError: (error: Error) => {
      toast.error(error.message)
      queryClient.invalidateQueries({ queryKey: ['episodes'] })
    },
    onSettled: () => setRetryingId(null),
  })

  const renameMutation = useMutation({
    mutationFn: ({ id, title: next }: { id: string; title: string }) => patchEpisode(id, { title: next }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['episodes'] })
      toast.success('标题已更新')
    },
    onError: (error: Error) => toast.error(error.message),
  })

  const pickFile = () => fileInputRef.current?.click()

  const acceptFile = (candidate: File | null | undefined) => {
    if (!candidate) return
    const ext = extOf(candidate.name)
    if (!ALLOWED_EXT.includes(ext)) {
      toast.error(`不支持的文件格式 .${ext || '?'}，请选择 ${ALLOWED_EXT.join(' / ')}`)
      return
    }
    const maxBytes = maxMb * 1024 * 1024
    if (candidate.size > maxBytes) {
      toast.error(`文件大小 ${formatBytes(candidate.size)} 超过上限 ${maxMb} MB（可在设置页调整）`)
      return
    }
    if (candidate.size === 0) {
      toast.error('文件是空的')
      return
    }
    setUploadError(null)
    setProgress(0)
    setFile(candidate)
    setTitle('')
  }

  const startUpload = () => {
    if (!file || uploading) return
    setUploading(true)
    setUploadError(null)
    setProgress(0)
    uploadEpisode(file, title, setProgress)
      .then(({ id }) => {
        queryClient.invalidateQueries({ queryKey: ['episodes'] })
        toast.success('上传完成，已开始处理')
        navigate(`/episodes/${id}`)
      })
      .catch((error: Error) => {
        setUploadError(error.message || '上传失败')
        toast.error(error.message || '上传失败')
        setUploading(false)
      })
  }

  const resetSelection = () => {
    if (uploading) return
    setFile(null)
    setTitle('')
    setUploadError(null)
    setProgress(0)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  const isVideo = file ? VIDEO_EXT.has(extOf(file.name)) : false
  const hasProfiles = (settings?.llm_profiles?.length ?? 0) > 0
  const isEmptyLibrary = !episodesQuery.isLoading && !searching && total === 0

  return (
    <div className="mx-auto max-w-6xl px-4 pb-20 pt-7 sm:px-6 sm:pt-11">
      {/* Hero + upload */}
      <section className="mb-9 grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.06fr)] lg:items-center lg:gap-10">
        <div>
          <div className="font-mono text-[11px] font-medium uppercase tracking-[0.24em] text-accent">
            Local · Private · Shadowing
          </div>
          <h1 className="mt-3 font-serif text-[34px] font-semibold leading-[1.14] tracking-tight text-ink sm:text-[42px]">
            把一期播客，
            <br />
            <span className="text-accent">听成自己的口语。</span>
          </h1>
          <p className="mt-4 max-w-xl text-[15px] leading-7 text-ink-soft">
            上传英文或中英混说的播客音视频：本机模型转写带时间戳的字幕，AI 生成 7 个模块的精听笔记，再跟着滚动字幕一句一句地影子跟读。
          </p>
          <div className="mt-5 flex flex-wrap gap-x-4 gap-y-2 text-xs text-ink-soft">
            {[
              { icon: AudioLines, label: '本机转写 · 词级时间戳' },
              { icon: Sparkles, label: '7 模块学习笔记' },
              { icon: Languages, label: '滚动字幕 + 跟读模式' },
              { icon: ShieldCheck, label: '数据只留在本机' },
            ].map(({ icon: Icon, label }) => (
              <span key={label} className="inline-flex items-center gap-1.5">
                <Icon className="size-3.5 text-accent" />
                {label}
              </span>
            ))}
          </div>
        </div>

        <div className="paper-card p-2.5 sm:p-3">
          <div
            onDragOver={(event) => {
              event.preventDefault()
              if (!uploading) setDragOver(true)
            }}
            onDragLeave={(event) => {
              event.preventDefault()
              setDragOver(false)
            }}
            onDrop={(event) => {
              event.preventDefault()
              setDragOver(false)
              if (!uploading) acceptFile(event.dataTransfer.files?.[0])
            }}
            onClick={() => {
              if (!file && !uploading) pickFile()
            }}
            className={cn(
              'relative rounded-[20px] border-2 border-dashed px-4 py-7 transition-colors sm:px-7 sm:py-9',
              dragOver
                ? 'border-accent bg-accent-soft/70'
                : 'border-line-strong/80 bg-paper/40 hover:border-accent/50',
              !file && !uploading && 'cursor-pointer',
            )}
          >
            {!file && !uploading && (
              <div className="flex flex-col items-center gap-3 text-center">
                <div className="flex size-14 items-center justify-center rounded-2xl bg-accent text-white shadow-[0_14px_28px_-12px_rgba(200,72,46,0.85)]">
                  <UploadCloud className="size-6" />
                </div>
                <div>
                  <div className="font-serif text-xl font-semibold text-ink">拖入音视频，或点击选择文件</div>
                  <div className="mt-1 text-sm text-ink-soft">
                    支持 mp3 / m4a / wav / aac / flac / ogg / mp4 / mov / webm / mkv
                  </div>
                </div>
                <Button
                  className="mt-1"
                  onClick={(event) => {
                    event.stopPropagation()
                    pickFile()
                  }}
                >
                  <FolderOpen className="size-4" />
                  选择文件
                </Button>
                <div className="text-[11.5px] text-ink-faint">
                  单文件 ≤ {maxMb} MB · 时长 ≤ {maxMinutes} 分钟 · 仅处理你有权使用的内容
                </div>
              </div>
            )}

            {file && !uploading && (
              <div className="mx-auto flex max-w-xl flex-col gap-4" onClick={stop}>
                <div className="flex items-center gap-3">
                  <div className="flex size-11 shrink-0 items-center justify-center rounded-2xl bg-ink text-paper">
                    {isVideo ? <Film className="size-5" /> : <Music2 className="size-5" />}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-ink">{file.name}</div>
                    <div className="text-xs text-ink-faint">
                      {formatBytes(file.size)} · {extOf(file.name).toUpperCase()}
                    </div>
                  </div>
                  <Button variant="ghost" size="sm" onClick={resetSelection}>
                    重新选择
                  </Button>
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-ink-soft">标题（可选）</label>
                  <input
                    className="field-input"
                    value={title}
                    maxLength={200}
                    onChange={(event) => setTitle(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') startUpload()
                    }}
                    placeholder={fileStem(file.name)}
                  />
                </div>
                {uploadError && (
                  <div className="rounded-xl bg-danger/10 px-3 py-2 text-xs text-danger">{uploadError}</div>
                )}
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-[11.5px] text-ink-faint">上传后立即进入详情页，可以离开页面等待处理</span>
                  <Button onClick={startUpload}>
                    <UploadCloud className="size-4" />
                    开始上传
                  </Button>
                </div>
              </div>
            )}

            {uploading && file && (
              <div className="mx-auto flex max-w-xl flex-col gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex size-11 shrink-0 items-center justify-center rounded-2xl bg-accent-soft text-accent">
                    <Loader2 className="size-5 animate-spin" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-ink">
                      {title.trim() || fileStem(file.name)}
                    </div>
                    <div className="text-xs text-ink-faint">正在上传 {formatBytes(file.size)}…</div>
                  </div>
                  <div className="font-mono text-sm font-medium text-accent">{progress}%</div>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-ink/[0.07]">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-accent to-gold transition-all duration-200"
                    style={{ width: `${Math.max(3, progress)}%` }}
                  />
                </div>
                <div className="text-[11.5px] text-ink-faint">请保持页面打开；上传完成后会自动跳转到处理页。</div>
              </div>
            )}

            {dragOver && (
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center rounded-[20px] bg-accent-soft/85 text-sm font-medium text-accent-deep">
                松开鼠标即可添加文件
              </div>
            )}

            <input
              ref={fileInputRef}
              type="file"
              accept=".mp3,.m4a,.wav,.aac,.flac,.ogg,.mp4,.mov,.webm,.mkv,audio/*,video/*"
              className="hidden"
              onChange={(event) => {
                acceptFile(event.target.files?.[0])
                event.target.value = ''
              }}
            />
          </div>
        </div>
      </section>

      {settings && !hasProfiles && (
        <div className="mb-7 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-gold/35 bg-gold/[0.09] px-4 py-3 text-[13px] text-ink-soft">
          <div className="flex items-start gap-2.5">
            <Sparkles className="mt-0.5 size-4 shrink-0 text-gold" />
            <span>
              还没有配置 LLM 笔记模型：转写、字幕与跟读可以直接使用；7 个笔记模块需要先添加一个 OpenAI 兼容的 Profile（API Key 稍后可在设置页填写）。
            </span>
          </div>
          <Button variant="ink" size="sm" onClick={() => navigate('/settings')}>
            去设置
            <ArrowRight className="size-3.5" />
          </Button>
        </div>
      )}

      {/* Library */}
      <section>
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="font-serif text-[24px] font-semibold tracking-tight text-ink">精听库</h2>
            <div className="mt-0.5 text-xs text-ink-faint">
              {total > 0 ? `${total} 期播客 · 随时回来继续上次的位置` : '你的每一期练习都会保存在这里'}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-faint" />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="搜索标题…"
                className="field-input h-9 w-44 rounded-full pl-9 pr-8 text-[13px] sm:w-56"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-full p-0.5 text-ink-faint hover:text-ink"
                  aria-label="清除搜索"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>
            <select
              value={sort}
              onChange={(event) => setSort(event.target.value)}
              className="field-input h-9 w-auto cursor-pointer rounded-full py-0 pr-8 text-[13px]"
              aria-label="排序方式"
            >
              <option value="newest">最新上传</option>
              <option value="oldest">最早上传</option>
              <option value="title">按标题</option>
              <option value="duration">按时长</option>
              <option value="updated">最近更新</option>
            </select>
          </div>
        </div>

        {episodesQuery.isLoading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2].map((n) => (
              <div key={n} className="paper-card overflow-hidden">
                <div className="shimmer aspect-[16/9] w-full" />
                <div className="space-y-3 p-4">
                  <div className="shimmer h-5 w-4/5 rounded-full" />
                  <div className="shimmer h-3 w-1/2 rounded-full" />
                  <div className="shimmer h-2 w-full rounded-full" />
                </div>
              </div>
            ))}
          </div>
        ) : isEmptyLibrary ? (
          <div className="rounded-3xl border border-dashed border-line-strong/80 bg-card/45 px-6 py-12 text-center">
            <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-ink/[0.05] text-ink-faint">
              <AudioLines className="size-5" />
            </div>
            <div className="mt-3 font-serif text-xl font-semibold text-ink">精听库还是空的</div>
            <div className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-ink-soft">
              从上面上传第一期播客吧。处理完成后，它会带着滚动字幕、跟读模式和 7 个学习笔记模块出现在这里。
            </div>
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-3xl border border-dashed border-line-strong/80 bg-card/45 px-6 py-10 text-center">
            <div className="font-serif text-lg font-semibold text-ink">没有找到匹配「{debouncedQuery}」的播客</div>
            <div className="mt-1 text-sm text-ink-soft">换个关键词试试，或者清除搜索查看全部。</div>
            <Button variant="outline" size="sm" className="mt-4" onClick={() => setQuery('')}>
              清除搜索
            </Button>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((episode) => (
              <EpisodeCard
                key={episode.id}
                episode={episode}
                onDelete={setDeleteTarget}
                onRetry={(id) => retryMutation.mutate(id)}
                retrying={retryingId === episode.id}
                onRename={(id, nextTitle) => renameMutation.mutate({ id, title: nextTitle })}
              />
            ))}
          </div>
        )}
      </section>

      <Dialog open={!!deleteTarget} onOpenChange={(open) => !open && !deleteMutation.isPending && setDeleteTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>删除这一期？</DialogTitle>
            <DialogDescription>
              将同时删除《{deleteTarget?.title}》的音频、字幕、全部笔记与收藏，且无法恢复。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" disabled={deleteMutation.isPending} onClick={() => setDeleteTarget(null)}>
              取消
            </Button>
            <Button
              variant="danger"
              disabled={deleteMutation.isPending}
              onClick={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
            >
              {deleteMutation.isPending && <Loader2 className="size-4 animate-spin" />}
              删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
