#!/bin/sh
# Development mode: API (reload) + Worker + Vite dev server. Ctrl+C stops all.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

if [ ! -d .venv ]; then
  echo "未找到 .venv，请先运行: uv sync" >&2
  exit 1
fi
if [ ! -d web/node_modules ]; then
  echo "未找到 web/node_modules，请先运行: (cd web && pnpm install)" >&2
  exit 1
fi

PY="$ROOT/.venv/bin/python"
cleanup() {
  trap - INT TERM EXIT
  kill 0 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "API     → http://127.0.0.1:8000"
echo "Web dev → http://127.0.0.1:5173"
"$PY" -m uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir server &
"$PY" -m server.worker &
(cd web && pnpm dev) &
wait
