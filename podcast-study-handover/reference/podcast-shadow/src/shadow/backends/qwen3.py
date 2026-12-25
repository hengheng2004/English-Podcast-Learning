"""Qwen3-ASR + Qwen3-ForcedAligner backend via MLX (Apple Silicon).

Best for mixed Chinese/English content: Qwen3-ASR handles zh/en/yue and
code-switching, and Qwen3-ForcedAligner adds word/character-level timestamps.
Heavy imports happen lazily so the base install stays dependency-free.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

from ..schema import TRANSCRIPT_SCHEMA, Transcript, Word
from ..cues import ends_sentence, join_tokens

DEFAULT_MODEL = "Qwen/Qwen3-ASR-0.6B"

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
    "yue-CN": "Chinese",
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


def decode_to_wav(audio: Path, workdir: Path) -> Path:
    """Return a 16 kHz mono WAV path for audio.

    WAV input is used as-is.  For compressed audio we prefer ffmpeg when
    installed, then fall back to macOS's built-in ``afconvert`` so the backend
    works without extra installs.
    """
    audio = Path(audio).expanduser().resolve()
    if audio.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio), "rb") as handle:
                if handle.getframerate() == 16000 and handle.getnchannels() == 1:
                    return audio
        except (wave.Error, OSError, EOFError):
            pass  # unusual WAV encoding: transcode below
    out = workdir / "decoded.wav"
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        proc = subprocess.run(
            [ffmpeg, "-nostdin", "-y", "-i", str(audio), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(out)],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and out.exists():
            return out
    afconvert = shutil.which("afconvert") or ("/usr/bin/afconvert" if Path("/usr/bin/afconvert").exists() else None)
    if afconvert:
        proc = subprocess.run(
            [afconvert, "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(audio), str(out)],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and out.exists():
            return out
        detail = (proc.stderr or proc.stdout).strip()[-400:]
        raise Qwen3BackendError(
            f"could not decode {audio.name} to WAV ({detail}). Install ffmpeg (`brew install ffmpeg`) "
            "or convert the file to 16 kHz mono WAV first."
        )
    raise Qwen3BackendError(
        f"{audio.name} is not WAV and neither ffmpeg nor afconvert is available; "
        "convert to 16 kHz mono WAV or install ffmpeg."
    )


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
    try:
        from mlx_qwen3_asr import Session
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise Qwen3BackendError(
            "Qwen3 backend needs the optional MLX dependencies: run `uv sync --extra qwen` "
            "(Apple Silicon only)."
        ) from exc

    audio = Path(audio).expanduser().resolve()
    if not audio.is_file():
        raise Qwen3BackendError(f"audio file not found: {audio}")

    model_id = _resolve_path(model or os.environ.get("SHADOW_QWEN_MODEL") or DEFAULT_MODEL)
    aligner = _resolve_path(os.environ.get("SHADOW_QWEN_ALIGNER", "")) or None
    language = language_from_locale(locale)

    with tempfile.TemporaryDirectory(prefix="shadow-qwen3-") as tmp:
        wav_path = decode_to_wav(audio, Path(tmp))
        duration_ms = _wav_duration_ms(wav_path)
        try:
            session = Session(model=model_id)
            result = session.transcribe(
                str(wav_path),
                language=language,
                return_timestamps=True,
                forced_aligner=aligner,
            )
        except Qwen3BackendError:
            raise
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
