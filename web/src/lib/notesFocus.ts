export interface FocusNoteItemDetail {
  episodeId: string
  module: string
  itemId: string
}

/** Ask NotesPane to scroll to and briefly highlight a freshly added card. */
export function focusNoteItem(episodeId: string, module: string, itemId: string): void {
  window.dispatchEvent(
    new CustomEvent<FocusNoteItemDetail>('podcast:focus-note-item', {
      detail: { episodeId, module, itemId },
    }),
  )
}
