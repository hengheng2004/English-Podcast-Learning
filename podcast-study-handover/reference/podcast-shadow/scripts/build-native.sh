#!/bin/sh
# Build the native Apple Speech helper. Requires Xcode Command Line Tools.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
OUT="${1:-$ROOT/bin/shadow-apple-speech}"
mkdir -p "$(dirname "$OUT")"

xcrun swiftc -O -parse-as-library \
  "$ROOT/native/apple_speech.swift" \
  -o "$OUT"

echo "built $OUT" >&2
