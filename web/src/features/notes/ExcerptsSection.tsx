import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Check, Copy, Loader2, Pencil, Plus, Quote as QuoteIcon, Trash2 } from 'lucide-react'
import { cn } from '@/lib/utils'
import { createExcerpt, deleteExcerpt, updateExcerpt } from '@/lib/api'
import { copyToClipboard } from '@/lib/clipboard'
import { formatExcerptForCopy } from '@/lib/itemFormat'
import { focusNoteItem } from '@/lib/notesFocus'
import type { ExcerptItem } from '@/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { TimestampButton } from './anchors'

interface ExcerptsSectionProps {
  episodeId: string
  excerpts: ExcerptItem[]
  loading?: boolean
}

type DialogState = { mode: 'create' } | { mode: 'edit'; excerpt: ExcerptItem }

export function ExcerptsSection({ episodeId, excerpts, loading }: ExcerptsSectionProps) {
  const queryClient = useQueryClient()
  const [dialog, setDialog] = useState<DialogState | null>(null)
  const [original, setOriginal] = useState('')
  const [translation, setTranslation] = useState('')
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const [confirmId, setConfirmId] = useState<string | null>(null)

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['excerpts', episodeId] })

  const createMutation = useMutation({
    mutationFn: (payload: { original_text: string; translation: string }) =>
      createExcerpt(episodeId, payload),
    onSuccess: async (res) => {
      await invalidate()
      setDialog(null)
      toast.success('已添加摘抄')
      focusNoteItem(episodeId, 'excerpts', res.item.id)
    },
    onError: (error: Error) => toast.error(error.message || '添加摘抄失败'),
  })

  const updateMutation = useMutation({
    mutationFn: (vars: { id: string; original_text: string; translation: string }) =>
      updateExcerpt(episodeId, vars.id, {
        original_text: vars.original_text,
        translation: vars.translation,
      }),
    onSuccess: async () => {
      await invalidate()
      setDialog(null)
      toast.success('摘抄已更新')
    },
    onError: (error: Error) => toast.error(error.message || '更新摘抄失败'),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteExcerpt(episodeId, id),
    onSuccess: async () => {
      await invalidate()
      toast.success('已删除摘抄')
    },
    onError: (error: Error) => toast.error(error.message || '删除摘抄失败'),
  })

  const saving = createMutation.isPending || updateMutation.isPending

  const openCreate = () => {
    setOriginal('')
    setTranslation('')
    setDialog({ mode: 'create' })
  }

  const openEdit = (excerpt: ExcerptItem) => {
    setOriginal(excerpt.original_text)
    setTranslation(excerpt.translation || '')
    setDialog({ mode: 'edit', excerpt })
  }

  const handleCopy = async (excerpt: ExcerptItem) => {
    try {
      await copyToClipboard(formatExcerptForCopy(excerpt))
      setCopiedId(excerpt.id)
      toast.success('已复制到剪贴板')
      window.setTimeout(() => setCopiedId((prev) => (prev === excerpt.id ? null : prev)), 1600)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '复制失败')
    }
  }

  return (
    <section id="note-excerpts" className="notes-anchor">
      <div className="mb-3 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-baseline gap-2.5">
          <span className="font-mono text-[11px] font-medium text-accent">08</span>
          <h3 className="font-serif text-[22px] font-semibold tracking-tight text-ink">个人摘抄</h3>
          <span className="hidden shrink-0 text-[10.5px] font-medium uppercase tracking-[0.16em] text-ink-faint sm:inline">
            Personal Excerpts
          </span>
          <span className="shrink-0 font-mono text-[11px] text-ink-faint">· {excerpts.length}</span>
        </div>
        <button
          type="button"
          onClick={openCreate}
          data-testid="add-excerpt"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs text-ink-faint transition hover:bg-ink/[0.06] hover:text-ink"
        >
          <Plus className="size-3.5" />
          添加摘抄
        </button>
      </div>

      {loading && excerpts.length === 0 ? (
        <div className="space-y-3">
          {[0, 1].map((n) => (
            <div key={n} className="space-y-3 rounded-2xl border border-line bg-card/50 p-4">
              <div className="shimmer h-4 w-4/5 rounded-full" />
              <div className="shimmer h-3 w-3/5 rounded-full" />
            </div>
          ))}
        </div>
      ) : excerpts.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line-strong/70 bg-card/40 px-4 py-5 text-sm text-ink-faint">
          <div className="flex items-center gap-2">
            <QuoteIcon className="size-4" />
            还没有个人摘抄。点击右上角「添加摘抄」手动记录，或在播放器开启「选择模式」后划词添加。
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          {excerpts.map((excerpt) => (
            <article
              key={excerpt.id}
              data-item-id={excerpt.id}
              className="note-item-card group relative rounded-2xl border border-line bg-card/70 p-4 transition-all duration-200 hover:border-line-strong hover:bg-card hover:shadow-paper sm:p-5"
            >
              <blockquote className="relative border-l-2 border-accent/45 pl-3 font-serif text-[16px] italic leading-relaxed text-ink/85 [overflow-wrap:anywhere]">
                {excerpt.original_text}
              </blockquote>
              {excerpt.translation ? (
                <p className="mt-3 pl-3 text-[14px] leading-relaxed text-ink-soft [overflow-wrap:anywhere]">
                  {excerpt.translation}
                </p>
              ) : (
                <p className="mt-3 pl-3 text-[13px] italic text-ink-faint">暂无翻译，点击编辑补充</p>
              )}
              <div className="mt-4 flex items-center justify-between gap-3 border-t border-line/60 pt-3">
                <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-ink-faint">
                  {excerpt.anchor_verified && excerpt.cue_id ? (
                    <span className="inline-flex items-center gap-1">
                      <QuoteIcon className="size-3" />
                      原文锚点 · {excerpt.cue_id}
                    </span>
                  ) : (
                    <span>手动摘抄</span>
                  )}
                </div>
                {confirmId === excerpt.id ? (
                  <div className="flex shrink-0 items-center gap-1.5 text-[11px] text-ink-faint">
                    <span>删除这条？</span>
                    <button
                      type="button"
                      disabled={deleteMutation.isPending}
                      onClick={() => {
                        setConfirmId(null)
                        deleteMutation.mutate(excerpt.id)
                      }}
                      className="rounded-full bg-danger px-2.5 py-1 font-medium text-white transition hover:bg-danger/90 disabled:opacity-40"
                    >
                      确认
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmId(null)}
                      className="rounded-full px-2 py-1 transition hover:bg-ink/[0.06] hover:text-ink"
                    >
                      取消
                    </button>
                  </div>
                ) : (
                  <div className="flex shrink-0 items-center gap-0.5">
                    <TimestampButton
                      cueId={excerpt.cue_id || ''}
                      startMs={excerpt.start_ms}
                      verified={excerpt.anchor_verified}
                    />
                    <button
                      type="button"
                      onClick={() => void handleCopy(excerpt)}
                      title="复制摘抄"
                      aria-label="复制摘抄"
                      className={cn(
                        'inline-flex size-7 items-center justify-center rounded-full transition',
                        copiedId === excerpt.id
                          ? 'text-moss'
                          : 'text-ink-faint hover:bg-ink/[0.06] hover:text-ink',
                      )}
                    >
                      {copiedId === excerpt.id ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
                    </button>
                    <button
                      type="button"
                      onClick={() => openEdit(excerpt)}
                      title="编辑摘抄"
                      aria-label="编辑摘抄"
                      className="inline-flex size-7 items-center justify-center rounded-full text-ink-faint transition hover:bg-ink/[0.06] hover:text-ink"
                    >
                      <Pencil className="size-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmId(excerpt.id)}
                      disabled={deleteMutation.isPending}
                      title="删除摘抄"
                      aria-label="删除摘抄"
                      className="inline-flex size-7 items-center justify-center rounded-full text-ink-faint transition hover:bg-danger/10 hover:text-danger disabled:opacity-35"
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </div>
                )}
              </div>
            </article>
          ))}
        </div>
      )}

      <Dialog
        open={dialog !== null}
        onOpenChange={(open) => {
          if (!open && !saving) setDialog(null)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{dialog?.mode === 'edit' ? '编辑摘抄' : '添加摘抄'}</DialogTitle>
            <DialogDescription>保存英文原文与中文翻译；手动添加的摘抄不带时间戳。</DialogDescription>
          </DialogHeader>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              const text = original.trim()
              if (!text) return
              if (dialog?.mode === 'edit') {
                updateMutation.mutate({
                  id: dialog.excerpt.id,
                  original_text: text,
                  translation: translation.trim(),
                })
              } else {
                createMutation.mutate({ original_text: text, translation: translation.trim() })
              }
            }}
          >
            <label className="block text-xs font-medium text-ink-soft">
              英文原文
              <textarea
                autoFocus
                className="field-input mt-1.5 min-h-[88px] resize-y"
                value={original}
                maxLength={4000}
                onChange={(event) => setOriginal(event.target.value)}
                placeholder="输入要摘抄的英文原文"
              />
            </label>
            <label className="block text-xs font-medium text-ink-soft">
              中文翻译（可留空，稍后补充）
              <textarea
                className="field-input mt-1.5 min-h-[88px] resize-y"
                value={translation}
                maxLength={8000}
                onChange={(event) => setTranslation(event.target.value)}
                placeholder="输入中文翻译（可选）"
              />
            </label>
            <DialogFooter>
              <Button variant="ghost" disabled={saving} onClick={() => setDialog(null)}>
                取消
              </Button>
              <Button type="submit" disabled={saving || !original.trim()}>
                {saving && <Loader2 className="size-4 animate-spin" />}
                保存
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </section>
  )
}
