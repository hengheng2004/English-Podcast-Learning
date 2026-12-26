/** Pure helpers behind <NumberField> (kept free of React so they are unit-testable). */

/** Parse the text the user is currently typing; null means "not a valid number yet". */
export function parseNumericDraft(text: string, integer = true): number | null {
  const trimmed = text.trim()
  if (!trimmed) return null
  if (integer) {
    if (!/^[+-]?\d+$/.test(trimmed)) return null
  } else if (!/^[+-]?(\d+\.?\d*|\.\d+)$/.test(trimmed)) {
    // Allow "0." / ".5" while typing decimals, reject exponents/letters.
    return null
  }
  const value = Number(trimmed)
  return Number.isFinite(value) ? value : null
}

export function clampNumeric(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value))
}

/** Stable display text (avoids 0.30000000000000004 style float noise). */
export function formatNumericValue(value: number): string {
  if (!Number.isFinite(value)) return ''
  return String(Number(value.toPrecision(12)))
}

export interface CommitResult {
  /** Value to display after committing (empty/invalid drafts revert to `previous`). */
  display: string
  /** Clamped value; equals `previous` when the draft was empty/invalid. */
  value: number
  changed: boolean
}

/**
 * Resolve a draft on blur/Enter:
 * - empty or unparseable → revert to the previous value (never silently write a bound)
 * - valid but out of range → clamp to [min, max] (e.g. typing 600 in a 1–60 field gives 60)
 */
export function resolveNumericCommit(
  text: string,
  previous: number,
  min: number,
  max: number,
  integer = true,
): CommitResult {
  const trimmed = text.trim()
  if (!trimmed) {
    return { display: formatNumericValue(previous), value: previous, changed: false }
  }
  const parsed = parseNumericDraft(trimmed, integer)
  if (parsed === null) {
    return { display: formatNumericValue(previous), value: previous, changed: false }
  }
  const next = clampNumeric(parsed, min, max)
  return {
    display: formatNumericValue(next),
    value: next,
    changed: next !== previous,
  }
}
