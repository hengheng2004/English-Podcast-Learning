"""Command line entry point for the shadowing toolkit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .backends import available_backends, get_backend
from .cues import CueOptions, build_cues, cues_document
from .exporters import to_markdown, to_srt, to_vtt
from .schema import load_transcript, save_transcript


def _add_cue_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--max-units", type=float, default=16.0, help="cue size ceiling; Latin word = 1, CJK char = 0.5 (default 16)")
    parser.add_argument("--max-duration-ms", type=int, default=9000, help="maximum cue duration in ms (default 9000)")
    parser.add_argument("--pause-ms", type=int, default=600, help="pause gap that forces a new cue (default 600)")
    parser.add_argument("--clause-break-min-units", type=float, default=8.0, help="break at commas once a cue has at least this many units (default 8)")


def _cue_options(args: argparse.Namespace) -> CueOptions:
    return CueOptions(
        max_units=args.max_units,
        max_duration_ms=args.max_duration_ms,
        pause_ms=args.pause_ms,
        clause_break_min_units=args.clause_break_min_units,
    )


def _write_study_outputs(transcript, cues, out_dir: Path, options: CueOptions) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "cues": out_dir / "cues.json",
        "srt": out_dir / "shadow.srt",
        "vtt": out_dir / "shadow.vtt",
        "md": out_dir / "shadow.md",
    }
    document = cues_document(cues, transcript, options)
    paths["cues"].write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths["srt"].write_text(to_srt(cues), encoding="utf-8")
    paths["vtt"].write_text(to_vtt(cues), encoding="utf-8")
    stem = Path(transcript.audio_path).stem if transcript.audio_path else "shadow"
    paths["md"].write_text(to_markdown(cues, title=f"Shadowing cues — {stem}"), encoding="utf-8")
    return paths


def _print_summary(transcript, out_path: Path | None = None) -> None:
    duration_s = (transcript.duration_ms or 0) / 1000.0
    print(
        f"backend={transcript.backend} model={transcript.model} locale={transcript.locale} "
        f"segments={len(transcript.segments)} words={transcript.word_count()} "
        f"duration={duration_s:.1f}s"
    )
    if out_path is not None:
        print(f"transcript -> {out_path}")


def cmd_backends(args: argparse.Namespace) -> int:
    for name, description in available_backends().items():
        print(f"{name:8s} {description}")
    return 0


def cmd_transcribe(args: argparse.Namespace) -> int:
    audio = Path(args.audio).expanduser()
    backend = get_backend(args.backend)
    transcript = backend(audio.resolve(), args.locale, args.model)
    out = Path(args.out).expanduser() if args.out else Path(f"{audio.stem}.transcript.json")
    save_transcript(transcript, out)
    _print_summary(transcript, out)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    transcript = load_transcript(args.transcript)
    options = _cue_options(args)
    cues = build_cues(transcript, options)
    out_dir = Path(args.out_dir).expanduser()
    paths = _write_study_outputs(transcript, cues, out_dir, options)
    print(f"cues={len(cues)}")
    for key in ("cues", "srt", "vtt", "md"):
        print(f"{key:5s} -> {paths[key]}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    audio = Path(args.audio).expanduser()
    backend = get_backend(args.backend)
    transcript = backend(audio.resolve(), args.locale, args.model)
    out_dir = Path(args.out_dir).expanduser() if args.out_dir else audio.with_name(f"{audio.stem}.shadow")
    out_dir.mkdir(parents=True, exist_ok=True)
    transcript_path = out_dir / "transcript.json"
    save_transcript(transcript, transcript_path)
    options = _cue_options(args)
    cues = build_cues(transcript, options)
    paths = _write_study_outputs(transcript, cues, out_dir, options)
    _print_summary(transcript, transcript_path)
    print(f"cues={len(cues)}")
    for key in ("cues", "srt", "vtt", "md"):
        print(f"{key:5s} -> {paths[key]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shadow",
        description="Podcast shadowing toolkit: timestamped transcription -> shadowing cues -> SRT/VTT/Markdown.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("backends", help="list available transcription backends")
    p.set_defaults(func=cmd_backends)

    p = sub.add_parser("transcribe", help="transcribe an audio file to the shared transcript JSON")
    p.add_argument("audio", help="audio file (mp3, m4a, wav, aiff, mp4, ...)")
    p.add_argument("--backend", default="apple", help="backend name (default: apple)")
    p.add_argument("--locale", default=None, help="locale hint, e.g. en-US, en-GB, zh-CN (default: backend-specific)")
    p.add_argument("--model", default=None, help="backend-specific model id (qwen3: Hugging Face repo id)")
    p.add_argument("-o", "--out", default=None, help="transcript JSON path (default: <audio>.transcript.json)")
    p.set_defaults(func=cmd_transcribe)

    p = sub.add_parser("build", help="build shadowing cues and subtitles from a transcript JSON")
    p.add_argument("transcript", help="transcript JSON following shadow.transcript.v1")
    p.add_argument("--out-dir", default="shadow-out", help="output directory (default: shadow-out)")
    _add_cue_options(p)
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("run", help="transcribe + build cues in one step")
    p.add_argument("audio", help="audio file")
    p.add_argument("--backend", default="apple", help="backend name (default: apple)")
    p.add_argument("--locale", default=None, help="locale hint, e.g. en-US, en-GB, zh-CN")
    p.add_argument("--model", default=None, help="backend-specific model id (qwen3: Hugging Face repo id)")
    p.add_argument("--out-dir", default=None, help="output directory (default: <audio>.shadow/)")
    _add_cue_options(p)
    p.set_defaults(func=cmd_run)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"shadow: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
