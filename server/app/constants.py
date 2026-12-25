"""Shared constants: note modules, backend identifiers, cue defaults."""

from __future__ import annotations

MODULES: list[str] = [
    "overview",
    "vocabulary",
    "phrases",
    "expressions",
    "hard_sentences",
    "culture",
    "practice",
]

MODULE_TITLES: dict[str, str] = {
    "overview": "内容概览",
    "vocabulary": "核心词汇",
    "phrases": "短语词组",
    "expressions": "地道表达",
    "hard_sentences": "长难句",
    "culture": "文化背景",
    "practice": "口语练习",
}

# Modules that list items; everything except ``overview``.
ITEM_MODULES: list[str] = [m for m in MODULES if m != "overview"]

# Default per-module cap -> settings key in note_prefs.
MODULE_LIMIT_KEYS: dict[str, str] = {
    "vocabulary": "max_vocabulary",
    "phrases": "max_phrases",
    "expressions": "max_expressions",
    "hard_sentences": "max_hard_sentences",
    "culture": "max_culture",
    "practice": "max_practice",
}

DEFAULT_LIMITS: dict[str, int] = {
    "vocabulary": 20,
    "phrases": 15,
    "expressions": 12,
    "hard_sentences": 8,
    "culture": 6,
    "practice": 5,
}

# Stable id prefix for each item module (``vocab_001`` etc.).
ID_PREFIX: dict[str, str] = {
    "vocabulary": "vocab",
    "phrases": "phrase",
    "expressions": "expr",
    "hard_sentences": "hard",
    "culture": "culture",
    "practice": "practice",
}

# Transcription choices exposed in settings.
# This 16 GB machine defaults to the lightweight 0.6B model (about 1.2 GB RAM);
# the larger 1.7B model stays selectable for users who want maximum accuracy.
BACKENDS: dict[str, dict] = {
    "qwen3-0.6b": {
        "label": "Qwen3-ASR-0.6B + ForcedAligner",
        "description": "默认（轻量）。约 1.2 GB 内存，速度快；支持中英混说，精度略低于 1.7B。",
        "engine": "qwen3",
        "model": "Qwen/Qwen3-ASR-0.6B",
        "aligner": "Qwen/Qwen3-ForcedAligner-0.6B",
    },
    "qwen3-1.7b": {
        "label": "Qwen3-ASR-1.7B + ForcedAligner",
        "description": "高精度（约 3.4 GB 内存，加载峰值高；16 GB 机器建议先关闭其他大内存应用）。",
        "engine": "qwen3",
        "model": "Qwen/Qwen3-ASR-1.7B",
        "aligner": "Qwen/Qwen3-ForcedAligner-0.6B",
    },
    "apple-en": {
        "label": "Apple Speech（仅纯英文）",
        "description": "macOS 系统能力，零模型下载、速度极快；中英混说会退化，不要用于混说内容。",
        "engine": "apple",
        "model": None,
        "aligner": None,
        "locale": "en-US",
    },
}

DEFAULT_BACKEND = "qwen3-0.6b"
PROMPT_VERSION = "v1"

# Chunking limits for Qwen3-ForcedAligner (it performs best on <= 300 s of audio).
MAX_CHUNK_MS = 280_000
MIN_CHUNK_MS = 30_000

# Long-podcast strategy: compress the transcript before generating notes when
# the cue text exceeds this many characters (~4 chars/token) or duration exceeds 90 min.
LONG_TRANSCRIPT_CHAR_THRESHOLD = 180_000
LONG_DURATION_MS = 90 * 60 * 1000

PHASE_LABELS: dict[str, str] = {
    "extracting": "音频提取",
    "transcribing": "转写",
    "aligning": "对齐",
    "generating_notes": "生成笔记",
    "done": "完成",
}
