import { Play } from 'lucide-react'
import { formatTime } from '@/lib/utils'
import { seekToCueId } from '@/features/player/playerActions'
import { Badge } from '@/components/ui/badge'
import type { OverviewContent } from '@/types'
import { showEn, showZh, useNoteLang } from './context'

export function OverviewBlock({ content }: { content: OverviewContent }) {
  const lang = useNoteLang()
  const sections = content.sections || []
  const difficulty = content.difficulty
  const difficultyItems = [
    { label: 'CEFR', value: difficulty?.cefr },
    { label: '雅思 IELTS', value: difficulty?.ielts_band },
    { label: '托福 TOEFL', value: difficulty?.toefl },
  ].filter((entry) => entry.value)

  return (
    <div className="space-y-5">
      {showZh(lang) && content.summary_zh && (
        <p className="text-[15px] leading-7 text-ink">{content.summary_zh}</p>
      )}
      {showEn(lang) && content.summary_en && (
        <p className="border-l-2 border-line-strong pl-3 font-serif text-[15px] italic leading-7 text-ink-soft">
          {content.summary_en}
        </p>
      )}

      {content.tags?.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {content.tags.map((tag) => (
            <Badge key={tag} variant="outline" className="bg-card/60 font-normal">
              # {tag}
            </Badge>
          ))}
        </div>
      )}

      {difficulty && (
        <div className="rounded-2xl border border-line bg-paper/55 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium tracking-[0.1em] text-ink-soft">难度估计</span>
            <span className="text-[11px] text-ink-faint">AI 估计，仅供参考</span>
          </div>
          <div className="mt-3 grid grid-cols-3 gap-2">
            {difficultyItems.map((entry) => (
              <div key={entry.label} className="rounded-xl bg-card/80 px-3 py-2.5 text-center">
                <div className="font-mono text-[10px] uppercase tracking-wider text-ink-faint">{entry.label}</div>
                <div className="mt-1 font-serif text-lg font-semibold text-ink">{entry.value}</div>
              </div>
            ))}
          </div>
          {showZh(lang) && difficulty.rationale_zh && (
            <p className="mt-3 text-xs leading-relaxed text-ink-soft">{difficulty.rationale_zh}</p>
          )}
        </div>
      )}

      {sections.length > 0 && (
        <div>
          <div className="mb-2 text-[11px] font-medium uppercase tracking-[0.16em] text-ink-faint">章节导航</div>
          <ol className="divide-y divide-line/70 overflow-hidden rounded-2xl border border-line bg-card/60">
            {sections.map((section, index) => {
              const primary = showZh(lang) ? section.title_zh : section.title_en || section.title_zh
              const secondary = showZh(lang) && showEn(lang) ? section.title_en : ''
              return (
                <li key={`${section.cue_id_start}-${index}`}>
                  <button
                    type="button"
                    onClick={() => seekToCueId(section.cue_id_start, { flash: true })}
                    className="group flex w-full items-center gap-3 px-4 py-3 text-left transition hover:bg-accent-soft/45"
                    title={`跳到 ${section.cue_id_start}`}
                  >
                    <span className="w-5 shrink-0 font-mono text-[11px] text-ink-faint">
                      {String(index + 1).padStart(2, '0')}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium text-ink">{primary}</span>
                      {secondary && <span className="block truncate text-xs text-ink-faint">{secondary}</span>}
                    </span>
                    <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-accent-soft px-2 py-0.5 font-mono text-[11px] font-medium text-accent-deep transition group-hover:bg-accent group-hover:text-white">
                      <Play className="size-2.5 fill-current" />
                      {formatTime(section.start_ms ?? 0)}
                    </span>
                  </button>
                </li>
              )
            })}
          </ol>
        </div>
      )}
    </div>
  )
}
