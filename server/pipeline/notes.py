"""Worker-side note generation: per-module status rows, cache keys, parallel calls."""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from server.app import events
from server.app.constants import (
    LONG_DURATION_MS,
    LONG_TRANSCRIPT_CHAR_THRESHOLD,
    MODULES,
    MODULE_TITLES,
    PROMPT_VERSION,
)
from server.app.db import dumps, get_conn, loads, now_iso
from server.app.settings_store import active_profile, load_settings
from server.llm.custom import is_manual_item, merge_manual_items
from server.llm.generate import build_condensed_transcript, effective_limit, generate_module
from server.llm.prompts import render_cue_lines
from server.llm.provider import LLMError

logger = logging.getLogger("podcast_study.notes")


class NoteJobAbort(RuntimeError):
    """Raised when the episode was deleted while a note job is running."""


def _episode_exists(episode_id: str) -> bool:
    with get_conn() as conn:
        return conn.execute("SELECT 1 FROM episodes WHERE id = ?", (episode_id,)).fetchone() is not None


def _load_cues(library_dir: Path) -> list[dict[str, Any]]:
    path = library_dir / "cues.json"
    if not path.is_file():
        raise NoteJobAbort("cues.json 不存在，无法生成笔记")
    doc = json.loads(path.read_text(encoding="utf-8"))
    return list(doc.get("cues") or [])


def _transcript_hash(cues_doc: dict[str, Any]) -> str:
    from server.pipeline.postprocess import canonical_transcript_hash

    return canonical_transcript_hash(cues_doc)


def selected_modules(settings: dict) -> list[str]:
    prefs = settings.get("note_prefs") or {}
    if prefs.get("auto_generate_all", True):
        return list(MODULES)
    enabled = prefs.get("enabled_modules") or {}
    chosen = [m for m in MODULES if enabled.get(m, True)]
    return chosen or list(MODULES)


def _module_count(module: str, content: dict[str, Any] | None) -> int:
    if not content:
        return 0
    if module == "overview":
        return len(content.get("sections") or [])
    return len(content.get("items") or [])


def _set_module(episode_id: str, module: str, status: str, **fields: Any) -> None:
    now = now_iso()
    cols = ["status", "updated_at"]
    values: list[Any] = [status, now]
    for key, value in fields.items():
        cols.append(key)
        values.append(value)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO note_modules(episode_id, module, status, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?) ON CONFLICT(episode_id, module) DO NOTHING",
            (episode_id, module, status, now, now),
        )
        assignments = ", ".join(f"{col} = ?" for col in cols)
        conn.execute(
            f"UPDATE note_modules SET {assignments} WHERE episode_id = ? AND module = ?",
            (*values, episode_id, module),
        )


def _get_module_rows(episode_id: str) -> dict[str, dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM note_modules WHERE episode_id = ?", (episode_id,)
        ).fetchall()
    return {row["module"]: dict(row) for row in rows}


def _overall_note_status(episode_id: str, modules: list[str]) -> tuple[str, dict[str, str]]:
    rows = _get_module_rows(episode_id)
    statuses = {m: (rows.get(m, {}).get("status") or "pending") for m in modules}
    if modules and all(statuses[m] == "ready" for m in modules):
        return "ready", statuses
    return "partial", statuses


def _update_episode_progress(episode_id: str, progress: float) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE episodes SET progress = ?, updated_at = ? WHERE id = ?",
            (round(min(max(progress, 0.0), 0.999), 4), now_iso(), episode_id),
        )


def generate_notes_for_episode(
    episode_id: str,
    library_dir: Path,
    *,
    only_modules: list[str] | None = None,
    force: bool = False,
    update_episode_progress: bool = True,
) -> dict[str, Any]:
    """Generate the modules that are missing / stale / failed (or forced)."""
    settings = load_settings()
    profile = active_profile(settings)
    cues = _load_cues(library_dir)
    cues_doc = {"cues": cues}
    transcript_hash = _transcript_hash(cues_doc)

    configured = selected_modules(settings)
    if only_modules is not None:
        targets = [m for m in only_modules if m in MODULES]
    else:
        targets = [m for m in configured if m in MODULES]
    # Manual mode: transcribe + caption only; each note module is generated on demand.
    auto_generate = bool((settings.get("note_prefs") or {}).get("auto_generate_all", True))
    if only_modules is None and not auto_generate:
        status, statuses = _overall_note_status(episode_id, configured)
        return {"status": status, "modules": statuses, "generated": []}
    # Practice always runs after the other modules.
    ordered_targets = [m for m in targets if m != "practice"] + (["practice"] if "practice" in targets else [])

    rows = _get_module_rows(episode_id)
    model_name = (profile or {}).get("model") or ""
    pending: list[str] = []
    for module in ordered_targets:
        row = rows.get(module)
        expected_key = (
            _cache_key(transcript_hash, module, PROMPT_VERSION, model_name) if model_name else None
        )
        if (
            not force
            and row
            and row.get("status") == "ready"
            and expected_key is not None
            and row.get("cache_key") == expected_key
        ):
            continue
        pending.append(module)

    if not pending:
        status, statuses = _overall_note_status(episode_id, configured)
        return {"status": status, "modules": statuses, "generated": []}

    if profile is None:
        message = "尚未配置 LLM Profile：请打开「设置」添加并启用一个 OpenAI 兼容配置后重试。"
        for module in pending:
            if not _episode_exists(episode_id):
                raise NoteJobAbort("episode deleted")
            _set_module(episode_id, module, "failed", error=message, prompt_version=PROMPT_VERSION)
            events.emit(episode_id, "note_ready", {"module": module, "status": "failed", "error": message})
        status, statuses = _overall_note_status(episode_id, configured)
        return {"status": status, "modules": statuses, "generated": []}

    # Long podcast: compress once, reuse for every module.
    transcript_text: str | None = None
    episode = events.get_episode_row(episode_id) or {}
    duration_ms = int(episode.get("duration_ms") or 0)
    full_text_len = len(render_cue_lines(cues))
    if full_text_len > LONG_TRANSCRIPT_CHAR_THRESHOLD or duration_ms > LONG_DURATION_MS:
        transcript_text = _load_or_build_condensed(profile, cues, library_dir, transcript_hash, model_name)

    total = len(ordered_targets)
    generated: list[dict[str, Any]] = []
    progress_lock = threading.Lock()
    base_progress = 0.72

    def progress_now() -> float:
        # Callers must hold progress_lock.
        ready_or_done = 0
        for m in ordered_targets:
            r = rows_now.get(m)
            if r and r.get("status") in ("ready", "failed"):
                ready_or_done += 1
        return base_progress + (1.0 - base_progress) * (ready_or_done / max(1, total))

    rows_now = _get_module_rows(episode_id)

    def run_one(module: str) -> dict[str, Any]:
        if not _episode_exists(episode_id):
            raise NoteJobAbort("episode deleted")
        _set_module(
            episode_id,
            module,
            "generating",
            error=None,
            model=model_name,
            prompt_version=PROMPT_VERSION,
        )
        rows_now[module] = {"status": "generating", "module": module}
        events.emit(episode_id, "note_status", {"module": module, "status": "generating"})
        existing: dict[str, dict[str, Any]] | None = None
        if module == "practice":
            existing = _ready_module_contents(episode_id, ["vocabulary", "phrases", "expressions"])
        try:
            result = generate_module(
                profile,
                module,
                cues,
                settings,
                existing_modules=existing,
                transcript_text=transcript_text,
            )
        except Exception as exc:  # noqa: BLE001 - per-module failures must not stop others
            message = str(exc) if isinstance(exc, LLMError) else f"{type(exc).__name__}: {exc}"
            logger.warning("module %s failed for %s: %s", module, episode_id, message)
            if not _episode_exists(episode_id):
                raise NoteJobAbort("episode deleted") from exc
            _set_module(episode_id, module, "failed", error=message[:800], model=model_name)
            rows_now[module] = {"status": "failed", "module": module}
            with progress_lock:
                p = progress_now()
            if update_episode_progress:
                _update_episode_progress(episode_id, p)
            events.emit(
                episode_id,
                "note_ready",
                {"module": module, "status": "failed", "error": message[:800], "progress": round(p, 4)},
            )
            return {"module": module, "status": "failed", "error": message[:800]}

        content = result.content
        if module != "overview":
            current_items = _module_items(episode_id, module)
            if any(is_manual_item(item) for item in current_items):
                content = {
                    **content,
                    "items": merge_manual_items(module, list(content.get("items") or []), current_items),
                }
        content_json = dumps(content)
        count = _module_count(module, content)
        cache_key = _cache_key(transcript_hash, module, result.prompt_version, result.model)
        if not _episode_exists(episode_id):
            raise NoteJobAbort("episode deleted")
        _set_module(
            episode_id,
            module,
            "ready",
            content=content_json,
            model=result.model,
            prompt_version=result.prompt_version,
            cache_key=cache_key,
            error=None,
        )
        rows_now[module] = {"status": "ready", "module": module}
        with progress_lock:
            p = progress_now()
        if update_episode_progress:
            _update_episode_progress(episode_id, p)
        events.emit(
            episode_id,
            "note_ready",
            {"module": module, "status": "ready", "count": count, "progress": round(p, 4)},
        )
        return {
            "module": module,
            "status": "ready",
            "count": count,
            "stats": result.stats,
            "limit": effective_limit(module, settings),
        }

    # Phase 1: everything except practice, 2 concurrent requests to avoid rate limits.
    first_wave = [m for m in pending if m != "practice"]
    if first_wave:
        with ThreadPoolExecutor(max_workers=min(2, len(first_wave))) as pool:
            futures = {pool.submit(run_one, m): m for m in first_wave}
            for fut in as_completed(futures):
                generated.append(fut.result())
    # Phase 2: practice after vocabulary / phrases / expressions are ready.
    if "practice" in pending:
        generated.append(run_one("practice"))

    status, statuses = _overall_note_status(episode_id, configured)
    return {"status": status, "modules": statuses, "generated": generated}


def _module_items(episode_id: str, module: str) -> list[dict[str, Any]]:
    row = _get_module_rows(episode_id).get(module)
    if not row:
        return []
    content = loads(row.get("content"), None)
    if not isinstance(content, dict):
        return []
    return [item for item in (content.get("items") or []) if isinstance(item, dict)]


def _ready_module_contents(episode_id: str, modules: list[str]) -> dict[str, dict[str, Any] | None]:
    rows = _get_module_rows(episode_id)
    out: dict[str, dict[str, Any] | None] = {}
    for module in modules:
        row = rows.get(module)
        if row and row.get("status") == "ready" and row.get("content"):
            out[module] = loads(row["content"], {})
        else:
            out[module] = None
    return out


def _cache_key(transcript_hash: str, module: str, prompt_version: str, model: str) -> str:
    from server.pipeline.postprocess import notes_cache_key

    return notes_cache_key(transcript_hash, module, prompt_version, model)


def _load_or_build_condensed(
    profile: dict[str, Any],
    cues: list[dict[str, Any]],
    library_dir: Path,
    transcript_hash: str,
    model: str,
) -> str | None:
    """Build (or reuse) the long-podcast condensed transcript for this transcript+model."""
    import hashlib

    key = hashlib.sha256(f"{transcript_hash}|{model}|{PROMPT_VERSION}".encode()).hexdigest()[:16]
    path = library_dir / f"condensed-{key}.json"
    if path.is_file():
        data = loads(path.read_text(encoding="utf-8"), {}) or {}
        if data.get("text"):
            return str(data["text"])
    try:
        condensed = build_condensed_transcript(profile, cues)
    except Exception as exc:  # noqa: BLE001 - fall back to the full transcript
        logger.warning("transcript compression failed, using full transcript: %s", exc)
        return None
    try:
        path.write_text(dumps(condensed), encoding="utf-8")
    except OSError:
        pass
    return str(condensed["text"])


def regenerate_note_module(episode_id: str, module: str) -> dict[str, Any]:
    """Regenerate a single module, then recompute the episode's ready/partial state."""
    if module not in MODULES:
        raise ValueError(f"unknown module: {module}")
    library_dir = _library_dir_for(episode_id)
    if not (library_dir / "cues.json").is_file():
        raise NoteJobAbort("转写尚未完成，无法重新生成笔记")
    generate_notes_for_episode(
        episode_id,
        library_dir,
        only_modules=[module],
        force=True,
        update_episode_progress=False,
    )
    settings = load_settings()
    configured = selected_modules(settings)
    status, _ = _overall_note_status(episode_id, configured)
    episode = events.get_episode_row(episode_id)
    if episode is None:
        raise NoteJobAbort("episode deleted")
    progress = 1.0 if status == "ready" else max(float(episode.get("progress") or 0.72), 0.72)
    with get_conn() as conn:
        conn.execute(
            "UPDATE episodes SET status = ?, progress = ?, updated_at = ? WHERE id = ?",
            (status, progress, now_iso(), episode_id),
        )
    events.emit(episode_id, "done", {"status": status})
    return {"status": status, "module": module}


def _library_dir_for(episode_id: str) -> Path:
    from server.app import config

    return config.LIBRARY_DIR / episode_id
