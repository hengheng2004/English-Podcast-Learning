import { describe, expect, it } from 'vitest'
import { resolveSelectionQuote } from './selection'
import type { Cue } from '@/types'

function cue(text: string, index = 1): Cue {
  return { id: `c${index}`, index, start_ms: 0, end_ms: 1000, duration_ms: 1000, text, words: [] }
}

describe('resolveSelectionQuote', () => {
  it('accepts a verbatim fragment of the cue', () => {
    expect(resolveSelectionQuote(cue('Once you get the hang of it, it feels easy.'), 'get the hang of it')).toBe(
      'get the hang of it',
    )
  })
  it('collapses whitespace and NBSP from DOM selections', () => {
    expect(resolveSelectionQuote(cue('Hello world.'), '  Hello\u00a0\n world.  ')).toBe('Hello world.')
  })
  it('matches case-insensitively but returns the selected fragment', () => {
    expect(resolveSelectionQuote(cue('Hello world.'), 'HELLO')).toBe('HELLO')
  })
  it('strips the leading line index when a selection includes it', () => {
    expect(resolveSelectionQuote(cue('Hello world.', 1), '01Hello world.')).toBe('Hello world.')
    expect(resolveSelectionQuote(cue('Hello world.', 12), '12 Hello world.')).toBe('Hello world.')
  })
  it('rejects empty or unrelated text', () => {
    expect(resolveSelectionQuote(cue('Hello world.'), '   ')).toBeNull()
    expect(resolveSelectionQuote(cue('Hello world.'), 'not in this cue')).toBeNull()
  })
  it('does not strip a legitimate leading number', () => {
    expect(resolveSelectionQuote(cue('2024 was a big year.', 1), '2024 was a big')).toBe('2024 was a big')
  })
})
