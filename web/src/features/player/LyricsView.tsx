import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown } from 'lucide-react'
import { cn, clamp } from '@/lib/utils'
import { buildWordTokens } from '@/lib/lyrics'
import { lyricsDom } from '@/lib/playerRuntime'
import { usePlayerStore } from './playerStore'
import { seekToCueIndex } from './playerActions'

/**
 * Apple Music style scrolling lyrics:
 * - the active line is centered and enlarged; past lines dim, future lines stay translucent
 * - rAF loop (usePlayerLoop) toggles word classes directly on DOM refs, no per-frame React renders
 * - wheel / drag detaches auto-follow and reveals a "回到当前播放" pill
 */
export function LyricsView() {
  const cues = usePlayerStore((s) => s.cues)
  const active = usePlayerStore((s) => s.activeCueIndex)
  const flash = usePlayerStore((s) => s.flashCueIndex)
  const wordHighlight = usePlayerStore((s) => s.wordHighlight)

  const viewportRef = useRef<HTMLDivElement>(null)
  const trackRef = useRef<HTMLDivElement>(null)
  const lineRefs = useRef<Array<HTMLButtonElement | null>>([])
  const wordRefs = useRef<Array<Array<HTMLSpanElement | null>>>([])
  const [detached, setDetached] = useState(false)

  const detachedRef = useRef(false)
  const frozenRef = useRef(0)
  const manualOffsetRef = useRef(0)
  const didLayoutRef = useRef(false)
  const activeRef = useRef(active)
  const cuesLenRef = useRef(cues.length)
  activeRef.current = active
  cuesLenRef.current = cues.length

  const tokensByCue = useMemo(() => cues.map((cue) => buildWordTokens(cue)), [cues])
  if (wordRefs.current.length !== cues.length) {
    wordRefs.current = cues.map(() => [])
  }

  const computeY = useCallback((index: number): number => {
    const viewport = viewportRef.current
    const line = lineRefs.current[index]
    if (!viewport || !line) return 0
    return viewport.clientHeight / 2 - (line.offsetTop + line.offsetHeight / 2)
  }, [])

  const clampY = useCallback(
    (y: number): number => {
      const n = cuesLenRef.current
      if (n <= 0) return y
      const firstY = computeY(0)
      const lastY = computeY(n - 1)
      const low = Math.min(firstY, lastY) - 140
      const high = Math.max(firstY, lastY) + 140
      return clamp(y, low, high)
    },
    [computeY],
  )

  const applyTransform = useCallback((y: number, animate: boolean) => {
    const track = trackRef.current
    if (!track) return
    track.classList.toggle('animate-scroll', animate)
    track.style.transform = `translate3d(0, ${Math.round(y)}px, 0)`
  }, [])

  const reattach = useCallback(() => {
    detachedRef.current = false
    manualOffsetRef.current = 0
    setDetached(false)
  }, [])

  // Keep runtime DOM registries in sync with the rendered list.
  useEffect(() => {
    lyricsDom.viewport = viewportRef.current
    lyricsDom.track = trackRef.current
    lyricsDom.lineEls = lineRefs.current
    lyricsDom.wordEls = wordRefs.current
    return () => {
      lyricsDom.viewport = null
      lyricsDom.track = null
      lyricsDom.lineEls = []
      lyricsDom.wordEls = []
    }
  }, [cues])

  // Follow the active line unless the user detached by scrolling.
  useLayoutEffect(() => {
    if (active < 0 || detached) return
    const animate = didLayoutRef.current
    didLayoutRef.current = true
    applyTransform(computeY(active), animate)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, cues, detached, applyTransform, computeY])

  // Jumping from a note timestamp re-attaches the lyric view.
  useEffect(() => {
    if (flash !== null) reattach()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flash])

  // Re-center when the stage is resized while following.
  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport) return
    const onResize = () => {
      if (!detachedRef.current && activeRef.current >= 0) {
        applyTransform(computeY(activeRef.current), false)
      }
    }
    window.addEventListener('resize', onResize)
    const observer = new ResizeObserver(onResize)
    observer.observe(viewport)
    return () => {
      window.removeEventListener('resize', onResize)
      observer.disconnect()
    }
  }, [applyTransform, computeY])

  // Wheel scrolling detaches and pans the lyric track manually.
  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport) return
    const onWheel = (event: WheelEvent) => {
      if (!trackRef.current) return
      if (!detachedRef.current) {
        frozenRef.current = computeY(activeRef.current)
        manualOffsetRef.current = 0
        detachedRef.current = true
        setDetached(true)
      }
      event.preventDefault()
      const total = clampY(frozenRef.current + manualOffsetRef.current - event.deltaY)
      manualOffsetRef.current = total - frozenRef.current
      applyTransform(total, false)
    }
    viewport.addEventListener('wheel', onWheel, { passive: false })
    return () => viewport.removeEventListener('wheel', onWheel)
  }, [applyTransform, clampY, computeY])

  // Pointer drag (mouse + touch) also detaches; a tap still seeks via click.
  const dragRef = useRef<{
    id: number
    startX: number
    startY: number
    startBase: number
    moved: boolean
  } | null>(null)
  const justDraggedRef = useRef(false)

  const onPointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.pointerType === 'mouse' && event.button !== 0) return
    const base = detachedRef.current ? frozenRef.current + manualOffsetRef.current : computeY(activeRef.current)
    dragRef.current = {
      id: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      startBase: base,
      moved: false,
    }
    justDraggedRef.current = false
  }

  const onPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current
    if (!drag || drag.id !== event.pointerId) return
    const dx = event.clientX - drag.startX
    const dy = event.clientY - drag.startY
    if (!drag.moved) {
      if (Math.hypot(dx, dy) < 6) return
      drag.moved = true
      event.currentTarget.setPointerCapture(event.pointerId)
      if (!detachedRef.current) {
        frozenRef.current = drag.startBase
        manualOffsetRef.current = 0
        detachedRef.current = true
        setDetached(true)
      }
    }
    const total = clampY(drag.startBase + dy)
    manualOffsetRef.current = total - frozenRef.current
    applyTransform(total, false)
  }

  const endDrag = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current
    if (!drag || drag.id !== event.pointerId) return
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
    if (drag.moved) {
      justDraggedRef.current = true
      window.setTimeout(() => {
        justDraggedRef.current = false
      }, 80)
    }
    dragRef.current = null
  }

  const handleLineClick = (index: number) => {
    if (justDraggedRef.current) return
    reattach()
    seekToCueIndex(index, { flash: true, flashDuration: 1200 })
  }

  return (
    <div
      ref={viewportRef}
      className="lyrics-viewport h-full w-full select-none"
      style={{ touchAction: 'none' }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      role="list"
      aria-label="滚动字幕"
    >
      <div ref={trackRef} className="lyrics-track relative py-0">
        {cues.map((cue, index) => {
          const tokens = tokensByCue[index]
          const isActive = index === active
          const isPast = index < active
          const isFlash = index === flash
          return (
            <button
              key={cue.id}
              type="button"
              role="listitem"
              ref={(el) => {
                lineRefs.current[index] = el
              }}
              data-cue-id={cue.id}
              onClick={() => handleLineClick(index)}
              aria-current={isActive ? 'true' : undefined}
              className={cn(
                'lyric-line',
                isActive && 'is-active',
                isPast && !isActive && 'is-past',
                isActive && wordHighlight && 'word-hl',
                isFlash && 'is-flash',
              )}
            >
              <span className="lyric-index">{String(cue.index).padStart(2, '0')}</span>
              {tokens
                ? tokens.map((token, wordIndex) => (
                    <span
                      key={wordIndex}
                      ref={(el) => {
                        if (!wordRefs.current[index]) wordRefs.current[index] = []
                        wordRefs.current[index][wordIndex] = el
                      }}
                      className="lyric-word"
                    >
                      {token.sep}
                      {token.text}
                    </span>
                  ))
                : cue.text}
            </button>
          )
        })}
      </div>

      {detached && (
        <button
          type="button"
          onClick={reattach}
          className="absolute bottom-3 left-1/2 z-10 inline-flex -translate-x-1/2 items-center gap-1.5 rounded-full bg-[#fff6e8] px-3.5 py-1.5 text-xs font-medium text-[#2a2017] shadow-lg transition hover:bg-white active:scale-95"
        >
          <ArrowDown className="size-3.5" />
          回到当前播放
        </button>
      )}
    </div>
  )
}
