"""Qwen3-ASR + Qwen3-ForcedAligner backend via MLX (Apple Silicon).

Best for mixed Chinese/English content: Qwen3-ASR handles zh/en/yue and
code-switching, and Qwen3-ForcedAligner adds word/character-level timestamps.
Heavy imports happen lazily so the base install stays light, and the MLX
session (model + tokenizer) is cached in-process so a long-running worker
only pays the model load cost once.
"""

from __future__ import annotations

import gc
import os
import re
import threading
import wave
from dataclasses import dataclass
from pathlib import Path

from ..cues import ends_sentence, join_tokens
from ..schema import TRANSCRIPT_SCHEMA, Transcript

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


def _find_token(haystack: str, needle: str, cursor: int) -> tuple[int, int]:
    if not needle:
        return -1, -1
    index = haystack.find(needle, cursor)
    if index >= 0:
        return index, index + len(needle)
    index = haystack.lower().find(needle.lower(), cursor)
    if index >= 0:
        return index, index + len(needle)
    return -1, -1


def attach_display_text(full_text: str, tokens: list[_Token]) -> tuple[list[_Token], int]:
    """Re-attach punctuation from the full transcript to aligned tokens.

    The aligner returns bare words/characters; ``result.text`` has punctuation
    and casing.  Walk both in order and give every token its original slice,
    moving leading punctuation onto the previous token.
    """
    out: list[_Token] = []
    cursor = 0
    for token in tokens:
        start, end = _find_token(full_text, token.text, cursor)
        if start < 0:
            display = token.text
        else:
            # Keep punctuation glued to the token, including at the very end
            # of the transcript and closing quotes after a full stop.
            display_end = end
            while display_end < len(full_text) and full_text[display_end] in _PUNCT_AFTER:
                display_end += 1
            display = full_text[cursor:display_end].strip()
            cursor = display_end
        display = display.strip()
        leading = ""
        while display and display[0] in _TRAILING_PUNCT and len(display) > 1:
            leading += display[0]
            display = display[1:]
        if leading and out:
            out[-1].text += leading
        out.append(_Token(text=display or token.text, start_ms=token.start_ms, end_ms=token.end_ms))
    return out, cursor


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
