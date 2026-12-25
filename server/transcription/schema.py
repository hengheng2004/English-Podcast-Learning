"""Versioned transcript schema shared by every backend.

A backend is anything that can produce a JSON object following
``shadow.transcript.v1`` (see README, "Backend contract").  Keeping this
contract small and serializable is what makes cue building and exporting
backend-agnostic.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TRANSCRIPT_SCHEMA = "shadow.transcript.v1"
CUES_SCHEMA = "shadow.cues.v1"


class SchemaError(ValueError):
    """Raised when a transcript JSON document does not match the contract."""


def _int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError(f"{name} must be a number, got {value!r}")
    return int(round(value))


@dataclass(slots=True)
class Word:
    text: str
    start_ms: int
    end_ms: int
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "text": self.text,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
        }
        if self.confidence is not None:
            out["confidence"] = round(float(self.confidence), 4)
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Word":
        text = str(data.get("text", "")).strip()
        start = max(0, _int(data.get("start_ms", 0), "word.start_ms"))
        end = max(start, _int(data.get("end_ms", start), "word.end_ms"))
        raw_conf = data.get("confidence")
        confidence = None
        if raw_conf is not None:
            try:
                confidence = float(raw_conf)
            except (TypeError, ValueError):
                confidence = None
        return cls(text=text, start_ms=start, end_ms=end, confidence=confidence)


@dataclass(slots=True)
class Segment:
    start_ms: int
    end_ms: int
    text: str
    words: list[Word] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "text": self.text,
            "words": [word.to_dict() for word in self.words],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Segment":
        if not isinstance(data, dict):
            raise SchemaError("segment must be an object")
        start = max(0, _int(data.get("start_ms", 0), "segment.start_ms"))
        end = max(start, _int(data.get("end_ms", start), "segment.end_ms"))
        words_raw = data.get("words") or []
        if not isinstance(words_raw, list):
            raise SchemaError("segment.words must be a list")
        words = [Word.from_dict(item) for item in words_raw if isinstance(item, dict)]
        text = str(data.get("text", "")).strip()
        if not text:
            text = " ".join(word.text for word in words if word.text)
        return cls(start_ms=start, end_ms=end, text=text, words=words)


@dataclass(slots=True)
class Transcript:
    backend: str
    model: str
    locale: str | None = None
    audio_path: str | None = None
    duration_ms: int | None = None
    segments: list[Segment] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    schema: str = TRANSCRIPT_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        duration = self.duration_ms
        if duration is None and self.segments:
            duration = max(segment.end_ms for segment in self.segments)
        out: dict[str, Any] = {
            "schema": self.schema,
            "backend": self.backend,
            "model": self.model,
            "locale": self.locale,
            "audio_path": self.audio_path,
            "duration_ms": duration,
            "segments": [segment.to_dict() for segment in self.segments],
        }
        if self.metadata:
            out["metadata"] = self.metadata
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transcript":
        if not isinstance(data, dict):
            raise SchemaError("transcript must be a JSON object")
        schema = data.get("schema")
        if schema != TRANSCRIPT_SCHEMA:
            raise SchemaError(
                f"unsupported transcript schema {schema!r}; expected {TRANSCRIPT_SCHEMA!r}"
            )
        segments_raw = data.get("segments") or []
        if not isinstance(segments_raw, list):
            raise SchemaError("segments must be a list")
        segments = [Segment.from_dict(item) for item in segments_raw if isinstance(item, dict)]
        duration_raw = data.get("duration_ms")
        duration = None
        if duration_raw is not None:
            duration = max(0, _int(duration_raw, "duration_ms"))
        if duration is None and segments:
            duration = max(segment.end_ms for segment in segments)
        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        return cls(
            backend=str(data.get("backend", "unknown")),
            model=str(data.get("model", "unknown")),
            locale=data.get("locale"),
            audio_path=data.get("audio_path"),
            duration_ms=duration,
            segments=segments,
            metadata=metadata,
            schema=schema,
        )

    def word_count(self) -> int:
        total = 0
        for segment in self.segments:
            if segment.words:
                total += sum(1 for word in segment.words if word.text)
            else:
                total += len(segment.text.split())
        return total


def load_transcript(path: str | Path) -> Transcript:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return Transcript.from_dict(raw)


def save_transcript(transcript: Transcript, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(transcript.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target
