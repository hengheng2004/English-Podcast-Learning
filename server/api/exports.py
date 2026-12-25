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
from server.transcription.cues import Cue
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
    return "\n".join(lines).rstrip() + "\n"


def _safe_filename(title: str, fallback: str = "podcast-study") -> str:
    name = re.sub(r"[\\/:*?\"<>|\r\n\t]+", " ", title or "").strip()
    name = re.sub(r"\s+", " ", name)[:80].strip(" .")
    return name or fallback


def _attachment_headers(filename: str) -> dict[str, str]:
    ascii_fallback = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("_")
    if re.fullmatch(r"\.?[A-Za-z0-9]*", ascii_fallback.lstrip("_")) or not re.search(r"[A-Za-z0-9]", ascii_fallback.split(".")[0]):
        # Titles without ASCII characters (e.g. pure Chinese) fall back to a generic name.
        suffix = Path(filename).suffix or ""
        ascii_fallback = f"podcast-study{suffix}"
    return {
        "Content-Disposition": f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "no-store",
    }


@router.get("/episodes/{episode_id}/export/{fmt}")
def export_episode(episode_id: str, fmt: str):
    fmt = fmt.lower()
    if fmt not in {"srt", "vtt", "md", "zip"}:
        raise HTTPException(status_code=400, detail="支持的导出格式：srt / vtt / md / zip")
    episode, cues_doc, lib = _load_library(episode_id)
    cues = _cue_objects(cues_doc)
    base = _safe_filename(str(episode.get("title") or ""))
    modules = _load_modules(episode_id)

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
    markdown = build_markdown(episode, cues_doc, modules)
    if fmt == "md":
        return Response(
            content=markdown.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers=_attachment_headers(f"{base}.md"),
        )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        audio = lib / "audio.m4a"
        if audio.is_file():
            archive.write(audio, "audio.m4a", compress_type=zipfile.ZIP_STORED)
        archive.writestr("shadow.md", markdown)
        archive.writestr("shadow.srt", to_srt(cues))
        archive.writestr("shadow.vtt", to_vtt(cues))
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
