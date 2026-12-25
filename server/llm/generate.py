"""Generate one note module (LLM call → JSON parse → anchor validation → repair round)."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from server.app.constants import DEFAULT_LIMITS, MODULE_LIMIT_KEYS, MODULE_TITLES, PROMPT_VERSION

from .prompts import (
    build_compress_messages,
    build_module_messages,
    build_repair_messages,
    format_ms,
    render_cue_lines,
)
from .provider import LLMError, chat_json
from .schemas import COMPRESS_SCHEMA, module_output_schema
from .validate import (
    locate_anchor,
    merge_repaired_items,
    practice_context_from_modules,
    validate_module_output,
)

logger = logging.getLogger("podcast_study.generate")

INVALID_RATIO_THRESHOLD = 0.30


@dataclass
class GenerationResult:
    content: dict[str, Any]
    model: str
    prompt_version: str
    stats: dict[str, Any] = field(default_factory=dict)


def effective_limit(module: str, settings: dict) -> int | None:
    if module == "overview":
        return None
    prefs = settings.get("note_prefs") or {}
    key = MODULE_LIMIT_KEYS[module]
    raw = prefs.get(key, DEFAULT_LIMITS[module])
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = DEFAULT_LIMITS[module]
    return max(1, min(value, 60))


def _count_items(content: dict[str, Any] | None) -> int:
    if not content:
        return 0
    if "items" in content:
        return len(content.get("items") or [])
    return len(content.get("sections") or [])


def generate_module(
    profile: Any,
    module: str,
    cues: list[dict[str, Any]],
    settings: dict,
    *,
    existing_modules: dict[str, dict[str, Any] | None] | None = None,
    transcript_text: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
    prompt_version: str = PROMPT_VERSION,
) -> GenerationResult:
    """Run the LLM for a single module and return validated content."""
    limit = effective_limit(module, settings)
    practice_context = None
    if module == "practice":
        practice_context = practice_context_from_modules(existing_modules or {})
    schema = module_output_schema(module, limit)
    messages = build_module_messages(
        module,
        cues,
        limit=limit,
        practice_context=practice_context,
        transcript_text=transcript_text,
    )
    first = chat_json(
        profile,
        messages,
        json_schema=schema,
        schema_name=f"{module}_notes",
        sleep=sleep,
    )
    validation = validate_module_output(module, first.data, cues, limit or 8)
    latency_ms = first.latency_ms
    mode = first.mode
    repair_attempted = False
    repair_kept = 0

    if module == "overview":
        content = validation.content
        needs_repair = content is None or (validation.invalid and validation.invalid_ratio > INVALID_RATIO_THRESHOLD)
        if needs_repair:
            repair_attempted = True
            reasons = "；".join(str(e.get("reason")) for e in validation.invalid[:5]) or "输出结构不完整"
            repair_messages = build_repair_messages(
                module,
                cues,
                [{"index": 0, "item": first.data, "reason": f"请整体修正 overview：{reasons}"}],
                limit=None,
                transcript_text=transcript_text,
            )
            try:
                second = chat_json(
                    profile,
                    repair_messages,
                    json_schema=schema,
                    schema_name=f"{module}_notes_repair",
                    sleep=sleep,
                )
                repaired = validate_module_output(module, second.data, cues, 8)
                latency_ms += second.latency_ms
                if repaired.content is not None and (
                    content is None or len(repaired.content.get("sections") or []) >= len(content.get("sections") or [])
                ):
                    content = repaired.content
                if content is not None:
                    repair_kept = len(content.get("sections") or [])
            except LLMError as exc:
                logger.warning("overview repair round failed: %s", exc)
        if content is None:
            raise LLMError("内容概览生成失败：模型输出不满足结构要求")
        kept = len(content.get("sections") or [])
        invalid_count = len(validation.invalid)
    else:
        if validation.content is None or (validation.invalid and validation.invalid_ratio > INVALID_RATIO_THRESHOLD):
            repair_attempted = True
            invalid_payload = validation.invalid or [
                {"index": 0, "item": first.data, "reason": "输出结构不符合 Schema"}
            ]
            repair_messages = build_repair_messages(
                module,
                cues,
                invalid_payload,
                limit=limit,
                practice_context=practice_context,
                transcript_text=transcript_text,
            )
            repaired_content: dict[str, Any] | None = None
            try:
                second = chat_json(
                    profile,
                    repair_messages,
                    json_schema=schema,
                    schema_name=f"{module}_notes_repair",
                    sleep=sleep,
                )
                repaired = validate_module_output(module, second.data, cues, limit or 8)
                repaired_content = repaired.content
                latency_ms += second.latency_ms
            except LLMError as exc:
                logger.warning("%s repair round failed: %s", module, exc)
            if validation.content is None and repaired_content is None:
                raise LLMError(f"{MODULE_TITLES[module]}生成失败：模型输出不满足结构要求")
            if validation.content is not None and repaired_content is not None:
                merged = merge_repaired_items(module, validation.content, repaired_content, limit or 8)
                content = {"items": merged}
                repair_kept = len(repaired_content.get("items") or [])
            else:
                content = validation.content or repaired_content
                repair_kept = len((repaired_content or {}).get("items") or [])
        else:
            content = validation.content
        kept = _count_items(content)
        invalid_count = len(validation.invalid)

    stats = {
        "raw_count": validation.raw_count,
        "kept": kept,
        "invalid": invalid_count,
        "duplicates": validation.duplicates,
        "repair_attempted": repair_attempted,
        "repair_kept": repair_kept,
        "mode": mode,
        "latency_ms": latency_ms,
        "compressed": transcript_text is not None,
    }
    logger.info("%s generated: %s", module, json.dumps(stats, ensure_ascii=False))
    return GenerationResult(
        content=content or {},
        model=str(profile.get("model") if isinstance(profile, dict) else getattr(profile, "model", "")),
        prompt_version=prompt_version,
        stats=stats,
    )


def group_cues_for_compression(
    cues: list[dict[str, Any]], max_chars: int = 6000
) -> list[list[dict[str, Any]]]:
    """Split cues into parts whose rendered line length stays near max_chars."""
    parts: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    size = 0
    for cue in cues:
        line_len = len(f"[{cue['id']} {format_ms(cue['start_ms'])}–{format_ms(cue['end_ms'])}] {cue['text']}") + 1
        if current and size + line_len > max_chars:
            parts.append(current)
            current = []
            size = 0
        current.append(cue)
        size += line_len
    if current:
        parts.append(current)
    return parts


def build_condensed_transcript(
    profile: Any,
    cues: list[dict[str, Any]],
    *,
    max_chars: int = 6000,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Long-podcast strategy: per-part summaries + verified key quotes → condensed transcript text."""
    parts = group_cues_for_compression(cues, max_chars=max_chars)
    rendered_parts: list[str] = []
    records: list[dict[str, Any]] = []
    for index, part in enumerate(parts, start=1):
        fallback_lines = render_cue_lines(part)
        summary_zh = ""
        summary_en = ""
        quote_lines: list[str] = []
        try:
            res = chat_json(
                profile,
                build_compress_messages(part, index, len(parts)),
                json_schema=COMPRESS_SCHEMA,
                schema_name="transcript_digest",
                sleep=sleep,
            )
            data = res.data if isinstance(res.data, dict) else {}
            summary_zh = str(data.get("summary_zh") or "").strip()
            summary_en = str(data.get("summary_en") or "").strip()
            for quote in data.get("key_quotes") or []:
                if not isinstance(quote, dict):
                    continue
                anchor, _ = locate_anchor(
                    str(quote.get("quote") or ""), str(quote.get("cue_id") or ""), cues
                )
                if anchor is None:
                    continue
                cue = anchor["cue"]
                quote_lines.append(
                    f"[{anchor['cue_id']} {format_ms(cue['start_ms'])}–{format_ms(cue['end_ms'])}] {anchor['quote']}"
                )
        except LLMError as exc:
            logger.warning("compress part %s failed, falling back to original cues: %s", index, exc)

        if not summary_zh and not quote_lines:
            body = fallback_lines
        else:
            lines = [f"### 第 {index}/{len(parts)} 段"]
            if summary_zh:
                lines.append(f"中文摘要：{summary_zh}")
            if summary_en:
                lines.append(f"English summary: {summary_en}")
            if quote_lines:
                lines.append("关键原文引用（cue 编号与原文一致）：")
                lines.extend(quote_lines)
            body = "\n".join(lines)
        rendered_parts.append(body)
        records.append(
            {
                "index": index,
                "cue_ids": [c["id"] for c in part],
                "summary_zh": summary_zh,
                "summary_en": summary_en,
                "quotes": quote_lines,
            }
        )
    text = (
        "## 转写稿（长播客压缩版：分段摘要 + 经校验的关键原文引用；cue 编号与原文一致，"
        "请只引用下面出现的 cue 与逐字片段）\n" + "\n\n".join(rendered_parts)
    )
    return {"parts": records, "text": text}
