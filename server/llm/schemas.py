"""JSON Schemas (for LLM structured output) + Pydantic models for raw module output."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


def _str(description: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {"type": "string"}
    if description:
        out["description"] = description
    return out


def _arr(item: dict[str, Any], description: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {"type": "array", "items": item}
    if description:
        out["description"] = description
    return out


def _obj(props: dict[str, Any]) -> dict[str, Any]:
    # Strict-mode friendly: every object lists all properties as required and
    # forbids additional properties.
    return {
        "type": "object",
        "properties": props,
        "required": list(props.keys()),
        "additionalProperties": False,
    }


def _enum(values: list[str], description: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {"type": "string", "enum": values}
    if description:
        out["description"] = description
    return out


# ---------------------------------------------------------------------------
# JSON Schemas handed to the LLM (and used for response_format json_schema)
# ---------------------------------------------------------------------------

OVERVIEW_SCHEMA = _obj(
    {
        "summary_zh": _str("本期内容的中文摘要，3-5 句，覆盖主题、主要观点和结论"),
        "summary_en": _str("English summary of the episode, 2-4 sentences"),
        "tags": _arr(_str(), "3-6 个主题标签（英文为主）"),
        "difficulty": _obj(
            {
                "cefr": _str("CEFR 等级估计，如 B1 / B2 / C1"),
                "ielts_band": _str("雅思分数段估计，如 6.0-6.5"),
                "toefl": _str("托福分数段估计，如 80-95"),
                "rationale_zh": _str("难度判断依据（语速、词汇、句式）"),
            }
        ),
        "sections": _arr(
            _obj(
                {
                    "title_zh": _str("章节中文标题"),
                    "title_en": _str("章节英文标题"),
                    "cue_id_start": _str("章节起始 cue 编号，必须存在于转写稿"),
                    "cue_id_end": _str("章节结束 cue 编号，必须存在且不早于起始 cue"),
                }
            ),
            "3-8 个章节分段，按时间顺序",
        ),
    }
)

VOCABULARY_ITEM_SCHEMA = _obj(
    {
        "word": _str("单词或固定术语原形（保持原文词形）"),
        "phonetic": _str("IPA 音标，如 /ˈfluːənsi/；不确定时给空字符串"),
        "pos": _str("词性缩写，如 n. / v. / adj."),
        "meaning_zh": _str("简洁中文释义"),
        "meaning_en": _str("English definition"),
        "quote": _str("逐字复制自转写稿某个 cue 的连续片段，包含该词"),
        "cue_id": _str("quote 所在的 cue 编号，如 c006"),
        "usage_note": _str("用法说明：常见搭配、语域、易错点"),
        "exam_tag": _str("考试标签，如 IELTS/TOEFL 高频、学术词汇；无则空字符串"),
    }
)

PHRASES_ITEM_SCHEMA = _obj(
    {
        "phrase": _str("短语/固定搭配/动词短语"),
        "meaning_zh": _str("中文释义"),
        "meaning_en": _str("English definition"),
        "quote": _str("逐字复制自转写稿某个 cue 的连续片段，包含该短语"),
        "cue_id": _str("quote 所在的 cue 编号"),
        "usage_note": _str("用法说明：使用场景、后接成分、例句提示"),
    }
)

EXPRESSIONS_ITEM_SCHEMA = _obj(
    {
        "expression": _str("地道的口语句型或表达"),
        "literal": _str("字面意思（中文）"),
        "meaning_zh": _str("实际含义与使用场合（中文）"),
        "meaning_en": _str("English explanation of the meaning/function"),
        "why_natural": _str("为什么这样说显得自然、高效或地道（中文）"),
        "register": _str("语域，如 neutral / spoken / informal / formal"),
        "reuse_tip": _str("如何在口语中迁移复用（中文，可给替换结构）"),
        "quote": _str("逐字复制自转写稿某个 cue 的连续片段，包含该表达"),
        "cue_id": _str("quote 所在的 cue 编号"),
    }
)

HARD_SENTENCES_ITEM_SCHEMA = _obj(
    {
        "quote": _str("被拆解的长难句（逐字复制自转写稿，尽量完整句子）"),
        "cue_id": _str("quote 所在的 cue 编号"),
        "translation_zh": _str("准确的中文翻译"),
        "structure": _obj(
            {
                "main_clause": _str("主句主干"),
                "clauses": _arr(_str(), "从句 / 非谓语结构，注明类型与作用"),
                "modifiers": _arr(_str(), "修饰成分（定语、状语、插入语等）"),
            }
        ),
        "breakdown_zh": _str("语法拆解与理解要点（中文）"),
        "pattern_to_reuse": _str("可复用的句型框架，如 Not until ... did + 主语 + 动词原形"),
    }
)

CULTURE_ITEM_SCHEMA = _obj(
    {
        "title": _str("文化点名称（中文为主，可附英文）"),
        "quote": _str("逐字复制自转写稿某个 cue 的连续片段，体现该文化点"),
        "cue_id": _str("quote 所在的 cue 编号"),
        "grounding": _enum(
            ["in_transcript", "external_knowledge"],
            "in_transcript=文化点本身在转写稿中被直接提到；external_knowledge=为帮助理解而补充的外部常识",
        ),
        "background_zh": _str("中文背景讲解，只讲有依据的常识，不做无法核实的断言"),
        "background_en": _str("English background explanation"),
        "why_it_matters_zh": _str("为什么理解这一点有助于听懂本期内容"),
        "related_terms": _arr(_str(), "相关术语/关键词（可为空数组）"),
    }
)

PRACTICE_ITEM_SCHEMA = _obj(
    {
        "kind": _enum(
            ["ielts_part1", "ielts_part2", "ielts_part3", "retell"],
            "ielts_part1=个人日常问题；ielts_part2=话题陈述；ielts_part3=深入讨论；retell=复述任务",
        ),
        "cue_id": _str("题目所依托的话题原句 cue 编号（必须存在于转写稿）"),
        "question_en": _str("英文题目或任务说明"),
        "question_zh": _str("中文题目"),
        "target_expressions": _arr(_str(), "希望用到的本期表达（来自核心词汇/短语/地道表达）"),
        "sample_answer_en": _str("英文参考回答，60-120 词，自然口语化，尽量复用 target_expressions"),
        "tips_zh": _str("作答思路与结构建议（中文）"),
    }
)


def items_schema(item_schema: dict[str, Any], max_items: int) -> dict[str, Any]:
    schema = _obj({"items": {"type": "array", "items": item_schema, "maxItems": max_items}})
    return schema


ITEM_JSON_SCHEMAS: dict[str, dict[str, Any]] = {
    "vocabulary": VOCABULARY_ITEM_SCHEMA,
    "phrases": PHRASES_ITEM_SCHEMA,
    "expressions": EXPRESSIONS_ITEM_SCHEMA,
    "hard_sentences": HARD_SENTENCES_ITEM_SCHEMA,
    "culture": CULTURE_ITEM_SCHEMA,
    "practice": PRACTICE_ITEM_SCHEMA,
}

COMPRESS_SCHEMA = _obj(
    {
        "summary_zh": _str("这一段播客的中文摘要，2-3 句"),
        "summary_en": _str("English summary, 1-2 sentences"),
        "key_quotes": _arr(
            _obj(
                {
                    "cue_id": _str("关键引用所在的 cue 编号"),
                    "quote": _str("逐字复制自该 cue 的连续片段"),
                }
            ),
            "2-4 条最具代表性或最适合英语学习的原文引用",
        ),
    }
)


def module_output_schema(module: str, limit: int | None = None) -> dict[str, Any]:
    if module == "overview":
        return OVERVIEW_SCHEMA
    if limit is None:
        from server.app.constants import DEFAULT_LIMITS

        limit = DEFAULT_LIMITS[module]
    return items_schema(ITEM_JSON_SCHEMAS[module], limit)


# ---------------------------------------------------------------------------
# Pydantic models (validation of raw LLM output, before anchor verification)
# ---------------------------------------------------------------------------


class RawModel(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class RawDifficulty(RawModel):
    cefr: str
    ielts_band: str
    toefl: str
    rationale_zh: str


class RawSection(RawModel):
    title_zh: str
    title_en: str
    cue_id_start: str
    cue_id_end: str


class RawOverview(RawModel):
    summary_zh: str
    summary_en: str
    tags: list[str] = Field(default_factory=list)
    difficulty: RawDifficulty
    sections: list[RawSection] = Field(default_factory=list)


class RawVocabularyItem(RawModel):
    word: str
    phonetic: str = ""
    pos: str = ""
    meaning_zh: str
    meaning_en: str
    quote: str
    cue_id: str
    usage_note: str = ""
    exam_tag: str = ""


class RawPhraseItem(RawModel):
    phrase: str
    meaning_zh: str
    meaning_en: str
    quote: str
    cue_id: str
    usage_note: str = ""


class RawExpressionItem(RawModel):
    expression: str
    literal: str = ""
    meaning_zh: str
    meaning_en: str
    why_natural: str = ""
    register_: str = Field(default="", alias="register")
    reuse_tip: str = ""
    quote: str
    cue_id: str


class RawHardStructure(RawModel):
    main_clause: str = ""
    clauses: list[str] = Field(default_factory=list)
    modifiers: list[str] = Field(default_factory=list)


class RawHardSentenceItem(RawModel):
    quote: str
    cue_id: str
    translation_zh: str
    structure: RawHardStructure
    breakdown_zh: str = ""
    pattern_to_reuse: str = ""


class RawCultureItem(RawModel):
    title: str
    quote: str
    cue_id: str
    grounding: Literal["in_transcript", "external_knowledge"] = "in_transcript"
    background_zh: str
    background_en: str = ""
    why_it_matters_zh: str = ""
    related_terms: list[str] = Field(default_factory=list)


class RawPracticeItem(RawModel):
    kind: Literal["ielts_part1", "ielts_part2", "ielts_part3", "retell"]
    cue_id: str
    question_en: str
    question_zh: str = ""
    target_expressions: list[str] = Field(default_factory=list)
    sample_answer_en: str
    tips_zh: str = ""


RAW_ITEM_MODELS: dict[str, type[RawModel]] = {
    "vocabulary": RawVocabularyItem,
    "phrases": RawPhraseItem,
    "expressions": RawExpressionItem,
    "hard_sentences": RawHardSentenceItem,
    "culture": RawCultureItem,
    "practice": RawPracticeItem,
}


class RawModuleItems(RawModel):
    items: list[dict[str, Any]] = Field(default_factory=list)
