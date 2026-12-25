#!/usr/bin/env python
"""Start API + Worker together (production-ish single command).

Usage:
    uv run python scripts/run.py                # 127.0.0.1:8000, serves web/dist
    uv run python scripts/run.py --no-worker    # API only (e.g. while debugging worker separately)
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动 Podcast Study（API + Worker）")
    parser.add_argument("--host", default=os.environ.get("PODCAST_STUDY_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PODCAST_STUDY_PORT", "8000")))
    parser.add_argument("--no-worker", action="store_true", help="只启动 API 进程")
    parser.add_argument("--no-reload", action="store_true", help="关闭 API 热重载")
    args = parser.parse_args(argv)

    env = os.environ.copy()
    env["PODCAST_STUDY_HOST"] = args.host
    env["PODCAST_STUDY_PORT"] = str(args.port)
    python = sys.executable

    web_dist = ROOT / "web" / "dist" / "index.html"
    if not web_dist.is_file():
        print("提示：web/dist 尚未构建，API 将只提供 /api。先在 web/ 目录运行 `pnpm build`（或开发模式 `scripts/dev.sh`）。", file=sys.stderr)

    procs: list[subprocess.Popen] = []
    api_cmd = [
        python,
        "-m",
        "uvicorn",
        "server.app.main:app",
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]
    if not args.no_reload:
        api_cmd += ["--reload", "--reload-dir", str(ROOT / "server")]
    api = subprocess.Popen(api_cmd, cwd=str(ROOT), env=env)
    procs.append(api)
    if not args.no_worker:
        worker = subprocess.Popen([python, "-m", "server.worker"], cwd=str(ROOT), env=env)
        procs.append(worker)

    stopping = {"flag": False}

    def shutdown(signum: int, _frame) -> None:
        if stopping["flag"]:
            return
        stopping["flag"] = True
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
        deadline = time.time() + 15
        for proc in procs:
            remaining = max(0.1, deadline - time.time())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                proc.kill()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    print(f"\n  回声跟读 Podcast Study 已启动：http://{args.host}:{args.port}\n  按 Ctrl+C 停止 API 与 Worker\n", flush=True)
    try:
        # Exit when either process dies unexpectedly.
        while True:
            for proc in procs:
                code = proc.poll()
                if code is not None:
                    if not stopping["flag"]:
                        print(f"子进程退出（code={code}），正在停止其余进程…", file=sys.stderr)
                        shutdown(signal.SIGTERM, None)
                    return code or 0
            time.sleep(0.4)
    except KeyboardInterrupt:
        shutdown(signal.SIGINT, None)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
