"""Settings stored as JSON rows in the ``settings`` table."""

from __future__ import annotations

import copy
from typing import Any

from . import config
from .db import dumps, get_conn, loads


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_settings() -> dict:
    stored: dict[str, Any] = {}
    with get_conn() as conn:
        for row in conn.execute("SELECT key, value FROM settings"):
            stored[row["key"]] = loads(row["value"], {})
    merged = copy.deepcopy(config.DEFAULT_SETTINGS)
    for key, value in stored.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def save_settings(settings: dict) -> None:
    with get_conn() as conn:
        for key, value in settings.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, dumps(value)),
            )


def update_settings(patch: dict) -> dict:
    current = load_settings()
    merged = deep_merge(current, patch)
    save_settings(merged)
    return merged


def mask_api_key(key: str | None) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "••••••"
    return f"{key[:3]}••••{key[-4:]}"


def active_profile(settings: dict) -> dict | None:
    profiles = settings.get("llm_profiles") or []
    active_id = settings.get("active_profile_id")
    for profile in profiles:
        if profile.get("id") == active_id:
            return profile
    return profiles[0] if profiles else None


def mask_settings(settings: dict) -> dict:
    """Return a copy safe to send to the browser (API keys masked)."""
    out = copy.deepcopy(settings)
    masked_profiles = []
    for profile in out.get("llm_profiles") or []:
        item = dict(profile)
        raw_key = item.get("api_key") or ""
        item["api_key"] = mask_api_key(raw_key)
        item["has_api_key"] = bool(raw_key)
        masked_profiles.append(item)
    out["llm_profiles"] = masked_profiles
    return out
