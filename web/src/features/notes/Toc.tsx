import { Loader2 } from 'lucide-react'
import { cn } from '@/lib/utils'
import { MODULE_KEYS, MODULE_TITLES, type NoteModuleData, type NoteModuleKey, type NoteLang } from '@/types'
import { Segmented } from '@/components/ui/segmented'

interface TocProps {
  modules: NoteModuleData[]
  activeModule: NoteModuleKey | 'excerpts' | null
  onJump: (module: NoteModuleKey | 'excerpts') => void
  lang: NoteLang
  onLangChange: (lang: NoteLang) => void
  showExcerpts?: boolean
  excerptCount?: number
}

export function Toc({
  modules,
  activeModule,
  onJump,
  lang,
  onLangChange,
  showExcerpts,
  excerptCount = 0,
}: TocProps) {
  if (!modules.length && !showExcerpts) return null
  return (
    <div className="sticky top-[60px] z-30 -mx-1 border-b border-line/80 bg-paper/92 px-1 pb-3 pt-2.5 backdrop-blur-xl">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-medium uppercase tracking-[0.18em] text-ink-faint">目录</span>
        <Segmented<NoteLang>
          value={lang}
          onChange={onLangChange}
          options={[
            { value: 'both', label: '双语' },
            { value: 'zh', label: '仅中文' },
            { value: 'en', label: '仅英文' },
          ]}
        />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {modules.map((module) => {
          const index = MODULE_KEYS.indexOf(module.module)
          const active = module.module === activeModule
          const isReady = module.status === 'ready'
          const isGenerating = module.status === 'generating'
          const isFailed = module.status === 'failed'
          return (
            <button
              key={module.module}
              type="button"
              data-toc-chip={module.module}
              onClick={() => onJump(module.module)}
              className={cn(
                'inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1.5 text-[11.5px] transition-all',
                active
                  ? 'bg-ink text-paper shadow-sm'
                  : 'bg-ink/[0.045] text-ink-soft hover:bg-ink/[0.09] hover:text-ink',
              )}
              title={MODULE_TITLES[module.module]}
            >
              <span className={cn('font-mono text-[10px]', active ? 'text-paper/50' : 'text-ink-faint')}>
                {String(index + 1).padStart(2, '0')}
              </span>
              <span className="font-medium">{MODULE_TITLES[module.module]}</span>
              {isGenerating ? (
                <Loader2 className={cn('size-3 animate-spin', active ? 'text-paper/70' : 'text-accent')} />
              ) : isFailed ? (
                <span className="size-1.5 rounded-full bg-danger" />
              ) : isReady ? (
                <span className={cn('font-mono text-[10px] tabular-nums', active ? 'text-[#f7bd78]' : 'text-ink-faint')}>
                  {module.count}
                </span>
              ) : null}
            </button>
          )
        })}
        {showExcerpts && (
          <button
            type="button"
            data-toc-chip="excerpts"
            onClick={() => onJump('excerpts')}
            className={cn(
              'inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1.5 text-[11.5px] transition-all',
              activeModule === 'excerpts'
                ? 'bg-ink text-paper shadow-sm'
                : 'bg-ink/[0.045] text-ink-soft hover:bg-ink/[0.09] hover:text-ink',
            )}
            title="个人摘抄"
          >
            <span
              className={cn(
                'font-mono text-[10px]',
                activeModule === 'excerpts' ? 'text-paper/50' : 'text-ink-faint',
              )}
            >
              08
            </span>
            <span className="font-medium">个人摘抄</span>
            <span
              className={cn(
                'font-mono text-[10px] tabular-nums',
                activeModule === 'excerpts' ? 'text-[#f7bd78]' : 'text-ink-faint',
              )}
            >
              {excerptCount}
            </span>
          </button>
        )}
      </div>
    </div>
  )
}
