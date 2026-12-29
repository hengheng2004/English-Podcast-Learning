"""Export endpoints: SRT / WebVTT / Markdown / ZIP."""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from server.app import config, events
from server.app.constants import MODULES, MODULE_TITLES
from server.app.db import loads
from server.transcription.cues import Cue, join_tokens
from server.transcription.exporters import clock, to_srt, to_vtt
from server.transcription.schema import Word

router = APIRouter()


def _load_library(episode_id: str) -> tuple[dict[str, Any], dict[str, Any], Path]:
    episode = events.get_episode_row(episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="剧集不存在")
    lib = config.LIBRARY_DIR / episode_id
    cues_path = lib / "cues.json"
    if not cues_path.is_file():
        raise HTTPException(status_code=404, detail="转写尚未完成，无法导出")
    cues_doc = loads(cues_path.read_text(encoding="utf-8"), {}) or {}
    return episode, cues_doc, lib


def _load_modules(episode_id: str) -> dict[str, dict[str, Any]]:
    with get_conn_rows(episode_id) as rows:
        return {
            row["module"]: {
                "status": row["status"],
                "content": loads(row["content"], None),
                "model": row["model"],
            }
            for row in rows
        }


def get_conn_rows(episode_id: str):
    from server.app.db import get_conn

    class _Rows:
        def __enter__(self):
            self._ctx = get_conn()
            conn = self._ctx.__enter__()
            return conn.execute(
                "SELECT module, status, content, model FROM note_modules WHERE episode_id = ?",
                (episode_id,),
            ).fetchall()

        def __exit__(self, *exc):
            return self._ctx.__exit__(*exc)

    return _Rows()


def _cue_objects(cues_doc: dict[str, Any]) -> list[Cue]:
    out: list[Cue] = []
    for position, item in enumerate(cues_doc.get("cues") or [], start=1):
        words = [Word.from_dict(w) for w in item.get("words") or [] if isinstance(w, dict)]
        out.append(
            Cue(
                index=int(item.get("index") or position),
                start_ms=int(item.get("start_ms") or 0),
                end_ms=int(item.get("end_ms") or 0),
                text=str(item.get("text") or ""),
                words=words,
            )
        )
    return out


def _stamp(ms: int) -> str:
    return f"[{clock(ms)}]"


def _quote_block(item: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    quote = str(item.get("quote") or "").strip()
    if quote:
        start = item.get("start_ms")
        stamp = _stamp(int(start)) if isinstance(start, (int, float)) else ""
        lines.append(f"> {quote} — {stamp}" if stamp else f"> {quote}")
        lines.append("")
    return lines


def _render_item(module: str, index: int, item: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    if module == "vocabulary":
        lines.append(
            f"### {index}. {item.get('word', '')} {item.get('phonetic', '')} *{item.get('pos', '')}* — {item.get('meaning_zh', '')}"
        )
        lines.append("")
        if item.get("meaning_en"):
            lines.append(f"- EN: {item['meaning_en']}")
        if item.get("exam_tag"):
            lines.append(f"- 标签: {item['exam_tag']}")
        if item.get("usage_note"):
            lines.append(f"- 用法: {item['usage_note']}")
        lines.append("")
        lines.extend(_quote_block(item))
    elif module == "phrases":
        lines.append(f"### {index}. {item.get('phrase', '')} — {item.get('meaning_zh', '')}")
        lines.append("")
        if item.get("meaning_en"):
            lines.append(f"- EN: {item['meaning_en']}")
        if item.get("usage_note"):
            lines.append(f"- 用法: {item['usage_note']}")
        lines.append("")
        lines.extend(_quote_block(item))
    elif module == "expressions":
        lines.append(f"### {index}. {item.get('expression', '')} — {item.get('meaning_zh', '')}")
        lines.append("")
        if item.get("literal"):
            lines.append(f"- 字面: {item['literal']}")
        if item.get("meaning_en"):
            lines.append(f"- EN: {item['meaning_en']}")
        if item.get("why_natural"):
            lines.append(f"- 为什么地道: {item['why_natural']}")
        if item.get("register"):
            lines.append(f"- 语域: {item['register']}")
        if item.get("reuse_tip"):
            lines.append(f"- 复用: {item['reuse_tip']}")
        lines.append("")
        lines.extend(_quote_block(item))
    elif module == "hard_sentences":
        lines.append(f"### {index}. 长难句")
        lines.append("")
        lines.extend(_quote_block(item))
        if item.get("translation_zh"):
            lines.append(f"**翻译**：{item['translation_zh']}")
            lines.append("")
        structure = item.get("structure") or {}
        if structure.get("main_clause"):
            lines.append(f"- 主干：{structure['main_clause']}")
        for clause in structure.get("clauses") or []:
            lines.append(f"- 从句/非谓语：{clause}")
        for modifier in structure.get("modifiers") or []:
            lines.append(f"- 修饰：{modifier}")
        if item.get("breakdown_zh"):
            lines.append(f"- 拆解：{item['breakdown_zh']}")
        if item.get("pattern_to_reuse"):
            lines.append(f"- 可复用句型：`{item['pattern_to_reuse']}`")
        lines.append("")
    elif module == "culture":
        grounding = "原文提及" if item.get("grounding") == "in_transcript" else "外部常识"
        lines.append(f"### {index}. {item.get('title', '')}（{grounding}）")
        lines.append("")
        lines.extend(_quote_block(item))
        if item.get("background_zh"):
            lines.append(item["background_zh"])
            lines.append("")
        if item.get("background_en"):
            lines.append(f"*{item['background_en']}*")
            lines.append("")
        if item.get("why_it_matters_zh"):
            lines.append(f"- 为什么重要：{item['why_it_matters_zh']}")
        if item.get("related_terms"):
            lines.append(f"- 相关词：{', '.join(item['related_terms'])}")
        lines.append("")
    elif module == "practice":
        kind = {
            "ielts_part1": "IELTS Part 1",
            "ielts_part2": "IELTS Part 2",
            "ielts_part3": "IELTS Part 3",
            "retell": "复述",
        }.get(str(item.get("kind")), str(item.get("kind") or ""))
        lines.append(f"### {index}. [{kind}] {item.get('question_en', '')}")
        lines.append("")
        if item.get("question_zh"):
            lines.append(f"{item['question_zh']}")
            lines.append("")
        if item.get("target_expressions"):
            lines.append(f"- 目标表达：{', '.join(item['target_expressions'])}")
        if item.get("tips_zh"):
            lines.append(f"- 思路：{item['tips_zh']}")
        lines.append("")
        if item.get("sample_answer_en"):
            lines.append("**参考回答**：")
            lines.append("")
            lines.append(f"> {item['sample_answer_en']}")
            lines.append("")
    return lines


def build_markdown(
    episode: dict[str, Any],
    cues_doc: dict[str, Any],
    modules: dict[str, dict[str, Any]],
    excerpts: list[dict[str, Any]] | None = None,
) -> str:
    duration = int(episode.get("duration_ms") or 0)
    lines: list[str] = [f"# {episode.get('title') or '播客学习笔记'}", ""]
    meta = [f"时长 {clock(duration)}", f"导出时间 {events.now_iso()[:10]}"]
    if episode.get("backend"):
        meta.append(f"转写 {episode['backend']}")
    meta.append(f"{cues_doc.get('cue_count', 0)} 个跟读句")
    lines.append("> " + " · ".join(meta))
    lines.append("")

    overview = (modules.get("overview") or {}).get("content")
    if isinstance(overview, dict):
        lines.append(f"## {MODULE_TITLES['overview']}")
        lines.append("")
        if overview.get("summary_zh"):
            lines.append(overview["summary_zh"])
            lines.append("")
        if overview.get("summary_en"):
            lines.append(f"*{overview['summary_en']}*")
            lines.append("")
        if overview.get("tags"):
            lines.append("**标签**：" + " ".join(f"`{t}`" for t in overview["tags"]))
            lines.append("")
        difficulty = overview.get("difficulty") or {}
        if difficulty:
            lines.append(
                f"**难度估计（AI 估计，仅供参考）**：CEFR {difficulty.get('cefr', '')} · "
                f"雅思 {difficulty.get('ielts_band', '')} · 托福 {difficulty.get('toefl', '')}"
            )
            lines.append("")
            if difficulty.get("rationale_zh"):
                lines.append(difficulty["rationale_zh"])
                lines.append("")
        sections = overview.get("sections") or []
        if sections:
            lines.append("### 章节")
            lines.append("")
            for i, section in enumerate(sections, start=1):
                start = int(section.get("start_ms") or 0)
                lines.append(
                    f"{i}. {_stamp(start)} **{section.get('title_zh', '')}** / {section.get('title_en', '')} "
                    f"({section.get('cue_id_start', '')}–{section.get('cue_id_end', '')})"
                )
            lines.append("")

    for module in MODULES:
        if module == "overview":
            continue
        entry = modules.get(module) or {}
        content = entry.get("content")
        title = MODULE_TITLES[module]
        if not isinstance(content, dict):
            continue
        items = content.get("items") or []
        lines.append(f"## {title}")
        lines.append("")
        if not items:
            lines.append("_本期没有合适的内容。_")
            lines.append("")
            continue
        for i, item in enumerate(items, start=1):
            lines.extend(_render_item(module, i, item))
        lines.append("")

    if excerpts:
        lines.append("## 个人摘抄")
        lines.append("")
        for i, excerpt in enumerate(excerpts, start=1):
            lines.append(f"### {i}. 摘抄")
            lines.append("")
            original = str(excerpt.get("original_text") or "").strip()
            start = excerpt.get("start_ms")
            if excerpt.get("anchor_verified") and isinstance(start, (int, float)):
                lines.append(f"> {original} — {_stamp(int(start))}")
            else:
                lines.append(f"> {original}")
            lines.append("")
            translation = str(excerpt.get("translation") or "").strip()
            if translation:
                lines.append(f"**译文**：{translation}")
                lines.append("")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


_TRANSCRIPT_SENTENCE_END = set(".!?…。！？")
_TRANSCRIPT_CLOSERS = "\"'”’」』）》】)]}"


def _ends_sentence_for_transcript(text: str) -> bool:
    stripped = text.strip().rstrip(_TRANSCRIPT_CLOSERS).rstrip()
    return bool(stripped) and stripped[-1] in _TRANSCRIPT_SENTENCE_END


def build_transcript_sentences(cues_doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Merge fragmented cues back into complete sentences (for 原稿 downloads).

    A sentence ends at sentence punctuation (with optional closing quotes) or,
    as a safety cap, when a run reaches 600 chars / 30 s without punctuation —
    e.g. a missing full stop never turns into one enormous line.
    """
    cues = cues_doc.get("cues") or []
    sentences: list[dict[str, Any]] = []
    parts: list[str] = []
    start_ms: int | None = None
    end_ms: int | None = None

    def flush() -> None:
        nonlocal parts, start_ms, end_ms
        if not parts:
            return
        text = join_tokens(parts).strip()
        if text:
            sentences.append({"start_ms": int(start_ms or 0), "end_ms": int(end_ms or 0), "text": text})
        parts = []
        start_ms = None
        end_ms = None

    for cue in cues:
        text = str(cue.get("text") or "").strip()
        if not text:
            continue
        if not parts:
            start_ms = int(cue.get("start_ms") or 0)
        parts.append(text)
        end_ms = int(cue.get("end_ms") or 0)
        duration = (end_ms - (start_ms or 0)) if start_ms is not None else 0
        if (
            _ends_sentence_for_transcript(text)
            or len(" ".join(parts)) >= 600
            or duration >= 30_000
        ):
            flush()
    flush()
    return sentences


def _transcript_title(episode: dict[str, Any]) -> str:
    return str(episode.get("title") or "播客原稿").strip() or "播客原稿"


def _transcript_meta(episode: dict[str, Any], sentence_count: int) -> str:
    duration_ms = int(episode.get("duration_ms") or 0)
    model = episode.get("asr_model") or episode.get("backend") or ""
    meta: list[str] = []
    if duration_ms > 0:
        meta.append(f"时长 {clock(duration_ms)}")
    meta.append(f"{sentence_count} 句")
    if model:
        meta.append(f"转写 {model}")
    meta.append(f"导出 {events.now_iso()[:10]}")
    return " · ".join(meta)


def build_transcript_text(
    episode: dict[str, Any],
    cues_doc: dict[str, Any],
    *,
    timestamps: bool = True,
) -> str:
    """Readable 原稿 (TXT manuscript), optionally prefixed with [mm:ss] per sentence."""
    sentences = build_transcript_sentences(cues_doc)
    lines = [
        (f"[{clock(sentence['start_ms'])}] " if timestamps else "") + sentence["text"]
        for sentence in sentences
    ]
    header = [_transcript_title(episode), "", _transcript_meta(episode, len(sentences)), ""]
    return "\n".join(header + lines).rstrip() + "\n"


def build_transcript_markdown(episode: dict[str, Any], cues_doc: dict[str, Any]) -> str:
    """Readable 原稿 as Markdown: heading, meta blockquote, one timestamped bullet per sentence."""
    sentences = build_transcript_sentences(cues_doc)
    lines = [
        f"# {_transcript_title(episode)}",
        "",
        f"> {_transcript_meta(episode, len(sentences))}",
        "",
    ]
    if sentences:
        for sentence in sentences:
            lines.append(f"- [{clock(sentence['start_ms'])}] {sentence['text']}")
    else:
        lines.append("_（暂无转写内容）_")
    return "\n".join(lines).rstrip() + "\n"


def _safe_filename(title: str, fallback: str = "podcast-study") -> str:
    name = re.sub(r"[\\/:*?\"<>|\r\n\t]+", " ", title or "").strip()
    name = re.sub(r"\s+", " ", name)[:80].strip(" .")
    return name or fallback


def _attachment_headers(filename: str) -> dict[str, str]:
    suffix = Path(filename).suffix or ""
    stem = filename[: -len(suffix)] if suffix and filename.endswith(suffix) else filename
    ascii_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("_-.")
    ascii_stem = re.sub(r"[_-]{2,}", "_", ascii_stem).strip("_-.")
    # Mostly non-ASCII titles (e.g. Chinese) get a generic ASCII fallback; modern
    # browsers use filename* with the full UTF-8 title.
    if len(ascii_stem) < 3 or len(ascii_stem) < 0.5 * len(stem.strip()):
        ascii_stem = "podcast-study"
    ascii_fallback = f"{ascii_stem}{suffix}"
    return {
        "Content-Disposition": f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "no-store",
    }


@router.get("/episodes/{episode_id}/export/{fmt}")
def export_episode(episode_id: str, fmt: str):
    fmt = fmt.lower()
    if fmt not in {"srt", "vtt", "md", "zip", "txt", "plain", "transcript-md"}:
        raise HTTPException(
            status_code=400,
            detail="支持的导出格式：srt / vtt / md / zip / txt / plain / transcript-md",
        )
    episode, cues_doc, lib = _load_library(episode_id)
    cues = _cue_objects(cues_doc)
    base = _safe_filename(str(episode.get("title") or ""))
    modules = _load_modules(episode_id)
    from server.api.excerpts import list_excerpts

    excerpts = list_excerpts(episode_id)

    if fmt == "srt":
        return Response(
            content=to_srt(cues).encode("utf-8"),
            media_type="application/x-subrip; charset=utf-8",
            headers=_attachment_headers(f"{base}.srt"),
        )
    if fmt == "vtt":
        return Response(
            content=to_vtt(cues).encode("utf-8"),
            media_type="text/vtt; charset=utf-8",
            headers=_attachment_headers(f"{base}.vtt"),
        )
    markdown = build_markdown(episode, cues_doc, modules, excerpts)
    if fmt == "md":
        return Response(
            content=markdown.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers=_attachment_headers(f"{base}.md"),
        )

    if fmt in {"txt", "plain"}:
        timestamps = fmt == "txt"
        text = build_transcript_text(episode, cues_doc, timestamps=timestamps)
        filename = f"{base}-原稿.txt" if timestamps else f"{base}-原稿-纯文本.txt"
        return Response(
            content=text.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers=_attachment_headers(filename),
        )

    if fmt == "transcript-md":
        manuscript_md = build_transcript_markdown(episode, cues_doc)
        return Response(
            content=manuscript_md.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers=_attachment_headers(f"{base}-原稿.md"),
        )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        audio = lib / "audio.m4a"
        if audio.is_file():
            archive.write(audio, "audio.m4a", compress_type=zipfile.ZIP_STORED)
        archive.writestr("shadow.md", markdown)
        archive.writestr("shadow.srt", to_srt(cues))
        archive.writestr("shadow.vtt", to_vtt(cues))
        archive.writestr("transcript.txt", build_transcript_text(episode, cues_doc, timestamps=True))
        archive.writestr("transcript.md", build_transcript_markdown(episode, cues_doc))
        notes_payload = {
            "episode_id": episode_id,
            "title": episode.get("title"),
            "modules": [
                {
                    "module": module,
                    "status": (modules.get(module) or {}).get("status"),
                    "content": (modules.get(module) or {}).get("content"),
                    "model": (modules.get(module) or {}).get("model"),
                }
                for module in MODULES
            ],
            "excerpts": excerpts,
        }
        archive.writestr("notes.json", json.dumps(notes_payload, ensure_ascii=False, indent=2))
        for name in ("transcript.json", "cues.json"):
            path = lib / name
            if path.is_file():
                archive.write(path, name)
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers=_attachment_headers(f"{base}.zip"),
    )
