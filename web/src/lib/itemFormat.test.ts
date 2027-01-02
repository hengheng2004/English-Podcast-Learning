import { describe, expect, it } from 'vitest'
import { formatExcerptForCopy, formatFavoriteForCopy, formatItemForCopy } from './itemFormat'

describe('formatItemForCopy', () => {
  it('formats a whole vocabulary card', () => {
    const out = formatItemForCopy('vocabulary', {
      word: 'fluency',
      phonetic: '/ˈfluːənsi/',
      pos: 'n.',
      meaning_zh: '流利',
      meaning_en: 'the ability to speak smoothly',
      usage_note: '不可数名词',
      quote: 'fluency was about speed',
    })
    expect(out).toContain('fluency /ˈfluːənsi/ n.')
    expect(out).toContain('释义：流利')
    expect(out).toContain('用法：不可数名词')
    expect(out).toContain('原文：fluency was about speed')
  })
  it('formats hard sentences with structure and patterns', () => {
    const out = formatItemForCopy('hard_sentences', {
      quote: 'This is a test.',
      translation_zh: '这是一个测试。',
      structure: { main_clause: 'This is a test.', clauses: ['that ...'], modifiers: [] },
      breakdown_zh: '主系表',
      pattern_to_reuse: 'This is ...',
    })
    expect(out).toContain('原句：This is a test.')
    expect(out).toContain('主干：This is a test.')
    expect(out).toContain('从句/非谓语：that ...')
    expect(out).toContain('可复用句型：This is ...')
  })
  it('skips empty fields', () => {
    expect(formatItemForCopy('phrases', { phrase: 'get the hang of', meaning_zh: '掌握', quote: '' })).toBe(
      'get the hang of\n释义：掌握',
    )
  })
})

describe('formatExcerptForCopy', () => {
  it('formats original and translation only', () => {
    expect(formatExcerptForCopy({ original_text: 'Hello world.', translation: '你好，世界。' })).toBe(
      'Hello world.\n你好，世界。',
    )
    expect(formatExcerptForCopy({ original_text: 'Only original', translation: '' })).toBe('Only original')
  })
})

describe('formatFavoriteForCopy', () => {
  it('formats the flashcard front and back', () => {
    expect(formatFavoriteForCopy({ front: 'nuance', back: '/ˈnjuːɑːns/ 细微差别；微妙之处' })).toBe(
      'nuance\n/ˈnjuːɑːns/ 细微差别；微妙之处',
    )
  })
  it('omits an empty back side', () => {
    expect(formatFavoriteForCopy({ front: 'Great job.', back: '  ' })).toBe('Great job.')
  })
})
