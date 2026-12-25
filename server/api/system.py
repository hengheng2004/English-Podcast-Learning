"""System info: model download status, backend readiness, storage usage."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from server.app import config
from server.app.constants import BACKENDS

router = APIRouter()

MODEL_SPECS: list[dict[str, Any]] = [
    {
        "key": "qwen3-asr-0.6b",
        "repo": "Qwen/Qwen3-ASR-0.6B",
        "revision": "5eb144179a02acc5e5ba31e748d22b0cf3e303b0",
        "role": "默认轻量识别模型（约 1.9 GB，内存约 1.2 GB）",
        "setup_size": "0.6b",
        "weights": {"model.safetensors": 1_876_091_704},
    },
    {
        "key": "aligner",
        "repo": "Qwen/Qwen3-ForcedAligner-0.6B",
        "revision": "c7cbfc2048c462b0d63a45797104fc9db3ad62b7",
        "role": "词/字级时间戳对齐器（必需）",
        "setup_size": None,
        "weights": {"model.safetensors": 1_835_544_544},
    },
    {
        "key": "qwen3-asr-1.7b",
        "repo": "Qwen/Qwen3-ASR-1.7B",
        "revision": "7278e1e70fe206f11671096ffdd38061171dd6e5",
        "role": "高精度识别模型（约 4.7 GB，加载内存峰值高，16 GB 机器慎用）",
        "setup_size": "1.7b",
        "weights": {
            "model-00001-of-00002.safetensors": 4_220_320_824,
            "model-00002-of-00002.safetensors": 478_200_688,
        },
    },
]


def _snapshot_dir(repo: str, revision: str) -> Path:
    return config.MODELS_DIR / "hub" / f"models--{repo.replace('/', '--')}" / "snapshots" / revision


def _model_state(spec: dict[str, Any]) -> dict[str, Any]:
    snap = _snapshot_dir(spec["repo"], spec["revision"])
    weights_ok = True
    missing: list[str] = []
    for name, expected_size in spec["weights"].items():
        path = snap / name
        try:
            size = path.stat().st_size if path.exists() else -1
        except OSError:
            size = -1
        if size != expected_size:
            weights_ok = False
            missing.append(name)
    downloaded = snap.is_dir() and weights_ok and (snap / "config.json").exists()
    size_bytes = 0
    if snap.is_dir():
        try:
            for entry in snap.iterdir():
                if entry.is_file():
                    size_bytes += entry.stat().st_size
        except OSError:
            size_bytes = 0
    return {
        "key": spec["key"],
        "repo": spec["repo"],
        "revision": spec["revision"],
        "role": spec["role"],
        "downloaded": downloaded,
        "missing": missing,
        "size_bytes": size_bytes,
        "path": str(snap),
        "setup_size": spec.get("setup_size"),
    }


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    try:
        proc = subprocess.run(["du", "-sk", str(path)], capture_output=True, text=True, timeout=30)
        if proc.returncode == 0 and proc.stdout.strip():
            return int(proc.stdout.split()[0]) * 1024
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).lstat().st_size
            except OSError:
                pass
    return total


@router.get("/system/models")
def get_models():
    states = {spec["key"]: _model_state(spec) for spec in MODEL_SPECS}
    apple_helper = (config.BIN_DIR / "shadow-apple-speech").is_file()
    backends = []
    for backend_id, spec in BACKENDS.items():
        engine = spec.get("engine")
        if engine == "qwen3":
            model_key = "qwen3-asr-1.7b" if "1.7B" in (spec.get("model") or "") else "qwen3-asr-0.6b"
            ready = states[model_key]["downloaded"] and states["aligner"]["downloaded"]
            reason = "" if ready else "模型权重未下载完整，请运行 setup_models.py"
        else:
            ready = apple_helper or bool(shutil.which("xcrun"))
            reason = "" if ready else "需要 macOS 26+ 与 Xcode Command Line Tools（用于编译原生 helper）"
        backends.append(
            {
                "id": backend_id,
                "label": spec["label"],
                "description": spec["description"],
                "engine": engine,
                "model": spec.get("model"),
                "ready": ready,
                "reason": reason,
                "selectable": ready,
            }
        )
    return {
        "models": list(states.values()),
        "backends": backends,
        "models_dir": str(config.MODELS_DIR),
        "offline": os.environ.get("HF_HUB_OFFLINE", "") not in ("", "0", "false", "False"),
        "apple_helper_built": apple_helper,
        "setup_commands": {
            "1.7b": "uv run python scripts/setup_models.py --size 1.7b",
            "0.6b": "uv run python scripts/setup_models.py --size 0.6b",
            "check": "uv run python scripts/setup_models.py --check",
        },
    }


@router.get("/system/storage")
def get_storage():
    data_bytes = _dir_size_bytes(config.DATA_DIR)
    library_bytes = _dir_size_bytes(config.LIBRARY_DIR)
    models_bytes = _dir_size_bytes(config.MODELS_DIR)
    usage = shutil.disk_usage(config.DATA_DIR)
    from server.app.db import get_conn

    with get_conn() as conn:
        episodes = conn.execute("SELECT COUNT(*) AS n FROM episodes").fetchone()["n"]
    return {
        "data_dir": str(config.DATA_DIR),
        "data_bytes": data_bytes,
        "library_bytes": library_bytes,
        "models_dir": str(config.MODELS_DIR),
        "models_bytes": models_bytes,
        "disk_free_bytes": usage.free,
        "disk_total_bytes": usage.total,
        "episode_count": episodes,
    }
