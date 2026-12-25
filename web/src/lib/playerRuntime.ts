/**
 * Non-React runtime state shared between the rAF loop, the lyrics DOM refs and
 * control handlers. Kept outside zustand so 60fps updates never trigger renders.
 */

import { usePlayerStore, type ShadowWaitState } from '@/features/player/playerStore'

export interface ShadowWaitRuntime extends ShadowWaitState {}

export const playerRuntime: {
  shadowPlaysDone: number
  waiting: ShadowWaitRuntime | null
  wordCueIndex: number
  wordIndex: number
} = {
  shadowPlaysDone: 0,
  waiting: null,
  wordCueIndex: -1,
  wordIndex: -1,
}

/** DOM refs registered by LyricsView so the rAF loop can toggle word classes directly. */
export const lyricsDom: {
  viewport: HTMLDivElement | null
  track: HTMLDivElement | null
  lineEls: Array<HTMLButtonElement | null>
  wordEls: Array<Array<HTMLSpanElement | null>>
} = {
  viewport: null,
  track: null,
  lineEls: [],
  wordEls: [],
}

/** Cancel a pending shadowing pause (user seeked / toggled mode). */
export function cancelShadowWait(): void {
  playerRuntime.waiting = null
  const store = usePlayerStore.getState()
  if (store.shadowWait) store.setShadowWait(null)
}

/** End the current shadowing pause immediately (Space pressed during a pause). */
export function finishShadowWaitNow(): void {
  if (playerRuntime.waiting) playerRuntime.waiting.until = 0
}

/** Reset per-segment progress after a manual seek. */
export function resetLoopProgress(): void {
  playerRuntime.waiting = null
  playerRuntime.shadowPlaysDone = 0
  const store = usePlayerStore.getState()
  store.resetLoopsForSeek()
}

/** Clear all `.is-sung` word classes (used when words should not be highlighted). */
export function clearWordHighlights(): void {
  const cueIndex = playerRuntime.wordCueIndex
  if (cueIndex >= 0) {
    const words = lyricsDom.wordEls[cueIndex]
    if (words) {
      for (const el of words) el?.classList.remove('is-sung')
    }
  }
  playerRuntime.wordCueIndex = -1
  playerRuntime.wordIndex = -1
}

/** Apply `.is-sung` incrementally for the active cue's words. */
export function applyWordHighlight(cueIndex: number, wordIndex: number): void {
  const words = lyricsDom.wordEls[cueIndex]
  if (!words) return
  if (playerRuntime.wordCueIndex !== cueIndex) {
    const prev = playerRuntime.wordCueIndex
    if (prev >= 0 && lyricsDom.wordEls[prev]) {
      for (const el of lyricsDom.wordEls[prev]!) el?.classList.remove('is-sung')
    }
    playerRuntime.wordCueIndex = cueIndex
    playerRuntime.wordIndex = -1
  }
  const previous = playerRuntime.wordIndex
  if (previous === wordIndex) return
  if (wordIndex > previous) {
    for (let i = Math.max(0, previous + 1); i <= wordIndex; i += 1) {
      words[i]?.classList.add('is-sung')
    }
  } else {
    for (let i = wordIndex + 1; i < words.length; i += 1) {
      words[i]?.classList.remove('is-sung')
    }
  }
  playerRuntime.wordIndex = wordIndex
}
