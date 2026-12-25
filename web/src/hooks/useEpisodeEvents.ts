import { useEffect } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import type { Episode } from '@/types'

const EVENT_TYPES = ['phase', 'transcript_ready', 'note_ready', 'note_status', 'done', 'error'] as const

/**
 * Subscribes to /api/episodes/:id/events. The server sends a `snapshot` first
 * (which we merge into the cached episode for instant UI feedback), then
 * incremental events. EventSource handles reconnect + Last-Event-ID by itself;
 * once the episode reaches a terminal state with no active jobs we close the
 * connection explicitly so finished pages don't keep reconnecting.
 */
export function useEpisodeEvents(episodeId: string | undefined, openKey: number) {
  const queryClient = useQueryClient()

  useEffect(() => {
    if (!episodeId) return
    let closed = false
    const es = new EventSource(`/api/episodes/${episodeId}/events`)

    const close = () => {
      if (!closed) {
        closed = true
        es.close()
      }
    }
    const patchEpisode = (patch: Partial<Episode>) => {
      queryClient.setQueryData<Episode>(['episode', episodeId], (old) => (old ? { ...old, ...patch } : old))
    }

    const onSnapshot = (event: MessageEvent) => {
      let snap: any
      try {
        snap = JSON.parse(event.data)
      } catch {
        return
      }
      if (!snap || snap.status === 'deleted') {
        close()
        return
      }
      patchEpisode({
        status: snap.status,
        phase: snap.phase,
        progress: snap.progress,
        error: snap.error,
        failed_phase: snap.failed_phase,
        notes: snap.notes ?? undefined,
        active_jobs: snap.active_jobs ?? [],
      })
      const activeJobs = Array.isArray(snap.active_jobs) ? snap.active_jobs : []
      const terminal = snap.status === 'ready' || snap.status === 'partial' || snap.status === 'failed'
      if (terminal && activeJobs.length === 0) {
        queryClient.invalidateQueries({ queryKey: ['episode', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['notes', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['transcript', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['episodes'] })
        close()
        return
      }
      // Progress/artifact flags (has_audio, has_transcript, cover) are not part of the snapshot.
      queryClient.invalidateQueries({ queryKey: ['episode', episodeId] })
      queryClient.invalidateQueries({ queryKey: ['notes', episodeId] })
    }

    const onEvent = (event: MessageEvent) => {
      const type = event.type
      if (type === 'phase') {
        queryClient.invalidateQueries({ queryKey: ['episode', episodeId] })
      } else if (type === 'transcript_ready') {
        queryClient.invalidateQueries({ queryKey: ['episode', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['transcript', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['notes', episodeId] })
      } else if (type === 'note_ready' || type === 'note_status') {
        queryClient.invalidateQueries({ queryKey: ['episode', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['notes', episodeId] })
      } else if (type === 'error') {
        queryClient.invalidateQueries({ queryKey: ['episode', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['notes', episodeId] })
      } else if (type === 'done') {
        queryClient.invalidateQueries({ queryKey: ['episode', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['notes', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['transcript', episodeId] })
        queryClient.invalidateQueries({ queryKey: ['episodes'] })
        close()
      }
    }

    es.addEventListener('snapshot', onSnapshot as EventListener)
    for (const type of EVENT_TYPES) {
      es.addEventListener(type, onEvent as EventListener)
    }
    // On connection errors the browser reconnects automatically; the next
    // snapshot brings us back in sync. Nothing to do here.

    return () => close()
  }, [episodeId, openKey, queryClient])
}
