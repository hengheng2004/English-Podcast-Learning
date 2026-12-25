#!/bin/sh
# 回声跟读 · 双击停止后台服务（macOS）
set -u

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
RUN_DIR="$DIR/data/run"
PORT="${PODCAST_STUDY_PORT:-8000}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

say() { printf '%s\n' "$*"; }

stop_pid() {
  pidfile="$1"
  name="$2"
  if [ ! -f "$pidfile" ]; then
    return 0
  fi
  pid=$(cat "$pidfile" 2>/dev/null || true)
  rm -f "$pidfile"
  if [ -z "${pid:-}" ] || ! kill -0 "$pid" 2>/dev/null; then
    return 0
  fi
  say "正在停止 ${name}（PID ${pid}）…"
  kill "$pid" 2>/dev/null || true
  i=0
  while [ "$i" -lt 30 ]; do
    if ! kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
    sleep 0.2
    i=$((i + 1))
  done
  kill -9 "$pid" 2>/dev/null || true
}

say "正在停止回声跟读后台服务…"
stop_pid "$RUN_DIR/mock-llm.pid" "演示 Mock LLM"
stop_pid "$RUN_DIR/worker.pid" "Worker"
stop_pid "$RUN_DIR/api.pid" "API"

# 兜底：如果服务是通过其他方式（如 scripts/run.py）启动的，也一并停掉
if pgrep -f "uvicorn server.app.main:app" >/dev/null 2>&1 || pgrep -f "server.worker" >/dev/null 2>&1; then
  pkill -f "uvicorn server.app.main:app" 2>/dev/null || true
  pkill -f "scripts/run.py" 2>/dev/null || true
  pkill -f "Python -m server.worker" 2>/dev/null || true
  pkill -f "python -m server.worker" 2>/dev/null || true
  pkill -f "scripts/mock_llm_server.py" 2>/dev/null || true
  sleep 0.5
fi

if curl -fsS --max-time 1 "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
  say "⚠️  端口 ${PORT} 上仍有服务响应（可能不是由本脚本启动的）。"
else
  say "✓ 后台服务已停止。"
fi
sleep 1.5
exit 0
