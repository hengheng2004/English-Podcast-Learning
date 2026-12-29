"""Anchor verification and structural cleanup for generated notes.

Every item must point at an existing cue whose text contains the item's
``quote`` verbatim (after normalization).  Neighbouring cues (±2) are searched
when the given cue does not match; unresolvable items are dropped and reported
so the generator can ask the model to repair them.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from server.app.constants import ID_PREFIX, MODULE_TITLES
from server.llm.schemas import RAW_ITEM_MODELS, RawOverview

logger = logging.getLogger("podcast_study.validate")

_TYPO_MAP = str.maketrans(
    {
        "\u2019": "'",
        "\u2018": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00a0": " ",
    }
)
_WS_RE = re.compile(r"\s+")


def normalize_text(text: Any) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = value.translate(_TYPO_MAP)
    value = _WS_RE.sub(" ", value).strip().lower()
    return value


@dataclass
class ModuleValidation:
    content: dict[str, Any] | None
    raw_count: int
    invalid: list[dict[str, Any]] = field(default_factory=list)
    duplicates: int = 0

    @property
    def invalid_ratio(self) -> float:
        if self.raw_count <= 0:
            return 0.0
        return len(self.invalid) / self.raw_count


def _exact_quote(quote: str, cue_text: str) -> str:
    """Return the verbatim slice of cue_text matching quote (preserving original casing)."""
    stripped = quote.strip()
    if stripped and stripped in cue_text:
        return stripped
    words = stripped.split()
    if words:
        # Normalized match ignored case/whitespace; map it back to the original slice.
        pattern = r"\s+".join(re.escape(word) for word in words)
        match = re.search(pattern, cue_text, flags=re.IGNORECASE)
        if match:
            return match.group(0)
    return stripped


def exact_quote(quote: str, cue_text: str) -> str:
    """Public verbatim-slice helper (keeps original casing/punctuation from the cue)."""
    return _exact_quote(quote, cue_text)


def _cue_indexes(cues: list[dict[str, Any]]) -> dict[str, int]:
    return {str(cue["id"]): i for i, cue in enumerate(cues)}


def _locate_anchor(
    item: dict[str, Any], cues: list[dict[str, Any]], index_by_id: dict[str, int]
) -> tuple[dict[str, Any] | None, str | None]:
    """Find the cue for an item's (cue_id, quote). Returns (anchored_cue_info, error)."""
    quote = str(item.get("quote") or "").strip()
    cue_id = str(item.get("cue_id") or "").strip()
    if not quote:
        return None, "quote 为空"
    nq = normalize_text(quote)
    if not nq:
        return None, "quote 规范化后为空"
    idx = index_by_id.get(cue_id)
    if idx is None:
        return None, f"cue_id {cue_id!r} 不存在"
    if nq in normalize_text(cues[idx].get("text")):
        return {"cue_id": cue_id, "quote": _exact_quote(quote, cues[idx]["text"]), "cue": cues[idx]}, None
    lo = max(0, idx - 2)
    hi = min(len(cues), idx + 3)
    matches = [
        j
        for j in range(lo, hi)
        if j != idx and nq in normalize_text(cues[j].get("text"))
    ]
    if len(matches) == 1:
        target = cues[matches[0]]
        return {
            "cue_id": str(target["id"]),
            "quote": _exact_quote(quote, target["text"]),
            "cue": target,
        }, None
    if len(matches) > 1:
        return None, f"quote 在 {cue_id} 附近多个 cue 中都能匹配，无法唯一定位"
    return None, f"quote 未出现在 {cue_id} 及其前后 2 个 cue 中"


def locate_anchor(
    quote: str, cue_id: str, cues: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, str | None]:
    """Public wrapper: locate (and verify) the cue for a quote + cue_id."""
    return _locate_anchor(
        {"quote": quote, "cue_id": cue_id},
        cues,
        _cue_indexes(cues),
    )


def dedupe_key(module: str, item: dict[str, Any]) -> str:
    if module == "vocabulary":
        return normalize_text(item.get("word"))
    if module == "phrases":
        return normalize_text(item.get("phrase"))
    if module == "expressions":
        return normalize_text(item.get("expression"))
    if module == "hard_sentences":
        return normalize_text(item.get("quote"))
    if module == "culture":
        return normalize_text(item.get("title"))
    if module == "practice":
        return normalize_text(item.get("question_en"))
    return normalize_text(item.get("quote"))


# Backwards-compatible private alias for older call sites/tests.
_dedupe_key = dedupe_key


def finalize_items(module: str, anchored: list[dict[str, Any]], limit: int) -> tuple[list[dict[str, Any]], int]:
    """Sort by first appearance in the transcript, dedupe, cap and assign stable ids."""
    ordered = sorted(anchored, key=lambda it: (int(it.get("start_ms") or 0), int(it.get("_order", 0))))
    seen: set[str] = set()
    kept: list[dict[str, Any]] = []
    duplicates = 0
    prefix = ID_PREFIX[module]
    for item in ordered:
        key = _dedupe_key(module, item)
        if key and key in seen:
            duplicates += 1
            continue
        if key:
            seen.add(key)
        clean = {k: v for k, v in item.items() if not k.startswith("_")}
        clean["id"] = f"{prefix}_{len(kept) + 1:03d}"
        clean["anchor_verified"] = True
        kept.append(clean)
        if len(kept) >= limit:
            break
    return kept, duplicates


def _pydantic_reason(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors()[:3]:
        loc = ".".join(str(x) for x in err.get("loc", ()))
        parts.append(f"{loc}: {err.get('msg')}")
    return "字段校验失败（" + "；".join(parts) + "）"


def _validate_overview(raw: Any, cues: list[dict[str, Any]], index_by_id: dict[str, int]) -> ModuleValidation:
    try:
        parsed = RawOverview.model_validate(raw)
    except ValidationError as exc:
        reason = _pydantic_reason(exc)
        logger.info("overview dropped: %s", reason)
        return ModuleValidation(content=None, raw_count=1, invalid=[{"index": 0, "item": raw, "reason": reason}])

    invalid: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []
    raw_sections = parsed.sections or []
    for i, section in enumerate(raw_sections):
        start_id = section.cue_id_start.strip()
        end_id = section.cue_id_end.strip()
        si = index_by_id.get(start_id)
        ei = index_by_id.get(end_id)
        if si is None or ei is None:
            missing = start_id if si is None else end_id
            invalid.append(
                {
                    "index": i,
                    "item": section.model_dump(),
                    "reason": f"章节 cue_id {missing!r} 不存在",
                }
            )
            continue
        if si > ei:
            si, ei = ei, si
            start_id, end_id = end_id, start_id
        sections.append(
            {
                "title_zh": section.title_zh.strip(),
                "title_en": section.title_en.strip(),
                "cue_id_start": start_id,
                "cue_id_end": end_id,
                "start_ms": int(cues[si]["start_ms"]),
                "end_ms": int(cues[ei]["end_ms"]),
            }
        )
    sections = sections[:8]

    tags: list[str] = []
    seen_tags: set[str] = set()
    for tag in parsed.tags:
        clean = str(tag).strip()
        key = clean.lower()
        if clean and key not in seen_tags:
            seen_tags.add(key)
            tags.append(clean)
        if len(tags) >= 8:
            break

    content = {
        "summary_zh": parsed.summary_zh.strip(),
        "summary_en": parsed.summary_en.strip(),
        "tags": tags,
        "difficulty": parsed.difficulty.model_dump(),
        "sections": sections,
    }
    return ModuleValidation(content=content, raw_count=max(1, len(raw_sections)), invalid=invalid)


def validate_module_output(
    module: str,
    raw: Any,
    cues: list[dict[str, Any]],
    limit: int,
) -> ModuleValidation:
    """Validate raw LLM JSON for a module and return cleaned content + invalid items."""
    index_by_id = _cue_indexes(cues)
    if module == "overview":
        return _validate_overview(raw, cues, index_by_id)

    raw_items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(raw_items, list):
        reason = "输出缺少 items 数组"
        logger.info("%s dropped: %s", module, reason)
        return ModuleValidation(
            content=None, raw_count=1, invalid=[{"index": 0, "item": raw, "reason": reason}]
        )

    model_cls = RAW_ITEM_MODELS[module]
    anchored: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    for i, raw_item in enumerate(raw_items):
        if not isinstance(raw_item, dict):
            invalid.append({"index": i, "item": raw_item, "reason": "条目不是对象"})
            continue
        try:
            parsed = model_cls.model_validate(raw_item)
        except ValidationError as exc:
            reason = _pydantic_reason(exc)
            invalid.append({"index": i, "item": raw_item, "reason": reason})
            logger.info("%s item #%s dropped: %s", module, i, reason)
            continue
        data = parsed.model_dump(by_alias=True)
        cue_id = str(data.get("cue_id") or "").strip()
        if module == "practice":
            idx = index_by_id.get(cue_id)
            if idx is None:
                reason = f"cue_id {cue_id!r} 不存在"
                invalid.append({"index": i, "item": raw_item, "reason": reason})
                logger.info("practice item #%s dropped: %s", i, reason)
                continue
            cue = cues[idx]
            data["cue_id"] = cue_id
            data["start_ms"] = int(cue["start_ms"])
            data["end_ms"] = int(cue["end_ms"])
            data["_order"] = i
            anchored.append(data)
            continue

        anchor, reason = _locate_anchor(data, cues, index_by_id)
        if anchor is None:
            invalid.append({"index": i, "item": raw_item, "reason": reason})
            logger.info("%s item #%s dropped: %s", MODULE_TITLES[module], i, reason)
            continue
        cue = anchor["cue"]
        data["cue_id"] = anchor["cue_id"]
        data["quote"] = anchor["quote"]
        data["start_ms"] = int(cue["start_ms"])
        data["end_ms"] = int(cue["end_ms"])
        data["_order"] = i
        anchored.append(data)

    items, duplicates = finalize_items(module, anchored, limit)
    return ModuleValidation(
        content={"items": items},
        raw_count=len(raw_items),
        invalid=invalid,
        duplicates=duplicates,
    )


def merge_repaired_items(
    module: str, first: dict[str, Any] | None, repaired: dict[str, Any] | None, limit: int
) -> list[dict[str, Any]]:
    """Merge already-verified items from the first pass and a repair pass."""
    merged: list[dict[str, Any]] = []
    for source_index, content in enumerate((first, repaired)):
        if not content:
            continue
        for pos, item in enumerate(content.get("items") or []):
            copy = {k: v for k, v in item.items() if k not in ("id", "anchor_verified")}
            copy["_order"] = source_index * 10_000 + pos
            merged.append(copy)
    items, _ = finalize_items(module, merged, limit)
    return items


def practice_context_from_modules(modules: dict[str, dict[str, Any] | None]) -> list[str]:
    """Collect reusable expressions for the practice module prompt."""
    lines: list[str] = []
    vocab = modules.get("vocabulary") or {}
    for item in (vocab.get("items") or [])[:12]:
        word = item.get("word")
        meaning = item.get("meaning_zh")
        if word:
            lines.append(f"word: {word} — {meaning}")
    phrases = modules.get("phrases") or {}
    for item in (phrases.get("items") or [])[:10]:
        phrase = item.get("phrase")
        if phrase:
            lines.append(f"phrase: {phrase} — {item.get('meaning_zh')}")
    expressions = modules.get("expressions") or {}
    for item in (expressions.get("items") or [])[:8]:
        expression = item.get("expression")
        if expression:
            lines.append(f"expression: {expression} — {item.get('meaning_zh')}")
    return lines
