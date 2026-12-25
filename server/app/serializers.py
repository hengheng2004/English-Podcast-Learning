"""JSON serializers shared by API routes."""

from __future__ import annotations

from typing import Any

from . import config, events
from .constants import MODULES


def _file_ok(path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def episode_artifacts(episode_id: str) -> dict[str, bool]:
    lib = config.LIBRARY_DIR / episode_id
    return {
        "has_audio": _file_ok(lib / "audio.m4a"),
        "has_cover": _file_ok(lib / "cover.jpg"),
        "has_transcript": _file_ok(lib / "cues.json") and _file_ok(lib / "transcript.json"),
    }


def serialize_episode(row: dict[str, Any]) -> dict[str, Any]:
    eid = row["id"]
    artifacts = episode_artifacts(eid)
    notes = events.get_notes_status(eid)
    has_audio = artifacts["has_audio"]
    has_cover = artifacts["has_cover"]
    return {
        "id": eid,
        "title": row["title"],
        "original_filename": row.get("original_filename"),
        "duration_ms": int(row.get("duration_ms") or 0),
        "language": row.get("language"),
        "status": row["status"],
        "phase": row.get("phase"),
        "progress": float(row.get("progress") or 0),
        "failed_phase": row.get("failed_phase"),
        "error": row.get("error"),
        "backend": row.get("backend"),
        "asr_model": row.get("asr_model"),
        "last_played_ms": int(row.get("last_played_ms") or 0),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "notes": notes,
        "notes_ready": sum(1 for m in MODULES if notes.get(m) == "ready"),
        "notes_total": len(MODULES),
        "has_audio": has_audio,
        "has_cover": has_cover,
        "has_transcript": artifacts["has_transcript"],
        "audio_url": f"/api/episodes/{eid}/audio" if has_audio else None,
        "cover_url": f"/api/episodes/{eid}/cover?v={row['updated_at']}" if has_cover else None,
    }
