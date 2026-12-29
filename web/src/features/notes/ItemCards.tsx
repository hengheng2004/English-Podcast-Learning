import { useState, type ReactNode } from 'react'
import { Check, Copy, Lightbulb, Quote as QuoteIcon, Sparkles, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { cn } from '@/lib/utils'
import { copyToClipboard } from '@/lib/clipboard'
import { formatItemForCopy } from '@/lib/itemFormat'
import { Badge } from '@/components/ui/badge'
import type {
  CultureItem,
  ExpressionItem,
  HardSentenceItem,
  NoteModuleKey,
  PhraseItem,
  PracticeItem,
  VocabItem,
} from '@/types'
import { showEn, showZh, useNoteLang } from './context'
import { FavoriteButton, LoopCueButton, TimestampButton } from './anchors'

export type AnyItem = VocabItem | PhraseItem | ExpressionItem | HardSentenceItem | CultureItem | PracticeItem

interface ItemActionsProps {
  item: AnyItem
  isFavorite: boolean
  onToggleFavorite: () => void
  copied: boolean
  onCopy: () => void
  onDelete: () => void
  deleteDisabled: boolean
}

function ItemActions({
  item,
  isFavorite,
  onToggleFavorite,
  copied,
  onCopy,
  onDelete,
  deleteDisabled,
}: ItemActionsProps) {
  return (
    <div className="flex shrink-0 items-center gap-0.5">
      <button
        type="button"
        onClick={onCopy}
        title="复制整张卡片"
        aria-label="复制整张卡片"
        className={cn(
          'inline-flex size-7 items-center justify-center rounded-full transition',
          copied ? 'text-moss' : 'text-ink-faint hover:bg-ink/[0.06] hover:text-ink',
        )}
      >
        {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
      </button>
      <TimestampButton cueId={item.cue_id} startMs={item.start_ms} verified={item.anchor_verified} />
      <LoopCueButton cueId={item.cue_id} startMs={item.start_ms} verified={item.anchor_verified} />
      <FavoriteButton active={isFavorite} onToggle={onToggleFavorite} />
      <button
        type="button"
        onClick={onDelete}
        disabled={deleteDisabled}
        title={deleteDisabled ? '正在生成中，暂时无法删除' : '删除条目'}
        aria-label="删除条目"
        className="inline-flex size-7 items-center justify-center rounded-full text-ink-faint transition hover:bg-danger/10 hover:text-danger disabled:opacity-35 disabled:hover:bg-transparent disabled:hover:text-ink-faint"
      >
        <Trash2 className="size-3.5" />
      </button>
    </div>
  )
}

function Quote({ text, className }: { text?: string; className?: string }) {
  if (!text) return null
  return (
    <blockquote
      className={cn(
        'relative border-l-2 border-accent/45 pl-3 font-serif text-[15px] italic leading-relaxed text-ink/85',
        className,
      )}
    >
      {text}
    </blockquote>
  )
}

function CardShell({
  index,
  module,
  children,
  item,
  isFavorite,
  onToggleFavorite,
  onDelete,
  deleteDisabled,
}: {
  index: number
  module: NoteModuleKey
  children: ReactNode
  item: AnyItem
  isFavorite: boolean
  onToggleFavorite: () => void
  onDelete?: () => void
  deleteDisabled?: boolean
}) {
  const [copied, setCopied] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const canDelete = !!onDelete && !deleteDisabled

  const handleCopy = async () => {
    try {
      await copyToClipboard(formatItemForCopy(module, item))
      setCopied(true)
      toast.success('已复制到剪贴板')
      window.setTimeout(() => setCopied(false), 1600)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '复制失败')
    }
  }

  return (
    <article
      data-item-id={item.id}
      className="note-item-card group relative rounded-2xl border border-line bg-card/70 p-4 transition-all duration-200 hover:border-line-strong hover:bg-card hover:shadow-paper sm:p-5"
    >
      <span className="absolute right-4 top-3 font-mono text-[10px] tracking-wider text-ink-faint/60 sm:right-5">
        {String(index).padStart(2, '0')}
      </span>
      {children}
      <div className="mt-4 flex items-center justify-between gap-3 border-t border-line/60 pt-3">
        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-ink-faint">
          {item.source === 'manual' && (
            <span className="rounded-full bg-accent-soft px-1.5 py-0.5 text-[10px] font-medium text-accent-deep">
              手动
            </span>
          )}
          {item.anchor_verified ? (
            <span className="inline-flex items-center gap-1">
              <QuoteIcon className="size-3" />
              原文锚点 · {item.cue_id}
            </span>
          ) : (
            <span>未验证锚点</span>
          )}
        </div>
        {confirming ? (
          <div className="flex shrink-0 items-center gap-1.5 text-[11px] text-ink-faint">
            <span>删除这条？</span>
            <button
              type="button"
              disabled={!canDelete}
              onClick={() => {
                setConfirming(false)
                onDelete?.()
              }}
              className="rounded-full bg-danger px-2.5 py-1 font-medium text-white transition hover:bg-danger/90 disabled:opacity-40"
            >
              确认
            </button>
            <button
              type="button"
              onClick={() => setConfirming(false)}
              className="rounded-full px-2 py-1 transition hover:bg-ink/[0.06] hover:text-ink"
            >
              取消
            </button>
          </div>
        ) : (
          <ItemActions
            item={item}
            isFavorite={isFavorite}
            onToggleFavorite={onToggleFavorite}
            copied={copied}
            onCopy={() => void handleCopy()}
            onDelete={() => {
              if (canDelete) setConfirming(true)
            }}
            deleteDisabled={!canDelete}
          />
        )}
      </div>
    </article>
  )
}

interface NoteItemCardProps {
  module: NoteModuleKey
  item: AnyItem
  index: number
  isFavorite: boolean
  onToggleFavorite: (module: NoteModuleKey, item: AnyItem) => void
  onDelete?: () => void
  deleteDisabled?: boolean
}

export function NoteItemCard({
  module,
  item,
  index,
  isFavorite,
  onToggleFavorite,
  onDelete,
  deleteDisabled,
}: NoteItemCardProps) {
  const lang = useNoteLang()
  const zh = showZh(lang)
  const en = showEn(lang)
  const toggle = () => onToggleFavorite(module, item)
  const shellProps = { index, module, item, isFavorite, onToggleFavorite: toggle, onDelete, deleteDisabled }

  if (module === 'vocabulary') {
    const v = item as VocabItem
    return (
      <CardShell {...shellProps}>
        <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 pr-8">
          <h4 className="font-serif text-[21px] font-semibold leading-tight tracking-tight text-ink">{v.word}</h4>
          {v.phonetic && <span className="font-mono text-xs text-ink-faint">{v.phonetic}</span>}
          {v.pos && <span className="text-xs italic text-ink-faint">{v.pos}</span>}
          {v.exam_tag && (
            <Badge variant="accent" className="font-normal">
              {v.exam_tag}
            </Badge>
          )}
        </div>
        <div className="mt-2.5 space-y-1.5">
          {zh && v.meaning_zh && <p className="text-[15px] font-medium leading-relaxed text-ink">{v.meaning_zh}</p>}
          {en && v.meaning_en && <p className="font-serif text-sm italic leading-relaxed text-ink-soft">{v.meaning_en}</p>}
        </div>
        {v.quote && <Quote text={v.quote} className="mt-3" />}
        {zh && v.usage_note && (
          <p className="mt-3 text-[13px] leading-relaxed text-ink-soft">
            <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">用法</span>
            {v.usage_note}
          </p>
        )}
      </CardShell>
    )
  }

  if (module === 'phrases') {
    const p = item as PhraseItem
    return (
      <CardShell {...shellProps}>
        <h4 className="pr-8 font-serif text-[20px] font-semibold leading-snug tracking-tight text-ink">{p.phrase}</h4>
        <div className="mt-2 space-y-1.5">
          {zh && p.meaning_zh && <p className="text-[15px] font-medium leading-relaxed text-ink">{p.meaning_zh}</p>}
          {en && p.meaning_en && <p className="font-serif text-sm italic leading-relaxed text-ink-soft">{p.meaning_en}</p>}
        </div>
        {p.quote && <Quote text={p.quote} className="mt-3" />}
        {zh && p.usage_note && (
          <p className="mt-3 text-[13px] leading-relaxed text-ink-soft">
            <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">用法</span>
            {p.usage_note}
          </p>
        )}
      </CardShell>
    )
  }

  if (module === 'expressions') {
    const e = item as ExpressionItem
    return (
      <CardShell {...shellProps}>
        <div className="flex flex-wrap items-center gap-2 pr-8">
          <h4 className="font-serif text-[20px] font-semibold leading-snug tracking-tight text-ink">{e.expression}</h4>
          {e.register && (
            <Badge variant="outline" className="bg-paper/60 font-mono font-normal normal-case">
              {e.register}
            </Badge>
          )}
        </div>
        <div className="mt-2 space-y-1.5">
          {zh && e.literal && <p className="text-[13px] text-ink-faint">字面：{e.literal}</p>}
          {zh && e.meaning_zh && <p className="text-[15px] font-medium leading-relaxed text-ink">{e.meaning_zh}</p>}
          {en && e.meaning_en && <p className="font-serif text-sm italic leading-relaxed text-ink-soft">{e.meaning_en}</p>}
        </div>
        {e.quote && <Quote text={e.quote} className="mt-3" />}
        {(zh && (e.why_natural || e.reuse_tip)) && (
          <div className="mt-3 space-y-2 rounded-xl bg-paper/60 p-3 text-[13px] leading-relaxed text-ink-soft">
            {e.why_natural && (
              <p>
                <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">为什么地道</span>
                {e.why_natural}
              </p>
            )}
            {e.reuse_tip && (
              <p className="flex items-start gap-1.5">
                <Sparkles className="mt-0.5 size-3.5 shrink-0 text-accent" />
                <span>
                  <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">迁移复用</span>
                  {e.reuse_tip}
                </span>
              </p>
            )}
          </div>
        )}
      </CardShell>
    )
  }

  if (module === 'hard_sentences') {
    const h = item as HardSentenceItem
    const structure = h.structure || { main_clause: '', clauses: [], modifiers: [] }
    return (
      <CardShell {...shellProps}>
        <Quote text={h.quote} className="border-accent/70 pr-8 font-serif text-[17px] not-italic font-medium text-ink" />
        {zh && h.translation_zh && (
          <p className="mt-3 text-[14px] leading-relaxed text-ink-soft">
            <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">翻译</span>
            {h.translation_zh}
          </p>
        )}
        {(structure.main_clause || (structure.clauses || []).length > 0 || (structure.modifiers || []).length > 0) && (
          <div className="mt-3 rounded-xl border border-line/80 bg-paper/55 p-3.5">
            <div className="mb-2 text-[11px] font-medium uppercase tracking-[0.14em] text-ink-faint">结构拆解</div>
            <dl className="space-y-1.5 text-[13px] leading-relaxed">
              {structure.main_clause && (
                <div className="flex gap-2">
                  <dt className="w-12 shrink-0 text-ink-faint">主干</dt>
                  <dd className="text-ink">{structure.main_clause}</dd>
                </div>
              )}
              {(structure.clauses || []).map((clause, i) => (
                <div key={`clause-${i}`} className="flex gap-2">
                  <dt className="w-12 shrink-0 text-ink-faint">{i === 0 ? '从句' : ''}</dt>
                  <dd className="text-ink-soft">{clause}</dd>
                </div>
              ))}
              {(structure.modifiers || []).map((modifier, i) => (
                <div key={`mod-${i}`} className="flex gap-2">
                  <dt className="w-12 shrink-0 text-ink-faint">{i === 0 ? '修饰' : ''}</dt>
                  <dd className="text-ink-soft">{modifier}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}
        {zh && h.breakdown_zh && (
          <p className="mt-3 text-[13px] leading-relaxed text-ink-soft">
            <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">要点</span>
            {h.breakdown_zh}
          </p>
        )}
        {h.pattern_to_reuse && (
          <div className="mt-3 flex items-start gap-2 rounded-xl bg-accent-soft/55 px-3 py-2.5">
            <Lightbulb className="mt-0.5 size-3.5 shrink-0 text-accent" />
            <div className="min-w-0 text-[13px] leading-relaxed">
              <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">可复用句型</span>
              <code className="font-mono text-[12.5px] text-accent-deep">{h.pattern_to_reuse}</code>
            </div>
          </div>
        )}
      </CardShell>
    )
  }

  if (module === 'culture') {
    const c = item as CultureItem
    const inTranscript = c.grounding === 'in_transcript'
    return (
      <CardShell {...shellProps}>
        <div className="flex flex-wrap items-center gap-2 pr-8">
          <h4 className="font-serif text-[19px] font-semibold leading-snug tracking-tight text-ink">{c.title}</h4>
          <Badge variant={inTranscript ? 'moss' : 'amber'} className="font-normal">
            {inTranscript ? '原文提及' : '背景知识'}
          </Badge>
        </div>
        {c.quote && <Quote text={c.quote} className="mt-3" />}
        <div className="mt-3 space-y-2">
          {zh && c.background_zh && <p className="text-[14px] leading-7 text-ink">{c.background_zh}</p>}
          {en && c.background_en && <p className="font-serif text-sm italic leading-7 text-ink-soft">{c.background_en}</p>}
        </div>
        {zh && c.why_it_matters_zh && (
          <p className="mt-3 text-[13px] leading-relaxed text-ink-soft">
            <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">为什么重要</span>
            {c.why_it_matters_zh}
          </p>
        )}
        {c.related_terms?.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {c.related_terms.map((term) => (
              <Badge key={term} variant="neutral" className="font-mono font-normal">
                {term}
              </Badge>
            ))}
          </div>
        )}
      </CardShell>
    )
  }

  // practice
  const p = item as PracticeItem
  const kindLabel: Record<string, string> = {
    ielts_part1: 'IELTS Part 1',
    ielts_part2: 'IELTS Part 2',
    ielts_part3: 'IELTS Part 3',
    retell: '复述 Retell',
  }
  const words = p.sample_answer_en ? p.sample_answer_en.trim().split(/\s+/).length : 0
  return (
    <CardShell {...shellProps}>
      <div className="flex flex-wrap items-center gap-2 pr-8">
        <Badge variant="accent" className="font-medium">
          {kindLabel[p.kind] || p.kind}
        </Badge>
      </div>
      <h4 className="mt-2 pr-8 font-serif text-[18px] font-semibold leading-snug text-ink">{p.question_en}</h4>
      {zh && p.question_zh && <p className="mt-1.5 text-sm leading-relaxed text-ink-soft">{p.question_zh}</p>}
      {p.target_expressions?.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium uppercase tracking-wider text-ink-faint">目标表达</span>
          {p.target_expressions.map((expr) => (
            <Badge key={expr} variant="outline" className="bg-paper/60 font-normal">
              {expr}
            </Badge>
          ))}
        </div>
      )}
      {zh && p.tips_zh && (
        <p className="mt-3 text-[13px] leading-relaxed text-ink-soft">
          <span className="mr-1.5 text-[11px] font-medium uppercase tracking-wider text-ink-faint">作答思路</span>
          {p.tips_zh}
        </p>
      )}
      {p.sample_answer_en && (
        <div className="mt-3 rounded-xl border border-line/80 bg-paper/60 p-3.5">
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[11px] font-medium uppercase tracking-[0.14em] text-ink-faint">参考回答</span>
            <span className="font-mono text-[10.5px] text-ink-faint">{words} words</span>
          </div>
          <p className="font-serif text-[15px] leading-7 text-ink/90">{p.sample_answer_en}</p>
        </div>
      )}
    </CardShell>
  )
}
