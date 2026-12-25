"""Apple Speech backend (macOS 26+).

Runs the compiled ``shadow-apple-speech`` helper, which uses the new
``SpeechAnalyzer`` / ``SpeechTranscriber`` on-device API and returns the shared
``shadow.transcript.v1`` JSON contract on stdout.  No ffmpeg, no model download:
the system manages locale assets through ``AssetInventory``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ..schema import Transcript

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_HELPER = ROOT / "bin" / "shadow-apple-speech"
BUILD_SCRIPT = ROOT / "scripts" / "build-native.sh"


class AppleBackendError(RuntimeError):
    pass


def helper_path() -> Path:
    override = os.environ.get("SHADOW_APPLE_SPEECH_BIN")
    return Path(override).expanduser() if override else DEFAULT_HELPER


def ensure_helper(quiet: bool = False) -> Path:
    helper = helper_path()
    if helper.exists():
        return helper
    if os.environ.get("SHADOW_APPLE_SPEECH_BIN"):
        raise AppleBackendError(f"SHADOW_APPLE_SPEECH_BIN points to a missing file: {helper}")
    if shutil.which("xcrun") is None:
        raise AppleBackendError(
            "Swift toolchain not found. Install Xcode Command Line Tools, then run "
            f"{BUILD_SCRIPT}"
        )
    if not quiet:
        print("Building native Apple Speech helper (first run only)...", file=sys.stderr)
    proc = subprocess.run(
        ["/bin/sh", str(BUILD_SCRIPT)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not helper.exists():
        detail = (proc.stderr or proc.stdout).strip()[-800:]
        raise AppleBackendError(f"failed to build Apple Speech helper:\n{detail}")
    return helper


def transcribe(
    audio: Path,
    locale: str = "en-US",
    model: str | None = None,
    *,
    auto_install_assets: bool = True,
) -> Transcript:
    audio = Path(audio).expanduser().resolve()
    if not audio.is_file():
        raise AppleBackendError(f"audio file not found: {audio}")
    helper = ensure_helper()
    command = [str(helper), str(audio), "--locale", locale]
    if not auto_install_assets:
        command.append("--no-install")
    if not sys.stderr.isatty():
        # Asset download progress is useful; still fine on a pipe.
        pass
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()[-1200:]
        raise AppleBackendError(f"Apple Speech helper failed (exit {proc.returncode}):\n{detail}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AppleBackendError(f"Apple Speech helper returned invalid JSON: {exc}") from exc
    return Transcript.from_dict(data)
