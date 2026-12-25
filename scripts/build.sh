#!/bin/sh
# Build the production frontend (web/dist) and the optional native Apple Speech helper.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

echo "→ 构建前端 web/dist"
(cd web && pnpm install --frozen-lockfile && pnpm build)

if [ "${1:-}" = "--with-native" ] || [ "${WITH_NATIVE:-0}" = "1" ]; then
  echo "→ 编译 Apple Speech helper（仅 macOS 26+，需要 Xcode 命令行工具）"
  ./scripts/build-native.sh || echo "跳过 Apple Speech helper（编译失败，不影响 Qwen3 后端）" >&2
fi

echo "完成。运行：uv run python scripts/run.py"
