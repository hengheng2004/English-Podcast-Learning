"""Test configuration: isolate the SQLite DB / library into a temp directory."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TEST_DATA_DIR = Path(tempfile.mkdtemp(prefix="podcast-study-tests-"))
os.environ["PODCAST_STUDY_DATA_DIR"] = str(_TEST_DATA_DIR)
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import pytest  # noqa: E402


@pytest.fixture()
def clean_db():
    from server.app import config
    from server.app.db import get_conn, init_db

    init_db()
    with get_conn() as conn:
        for table in ("favorites", "excerpts", "events", "jobs", "note_modules", "transcripts", "episodes", "settings", "review_items"):
            conn.execute(f"DELETE FROM {table}")
    for child in config.LIBRARY_DIR.glob("*"):
        import shutil

        shutil.rmtree(child, ignore_errors=True)
    from server.llm.provider import clear_probe_cache

    clear_probe_cache()
    yield
