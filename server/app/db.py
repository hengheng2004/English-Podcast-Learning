"""SQLite helpers (WAL, per-call connections)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  original_filename TEXT,
  source_path TEXT,
  audio_path TEXT,
  cover_path TEXT,
  duration_ms INTEGER DEFAULT 0,
  language TEXT,
  status TEXT NOT NULL,
  phase TEXT,
  progress REAL DEFAULT 0,
  failed_phase TEXT,
  error TEXT,
  backend TEXT,
  asr_model TEXT,
  last_played_ms INTEGER DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transcripts (
  episode_id TEXT PRIMARY KEY REFERENCES episodes(id) ON DELETE CASCADE,
  schema_version TEXT NOT NULL,
  data TEXT NOT NULL,
  transcript_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS note_modules (
  episode_id TEXT NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
  module TEXT NOT NULL,
  status TEXT NOT NULL,
  content TEXT,
  model TEXT,
  prompt_version TEXT,
  cache_key TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (episode_id, module)
);

CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  episode_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  payload TEXT,
  status TEXT NOT NULL,
  attempts INTEGER DEFAULT 0,
  error TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, id);
CREATE INDEX IF NOT EXISTS idx_jobs_episode ON jobs(episode_id);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  episode_id TEXT NOT NULL,
  type TEXT NOT NULL,
  payload TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_episode ON events(episode_id, id);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS favorites (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  episode_id TEXT NOT NULL,
  module TEXT NOT NULL,
  item_id TEXT NOT NULL,
  front TEXT NOT NULL,
  back TEXT NOT NULL,
  anchor_ms INTEGER,
  cue_id TEXT,
  created_at TEXT NOT NULL,
  UNIQUE (episode_id, module, item_id)
);
CREATE INDEX IF NOT EXISTS idx_favorites_episode ON favorites(episode_id);

-- 个人摘抄 (user-curated excerpts: original English + Chinese translation)
CREATE TABLE IF NOT EXISTS excerpts (
  id TEXT PRIMARY KEY,
  episode_id TEXT NOT NULL,
  original_text TEXT NOT NULL,
  translation TEXT NOT NULL DEFAULT '',
  cue_id TEXT,
  start_ms INTEGER,
  end_ms INTEGER,
  anchor_verified INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT 'manual',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_excerpts_episode ON excerpts(episode_id, created_at);

-- P3 preview: simple review items (kept for forward compatibility)
CREATE TABLE IF NOT EXISTS review_items (
  id TEXT PRIMARY KEY,
  episode_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  front TEXT NOT NULL,
  back TEXT NOT NULL,
  anchor_ms INTEGER,
  favorite INTEGER DEFAULT 0,
  srs TEXT,
  created_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def connect() -> sqlite3.Connection:
    config.ensure_dirs()
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    config.ensure_dirs()
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def loads(value: str | None, default: Any = None) -> Any:
    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
