"""Episode processing pipeline: extract → transcribe → align (cues) → notes → done.

Every stage is resumable: completed artifacts are detected and skipped, so
``retry`` / worker restarts continue from the failed stage.
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from server.app import config, events
from server.app.constants import BACKENDS
from server.app.db import dumps, get_conn, loads, now_iso
from server.app.settings_store import load_settings
from server.media import ffmpeg
from server.pipeline.notes import NoteJobAbort, generate_notes_for_episode
from server.pipeline.postprocess import (
    build_cues_document,
    canonical_transcript_hash,
    cue_build_config_from_settings,
)
from server.pipeline.transcribe import transcribe_audio
from server.transcription.schema import Transcript

logger = logging.getLogger("podcast_study.pipeline")


class PipelineError(RuntimeError):
    pass


def _update_episode(episode_id: str, **fields: Any) -> bool:
    if not fields:
        return events.get_episode_row(episode_id) is not None
    cols = [f"{key} = ?" for key in fields]
    cols.append("updated_at = ?")
    values = list(fields.values()) + [now_iso(), episode_id]
    with get_conn() as conn:
        cur = conn.execute(f"UPDATE episodes SET {', '.join(cols)} WHERE id = ?", values)
        return cur.rowcount > 0


def _check_exists(episode_id: str) -> None:
    if events.get_episode_row(episode_id) is None:
        raise NoteJobAbort("episode deleted")


def _set_phase(episode_id: str, phase: str, progress: float, **extra: Any) -> None:
    _check_exists(episode_id)
    with get_conn() as conn:
        conn.execute(
            "UPDATE episodes SET status = 'processing', phase = ?, progress = ?, updated_at = ? WHERE id = ?",
            (phase, round(progress, 4), now_iso(), episode_id),
        )
    events.emit(episode_id, "phase", {"phase": phase, "progress": round(progress, 4), **extra})


def _find_original(episode: dict[str, Any], lib: Path) -> Path | None:
    source = episode.get("source_path")
    if source:
        path = Path(source)
        if path.is_file():
            return path
    candidates = sorted(p for p in lib.glob("original.*") if p.is_file())
    return candidates[0] if candidates else None


def _extract_stage(
    episode: dict[str, Any], lib: Path, settings: dict[str, Any], backend_key: str, asr_model: str
) -> dict[str, Any]:
    eid = episode["id"]
    audio = lib / "audio.m4a"
    asr_wav = lib / "asr16k.wav"
    cover = lib / "cover.jpg"
    meta_path = lib / "meta.json"
    cues_exist = (lib / "cues.json").is_file()
    meta = loads(meta_path.read_text(encoding="utf-8"), {}) if meta_path.is_file() else {}
    audio_ready = audio.is_file() and audio.stat().st_size > 0
    # Resume: audio + metadata + (ASR wav for transcribing, or final cues if transcribe is done)
    if audio_ready and meta.get("duration_ms") and (asr_wav.is_file() or cues_exist):
        return meta

    original = _find_original(episode, lib)
    if original is None and not audio_ready:
        raise PipelineError("找不到原始上传文件，且播放音轨不存在，无法继续处理")

    _set_phase(eid, "extracting", 0.02)
    probe_src = original if original is not None else audio
    info = ffmpeg.probe(probe_src)
    duration_ms = int(info.get("duration_ms") or 0)
    if duration_ms <= 0:
        raise PipelineError("无法读取音频时长（文件可能已损坏或没有音频流）")
    if not info.get("has_audio") and original is not None and original.suffix.lower() not in {".mp4", ".mov", ".webm", ".mkv"}:
        # Some containers report oddly; only fail hard when ffprobe sees no audio at all.
        pass
    max_minutes = int((settings.get("upload") or {}).get("max_duration_minutes") or 180)
    if max_minutes > 0 and duration_ms > max_minutes * 60_000:
        raise PipelineError(
            f"音频时长约 {duration_ms // 60000} 分钟，超过上限 {max_minutes} 分钟（可在设置页调整上限）"
        )

    has_cover = cover.is_file() and cover.stat().st_size > 0
    if original is not None:
        _check_exists(eid)
        if not asr_wav.is_file():
            ffmpeg.extract_asr_wav(original, asr_wav)
        if not audio_ready:
            ffmpeg.extract_play_audio(original, audio)
        if info.get("has_video") and not has_cover:
            has_cover = ffmpeg.extract_cover(original, cover)
    if not audio.is_file() or audio.stat().st_size == 0:
        raise PipelineError("播放音轨生成失败")
    if not asr_wav.is_file() and not cues_exist:
        ffmpeg.extract_asr_wav(audio, asr_wav)

    new_meta = {
        "duration_ms": duration_ms,
        "has_video": bool(info.get("has_video")),
        "has_cover": bool(has_cover),
        "width": info.get("width") or 0,
        "height": info.get("height") or 0,
        "backend": backend_key,
        "asr_model": asr_model,
    }
    meta_path.write_text(dumps(new_meta), encoding="utf-8")
    _update_episode(
        eid,
        duration_ms=duration_ms,
        cover_path="cover.jpg" if has_cover else None,
    )

    # Default: do not keep the original upload (video can be large).
    retain = bool((settings.get("storage") or {}).get("retain_original", False))
    if not retain and original is not None and original.parent == lib and original.name.startswith("original."):
        try:
            original.unlink()
        except OSError:
            pass
        _update_episode(eid, source_path=None)

    _set_phase(eid, "extracting", 0.06)
    return new_meta


def _save_transcript_row(episode_id: str, transcript_dict: dict[str, Any], cues_doc: dict[str, Any]) -> str:
    transcript_hash = canonical_transcript_hash(cues_doc)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO transcripts(episode_id, schema_version, data, transcript_hash, created_at) "
            "VALUES(?, ?, ?, ?, ?) ON CONFLICT(episode_id) DO UPDATE SET "
            "schema_version = excluded.schema_version, data = excluded.data, "
            "transcript_hash = excluded.transcript_hash, created_at = excluded.created_at",
            (
                episode_id,
                str(transcript_dict.get("schema") or "shadow.transcript.v1"),
                dumps(transcript_dict),
                transcript_hash,
                now_iso(),
            ),
        )
    return transcript_hash


def _ensure_transcript_row(episode_id: str, lib: Path) -> None:
    with get_conn() as conn:
        row = conn.execute("SELECT 1 FROM transcripts WHERE episode_id = ?", (episode_id,)).fetchone()
    if row:
        return
    transcript_path = lib / "transcript.json"
    cues_path = lib / "cues.json"
    if not transcript_path.is_file() or not cues_path.is_file():
        return
    transcript_dict = loads(transcript_path.read_text(encoding="utf-8"), {})
    cues_doc = loads(cues_path.read_text(encoding="utf-8"), {})
    _save_transcript_row(episode_id, transcript_dict, cues_doc)


def _cleanup_after_align(lib: Path, settings: dict[str, Any]) -> None:
    keep_wav = bool((settings.get("storage") or {}).get("keep_asr_wav", False))
    raw_path = lib / "transcript.raw.json"
    try:
        raw_path.unlink(missing_ok=True)
    except OSError:
        pass
    if not keep_wav:
        try:
            (lib / "asr16k.wav").unlink(missing_ok=True)
        except OSError:
            pass


def run_process_job(job: dict[str, Any]) -> dict[str, Any]:
    """Process one ``process`` job; returns a small result dict for the worker log."""
    episode_id = str(job["episode_id"])
    episode = events.get_episode_row(episode_id)
    if episode is None:
        logger.info("job %s skipped: episode %s no longer exists", job.get("id"), episode_id)
        return {"status": "skipped"}

    lib = config.LIBRARY_DIR / episode_id
    lib.mkdir(parents=True, exist_ok=True)
    settings = load_settings()
    from server.app.constants import DEFAULT_BACKEND

    backend_key = str((settings.get("transcription") or {}).get("backend") or DEFAULT_BACKEND)
    if backend_key not in BACKENDS:
        backend_key = DEFAULT_BACKEND
    spec = BACKENDS[backend_key]
    asr_model = spec.get("model") or "SpeechTranscriber"

    _update_episode(
        episode_id,
        status="processing",
        error=None,
        failed_phase=None,
        backend=backend_key,
        asr_model=asr_model,
    )
    phase = "extracting"
    try:
        # 1) extract ---------------------------------------------------------
        meta = _extract_stage(episode, lib, settings, backend_key, asr_model)
        duration_ms = int(meta.get("duration_ms") or 0)

        cues_path = lib / "cues.json"
        transcript_path = lib / "transcript.json"
        raw_path = lib / "transcript.raw.json"
        aligned = cues_path.is_file() and transcript_path.is_file()

        if not aligned:
            # 2) transcribe --------------------------------------------------
            phase = "transcribing"
            raw_transcript: Transcript | None = None
            if raw_path.is_file():
                try:
                    raw_transcript = Transcript.from_dict(
                        json.loads(raw_path.read_text(encoding="utf-8"))
                    )
                except Exception:  # noqa: BLE001 - corrupt partial file -> redo
                    raw_transcript = None
            if raw_transcript is None:
                _set_phase(episode_id, "transcribing", 0.08)
                asr_wav = lib / "asr16k.wav"
                if not asr_wav.is_file():
                    source = lib / "audio.m4a"
                    if not source.is_file():
                        raise PipelineError("缺少 ASR 音频，无法转写")
                    ffmpeg.extract_asr_wav(source, asr_wav)
                last_emit = [0.0]

                def on_progress(fraction: float) -> None:
                    progress = 0.08 + 0.56 * max(0.0, min(1.0, fraction))
                    _update_episode(episode_id, progress=round(progress, 4))
                    if fraction >= 1.0 or progress - last_emit[0] >= 0.03:
                        last_emit[0] = progress
                        events.emit(
                            episode_id,
                            "phase",
                            {
                                "phase": "transcribing",
                                "progress": round(progress, 4),
                                "chunk_progress": round(fraction, 4),
                                "backend": backend_key,
                                "model": asr_model,
                            },
                        )

                raw_transcript = transcribe_audio(
                    asr_wav,
                    backend_key,
                    (settings.get("transcription") or {}).get("locale") or "auto",
                    on_progress=on_progress,
                )
                _check_exists(episode_id)
                raw_path.write_text(
                    json.dumps(raw_transcript.to_dict(), ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )

            # 3) align -------------------------------------------------------
            phase = "aligning"
            _set_phase(episode_id, "aligning", 0.68)
            version, options = cue_build_config_from_settings(settings)
            cues_doc = build_cues_document(raw_transcript, options, version=version)
            transcript_dict = raw_transcript.to_dict()
            if not transcript_dict.get("duration_ms"):
                transcript_dict["duration_ms"] = duration_ms
            if not cues_doc.get("cues"):
                raise PipelineError("转写结果为空：没有识别到任何语音内容")

            _check_exists(episode_id)
            transcript_path.write_text(
                json.dumps(transcript_dict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            cues_path.write_text(
                json.dumps(cues_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            _save_transcript_row(episode_id, transcript_dict, cues_doc)
            detected = (raw_transcript.metadata or {}).get("detected_language")
            _update_episode(
                episode_id,
                duration_ms=duration_ms or transcript_dict.get("duration_ms") or 0,
                language=str(detected) if detected else ((settings.get("transcription") or {}).get("locale") or "auto"),
                progress=0.72,
            )
            _cleanup_after_align(lib, settings)
            events.emit(
                episode_id,
                "transcript_ready",
                {"cues": cues_doc["cue_count"], "duration_ms": duration_ms or transcript_dict.get("duration_ms") or 0},
            )
        else:
            _ensure_transcript_row(episode_id, lib)

        _check_exists(episode_id)
        # 4) notes -----------------------------------------------------------
        phase = "generating_notes"
        _set_phase(episode_id, "generating_notes", 0.72)
        result = generate_notes_for_episode(episode_id, lib)
        status = result.get("status") or "partial"

        # 5) done ------------------------------------------------------------
        _check_exists(episode_id)
        with get_conn() as conn:
            conn.execute(
                "UPDATE episodes SET status = ?, phase = 'done', progress = 1.0, "
                "failed_phase = NULL, error = NULL, updated_at = ? WHERE id = ?",
                (status, now_iso(), episode_id),
            )
        events.emit(episode_id, "done", {"status": status})
        logger.info("episode %s processed: status=%s", episode_id, status)
        return {"status": status}

    except NoteJobAbort:
        logger.info("episode %s was deleted during processing; cleaning up", episode_id)
        shutil.rmtree(lib, ignore_errors=True)
        return {"status": "skipped"}
    except Exception as exc:  # noqa: BLE001 - boundary: persist failure for the UI
        message = str(exc) or type(exc).__name__
        logger.exception("episode %s failed in phase %s: %s", episode_id, phase, message)
        if events.get_episode_row(episode_id) is not None:
            with get_conn() as conn:
                conn.execute(
                    "UPDATE episodes SET status = 'failed', failed_phase = ?, error = ?, updated_at = ? WHERE id = ?",
                    (phase, message[:1200], now_iso(), episode_id),
                )
            events.emit(episode_id, "error", {"phase": phase, "message": message[:1200]})
            events.emit(episode_id, "done", {"status": "failed"})
        return {"status": "failed", "error": message}


def run_regenerate_job(job: dict[str, Any]) -> dict[str, Any]:
    from server.pipeline.notes import regenerate_note_module

    payload = job.get("payload")
    if isinstance(payload, str):
        payload = loads(payload, {})
    module = str((payload or {}).get("module") or "")
    episode_id = str(job["episode_id"])
    if events.get_episode_row(episode_id) is None:
        return {"status": "skipped"}
    try:
        result = regenerate_note_module(episode_id, module)
        return result
    except NoteJobAbort as exc:
        logger.info("regenerate job %s skipped: %s", job.get("id"), exc)
        return {"status": "skipped"}
    except Exception as exc:  # noqa: BLE001
        logger.exception("regenerate job failed: %s", exc)
        # Ensure the module doesn't stay stuck in 'generating'.
        with get_conn() as conn:
            conn.execute(
                "UPDATE note_modules SET status = 'failed', error = ?, updated_at = ? "
                "WHERE episode_id = ? AND module = ? AND status IN ('generating', 'pending')",
                (str(exc)[:800], now_iso(), episode_id, module),
            )
        if events.get_episode_row(episode_id) is not None:
            events.emit(
                episode_id,
                "note_ready",
                {"module": module, "status": "failed", "error": str(exc)[:800]},
            )
            events.emit(episode_id, "done", {"status": "partial"})
        return {"status": "failed", "error": str(exc)}
