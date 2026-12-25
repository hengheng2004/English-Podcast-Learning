"""ffmpeg / ffprobe helpers: probing, audio extraction, cover frames, chunking."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any


class FFmpegError(RuntimeError):
    pass


def _tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise FFmpegError(f"未找到 {name}。请安装 ffmpeg：`brew install ffmpeg`")
    return path


def run(cmd: list[str], *, timeout: int | None = None) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError(f"命令超时：{' '.join(cmd[:3])} …") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise FFmpegError(f"ffmpeg 执行失败（exit {proc.returncode}）：{detail}")
    return proc


def probe(path: Path) -> dict[str, Any]:
    """Return duration and stream facts for a media file."""
    ffprobe = _tool("ffprobe")
    proc = run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,format_name,bit_rate:stream=codec_type,codec_name,width,height,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ]
    )
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise FFmpegError(f"ffprobe 输出无法解析：{exc}") from exc
    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    try:
        duration_s = float(fmt.get("duration") or 0)
    except (TypeError, ValueError):
        duration_s = 0.0
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {
        "duration_ms": max(0, int(round(duration_s * 1000))),
        "format_name": fmt.get("format_name"),
        "has_video": video is not None,
        "has_audio": audio is not None,
        "width": int(video.get("width") or 0) if video else 0,
        "height": int(video.get("height") or 0) if video else 0,
        "video_codec": video.get("codec_name") if video else None,
        "audio_codec": audio.get("codec_name") if audio else None,
    }


def extract_asr_wav(original: Path, out_wav: Path) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            _tool("ffmpeg"),
            "-nostdin",
            "-y",
            "-i",
            str(original),
            "-vn",
            "-sn",
            "-dn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ]
    )


def extract_play_audio(original: Path, out_m4a: Path) -> None:
    out_m4a.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            _tool("ffmpeg"),
            "-nostdin",
            "-y",
            "-i",
            str(original),
            "-vn",
            "-sn",
            "-dn",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-movflags",
            "+faststart",
            str(out_m4a),
        ]
    )


def extract_cover(original: Path, out_jpg: Path) -> bool:
    """Grab a frame from video input; returns False when the file has no video stream."""
    try:
        run(
            [
                _tool("ffmpeg"),
                "-nostdin",
                "-y",
                "-i",
                str(original),
                "-frames:v",
                "1",
                "-vf",
                "scale='min(480,iw)':-2",
                "-q:v",
                "3",
                str(out_jpg),
            ]
        )
    except FFmpegError:
        if out_jpg.exists():
            out_jpg.unlink()
        return False
    return out_jpg.exists() and out_jpg.stat().st_size > 0


def wav_duration_ms(path: Path) -> int:
    try:
        with wave.open(str(path), "rb") as handle:
            rate = handle.getframerate()
            return int(round(handle.getnframes() * 1000.0 / rate)) if rate else 0
    except (wave.Error, OSError, EOFError):
        return 0


def slice_wav(src: Path, dst: Path, start_ms: int, end_ms: int) -> None:
    """Copy a [start_ms, end_ms) slice of a PCM WAV file."""
    with wave.open(str(src), "rb") as reader:
        rate = reader.getframerate()
        channels = reader.getnchannels()
        width = reader.getsampwidth()
        start_frame = max(0, int(start_ms * rate / 1000))
        end_frame = max(start_frame + 1, int(end_ms * rate / 1000))
        reader.setpos(min(start_frame, reader.getnframes()))
        frames = reader.readframes(max(0, end_frame - start_frame))
        dst.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(dst), "wb") as writer:
            writer.setnchannels(channels)
            writer.setsampwidth(width)
            writer.setframerate(rate)
            writer.writeframes(frames)


_SILENCE_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SILENCE_END = re.compile(r"silence_end:\s*(-?[\d.]+)")


def detect_silences(wav_path: Path, noise_db: float = -35.0, min_silence_s: float = 0.45) -> list[tuple[int, int]]:
    """Return silence intervals in ms using ffmpeg's ``silencedetect``."""
    proc = run(
        [
            _tool("ffmpeg"),
            "-nostdin",
            "-hide_banner",
            "-i",
            str(wav_path),
            "-af",
            f"silencedetect=noise={noise_db}dB:d={min_silence_s}",
            "-f",
            "null",
            "-",
        ]
    )
    text = (proc.stderr or "") + "\n" + (proc.stdout or "")
    silences: list[tuple[int, int]] = []
    start: float | None = None
    for line in text.splitlines():
        m = _SILENCE_START.search(line)
        if m:
            start = max(0.0, float(m.group(1)))
            continue
        m = _SILENCE_END.search(line)
        if m and start is not None:
            end = max(start, float(m.group(1)))
            silences.append((int(start * 1000), int(end * 1000)))
            start = None
    if start is not None:
        duration = wav_duration_ms(wav_path)
        silences.append((int(start * 1000), duration))
    return silences


def plan_chunks(
    duration_ms: int,
    silences: list[tuple[int, int]],
    *,
    max_chunk_ms: int = 280_000,
    min_chunk_ms: int = 30_000,
) -> list[tuple[int, int]]:
    """Split [0, duration] into chunks <= max_chunk_ms, cutting mid-silence when possible."""
    if duration_ms <= max_chunk_ms:
        return [(0, duration_ms)]
    mids = sorted(
        mid
        for (s, e) in silences
        for mid in [(s + e) // 2]
        if 0 < mid < duration_ms
    )
    chunks: list[tuple[int, int]] = []
    start = 0
    while duration_ms - start > max_chunk_ms:
        limit = start + max_chunk_ms
        candidates = [mid for mid in mids if start + min_chunk_ms < mid <= limit]
        cut = max(candidates) if candidates else limit
        chunks.append((start, cut))
        start = cut
    chunks.append((start, duration_ms))
    return chunks
