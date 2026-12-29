import type { Cue } from '@/types'

/** Collapse whitespace (including NBSP/newlines from DOM selections) to single spaces. */
export function normalizeSelectedText(text: string): string {
  return text.replace(/\u00a0/g, ' ').replace(/\s+/g, ' ').trim()
}

/**
 * Turn a raw DOM selection inside one lyric line into a verbatim slice of cue.text.
 * Returns null when the selection is empty or cannot be found in the cue
 * (e.g. it includes the line index prefix or other UI text).
 */
export function resolveSelectionQuote(cue: Cue, rawSelection: string): string | null {
  const raw = normalizeSelectedText(rawSelection)
  if (!raw) return null
  const cueText = normalizeSelectedText(cue.text)
  const cueLower = cueText.toLowerCase()
  const indexPrefix = String(cue.index).padStart(2, '0')
  const candidates = [raw]
  if (raw.startsWith(indexPrefix)) {
    candidates.push(raw.slice(indexPrefix.length).trimStart())
  }
  for (const candidate of candidates) {
    const normalized = normalizeSelectedText(candidate)
    if (normalized && cueLower.includes(normalized.toLowerCase())) {
      return normalized
    }
  }
  return null
}

export function findLyricLineForNode(node: Node | null): HTMLElement | null {
  if (!node) return null
  const element = node.nodeType === 3 ? node.parentElement : (node as Element)
  return element?.closest<HTMLElement>('.lyric-line[data-cue-id]') ?? null
}
