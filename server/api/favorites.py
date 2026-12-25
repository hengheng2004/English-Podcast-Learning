"""Favorites (收藏): note items and sentences saved for later review."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from server.app import events
from server.app.db import get_conn, now_iso

router = APIRouter()


class FavoriteCreate(BaseModel):
    module: str = Field(min_length=1, max_length=40)
    item_id: str = Field(min_length=1, max_length=80)
    front: str = Field(min_length=1, max_length=4000)
    back: str = Field(default="", max_length=8000)
    anchor_ms: int | None = None
    cue_id: str | None = Field(default=None, max_length=20)


def _row_to_dict(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["id"] = str(item["id"])
    return item


@router.get("/favorites")
def list_favorites(module: str | None = Query(default=None)):
    sql = (
        "SELECT f.*, e.title AS episode_title, e.duration_ms AS episode_duration_ms, e.cover_path AS episode_cover "
        "FROM favorites f LEFT JOIN episodes e ON e.id = f.episode_id"
    )
    params: list[Any] = []
    if module:
        sql += " WHERE f.module = ?"
        params.append(module)
    sql += " ORDER BY f.created_at DESC, f.id DESC"
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {"items": [_row_to_dict(row) for row in rows], "total": len(rows)}


@router.post("/episodes/{episode_id}/favorites", status_code=201)
def add_favorite(episode_id: str, body: FavoriteCreate):
    if events.get_episode_row(episode_id) is None:
        raise HTTPException(status_code=404, detail="剧集不存在")
    now = now_iso()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO favorites(episode_id, module, item_id, front, back, anchor_ms, cue_id, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(episode_id, module, item_id) DO UPDATE SET "
            "front = excluded.front, back = excluded.back, anchor_ms = excluded.anchor_ms, cue_id = excluded.cue_id",
            (
                episode_id,
                body.module,
                body.item_id,
                body.front,
                body.back,
                body.anchor_ms,
                body.cue_id,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM favorites WHERE episode_id = ? AND module = ? AND item_id = ?",
            (episode_id, body.module, body.item_id),
        ).fetchone()
    return _row_to_dict(row)


@router.delete("/episodes/{episode_id}/favorites/{module}/{item_id}")
def remove_favorite(episode_id: str, module: str, item_id: str):
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM favorites WHERE episode_id = ? AND module = ? AND item_id = ?",
            (episode_id, module, item_id),
        )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="收藏不存在")
    return {"ok": True}
