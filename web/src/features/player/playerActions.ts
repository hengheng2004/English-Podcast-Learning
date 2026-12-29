import { player, PLAYBACK_RATES } from '@/lib/player'
import {
  cancelShadowWait,
  clearWordHighlights,
  finishShadowWaitNow,
  resetLoopProgress,
} from '@/lib/playerRuntime'
import { usePlayerStore } from './playerStore'
import { findCueIndexAt } from '@/lib/lyrics'

let flashTimer: number | null = null
let highlightTimer: number | null = null

export function flashCueLine(index: number | null, duration = 1800) {
  const store = usePlayerStore.getState()
  if (flashTimer !== null) window.clearTimeout(flashTimer)
  store.flashCue(index)
  if (index !== null) {
    flashTimer = window.setTimeout(() => {
      if (usePlayerStore.getState().flashCueIndex === index) {
        usePlayerStore.getState().flashCue(null)
      }
      flashTimer = null
    }, duration)
  }
}

export function seekMs(ms: number) {
  const store = usePlayerStore.getState()
  const duration = store.durationMs || player.durationMs
  const target = Math.min(Math.max(0, ms), Math.max(0, duration))
  // Seeking outside an active A-B loop should break the loop instead of snapping back.
  if (store.abLoop && (target < store.abLoop.aMs - 40 || target > store.abLoop.bMs + 40)) {
    store.setAbLoop(null)
  }
  player.seekMs(target)
  resetLoopProgress()
}

export function seekToCueIndex(
  index: number,
  opts?: { play?: boolean; flash?: boolean; flashDuration?: number },
) {
  const store = usePlayerStore.getState()
  const cue = store.cues[index]
  if (!cue) return
  // Restart from just inside the cue so cue-level boundary triggers fire correctly.
  const target = Math.min(cue.start_ms + 10, Math.max(cue.start_ms, cue.end_ms - 10))
  if (store.abLoop && (target < store.abLoop.aMs - 40 || target > store.abLoop.bMs + 40)) {
    store.setAbLoop(null)
  }
  player.seekMs(target)
  resetLoopProgress()
  store.setActiveCueIndex(index)
  if (opts?.flash) flashCueLine(index, opts.flashDuration ?? 1900)
  if (opts?.play) void player.play()
}

export function seekToCueId(
  cueId: string,
  opts?: { play?: boolean; flash?: boolean },
): boolean {
  const store = usePlayerStore.getState()
  const index = store.cues.findIndex((cue) => cue.id === cueId)
  if (index < 0) return false
  seekToCueIndex(index, opts)
  return true
}

export function togglePlay() {
  const store = usePlayerStore.getState()
  if (store.selectionMode) setSelectionMode(false)
  if (store.shadowWait) {
    // Space during a shadowing pause skips the rest of the wait.
    finishShadowWaitNow()
    return
  }
  if (!store.cues.length && !player.src) return
  if (player.isPaused) void player.play()
  else player.pause()
}

export function setSelectionMode(enabled: boolean) {
  const store = usePlayerStore.getState()
  if (enabled) {
    if (!player.isPaused) player.pause()
    cancelShadowWait()
    store.setSelectionMode(true)
  } else {
    store.setSelectionMode(false)
    if (typeof window !== 'undefined') window.getSelection()?.removeAllRanges()
  }
}

export function toggleSelectionMode() {
  setSelectionMode(!usePlayerStore.getState().selectionMode)
}

export function replayCurrentCue() {
  const store = usePlayerStore.getState()
  const index = Math.max(0, store.activeCueIndex)
  seekToCueIndex(index, { play: true })
}

export function nextCue() {
  const store = usePlayerStore.getState()
  if (!store.cues.length) return
  const current = findCueIndexAt(store.cues, player.currentMs)
  const target = Math.min(store.cues.length - 1, Math.max(0, current) + 1)
  seekToCueIndex(target)
}

export function prevCue() {
  const store = usePlayerStore.getState()
  if (!store.cues.length) return
  const current = Math.max(0, findCueIndexAt(store.cues, player.currentMs))
  const cue = store.cues[current]
  if (current > 0 && player.currentMs - cue.start_ms < 1500) {
    seekToCueIndex(current - 1)
  } else {
    seekToCueIndex(current)
  }
}

export function seekBy(deltaMs: number) {
  seekMs(player.currentMs + deltaMs)
}

export function setRate(rate: number) {
  player.setRate(rate)
  usePlayerStore.getState().setRate(rate)
}

export function stepRate(direction: 1 | -1) {
  const rates = PLAYBACK_RATES as readonly number[]
  const current = usePlayerStore.getState().rate
  let idx = rates.indexOf(current)
  if (idx < 0) idx = rates.indexOf(1)
  const next = Math.min(rates.length - 1, Math.max(0, idx + direction))
  if (rates[next] !== current) setRate(rates[next])
}

export function toggleLoopCue() {
  const store = usePlayerStore.getState()
  if (!store.cues.length) return
  if (store.loopCue) {
    store.setLoopCue(false)
  } else {
    cancelShadowWait()
    store.setLoopCue(true)
  }
}

export function toggleAbLoop() {
  const store = usePlayerStore.getState()
  if (!store.cues.length) return
  if (store.abLoop) {
    store.setAbLoop(null)
    return
  }
  const cue = store.cues[Math.max(0, store.activeCueIndex)] || store.cues[findCueIndexAt(store.cues, player.currentMs)]
  if (!cue) return
  cancelShadowWait()
  store.setAbLoop({ aMs: cue.start_ms, bMs: cue.end_ms })
}

export function setAbPoint(point: 'a' | 'b') {
  const store = usePlayerStore.getState()
  const ab = store.abLoop
  if (!ab) return
  const t = player.currentMs
  if (point === 'a') {
    const a = Math.min(t, ab.bMs - 400)
    if (a >= 0) store.setAbLoop({ aMs: a, bMs: ab.bMs })
  } else {
    const b = Math.max(t, ab.aMs + 400)
    if (b <= store.durationMs) store.setAbLoop({ aMs: ab.aMs, bMs: b })
  }
}

export function toggleShadowing() {
  const store = usePlayerStore.getState()
  if (!store.cues.length) return
  if (store.shadowing) {
    cancelShadowWait()
    store.setShadowing(false)
  } else {
    cancelShadowWait()
    store.setShadowing(true)
    if (player.isPaused) void player.play()
  }
}

export function toggleWordHighlight() {
  const store = usePlayerStore.getState()
  const next = !store.wordHighlight
  store.toggleWordHighlight()
  if (!next) clearWordHighlights()
  if (highlightTimer !== null) {
    window.clearTimeout(highlightTimer)
    highlightTimer = null
  }
}

export function restartCueFromMs(ms: number) {
  // Used by the rAF loop for internal loop/seek operations.
  player.seekMs(ms)
}

export function isAudioPlaying(): boolean {
  return !player.isPaused
}

/** Manual recovery for the "重新加载音频" banner. */
export function retryPlayback() {
  const store = usePlayerStore.getState()
  store.setPlaybackError(null)
  const cueStart = store.cues[Math.max(0, store.activeCueIndex || 0)]?.start_ms ?? 0
  const position = player.currentMs > 300 ? player.currentMs : cueStart
  player.recover(position, true)
}
