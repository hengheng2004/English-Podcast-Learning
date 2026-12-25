import { useEffect } from 'react'
import { player } from '@/lib/player'
import { findCueIndexAt, findWordIndexAt } from '@/lib/lyrics'
import {
  applyWordHighlight,
  clearWordHighlights,
  playerRuntime,
  type ShadowWaitRuntime,
} from '@/lib/playerRuntime'
import { usePlayerStore, type ShadowPending } from './playerStore'

function syncWords(cueIndex: number, t: number, wordHighlight: boolean) {
  if (!wordHighlight) {
    clearWordHighlights()
    return
  }
  const cue = usePlayerStore.getState().cues[cueIndex]
  if (!cue || !cue.words?.length) {
    clearWordHighlights()
    return
  }
  const wordIndex = findWordIndexAt(cue.words, t)
  if (wordIndex < 0) {
    clearWordHighlights()
    return
  }
  applyWordHighlight(cueIndex, wordIndex)
}

function shadowWaitMs(cueDurationMs: number): number {
  const s = usePlayerStore.getState()
  if (s.shadowWaitMode === 'ratio') {
    return Math.min(12000, Math.max(800, Math.round(cueDurationMs * s.shadowRatio)))
  }
  return s.shadowWaitSec * 1000
}

function consumeLoopRemaining(): boolean {
  const s = usePlayerStore.getState()
  const remaining = s.loopRemaining
  if (remaining === 'infinite') return true
  if (typeof remaining === 'number' && remaining > 0) {
    s.setLoopRemaining(remaining - 1)
    return true
  }
  return false
}

/**
 * One requestAnimationFrame loop per episode page that drives:
 *  - active cue tracking (binary search on audio.currentTime)
 *  - direct DOM word highlighting (no React re-render per frame)
 *  - single-cue loop / A-B loop repeat counting
 *  - shadowing mode: pause after each sentence, wait N seconds, replay k times, advance
 */
export function usePlayerLoop(active: boolean) {
  useEffect(() => {
    if (!active) return
    let raf = 0

    const onEngineState = () => {
      const s = usePlayerStore.getState()
      const playing = !player.isPaused
      if (!s.shadowWait && s.isPlaying !== playing) s.setPlaying(playing)
      const d = player.durationMs
      if (d > 0 && Math.abs(d - s.durationMs) > 250) s.setDuration(d)
      const err = player.lastError
      if (s.playbackError !== err) s.setPlaybackError(err)
    }
    const off = player.on(onEngineState)
    const watch = { lastT: -1, lastMove: performance.now(), recoveries: 0, lastRecover: 0 }

    const finishWait = (wait: ShadowWaitRuntime, cueIndex: number) => {
      const s = usePlayerStore.getState()
      const cues = s.cues
      playerRuntime.waiting = null
      s.setShadowWait(null)
      if (wait.pending === 'replay') {
        const cue = cues[cueIndex]
        if (cue) {
          const target = Math.min(cue.start_ms + 10, Math.max(cue.start_ms, cue.end_ms - 10))
          player.seekMs(target)
          void player.play()
        }
        return
      }
      if (wait.pending === 'next') {
        const nextIndex = cueIndex + 1
        const nextCue = cues[nextIndex]
        playerRuntime.shadowPlaysDone = 0
        s.setShadowPlaysDone(0)
        if (nextCue) {
          const target = Math.min(nextCue.start_ms + 10, Math.max(nextCue.start_ms, nextCue.end_ms - 10))
          player.seekMs(target)
          s.setActiveCueIndex(nextIndex)
          void player.play()
        } else {
          player.pause()
        }
        return
      }
      // 'stop' (end of episode)
      playerRuntime.shadowPlaysDone = 0
      s.setShadowPlaysDone(0)
      player.pause()
    }

    const tick = () => {
      raf = requestAnimationFrame(tick)
      const s = usePlayerStore.getState()
      const cues = s.cues
      const t = player.currentMs

      const cueIndex = findCueIndexAt(cues, t)
      if (cueIndex !== s.activeCueIndex) s.setActiveCueIndex(cueIndex)

      const playingNow = !player.isPaused
      if (!playerRuntime.waiting && playingNow !== s.isPlaying) s.setPlaying(playingNow)

      // --- Stall watchdog: media element is "playing" but the clock is frozen --
      // (transient network/disk hiccup, aborted range request, decode stall)
      if (playingNow) {
        const now = performance.now()
        if (Math.abs(t - watch.lastT) > 60) {
          watch.lastT = t
          watch.lastMove = now
          if (watch.recoveries > 0 && now - watch.lastRecover > 15000) watch.recoveries = 0
        } else if (!playerRuntime.waiting && !player.audio.ended) {
          const stalledFor = now - watch.lastMove
          if (stalledFor > 4000 && player.audio.readyState < 3) {
            if (watch.recoveries < 2) {
              watch.recoveries += 1
              watch.lastRecover = now
              watch.lastT = -1
              watch.lastMove = now
              const fallback = (cues[cueIndex]?.start_ms ?? 0) + 10
              player.recover(t > 100 ? t : fallback, true)
              return
            }
            if (s.playbackError !== '音频播放卡住，请点击「重新加载音频」') {
              s.setPlaybackError('音频播放卡住，请点击「重新加载音频」')
            }
          }
        }
      } else {
        watch.lastT = t
        watch.lastMove = performance.now()
      }

      if (cueIndex < 0) return
      const cue = cues[cueIndex]

      // --- Shadowing pause in progress -------------------------------------
      const waiting = playerRuntime.waiting
      if (waiting) {
        if (!s.shadowing) {
          playerRuntime.waiting = null
          s.setShadowWait(null)
        } else {
          syncWords(cueIndex, t, s.wordHighlight)
          if (Date.now() >= waiting.until) finishWait(waiting, cueIndex)
          return
        }
      }

      // --- Shadowing: sentence just ended -> pause & wait ------------------
      if (s.shadowing && playingNow && t >= cue.end_ms - 15 && cue.end_ms > cue.start_ms) {
        player.pause()
        const plays = Math.max(1, s.shadowPlays)
        const playsDone = playerRuntime.shadowPlaysDone + 1
        let pending: ShadowPending = 'stop'
        if (playsDone < plays) pending = 'replay'
        else if (cueIndex + 1 < cues.length) pending = 'next'
        const waitMs = shadowWaitMs(cue.end_ms - cue.start_ms)
        const wait: ShadowWaitRuntime = {
          until: Date.now() + waitMs,
          totalMs: waitMs,
          waitMs,
          playsDone,
          plays,
          pending,
        }
        playerRuntime.waiting = wait
        playerRuntime.shadowPlaysDone = pending === 'replay' ? playsDone : 0
        s.setShadowWait(wait)
        s.setShadowPlaysDone(playsDone)
        s.setPlaying(false)
        syncWords(cueIndex, cue.end_ms, s.wordHighlight)
        return
      }

      // --- A-B loop ---------------------------------------------------------
      if (s.abLoop && !s.shadowing && playingNow) {
        if (t >= s.abLoop.bMs - 15) {
          if (consumeLoopRemaining()) {
            player.seekMs(s.abLoop.aMs + 10)
          } else {
            s.setAbLoop(null)
          }
        }
        syncWords(cueIndex, t, s.wordHighlight)
        return
      }

      // --- Single-cue loop --------------------------------------------------
      if (s.loopCue && !s.shadowing && playingNow) {
        if (t >= cue.end_ms - 15) {
          if (consumeLoopRemaining()) {
            const target = Math.min(cue.start_ms + 10, Math.max(cue.start_ms, cue.end_ms - 10))
            player.seekMs(target)
          } else {
            s.setLoopCue(false)
          }
        }
      }

      syncWords(cueIndex, t, s.wordHighlight)
    }

    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      off()
      clearWordHighlights()
    }
  }, [active])
}
