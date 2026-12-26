#!/usr/bin/env python3
"""Spawn a long-running service in its own session so it survives terminal close / process-group signals.

Usage: spawn_detached.py <log_file> <command> [args...]
Prints the child PID on stdout and exits immediately.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("usage: spawn_detached.py <log_file> <command> [args...]", file=sys.stderr)
        return 2
    log_path = Path(argv[1])
    log_path.parent.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[1]
    banner = f"\n===== {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} spawn: {' '.join(argv[2:])} =====\n"
    with log_path.open("ab") as log:
        log.write(banner.encode("utf-8"))
        log.flush()
        with open(os.devnull, "rb") as devnull:
            proc = subprocess.Popen(
                argv[2:],
                cwd=str(root),
                stdin=devnull,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
    print(proc.pid, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
