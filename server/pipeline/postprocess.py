"""Post-processing: build final cues with stable ids (c001, c002, …) and hash transcripts."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from server.transcription.cues import CueOptions, build_cues, cues_document
from server.transcription.schema import CUES_SCHEMA, Transcript


def cue_id(index: int) -> str:
    return f"c{index:03d}"


def cue_options_from_settings(settings: dict) -> CueOptions:
    raw = (settings.get("transcription") or {}).get("cue") or {}
    return CueOptions(
        max_units=float(raw.get("max_units", 16.0)),
        max_duration_ms=int(raw.get("max_duration_ms", 9000)),
        pause_ms=int(raw.get("pause_ms", 600)),
        clause_break_min_units=float(raw.get("clause_break_min_units", 8.0)),
    )


def build_cues_document(transcript: Transcript, options: CueOptions) -> dict[str, Any]:
    cues = build_cues(transcript, options)
    doc = cues_document(cues, transcript, options)
    styled = []
    for cue_dict in doc["cues"]:  # type: ignore[index]
        item = dict(cue_dict)
        item["id"] = cue_id(int(item["index"]))
        styled.append(item)
    out = dict(doc)
    out["schema"] = CUES_SCHEMA
    out["cues"] = styled
    out["cue_count"] = len(styled)
    return out


def canonical_transcript_hash(cues_doc: dict[str, Any]) -> str:
    """Stable hash of the cue content used as the notes cache key base."""
    basis = [
        {
            "id": cue.get("id"),
            "start_ms": cue.get("start_ms"),
            "end_ms": cue.get("end_ms"),
            "text": cue.get("text"),
        }
        for cue in cues_doc.get("cues", [])
    ]
    payload = json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def notes_cache_key(transcript_hash: str, module: str, prompt_version: str, model: str) -> str:
    raw = f"{transcript_hash}|{module}|{prompt_version}|{model}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
