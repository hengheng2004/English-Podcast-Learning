"""Backend registry.

Each backend is a callable ``(audio_path, locale) -> Transcript``.  The rest of
the pipeline never imports a model library directly; adding a backend only
means registering it here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..schema import Transcript

BackendFn = Callable[[Path, "str | None", "str | None"], Transcript]


def _apple(audio: Path, locale: str | None, model: str | None = None) -> Transcript:
    from .apple import transcribe

    return transcribe(audio, locale or "en-US", model=model)


def _qwen3(audio: Path, locale: str | None, model: str | None = None) -> Transcript:
    from .qwen3 import transcribe

    return transcribe(audio, locale, model=model)


BACKENDS: dict[str, tuple[BackendFn, str]] = {
    "apple": (
        _apple,
        "macOS 26+ Apple Speech (on-device, zero download; pure English or pure Chinese)",
    ),
    "qwen3": (
        _qwen3,
        "Qwen3-ASR + Qwen3-ForcedAligner via MLX (on-device; zh/en/yue + code-switching)",
    ),
}


def get_backend(name: str) -> BackendFn:
    try:
        return BACKENDS[name][0]
    except KeyError:
        known = ", ".join(sorted(BACKENDS))
        raise ValueError(f"unknown backend {name!r}; available: {known}") from None


def available_backends() -> dict[str, str]:
    return {name: description for name, (_, description) in BACKENDS.items()}
