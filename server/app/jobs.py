"""Job queue helpers (SQLite table ``jobs``)."""

from __future__ import annotations

import sqlite3
from typing import Any

from .db import connect, dumps, get_conn, loads, now_iso


def enqueue(episode_id: str, kind: str, payload: dict | None = None) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO jobs(episode_id, kind, payload, status, attempts, created_at) "
            "VALUES(?, ?, ?, 'queued', 0, ?)",
            (episode_id, kind, dumps(payload or {}), now_iso()),
        )
        return int(cur.lastrowid)


def active_jobs(episode_id: str | None = None) -> list[dict[str, Any]]:
    """Jobs that are queued or running (optionally for one episode)."""
    sql = "SELECT * FROM jobs WHERE status IN ('queued', 'running')"
    params: tuple = ()
    if episode_id is not None:
        sql += " AND episode_id = ?"
        params = (episode_id,)
    sql += " ORDER BY id"
    with get_conn() as conn:
        return [dict(row) for row in conn.execute(sql, params)]


def has_active_job(episode_id: str, kind: str | None = None, module: str | None = None) -> bool:
    for job in active_jobs(episode_id):
        if kind is not None and job["kind"] != kind:
            continue
        if module is not None and (loads(job.get("payload"), {}) or {}).get("module") != module:
            continue
        return True
    return False


def requeue_running_jobs() -> int:
    """Called on worker startup: interrupted jobs go back to the queue."""
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE jobs SET status = 'queued', started_at = NULL WHERE status = 'running'"
        )
        return cur.rowcount


def claim_next_job() -> dict[str, Any] | None:
    conn = connect()
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM jobs WHERE status = 'queued' ORDER BY id LIMIT 1"
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        now = now_iso()
        conn.execute(
            "UPDATE jobs SET status = 'running', attempts = attempts + 1, started_at = ? WHERE id = ?",
            (now, row["id"]),
        )
        conn.execute("COMMIT")
        job = dict(row)
        job["status"] = "running"
        job["attempts"] = int(job.get("attempts") or 0) + 1
        job["started_at"] = now
        return job
    except sqlite3.Error:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def finish_job(job_id: int, status: str = "done", error: str | None = None) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE jobs SET status = ?, error = ?, finished_at = ? WHERE id = ?",
            (status, error, now_iso(), job_id),
        )


def cancel_queued_jobs(episode_id: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'cancelled', finished_at = ? "
            "WHERE episode_id = ? AND status = 'queued'",
            (now_iso(), episode_id),
        )


def delete_jobs_for_episode(episode_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM jobs WHERE episode_id = ?", (episode_id,))
        conn.execute("DELETE FROM events WHERE episode_id = ?", (episode_id,))
