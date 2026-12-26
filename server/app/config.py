"""Runtime configuration. Everything lives inside the project folder by default."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("PODCAST_STUDY_DATA_DIR") or ROOT / "data").expanduser().resolve()
LIBRARY_DIR = DATA_DIR / "library"
DB_PATH = DATA_DIR / "app.sqlite3"
MODELS_DIR = ROOT / "models" / "hf-cache"
WEB_DIST = ROOT / "web" / "dist"
BIN_DIR = ROOT / "bin"
NATIVE_DIR = ROOT / "native"

# Models are always loaded from the project-local HF cache. Downloading is done
# by scripts/setup_models.py which overrides HF_HUB_OFFLINE for its own process.
os.environ.setdefault("HF_HOME", str(MODELS_DIR))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

HOST = os.environ.get("PODCAST_STUDY_HOST", "127.0.0.1")
PORT = int(os.environ.get("PODCAST_STUDY_PORT", "8000"))

ALLOWED_EXTENSIONS = {
    ".mp3",
    ".m4a",
    ".wav",
    ".aac",
    ".flac",
    ".ogg",
    ".mp4",
    ".mov",
    ".webm",
    ".mkv",
}

DEFAULT_SETTINGS: dict = {
    "llm_profiles": [],
    "active_profile_id": None,
    "transcription": {
        "backend": "qwen3-0.6b",
        "locale": "auto",
        "cue": {
            "version": "sentence-v2",
            # legacy parameters (classic-v1)
            "max_units": 16.0,
            "max_duration_ms": 9000,
            "pause_ms": 600,
            "clause_break_min_units": 8.0,
            # sentence-first parameters (sentence-v2)
            "max_sentence_units": 30.0,
            "max_sentence_duration_ms": 12000,
            "min_piece_units": 5.0,
            "sentence_pause_ms": 1200,
            "clause_pause_ms": 300,
        },
    },
    "note_prefs": {
        "auto_generate_all": True,
        "enabled_modules": {
            "overview": True,
            "vocabulary": True,
            "phrases": True,
            "expressions": True,
            "hard_sentences": True,
            "culture": True,
            "practice": True,
        },
        "max_vocabulary": 20,
        "max_phrases": 15,
        "max_expressions": 12,
        "max_hard_sentences": 8,
        "max_culture": 6,
        "max_practice": 5,
    },
    "upload": {
        "max_file_mb": 1024,
        "max_duration_minutes": 180,
    },
    "storage": {
        "retain_original": False,
        "keep_asr_wav": False,
    },
}


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
