"""个人摘抄 API: user-curated original English + Chinese translation excerpts."""

from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from server.app import config, events
from server.app.db import get_conn, loads, now_iso
from server.app.settings_store import active_profile, load_settings
from server.llm.custom import translate_excerpt
from server.llm.provider import LLMError
from server.llm.validate import exact_quote, normalize_text

logger = logging.getLogger("podcast_study.api.excerpts")
router = APIRouter()


def _require_episode(episode_id: str) -> dict[str, Any]:
    row = events.get_episode_row(episode_id)
    if row is None:
        raise HTTPException(status_code=404, detail="剧集不存在")
    return row


def _load_cues(episode_id: str) -> list[dict[str, Any]]:
    path = config.LIBRARY_DIR / episode_id / "cues.json"
    if not path.is_file():
        raise HTTPException(status_code=409, detail="转写尚未完成，无法使用摘抄锚点")
    doc = loads(path.read_text(encoding="utf-8"), {}) or {}
    return list(doc.get("cues") or [])


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "episode_id": row["episode_id"],
        "original_text": row["original_text"],
        "translation": row["translation"] or "",
        "cue_id": row["cue_id"],
        "start_ms": row["start_ms"],
        "end_ms": row["end_ms"],
        "anchor_verified": bool(row["anchor_verified"]),
        "source": row["source"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_excerpts(episode_id: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM excerpts WHERE episode_id = ? ORDER BY created_at DESC, rowid DESC",
            (episode_id,),
        ).fetchall()
    return [_serialize(dict(row)) for row in rows]


def _all_rows(episode_id: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM excerpts WHERE episode_id = ? ORDER BY created_at DESC, rowid DESC",
            (episode_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def _duplicate_exists(episode_id: str, original_text: str, *, exclude_id: str | None = None) -> bool:
    key = normalize_text(original_text)
    if not key:
        return False
    for row in _all_rows(episode_id):
        if exclude_id and row["id"] == exclude_id:
            continue
        if normalize_text(row["original_text"]) == key:
            return True
    return False


class ExcerptCreate(BaseModel):
    original_text: str = Field(min_length=1, max_length=4000)
    translation: str | None = Field(default=None, max_length=8000)
    cue_id: str | None = Field(default=None, max_length=40)
    translate: bool = True


class ExcerptUpdate(BaseModel):
    original_text: str | None = Field(default=None, max_length=4000)
    translation: str | None = Field(default=None, max_length=8000)


@router.get("/episodes/{episode_id}/excerpts")
def get_excerpts(episode_id: str):
    _require_episode(episode_id)
    items = list_excerpts(episode_id)
    return {"items": items, "total": len(items)}


@router.post("/episodes/{episode_id}/excerpts", status_code=201)
def create_excerpt(episode_id: str, body: ExcerptCreate):
    _require_episode(episode_id)
    original = body.original_text.strip()
    if not original:
        raise HTTPException(status_code=422, detail="摘抄原文不能为空")

    cue: dict[str, Any] | None = None
    cue_id = (body.cue_id or "").strip() or None
    if cue_id:
        cues = _load_cues(episode_id)
        cue = next((c for c in cues if str(c.get("id")) == cue_id), None)
        if cue is None:
            raise HTTPException(status_code=422, detail="所选原句不存在，请重新选择")
        nq = normalize_text(original)
        if not nq or nq not in normalize_text(cue.get("text")):
            raise HTTPException(status_code=422, detail="所选文字不在该句中，请重新选择")
        original = exact_quote(original, str(cue.get("text") or ""))

    if _duplicate_exists(episode_id, original):
        raise HTTPException(status_code=409, detail="该摘抄已存在")

    translation = ""
    translation_error: str | None = None
    if body.translation is not None:
        translation = body.translation.strip()
    elif body.translate:
        settings = load_settings()
        profile = active_profile(settings)
        if profile is None:
            translation_error = "尚未配置 LLM Profile，已保存原文，可稍后手动填写翻译"
        else:
            try:
                translation = translate_excerpt(
                    profile,
                    original,
                    cue_text=str(cue.get("text") or "") if cue else None,
                )
            except LLMError as exc:
                translation_error = str(exc)

    now = now_iso()
    excerpt_id = f"excerpt_{uuid4().hex[:10]}"
    row = {
        "id": excerpt_id,
        "episode_id": episode_id,
        "original_text": original,
        "translation": translation,
        "cue_id": cue_id if cue else None,
        "start_ms": int(cue.get("start_ms") or 0) if cue else None,
        "end_ms": int(cue.get("end_ms") or 0) if cue else None,
        "anchor_verified": 1 if cue else 0,
        "source": "selection" if cue else "manual",
        "created_at": now,
        "updated_at": now,
    }
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO excerpts(id, episode_id, original_text, translation, cue_id, start_ms, end_ms, "
            "anchor_verified, source, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                row["id"],
                row["episode_id"],
                row["original_text"],
                row["translation"],
                row["cue_id"],
                row["start_ms"],
                row["end_ms"],
                row["anchor_verified"],
                row["source"],
                row["created_at"],
                row["updated_at"],
            ),
        )
    item = _serialize(row)
    logger.info("excerpt %s created for %s (source=%s)", excerpt_id, episode_id, row["source"])
    return {"ok": True, "item": item, "translation_error": translation_error}


@router.patch("/episodes/{episode_id}/excerpts/{excerpt_id}")
def update_excerpt(episode_id: str, excerpt_id: str, body: ExcerptUpdate):
    _require_episode(episode_id)
    if body.original_text is None and body.translation is None:
        raise HTTPException(status_code=400, detail="没有要更新的内容")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM excerpts WHERE episode_id = ? AND id = ?",
            (episode_id, excerpt_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="摘抄不存在")
    current = dict(row)
    new_original = current["original_text"]
    new_translation = current["translation"] or ""
    new_cue_id = current["cue_id"]
    new_start = current["start_ms"]
    new_end = current["end_ms"]
    new_verified = int(current["anchor_verified"])

    if body.original_text is not None:
        candidate = body.original_text.strip()
        if not candidate:
            raise HTTPException(status_code=422, detail="摘抄原文不能为空")
        if _duplicate_exists(episode_id, candidate, exclude_id=excerpt_id):
            raise HTTPException(status_code=409, detail="该摘抄已存在")
        new_original = candidate
        if new_cue_id:
            cues = _load_cues(episode_id)
            cue = next((c for c in cues if str(c.get("id")) == str(new_cue_id)), None)
            nq = normalize_text(candidate)
            if cue is not None and nq and nq in normalize_text(cue.get("text")):
                new_original = exact_quote(candidate, str(cue.get("text") or ""))
                new_start = int(cue.get("start_ms") or 0)
                new_end = int(cue.get("end_ms") or 0)
                new_verified = 1
            else:
                new_cue_id = None
                new_start = None
                new_end = None
                new_verified = 0

    if body.translation is not None:
        new_translation = body.translation.strip()

    now = now_iso()
    with get_conn() as conn:
        conn.execute(
            "UPDATE excerpts SET original_text = ?, translation = ?, cue_id = ?, start_ms = ?, end_ms = ?, "
            "anchor_verified = ?, updated_at = ? WHERE episode_id = ? AND id = ?",
            (
                new_original,
                new_translation,
                new_cue_id,
                new_start,
                new_end,
                new_verified,
                now,
                episode_id,
                excerpt_id,
            ),
        )
        updated = conn.execute(
            "SELECT * FROM excerpts WHERE episode_id = ? AND id = ?",
            (episode_id, excerpt_id),
        ).fetchone()
    return {"ok": True, "item": _serialize(dict(updated))}


@router.delete("/episodes/{episode_id}/excerpts/{excerpt_id}")
def delete_excerpt(episode_id: str, excerpt_id: str):
    _require_episode(episode_id)
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM excerpts WHERE episode_id = ? AND id = ?",
            (episode_id, excerpt_id),
        )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="摘抄不存在")
    return {"ok": True}
