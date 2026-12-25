"""Episode event log + snapshots used by SSE and API responses."""

from __future__ import annotations

from typing import Any

from . import config
from .constants import MODULES
from .db import dumps, get_conn, loads, now_iso


def emit(episode_id: str, event_type: str, payload: dict[str, Any] | None = None) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO events(episode_id, type, payload, created_at) VALUES(?, ?, ?, ?)",
            (episode_id, event_type, dumps(payload or {}), now_iso()),
        )
        return int(cur.lastrowid)


def list_events(episode_id: str, after_id: int = 0, limit: int = 200) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, episode_id, type, payload, created_at FROM events "
            "WHERE episode_id = ? AND id > ? ORDER BY id LIMIT ?",
            (episode_id, after_id, limit),
        ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["payload"] = loads(item.get("payload"), {})
        out.append(item)
    return out


def get_episode_row(episode_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
    return dict(row) if row else None


def get_notes_status(episode_id: str) -> dict[str, str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT module, status FROM note_modules WHERE episode_id = ?", (episode_id,)
        ).fetchall()
    statuses = {row["module"]: row["status"] for row in rows}
    return {module: statuses.get(module, "pending") for module in MODULES}


def build_snapshot(episode_id: str) -> dict[str, Any]:
    episode = get_episode_row(episode_id)
    if episode is None:
        return {"id": episode_id, "status": "deleted"}
    notes = get_notes_status(episode_id)
    active = []
    with get_conn() as conn:
        for row in conn.execute(
            "SELECT id, kind, payload, status FROM jobs WHERE episode_id = ? "
            "AND status IN ('queued', 'running') ORDER BY id",
            (episode_id,),
        ):
            active.append(
                {
                    "id": row["id"],
                    "kind": row["kind"],
                    "status": row["status"],
                    "payload": loads(row["payload"], {}),
                }
            )
    return {
        "id": episode["id"],
        "title": episode["title"],
        "status": episode["status"],
        "phase": episode["phase"],
        "progress": episode["progress"],
        "failed_phase": episode["failed_phase"],
        "error": episode["error"],
        "duration_ms": episode["duration_ms"],
        "backend": episode["backend"],
        "asr_model": episode["asr_model"],
        "last_played_ms": episode["last_played_ms"],
        "notes": notes,
        "active_jobs": active,
        "updated_at": episode["updated_at"],
    }


def phase_label(phase: str | None) -> str:
    return config_phase_labels().get(phase or "", phase or "")


def config_phase_labels() -> dict[str, str]:
    from .constants import PHASE_LABELS

    return PHASE_LABELS
