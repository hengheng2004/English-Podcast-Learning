"""FastAPI application entry point. Serves the API under ``/api`` and the built SPA."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from server.api import episodes, excerpts, exports, favorites, media, settings, system
from server.app import config
from server.app.db import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.ensure_dirs()
    init_db()
    yield


app = FastAPI(title="Podcast Study", version="0.1.0", lifespan=lifespan)

app.include_router(episodes.router, prefix="/api", tags=["episodes"])
app.include_router(media.router, prefix="/api", tags=["media"])
app.include_router(settings.router, prefix="/api", tags=["settings"])
app.include_router(exports.router, prefix="/api", tags=["exports"])
app.include_router(system.router, prefix="/api", tags=["system"])
app.include_router(favorites.router, prefix="/api", tags=["favorites"])
app.include_router(excerpts.router, prefix="/api", tags=["excerpts"])


@app.get("/api/health")
def health():
    return {"ok": True, "data_dir": str(config.DATA_DIR), "models_dir": str(config.MODELS_DIR)}


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not Found")
    dist = config.WEB_DIST
    if full_path:
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist.resolve())
        except ValueError:
            candidate = None
        if candidate is not None and candidate.is_file():
            return FileResponse(candidate)
    index = dist / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    raise HTTPException(
        status_code=404,
        detail="前端尚未构建：请在 web/ 目录运行 `pnpm build`，开发时请访问 Vite 开发服务器（默认 http://127.0.0.1:5173）。",
    )
