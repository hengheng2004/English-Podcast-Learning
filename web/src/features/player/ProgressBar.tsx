import { useEffect, useRef, useState } from 'react'
import { clamp, cn, formatTime } from '@/lib/utils'
import { player } from '@/lib/player'
import { usePlayerStore } from './playerStore'
import { seekMs } from './playerActions'

/**
 * Custom progress bar: played / buffered / cue ticks / A-B markers,
 * hover time preview and pointer dragging. The fill and time label update
 * through refs in rAF so playback never re-renders the tree.
 */
export function ProgressBar() {
  const durationMs = usePlayerStore((s) => s.durationMs)
  const cues = usePlayerStore((s) => s.cues)
  const abLoop = usePlayerStore((s) => s.abLoop)

  const barRef = useRef<HTMLDivElement>(null)
  const playedRef = useRef<HTMLDivElement>(null)
  const bufferedRef = useRef<HTMLDivElement>(null)
  const thumbRef = useRef<HTMLDivElement>(null)
  const currentLabelRef = useRef<HTMLSpanElement>(null)
  const dragMsRef = useRef<number | null>(null)
  const lastPaintRef = useRef({ played: -1, buffered: -1, label: '' })

  const [dragging, setDragging] = useState(false)
  const [hover, setHover] = useState<{ x: number; ms: number } | null>(null)
  const [dragMs, setDragMs] = useState<number | null>(null)

  const durationRef = useRef(durationMs)
  durationRef.current = durationMs

  useEffect(() => {
    let raf = 0
    const paint = () => {
      raf = requestAnimationFrame(paint)
      const duration = durationRef.current
      if (duration <= 0) return
      const drag = dragMsRef.current
      const ms = drag !== null ? drag : player.currentMs
      const playedPct = clamp((ms / duration) * 100, 0, 100)
      const bufferedPct = clamp((Math.max(ms, player.bufferedEndMs()) / duration) * 100, 0, 100)
      const last = lastPaintRef.current
      if (Math.abs(playedPct - last.played) > 0.03) {
        last.played = playedPct
        if (playedRef.current) playedRef.current.style.width = `${playedPct}%`
        if (thumbRef.current) thumbRef.current.style.left = `${playedPct}%`
      }
      if (Math.abs(bufferedPct - last.buffered) > 0.1) {
        last.buffered = bufferedPct
        if (bufferedRef.current) bufferedRef.current.style.width = `${bufferedPct}%`
      }
      const label = formatTime(ms)
      if (label !== last.label) {
        last.label = label
        if (currentLabelRef.current) currentLabelRef.current.textContent = label
      }
    }
    raf = requestAnimationFrame(paint)
    return () => cancelAnimationFrame(raf)
  }, [])

  const msFromClientX = (clientX: number): number => {
    const rect = barRef.current?.getBoundingClientRect()
    const duration = durationRef.current
    if (!rect || rect.width <= 0 || duration <= 0) return 0
    const ratio = clamp((clientX - rect.left) / rect.width, 0, 1)
    return ratio * duration
  }

  const handlePointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (durationMs <= 0 || event.button !== 0) return
    event.currentTarget.setPointerCapture(event.pointerId)
    const ms = msFromClientX(event.clientX)
    dragMsRef.current = ms
    setDragMs(ms)
    setDragging(true)
    setHover(null)
  }

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (durationMs <= 0) return
    const ms = msFromClientX(event.clientX)
    if (dragging) {
      dragMsRef.current = ms
      setDragMs(ms)
    } else {
      const rect = barRef.current?.getBoundingClientRect()
      setHover({ x: rect ? event.clientX - rect.left : 0, ms })
    }
  }

  const finishDrag = (event: React.PointerEvent<HTMLDivElement>, commit: boolean) => {
    if (!dragging) return
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
    const target = dragMsRef.current
    dragMsRef.current = null
    setDragging(false)
    setDragMs(null)
    if (commit && target !== null) seekMs(target)
  }

  const pct = (ms: number) => (durationMs > 0 ? clamp((ms / durationMs) * 100, 0, 100) : 0)
  // Avoid thousands of tick nodes (and a crowded bar) on long transcripts.
  const tickStep = cues.length > 160 ? Math.ceil(cues.length / 160) : 1
  const ticks = cues.filter((_, index) => index % tickStep === 0)

  return (
    <div className="w-full">
      <div
        ref={barRef}
        role="slider"
        tabIndex={-1}
        aria-label="播放进度"
        aria-valuemin={0}
        aria-valuemax={Math.round(durationMs)}
        aria-valuenow={Math.round(dragMs ?? 0)}
        className="group relative h-5 w-full cursor-pointer touch-none select-none"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={(event) => finishDrag(event, true)}
        onPointerCancel={(event) => finishDrag(event, false)}
        onPointerLeave={() => setHover(null)}
      >
        <div className="absolute inset-x-0 top-1/2 h-[3px] -translate-y-1/2 overflow-hidden rounded-full bg-white/15">
          <div ref={bufferedRef} className="absolute inset-y-0 left-0 bg-white/15" style={{ width: '0%' }} />
          <div ref={playedRef} className="absolute inset-y-0 left-0 bg-gradient-to-r from-[#f0a868] to-[#f9c78a]" style={{ width: '0%' }} />
        </div>

        {ticks.map((cue) => (
          <span
            key={cue.id}
            aria-hidden
            className="pointer-events-none absolute top-1/2 h-[5px] w-px -translate-y-1/2 bg-white/25"
            style={{ left: `${pct(cue.start_ms)}%` }}
          />
        ))}

        {abLoop && durationMs > 0 && (
          <>
            <div
              aria-hidden
              className="pointer-events-none absolute top-1/2 h-[7px] -translate-y-1/2 rounded-full bg-[#f7bd78]/35"
              style={{ left: `${pct(abLoop.aMs)}%`, width: `${Math.max(0, pct(abLoop.bMs) - pct(abLoop.aMs))}%` }}
            />
            <span
              aria-hidden
              className="pointer-events-none absolute top-1/2 h-3 w-0.5 -translate-y-1/2 rounded bg-[#f7bd78]"
              style={{ left: `${pct(abLoop.aMs)}%` }}
            />
            <span
              aria-hidden
              className="pointer-events-none absolute top-1/2 h-3 w-0.5 -translate-y-1/2 rounded bg-[#f7bd78]"
              style={{ left: `${pct(abLoop.bMs)}%` }}
            />
          </>
        )}

        <div
          ref={thumbRef}
          aria-hidden
          className={cn(
            'pointer-events-none absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#fff8ec] shadow-[0_0_0_4px_rgba(255,248,236,0.13)] transition-transform duration-150',
            (hover || dragging) && 'scale-125',
          )}
          style={{ left: '0%' }}
        />

        {hover && !dragging && durationMs > 0 && (
          <div
            className="pointer-events-none absolute -top-8 z-10 -translate-x-1/2 rounded-lg bg-[#fff6e8] px-2 py-0.5 font-mono text-[11px] font-medium text-[#2a2017] shadow-lg"
            style={{ left: clamp(hover.x, 18, (barRef.current?.clientWidth ?? 0) - 18) }}
          >
            {formatTime(hover.ms)}
          </div>
        )}
      </div>
      <div className="mt-0.5 flex items-center justify-between font-mono text-[11px] tabular-nums tracking-wide text-white/55">
        <span ref={currentLabelRef} data-testid="current-time">0:00</span>
        <span>{formatTime(durationMs)}</span>
      </div>
    </div>
  )
}
