"""Turn a word-timestamped transcript into shadowing-friendly cues.

A cue is one breath-sized sentence or clause a learner can loop and repeat.
The rules are deliberately simple and deterministic so they are easy to
tune once real podcast data is available.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass

from .schema import CUES_SCHEMA, Transcript, Word

SENTENCE_END = set(".!?。！？…")
CLAUSE_END = set(",;:，、；：")
_CLOSING_QUOTES = "\"'”’」』）》】）"
_WRAPPERS = "\"'“”‘’()[]{}"

# Titles are followed by a name, never a sentence boundary on their own.
_TITLE_ABBREVIATIONS = {
    "mr.", "mrs.", "ms.", "dr.", "prof.", "rev.", "hon.", "st.", "sr.", "jr.",
    "capt.", "col.", "gen.", "lt.", "sgt.", "gov.", "sen.", "rep.", "pres.",
    "supt.", "fr.", "br.", "messrs.", "mme.", "mlle.", "mx.",
}
# Latin/inline abbreviations normally continue the same sentence.
_INLINE_ABBREVIATIONS = {
    "e.g.", "i.e.", "vs.", "v.", "cf.", "fig.", "vol.", "al.", "approx.",
}
# Dotted initialisms/time abbreviations: keep the sentence open when the next
# token looks like a continuation (lowercase, a number, or an all-caps acronym).
_DOTTED_ABBREVIATIONS = {
    "ph.d.", "m.d.", "b.a.", "m.a.", "b.sc.", "m.sc.", "d.c.", "u.s.a.",
}
_DOTTED_INITIALISM_RE = re.compile(r"^(?:[a-z]\.){2,}$")


def _abbrev_core(text: str, *, period_after: bool = False) -> str:
    core = str(text or "").strip().strip(_WRAPPERS)
    if period_after and core and not core.endswith("."):
        core += "."
    return core


def _looks_like_sentence_start(next_token: str | None) -> bool:
    if not next_token:
        return False
    token = str(next_token).strip().lstrip(_WRAPPERS)
    if not token:
        return False
    first = token[0]
    if first.isdigit():
        return False
    if not first.isupper():
        return False
    # Acronyms like "U.S. GDP" usually continue the same sentence.
    if len(token) > 1 and token.isalpha() and token.isupper():
        return False
    return True


def _is_non_terminal_abbreviation(
    text: str, next_token: str | None = None, *, period_after: bool = False
) -> bool:
    """True when a period belongs to an abbreviation, not a sentence boundary."""
    core = _abbrev_core(text, period_after=period_after)
    if not core.endswith("."):
        return False
    lower = core.lower()
    if lower in _TITLE_ABBREVIATIONS:
        return True
    if lower in _INLINE_ABBREVIATIONS:
        return True
    if lower in _DOTTED_ABBREVIATIONS or _DOTTED_INITIALISM_RE.match(lower):
        return bool(next_token) and not _looks_like_sentence_start(next_token)
    return False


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
class SentenceCueOptions:
    """Sentence-first segmentation (v2).

    A complete sentence becomes one cue/line. Only sentences exceeding
    ``max_units`` or ``max_duration_ms`` are split at natural clause boundaries
    (punctuation → conjunction → pause → balanced hard split), keeping each
    piece at least ``min_piece_units`` units where possible.

    Units: Latin words = 1, CJK characters = 0.5, punctuation = 0.
    """

    version: str = "sentence-v2"
    max_units: float = 30.0
    max_duration_ms: int = 12000
    min_piece_units: float = 5.0
    sentence_pause_ms: int = 1200
    clause_pause_ms: int = 300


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


def ends_sentence(token: str, next_token: str | None = None) -> bool:
    if not _ends_with(token, SENTENCE_END):
        return False
    if _is_non_terminal_abbreviation(token, next_token):
        return False
    return True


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
                or _current_ends_sentence(current, word.text)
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


_V2_SENTENCE_CLOSERS = "\"'”’」』）》】)]}"


def _ends_sentence_v2(text: str) -> bool:
    stripped = str(text or "").strip().rstrip(_V2_SENTENCE_CLOSERS).rstrip()
    return bool(stripped) and stripped[-1] in SENTENCE_END


def _ends_clause_v2(text: str) -> bool:
    stripped = str(text or "").strip()
    if _is_punctuation_token(stripped):
        return any(ch in ",;:，、；：—–-" for ch in stripped)
    stripped = stripped.rstrip(_V2_SENTENCE_CLOSERS).rstrip()
    return bool(stripped) and stripped[-1] in ",;:，、；：—–-"


_V2_EN_CONJUNCTIONS = {
    "and", "but", "or", "so", "because", "which", "when", "while", "if",
    "although", "though", "whereas", "yet", "that", "who", "whom", "whose",
    "where", "unless", "nor",
}
_V2_CJK_CONJUNCTIONS = {
    "因为", "所以", "但是", "但", "而且", "不过", "如果", "虽然", "然而", "并且",
    "或者", "以及", "同时", "只要", "只有", "无论", "尽管", "既然", "于是", "然后",
    "否则", "可是", "因此",
}


def _v2_token_weight(text: str) -> float:
    if _is_punctuation_token(text):
        return 0.0
    return unit_weight(text)


def _v2_units(words: list[Word]) -> float:
    return sum(_v2_token_weight(word.text) for word in words)


def _v2_span_ms(words: list[Word]) -> int:
    if not words:
        return 0
    return max(0, max(word.end_ms for word in words) - min(word.start_ms for word in words))


def _v2_is_conjunction(text: str) -> bool:
    cleaned = text.strip().strip("\"'“”‘’()[]{}").strip().rstrip(",.;:!?，。；：！？、").strip().lower()
    return bool(cleaned) and (cleaned in _V2_EN_CONJUNCTIONS or cleaned in _V2_CJK_CONJUNCTIONS)


def _current_ends_sentence(current: list[Word], next_token: str | None = None) -> bool:
    """True when the accumulated tokens finish a sentence (incl. trailing punctuation tokens)."""
    trailing: list[str] = []
    for word in reversed(current):
        text = word.text.strip()
        if not text:
            continue
        if _is_punctuation_token(text):
            trailing.append(text)
            continue
        trailing.reverse()
        tail = "".join(trailing)
        if any(ch in SENTENCE_END for ch in tail):
            # A bare period may belong to an abbreviation ("Dr." + "." token).
            only_period = "." in tail and not any(ch in "!?…。！？" for ch in tail)
            if only_period and _is_non_terminal_abbreviation(text, next_token, period_after=True):
                return False
            return True
        if not _ends_sentence_v2(text):
            return False
        if _is_non_terminal_abbreviation(text, next_token):
            return False
        return True
    return False


def _split_sentence_v2(words: list[Word], opts: SentenceCueOptions) -> list[list[Word]]:
    """Recursively split an overlong sentence at the most natural boundary."""
    n = len(words)
    if n <= 1:
        return [words] if words else []
    total_units = _v2_units(words)
    total_duration = _v2_span_ms(words)
    if total_units <= opts.max_units and total_duration <= opts.max_duration_ms:
        return [words]

    min_piece = opts.min_piece_units
    best: tuple[tuple[float, ...], int] | None = None
    for i in range(1, n):
        prev = words[i - 1]
        cur = words[i]
        if _is_punctuation_token(cur.text):
            continue  # never start a piece with a bare punctuation token
        left = words[:i]
        right = words[i:]
        left_units = _v2_units(left)
        right_units = total_units - left_units
        if left_units < min_piece or right_units < min_piece:
            continue
        score = 0
        if _ends_clause_v2(prev.text):
            score = 3
        elif _v2_is_conjunction(cur.text):
            score = 2
        elif cur.start_ms - prev.end_ms >= opts.clause_pause_ms:
            score = 1
        if score == 0:
            continue
        left_dur = _v2_span_ms(left)
        right_dur = _v2_span_ms(right)
        fits = (
            left_units <= opts.max_units
            and right_units <= opts.max_units
            and left_dur <= opts.max_duration_ms
            and right_dur <= opts.max_duration_ms
        )
        rank = (
            -(1 if fits else 0),
            -score,
            abs(left_units - total_units / 2.0),
        )
        if best is None or rank < best[0]:
            best = (rank, i)

    if best is not None:
        cut = best[1]
    else:
        # No punctuation/conjunction/pause candidates (or pieces too short):
        # split at a balanced word boundary. Prefer not to break before punctuation.
        candidates = []
        for i in range(1, n):
            if _is_punctuation_token(words[i].text):
                continue
            left_units = _v2_units(words[:i])
            if left_units <= 0:
                continue
            candidates.append((abs(left_units - total_units / 2.0), i))
        if not candidates:
            candidates = [(abs(i - n / 2.0), i) for i in range(1, n)]
        cut = min(candidates)[1]

    return _split_sentence_v2(words[:cut], opts) + _split_sentence_v2(words[cut:], opts)


def build_cues_v2(transcript: Transcript, options: SentenceCueOptions | None = None) -> list[Cue]:
    """Sentence-first cue builder (v2).

    1. Group word tokens into sentences: sentence punctuation, or a pause
       >= ``sentence_pause_ms`` between sentences lacking punctuation.
    2. Each sentence is one cue unless it exceeds ``max_units`` /
       ``max_duration_ms``; only then split at clause punctuation, before
       conjunctions, at pauses >= ``clause_pause_ms``, or balanced as a last resort.
    """
    opts = options or SentenceCueOptions()
    words = _flatten_words(transcript)

    sentences: list[list[Word]] = []
    current: list[Word] = []
    for word in words:
        if _is_punctuation_token(word.text):
            if current:
                current.append(word)
            continue
        if current:
            ended = _current_ends_sentence(current, word.text)
            gap = word.start_ms - max(w.end_ms for w in current)
            if ended or gap >= opts.sentence_pause_ms:
                sentences.append(current)
                current = []
        current.append(word)
    if current:
        sentences.append(current)

    cues: list[Cue] = []
    for sentence in sentences:
        for piece in _split_sentence_v2(sentence, opts):
            if not piece:
                continue
            start = min(word.start_ms for word in piece)
            end = max(word.end_ms for word in piece)
            cues.append(
                Cue(
                    index=len(cues) + 1,
                    start_ms=start,
                    end_ms=max(start, end),
                    text=join_tokens([word.text for word in piece]),
                    words=list(piece),
                )
            )
    return cues


def cues_document(
    cues: list[Cue],
    transcript: Transcript | None,
    options: CueOptions | SentenceCueOptions,
) -> dict[str, object]:
    doc: dict[str, object] = {
        "schema": CUES_SCHEMA,
        "options": asdict(options),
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
