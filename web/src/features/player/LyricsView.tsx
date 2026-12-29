import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { AlertTriangle, ArrowDown, Loader2, Plus } from 'lucide-react'
import { cn, clamp } from '@/lib/utils'
import { buildWordTokens } from '@/lib/lyrics'
import { addCustomNoteItem, createExcerpt } from '@/lib/api'
import { clearWordHighlights, lyricsDom } from '@/lib/playerRuntime'
import { findLyricLineForNode, resolveSelectionQuote } from '@/lib/selection'
import { focusNoteItem } from '@/lib/notesFocus'
import { MODULE_TITLES, type CustomItemModule } from '@/types'
import { usePlayerStore } from './playerStore'
import { seekToCueIndex } from './playerActions'

type SelectionTarget = CustomItemModule | 'excerpts'

const SELECTION_ACTIONS: Array<{ target: SelectionTarget; label: string }> = [
  { target: 'vocabulary', label: '单词' },
  { target: 'phrases', label: '词组' },
  { target: 'expressions', label: '地道表达' },
  { target: 'hard_sentences', label: '长难句' },
  { target: 'excerpts', label: '摘抄' },
]

/**
 * Apple Music style scrolling lyrics:
 * - the active line is centered and enlarged; past lines dim, future lines stay translucent
 * - rAF loop (usePlayerLoop) toggles word classes directly on DOM refs, no per-frame React renders
 * - wheel / drag detaches auto-follow and reveals a "回到当前播放" pill
 * - selection mode turns lines into selectable text and shows an add-to-notes action bar
 */
export function LyricsView() {
  const cues = usePlayerStore((s) => s.cues)
  const active = usePlayerStore((s) => s.activeCueIndex)
  const flash = usePlayerStore((s) => s.flashCueIndex)
  const wordHighlight = usePlayerStore((s) => s.wordHighlight)
  const selectionMode = usePlayerStore((s) => s.selectionMode)
  const queryClient = useQueryClient()

  const viewportRef = useRef<HTMLDivElement>(null)
  const trackRef = useRef<HTMLDivElement>(null)
  const lineRefs = useRef<Array<HTMLElement | null>>([])
  const wordRefs = useRef<Array<Array<HTMLSpanElement | null>>>([])
  const [detached, setDetached] = useState(false)
  const [selection, setSelection] = useState<{ cueId: string; quote: string } | null>(null)
  const [selectionError, setSelectionError] = useState<string | null>(null)
  const [pendingTarget, setPendingTarget] = useState<SelectionTarget | null>(null)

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

  // Selection mode remounts lines as <div>, so reset direct-DOM word highlight state.
  useEffect(() => {
    clearWordHighlights()
  }, [selectionMode])

  // Track text selection inside a single lyric line while selection mode is active.
  useEffect(() => {
    if (!selectionMode) {
      setSelection(null)
      setSelectionError(null)
      setPendingTarget(null)
      window.getSelection()?.removeAllRanges()
      return
    }
    let raf = 0
    const update = () => {
      raf = 0
      const sel = window.getSelection()
      if (!sel || sel.rangeCount === 0 || sel.isCollapsed) {
        setSelection(null)
        setSelectionError(null)
        return
      }
      const raw = sel.toString()
      if (!raw.trim()) {
        setSelection(null)
        setSelectionError(null)
        return
      }
      const range = sel.getRangeAt(0)
      const startLine = findLyricLineForNode(range.startContainer)
      const endLine = findLyricLineForNode(range.endContainer)
      if (!startLine || !endLine) {
        setSelection(null)
        setSelectionError(null)
        return
      }
      const startId = startLine.dataset.cueId || ''
      const endId = endLine.dataset.cueId || ''
      if (!startId || startId !== endId) {
        setSelection(null)
        setSelectionError('请在同一句内选择')
        return
      }
      const cue = usePlayerStore.getState().cues.find((item) => item.id === startId)
      if (!cue) {
        setSelection(null)
        setSelectionError(null)
        return
      }
      const quote = resolveSelectionQuote(cue, raw)
      if (!quote) {
        setSelection(null)
        setSelectionError('请选择该句中的原文片段')
        return
      }
      setSelection({ cueId: startId, quote })
      setSelectionError(null)
    }
    const schedule = () => {
      if (!raf) raf = requestAnimationFrame(update)
    }
    document.addEventListener('selectionchange', schedule)
    return () => {
      document.removeEventListener('selectionchange', schedule)
      if (raf) cancelAnimationFrame(raf)
    }
  }, [selectionMode])

  const clearSelection = useCallback(() => {
    window.getSelection()?.removeAllRanges()
    setSelection(null)
    setSelectionError(null)
  }, [])

  const handleAdd = async (target: SelectionTarget) => {
    if (!selection || pendingTarget) return
    const episodeId = usePlayerStore.getState().episodeId
    if (!episodeId) return
    const current = selection
    setPendingTarget(target)
    try {
      if (target === 'excerpts') {
        const res = await createExcerpt(episodeId, {
          original_text: current.quote,
          cue_id: current.cueId,
        })
        await queryClient.invalidateQueries({ queryKey: ['excerpts', episodeId] })
        focusNoteItem(episodeId, 'excerpts', res.item.id)
        if (res.translation_error) {
          toast.success('已添加到个人摘抄', { description: '翻译未生成，可稍后编辑补充' })
        } else {
          toast.success('已添加到个人摘抄')
        }
      } else {
        const res = await addCustomNoteItem(episodeId, target, {
          cue_id: current.cueId,
          quote: current.quote,
        })
        await queryClient.invalidateQueries({ queryKey: ['notes', episodeId] })
        focusNoteItem(episodeId, target, res.item.id)
        toast.success(`已添加到${MODULE_TITLES[target]}`)
      }
      clearSelection()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '添加失败，请重试')
    } finally {
      setPendingTarget(null)
    }
  }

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
    if (selectionMode) return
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
    if (selectionMode) return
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
    if (selectionMode) return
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
    if (selectionMode) return
    if (justDraggedRef.current) return
    reattach()
    seekToCueIndex(index, { flash: true, flashDuration: 1200 })
  }

  const renderTokens = (index: number) => {
    const cue = cues[index]
    const tokens = tokensByCue[index]
    return (
      <>
        <span className="lyric-index" aria-hidden={selectionMode ? 'true' : undefined}>
          {String(cue.index).padStart(2, '0')}
        </span>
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
      </>
    )
  }

  const showSelectionBar = selectionMode && (!!selection || !!selectionError)

  return (
    <div className="relative h-full w-full">
      <div
        ref={viewportRef}
        className={cn(
          'lyrics-viewport h-full w-full',
          selectionMode ? 'is-selecting select-text' : 'select-none',
        )}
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
            const isActive = index === active
            const isPast = index < active
            const isFlash = index === flash
            const className = cn(
              'lyric-line',
              isActive && 'is-active',
              isPast && !isActive && 'is-past',
              isActive && wordHighlight && 'word-hl',
              isFlash && 'is-flash',
              selectionMode && 'is-selectable',
            )
            if (selectionMode) {
              return (
                <div
                  key={cue.id}
                  role="listitem"
                  ref={(el) => {
                    lineRefs.current[index] = el
                  }}
                  data-cue-id={cue.id}
                  aria-current={isActive ? 'true' : undefined}
                  className={className}
                >
                  {renderTokens(index)}
                </div>
              )
            }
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
                className={className}
              >
                {renderTokens(index)}
              </button>
            )
          })}
        </div>

        {detached && !showSelectionBar && (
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

      {showSelectionBar && (
        <div
          className="absolute bottom-3 left-1/2 z-30 w-[calc(100%-1.5rem)] max-w-[760px] -translate-x-1/2"
          onMouseDown={(event) => event.preventDefault()}
          role="toolbar"
          aria-label="添加到笔记"
          data-testid="selection-action-bar"
        >
          <div className="rounded-2xl border border-white/15 bg-[#17161d]/95 px-3 py-2.5 text-white shadow-[0_18px_50px_-15px_rgba(0,0,0,0.75)] backdrop-blur">
            {selectionError ? (
              <div className="flex items-center justify-between gap-3">
                <span className="flex min-w-0 items-center gap-2 text-[12.5px] text-[#ffd3c8]">
                  <AlertTriangle className="size-4 shrink-0 text-[#ff9d8a]" />
                  {selectionError}
                </span>
                <button
                  type="button"
                  onClick={clearSelection}
                  className="shrink-0 rounded-full px-2 py-1 text-[11px] text-white/55 transition hover:bg-white/10 hover:text-white"
                >
                  取消
                </button>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex min-w-0 flex-1 basis-[200px] items-center gap-2">
                  <span className="shrink-0 rounded-full bg-white/10 px-2 py-0.5 text-[10.5px] text-white/60">已选</span>
                  <span
                    className="truncate font-serif text-[13.5px] italic text-[#fbd7ab]"
                    title={selection?.quote}
                  >
                    “{selection?.quote}”
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {SELECTION_ACTIONS.map((action) => {
                    const busy = pendingTarget === action.target
                    const disabled = pendingTarget !== null
                    return (
                      <button
                        key={action.target}
                        type="button"
                        data-selection-action={action.target}
                        disabled={disabled}
                        onClick={() => void handleAdd(action.target)}
                        className={cn(
                          'inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11.5px] transition',
                          busy
                            ? 'border-[#f7bd78]/70 bg-[#f7bd78]/20 text-[#fbd7ab]'
                            : 'border-white/15 bg-white/[0.06] text-white/85 hover:border-[#f7bd78]/55 hover:text-[#fbd7ab]',
                          disabled && !busy && 'opacity-40',
                        )}
                      >
                        {busy ? <Loader2 className="size-3 animate-spin" /> : <Plus className="size-3" />}
                        {action.label}
                      </button>
                    )
                  })}
                </div>
                <button
                  type="button"
                  onClick={clearSelection}
                  className="rounded-full px-2 py-1 text-[11px] text-white/50 transition hover:bg-white/10 hover:text-white"
                >
                  取消
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
