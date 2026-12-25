import type { Cue, Word } from '@/types'

/** Index of the last cue whose start_ms <= ms (clamped to [0, n-1]); -1 when empty. */
export function findCueIndexAt(cues: Cue[], ms: number): number {
  const n = cues.length
  if (n === 0) return -1
  if (ms < cues[0].start_ms) return 0
  let lo = 0
  let hi = n - 1
  let ans = 0
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (cues[mid].start_ms <= ms) {
      ans = mid
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  return ans
}

/** Index of the last word whose start_ms <= ms; -1 before the first word. */
export function findWordIndexAt(words: Word[], ms: number): number {
  const n = words.length
  if (n === 0) return -1
  if (ms < words[0].start_ms) return -1
  let lo = 0
  let hi = n - 1
  let ans = 0
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (words[mid].start_ms <= ms) {
      ans = mid
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  return ans
}

export interface WordToken {
  text: string
  sep: string
  start_ms: number
  end_ms: number
}

const NO_SPACE_BEFORE = new Set(".,!?;:%)]}”’》」』）】、。，！？；：…".split(''))
const NO_SPACE_AFTER = new Set("([{‘“《「『（【".split(''))
const CJK_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]/
const WIDE_RE =
  /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe6f\uff00-\uff60\uffe0-\uffe6]/

function isCjkChar(ch: string): boolean {
  return CJK_RE.test(ch)
}
function isWide(ch: string): boolean {
  return WIDE_RE.test(ch)
}

/** Mirrors the backend's join_tokens spacing rules (Latin spaced, CJK/wide unspaced). */
function needsSpace(prev: string, first: string): boolean {
  if (NO_SPACE_BEFORE.has(first)) return false
  if (NO_SPACE_AFTER.has(prev)) return false
  if (isCjkChar(prev) || isCjkChar(first)) return false
  if (isWide(prev) || isWide(first)) return false
  return true
}

function normalize(text: string): string {
  return text.replace(/\s+/g, ' ').trim()
}

/**
 * Build display tokens for word-level highlighting. Returns null when the
 * reconstructed text does not match cue.text, in which case callers should
 * render the plain cue text instead of risking drift.
 */
export function buildWordTokens(cue: Cue): WordToken[] | null {
  if (!cue.words || cue.words.length === 0) return null
  const tokens: WordToken[] = []
  let out = ''
  for (const word of cue.words) {
    const text = (word.text ?? '').trim()
    if (!text) continue
    let sep = ''
    if (out && needsSpace(out[out.length - 1], text[0])) sep = ' '
    out += sep + text
    tokens.push({ text, sep, start_ms: word.start_ms, end_ms: word.end_ms })
  }
  if (tokens.length === 0) return null
  if (normalize(out) !== normalize(cue.text)) return null
  return tokens
}

/** Cue duration in a readable ratio, used for shadowing wait heuristics. */
export function cueDurationMs(cue: Cue): number {
  return Math.max(0, cue.end_ms - cue.start_ms)
}
