"""Episodes API: upload, history, detail, SSE events, retry, transcript, notes."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from server.app import config, events, jobs
from server.app.constants import BACKENDS, DEFAULT_BACKEND, ITEM_MODULES, MODULES, MODULE_TITLES
from server.app.db import dumps, get_conn, loads, now_iso
from server.app.serializers import serialize_episode
from server.app.settings_store import active_profile, load_settings
from server.llm.custom import (
    CUSTOM_ITEM_MODULES,
    MANUAL_SOURCE,
    generate_custom_item,
    make_manual_item_id,
)
from server.llm.provider import LLMError
from server.llm.validate import dedupe_key, exact_quote, normalize_text

logger = logging.getLogger("podcast_study.api.episodes")
router = APIRouter()


def _get_episode_or_404(episode_id: str) -> dict[str, Any]:
    row = events.get_episode_row(episode_id)
    if row is None:
        raise HTTPException(status_code=404, detail="剧集不存在")
    return row


@router.post("/episodes", status_code=201)
async def create_episode(file: UploadFile = File(...), title: str | None = Form(default=None)):
    settings = load_settings()
    max_mb = int((settings.get("upload") or {}).get("max_file_mb") or 1024)
    max_bytes = max_mb * 1024 * 1024

    raw_name = Path(file.filename or "").name
    ext = Path(raw_name).suffix.lower()
    if not raw_name or ext not in config.ALLOWED_EXTENSIONS:
        supported = " / ".join(sorted(e.lstrip(".") for e in config.ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式 {ext or '(无扩展名)'}。支持：{supported}",
        )

    episode_id = f"ep_{uuid4().hex[:12]}"
    lib = config.LIBRARY_DIR / episode_id
    lib.mkdir(parents=True, exist_ok=True)
    dest = lib / f"original{ext}"
    total = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"文件超过大小上限 {max_mb} MB（可在设置页调整）",
                    )
                out.write(chunk)
        if total == 0:
            raise HTTPException(status_code=400, detail="上传的文件为空")
    except Exception:
        shutil.rmtree(lib, ignore_errors=True)
        raise
    finally:
        await file.close()

    clean_title = " ".join((title or "").strip().split()) or Path(raw_name).stem
    clean_title = clean_title[:200] or "未命名播客"
    now = now_iso()
    backend = str((settings.get("transcription") or {}).get("backend") or DEFAULT_BACKEND)
    spec = BACKENDS.get(backend, BACKENDS[DEFAULT_BACKEND])
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO episodes(id, title, original_filename, source_path, duration_ms, status, progress, "
            "backend, asr_model, last_played_ms, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, 0, 'queued', 0, ?, ?, 0, ?, ?)",
            (
                episode_id,
                clean_title,
                raw_name,
                str(dest),
                backend,
                spec.get("model") or "SpeechTranscriber",
                now,
                now,
            ),
        )
    jobs.enqueue(episode_id, "process", {})
    logger.info("episode %s uploaded (%s, %.1f MB)", episode_id, raw_name, total / 1024 / 1024)
    return {"id": episode_id}


@router.get("/episodes")
def list_episodes(q: str = Query(default=""), sort: str = Query(default="newest")):
    order = {
        "newest": "created_at DESC, id DESC",
        "oldest": "created_at ASC, id ASC",
        "title": "title COLLATE NOCASE ASC, created_at DESC",
        "duration": "duration_ms DESC, created_at DESC",
        "updated": "updated_at DESC, created_at DESC",
    }.get(sort, "created_at DESC, id DESC")
    sql = "SELECT * FROM episodes"
    params: list[Any] = []
    query = (q or "").strip()
    if query:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += " WHERE title LIKE ? ESCAPE '\\'"
        params.append(f"%{escaped}%")
    sql += f" ORDER BY {order}"
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    items = [serialize_episode(dict(row)) for row in rows]
    return {"items": items, "total": len(items)}


@router.get("/episodes/{episode_id}")
def get_episode(episode_id: str):
    row = _get_episode_or_404(episode_id)
    data = serialize_episode(row)
    data["active_jobs"] = [
        {
            "id": j["id"],
            "kind": j["kind"],
            "status": j["status"],
            "payload": loads(j.get("payload"), {}),
        }
        for j in jobs.active_jobs(episode_id)
    ]
    return data


class EpisodePatch(BaseModel):
    title: str | None = None
    last_played_ms: int | None = None


@router.patch("/episodes/{episode_id}")
def patch_episode(episode_id: str, body: EpisodePatch):
    row = _get_episode_or_404(episode_id)
    updates: dict[str, Any] = {}
    if body.title is not None:
        title = " ".join(body.title.strip().split())
        if not title:
            raise HTTPException(status_code=400, detail="标题不能为空")
        updates["title"] = title[:200]
    if body.last_played_ms is not None:
        pos = max(0, int(body.last_played_ms))
        duration = int(row.get("duration_ms") or 0)
        if duration > 0:
            pos = min(pos, duration)
        updates["last_played_ms"] = pos
    if updates:
        if "title" in updates:
            updates["updated_at"] = now_iso()
        cols = ", ".join(f"{key} = ?" for key in updates)
        with get_conn() as conn:
            conn.execute(
                f"UPDATE episodes SET {cols} WHERE id = ?",
                [*updates.values(), episode_id],
            )
    return serialize_episode(_get_episode_or_404(episode_id))


@router.delete("/episodes/{episode_id}")
def delete_episode(episode_id: str):
    _get_episode_or_404(episode_id)
    jobs.cancel_queued_jobs(episode_id)
    jobs.delete_jobs_for_episode(episode_id)
    with get_conn() as conn:
        conn.execute("DELETE FROM favorites WHERE episode_id = ?", (episode_id,))
        conn.execute("DELETE FROM review_items WHERE episode_id = ?", (episode_id,))
        conn.execute("DELETE FROM excerpts WHERE episode_id = ?", (episode_id,))
        conn.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
    shutil.rmtree(config.LIBRARY_DIR / episode_id, ignore_errors=True)
    logger.info("episode %s deleted", episode_id)
    return {"ok": True}


@router.post("/episodes/{episode_id}/retry")
def retry_episode(episode_id: str):
    row = _get_episode_or_404(episode_id)
    if row["status"] in ("queued", "processing") or jobs.has_active_job(episode_id):
        raise HTTPException(status_code=409, detail="该剧集正在处理中，请稍候")
    with get_conn() as conn:
        conn.execute(
            "UPDATE episodes SET status = 'queued', phase = NULL, error = NULL, failed_phase = NULL, "
            "updated_at = ? WHERE id = ?",
            (now_iso(), episode_id),
        )
    job_id = jobs.enqueue(episode_id, "process", {})
    logger.info("episode %s retry queued (job #%s)", episode_id, job_id)
    return {"ok": True, "id": episode_id, "job_id": job_id}


# ---------------------------------------------------------------------------
# SSE: snapshot + incremental events with Last-Event-ID resume
# ---------------------------------------------------------------------------


@router.get("/episodes/{episode_id}/events")
async def episode_events(
    episode_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after: str | None = Query(default=None),
):
    _get_episode_or_404(episode_id)
    try:
        start_id = int(last_event_id or after or 0)
    except ValueError:
        start_id = 0

    async def event_stream():
        last_id = start_id
        snapshot = events.build_snapshot(episode_id)
        yield f"event: snapshot\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
        if snapshot.get("status") == "deleted":
            return
        idle_ticks = 0
        while True:
            if await request.is_disconnected():
                return
            snapshot = events.build_snapshot(episode_id)
            if snapshot.get("status") == "deleted":
                return
            new_events = events.list_events(episode_id, after_id=last_id, limit=200)
            if new_events:
                for evt in new_events:
                    last_id = int(evt["id"])
                    data = json.dumps(evt["payload"], ensure_ascii=False)
                    yield f"id: {evt['id']}\nevent: {evt['type']}\ndata: {data}\n\n"
                idle_ticks = 0
                continue  # immediately check for more events / close condition
            active = bool(snapshot.get("active_jobs"))
            terminal = snapshot.get("status") in ("ready", "partial", "failed", "cancelled")
            if terminal and not active:
                return
            idle_ticks += 1
            if idle_ticks % 25 == 0:  # ~7.5 s at 300 ms poll
                yield ": heartbeat\n\n"
            await asyncio.sleep(0.3)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# Transcript / notes
# ---------------------------------------------------------------------------


@router.get("/episodes/{episode_id}/transcript")
def get_transcript(episode_id: str):
    _get_episode_or_404(episode_id)
    lib = config.LIBRARY_DIR / episode_id
    cues_path = lib / "cues.json"
    transcript_path = lib / "transcript.json"
    if not cues_path.is_file() or not transcript_path.is_file():
        raise HTTPException(status_code=404, detail="转写尚未完成")
    cues_doc = loads(cues_path.read_text(encoding="utf-8"), {}) or {}
    transcript = loads(transcript_path.read_text(encoding="utf-8"), {}) or {}
    cues = cues_doc.get("cues") or []
    return {
        "schema": cues_doc.get("schema"),
        "episode_id": episode_id,
        "cue_count": len(cues),
        "cues": cues,
        "options": cues_doc.get("options"),
        "transcript": {
            "schema": transcript.get("schema"),
            "backend": transcript.get("backend"),
            "model": transcript.get("model"),
            "locale": transcript.get("locale"),
            "duration_ms": transcript.get("duration_ms"),
            "metadata": transcript.get("metadata") or {},
        },
    }


def _note_row_to_dict(module: str, row: dict[str, Any] | None) -> dict[str, Any]:
    content = loads(row.get("content"), None) if row else None
    if content is None:
        count = 0
    elif module == "overview":
        count = len(content.get("sections") or []) if isinstance(content, dict) else 0
    else:
        count = len(content.get("items") or []) if isinstance(content, dict) else 0
    return {
        "module": module,
        "title": MODULE_TITLES[module],
        "status": (row or {}).get("status") or "pending",
        "content": content,
        "count": count,
        "model": (row or {}).get("model"),
        "prompt_version": (row or {}).get("prompt_version"),
        "error": (row or {}).get("error"),
        "updated_at": (row or {}).get("updated_at"),
    }


@router.get("/episodes/{episode_id}/notes")
def get_notes(episode_id: str):
    _get_episode_or_404(episode_id)
    with get_conn() as conn:
        rows = {
            row["module"]: dict(row)
            for row in conn.execute(
                "SELECT * FROM note_modules WHERE episode_id = ?", (episode_id,)
            ).fetchall()
        }
    modules = [_note_row_to_dict(module, rows.get(module)) for module in MODULES]
    return {"episode_id": episode_id, "modules": modules}


@router.post("/episodes/{episode_id}/resegment")
def resegment_episode_endpoint(episode_id: str):
    """Re-split subtitles/cues with the current segmentation settings (no re-transcription, no LLM).

    Existing note anchors and favorites are re-attached by verbatim quote or timing.
    """
    _get_episode_or_404(episode_id)
    lib = config.LIBRARY_DIR / episode_id
    if not (lib / "cues.json").is_file() or not (lib / "transcript.json").is_file():
        raise HTTPException(status_code=409, detail="转写尚未完成，无法重新切句")
    if jobs.has_active_job(episode_id):
        raise HTTPException(status_code=409, detail="当前有任务正在进行中，请稍候再试")
    from server.pipeline.resegment import ResegmentError, resegment_episode

    try:
        result = resegment_episode(episode_id)
    except ResegmentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, **result}


@router.post("/episodes/{episode_id}/notes/{module}/regenerate")
def regenerate_note(episode_id: str, module: str):
    _get_episode_or_404(episode_id)
    if module not in MODULES:
        raise HTTPException(status_code=400, detail=f"未知的笔记模块：{module}")
    lib = config.LIBRARY_DIR / episode_id
    if not (lib / "cues.json").is_file():
        raise HTTPException(status_code=409, detail="转写尚未完成，暂时无法生成笔记")
    if jobs.has_active_job(episode_id):
        raise HTTPException(status_code=409, detail="当前有任务正在进行中，请等待完成后再试")
    now = now_iso()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO note_modules(episode_id, module, status, created_at, updated_at) "
            "VALUES(?, ?, 'generating', ?, ?) ON CONFLICT(episode_id, module) DO UPDATE SET "
            "status = 'generating', error = NULL, updated_at = excluded.updated_at",
            (episode_id, module, now, now),
        )
    job_id = jobs.enqueue(episode_id, "regenerate_note", {"module": module})
    logger.info("episode %s module %s regenerate queued (job #%s)", episode_id, module, job_id)
    return {"ok": True, "queued": True, "job_id": job_id}


# ---------------------------------------------------------------------------
# Selection mode: add / delete individual note items
# ---------------------------------------------------------------------------


class CustomItemRequest(BaseModel):
    cue_id: str
    quote: str


def _cues_for_episode(episode_id: str) -> list[dict[str, Any]]:
    lib = config.LIBRARY_DIR / episode_id
    cues_path = lib / "cues.json"
    if not cues_path.is_file() or not (lib / "transcript.json").is_file():
        raise HTTPException(status_code=409, detail="转写尚未完成，无法添加笔记")
    doc = loads(cues_path.read_text(encoding="utf-8"), {}) or {}
    return list(doc.get("cues") or [])


def _canonical_cue_quote(cue_text: str, raw_quote: str) -> str:
    cleaned = (raw_quote or "").strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="选中内容不能为空")
    if len(cleaned) > 2000:
        raise HTTPException(status_code=422, detail="选中内容过长，请选择同一句内的片段")
    nq = normalize_text(cleaned)
    if not nq or nq not in normalize_text(cue_text):
        raise HTTPException(status_code=422, detail="所选内容不在该句中，请重新选择")
    exact = exact_quote(cleaned, cue_text)
    if normalize_text(exact) != nq:
        raise HTTPException(status_code=422, detail="所选内容与原文不完全一致，请重新选择")
    return exact


def _module_row(episode_id: str, module: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM note_modules WHERE episode_id = ? AND module = ?",
            (episode_id, module),
        ).fetchone()
    return dict(row) if row else None


@router.post("/episodes/{episode_id}/notes/{module}/items")
def add_note_item(episode_id: str, module: str, body: CustomItemRequest):
    """Generate one note item from a selected span in a single cue and append it."""
    _get_episode_or_404(episode_id)
    if module not in CUSTOM_ITEM_MODULES:
        raise HTTPException(status_code=400, detail=f"不支持从选区添加到模块：{module}")
    cues = _cues_for_episode(episode_id)
    cue = next((c for c in cues if str(c.get("id")) == body.cue_id), None)
    if cue is None:
        raise HTTPException(status_code=422, detail="所选原句不存在，请重新选择")
    cue_text = str(cue.get("text") or "")
    selected_quote = _canonical_cue_quote(cue_text, body.quote)

    row = _module_row(episode_id, module)
    status = str((row or {}).get("status") or "pending")
    if status == "generating":
        raise HTTPException(status_code=409, detail="该模块正在生成中，请稍候再添加")
    content = loads((row or {}).get("content"), None)
    existing_items = list(content.get("items") or []) if isinstance(content, dict) else []

    if module == "hard_sentences":
        sentence_key = normalize_text(cue_text)
        if any(dedupe_key(module, item) == sentence_key for item in existing_items if isinstance(item, dict)):
            raise HTTPException(status_code=409, detail=f"该条目已存在于「{MODULE_TITLES[module]}」中")

    settings = load_settings()
    profile = active_profile(settings)
    if profile is None:
        raise HTTPException(
            status_code=400,
            detail="尚未配置 LLM Profile：请打开「设置」添加并启用一个 OpenAI 兼容配置后重试。",
        )
    try:
        generated = generate_custom_item(
            profile,
            module,
            cue=cue,
            quote=selected_quote,
            cues=cues,
            existing_items=existing_items,
        )
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    key = dedupe_key(module, generated)
    if any(dedupe_key(module, item) == key for item in existing_items if isinstance(item, dict)):
        raise HTTPException(status_code=409, detail=f"该条目已存在于「{MODULE_TITLES[module]}」中")

    new_item = {
        "id": make_manual_item_id(module),
        **generated,
        "source": MANUAL_SOURCE,
    }
    now = now_iso()
    fresh = _module_row(episode_id, module)
    fresh_status = str((fresh or {}).get("status") or "pending")
    if fresh_status == "generating":
        raise HTTPException(status_code=409, detail="该模块正在生成中，请稍候再添加")
    fresh_content = loads((fresh or {}).get("content"), None)
    fresh_items = list(fresh_content.get("items") or []) if isinstance(fresh_content, dict) else []
    if any(dedupe_key(module, item) == key for item in fresh_items if isinstance(item, dict)):
        raise HTTPException(status_code=409, detail=f"该条目已存在于「{MODULE_TITLES[module]}」中")
    items = sorted(
        [*fresh_items, new_item],
        key=lambda item: int(item.get("start_ms") or 0) if isinstance(item, dict) else 0,
    )
    new_content = dict(fresh_content) if isinstance(fresh_content, dict) else {}
    new_content["items"] = items
    final_status = fresh_status
    if fresh_status in ("pending", "failed") and not fresh_items:
        final_status = "ready"
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO note_modules(episode_id, module, status, content, error, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, NULL, ?, ?) ON CONFLICT(episode_id, module) DO UPDATE SET "
            "status = excluded.status, content = excluded.content, error = NULL, updated_at = excluded.updated_at",
            (episode_id, module, final_status, dumps(new_content), now, now),
        )
    logger.info("episode %s module %s manual item %s added", episode_id, module, new_item["id"])
    return {"ok": True, "module": module, "item": new_item, "count": len(items)}


@router.delete("/episodes/{episode_id}/notes/{module}/items/{item_id}")
def delete_note_item(episode_id: str, module: str, item_id: str):
    """Delete one note item and its favorite. Deletion never affects regeneration."""
    _get_episode_or_404(episode_id)
    if module not in ITEM_MODULES:
        raise HTTPException(status_code=400, detail=f"不支持删除该模块的条目：{module}")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, content FROM note_modules WHERE episode_id = ? AND module = ?",
            (episode_id, module),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="条目不存在")
        if row["status"] == "generating":
            raise HTTPException(status_code=409, detail="该模块正在生成中，请稍候再删除")
        content = loads(row["content"], None)
        items = list(content.get("items") or []) if isinstance(content, dict) else []
        remaining = []
        removed = None
        for item in items:
            if isinstance(item, dict) and str(item.get("id")) == item_id and removed is None:
                removed = item
                continue
            remaining.append(item)
        if removed is None:
            raise HTTPException(status_code=404, detail="条目不存在")
        new_content = dict(content) if isinstance(content, dict) else {}
        new_content["items"] = remaining
        conn.execute(
            "UPDATE note_modules SET content = ?, updated_at = ? WHERE episode_id = ? AND module = ?",
            (dumps(new_content), now_iso(), episode_id, module),
        )
        conn.execute(
            "DELETE FROM favorites WHERE episode_id = ? AND module = ? AND item_id = ?",
            (episode_id, module, item_id),
        )
    logger.info("episode %s module %s item %s deleted", episode_id, module, item_id)
    return {"ok": True, "module": module, "deleted_id": item_id, "count": len(remaining)}
