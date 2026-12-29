export const MODULE_KEYS = [
  'overview',
  'vocabulary',
  'phrases',
  'expressions',
  'hard_sentences',
  'culture',
  'practice',
] as const

export type NoteModuleKey = (typeof MODULE_KEYS)[number]
export type NoteStatus = 'pending' | 'generating' | 'ready' | 'failed'
export type EpisodeStatus = 'queued' | 'processing' | 'ready' | 'partial' | 'failed' | 'cancelled'
export type Phase = 'extracting' | 'transcribing' | 'aligning' | 'generating_notes' | 'done'

export const MODULE_TITLES: Record<NoteModuleKey, string> = {
  overview: '内容概览',
  vocabulary: '核心词汇',
  phrases: '短语词组',
  expressions: '地道表达',
  hard_sentences: '长难句',
  culture: '文化背景',
  practice: '口语练习',
}

export const MODULE_TITLES_EN: Record<NoteModuleKey, string> = {
  overview: 'Overview',
  vocabulary: 'Vocabulary',
  phrases: 'Phrases',
  expressions: 'Expressions',
  hard_sentences: 'Hard Sentences',
  culture: 'Culture',
  practice: 'Speaking Practice',
}

export const PHASE_LABELS: Record<string, string> = {
  queued: '排队中',
  extracting: '音频提取',
  transcribing: '语音转写',
  aligning: '对齐与切句',
  generating_notes: '生成笔记',
  done: '完成',
}

export const BACKEND_LABELS: Record<string, string> = {
  'qwen3-1.7b': 'Qwen3-ASR-1.7B',
  'qwen3-0.6b': 'Qwen3-ASR-0.6B',
  'apple-en': 'Apple Speech',
  qwen3: 'Qwen3-ASR',
  apple: 'Apple Speech',
}

export interface Word {
  text: string
  start_ms: number
  end_ms: number
  confidence?: number
}

export interface Cue {
  id: string
  index: number
  start_ms: number
  end_ms: number
  duration_ms: number
  text: string
  words: Word[]
}

export interface ActiveJob {
  id: number
  kind: string
  status: string
  payload: Record<string, unknown>
}

export interface Episode {
  id: string
  title: string
  original_filename: string | null
  duration_ms: number
  language: string | null
  status: EpisodeStatus
  phase: Phase | null
  progress: number
  failed_phase: string | null
  error: string | null
  backend: string | null
  asr_model: string | null
  last_played_ms: number
  created_at: string
  updated_at: string
  notes: Record<NoteModuleKey, NoteStatus>
  notes_ready: number
  notes_total: number
  has_audio: boolean
  has_cover: boolean
  has_transcript: boolean
  audio_url: string | null
  cover_url: string | null
  active_jobs?: ActiveJob[]
}

export interface EpisodeListResponse {
  items: Episode[]
  total: number
}

export interface TranscriptResponse {
  schema: string
  episode_id: string
  cue_count: number
  cues: Cue[]
  options: Record<string, number> | null
  transcript: {
    schema: string
    backend: string
    model: string
    locale: string | null
    duration_ms: number | null
    metadata: Record<string, unknown>
  }
}

/* ----------------------------- Notes shapes ----------------------------- */

export interface OverviewContent {
  summary_zh: string
  summary_en: string
  tags: string[]
  difficulty: {
    cefr: string
    ielts_band: string
    toefl: string
    rationale_zh: string
  }
  sections: Array<{
    title_zh: string
    title_en: string
    cue_id_start: string
    cue_id_end: string
    start_ms?: number
    end_ms?: number
  }>
}

export interface Anchored {
  id: string
  cue_id: string
  quote?: string
  start_ms: number
  end_ms: number
  anchor_verified: boolean
  /** "manual" for items added by the user in selection mode. */
  source?: string
}

export interface VocabItem extends Anchored {
  word: string
  phonetic: string
  pos: string
  meaning_zh: string
  meaning_en: string
  quote: string
  usage_note: string
  exam_tag: string
}

export interface PhraseItem extends Anchored {
  phrase: string
  meaning_zh: string
  meaning_en: string
  quote: string
  usage_note: string
}

export interface ExpressionItem extends Anchored {
  expression: string
  literal: string
  meaning_zh: string
  meaning_en: string
  why_natural: string
  register: string
  reuse_tip: string
  quote: string
}

export interface HardSentenceItem extends Anchored {
  quote: string
  translation_zh: string
  structure: {
    main_clause: string
    clauses: string[]
    modifiers: string[]
  }
  breakdown_zh: string
  pattern_to_reuse: string
}

export type CultureGrounding = 'in_transcript' | 'external_knowledge'

export interface CultureItem extends Anchored {
  title: string
  quote: string
  grounding: CultureGrounding
  background_zh: string
  background_en: string
  why_it_matters_zh: string
  related_terms: string[]
}

export type PracticeKind = 'ielts_part1' | 'ielts_part2' | 'ielts_part3' | 'retell'

export interface PracticeItem extends Anchored {
  kind: PracticeKind
  question_en: string
  question_zh: string
  target_expressions: string[]
  sample_answer_en: string
  tips_zh: string
}

export interface NoteModuleData {
  module: NoteModuleKey
  title: string
  status: NoteStatus
  content: any
  count: number
  model: string | null
  prompt_version: string | null
  error: string | null
  updated_at: string | null
}

export interface NotesResponse {
  episode_id: string
  modules: NoteModuleData[]
}

export type CustomItemModule = 'vocabulary' | 'phrases' | 'expressions' | 'hard_sentences'

export interface ExcerptItem {
  id: string
  episode_id: string
  original_text: string
  translation: string
  cue_id: string | null
  start_ms: number | null
  end_ms: number | null
  anchor_verified: boolean
  source: 'selection' | 'manual' | string
  created_at: string
  updated_at: string
}

export interface ExcerptsResponse {
  items: ExcerptItem[]
  total: number
}

/* ----------------------------- Settings ----------------------------- */

export type JsonMode = 'auto' | 'json_schema' | 'json_object' | 'text'

export interface LLMProfile {
  id: string
  name: string
  base_url: string
  api_key: string
  model: string
  temperature: number
  json_mode: JsonMode
  timeout_s: number
  max_output_tokens: number
  has_api_key?: boolean
}

export type SegmentationVersion = 'sentence-v2' | 'classic-v1'

export interface CueOptions {
  version: SegmentationVersion
  /** legacy parameters (classic-v1) */
  max_units: number
  max_duration_ms: number
  pause_ms: number
  clause_break_min_units: number
  /** sentence-first parameters (sentence-v2) */
  max_sentence_units: number
  max_sentence_duration_ms: number
  min_piece_units: number
  sentence_pause_ms: number
  clause_pause_ms: number
}

export interface ResegmentResult {
  ok: boolean
  version: string
  cues_before: number
  cues_after: number
  notes_updated: number
  items_remapped: number
  items_unverified: number
  sections_remapped: number
  sections_dropped: number
  favorites_updated: number
}

export interface Settings {
  llm_profiles: LLMProfile[]
  active_profile_id: string | null
  transcription: {
    backend: string
    locale: string
    cue: CueOptions
  }
  note_prefs: {
    auto_generate_all: boolean
    enabled_modules: Record<NoteModuleKey, boolean>
    max_vocabulary: number
    max_phrases: number
    max_expressions: number
    max_hard_sentences: number
    max_culture: number
    max_practice: number
  }
  upload: {
    max_file_mb: number
    max_duration_minutes: number
  }
  storage: {
    retain_original: boolean
    keep_asr_wav: boolean
  }
}

export interface SystemModelInfo {
  key: string
  repo: string
  revision: string
  role: string
  downloaded: boolean
  missing: string[]
  size_bytes: number
  path: string
  setup_size: string | null
}

export interface SystemBackendInfo {
  id: string
  label: string
  description: string
  engine: string
  model: string | null
  ready: boolean
  reason: string
  selectable: boolean
}

export interface SystemModelsResponse {
  models: SystemModelInfo[]
  backends: SystemBackendInfo[]
  models_dir: string
  offline: boolean
  apple_helper_built: boolean
  setup_commands: Record<string, string>
}

export interface SystemStorageResponse {
  data_dir: string
  data_bytes: number
  library_bytes: number
  models_dir: string
  models_bytes: number
  disk_free_bytes: number
  disk_total_bytes: number
  episode_count: number
}

export interface FavoriteItem {
  id: string
  episode_id: string
  module: string
  item_id: string
  front: string
  back: string
  anchor_ms: number | null
  cue_id: string | null
  created_at: string
  episode_title?: string | null
}

export interface TestConnectionResult {
  ok: boolean
  message: string
  latency_ms: number | null
  reply?: string
}

export type NoteLang = 'both' | 'zh' | 'en'
