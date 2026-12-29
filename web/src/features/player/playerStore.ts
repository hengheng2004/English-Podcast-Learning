import { create } from 'zustand'
import type { Cue } from '@/types'
import { safeStorageGet, safeStorageSet } from '@/lib/utils'
import { PLAYBACK_RATES } from '@/lib/player'

export type RepeatPreset = 1 | 3 | 'infinite'
export type ShadowWaitMode = 'fixed' | 'ratio'
export type ShadowPending = 'replay' | 'next' | 'stop'

export interface ShadowWaitState {
  until: number
  totalMs: number
  waitMs: number
  playsDone: number
  plays: number
  pending: ShadowPending
}

export interface AbLoop {
  aMs: number
  bMs: number
}

interface PlayerPrefs {
  rate: number
  wordHighlight: boolean
  loopRepeat: RepeatPreset
  shadowWaitMode: ShadowWaitMode
  shadowWaitSec: number
  shadowRatio: number
  shadowPlays: number
}

const PREFS_KEY = 'podcast-study:player-prefs'
const DEFAULT_PREFS: PlayerPrefs = {
  rate: 1,
  wordHighlight: false,
  loopRepeat: 3,
  shadowWaitMode: 'fixed',
  shadowWaitSec: 3,
  shadowRatio: 0.8,
  shadowPlays: 1,
}

function loadPrefs(): PlayerPrefs {
  const raw = safeStorageGet(PREFS_KEY)
  if (!raw) return { ...DEFAULT_PREFS }
  try {
    const parsed = JSON.parse(raw) as Partial<PlayerPrefs>
    return {
      rate: (PLAYBACK_RATES as readonly number[]).includes(Number(parsed.rate)) ? Number(parsed.rate) : DEFAULT_PREFS.rate,
      wordHighlight: Boolean(parsed.wordHighlight),
      loopRepeat: parsed.loopRepeat === 1 || parsed.loopRepeat === 3 || parsed.loopRepeat === 'infinite' ? parsed.loopRepeat : DEFAULT_PREFS.loopRepeat,
      shadowWaitMode: parsed.shadowWaitMode === 'ratio' ? 'ratio' : 'fixed',
      shadowWaitSec: Number.isFinite(Number(parsed.shadowWaitSec))
        ? Math.min(10, Math.max(1, Math.round(Number(parsed.shadowWaitSec))))
        : DEFAULT_PREFS.shadowWaitSec,
      shadowRatio: Number.isFinite(Number(parsed.shadowRatio))
        ? Math.min(1.5, Math.max(0.3, Number(parsed.shadowRatio)))
        : DEFAULT_PREFS.shadowRatio,
      shadowPlays: Number(parsed.shadowPlays) === 2 || Number(parsed.shadowPlays) === 3 ? Number(parsed.shadowPlays) : 1,
    }
  } catch {
    return { ...DEFAULT_PREFS }
  }
}

const initialPrefs = loadPrefs()

interface PlayerStore extends PlayerPrefs {
  episodeId: string | null
  cues: Cue[]
  durationMs: number
  isPlaying: boolean
  activeCueIndex: number
  flashCueIndex: number | null
  loopCue: boolean
  loopRemaining: number | 'infinite' | null
  abLoop: AbLoop | null
  shadowing: boolean
  shadowPlaysDone: number
  shadowWait: ShadowWaitState | null
  playbackError: string | null
  selectionMode: boolean

  initEpisode: (episodeId: string, cues: Cue[], durationMs: number) => void
  clearEpisode: () => void
  setCues: (cues: Cue[], durationMs?: number) => void
  setDuration: (durationMs: number) => void
  setPlaying: (playing: boolean) => void
  setActiveCueIndex: (index: number) => void
  flashCue: (index: number | null) => void
  setRate: (rate: number) => void
  toggleWordHighlight: () => void
  setLoopRepeat: (preset: RepeatPreset) => void
  setLoopCue: (enabled: boolean) => void
  setLoopRemaining: (remaining: number | 'infinite' | null) => void
  setAbLoop: (value: AbLoop | null) => void
  setShadowing: (enabled: boolean) => void
  setShadowPlays: (plays: number) => void
  setShadowPlaysDone: (count: number) => void
  setShadowWaitMode: (mode: ShadowWaitMode) => void
  setShadowWaitSec: (seconds: number) => void
  setShadowRatio: (ratio: number) => void
  setShadowWait: (wait: ShadowWaitState | null) => void
  setPlaybackError: (message: string | null) => void
  setSelectionMode: (enabled: boolean) => void
  resetLoopsForSeek: () => void
}

function clonePreset(preset: RepeatPreset): number | 'infinite' {
  return preset === 'infinite' ? 'infinite' : preset
}

export const usePlayerStore = create<PlayerStore>((set, get) => {
  const persistPrefs = () => {
    const s = get()
    const prefs: PlayerPrefs = {
      rate: s.rate,
      wordHighlight: s.wordHighlight,
      loopRepeat: s.loopRepeat,
      shadowWaitMode: s.shadowWaitMode,
      shadowWaitSec: s.shadowWaitSec,
      shadowRatio: s.shadowRatio,
      shadowPlays: s.shadowPlays,
    }
    safeStorageSet(PREFS_KEY, JSON.stringify(prefs))
  }

  return {
    ...initialPrefs,
    episodeId: null,
    cues: [],
    durationMs: 0,
    isPlaying: false,
    activeCueIndex: -1,
    flashCueIndex: null,
    loopCue: false,
    loopRemaining: null,
    abLoop: null,
    shadowing: false,
    shadowPlaysDone: 0,
    shadowWait: null,
    playbackError: null,
    selectionMode: false,

    initEpisode: (episodeId, cues, durationMs) => {
      const s = get()
      set({
        episodeId,
        cues,
        durationMs: durationMs || 0,
        isPlaying: false,
        activeCueIndex: cues.length ? 0 : -1,
        flashCueIndex: null,
        loopCue: false,
        loopRemaining: null,
        abLoop: null,
        shadowing: false,
        shadowPlaysDone: 0,
        shadowWait: null,
        playbackError: null,
        selectionMode: false,
        rate: s.rate,
      })
    },

    clearEpisode: () => {
      set({
        episodeId: null,
        cues: [],
        durationMs: 0,
        isPlaying: false,
        activeCueIndex: -1,
        flashCueIndex: null,
        loopCue: false,
        loopRemaining: null,
        abLoop: null,
        shadowing: false,
        shadowPlaysDone: 0,
        shadowWait: null,
        playbackError: null,
        selectionMode: false,
      })
    },

    setCues: (cues, durationMs) =>
      set((state) => ({
        cues,
        durationMs: durationMs && durationMs > 0 ? durationMs : state.durationMs,
        activeCueIndex:
          state.activeCueIndex < 0 && cues.length > 0
            ? 0
            : Math.min(Math.max(state.activeCueIndex, 0), Math.max(cues.length - 1, 0)),
      })),

    setDuration: (durationMs) => set({ durationMs }),
    setPlaying: (isPlaying) => set({ isPlaying }),
    setActiveCueIndex: (index) => set({ activeCueIndex: index }),
    flashCue: (index) => set({ flashCueIndex: index }),

    setRate: (rate) => {
      set({ rate })
      persistPrefs()
    },
    toggleWordHighlight: () => {
      set((s) => ({ wordHighlight: !s.wordHighlight }))
      persistPrefs()
    },

    setLoopRepeat: (preset) => {
      set((s) => ({
        loopRepeat: preset,
        loopRemaining: s.loopCue || s.abLoop ? clonePreset(preset) : s.loopRemaining,
      }))
      persistPrefs()
    },

    setLoopCue: (enabled) => {
      if (enabled) {
        const preset = get().loopRepeat
        set({
          loopCue: true,
          abLoop: null,
          shadowing: false,
          shadowWait: null,
          shadowPlaysDone: 0,
          loopRemaining: clonePreset(preset),
        })
      } else {
        set({ loopCue: false, loopRemaining: null })
      }
    },

    setLoopRemaining: (remaining) => set({ loopRemaining: remaining }),

    setAbLoop: (value) => {
      if (value) {
        set({
          abLoop: value,
          loopCue: false,
          shadowing: false,
          shadowWait: null,
          shadowPlaysDone: 0,
          loopRemaining: clonePreset(get().loopRepeat),
        })
      } else {
        set({ abLoop: null, loopRemaining: null })
      }
    },

    setShadowing: (enabled) => {
      if (enabled) {
        set({
          shadowing: true,
          loopCue: false,
          loopRemaining: null,
          abLoop: null,
          shadowWait: null,
          shadowPlaysDone: 0,
        })
      } else {
        set({ shadowing: false, shadowWait: null, shadowPlaysDone: 0 })
      }
    },

    setShadowPlays: (plays) => {
      set({ shadowPlays: Math.min(3, Math.max(1, Math.round(plays))), shadowPlaysDone: 0 })
      persistPrefs()
    },
    setShadowPlaysDone: (count) => set({ shadowPlaysDone: count }),
    setShadowWaitMode: (mode) => {
      set({ shadowWaitMode: mode })
      persistPrefs()
    },
    setShadowWaitSec: (seconds) => {
      set({ shadowWaitSec: Math.min(10, Math.max(1, Math.round(seconds))) })
      persistPrefs()
    },
    setShadowRatio: (ratio) => {
      set({ shadowRatio: Math.min(1.5, Math.max(0.3, Math.round(ratio * 10) / 10)) })
      persistPrefs()
    },
    setShadowWait: (wait) => set({ shadowWait: wait }),
    setPlaybackError: (message) => {
      if (get().playbackError !== message) set({ playbackError: message })
    },
    setSelectionMode: (enabled) => {
      if (get().selectionMode !== enabled) set({ selectionMode: enabled })
    },

    resetLoopsForSeek: () => {
      const s = get()
      set({
        shadowWait: null,
        shadowPlaysDone: 0,
        loopRemaining: s.loopCue || s.abLoop ? clonePreset(s.loopRepeat) : null,
      })
    },
  }
})
