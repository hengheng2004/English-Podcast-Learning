"""Post-processing: build final cues with stable ids (c001, c002, …) and hash transcripts."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from server.transcription.cues import (
    CueOptions,
    SentenceCueOptions,
    build_cues,
    build_cues_v2,
    cues_document,
)
from server.transcription.schema import CUES_SCHEMA, Transcript

SEGMENTATION_VERSIONS = ("sentence-v2", "classic-v1")
DEFAULT_SEGMENTATION_VERSION = "sentence-v2"


def cue_id(index: int) -> str:
    return f"c{index:03d}"


def cue_build_config_from_settings(
    settings: dict,
) -> tuple[str, CueOptions | SentenceCueOptions]:
    """Return (segmentation version, options) from the stored transcription settings."""
    raw = (settings.get("transcription") or {}).get("cue") or {}
    version = str(raw.get("version") or DEFAULT_SEGMENTATION_VERSION)
    if version == "classic-v1":
        return version, CueOptions(
            max_units=float(raw.get("max_units", 16.0)),
            max_duration_ms=int(raw.get("max_duration_ms", 9000)),
            pause_ms=int(raw.get("pause_ms", 600)),
            clause_break_min_units=float(raw.get("clause_break_min_units", 8.0)),
        )
    return "sentence-v2", SentenceCueOptions(
        max_units=float(raw.get("max_sentence_units", 30.0)),
        max_duration_ms=int(raw.get("max_sentence_duration_ms", 12000)),
        min_piece_units=float(raw.get("min_piece_units", 5.0)),
        sentence_pause_ms=int(raw.get("sentence_pause_ms", 1200)),
        clause_pause_ms=int(raw.get("clause_pause_ms", 300)),
    )


def cue_options_from_settings(settings: dict) -> CueOptions | SentenceCueOptions:
    """Options for the currently configured segmentation version."""
    _version, options = cue_build_config_from_settings(settings)
    return options


def build_cues_document(
    transcript: Transcript,
    options: CueOptions | SentenceCueOptions,
    *,
    version: str | None = None,
) -> dict[str, Any]:
    if version is None:
        version = "sentence-v2" if isinstance(options, SentenceCueOptions) else "classic-v1"
    cues = build_cues_v2(transcript, options) if version == "sentence-v2" else build_cues(transcript, options)
    doc = cues_document(cues, transcript, options)
    styled = []
    for cue_dict in doc["cues"]:  # type: ignore[index]
        item = dict(cue_dict)
        item["id"] = cue_id(int(item["index"]))
        styled.append(item)
    out = dict(doc)
    out["schema"] = CUES_SCHEMA
    out["options"] = {**dict(out.get("options") or {}), "version": version}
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
