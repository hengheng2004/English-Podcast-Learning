"""Re-segment an existing episode's cues from its saved transcript (no re-transcription, no LLM).

Used by the "sentence-v2" trial: rebuilds ``cues.json`` from ``transcript.json``
with the currently configured segmentation version, then re-attaches existing
note anchors / favorites by verbatim quote (or falling back to timing) so old
notes keep pointing at the right sentences.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from server.app import config, events
from server.app.db import dumps, get_conn, loads, now_iso
from server.app.settings_store import load_settings
from server.llm.validate import normalize_text
from server.pipeline.postprocess import (
    build_cues_document,
    canonical_transcript_hash,
    cue_build_config_from_settings,
)
from server.transcription.schema import Transcript

logger = logging.getLogger("podcast_study.resegment")


class ResegmentError(RuntimeError):
    """Raised when an episode cannot be re-segmented (e.g. no transcript yet)."""


def _find_cue_for_time(cues: list[dict[str, Any]], t: int | float | None) -> dict[str, Any] | None:
    if not cues or t is None:
        return None
    try:
        value = int(t)
    except (TypeError, ValueError):
        return None
    if value <= cues[0]["start_ms"]:
        return cues[0]
    lo, hi = 0, len(cues) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if cues[mid]["start_ms"] <= value:
            lo = mid + 1
        else:
            hi = mid - 1
    # hi = last cue with start_ms <= value (clamped for values before the first cue)
    return cues[max(0, hi)]


def _remap_sections(
    content: dict[str, Any],
    new_cues: list[dict[str, Any]],
    prev_by_id: dict[str, dict[str, Any]],
) -> tuple[bool, int, int]:
    sections = content.get("sections")
    if not isinstance(sections, list):
        return False, 0, 0
    changed = False
    remapped = 0
    dropped = 0
    kept: list[dict[str, Any]] = []
    for section in sections:
        if not isinstance(section, dict):
            continue
        start_ms = section.get("start_ms")
        end_ms = section.get("end_ms")
        old_start_cue = prev_by_id.get(str(section.get("cue_id_start") or ""))
        old_end_cue = prev_by_id.get(str(section.get("cue_id_end") or ""))
        if not isinstance(start_ms, (int, float)) and old_start_cue:
            start_ms = old_start_cue.get("start_ms")
        if not isinstance(end_ms, (int, float)) and old_end_cue:
            end_ms = old_end_cue.get("end_ms")
        start_cue = _find_cue_for_time(new_cues, start_ms)
        end_cue = _find_cue_for_time(new_cues, end_ms if end_ms is not None else start_ms)
        if start_cue is None or end_cue is None:
            dropped += 1
            changed = True
            continue
        s_index = new_cues.index(start_cue)
        e_index = new_cues.index(end_cue)
        if s_index > e_index:
            start_cue, end_cue = end_cue, start_cue
        before = (
            section.get("cue_id_start"),
            section.get("cue_id_end"),
            section.get("start_ms"),
            section.get("end_ms"),
        )
        section["cue_id_start"] = start_cue["id"]
        section["cue_id_end"] = end_cue["id"]
        section["start_ms"] = int(start_cue["start_ms"])
        section["end_ms"] = int(end_cue["end_ms"])
        if before != (
            section["cue_id_start"],
            section["cue_id_end"],
            section["start_ms"],
            section["end_ms"],
        ):
            changed = True
        remapped += 1
        kept.append(section)
    if dropped and isinstance(content.get("sections"), list):
        content["sections"] = kept
    return changed, remapped, dropped


def _remap_item(
    module: str,
    item: dict[str, Any],
    new_cues: list[dict[str, Any]],
    normalized_new: list[str],
    prev_by_id: dict[str, dict[str, Any]],
) -> tuple[bool, bool, bool]:
    """Update one note item in place.

    Returns (changed, remapped, unverified): unverified is True when only a
    time-based fallback was possible for a quote-anchored module.
    """
    quote = str(item.get("quote") or "").strip()
    old_start = item.get("start_ms")
    old_end = item.get("end_ms")
    old_cue = prev_by_id.get(str(item.get("cue_id") or ""))
    if not isinstance(old_start, (int, float)) and old_cue:
        old_start = old_cue.get("start_ms")
    if not isinstance(old_end, (int, float)) and old_cue:
        old_end = old_cue.get("end_ms")

    target: dict[str, Any] | None = None
    verified = False
    if module != "practice" and quote:
        nq = normalize_text(quote)
        if nq:
            matches = [cue for cue, ntext in zip(new_cues, normalized_new) if nq in ntext]
            if matches:
                if isinstance(old_start, (int, float)):
                    target = min(matches, key=lambda cue: abs(cue["start_ms"] - int(old_start)))
                else:
                    target = matches[0]
                verified = True
    if target is None and isinstance(old_start, (int, float)):
        target = _find_cue_for_time(new_cues, old_start)
        verified = module == "practice" and target is not None
    if target is None and isinstance(old_end, (int, float)):
        target = _find_cue_for_time(new_cues, old_end)
    if target is None:
        return False, False, False

    before = (
        item.get("cue_id"),
        item.get("start_ms"),
        item.get("end_ms"),
        item.get("anchor_verified"),
    )
    item["cue_id"] = target["id"]
    item["start_ms"] = int(target["start_ms"])
    item["end_ms"] = int(target["end_ms"])
    item["anchor_verified"] = bool(verified)
    unverified = (module != "practice") and not verified
    if before == (
        item["cue_id"],
        item["start_ms"],
        item["end_ms"],
        item["anchor_verified"],
    ):
        return False, True, unverified
    return True, True, unverified


def resegment_episode(episode_id: str, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Rebuild cues for an episode using the configured segmentation version."""
    lib = config.LIBRARY_DIR / episode_id
    cues_path = lib / "cues.json"
    transcript_path = lib / "transcript.json"
    if not cues_path.is_file() or not transcript_path.is_file():
        raise ResegmentError("转写尚未完成，无法重新切句")
    if settings is None:
        settings = load_settings()

    prev_doc = loads(cues_path.read_text(encoding="utf-8"), {}) or {}
    prev_cues = list(prev_doc.get("cues") or [])
    prev_by_id = {str(cue.get("id")): cue for cue in prev_cues if isinstance(cue, dict)}
    try:
        transcript_dict = loads(transcript_path.read_text(encoding="utf-8"), {}) or {}
        transcript = Transcript.from_dict(transcript_dict)
    except Exception as exc:  # noqa: BLE001 - normalize schema errors for the API
        raise ResegmentError(f"转写文件无法读取：{exc}") from exc

    version, options = cue_build_config_from_settings(settings)
    cues_doc = build_cues_document(transcript, options, version=version)
    new_cues: list[dict[str, Any]] = list(cues_doc.get("cues") or [])
    if not new_cues:
        raise ResegmentError("重新切句结果为空")
    normalized_new = [normalize_text(cue.get("text")) for cue in new_cues]

    # Persist cues.json atomically, then update the transcript hash (notes cache key base).
    tmp = cues_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cues_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(cues_path)
    new_hash = canonical_transcript_hash(cues_doc)
    now = now_iso()

    stats = {
        "version": version,
        "cues_before": len(prev_cues),
        "cues_after": len(new_cues),
        "notes_updated": 0,
        "items_remapped": 0,
        "items_unverified": 0,
        "sections_remapped": 0,
        "sections_dropped": 0,
        "favorites_updated": 0,
        "excerpts_updated": 0,
    }

    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE transcripts SET transcript_hash = ?, created_at = ? WHERE episode_id = ?",
            (new_hash, now, episode_id),
        )
        if cur.rowcount == 0:
            conn.execute(
                "INSERT INTO transcripts(episode_id, schema_version, data, transcript_hash, created_at) "
                "VALUES(?, ?, ?, ?, ?)",
                (
                    episode_id,
                    str(transcript_dict.get("schema") or "shadow.transcript.v1"),
                    dumps(transcript_dict),
                    new_hash,
                    now,
                ),
            )

        rows = conn.execute(
            "SELECT module, status, content FROM note_modules WHERE episode_id = ?", (episode_id,)
        ).fetchall()
        for row in rows:
            content = loads(row["content"], None)
            if not isinstance(content, dict):
                continue
            module = str(row["module"])
            changed = False
            if module == "overview":
                ch, remapped, dropped = _remap_sections(content, new_cues, prev_by_id)
                stats["sections_remapped"] += remapped
                stats["sections_dropped"] += dropped
                changed = ch
            else:
                items = content.get("items")
                if isinstance(items, list):
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        ch, remapped, unverified = _remap_item(
                            module, item, new_cues, normalized_new, prev_by_id
                        )
                        changed = changed or ch
                        if remapped:
                            stats["items_remapped"] += 1
                        if unverified:
                            stats["items_unverified"] += 1
            if changed:
                conn.execute(
                    "UPDATE note_modules SET content = ?, updated_at = ? WHERE episode_id = ? AND module = ?",
                    (dumps(content), now, episode_id, module),
                )
                stats["notes_updated"] += 1

        favorites = conn.execute(
            "SELECT id, anchor_ms FROM favorites WHERE episode_id = ?", (episode_id,)
        ).fetchall()
        for favorite in favorites:
            target = _find_cue_for_time(new_cues, favorite["anchor_ms"])
            if target is None:
                continue
            conn.execute(
                "UPDATE favorites SET cue_id = ?, anchor_ms = ? WHERE id = ?",
                (target["id"], int(target["start_ms"]), favorite["id"]),
            )
            stats["favorites_updated"] += 1

        try:
            excerpt_rows = conn.execute(
                "SELECT id, original_text, cue_id, start_ms, end_ms, anchor_verified "
                "FROM excerpts WHERE episode_id = ? AND cue_id IS NOT NULL",
                (episode_id,),
            ).fetchall()
        except Exception:  # noqa: BLE001 - table absent on very old DBs
            excerpt_rows = []
        for row in excerpt_rows:
            item = {
                "quote": row["original_text"],
                "cue_id": row["cue_id"],
                "start_ms": row["start_ms"],
                "end_ms": row["end_ms"],
            }
            changed, remapped, unverified = _remap_item(
                "vocabulary", item, new_cues, normalized_new, prev_by_id
            )
            if not remapped:
                continue
            if changed or bool(row["anchor_verified"]) != bool(item.get("anchor_verified")):
                conn.execute(
                    "UPDATE excerpts SET cue_id = ?, start_ms = ?, end_ms = ?, anchor_verified = ?, updated_at = ? "
                    "WHERE episode_id = ? AND id = ?",
                    (
                        item["cue_id"],
                        item["start_ms"],
                        item["end_ms"],
                        1 if item.get("anchor_verified") and not unverified else 0,
                        now,
                        episode_id,
                        row["id"],
                    ),
                )
                stats["excerpts_updated"] += 1

    logger.info("episode %s resegmented (%s): %s", episode_id, version, stats)
    return stats
