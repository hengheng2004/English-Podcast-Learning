import {
  AlertTriangle,
  Clock3,
  Loader2,
  RefreshCw,
  RotateCw,
  Sparkles,
} from 'lucide-react'
import { cn, formatRelative } from '@/lib/utils'
import { MODULE_TITLES, MODULE_TITLES_EN, type NoteModuleData, type NoteModuleKey } from '@/types'
import { Button } from '@/components/ui/button'
import { OverviewBlock } from './OverviewBlock'
import { NoteItemCard, type AnyItem } from './ItemCards'

interface ModuleSectionProps {
  module: NoteModuleData
  index: number
  canRegenerate: boolean
  regenerating: boolean
  autoGenerate: boolean
  favoriteKeys: Set<string>
  onRegenerate: (module: NoteModuleKey) => void
  onToggleFavorite: (module: NoteModuleKey, item: AnyItem) => void
  onDeleteItem: (module: NoteModuleKey, item: AnyItem) => void
}

function GeneratingPlaceholder({ label }: { label: string }) {
  return (
    <div className="rounded-2xl border border-dashed border-line-strong/80 bg-card/50 p-5">
      <div className="flex items-center gap-2 text-sm font-medium text-ink-soft">
        <Loader2 className="size-4 animate-spin text-accent" />
        {label}
      </div>
      <div className="mt-4 space-y-2.5">
        <div className="shimmer h-3 w-11/12 rounded-full" />
        <div className="shimmer h-3 w-4/5 rounded-full" />
        <div className="shimmer h-3 w-2/3 rounded-full" />
      </div>
    </div>
  )
}

export function ModuleSection({
  module,
  index,
  canRegenerate,
  regenerating,
  autoGenerate,
  favoriteKeys,
  onRegenerate,
  onToggleFavorite,
  onDeleteItem,
}: ModuleSectionProps) {
  const key = module.module
  const content = module.content
  const items: AnyItem[] = key === 'overview' ? [] : content?.items || []
  const isReady = module.status === 'ready'
  const isGenerating = module.status === 'generating'
  const isFailed = module.status === 'failed'
  const hasContent = !!content && (key === 'overview' || items.length > 0)

  return (
    <section id={`note-${key}`} className="notes-anchor">
      <div className="mb-3 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-baseline gap-2.5">
          <span className="font-mono text-[11px] font-medium text-accent">{String(index + 1).padStart(2, '0')}</span>
          <h3 className="font-serif text-[22px] font-semibold tracking-tight text-ink">{MODULE_TITLES[key]}</h3>
          <span className="hidden shrink-0 text-[10.5px] font-medium uppercase tracking-[0.16em] text-ink-faint sm:inline">
            {MODULE_TITLES_EN[key]}
          </span>
          {isReady && (
            <span className="shrink-0 font-mono text-[11px] text-ink-faint">· {module.count}</span>
          )}
        </div>
        {isReady && hasContent && (
          <button
            type="button"
            onClick={() => onRegenerate(key)}
            disabled={!canRegenerate || regenerating}
            title="重新生成本模块（不影响其他模块）"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs text-ink-faint transition hover:bg-ink/[0.06] hover:text-ink disabled:opacity-40 disabled:hover:bg-transparent"
          >
            <RefreshCw className={cn('size-3.5', regenerating && 'animate-spin')} />
            <span className="hidden sm:inline">{regenerating ? '生成中…' : '重新生成'}</span>
          </button>
        )}
      </div>

      {isGenerating && hasContent && (
        <div className="mb-3 flex items-center gap-2 rounded-xl border border-accent/20 bg-accent-soft/45 px-3 py-2 text-xs text-accent-deep">
          <Loader2 className="size-3.5 animate-spin" />
          正在重新生成本模块，完成后会自动替换下面的内容…
        </div>
      )}

      {isReady && hasContent && (
        <div className="animate-fade">
          {key === 'overview' ? (
            <OverviewBlock content={content} />
          ) : (
            <div className="space-y-3">
              {items.map((item, itemIndex) => (
                <NoteItemCard
                  key={item.id}
                  module={key}
                  item={item}
                  index={itemIndex + 1}
                  isFavorite={favoriteKeys.has(`${key}:${item.id}`)}
                  onToggleFavorite={onToggleFavorite}
                  onDelete={() => onDeleteItem(key, item)}
                  deleteDisabled={regenerating || isGenerating}
                />
              ))}
            </div>
          )}
          {module.model && (
            <div className="mt-2.5 flex items-center justify-end gap-1.5 text-[10.5px] text-ink-faint/80">
              <span className="font-mono">{module.model}</span>
              {module.updated_at && (
                <>
                  <span>·</span>
                  <span>{formatRelative(module.updated_at)}生成</span>
                </>
              )}
            </div>
          )}
        </div>
      )}

      {isReady && !hasContent && (
        <div className="rounded-2xl border border-dashed border-line-strong/70 bg-card/40 px-4 py-5 text-sm text-ink-faint">
          <div className="flex items-center gap-2">
            <Sparkles className="size-4 text-ink-faint" />
            {key === 'overview' ? '本期概览内容为空。' : '本期没有找到合适的条目（宁缺毋滥，数量是上限不是指标）。'}
          </div>
        </div>
      )}

      {isGenerating && !hasContent && <GeneratingPlaceholder label={`正在生成${MODULE_TITLES[key]}…`} />}

      {isFailed && (
        <div className="rounded-2xl border border-danger/25 bg-danger/[0.045] p-4">
          {hasContent && module.content ? (
            <>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-card/70 px-3 py-2">
                <div className="flex items-center gap-2 text-xs text-danger">
                  <AlertTriangle className="size-3.5" />
                  重新生成失败，下方保留的是上一次成功的内容
                </div>
                <Button size="xs" variant="outline" onClick={() => onRegenerate(key)} disabled={!canRegenerate || regenerating}>
                  <RotateCw className={cn('size-3', regenerating && 'animate-spin')} />
                  重试生成
                </Button>
              </div>
              {key === 'overview' ? (
                <OverviewBlock content={module.content} />
              ) : (
                <div className="space-y-3">
                  {((module.content?.items || []) as AnyItem[]).map((item, itemIndex) => (
                    <NoteItemCard
                      key={item.id}
                      module={key}
                      item={item}
                      index={itemIndex + 1}
                      isFavorite={favoriteKeys.has(`${key}:${item.id}`)}
                      onToggleFavorite={onToggleFavorite}
                      onDelete={() => onDeleteItem(key, item)}
                      deleteDisabled={regenerating || isGenerating}
                    />
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="flex items-start gap-3">
              <div className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-xl bg-danger/12 text-danger">
                <AlertTriangle className="size-4" />
              </div>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium text-ink">这个模块生成失败了</div>
                <div className="mt-1 rounded-xl bg-card/75 px-3 py-2 text-xs leading-relaxed text-danger break-words">
                  {module.error || '未知错误'}
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Button size="xs" variant="outline" onClick={() => onRegenerate(key)} disabled={!canRegenerate || regenerating}>
                    <RotateCw className={cn('size-3', regenerating && 'animate-spin')} />
                    {regenerating ? '正在重试…' : '重试生成'}
                  </Button>
                  <span className="text-[11px] text-ink-faint">不影响其他模块与播放</span>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {module.status === 'pending' &&
        (autoGenerate ? (
          <div className="flex items-center gap-2 rounded-2xl border border-dashed border-line-strong/70 bg-card/40 px-4 py-3.5 text-sm text-ink-faint">
            <Clock3 className="size-4" />
            排队中，等待前面的模块完成…
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-dashed border-line-strong/80 bg-card/45 px-4 py-3.5">
            <div className="flex items-center gap-2 text-sm text-ink-faint">
              <Sparkles className="size-4" />
              尚未生成（已关闭自动生成笔记）
            </div>
            <Button
              size="xs"
              variant="outline"
              disabled={!canRegenerate || regenerating}
              onClick={() => onRegenerate(key)}
            >
              {regenerating ? <Loader2 className="size-3 animate-spin" /> : <Sparkles className="size-3" />}
              {regenerating ? '生成中…' : '生成该模块'}
            </Button>
          </div>
        ))}
    </section>
  )
}
