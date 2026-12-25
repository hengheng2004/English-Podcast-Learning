"""Timestamped transcription toolkit (migrated from the reference ``shadow`` package).

Public surface used by the rest of the server:
- :mod:`server.transcription.schema` — ``shadow.transcript.v1`` contract
- :mod:`server.transcription.cues` — sentence cues (shadowing units)
- :mod:`server.transcription.exporters` — SRT / VTT / Markdown
- :mod:`server.transcription.backends` — Qwen3-ASR + Apple Speech backends
"""

from .cues import Cue, CueOptions, build_cues, cues_document, join_tokens
from .schema import (
    CUES_SCHEMA,
    TRANSCRIPT_SCHEMA,
    SchemaError,
    Segment,
    Transcript,
    Word,
    load_transcript,
    save_transcript,
)

__all__ = [
    "CUES_SCHEMA",
    "TRANSCRIPT_SCHEMA",
    "Cue",
    "CueOptions",
    "SchemaError",
    "Segment",
    "Transcript",
    "Word",
    "build_cues",
    "cues_document",
    "join_tokens",
    "load_transcript",
    "save_transcript",
]
