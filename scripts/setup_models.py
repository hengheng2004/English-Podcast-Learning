#!/usr/bin/env python
"""Download / verify local model weights into ``<project>/models/hf-cache``.

Usage:
    uv run python scripts/setup_models.py                # 轻量默认：0.6B 识别 + 对齐器（约 3.5 GB）
    uv run python scripts/setup_models.py --size 1.7b    # 高精度 1.7B 识别模型 + 对齐器（内存峰值高）
    uv run python scripts/setup_models.py --size 0.6b    # 同上，轻量组合
    uv run python scripts/setup_models.py --check        # 只校验，不联网

脚本可重复执行；huggingface_hub 会断点续传。若访问 Hugging Face 不畅：
    HF_ENDPOINT=https://hf-mirror.com uv run python scripts/setup_models.py --size 1.7b
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HF_HOME = ROOT / "models" / "hf-cache"

# 固定 revision 与权重校验值（与交接包 models/README.md 保持一致）
MODELS: dict[str, dict] = {
    "aligner": {
        "repo": "Qwen/Qwen3-ForcedAligner-0.6B",
        "revision": "c7cbfc2048c462b0d63a45797104fc9db3ad62b7",
        "role": "对齐器（词/字级时间戳，必需）",
        "weights": {
            "model.safetensors": {
                "sha256": "47831d0e82f96b20e9034dba01a075ee06436654719f6a68289e49f1b65ce0e7",
                "size": 1_835_544_544,
            }
        },
    },
    "qwen3-asr-0.6b": {
        "repo": "Qwen/Qwen3-ASR-0.6B",
        "revision": "5eb144179a02acc5e5ba31e748d22b0cf3e303b0",
        "role": "快速识别模型（约 1.9 GB，内存约 1.2 GB）",
        "weights": {
            "model.safetensors": {
                "sha256": "79d6cbd4c98c7bbffe9db2edac07f56cd6637d0d5944b27f6c2b8353840323ea",
                "size": 1_876_091_704,
            }
        },
    },
    "qwen3-asr-1.7b": {
        "repo": "Qwen/Qwen3-ASR-1.7B",
        "revision": "7278e1e70fe206f11671096ffdd38061171dd6e5",
        "role": "默认识别模型（约 4.7 GB，精度更高）",
        "weights": {
            "model-00001-of-00002.safetensors": {
                "sha256": "a4cd1f1a04d90b757dc7f7dd26254e69a013b19e80efe590a83c6a3bde8608d6",
                "size": 4_220_320_824,
            },
            "model-00002-of-00002.safetensors": {
                "sha256": "6e0b9d9e09e2e0238e7ef3cc8a484ab387e91b90f1900bedf88bc92d7929ccfc",
                "size": 478_200_688,
            },
        },
    },
}

REQUIRED_FILES = [
    "config.json",
    "tokenizer_config.json",
    "vocab.json",
    "merges.txt",
    "preprocessor_config.json",
]

SIZES = {
    "0.6b": ["qwen3-asr-0.6b", "aligner"],
    "1.7b": ["qwen3-asr-1.7b", "aligner"],
    "all": ["qwen3-asr-0.6b", "aligner", "qwen3-asr-1.7b"],
}


def human(n: int) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{n} B"


def snapshot_dir(repo: str, revision: str) -> Path:
    return HF_HOME / "hub" / f"models--{repo.replace('/', '--')}" / "snapshots" / revision


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(key: str, check_hash: bool = True) -> tuple[bool, list[str]]:
    spec = MODELS[key]
    snap = snapshot_dir(spec["repo"], spec["revision"])
    problems: list[str] = []
    if not snap.is_dir():
        return False, [f"未下载（缺少 {snap}）"]
    for name in REQUIRED_FILES:
        if not (snap / name).exists():
            problems.append(f"缺少 {name}")
    for name, expected in spec["weights"].items():
        path = snap / name
        if not path.exists():
            problems.append(f"缺少 {name}")
            continue
        actual_size = path.stat().st_size
        if actual_size != expected["size"]:
            problems.append(f"{name} 大小不符：{actual_size} != {expected['size']}")
            continue
        if check_hash:
            digest = sha256_file(path)
            if digest != expected["sha256"]:
                problems.append(f"{name} sha256 不符：{digest}")
    return not problems, problems


def download_hf(key: str) -> None:
    spec = MODELS[key]
    os.environ["HF_HOME"] = str(HF_HOME)
    from huggingface_hub import snapshot_download

    print(f"→ [Hugging Face] 下载 {spec['repo']} @ {spec['revision'][:12]}（{spec['role']}）", flush=True)
    snapshot_download(
        repo_id=spec["repo"],
        revision=spec["revision"],
        allow_patterns=[
            "*.json",
            "*.txt",
            "*.safetensors",
            "*.md",
            "*.model",
            ".gitattributes",
        ],
    )


def _sha256_and_copy(source, dest):
    """Stream source -> dest while computing sha256; source is a file-like iterator."""
    import hashlib

    digest = hashlib.sha256()
    with dest.open("wb") as out:
        for chunk in source:
            if not chunk:
                continue
            digest.update(chunk)
            out.write(chunk)
    return digest.hexdigest()


def download_modelscope(key: str) -> None:
    """Download from ModelScope (fast in mainland China) and lay files out as an HF cache."""
    import httpx

    spec = MODELS[key]
    repo = spec["repo"]
    revision = spec["revision"]
    cache_root = HF_HOME / "hub" / f"models--{repo.replace('/', '--')}"
    snap = cache_root / "snapshots" / revision
    blob_dir = cache_root / "blobs"
    snap.mkdir(parents=True, exist_ok=True)
    blob_dir.mkdir(parents=True, exist_ok=True)

    print(f"→ [ModelScope] 下载 {repo} @ {revision[:12]}（{spec['role']}）", flush=True)
    listing = httpx.get(
        f"https://www.modelscope.cn/api/v1/models/{repo}/repo/files",
        params={"Revision": "master", "Root": ""},
        timeout=30.0,
        follow_redirects=True,
    )
    listing.raise_for_status()
    payload = listing.json()
    files = ((payload.get("Data") or {}).get("Files")) or []
    if not files:
        raise RuntimeError(f"ModelScope 未返回文件列表：{str(payload)[:200]}")

    from urllib.parse import quote

    total_bytes = sum(int(f.get("Size") or 0) for f in files)
    done_bytes = 0
    for entry in files:
        name = str(entry.get("Name") or "")
        size = int(entry.get("Size") or 0)
        if not name:
            continue
        link = snap / name
        link.parent.mkdir(parents=True, exist_ok=True)
        expected = spec["weights"].get(name)
        if link.exists():
            try:
                existing_size = link.stat().st_size
            except OSError:
                existing_size = -1
            if existing_size == (expected["size"] if expected else size):
                done_bytes += size
                print(f"  · 已存在 {name}", flush=True)
                continue
        # Set truncated existing/partial files aside and download a fresh copy.
        part = link.parent / f".{link.name}.part"
        url = f"https://www.modelscope.cn/models/{repo}/resolve/master/{quote(name)}"
        with httpx.stream(
            "GET", url, timeout=httpx.Timeout(30.0, read=120.0), follow_redirects=True
        ) as response:
            response.raise_for_status()
            digest = _sha256_and_copy(response.iter_bytes(1024 * 1024), part)
        actual_size = part.stat().st_size
        if actual_size != size:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"{name} 大小不符：{actual_size} != {size}")
        if expected and digest != expected["sha256"]:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"{name} sha256 不符：{digest} != {expected['sha256']}")
        blob_name = expected["sha256"] if expected else digest
        blob_path = blob_dir / blob_name
        if blob_path.exists():
            part.unlink(missing_ok=True)
        else:
            part.replace(blob_path)
        target = Path("..") / ".." / "blobs" / blob_name
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(target)
        done_bytes += size
        print(f"  ✓ {name}（{human(size)}，累计 {done_bytes / max(total_bytes, 1) * 100:.0f}%）", flush=True)

    refs = cache_root / "refs"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "main").write_text(revision, encoding="utf-8")


def download(key: str, source: str = "auto") -> str:
    """Download with the requested source; returns the source that succeeded."""
    if source == "hf":
        download_hf(key)
        return "hf"
    if source == "modelscope":
        download_modelscope(key)
        return "modelscope"
    try:
        download_modelscope(key)
        return "modelscope"
    except Exception as exc:  # noqa: BLE001 - fall back to Hugging Face
        print(f"  ModelScope 下载失败（{type(exc).__name__}: {exc}），改用 Hugging Face…", flush=True)
    download_hf(key)
    return "hf"


def model_size(key: str) -> int:
    spec = MODELS[key]
    snap = snapshot_dir(spec["repo"], spec["revision"])
    total = 0
    if snap.is_dir():
        for path in snap.iterdir():
            if path.is_file():
                total += path.stat().st_size
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="下载并校验本地语音模型到 models/hf-cache")
    parser.add_argument("--size", choices=sorted(SIZES), default="0.6b", help="要下载的模型组合（默认轻量 0.6b + 对齐器；1.7b / all 为可选）")
    parser.add_argument("--source", choices=["auto", "modelscope", "hf"], default="auto", help="下载源：auto（默认，ModelScope 优先，失败回退 Hugging Face）/ modelscope / hf")
    parser.add_argument("--check", action="store_true", help="只校验已下载的模型，不联网")
    parser.add_argument("--no-hash", action="store_true", help="校验时跳过 sha256（更快）")
    args = parser.parse_args(argv)

    os.environ["HF_HOME"] = str(HF_HOME)
    HF_HOME.mkdir(parents=True, exist_ok=True)

    keys = SIZES[args.size] if not args.check else ["qwen3-asr-0.6b", "aligner", "qwen3-asr-1.7b"]
    failed = False
    for key in keys:
        ok, problems = verify(key, check_hash=False)
        spec = MODELS[key]
        if ok and not args.check:
            print(f"✓ {spec['repo']} 已就绪（{human(model_size(key))}）")
            continue
        if args.check:
            ok, problems = verify(key, check_hash=not args.no_hash)
            status = "✓" if ok else "✗"
            detail = f"{human(model_size(key))}" if ok else "；".join(problems)
            print(f"{status} {spec['repo']}  {detail}")
            failed = failed or not ok
            continue
        if not ok:
            try:
                used = download(key, args.source)
            except Exception as exc:  # noqa: BLE001
                print(f"✗ 下载 {spec['repo']} 失败：{exc}", file=sys.stderr)
                print(
                    "  可重跑本命令续传；也可换源：--source hf（或设置 HF_ENDPOINT=https://hf-mirror.com）",
                    file=sys.stderr,
                )
                failed = True
                continue
            ok, problems = verify(key, check_hash=True)
            if not ok:
                print(f"✗ 校验 {spec['repo']} 失败：" + "；".join(problems), file=sys.stderr)
                failed = True
                continue
            print(f"✓ {spec['repo']} 下载完成并校验通过（{human(model_size(key))}）")

    if not failed and not args.check:
        print("\n模型目录：" + str(HF_HOME))
        print("运行时会自动设置 HF_HOME 指向该目录，可离线使用。")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
