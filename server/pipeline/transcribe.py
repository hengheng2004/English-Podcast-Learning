"""Run the selected ASR backend, chunking long audio at silences (<= 280 s per chunk)."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Callable

from server.app.constants import BACKENDS, MAX_CHUNK_MS, MIN_CHUNK_MS
from server.media.ffmpeg import detect_silences, plan_chunks, slice_wav, wav_duration_ms
from server.transcription.backends import get_backend
from server.transcription.schema import Segment, Transcript, Word

ProgressFn = Callable[[float], None]


def resolve_backend(backend_key: str) -> dict:
    spec = BACKENDS.get(backend_key)
    if spec is None:
        raise ValueError(f"未知的转写后端：{backend_key}")
    return spec


def _shift(transcript: Transcript, offset_ms: int) -> list[Segment]:
    shifted: list[Segment] = []
    for seg in transcript.segments:
        words = [
            Word(
                text=w.text,
                start_ms=w.start_ms + offset_ms,
                end_ms=w.end_ms + offset_ms,
                confidence=w.confidence,
            )
            for w in seg.words
        ]
        shifted.append(
            Segment(
                start_ms=seg.start_ms + offset_ms,
                end_ms=seg.end_ms + offset_ms,
                text=seg.text,
                words=words,
            )
        )
    return shifted


def transcribe_audio(
    wav_path: Path,
    backend_key: str,
    locale: str | None = "auto",
    on_progress: ProgressFn | None = None,
    *,
    max_chunk_ms: int = MAX_CHUNK_MS,
    min_chunk_ms: int = MIN_CHUNK_MS,
) -> Transcript:
    """Transcribe a 16 kHz mono WAV with the configured backend.

    Audio longer than ``max_chunk_ms`` is split at low-energy pauses (ffmpeg
    ``silencedetect``) and each chunk's timestamps are shifted by its offset
    before merging.
    """
    spec = resolve_backend(backend_key)
    wav_path = Path(wav_path).resolve()
    if not wav_path.is_file():
        raise FileNotFoundError(f"ASR 音频不存在：{wav_path}")
    engine = spec["engine"]
    model = spec["model"]
    effective_locale = spec.get("locale") or locale or "auto"
    backend_fn = get_backend(engine)

    duration_ms = wav_duration_ms(wav_path)
    if duration_ms <= 0:
        raise RuntimeError("无法读取 ASR 音频时长，文件可能已损坏")

    chunks = [(0, duration_ms)]
    if duration_ms > max_chunk_ms:
        silences = detect_silences(wav_path)
        chunks = plan_chunks(
            duration_ms, silences, max_chunk_ms=max_chunk_ms, min_chunk_ms=min_chunk_ms
        )

    segments: list[Segment] = []
    detected_language = None
    aligner = spec.get("aligner")
    with tempfile.TemporaryDirectory(prefix="podcast-study-chunks-") as tmp:
        for index, (start_ms, end_ms) in enumerate(chunks):
            if len(chunks) == 1 and start_ms == 0 and end_ms == duration_ms:
                chunk_path = wav_path
            else:
                chunk_path = Path(tmp) / f"chunk-{index:03d}.wav"
                slice_wav(wav_path, chunk_path, start_ms, end_ms)
            result = backend_fn(chunk_path, effective_locale, model)
            if detected_language is None:
                detected_language = (result.metadata or {}).get("detected_language")
            if not aligner:
                aligner = (result.metadata or {}).get("aligner")
            segments.extend(_shift(result, start_ms))
            if on_progress:
                on_progress((index + 1) / len(chunks))

    segments.sort(key=lambda seg: (seg.start_ms, seg.end_ms))
    metadata = {
        "detected_language": detected_language,
        "aligner": aligner,
        "chunks": [{"start_ms": s, "end_ms": e} for s, e in chunks],
    }
    return Transcript(
        backend=engine,
        model=model or "SpeechTranscriber",
        locale=effective_locale,
        audio_path=str(wav_path),
        duration_ms=duration_ms,
        segments=segments,
        metadata=metadata,
    )
