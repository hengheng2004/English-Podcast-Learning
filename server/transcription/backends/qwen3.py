"""Qwen3-ASR + Qwen3-ForcedAligner backend via MLX (Apple Silicon).

Best for mixed Chinese/English content: Qwen3-ASR handles zh/en/yue and
code-switching, and Qwen3-ForcedAligner adds word/character-level timestamps.
Heavy imports happen lazily so the base install stays light, and the MLX
session (model + tokenizer) is cached in-process so a long-running worker
only pays the model load cost once.
"""

from __future__ import annotations

import gc
import logging
import os
import re
import threading
import wave
from dataclasses import dataclass
from pathlib import Path

from ..cues import ends_sentence, is_cjk_char, join_tokens
from ..schema import TRANSCRIPT_SCHEMA, Transcript

logger = logging.getLogger("podcast_study.qwen3")

DEFAULT_MODEL = "Qwen/Qwen3-ASR-0.6B"
ALIGNER_MODEL = "Qwen/Qwen3-ForcedAligner-0.6B"

_LOCALE_LANGUAGES = {
    "en": "English",
    "zh": "Chinese",
    "yue": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "ru": "Russian",
    "ar": "Arabic",
    "id": "Indonesian",
    "ms": "Malay",
    "th": "Thai",
    "vi": "Vietnamese",
    "tr": "Turkish",
    "hi": "Hindi",
    "nl": "Dutch",
}

_TRAILING_PUNCT = "。，、；：！？….,!?;:"
_PUNCT_AFTER = set(_TRAILING_PUNCT) | set("\"'”’」』）》】")


class Qwen3BackendError(RuntimeError):
    pass


@dataclass(slots=True)
class _Token:
    text: str
    start_ms: int
    end_ms: int


_SESSIONS: dict[str, object] = {}
_SESSION_LOCK = threading.Lock()


def _resolve_path(value: str) -> str:
    """Expand ~ so local model directories can come from env/config."""
    return str(Path(value).expanduser()) if value else value


def language_from_locale(locale: str | None) -> str | None:
    """Map CLI locale values (en-US, zh-CN, auto) to Qwen3-ASR language names."""
    if not locale:
        return None
    locale = locale.strip()
    if locale.lower() in {"auto", "detect", "none"}:
        return None
    if locale in _LOCALE_LANGUAGES:
        return _LOCALE_LANGUAGES[locale]
    primary = re.split(r"[-_]", locale)[0].lower()
    return _LOCALE_LANGUAGES.get(primary, locale)


def _wav_duration_ms(path: Path) -> int | None:
    try:
        with wave.open(str(path), "rb") as handle:
            frames = handle.getnframes()
            rate = handle.getframerate()
            if rate <= 0:
                return None
            return int(round(frames * 1000.0 / rate))
    except (wave.Error, OSError, EOFError):
        return None


def _get_session(model_id: str):
    """Return a cached MLX session; only one ASR model stays resident at a time."""
    try:
        from mlx_qwen3_asr import Session
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise Qwen3BackendError(
            "Qwen3 backend needs the MLX dependencies: run `uv sync` (Apple Silicon only)."
        ) from exc

    with _SESSION_LOCK:
        session = _SESSIONS.get(model_id)
        if session is not None:
            return session
        # Release any previously resident model before loading a different one
        # so switching between 1.7B / 0.6B does not pile up unified memory.
        if _SESSIONS:
            _SESSIONS.clear()
            gc.collect()
            try:
                import mlx.core as mx

                mx.clear_cache()
            except Exception:  # pragma: no cover - best effort
                pass
        try:
            session = Session(model=model_id)
        except Exception as exc:  # noqa: BLE001 - normalize third-party errors
            raise Qwen3BackendError(
                f"无法加载 Qwen3-ASR 模型 {model_id}：{exc}。"
                "请确认已运行 `uv run python scripts/setup_models.py --size 1.7b`（或 0.6b）并已设置 HF_HOME。"
            ) from exc
        _SESSIONS[model_id] = session
        return session


def unload_sessions() -> None:
    """Drop resident model sessions (used by tests / maintenance)."""
    with _SESSION_LOCK:
        _SESSIONS.clear()
        gc.collect()
        try:
            import mlx.core as mx

            mx.clear_cache()
        except Exception:  # pragma: no cover
            pass


_ALIGN_WORD_RE = re.compile(
    r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*"
    r"|[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]"
)


def _normalize_token_text(text: str) -> str:
    """Lowercase alphanumerics only: 'onif' == 'on—if', '20' == '2.0'."""
    return "".join(ch.lower() for ch in text if ch.isalnum())


def _build_normalized_text(full_text: str) -> tuple[str, list[int], list[bool]]:
    """Normalized haystack + original char index per char + unit-start flags.

    A unit is a run of non-CJK alphanumerics, or one CJK character.  Matching
    must start and end on unit boundaries, so a token like ``20`` can match
    ``2.0`` but never the ``20`` inside ``2028``.
    """
    chars: list[str] = []
    positions: list[int] = []
    unit_starts: list[bool] = []
    prev: str | None = None
    for index, ch in enumerate(full_text):
        if ch.isalnum():
            chars.append(ch.lower())
            positions.append(index)
            unit_starts.append(
                prev is None
                or not prev.isalnum()
                or is_cjk_char(ch)
                or is_cjk_char(prev)
            )
        prev = ch
    return "".join(chars), positions, unit_starts


def _find_normalized(
    norm_text: str, unit_starts: list[bool], needle: str, from_pos: int
) -> tuple[int, int]:
    """Find ``needle`` in normalized text, respecting original word boundaries."""
    if not needle:
        return -1, -1
    size = len(needle)
    total = len(norm_text)
    pos = norm_text.find(needle, from_pos)
    while pos != -1:
        end = pos + size
        if unit_starts[pos] and (end == total or unit_starts[end]):
            return pos, end
        pos = norm_text.find(needle, pos + 1)
    return -1, -1


def _gap_fill_items(
    full_text: str, seg_start: int, seg_end: int, time_from: int, time_to: int | None
) -> list[dict[str, object]]:
    """Words present in full_text but missing from the aligner token stream.

    They are emitted as extra tokens whose times are interpolated between the
    surrounding tokens (proportional to character length), so display text is
    never silently swallowed into a neighbour or lost.
    """
    if seg_end <= seg_start:
        return []
    chunk = full_text[seg_start:seg_end]
    found = list(_ALIGN_WORD_RE.finditer(chunk))
    if not found:
        return []
    t0 = max(0, int(time_from))
    if time_to is None or time_to < t0:
        t1 = t0 + 90 * max(1, seg_end - seg_start)
    else:
        t1 = max(t0, int(time_to))
    total = sum(len(m.group(0)) for m in found) or 1
    elapsed = 0
    items: list[dict[str, object]] = []
    for match in found:
        word = match.group(0)
        start = t0 + int(round((t1 - t0) * elapsed / total))
        elapsed += len(word)
        end = t0 + int(round((t1 - t0) * elapsed / total))
        items.append(
            {
                "orig_start": seg_start + match.start(),
                "orig_end": seg_start + match.end(),
                "start_ms": start,
                "end_ms": max(start, end),
            }
        )
    return items


def attach_display_text(full_text: str, tokens: list[_Token]) -> tuple[list[_Token], int]:
    """Re-attach punctuation/casing from the full transcript to aligned tokens.

    The aligner returns bare tokens that may merge words/punctuation
    (``onif`` for ``on—if``, ``20`` for ``2.0``, ``twentysecond`` for
    ``twenty-second``); ``result.text`` has the proper spacing/punctuation.

    Alignment is done on a normalized view (lowercase alphanumerics) with word
    boundaries, walking both sides strictly in order.  Display text is sliced
    between consecutive matched token starts, so:
    - every token gets exactly its own span (never the text between a stale
      cursor and a later match — that used to glue hundreds of characters into
      one token and duplicate text);
    - concatenated aligner tokens map back to the original spelling
      (``onif`` → ``on—if``, ``20`` → ``2.0``);
    - words present only in ``full_text`` become extra tokens with interpolated
      times; aligner tokens not present in ``full_text`` are dropped with a
      warning instead of injecting invented text.
    """
    if not full_text.strip() or not tokens:
        return [], 0
    norm_text, positions, unit_starts = _build_normalized_text(full_text)

    matched: list[dict[str, object]] = []
    dropped: list[str] = []
    cursor = 0
    for token in tokens:
        needle = _normalize_token_text(token.text)
        if not needle:
            continue  # bare punctuation is handled by the surrounding spans
        start, end = _find_normalized(norm_text, unit_starts, needle, cursor)
        if start < 0:
            dropped.append(token.text)
            continue
        start_ms = max(0, int(token.start_ms))
        end_ms = max(start_ms, int(token.end_ms))
        matched.append(
            {
                "orig_start": positions[start],
                "orig_end": positions[end - 1] + 1,
                "start_ms": start_ms,
                "end_ms": end_ms,
            }
        )
        cursor = end

    if dropped:
        logger.warning(
            "aligner: dropped %d token(s) not found in transcript text: %s",
            len(dropped),
            ", ".join(repr(item) for item in dropped[:8]),
        )

    # Interleave matched tokens with any full_text words the aligner missed.
    items: list[dict[str, object]] = []
    prev_orig = 0
    prev_end_ms: int | None = None
    prev_start_ms: int | None = None
    for index, item in enumerate(matched):
        orig_start = int(item["orig_start"])
        if orig_start > prev_orig:
            if prev_end_ms is None:
                gap_from = max(0, int(item["start_ms"]) - 90 * (orig_start - prev_orig))
                gap_to = int(item["start_ms"])
            else:
                gap_from = prev_end_ms
                gap_to = int(item["start_ms"])
            items.extend(_gap_fill_items(full_text, prev_orig, orig_start, gap_from, gap_to))
        items.append(item)
        prev_orig = int(item["orig_end"])
        prev_end_ms = int(item["end_ms"])
        prev_start_ms = int(item["start_ms"])
    if prev_orig < len(full_text):
        trailing_from = prev_end_ms if prev_end_ms is not None else (prev_start_ms or 0)
        items.extend(_gap_fill_items(full_text, prev_orig, len(full_text), trailing_from, None))

    out: list[_Token] = []
    for index, item in enumerate(items):
        display_start = 0 if index == 0 else int(item["orig_start"])
        display_end = int(items[index + 1]["orig_start"]) if index + 1 < len(items) else len(full_text)
        display = full_text[display_start:display_end].strip()
        if not display:
            continue
        start_ms = int(item["start_ms"])
        end_ms = max(start_ms, int(item["end_ms"]))
        out.append(_Token(text=display, start_ms=start_ms, end_ms=end_ms))
    return out, (len(full_text) if out else 0)


def group_tokens(tokens: list[_Token], pause_ms: int = 800, max_tokens: int = 60) -> list[dict]:
    """Group aligned tokens into sentence-ish segments for the transcript schema."""
    segments: list[dict] = []
    current: list[_Token] = []

    def flush() -> None:
        nonlocal current
        if not current:
            return
        segments.append(
            {
                "start_ms": current[0].start_ms,
                "end_ms": max(w.end_ms for w in current),
                "text": join_tokens([w.text for w in current]),
                "words": [
                    {"text": w.text, "start_ms": w.start_ms, "end_ms": w.end_ms} for w in current
                ],
            }
        )
        current = []

    for token in tokens:
        if current:
            gap = token.start_ms - current[-1].end_ms
            if gap >= pause_ms or ends_sentence(current[-1].text) or len(current) >= max_tokens:
                flush()
        current.append(token)
    flush()
    return segments


def transcribe(audio: Path, locale: str | None = None, model: str | None = None) -> Transcript:
    """Transcribe a 16 kHz mono WAV (or any audio decodable by mlx-audio) into a Transcript."""
    try:
        import mlx_qwen3_asr  # noqa: F401 - fail fast with a clear message
    except ImportError as exc:  # pragma: no cover - depends on venv
        raise Qwen3BackendError(
            "Qwen3 backend needs the MLX dependencies: run `uv sync` (Apple Silicon only)."
        ) from exc

    audio = Path(audio).expanduser().resolve()
    if not audio.is_file():
        raise Qwen3BackendError(f"audio file not found: {audio}")

    model_id = _resolve_path(model or os.environ.get("SHADOW_QWEN_MODEL") or DEFAULT_MODEL)
    aligner = _resolve_path(os.environ.get("SHADOW_QWEN_ALIGNER", "")) or None
    language = language_from_locale(locale)

    session = _get_session(model_id)
    duration_ms = _wav_duration_ms(audio)
    try:
        result = session.transcribe(
            str(audio),
            language=language,
            return_timestamps=True,
            forced_aligner=aligner,
        )
    except Exception as exc:  # noqa: BLE001 - normalize third-party errors
        raise Qwen3BackendError(f"Qwen3-ASR transcription failed: {exc}") from exc

    raw_segments = result.segments or []
    tokens = [
        _Token(
            text=str(item.get("text", "")).strip(),
            start_ms=max(0, int(round(float(item.get("start", 0.0)) * 1000))),
            end_ms=max(0, int(round(float(item.get("end", 0.0)) * 1000))),
        )
        for item in raw_segments
        if isinstance(item, dict) and str(item.get("text", "")).strip()
    ]
    for token in tokens:
        if token.end_ms < token.start_ms:
            token.end_ms = token.start_ms

    full_text = str(result.text or "").strip()
    tokens, _ = attach_display_text(full_text, tokens)
    segments = group_tokens(tokens)
    # Drop cached Metal buffers (including the temporary forced-aligner buffers)
    # right after inference so a long-running worker does not hold onto peak memory.
    try:
        import mlx.core as mx

        mx.clear_cache()
    except Exception:  # pragma: no cover - best effort
        pass

    data = {
        "schema": TRANSCRIPT_SCHEMA,
        "backend": "qwen3",
        "model": model_id,
        "locale": locale,
        "audio_path": str(audio),
        "duration_ms": duration_ms or (segments[-1]["end_ms"] if segments else 0),
        "segments": segments,
        "metadata": {
            "detected_language": getattr(result, "language", None),
            "aligner": "Qwen3-ForcedAligner-0.6B",
            "text": full_text,
        },
    }
    return Transcript.from_dict(data)
