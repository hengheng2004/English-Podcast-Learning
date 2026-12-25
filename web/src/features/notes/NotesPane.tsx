import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertCircle, BookOpenText } from 'lucide-react'
import { getSettings } from '@/lib/api'
import { safeStorageGet, safeStorageSet } from '@/lib/utils'
import {
  MODULE_KEYS,
  MODULE_TITLES,
  type Episode,
  type NoteLang,
  type NoteModuleData,
  type NoteModuleKey,
} from '@/types'
import { NoteLangContext } from './context'
import { Toc } from './Toc'
import { ProcessingCard } from './ProcessingCard'
import { ModuleSection } from './ModuleSection'
import type { AnyItem } from './ItemCards'

interface NotesPaneProps {
  episode: Episode
  modules: NoteModuleData[]
  notesLoading: boolean
  favoriteKeys: Set<string>
  regenerating: Set<NoteModuleKey>
  onRegenerate: (module: NoteModuleKey) => void
  onRetryEpisode: () => void
  retrying: boolean
  onToggleFavorite: (module: NoteModuleKey, item: AnyItem) => void
}

const LANG_KEY = 'podcast-study:note-lang'

function loadLang(): NoteLang {
  const raw = safeStorageGet(LANG_KEY)
  return raw === 'zh' || raw === 'en' || raw === 'both' ? raw : 'both'
}

export function NotesPane({
  episode,
  modules,
  notesLoading,
  favoriteKeys,
  regenerating,
  onRegenerate,
  onRetryEpisode,
  retrying,
  onToggleFavorite,
}: NotesPaneProps) {
  const [lang, setLang] = useState<NoteLang>(loadLang)
  const changeLang = (next: NoteLang) => {
    setLang(next)
    safeStorageSet(LANG_KEY, next)
  }
  const settingsQuery = useQuery({ queryKey: ['settings'], queryFn: getSettings, staleTime: 60_000 })
  const autoGenerate = settingsQuery.data?.note_prefs.auto_generate_all ?? true

  const showPending =
    episode.phase === 'generating_notes' ||
    episode.phase === 'done' ||
    episode.status === 'ready' ||
    episode.status === 'partial'
  const visible = useMemo(
    () => modules.filter((m) => m.status !== 'pending' || showPending),
    [modules, showPending],
  )
  const failedCount = modules.filter((m) => m.status === 'failed').length
  const incompleteCount = modules.filter((m) => m.status === 'failed' || m.status === 'pending').length
  const readyCount = modules.filter((m) => m.status === 'ready').length
  const processing =
    episode.status === 'queued' || episode.status === 'processing' || episode.status === 'failed'
  const activeJobs = episode.active_jobs || []
  const canRegenerate =
    episode.has_transcript &&
    !regenerating.size &&
    !activeJobs.length &&
    episode.status !== 'queued' &&
    episode.status !== 'processing'

  // ---- scrollspy ---------------------------------------------------------
  const [activeModule, setActiveModule] = useState<NoteModuleKey | null>(null)
  const lockUntilRef = useRef(0)
  const resolvedActive = activeModule && visible.some((m) => m.module === activeModule)
    ? activeModule
    : (visible[0]?.module ?? null)

  useEffect(() => {
    if (!visible.length) return
    let raf = 0
    const compute = () => {
      raf = 0
      if (Date.now() < lockUntilRef.current) return
      let current: NoteModuleKey | null = null
      for (const m of visible) {
        const el = document.getElementById(`note-${m.module}`)
        if (!el) continue
        if (el.getBoundingClientRect().top <= 200) current = m.module
      }
      const nearBottom =
        window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 32
      if (nearBottom) current = visible[visible.length - 1].module
      if (!current) current = visible[0].module
      setActiveModule((prev) => (prev === current ? prev : current))
    }
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(compute)
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    compute()
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
      if (raf) cancelAnimationFrame(raf)
    }
  }, [visible])

  const handleJump = (module: NoteModuleKey) => {
    setActiveModule(module)
    lockUntilRef.current = Date.now() + 700
    const el = document.getElementById(`note-${module}`)
    el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <NoteLangContext.Provider value={lang}>
      <div className="flex flex-col gap-6">
        {processing && (
          <ProcessingCard episode={episode} onRetry={onRetryEpisode} retrying={retrying} />
        )}

        {episode.status === 'partial' && incompleteCount > 0 && (
          <div className="flex items-start gap-2.5 rounded-2xl border border-amber/25 bg-amber/[0.055] px-4 py-3 text-[13px] leading-relaxed text-ink-soft">
            <AlertCircle className="mt-0.5 size-4 shrink-0 text-amber" />
            <span>
              {!autoGenerate && failedCount === 0
                ? `已关闭自动生成笔记：在下方逐个点击「生成该模块」即可生成（已完成 ${readyCount}/${modules.length}）。`
                : `有 ${failedCount || incompleteCount} 个笔记模块未完成，可在对应模块点击「重试生成」；其余内容与播放不受影响。`}
            </span>
          </div>
        )}

        {visible.length > 0 && (
          <Toc
            modules={visible.map((m) => m)}
            activeModule={resolvedActive}
            onJump={handleJump}
            lang={lang}
            onLangChange={changeLang}
          />
        )}

        {notesLoading && modules.length === 0 ? (
          <div className="space-y-4 rounded-3xl border border-line bg-card/60 p-5">
            <div className="shimmer h-5 w-32 rounded-full" />
            <div className="shimmer h-3 w-11/12 rounded-full" />
            <div className="shimmer h-3 w-4/5 rounded-full" />
            <div className="shimmer h-3 w-2/3 rounded-full" />
          </div>
        ) : visible.length > 0 ? (
          <div className="flex flex-col gap-10">
            {visible.map((module) => (
              <ModuleSection
                key={module.module}
                module={module}
                index={MODULE_KEYS.indexOf(module.module)}
                canRegenerate={canRegenerate}
                regenerating={regenerating.has(module.module)}
                autoGenerate={autoGenerate}
                favoriteKeys={favoriteKeys}
                onRegenerate={onRegenerate}
                onToggleFavorite={onToggleFavorite}
              />
            ))}
          </div>
        ) : !processing ? (
          <div className="rounded-3xl border border-dashed border-line-strong/70 bg-card/40 px-6 py-10 text-center">
            <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-ink/[0.05] text-ink-faint">
              <BookOpenText className="size-5" />
            </div>
            <div className="mt-3 font-serif text-lg font-semibold text-ink">还没有学习笔记</div>
            <div className="mt-1 text-sm text-ink-soft">
              转写完成后，这里会依次出现 7 个模块；也可以在设置页配置 LLM 后重试。
            </div>
            <div className="mt-4 flex flex-wrap justify-center gap-1.5">
              {MODULE_KEYS.map((key) => (
                <span key={key} className="rounded-full bg-ink/[0.045] px-2.5 py-1 text-xs text-ink-soft">
                  {MODULE_TITLES[key]}
                </span>
              ))}
            </div>
          </div>
        ) : null}

        <div className="h-4" />
      </div>
    </NoteLangContext.Provider>
  )
}
