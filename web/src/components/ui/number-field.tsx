import { forwardRef, useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { clampNumeric, formatNumericValue, parseNumericDraft, resolveNumericCommit } from '@/lib/numeric'

export interface NumberFieldProps {
  value: number
  min: number
  max: number
  /** Step used by ArrowUp / ArrowDown (default 1). */
  step?: number
  /** Integer fields reject decimals while typing; float fields accept "0." / ".5". */
  integer?: boolean
  onCommit: (value: number) => void
  className?: string
  disabled?: boolean
  placeholder?: string
  id?: string
  title?: string
  'aria-label'?: string
}

/**
 * Controlled numeric input that lets the user type freely:
 * - the value is NOT clamped on each keystroke (that made typing "12" jump to 60)
 * - the current value is auto-selected on focus, so typing replaces it
 * - out-of-range input is only clamped on blur / Enter; empty or invalid drafts revert
 * - ArrowUp/ArrowDown step within [min, max]; Escape reverts; invalid drafts get a red border
 *
 * Implemented as type="text" + inputMode so browsers don't swallow intermediate
 * decimal text like "0." (and so the same logic works for integers and floats).
 */
export const NumberField = forwardRef<HTMLInputElement, NumberFieldProps>(function NumberField(
  { value, min, max, step = 1, integer = true, onCommit, className, disabled, placeholder, id, title, 'aria-label': ariaLabel },
  ref,
) {
  const [text, setText] = useState(() => formatNumericValue(value))
  const [focused, setFocused] = useState(false)
  const innerRef = useRef<HTMLInputElement | null>(null)
  const skipCommitRef = useRef(false)
  const justFocusedRef = useRef(false)
  const latest = useRef({ value, min, max, integer, onCommit })
  latest.current = { value, min, max, integer, onCommit }

  // Keep the displayed text in sync with external changes, but never while editing.
  useEffect(() => {
    if (!focused) setText(formatNumericValue(value))
  }, [value, focused])

  const setRefs = (node: HTMLInputElement | null) => {
    innerRef.current = node
    if (typeof ref === 'function') ref(node)
    else if (ref) ref.current = node
  }

  const parsed = parseNumericDraft(text, integer)
  const invalid = focused && text.trim() !== '' && (parsed === null || parsed < min || parsed > max)

  const handleBlur = () => {
    setFocused(false)
    // `focused` controls only styling; commit explicitly here because state updates are async.
    const cur = latest.current
    if (skipCommitRef.current) {
      skipCommitRef.current = false
      setText(formatNumericValue(cur.value))
      return
    }
    const result = resolveNumericCommit(text, cur.value, cur.min, cur.max, cur.integer)
    setText(result.display)
    if (result.changed) cur.onCommit(result.value)
  }

  return (
    <input
      ref={setRefs}
      id={id}
      type="text"
      inputMode={integer ? 'numeric' : 'decimal'}
      autoComplete="off"
      spellCheck={false}
      role="spinbutton"
      aria-label={ariaLabel}
      aria-valuenow={Number.isFinite(value) ? value : undefined}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-invalid={invalid || undefined}
      data-number-field=""
      title={title || `范围 ${min}–${max}，可用 ↑ ↓ 微调`}
      disabled={disabled}
      placeholder={placeholder}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onFocus={(event) => {
        setFocused(true)
        justFocusedRef.current = true
        // Select existing content so typing replaces the old number instead of appending.
        const el = event.currentTarget
        window.requestAnimationFrame(() => {
          if (innerRef.current === el && document.activeElement === el) el.select()
        })
      }}
      onMouseUp={(event) => {
        // Prevent the click after focus from collapsing the select-all above.
        if (justFocusedRef.current) {
          justFocusedRef.current = false
          event.preventDefault()
        }
      }}
      onBlur={handleBlur}
      onKeyDown={(event) => {
        if (event.key !== 'Tab') justFocusedRef.current = false
        if (event.key === 'Enter') {
          event.preventDefault()
          event.currentTarget.blur()
        } else if (event.key === 'Escape') {
          event.preventDefault()
          skipCommitRef.current = true
          setText(formatNumericValue(latest.current.value))
          event.currentTarget.blur()
        } else if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
          event.preventDefault()
          justFocusedRef.current = false
          const cur = latest.current
          const base = parseNumericDraft(text, cur.integer) ?? cur.value
          let next = base + (event.key === 'ArrowUp' ? step : -step)
          if (cur.integer) next = Math.round(next)
          next = clampNumeric(next, cur.min, cur.max)
          setText(formatNumericValue(next))
          if (next !== cur.value) cur.onCommit(next)
        }
      }}
      className={cn('field-input no-spin font-mono text-[13px]', className)}
    />
  )
})
NumberField.displayName = 'NumberField'
