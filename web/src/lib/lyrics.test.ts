import { describe, expect, it } from 'vitest'
import { buildWordTokens, findCueIndexAt, findWordIndexAt } from './lyrics'
import type { Cue, Word } from '@/types'

function makeCue(text: string, words: Word[], start = 0, end = 1000, id = 'c001', index = 1): Cue {
  return { id, index, start_ms: start, end_ms: end, duration_ms: end - start, text, words }
}

const CUES: Cue[] = [
  makeCue('One.', [{ text: 'One.', start_ms: 0, end_ms: 500 }], 0, 500, 'c001', 1),
  makeCue('Two.', [{ text: 'Two.', start_ms: 1000, end_ms: 1500 }], 1000, 1500, 'c002', 2),
  makeCue('Three.', [{ text: 'Three.', start_ms: 2000, end_ms: 3000 }], 2000, 3000, 'c003', 3),
]

describe('findCueIndexAt', () => {
  it('returns -1 for empty input', () => {
    expect(findCueIndexAt([], 0)).toBe(-1)
  })
  it('clamps before the first cue and after the last cue', () => {
    expect(findCueIndexAt(CUES, -100)).toBe(0)
    expect(findCueIndexAt(CUES, 999999)).toBe(2)
  })
  it('finds the last cue whose start is <= t (including gaps)', () => {
    expect(findCueIndexAt(CUES, 0)).toBe(0)
    expect(findCueIndexAt(CUES, 499)).toBe(0)
    expect(findCueIndexAt(CUES, 800)).toBe(0) // gap between cues keeps previous highlighted
    expect(findCueIndexAt(CUES, 1000)).toBe(1)
    expect(findCueIndexAt(CUES, 1999)).toBe(1)
    expect(findCueIndexAt(CUES, 2000)).toBe(2)
    expect(findCueIndexAt(CUES, 2500)).toBe(2)
  })
  it('handles large cue lists consistently with a linear scan', () => {
    const many: Cue[] = Array.from({ length: 500 }, (_, i) =>
      makeCue(`cue ${i}`, [], i * 1000, i * 1000 + 800, `c${i}`, i + 1),
    )
    for (const ms of [0, 1, 999, 1000, 250500, 498999, 499000, 600000]) {
      const expected = Math.min(499, Math.max(0, Math.floor(ms / 1000)))
      expect(findCueIndexAt(many, ms)).toBe(expected)
    }
  })
})

describe('findWordIndexAt', () => {
  const words: Word[] = [
    { text: 'Hello', start_ms: 0, end_ms: 300 },
    { text: 'big', start_ms: 300, end_ms: 600 },
    { text: 'world.', start_ms: 600, end_ms: 1000 },
  ]
  it('returns -1 before the first word or when empty', () => {
    expect(findWordIndexAt([], 100)).toBe(-1)
    expect(findWordIndexAt(words, -1)).toBe(-1)
  })
  it('finds the active word, clamping after the last', () => {
    expect(findWordIndexAt(words, 0)).toBe(0)
    expect(findWordIndexAt(words, 299)).toBe(0)
    expect(findWordIndexAt(words, 300)).toBe(1)
    expect(findWordIndexAt(words, 700)).toBe(2)
    expect(findWordIndexAt(words, 5000)).toBe(2)
  })
})

describe('buildWordTokens', () => {
  it('rebuilds spaced Latin text including punctuation tokens', () => {
    const cue = makeCue(
      'Welcome back to the podcast.',
      [
        { text: 'Welcome', start_ms: 0, end_ms: 100 },
        { text: 'back', start_ms: 100, end_ms: 200 },
        { text: 'to', start_ms: 200, end_ms: 250 },
        { text: 'the', start_ms: 250, end_ms: 300 },
        { text: 'podcast.', start_ms: 300, end_ms: 500 },
      ],
      0,
      500,
    )
    const tokens = buildWordTokens(cue)
    expect(tokens?.map((t) => `${t.sep}${t.text}`)).toEqual([
      'Welcome',
      ' back',
      ' to',
      ' the',
      ' podcast.',
    ])
  })

  it('does not insert spaces around CJK characters or full-width punctuation', () => {
    const cue = makeCue(
      '欢迎回到播客。今天聊AI。',
      [
        { text: '欢', start_ms: 0, end_ms: 50 },
        { text: '迎', start_ms: 50, end_ms: 100 },
        { text: '回到', start_ms: 100, end_ms: 200 },
        { text: '播客', start_ms: 200, end_ms: 300 },
        { text: '。', start_ms: 300, end_ms: 320 },
        { text: '今天', start_ms: 320, end_ms: 400 },
        { text: '聊', start_ms: 400, end_ms: 450 },
        { text: 'AI', start_ms: 450, end_ms: 600 },
        { text: '。', start_ms: 600, end_ms: 620 },
      ],
      0,
      620,
    )
    const tokens = buildWordTokens(cue)
    expect(tokens).not.toBeNull()
    expect(tokens!.map((t) => t.text).join('')).toBe('欢迎回到播客。今天聊AI。')
    expect(tokens!.every((t) => t.sep === '')).toBe(true)
  })

  it('returns null when tokens cannot reproduce the cue text', () => {
    const cue = makeCue('Something else entirely.', [{ text: 'Mismatch', start_ms: 0, end_ms: 100 }])
    expect(buildWordTokens(cue)).toBeNull()
    expect(buildWordTokens(makeCue('No words', []))).toBeNull()
  })
})
