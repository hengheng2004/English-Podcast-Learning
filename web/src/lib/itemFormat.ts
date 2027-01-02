import type { ExcerptItem } from '@/types'

type AnyRecord = Record<string, any>

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

function push(lines: string[], label: string, value: unknown) {
  const v = text(value)
  if (v) lines.push(`${label}：${v}`)
}

function joinLines(lines: string[]): string {
  return lines.filter((line) => line.trim().length > 0).join('\n')
}

/** Plain-text version of a full note card (used by the per-card copy button). */
export function formatItemForCopy(module: string, item: AnyRecord): string {
  const lines: string[] = []
  if (module === 'vocabulary') {
    const head = [text(item.word), text(item.phonetic), text(item.pos)].filter(Boolean).join(' ')
    if (head) lines.push(head)
    if (text(item.exam_tag)) lines.push(`标签：${text(item.exam_tag)}`)
    push(lines, '释义', item.meaning_zh)
    push(lines, 'EN', item.meaning_en)
    push(lines, '用法', item.usage_note)
    push(lines, '原文', item.quote)
  } else if (module === 'phrases') {
    if (text(item.phrase)) lines.push(text(item.phrase))
    push(lines, '释义', item.meaning_zh)
    push(lines, 'EN', item.meaning_en)
    push(lines, '用法', item.usage_note)
    push(lines, '原文', item.quote)
  } else if (module === 'expressions') {
    const head = [text(item.expression), text(item.register) ? `[${text(item.register)}]` : '']
      .filter(Boolean)
      .join(' ')
    if (head) lines.push(head)
    push(lines, '字面', item.literal)
    push(lines, '释义', item.meaning_zh)
    push(lines, 'EN', item.meaning_en)
    push(lines, '为什么地道', item.why_natural)
    push(lines, '迁移复用', item.reuse_tip)
    push(lines, '原文', item.quote)
  } else if (module === 'hard_sentences') {
    push(lines, '原句', item.quote)
    push(lines, '翻译', item.translation_zh)
    const structure = item.structure || {}
    if (text(structure.main_clause)) lines.push(`主干：${text(structure.main_clause)}`)
    for (const clause of structure.clauses || []) {
      if (text(clause)) lines.push(`从句/非谓语：${text(clause)}`)
    }
    for (const modifier of structure.modifiers || []) {
      if (text(modifier)) lines.push(`修饰：${text(modifier)}`)
    }
    push(lines, '要点', item.breakdown_zh)
    push(lines, '可复用句型', item.pattern_to_reuse)
  } else if (module === 'culture') {
    if (text(item.title)) lines.push(text(item.title))
    push(lines, '原文', item.quote)
    push(lines, '背景', item.background_zh)
    push(lines, 'EN', item.background_en)
    push(lines, '为什么重要', item.why_it_matters_zh)
    if (Array.isArray(item.related_terms) && item.related_terms.length) {
      lines.push(`相关词：${item.related_terms.map(text).filter(Boolean).join(', ')}`)
    }
  } else if (module === 'practice') {
    push(lines, '题目', item.question_en)
    push(lines, '中文', item.question_zh)
    if (Array.isArray(item.target_expressions) && item.target_expressions.length) {
      lines.push(`目标表达：${item.target_expressions.map(text).filter(Boolean).join(', ')}`)
    }
    push(lines, '作答思路', item.tips_zh)
    push(lines, '参考回答', item.sample_answer_en)
  } else {
    for (const key of ['word', 'phrase', 'expression', 'quote', 'meaning_zh', 'translation_zh']) {
      if (text(item[key])) lines.push(text(item[key]))
    }
  }
  return joinLines(lines)
}

export function formatExcerptForCopy(excerpt: Pick<ExcerptItem, 'original_text' | 'translation'>): string {
  return joinLines([excerpt.original_text.trim(), excerpt.translation.trim()])
}

/** Plain-text version of a Review-page flashcard (front term + back detail). */
export function formatFavoriteForCopy(favorite: { front: string; back?: string | null }): string {
  return joinLines([favorite.front.trim(), (favorite.back || '').trim()])
}
