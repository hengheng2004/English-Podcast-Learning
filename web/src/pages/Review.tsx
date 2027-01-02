import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ArrowUpRight, Check, Copy, Play, Star, Trash2 } from 'lucide-react'
import { listFavorites, removeFavorite } from '@/lib/api'
import { copyToClipboard } from '@/lib/clipboard'
import { formatFavoriteForCopy } from '@/lib/itemFormat'
import { cn, formatDate, formatTime } from '@/lib/utils'
import { MODULE_KEYS, MODULE_TITLES, type FavoriteItem } from '@/types'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'

function moduleLabel(module: string): string {
  if (module === 'cue') return '跟读句'
  return MODULE_TITLES[module as keyof typeof MODULE_TITLES] || module
}

export default function ReviewPage() {
  const queryClient = useQueryClient()
  const [filter, setFilter] = useState<string>('all')
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const favoritesQuery = useQuery({ queryKey: ['favorites'], queryFn: () => listFavorites() })
  const items = favoritesQuery.data?.items ?? []

  const handleCopy = async (fav: FavoriteItem) => {
    try {
      await copyToClipboard(formatFavoriteForCopy(fav))
      setCopiedId(fav.id)
      toast.success('已复制到剪贴板')
      window.setTimeout(() => setCopiedId((prev) => (prev === fav.id ? null : prev)), 1600)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '复制失败')
    }
  }

  const deleteMutation = useMutation({
    mutationFn: (fav: FavoriteItem) => removeFavorite(fav.episode_id, fav.module, fav.item_id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
      toast.success('已取消收藏')
    },
    onError: (error: Error) => toast.error(error.message),
  })

  const presentFilters = useMemo(() => {
    const set = new Set(items.map((item) => item.module))
    return ['cue', ...MODULE_KEYS].filter((m) => set.has(m))
  }, [items])

  const filtered = filter === 'all' ? items : items.filter((item) => item.module === filter)
  const activeFilter = filter !== 'all' && !presentFilters.includes(filter) ? 'all' : filter

  return (
    <div className="mx-auto max-w-4xl px-4 pb-20 pt-8 sm:px-6">
      <div className="mb-5">
        <div className="font-mono text-[11px] font-medium uppercase tracking-[0.22em] text-accent">Review</div>
        <h1 className="mt-2 font-serif text-[30px] font-semibold tracking-tight text-ink">复习</h1>
        <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-ink-soft">
          在详情页收藏的词汇、短语、表达与跟读句都会汇总到这里。点击「回到原句」可以直接跳回直播客里的对应位置再听一遍。
        </p>
      </div>

      {favoritesQuery.isLoading ? (
        <div className="grid gap-3 md:grid-cols-2">
          {[0, 1, 2, 3].map((n) => (
            <div key={n} className="paper-card space-y-3 p-4">
              <div className="shimmer h-4 w-1/3 rounded-full" />
              <div className="shimmer h-5 w-4/5 rounded-full" />
              <div className="shimmer h-3 w-full rounded-full" />
            </div>
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-line-strong/80 bg-card/45 px-6 py-14 text-center">
          <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-ink/[0.05] text-ink-faint">
            <Star className="size-5" />
          </div>
          <div className="mt-3 font-serif text-xl font-semibold text-ink">还没有收藏</div>
          <div className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-ink-soft">
            在剧集详情页点击任意笔记条目右上角的星标，或者收藏当前字幕句，它们就会出现在这里。
          </div>
          <Link to="/" className={cn(buttonVariants({ variant: 'default', size: 'sm' }), 'mt-5')}>
            去精听库
          </Link>
        </div>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setFilter('all')}
              className={cn(
                'rounded-full px-3 py-1.5 text-xs transition',
                activeFilter === 'all' ? 'bg-ink font-medium text-paper' : 'bg-ink/[0.05] text-ink-soft hover:bg-ink/[0.09]',
              )}
            >
              全部 · {items.length}
            </button>
            {presentFilters.map((module) => (
              <button
                key={module}
                type="button"
                onClick={() => setFilter(module)}
                className={cn(
                  'rounded-full px-3 py-1.5 text-xs transition',
                  activeFilter === module
                    ? 'bg-ink font-medium text-paper'
                    : 'bg-ink/[0.05] text-ink-soft hover:bg-ink/[0.09]',
                )}
              >
                {moduleLabel(module)} · {items.filter((i) => i.module === module).length}
              </button>
            ))}
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            {filtered.map((fav) => {
              const jumpHref = `/episodes/${fav.episode_id}${fav.cue_id ? `?cue=${encodeURIComponent(fav.cue_id)}` : ''}`
              return (
                <article key={fav.id} className="paper-card flex flex-col gap-3 p-4 sm:p-5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                      <Badge variant={fav.module === 'cue' ? 'accent' : 'neutral'}>{moduleLabel(fav.module)}</Badge>
                      <span className="truncate text-xs text-ink-faint">{fav.episode_title || '已删除的剧集'}</span>
                    </div>
                    <div className="flex shrink-0 items-center gap-0.5">
                      <button
                        type="button"
                        onClick={() => void handleCopy(fav)}
                        className={cn(
                          'rounded-full p-1.5 transition',
                          copiedId === fav.id
                            ? 'text-moss'
                            : 'text-ink-faint hover:bg-ink/[0.06] hover:text-ink',
                        )}
                        title="复制闪卡到剪贴板"
                        aria-label="复制闪卡到剪贴板"
                      >
                        {copiedId === fav.id ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteMutation.mutate(fav)}
                        disabled={deleteMutation.isPending}
                        className="rounded-full p-1.5 text-ink-faint transition hover:bg-danger/10 hover:text-danger"
                        title="取消收藏"
                        aria-label="取消收藏"
                      >
                        <Trash2 className="size-3.5" />
                      </button>
                    </div>
                  </div>

                  <div className="font-serif text-[17px] font-semibold leading-snug text-ink [overflow-wrap:anywhere]">
                    {fav.front}
                  </div>
                  {fav.back && (
                    <p className="line-clamp-6 whitespace-pre-line text-[13.5px] leading-relaxed text-ink-soft [overflow-wrap:anywhere]">
                      {fav.back}
                    </p>
                  )}

                  <div className="mt-auto flex items-center justify-between gap-2 border-t border-line/70 pt-3">
                    <span className="text-[11px] text-ink-faint">{formatDate(fav.created_at)} 收藏</span>
                    <div className="flex items-center gap-2">
                      {fav.anchor_ms !== null && (
                        <span className="font-mono text-[11px] text-ink-faint">{formatTime(fav.anchor_ms)}</span>
                      )}
                      <Link
                        to={jumpHref}
                        className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent-deep transition hover:bg-accent hover:text-white"
                      >
                        <Play className="size-2.5 fill-current" />
                        回到原句
                        <ArrowUpRight className="size-3" />
                      </Link>
                    </div>
                  </div>
                </article>
              )
            })}
          </div>
        </>
      )}

      {items.length > 0 && (
        <p className="mt-6 text-center text-[11.5px] text-ink-faint">
          间隔重复（SRS）复习计划在后续版本提供；现在可以按模块筛选、回到原句精听。
        </p>
      )}
    </div>
  )
}
