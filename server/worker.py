"""Standalone worker process: claims queued jobs one at a time and runs them.

Usage: ``uv run python -m server.worker`` (production ``scripts/run.py`` starts this
alongside the API process).
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from typing import Any

from server.app import config, jobs
from server.app.db import init_db

logger = logging.getLogger("podcast_study.worker")


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def handle_job(job: dict[str, Any]) -> dict[str, Any]:
    kind = job.get("kind")
    if kind == "process":
        from server.pipeline.ingest import run_process_job

        return run_process_job(job)
    if kind == "regenerate_note":
        from server.pipeline.ingest import run_regenerate_job

        return run_regenerate_job(job)
    raise ValueError(f"unknown job kind: {kind}")


class Worker:
    def __init__(self, poll_interval: float = 0.4):
        self.poll_interval = poll_interval
        self.running = True
        self.current_job: dict[str, Any] | None = None

    def stop(self, *_args: Any) -> None:
        self.running = False
        if self.current_job is not None:
            logger.info("收到停止信号，将在当前任务结束后退出…")
        else:
            logger.info("收到停止信号，正在退出…")

    def run_forever(self) -> None:
        config.ensure_dirs()
        init_db()
        requeued = jobs.requeue_running_jobs()
        if requeued:
            logger.info("requeued %s interrupted job(s)", requeued)
        logger.info("worker started (data dir: %s)", config.DATA_DIR)
        while self.running:
            try:
                job = jobs.claim_next_job()
            except Exception:  # noqa: BLE001 - e.g. database is briefly locked
                logger.exception("failed to claim next job")
                time.sleep(max(self.poll_interval, 1.0))
                continue
            if job is None:
                time.sleep(self.poll_interval)
                continue
            self.current_job = job
            logger.info("job #%s %s for episode %s started", job["id"], job["kind"], job["episode_id"])
            started = time.monotonic()
            try:
                result = handle_job(job)
                status = str((result or {}).get("status") or "done")
                if status == "failed":
                    jobs.finish_job(int(job["id"]), "failed", str((result or {}).get("error") or "failed")[:1000])
                else:
                    jobs.finish_job(int(job["id"]), "done", None)
                logger.info(
                    "job #%s %s finished: status=%s in %.1fs",
                    job["id"],
                    job["kind"],
                    status,
                    time.monotonic() - started,
                )
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                logger.exception("job #%s crashed: %s", job["id"], exc)
                try:
                    jobs.finish_job(int(job["id"]), "failed", f"{type(exc).__name__}: {exc}"[:1000])
                except Exception:  # noqa: BLE001
                    pass
            finally:
                self.current_job = None
        logger.info("worker stopped")


def main() -> int:
    configure_logging()
    worker = Worker()
    signal.signal(signal.SIGINT, worker.stop)
    signal.signal(signal.SIGTERM, worker.stop)
    worker.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
