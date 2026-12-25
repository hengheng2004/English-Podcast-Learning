"""Format cues as SRT, WebVTT and a Markdown study sheet."""

from __future__ import annotations

import re
from .cues import Cue

_WHITESPACE = re.compile(r"\s+")


def _clean(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip()


def _split_ms(ms: int) -> tuple[int, int, int, int]:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return hours, minutes, seconds, millis


def srt_time(ms: int) -> str:
    hours, minutes, seconds, millis = _split_ms(ms)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def vtt_time(ms: int) -> str:
    hours, minutes, seconds, millis = _split_ms(ms)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def clock(ms: int) -> str:
    """Compact human clock: M:SS (or H:MM:SS past one hour)."""
    hours, minutes, seconds, _ = _split_ms(ms)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def to_srt(cues: list[Cue]) -> str:
    blocks = []
    for index, cue in enumerate(cues, start=1):
        text = _clean(cue.text)
        blocks.append(f"{index}\n{srt_time(cue.start_ms)} --> {srt_time(cue.end_ms)}\n{text}\n")
    return "\n".join(blocks)


def to_vtt(cues: list[Cue]) -> str:
    blocks = ["WEBVTT\n"]
    for index, cue in enumerate(cues, start=1):
        text = _clean(cue.text)
        blocks.append(f"{index}\n{vtt_time(cue.start_ms)} --> {vtt_time(cue.end_ms)}\n{text}\n")
    return "\n".join(blocks)


def to_markdown(cues: list[Cue], title: str | None = None) -> str:
    lines: list[str] = [f"# {title or 'Shadowing cues'}", ""]
    for cue in cues:
        lines.append(f"### {cue.index}. [{clock(cue.start_ms)} → {clock(cue.end_ms)}]")
        lines.append("")
        lines.append(_clean(cue.text))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
