"""Turn a word-timestamped transcript into shadowing-friendly cues.

A cue is one breath-sized sentence or clause a learner can loop and repeat.
The rules are deliberately simple and deterministic so they are easy to
tune once real podcast data is available.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from .schema import CUES_SCHEMA, Transcript, Word

SENTENCE_END = set(".!?。！？…")
CLAUSE_END = set(",;:，、；：")
_CLOSING_QUOTES = "\"'”’」』）》】）"


@dataclass(slots=True)
class CueOptions:
    """Knobs for cue segmentation.

    ``max_units`` counts Latin words as 1 and CJK characters as 0.5, so the
    default 16 means roughly 16 English words or 32 Chinese characters.
    """

    max_units: float = 16.0
    max_duration_ms: int = 9000
    pause_ms: int = 600
    clause_break_min_units: float = 8.0


@dataclass(slots=True)
class Cue:
    index: int
    start_ms: int
    end_ms: int
    text: str
    words: list[Word]

    def to_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "duration_ms": max(0, self.end_ms - self.start_ms),
            "text": self.text,
            "words": [word.to_dict() for word in self.words],
        }


def is_cjk_char(ch: str) -> bool:
    code = ord(ch)
    if 0x3400 <= code <= 0x4DBF or 0x4E00 <= code <= 0x9FFF:  # CJK ideographs
        return True
    if 0xF900 <= code <= 0xFAFF or 0x3040 <= code <= 0x30FF:  # compat, kana
        return True
    if 0xAC00 <= code <= 0xD7AF:  # hangul
        return True
    return unicodedata.east_asian_width(ch) == "W" and ch.isalpha()


def _has_any_alnum(text: str) -> bool:
    return any(ch.isalnum() for ch in text)


def _is_punctuation_token(text: str) -> bool:
    return bool(text) and not _has_any_alnum(text)


def unit_weight(text: str) -> float:
    cjk = sum(1 for ch in text if is_cjk_char(ch))
    if cjk == 0:
        return 1.0
    other = any(ch.isalnum() and not is_cjk_char(ch) for ch in text)
    return cjk * 0.5 + (0.5 if other else 0.0)


def _ends_with(token: str, endings: set[str]) -> bool:
    stripped = token.rstrip(_CLOSING_QUOTES)
    return bool(stripped) and stripped[-1] in endings


def ends_sentence(token: str) -> bool:
    return _ends_with(token, SENTENCE_END)


def ends_clause(token: str) -> bool:
    return _ends_with(token, CLAUSE_END)


def _is_wide(ch: str) -> bool:
    return unicodedata.east_asian_width(ch) in ("W", "F")


def join_tokens(tokens: list[str]) -> str:
    """Join word tokens, spacing Latin words but not CJK text or punctuation."""
    out = ""
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if not out:
            out = token
            continue
        prev = out[-1]
        first = token[0]
        need_space = True
        if first in ".,!?;:%)]}”’》」』）】、。，！？；：…":
            need_space = False
        elif prev in "([{‘“《「『（【":
            need_space = False
        elif is_cjk_char(prev) or is_cjk_char(first):
            need_space = False
        elif _is_wide(prev) or _is_wide(first):
            # Full-width punctuation (，。！？) never wants a Latin space around it.
            need_space = False
        out += (" " if need_space else "") + token
    return out


def _flatten_words(transcript: Transcript) -> list[Word]:
    words: list[Word] = []
    for segment in transcript.segments:
        if segment.words:
            words.extend(word for word in segment.words if word.text)
        elif segment.text.strip():
            words.append(
                Word(text=segment.text.strip(), start_ms=segment.start_ms, end_ms=segment.end_ms)
            )
    words.sort(key=lambda word: (word.start_ms, word.end_ms))
    return words


def build_cues(transcript: Transcript, options: CueOptions | None = None) -> list[Cue]:
    opts = options or CueOptions()
    cues: list[Cue] = []
    current: list[Word] = []
    units = 0.0

    def flush() -> None:
        nonlocal current, units
        if not current:
            return
        start = current[0].start_ms
        end = max(word.end_ms for word in current)
        cues.append(
            Cue(
                index=len(cues) + 1,
                start_ms=start,
                end_ms=max(start, end),
                text=join_tokens([word.text for word in current]),
                words=list(current),
            )
        )
        current = []
        units = 0.0

    for word in _flatten_words(transcript):
        if _is_punctuation_token(word.text):
            if current:
                current.append(word)
            continue

        if current:
            prev = current[-1]
            gap = word.start_ms - prev.end_ms
            weight = unit_weight(word.text)
            should_break = (
                gap >= opts.pause_ms
                or ends_sentence(prev.text)
                or units + weight > opts.max_units
                or (word.end_ms - current[0].start_ms) > opts.max_duration_ms
                or (ends_clause(prev.text) and units >= opts.clause_break_min_units)
            )
            if should_break:
                flush()

        current.append(word)
        units += unit_weight(word.text)

    flush()
    return cues


def cues_document(cues: list[Cue], transcript: Transcript | None, options: CueOptions) -> dict[str, object]:
    doc: dict[str, object] = {
        "schema": CUES_SCHEMA,
        "options": {
            "max_units": options.max_units,
            "max_duration_ms": options.max_duration_ms,
            "pause_ms": options.pause_ms,
            "clause_break_min_units": options.clause_break_min_units,
        },
        "cue_count": len(cues),
        "cues": [cue.to_dict() for cue in cues],
    }
    if transcript is not None:
        doc["source"] = {
            "backend": transcript.backend,
            "model": transcript.model,
            "locale": transcript.locale,
            "audio_path": transcript.audio_path,
        }
    return doc
