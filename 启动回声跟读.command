#!/bin/sh
# 回声跟读 · 双击启动脚本（macOS）
# 用法：在访达中双击本文件；也可拖到程序坞。
# 首次启动会自动补齐依赖并构建前端；之后只负责启动服务并打开浏览器。
set -u

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$DIR" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

PORT="${PODCAST_STUDY_PORT:-8000}"
BASE="http://127.0.0.1:${PORT}"
LOG_DIR="$DIR/data/logs"
RUN_DIR="$DIR/data/run"
mkdir -p "$LOG_DIR" "$RUN_DIR"

say() { printf '%s\n' "$*"; }
healthy() { curl -fsS --max-time 2 "$BASE/api/health" >/dev/null 2>&1; }
mock_healthy() { curl -fsS --max-time 2 "http://127.0.0.1:18081/" >/dev/null 2>&1; }

say "╭──────────────────────────────────────────────╮"
say "│  回声跟读 · Podcast Study                    │"
say "╰──────────────────────────────────────────────╯"
say ""

# 1) 首次运行：补齐依赖与前端产物 -------------------------------------------
if [ ! -x ".venv/bin/python" ]; then
  say "首次启动：正在安装 Python 依赖（uv sync）…"
  if ! uv sync; then
    say "✗ Python 依赖安装失败。请确认已安装 uv 并且能联网后重试。"
    exit 1
  fi
fi

if [ ! -f "web/dist/index.html" ]; then
  say "首次启动：正在构建前端（pnpm install && pnpm build）…"
  if ! (cd web && pnpm install && pnpm build); then
    say "✗ 前端构建失败。请确认已安装 Node.js / pnpm 后重试。"
    exit 1
  fi
fi

# 2) 启动后台服务（已运行则跳过） -------------------------------------------
if healthy; then
  say "✓ 服务已经在运行：$BASE"
else
  # 清理上次异常退出可能遗留的旧进程
  for pair in "worker.pid:Worker" "api.pid:API"; do
    pidfile="$RUN_DIR/${pair%%:*}"
    if [ -f "$pidfile" ]; then
      oldpid=$(cat "$pidfile" 2>/dev/null || true)
      if [ -n "${oldpid:-}" ] && kill -0 "$oldpid" 2>/dev/null; then
        kill "$oldpid" 2>/dev/null || true
        sleep 0.3
        kill -9 "$oldpid" 2>/dev/null || true
      fi
      rm -f "$pidfile"
    fi
  done

  say "正在启动后台服务（API + Worker）…"

  # Start each service in its own session (start_new_session) so it keeps running
  # after the terminal closes or the launching process group receives signals.
  PY="$DIR/.venv/bin/python"
  SPAWN="$DIR/scripts/spawn_detached.py"
  pid=$("$PY" "$SPAWN" "$LOG_DIR/api.log" "$PY" -m uvicorn server.app.main:app --host 127.0.0.1 --port "$PORT") || {
    say "✗ API 启动失败，查看 $LOG_DIR/api.log"
    exit 1
  }
  echo "$pid" > "$RUN_DIR/api.pid"

  pid=$("$PY" "$SPAWN" "$LOG_DIR/worker.log" "$PY" -m server.worker) || {
    say "✗ Worker 启动失败，查看 $LOG_DIR/worker.log"
    exit 1
  }
  echo "$pid" > "$RUN_DIR/worker.pid"

  # 演示用 Mock LLM：没有真实 API Key 时用来体验 7 模块笔记；配好真实 LLM 后不依赖它
  if ! mock_healthy; then
    pid=$("$PY" "$SPAWN" "$LOG_DIR/mock-llm.log" "$PY" "$DIR/scripts/mock_llm_server.py" --port 18081) || pid=""
    if [ -n "$pid" ]; then echo "$pid" > "$RUN_DIR/mock-llm.pid"; fi
  fi

  ok=0
  i=0
  while [ "$i" -lt 80 ]; do
    if healthy; then
      ok=1
      break
    fi
    sleep 0.25
    i=$((i + 1))
  done

  if [ "$ok" != "1" ]; then
    say "✗ 服务启动超时。最近日志（$LOG_DIR/api.log）："
    tail -n 15 "$LOG_DIR/api.log" 2>/dev/null || true
    say ""
    say "可以查看 $LOG_DIR 下的完整日志，或双击「停止回声跟读.command」后再试。"
    exit 1
  fi

  say "✓ 后台服务已启动（API + Worker + 演示 Mock LLM）"
fi

# 3) 打开浏览器 -----------------------------------------------------------------
if [ "${PODCAST_STUDY_NO_OPEN:-0}" = "1" ]; then
  say "（测试模式未打开浏览器）$BASE"
else
  open "$BASE" >/dev/null 2>&1 || true
  say "✓ 已在浏览器打开：$BASE"
fi

say ""
say "· 后台服务会继续运行，可以关闭这个终端窗口"
say "· 下次使用再次双击本脚本即可（已运行时只打开页面）"
say "· 需要停止服务时，双击「停止回声跟读.command」"
say "· 日志目录：$LOG_DIR"
sleep 2
exit 0
