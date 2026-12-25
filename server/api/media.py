"""Audio (HTTP Range) and cover endpoints."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from server.app import config, events

router = APIRouter()

_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)$")
_CHUNK = 64 * 1024


def _audio_path(episode_id: str) -> Path:
    return config.LIBRARY_DIR / episode_id / "audio.m4a"


def _iter_range(path: Path, start: int, length: int) -> Iterator[bytes]:
    remaining = length
    with path.open("rb") as handle:
        handle.seek(start)
        while remaining > 0:
            data = handle.read(min(_CHUNK, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


@router.get("/episodes/{episode_id}/audio")
def get_audio(episode_id: str, request: Request):
    if events.get_episode_row(episode_id) is None:
        raise HTTPException(status_code=404, detail="剧集不存在")
    path = _audio_path(episode_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="音频尚未就绪")
    size = path.stat().st_size
    if size == 0:
        raise HTTPException(status_code=404, detail="音频文件为空")

    range_header = request.headers.get("range") or request.headers.get("Range")
    common_headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache"}
    if not range_header:
        return StreamingResponse(
            _iter_range(path, 0, size),
            media_type="audio/mp4",
            headers={
                **common_headers,
                "Content-Length": str(size),
                "Content-Disposition": 'inline; filename="audio.m4a"',
            },
        )

    match = _RANGE_RE.match(range_header.strip())
    if not match or (not match.group(1) and not match.group(2)):
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{size}", **common_headers},
        )
    raw_start, raw_end = match.group(1), match.group(2)
    if raw_start == "":
        # Suffix range: last N bytes
        suffix = int(raw_end)
        if suffix <= 0:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        start = max(0, size - suffix)
        end = size - 1
    else:
        start = int(raw_start)
        end = int(raw_end) if raw_end else size - 1
        if start >= size:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}", **common_headers})
        end = min(end, size - 1)
    if end < start:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}", **common_headers})
    length = end - start + 1
    return StreamingResponse(
        _iter_range(path, start, length),
        status_code=206,
        media_type="audio/mp4",
        headers={
            **common_headers,
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Content-Length": str(length),
            "Content-Disposition": 'inline; filename="audio.m4a"',
        },
    )


@router.get("/episodes/{episode_id}/cover")
def get_cover(episode_id: str):
    if events.get_episode_row(episode_id) is None:
        raise HTTPException(status_code=404, detail="剧集不存在")
    path = config.LIBRARY_DIR / episode_id / "cover.jpg"
    if not path.is_file() or path.stat().st_size == 0:
        raise HTTPException(status_code=404, detail="没有封面")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})
