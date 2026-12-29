"""LLM helpers for selection mode: generate one note item from a selected span, translate excerpts."""

from __future__ import annotations

import json
import time
from typing import Any, Callable
from uuid import uuid4

from pydantic import ValidationError

from server.app.constants import ID_PREFIX, MODULE_TITLES
from server.llm.prompts import SYSTEM_PROMPT, render_cue_lines
from server.llm.provider import LLMError, chat_json
from server.llm.schemas import ITEM_JSON_SCHEMAS, RAW_ITEM_MODELS
from server.llm.validate import dedupe_key, normalize_text

# Modules that can be added from a text selection in the player.
CUSTOM_ITEM_MODULES: tuple[str, ...] = ("vocabulary", "phrases", "expressions", "hard_sentences")
MANUAL_SOURCE = "manual"


def is_manual_item(item: Any) -> bool:
    return isinstance(item, dict) and item.get("source") == MANUAL_SOURCE


def make_manual_item_id(module: str) -> str:
    """Stable-format id for user-added items; never collides with AI ``_001`` ids."""
    return f"{ID_PREFIX[module]}_u_{uuid4().hex[:8]}"


def merge_manual_items(
    module: str,
    generated_items: list[dict[str, Any]],
    current_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep user-added (source=manual) items when a module is regenerated.

    Generated items duplicating a manual item are dropped; manual ids are kept
    untouched; AI ids are re-numbered on collision; result is time-ordered.
    """
    manual = [dict(item) for item in current_items if is_manual_item(item)]
    if not manual:
        return list(generated_items)
    manual_keys = {dedupe_key(module, item) for item in manual}
    manual_ids = {str(item.get("id") or "") for item in manual if item.get("id")}
    filtered = [dict(item) for item in generated_items if dedupe_key(module, item) not in manual_keys]

    used_ids = set(manual_ids)
    prefix = ID_PREFIX[module]
    ai_items: list[dict[str, Any]] = []
    for index, item in enumerate(filtered, start=1):
        item_id = str(item.get("id") or "")
        if not item_id or item_id in used_ids:
            n = index
            candidate = f"{prefix}_{n:03d}"
            while candidate in used_ids:
                n += 1
                candidate = f"{prefix}_{n:03d}"
            item["id"] = candidate
            item_id = candidate
        used_ids.add(item_id)
        ai_items.append(item)

    combined = manual + ai_items
    return sorted(
        combined,
        key=lambda item: (int(item.get("start_ms") or 0), 0 if is_manual_item(item) else 1),
    )

CUSTOM_TASKS: dict[str, str] = {
    "vocabulary": """根据用户在一句播客原文中选中的内容，生成 1 条「核心词汇」笔记：
- word 必须是选中片段中出现、或直接由选中片段体现的核心英语单词/术语。选中的是单个单词就用它；选中的是短语或句子时，挑选其中最值得学的 1 个单词。
- quote 必须固定为给定的选中片段；word 必须逐字出现在选中片段或所在完整句中。
- phonetic 给准确 IPA 音标（不确定时给空字符串）；pos 给词性；meaning_zh / meaning_en 给简洁中英释义；usage_note 给用法说明（常见搭配、语域、易错点）；exam_tag 如 "IELTS/TOEFL 高频"，没有就给空字符串。""",
    "phrases": """根据用户在一句播客原文中选中的内容，生成 1 条「短语词组」笔记：
- phrase 必须是从选中片段中逐字出现的短语、固定搭配或动词短语（至少 2 个词）；quote 必须固定为给定的选中片段。
- meaning_zh / meaning_en 给中英释义；usage_note 给用法说明（使用场景、后接成分、语域）。""",
    "expressions": """根据用户在一句播客原文中选中的内容，生成 1 条「地道表达」笔记：
- expression 必须是选中片段中逐字出现的地道口语句型或表达（可以是短句或句型框架）；quote 必须固定为给定的选中片段。
- literal 给字面意思（中文）；meaning_zh / meaning_en 给实际含义与使用场合；why_natural 解释为什么自然地道；register 给语域（如 neutral / spoken / informal / formal）；reuse_tip 给如何迁移复用。""",
    "hard_sentences": """用户在一句播客原文中选中了片段，请把该句的【完整句子】作为「长难句」条目进行拆解：
- quote 必须固定为给定的完整句子（不要使用残缺的选中片段）；cue_id 固定为所在句编号。
- translation_zh 给准确中文翻译；structure 拆出 main_clause 主干、clauses（从句/非谓语结构及作用）、modifiers（修饰成分）；breakdown_zh 讲清语法要点；pattern_to_reuse 给可复用句型框架。""",
}


def _summaries(module: str, items: list[dict[str, Any]]) -> str:
    field = {"vocabulary": "word", "phrases": "phrase", "expressions": "expression", "hard_sentences": "quote"}[module]
    lines: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        value = str(item.get(field) or "").strip()
        key = normalize_text(value)
        if value and key not in seen:
            seen.add(key)
            lines.append(f"- {value}")
        if len(lines) >= 80:
            break
    return "\n".join(lines) if lines else "（暂无）"


def build_custom_item_messages(
    module: str,
    *,
    cue: dict[str, Any],
    quote: str,
    context_cues: list[dict[str, Any]],
    existing_items: list[dict[str, Any]],
) -> list[dict[str, str]]:
    schema = ITEM_JSON_SCHEMAS[module]
    fixed_quote = str(cue["text"]) if module == "hard_sentences" else quote
    context_text = render_cue_lines(context_cues)
    existing = _summaries(module, existing_items)
    system = (
        SYSTEM_PROMPT
        + "\n6. 本次只生成一个条目：直接输出该条目对应的 JSON 对象，不要包在 items 数组里；quote 必须固定为给定的锚点文本。"
    )
    user = (
        f"## 任务：基于用户选中的原文生成一条「{MODULE_TITLES[module]}」条目（{module}）\n"
        f"{CUSTOM_TASKS[module]}\n\n"
        f"## 用户选中片段（逐字）\n{quote}\n\n"
        f"## 所在完整句（cue_id={cue['id']}）\n{cue['text']}\n\n"
        f"## 必须使用的锚点\ncue_id = {cue['id']}\nquote = {fixed_quote}\n\n"
        f"## 上下文（仅供理解语境，不要从这里选 quote）\n{context_text}\n\n"
        f"## 该模块已有条目（避免重复，不要照抄这些）\n{existing}\n\n"
        f"## 输出 JSON Schema（只输出一个 JSON 对象，不要任何额外文字）\n"
        f"```json\n{json.dumps(schema, ensure_ascii=False, indent=1)}\n```"
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _context_for(cue: dict[str, Any], cues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for index, item in enumerate(cues):
        if item.get("id") == cue.get("id"):
            return cues[max(0, index - 2) : index + 3]
    return [cue]


def _check_head_term(module: str, data: dict[str, Any], quote: str, cue_text: str) -> None:
    full = normalize_text(cue_text)
    selected = normalize_text(quote)
    if module == "vocabulary":
        needle = normalize_text(data.get("word"))
        if not needle or (needle not in selected and needle not in full):
            raise LLMError("模型生成的单词没有出现在选中片段或原句中，请重试或换一个选区")
    elif module == "phrases":
        needle = normalize_text(data.get("phrase"))
        if not needle or needle not in selected:
            raise LLMError("模型生成的短语没有出现在选中片段中，请重试或换一个选区")
    elif module == "expressions":
        needle = normalize_text(data.get("expression"))
        if not needle or needle not in selected:
            raise LLMError("模型生成的表达没有出现在选中片段中，请重试或换一个选区")


def generate_custom_item(
    profile: Any,
    module: str,
    *,
    cue: dict[str, Any],
    quote: str,
    cues: list[dict[str, Any]],
    existing_items: list[dict[str, Any]],
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Generate + validate one item anchored to ``cue`` from a selected ``quote``.

    ``cue_id`` / ``quote`` are always forced to values verified against the real
    cue text, never taken from the model's output.
    """
    if module not in CUSTOM_ITEM_MODULES:
        raise LLMError(f"不支持从选区添加到模块：{module}")
    messages = build_custom_item_messages(
        module,
        cue=cue,
        quote=quote,
        context_cues=_context_for(cue, cues),
        existing_items=existing_items,
    )
    result = chat_json(
        profile,
        messages,
        json_schema=ITEM_JSON_SCHEMAS[module],
        schema_name=f"{module}_custom_item",
        sleep=sleep,
    )
    raw: Any = result.data
    if isinstance(raw, dict) and set(raw.keys()) == {"item"} and isinstance(raw.get("item"), dict):
        raw = raw["item"]  # tolerate a wrapper despite the schema
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        # Tolerate a model wrapping the single item in an items array.
        first = next((it for it in raw["items"] if isinstance(it, dict)), None)
        if first is not None:
            raw = first
    try:
        parsed = RAW_ITEM_MODELS[module].model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", ()))
        raise LLMError(f"模型生成的条目缺少必要字段（{loc}: {first.get('msg', '校验失败')}），请重试") from exc
    data = parsed.model_dump(by_alias=True)
    forced_quote = str(cue["text"]) if module == "hard_sentences" else quote
    data["cue_id"] = str(cue["id"])
    data["quote"] = forced_quote
    _check_head_term(module, data, forced_quote, str(cue["text"]))
    data["start_ms"] = int(cue.get("start_ms") or 0)
    data["end_ms"] = int(cue.get("end_ms") or 0)
    data["anchor_verified"] = True
    return data


EXCERPT_TRANSLATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "translation": {"type": "string", "description": "自然、准确、简洁的简体中文翻译"}
    },
    "required": ["translation"],
    "additionalProperties": False,
}


def translate_excerpt(
    profile: Any,
    original: str,
    *,
    cue_text: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Translate a selected English excerpt into natural Simplified Chinese."""
    context = ""
    if cue_text and cue_text.strip() and cue_text.strip() != original.strip():
        context = f"\n\n所在完整句（仅供理解语境）：\n{cue_text.strip()}"
    messages = [
        {
            "role": "system",
            "content": (
                "你是英语播客学习助手。把用户选中的英文原文翻译成自然、准确、简洁的简体中文；"
                "保留专有名词、数字与缩写的原意，不要添加解释。只输出 JSON。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"## 选中原文\n{original.strip()}{context}\n\n"
                "## 输出 JSON Schema\n"
                '{"type":"object","properties":{"translation":{"type":"string"}},"required":["translation"],"additionalProperties":false}'
            ),
        },
    ]
    result = chat_json(
        profile,
        messages,
        json_schema=EXCERPT_TRANSLATION_SCHEMA,
        schema_name="excerpt_translation",
        max_tokens=1000,
        sleep=sleep,
    )
    translation = str((result.data or {}).get("translation") or "").strip()
    if not translation:
        raise LLMError("模型返回了空的翻译结果")
    return translation
