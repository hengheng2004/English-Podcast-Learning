import type {
  CustomItemModule,
  Episode,
  EpisodeListResponse,
  ExcerptItem,
  ExcerptsResponse,
  FavoriteItem,
  NotesResponse,
  ResegmentResult,
  Settings,
  SystemModelsResponse,
  SystemStorageResponse,
  TestConnectionResult,
  TranscriptResponse,
  VocabItem,
  PhraseItem,
  ExpressionItem,
  HardSentenceItem,
  CultureItem,
  PracticeItem,
} from '@/types'

export type NoteItemPayload = VocabItem | PhraseItem | ExpressionItem | HardSentenceItem | CultureItem | PracticeItem

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
    this.name = 'ApiError'
  }
}

function errorDetail(payload: unknown, fallback: string): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((entry) => {
          if (entry && typeof entry === 'object' && 'msg' in entry) {
            const loc = Array.isArray((entry as any).loc) ? (entry as any).loc.slice(1).join('.') : ''
            return loc ? `${loc}: ${(entry as any).msg}` : String((entry as any).msg)
          }
          return String(entry)
        })
        .join('；')
    }
  }
  return fallback
}

export async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        ...(init?.body && !(init.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
        ...(init?.headers || {}),
      },
    })
  } catch {
    throw new ApiError(0, '无法连接本地服务，请确认服务已启动（127.0.0.1:8000）')
  }
  const text = await response.text()
  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = text
    }
  }
  if (!response.ok) {
    throw new ApiError(response.status, errorDetail(payload, `请求失败（${response.status}）`))
  }
  return payload as T
}

/* ------------------------------ Episodes ------------------------------ */

export function listEpisodes(q: string, sort: string): Promise<EpisodeListResponse> {
  const params = new URLSearchParams()
  if (q.trim()) params.set('q', q.trim())
  if (sort) params.set('sort', sort)
  const suffix = params.toString() ? `?${params.toString()}` : ''
  return apiFetch<EpisodeListResponse>(`/api/episodes${suffix}`)
}

export function getEpisode(id: string): Promise<Episode> {
  return apiFetch<Episode>(`/api/episodes/${id}`)
}

export function patchEpisode(
  id: string,
  body: { title?: string; last_played_ms?: number },
  opts?: { keepalive?: boolean },
): Promise<Episode> {
  return apiFetch<Episode>(`/api/episodes/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
    keepalive: opts?.keepalive,
  })
}

export function deleteEpisode(id: string): Promise<{ ok: boolean }> {
  return apiFetch(`/api/episodes/${id}`, { method: 'DELETE' })
}

export function retryEpisode(id: string): Promise<{ ok: boolean; id: string }> {
  return apiFetch(`/api/episodes/${id}/retry`, { method: 'POST' })
}

export function getTranscript(id: string): Promise<TranscriptResponse> {
  return apiFetch<TranscriptResponse>(`/api/episodes/${id}/transcript`)
}

export function getNotes(id: string): Promise<NotesResponse> {
  return apiFetch<NotesResponse>(`/api/episodes/${id}/notes`)
}

export function regenerateNote(id: string, module: string): Promise<{ ok: boolean; queued: boolean }> {
  return apiFetch(`/api/episodes/${id}/notes/${module}/regenerate`, { method: 'POST' })
}

export function resegmentEpisode(id: string): Promise<ResegmentResult> {
  return apiFetch<ResegmentResult>(`/api/episodes/${id}/resegment`, { method: 'POST' })
}

export function addCustomNoteItem(
  episodeId: string,
  module: CustomItemModule,
  body: { cue_id: string; quote: string },
): Promise<{ ok: boolean; module: CustomItemModule; item: NoteItemPayload; count: number }> {
  return apiFetch(`/api/episodes/${episodeId}/notes/${module}/items`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function deleteNoteItem(
  episodeId: string,
  module: string,
  itemId: string,
): Promise<{ ok: boolean; module: string; deleted_id: string; count: number }> {
  return apiFetch(
    `/api/episodes/${episodeId}/notes/${encodeURIComponent(module)}/items/${encodeURIComponent(itemId)}`,
    { method: 'DELETE' },
  )
}

/* ------------------------------ Excerpts ------------------------------ */

export function getExcerpts(episodeId: string): Promise<ExcerptsResponse> {
  return apiFetch<ExcerptsResponse>(`/api/episodes/${episodeId}/excerpts`)
}

export function createExcerpt(
  episodeId: string,
  body: { original_text: string; translation?: string; cue_id?: string | null; translate?: boolean },
): Promise<{ ok: boolean; item: ExcerptItem; translation_error: string | null }> {
  return apiFetch(`/api/episodes/${episodeId}/excerpts`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function updateExcerpt(
  episodeId: string,
  excerptId: string,
  body: { original_text?: string; translation?: string },
): Promise<{ ok: boolean; item: ExcerptItem }> {
  return apiFetch(`/api/episodes/${episodeId}/excerpts/${encodeURIComponent(excerptId)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
}

export function deleteExcerpt(episodeId: string, excerptId: string): Promise<{ ok: boolean }> {
  return apiFetch(`/api/episodes/${episodeId}/excerpts/${encodeURIComponent(excerptId)}`, {
    method: 'DELETE',
  })
}

export type ExportFormat = 'srt' | 'vtt' | 'md' | 'zip' | 'txt' | 'plain' | 'transcript-md'

export function exportUrl(id: string, fmt: ExportFormat): string {
  return `/api/episodes/${id}/export/${fmt}`
}

/** Upload via XHR so we can show progress. Resolves with the new episode id. */
export function uploadEpisode(
  file: File,
  title: string,
  onProgress: (percent: number) => void,
): Promise<{ id: string }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/episodes')
    xhr.responseType = 'text'
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100))
    }
    xhr.onerror = () => reject(new ApiError(0, '上传失败：无法连接本地服务'))
    xhr.onabort = () => reject(new ApiError(0, '上传已取消'))
    xhr.onload = () => {
      let payload: any = null
      try {
        payload = xhr.responseText ? JSON.parse(xhr.responseText) : null
      } catch {
        payload = xhr.responseText
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(100)
        resolve(payload as { id: string })
      } else {
        reject(new ApiError(xhr.status, errorDetail(payload, `上传失败（${xhr.status}）`)))
      }
    }
    const form = new FormData()
    form.append('file', file)
    if (title.trim()) form.append('title', title.trim())
    xhr.send(form)
  })
}

/* ------------------------------ Settings ------------------------------ */

export function getSettings(): Promise<Settings> {
  return apiFetch<Settings>('/api/settings')
}

export function putSettings(patch: Partial<Settings>): Promise<Settings> {
  return apiFetch<Settings>('/api/settings', { method: 'PUT', body: JSON.stringify(patch) })
}

export function testLLM(profile: Record<string, unknown>): Promise<TestConnectionResult> {
  return apiFetch<TestConnectionResult>('/api/settings/llm/test', {
    method: 'POST',
    body: JSON.stringify({ profile }),
  })
}

export function getSystemModels(): Promise<SystemModelsResponse> {
  return apiFetch<SystemModelsResponse>('/api/system/models')
}

export function getSystemStorage(): Promise<SystemStorageResponse> {
  return apiFetch<SystemStorageResponse>('/api/system/storage')
}

/* ------------------------------ Favorites ------------------------------ */

export function listFavorites(module?: string): Promise<{ items: FavoriteItem[]; total: number }> {
  const suffix = module ? `?module=${encodeURIComponent(module)}` : ''
  return apiFetch(`/api/favorites${suffix}`)
}

export function addFavorite(
  episodeId: string,
  body: {
    module: string
    item_id: string
    front: string
    back: string
    anchor_ms?: number | null
    cue_id?: string | null
  },
): Promise<FavoriteItem> {
  return apiFetch(`/api/episodes/${episodeId}/favorites`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function removeFavorite(episodeId: string, module: string, itemId: string): Promise<{ ok: boolean }> {
  return apiFetch(
    `/api/episodes/${episodeId}/favorites/${encodeURIComponent(module)}/${encodeURIComponent(itemId)}`,
    { method: 'DELETE' },
  )
}
