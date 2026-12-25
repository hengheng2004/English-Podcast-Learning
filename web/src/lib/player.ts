/**
 * Singleton wrapper around a single HTMLAudioElement. React components read
 * live timing from `player.audio.currentTime` inside rAF loops instead of
 * subscribing to every timeupdate (which fires only ~4x per second).
 */

type Listener = () => void

const ENGINE_EVENTS = [
  'play',
  'pause',
  'loadedmetadata',
  'durationchange',
  'canplay',
  'waiting',
  'seeking',
  'seeked',
  'ratechange',
  'ended',
  'error',
  'progress',
  'timeupdate',
]

class PlayerEngine {
  readonly audio: HTMLAudioElement
  private listeners = new Set<Listener>()
  private currentSrc = ''

  constructor() {
    this.audio = new Audio()
    this.audio.preload = 'metadata'
    this.audio.crossOrigin = 'anonymous'
    this.applyPitchPreservation()
    for (const name of ENGINE_EVENTS) {
      this.audio.addEventListener(name, () => this.emit())
    }
  }

  private applyPitchPreservation() {
    const el = this.audio as HTMLAudioElement & {
      preservesPitch?: boolean
      mozPreservesPitch?: boolean
      webkitPreservesPitch?: boolean
    }
    try {
      el.preservesPitch = true
      el.mozPreservesPitch = true
      el.webkitPreservesPitch = true
    } catch {
      /* older browsers */
    }
  }

  on(listener: Listener): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  private emit() {
    for (const listener of this.listeners) listener()
  }

  /** Load a new audio source; keeps playing state when `autoplay` is set. */
  load(src: string | null, opts?: { autoplay?: boolean }) {
    const next = src || ''
    if (next === this.currentSrc) return
    this.currentSrc = next
    this.audio.pause()
    if (next) {
      this.audio.src = next
      this.audio.load()
      if (opts?.autoplay) void this.play()
    } else {
      this.audio.removeAttribute('src')
      this.audio.load()
    }
    this.emit()
  }

  get src(): string {
    return this.currentSrc
  }

  get isPaused(): boolean {
    return this.audio.paused
  }

  get currentMs(): number {
    const t = this.audio.currentTime
    return Number.isFinite(t) ? t * 1000 : 0
  }

  get durationMs(): number {
    const d = this.audio.duration
    return Number.isFinite(d) && d > 0 ? d * 1000 : 0
  }

  get rate(): number {
    return this.audio.playbackRate
  }

  /** Buffered end in ms near the current position (for the progress bar). */
  bufferedEndMs(): number {
    const ranges = this.audio.buffered
    const t = this.audio.currentTime
    let end = 0
    for (let i = 0; i < ranges.length; i += 1) {
      if (ranges.start(i) <= t + 0.25 && ranges.end(i) >= t) {
        end = Math.max(end, ranges.end(i))
      } else if (ranges.start(i) > t && ranges.start(i) - t < 1) {
        end = Math.max(end, ranges.end(i))
      }
    }
    return end * 1000
  }

  seekMs(ms: number) {
    const duration = this.durationMs
    const max = duration > 0 ? duration : Number.MAX_SAFE_INTEGER
    const clamped = Math.min(Math.max(0, ms), Math.max(0, max - 20))
    try {
      this.audio.currentTime = clamped / 1000
    } catch {
      /* not ready yet */
    }
    this.emit()
  }

  async play(): Promise<void> {
    try {
      await this.audio.play()
    } catch {
      /* autoplay restrictions / aborted load: state events handle the rest */
    }
  }

  pause() {
    this.audio.pause()
  }

  setRate(rate: number) {
    this.audio.defaultPlaybackRate = rate
    this.audio.playbackRate = rate
    this.emit()
  }

  setVolume(volume: number) {
    this.audio.volume = Math.min(1, Math.max(0, volume))
  }
}

export const player = new PlayerEngine()
export const PLAYBACK_RATES = [0.5, 0.75, 1, 1.25, 1.5, 2] as const
