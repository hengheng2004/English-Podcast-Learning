/**
 * Singleton wrapper around a single HTMLAudioElement. React components read
 * live timing from `player.audio.currentTime` inside rAF loops instead of
 * subscribing to every timeupdate (which fires only ~4x per second).
 *
 * Playback robustness:
 * - tracks load/decode errors and exposes a readable message via `lastError`
 * - `recover(positionMs)` reloads the same source and resumes at the previous
 *   position (used by the stall watchdog and the "重新加载音频" button)
 * - failed initial loads that were caused by a transient error are retried once
 */

type Listener = () => void

const ENGINE_EVENTS = [
  'play',
  'pause',
  'loadedmetadata',
  'durationchange',
  'canplay',
  'canplaythrough',
  'waiting',
  'stalled',
  'seeking',
  'seeked',
  'ratechange',
  'ended',
  'error',
  'progress',
  'timeupdate',
  'emptied',
]

class PlayerEngine {
  readonly audio: HTMLAudioElement
  private listeners = new Set<Listener>()
  private currentSrc = ''
  private pendingSeekMs: number | null = null
  private wantPlaying = false
  private playFailure: string | null = null
  private lastAutoRecoverAt = 0
  private recoverTimer: number | null = null

  constructor() {
    this.audio = new Audio()
    this.audio.preload = 'auto'
    this.audio.crossOrigin = 'anonymous'
    this.applyPitchPreservation()
    for (const name of ENGINE_EVENTS) {
      this.audio.addEventListener(name, () => this.handleEvent(name))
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

  private handleEvent(name: string) {
    if (name === 'loadedmetadata') {
      if (this.pendingSeekMs !== null) {
        const target = this.pendingSeekMs
        this.pendingSeekMs = null
        const duration = Number.isFinite(this.audio.duration) ? this.audio.duration : 0
        const seconds = Math.max(0, Math.min(target / 1000, Math.max(0, duration - 0.05)))
        try {
          this.audio.currentTime = seconds
        } catch {
          /* ignore */
        }
      }
      if (this.wantPlaying) void this.audio.play().catch(() => undefined)
    } else if (name === 'play' || name === 'playing') {
      this.playFailure = null
    } else if (name === 'error') {
      this.scheduleAutoRecover()
    }
    this.emit()
  }

  /** Retry once when a transient load error interrupts playback the user asked for. */
  private scheduleAutoRecover() {
    if (!this.wantPlaying || !this.currentSrc) return
    const now = Date.now()
    if (now - this.lastAutoRecoverAt < 8000) return
    this.lastAutoRecoverAt = now
    const position = this.currentMs
    if (this.recoverTimer !== null) window.clearTimeout(this.recoverTimer)
    this.recoverTimer = window.setTimeout(() => {
      this.recoverTimer = null
      if (this.currentSrc && this.currentSrc === this.src) this.recover(position, this.wantPlaying)
    }, 350)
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
    this.pendingSeekMs = null
    this.wantPlaying = false
    this.playFailure = null
    if (this.recoverTimer !== null) {
      window.clearTimeout(this.recoverTimer)
      this.recoverTimer = null
    }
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

  /**
   * Reload the current source from scratch and resume at `positionMs`.
   * Recovers from decode errors, network hiccups and stalled media elements.
   */
  recover(positionMs: number, resume = true) {
    if (!this.currentSrc) return
    this.pendingSeekMs = Math.max(0, positionMs)
    this.wantPlaying = resume
    this.playFailure = null
    this.lastAutoRecoverAt = Date.now()
    if (this.recoverTimer !== null) {
      window.clearTimeout(this.recoverTimer)
      this.recoverTimer = null
    }
    try {
      this.audio.pause()
      this.audio.src = this.currentSrc
      this.audio.load()
    } catch {
      /* ignore */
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

  /** Human-readable playback error (media element error or rejected play()). */
  get lastError(): string | null {
    return this.describeError() || this.playFailure
  }

  private describeError(): string | null {
    const err = this.audio.error
    if (!err) return null
    switch (err.code) {
      case 1:
        return '音频加载被中断'
      case 2:
        return '音频加载失败（网络或读取错误）'
      case 3:
        return '音频解码失败'
      case 4:
        return '音频格式不受支持或文件无法读取'
      default:
        return '音频播放出错'
    }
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
    if (!this.currentSrc) return
    this.wantPlaying = true
    this.playFailure = null
    // If the element is in an error state, recover to the last position first.
    if (this.audio.error) {
      this.recover(this.currentMs, true)
      return
    }
    try {
      await this.audio.play()
      this.emit()
    } catch (err) {
      const name = (err as { name?: string } | null)?.name || ''
      if (name === 'AbortError') return
      if (name === 'NotAllowedError') {
        this.wantPlaying = false
        this.playFailure = '浏览器阻止了播放，请再点一次播放按钮'
        this.emit()
        return
      }
      // NotSupportedError / NotReadableError / unknown: try a full reload once.
      if (this.currentSrc) this.recover(this.currentMs, true)
    }
  }

  pause() {
    this.wantPlaying = false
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
