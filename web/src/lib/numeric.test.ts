import { describe, expect, it } from 'vitest'
import {
  clampNumeric,
  formatNumericValue,
  parseNumericDraft,
  resolveNumericCommit,
} from './numeric'

describe('parseNumericDraft', () => {
  it('parses integers and rejects decimals / garbage', () => {
    expect(parseNumericDraft('60')).toBe(60)
    expect(parseNumericDraft(' 12 ')).toBe(12)
    expect(parseNumericDraft('060')).toBe(60)
    expect(parseNumericDraft('-3')).toBe(-3)
    expect(parseNumericDraft('1.5')).toBeNull()
    expect(parseNumericDraft('abc')).toBeNull()
    expect(parseNumericDraft('')).toBeNull()
    expect(parseNumericDraft('  ')).toBeNull()
  })

  it('allows intermediate decimal forms while typing floats', () => {
    expect(parseNumericDraft('0.', false)).toBe(0)
    expect(parseNumericDraft('.5', false)).toBe(0.5)
    expect(parseNumericDraft('0.75', false)).toBe(0.75)
    expect(parseNumericDraft('0.7', false)).toBe(0.7)
    expect(parseNumericDraft('0.7.1', false)).toBeNull()
    expect(parseNumericDraft('1e2', false)).toBeNull()
    expect(parseNumericDraft('', false)).toBeNull()
  })
})

describe('formatNumericValue', () => {
  it('drops floating point noise', () => {
    expect(formatNumericValue(0.1 + 0.2)).toBe('0.3')
    expect(formatNumericValue(16.0)).toBe('16')
    expect(formatNumericValue(1024)).toBe('1024')
    expect(formatNumericValue(Number.NaN)).toBe('')
  })
})

describe('resolveNumericCommit', () => {
  it('accepts in-range drafts without clamping early', () => {
    expect(resolveNumericCommit('12', 20, 1, 60)).toEqual({ display: '12', value: 12, changed: true })
    expect(resolveNumericCommit('20', 20, 1, 60)).toEqual({ display: '20', value: 20, changed: false })
  })

  it('clamps only on commit, at the bounds', () => {
    expect(resolveNumericCommit('600', 20, 1, 60)).toMatchObject({ display: '60', value: 60, changed: true })
    expect(resolveNumericCommit('0', 20, 1, 60)).toMatchObject({ display: '1', value: 1, changed: true })
    expect(resolveNumericCommit('99999', 1024, 1, 4096)).toMatchObject({ display: '4096', value: 4096 })
    expect(resolveNumericCommit('0.7', 0.3, 0, 2, false)).toEqual({ display: '0.7', value: 0.7, changed: true })
  })

  it('reverts empty or invalid drafts to the previous value', () => {
    expect(resolveNumericCommit('', 20, 1, 60)).toEqual({ display: '20', value: 20, changed: false })
    expect(resolveNumericCommit('abc', 20, 1, 60)).toEqual({ display: '20', value: 20, changed: false })
    // previously-typed drafts like "1." are not valid integers
    expect(resolveNumericCommit('1.', 20, 1, 60)).toEqual({ display: '20', value: 20, changed: false })
  })

  it('clampNumeric is a plain min/max clamp', () => {
    expect(clampNumeric(5, 1, 60)).toBe(5)
    expect(clampNumeric(100, 1, 60)).toBe(60)
    expect(clampNumeric(-2, 1, 60)).toBe(1)
  })
})
