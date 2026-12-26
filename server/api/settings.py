"""Settings API: LLM profiles, transcription, note preferences, upload/storage, connectivity test."""

from __future__ import annotations

import logging
import re
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Body, HTTPException

from server.app.constants import BACKENDS, MODULES
from server.app.settings_store import (
    active_profile,
    load_settings,
    mask_api_key,
    mask_settings,
    update_settings,
)
from server.llm.provider import test_connection

logger = logging.getLogger("podcast_study.api.settings")
router = APIRouter()

_JSON_MODES = {"auto", "json_schema", "json_object", "text"}
_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def _num(value: Any, name: str, lo: float, hi: float, *, integer: bool = False) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HTTPException(status_code=400, detail=f"{name} 必须是数字")
    if value < lo or value > hi:
        raise HTTPException(status_code=400, detail=f"{name} 需在 {lo}–{hi} 之间")
    if integer:
        return int(round(value))
    return float(value)


def _bool_map(value: Any, keys: list[str], name: str) -> dict[str, bool]:
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail=f"{name} 必须是对象")
    out: dict[str, bool] = {}
    for key in keys:
        raw = value.get(key, True)
        if not isinstance(raw, bool):
            raise HTTPException(status_code=400, detail=f"{name}.{key} 必须是布尔值")
        out[key] = raw
    return out


def _sanitize_profiles(incoming: Any, existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(incoming, list):
        raise HTTPException(status_code=400, detail="llm_profiles 必须是数组")
    if len(incoming) > 50:
        raise HTTPException(status_code=400, detail="LLM Profile 数量过多（最多 50 个）")
    stored = {p.get("id"): p for p in existing if isinstance(p, dict)}
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in incoming:
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="LLM Profile 必须是对象")
        pid = str(raw.get("id") or "").strip()
        if not _ID_RE.match(pid):
            pid = f"prof_{uuid4().hex[:10]}"
        if pid in seen:
            raise HTTPException(status_code=400, detail=f"Profile id 重复：{pid}")
        seen.add(pid)
        name = str(raw.get("name") or "").strip()[:80] or "未命名配置"
        base_url = str(raw.get("base_url") or "").strip()[:500]
        if not base_url.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail=f"Profile「{name}」的 Base URL 需以 http:// 或 https:// 开头")
        model = str(raw.get("model") or "").strip()[:200]
        if not model:
            raise HTTPException(status_code=400, detail=f"Profile「{name}」缺少模型名")
        json_mode = str(raw.get("json_mode") or "auto")
        if json_mode not in _JSON_MODES:
            raise HTTPException(status_code=400, detail=f"Profile「{name}」的 json_mode 无效")
        temperature = _num(raw.get("temperature", 0.3), "temperature", 0, 2)
        timeout_s = _num(raw.get("timeout_s", 120), "timeout_s", 5, 600, integer=True)
        max_tokens = _num(raw.get("max_output_tokens", 8192), "max_output_tokens", 256, 65536, integer=True)

        stored_key = str((stored.get(pid) or {}).get("api_key") or "")
        raw_key = raw.get("api_key")
        if raw_key is None:
            api_key = stored_key
        else:
            candidate = str(raw_key).strip()[:512]
            # Masked values or empty input mean "keep the existing key".
            if candidate == "" or "••" in candidate or candidate == mask_api_key(stored_key):
                api_key = stored_key
            else:
                api_key = candidate
        result.append(
            {
                "id": pid,
                "name": name,
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
                "temperature": float(temperature),
                "json_mode": json_mode,
                "timeout_s": int(timeout_s),
                "max_output_tokens": int(max_tokens),
            }
        )
    return result


def _resolved_settings(settings: dict[str, Any]) -> dict[str, Any]:
    masked = mask_settings(settings)
    chosen = active_profile(settings)
    masked["active_profile_id"] = chosen.get("id") if chosen else None
    return masked


@router.get("/settings")
def get_settings():
    return _resolved_settings(load_settings())


@router.put("/settings")
def put_settings(payload: dict[str, Any] = Body(...)):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体必须是对象")
    current = load_settings()
    patch: dict[str, Any] = {}

    if "llm_profiles" in payload:
        patch["llm_profiles"] = _sanitize_profiles(payload["llm_profiles"], current.get("llm_profiles") or [])
    final_profiles = patch.get("llm_profiles", current.get("llm_profiles") or [])

    if "active_profile_id" in payload:
        active_id = payload.get("active_profile_id")
        if active_id in (None, ""):
            patch["active_profile_id"] = None
        else:
            if not any(p.get("id") == active_id for p in final_profiles):
                raise HTTPException(status_code=400, detail="当前启用的 LLM Profile 不存在")
            patch["active_profile_id"] = str(active_id)

    if "transcription" in payload:
        raw = payload["transcription"]
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="transcription 必须是对象")
        cur_tr = current.get("transcription") or {}
        from server.app.constants import DEFAULT_BACKEND

        backend = str(raw.get("backend", cur_tr.get("backend", DEFAULT_BACKEND)))
        if backend not in BACKENDS:
            raise HTTPException(status_code=400, detail=f"未知的转写后端：{backend}")
        locale = str(raw.get("locale", cur_tr.get("locale", "auto")))
        if locale not in {"auto", "en-US", "zh-CN"}:
            raise HTTPException(status_code=400, detail="locale 仅支持 auto / en-US / zh-CN")
        cue_in = raw.get("cue") if isinstance(raw.get("cue"), dict) else {}
        cue_cur = cur_tr.get("cue") or {}
        version = str(cue_in.get("version", cue_cur.get("version", "sentence-v2")))
        if version not in {"sentence-v2", "classic-v1"}:
            raise HTTPException(status_code=400, detail="切句方案仅支持 sentence-v2 / classic-v1")
        cue = {
            "version": version,
            # legacy parameters (classic-v1)
            "max_units": _num(cue_in.get("max_units", cue_cur.get("max_units", 16)), "max_units", 4, 60),
            "max_duration_ms": _num(
                cue_in.get("max_duration_ms", cue_cur.get("max_duration_ms", 9000)),
                "max_duration_ms",
                2000,
                60000,
                integer=True,
            ),
            "pause_ms": _num(
                cue_in.get("pause_ms", cue_cur.get("pause_ms", 600)), "pause_ms", 100, 5000, integer=True
            ),
            "clause_break_min_units": _num(
                cue_in.get("clause_break_min_units", cue_cur.get("clause_break_min_units", 8)),
                "clause_break_min_units",
                1,
                60,
            ),
            # sentence-first parameters (sentence-v2)
            "max_sentence_units": _num(
                cue_in.get("max_sentence_units", cue_cur.get("max_sentence_units", 30)),
                "max_sentence_units",
                8,
                80,
            ),
            "max_sentence_duration_ms": _num(
                cue_in.get("max_sentence_duration_ms", cue_cur.get("max_sentence_duration_ms", 12000)),
                "max_sentence_duration_ms",
                3000,
                60000,
                integer=True,
            ),
            "min_piece_units": _num(
                cue_in.get("min_piece_units", cue_cur.get("min_piece_units", 5)),
                "min_piece_units",
                2,
                15,
            ),
            "sentence_pause_ms": _num(
                cue_in.get("sentence_pause_ms", cue_cur.get("sentence_pause_ms", 1200)),
                "sentence_pause_ms",
                400,
                3000,
                integer=True,
            ),
            "clause_pause_ms": _num(
                cue_in.get("clause_pause_ms", cue_cur.get("clause_pause_ms", 300)),
                "clause_pause_ms",
                100,
                1500,
                integer=True,
            ),
        }
        patch["transcription"] = {"backend": backend, "locale": locale, "cue": cue}

    if "note_prefs" in payload:
        raw = payload["note_prefs"]
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="note_prefs 必须是对象")
        cur_prefs = current.get("note_prefs") or {}
        prefs: dict[str, Any] = {}
        auto = raw.get("auto_generate_all", cur_prefs.get("auto_generate_all", True))
        if not isinstance(auto, bool):
            raise HTTPException(status_code=400, detail="auto_generate_all 必须是布尔值")
        prefs["auto_generate_all"] = auto
        prefs["enabled_modules"] = _bool_map(
            raw.get("enabled_modules", cur_prefs.get("enabled_modules") or {}), MODULES, "enabled_modules"
        )
        for key, default in (
            ("max_vocabulary", 20),
            ("max_phrases", 15),
            ("max_expressions", 12),
            ("max_hard_sentences", 8),
            ("max_culture", 6),
            ("max_practice", 5),
        ):
            prefs[key] = _num(raw.get(key, cur_prefs.get(key, default)), key, 1, 60, integer=True)
        patch["note_prefs"] = prefs

    if "upload" in payload:
        raw = payload["upload"]
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="upload 必须是对象")
        cur_upload = current.get("upload") or {}
        patch["upload"] = {
            "max_file_mb": _num(
                raw.get("max_file_mb", cur_upload.get("max_file_mb", 1024)), "max_file_mb", 1, 4096, integer=True
            ),
            "max_duration_minutes": _num(
                raw.get("max_duration_minutes", cur_upload.get("max_duration_minutes", 180)),
                "max_duration_minutes",
                1,
                1440,
                integer=True,
            ),
        }

    if "storage" in payload:
        raw = payload["storage"]
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="storage 必须是对象")
        cur_storage = current.get("storage") or {}
        out = {}
        for key in ("retain_original", "keep_asr_wav"):
            value = raw.get(key, cur_storage.get(key, False))
            if not isinstance(value, bool):
                raise HTTPException(status_code=400, detail=f"storage.{key} 必须是布尔值")
            out[key] = value
        patch["storage"] = out

    updated = update_settings(patch)
    logger.info("settings updated: %s", ", ".join(sorted(patch.keys())) or "(no changes)")
    return _resolved_settings(updated)


@router.post("/settings/llm/test")
def test_llm(payload: dict[str, Any] = Body(...)):
    stored = load_settings()
    stored_by_id = {p.get("id"): p for p in stored.get("llm_profiles") or []}
    draft = payload.get("profile") if isinstance(payload, dict) else None
    if draft is None and isinstance(payload, dict) and payload.get("profile_id"):
        draft = stored_by_id.get(payload.get("profile_id"))
    if not isinstance(draft, dict):
        raise HTTPException(status_code=400, detail="请提供要测试的 Profile")
    profile = dict(draft)
    if not profile.get("id") and stored.get("active_profile_id"):
        profile["id"] = stored["active_profile_id"]
    stored_match = stored_by_id.get(profile.get("id")) or {}
    raw_key = profile.get("api_key")
    if raw_key is None or str(raw_key).strip() == "" or "••" in str(raw_key):
        profile["api_key"] = stored_match.get("api_key") or ""
    result = test_connection(profile)
    return result
