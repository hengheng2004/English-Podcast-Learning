"""Prompt construction for the 7 note modules (prompt version v1)."""

from __future__ import annotations

import json
from typing import Any, Iterable

from server.app.constants import MODULE_TITLES

from .schemas import COMPRESS_SCHEMA, module_output_schema

SYSTEM_PROMPT = """你是英语播客学习笔记助手。你会收到一期播客的带编号转写稿（cue 格式：[c001 00:00:00.000–00:00:02.340] 文本…）。
规则：
1. 只基于转写稿内容工作；不要编造转写稿中没有的词句。
2. 每个需要原文依据的条目必须给出来自转写稿的 cue_id 和 quote；quote 必须是该 cue 中被逐字复制的连续片段，不修改大小写、拼写或标点。
3. 严格按给定 JSON Schema 输出，不要输出 JSON 以外的任何文字。
4. 数量上限是上限而不是指标；没有合适内容时返回空数组（overview 除外）。
5. 讲解用简体中文，需要英文释义时用自然英文；不评论发音对错。"""

MODULE_TASKS: dict[str, str] = {
    "overview": """请通读整期转写稿，产出内容概览：
- summary_zh：3-5 句中文摘要，覆盖主题、主要观点与结论；summary_en：2-4 句英文摘要。
- tags：3-6 个英文主题标签。
- difficulty：对难度的定性估计（cefr、ielts_band、toefl、rationale_zh），仅依据语速、词汇与句式复杂度判断。
- sections：把整期分成 3-8 个章节，每章给 title_zh/title_en，并用转写稿中真实存在的 cue_id_start、cue_id_end 标注起止（start 不晚于 end），覆盖全期主要内容。""",
    "vocabulary": """从转写稿中挑选最多 {limit} 个雅思/托福及以上级别的核心词汇（学术词、高频高级口语词、有价值的固定术语）：
- 排除 a/the/of 等基础功能词与过于简单的中小学词汇；优先对雅思/托福备考有价值的词。
- 同一单词只保留一次；word 保持原文词形。
- 每条给音标 phonetic、词性 pos、中英释义 meaning_zh/meaning_en、用法说明 usage_note（常见搭配、语域、易错点）与 exam_tag（如 "IELTS/TOEFL 高频"）。
- quote 必须是某个 cue 中逐字包含该词的连续片段，cue_id 为该 cue 编号。""",
    "phrases": """从转写稿中挑选最多 {limit} 个高频/日常短语、固定搭配或动词短语（phrasal verbs）：
- 必须是多词短语，不要与单词条目重复；同一短语只保留一次。
- 每条给中英释义 meaning_zh/meaning_en 与用法说明 usage_note（使用场景、后接成分、语域）。
- quote 必须是某个 cue 中逐字包含该短语的连续片段，cue_id 为该 cue 编号。""",
    "expressions": """从转写稿中挑选最多 {limit} 个地道表达：有意思、高效、地道的口语句型或会话表达（不是普通词汇的重复）：
- 例如自然的接话方式、委婉表达、强调句型、习惯说法、话语标记等。
- 每条给 literal（字面意思）、meaning_zh/meaning_en、why_natural（为什么自然地道）、register（neutral / spoken / informal / formal）、reuse_tip（如何迁移复用）。
- 同一表达只保留一次；quote 必须是某个 cue 中逐字包含该表达的连续片段，cue_id 为该 cue 编号。""",
    "hard_sentences": """从转写稿中挑选最多 {limit} 个长难句（结构复杂或对写作迁移有价值）：
- 优先倒装、从句嵌套、插入语、长修饰、非谓语结构等。
- quote 是被拆解的整句（或关键片段），必须逐字复制自同一个 cue；cue_id 为该 cue 编号。
- translation_zh 给准确翻译；structure 拆出主句主干、从句/非谓语、修饰成分；breakdown_zh 讲清语法要点；pattern_to_reuse 给可复用句型框架。""",
    "culture": """从转写稿中找出最多 {limit} 个有助于理解内容的文化背景点（人物、事件、节日、习俗、典故、地名/品牌、社会语境等）：
- 宁缺毋滥：没有合适内容时返回空数组；只讲有依据的常识，不做无法核实的断言。
- grounding 必须是 "in_transcript"（该文化点在转写稿中被直接提到）或 "external_knowledge"（为帮助理解补充的外部常识）。
- quote 必须逐字复制自某个 cue，cue_id 为该 cue 编号；给 background_zh/background_en、why_it_matters_zh、related_terms。""",
    "practice": """基于本期内容设计最多 {limit} 个口语迁移练习（雅思口语 Part 1/2/3 或复述任务）：
- kind 取 ielts_part1 / ielts_part2 / ielts_part3 / retell；cue_id 指向题目所依托的话题原句（必须存在于转写稿）。
- question_en / question_zh 给英文题目与中文翻译。
- target_expressions 从本期已整理的核心词汇、短语、地道表达中挑选 2-4 个，要求作答时用到。
- sample_answer_en 是 60-120 词的英文参考回答，自然口语化，尽量复用 target_expressions；tips_zh 给作答思路。""",
}

COMPRESS_TASK = """这是一期较长播客转写稿的第 {index}/{total} 部分。请将其压缩为便于后续生成学习笔记的章节摘要：
- summary_zh：2-3 句中文摘要；summary_en：1-2 句英文摘要。
- key_quotes：2-4 条最能代表本段内容或最适合英语学习的原文引用，每条必须有真实存在的 cue_id，quote 逐字复制自该 cue。"""


def format_ms(ms: int) -> str:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def render_cue_lines(cues: Iterable[dict[str, Any]]) -> str:
    lines = []
    for cue in cues:
        lines.append(
            f"[{cue['id']} {format_ms(cue['start_ms'])}–{format_ms(cue['end_ms'])}] {cue['text']}"
        )
    return "\n".join(lines)


def render_transcript(cues: Iterable[dict[str, Any]]) -> str:
    return "## 转写稿\n" + render_cue_lines(cues)


def _schema_block(schema: dict[str, Any]) -> str:
    return "## 输出 JSON Schema\n```json\n" + json.dumps(schema, ensure_ascii=False, indent=1) + "\n```"


def _practice_context_block(practice_context: list[str] | None) -> str:
    if not practice_context:
        return ""
    lines = "\n".join(f"- {item}" for item in practice_context)
    return "\n## 本期已整理出的可复用表达（优先用于 target_expressions 与 sample_answer_en）\n" + lines + "\n"


def build_module_messages(
    module: str,
    cues: list[dict[str, Any]],
    *,
    limit: int | None,
    practice_context: list[str] | None = None,
    transcript_text: str | None = None,
) -> list[dict[str, str]]:
    schema = module_output_schema(module, limit)
    task = MODULE_TASKS[module].format(limit=limit or 0)
    body = transcript_text if transcript_text is not None else render_transcript(cues)
    user = (
        f"## 任务：{MODULE_TITLES[module]}（{module}）\n{task}\n\n"
        f"{_schema_block(schema)}\n"
        f"（只输出符合该 Schema 的 JSON 对象；quote 必须逐字来自下面的转写稿）\n"
        f"{_practice_context_block(practice_context)}\n"
        f"{body}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def build_repair_messages(
    module: str,
    cues: list[dict[str, Any]],
    invalid: list[dict[str, Any]],
    *,
    limit: int | None,
    practice_context: list[str] | None = None,
    transcript_text: str | None = None,
) -> list[dict[str, str]]:
    """Second-chance prompt: hand back the rejected items + reasons and ask for fixes."""
    schema = module_output_schema(module, limit)
    task = MODULE_TASKS[module].format(limit=limit or 0)
    body = transcript_text if transcript_text is not None else render_transcript(cues)
    problems = []
    for entry in invalid:
        problems.append(
            json.dumps(
                {"index": entry.get("index"), "reason": entry.get("reason"), "item": entry.get("item")},
                ensure_ascii=False,
            )
        )
    invalid_block = "\n".join(problems)
    user = (
        f"## 任务：{MODULE_TITLES[module]}（{module}）\n{task}\n\n"
        f"## 上次输出中未通过校验的条目及原因\n{invalid_block}\n\n"
        "请逐条修正上面的问题后重新给出这些条目（可丢弃无法修正的条目）：\n"
        "- 必须对照下面的转写稿，选择真实存在的 cue_id，并让 quote 逐字出现在该 cue 中；\n"
        "- 若某条在原 cue 附近找不到对应原文，请改选最接近的真实 cue_id 和逐字 quote；\n"
        "- 只输出修正后的这些条目，整体结构仍需符合下面的 JSON Schema。\n\n"
        f"{_schema_block(schema)}\n"
        f"{_practice_context_block(practice_context)}\n"
        f"{body}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def build_compress_messages(
    cues: list[dict[str, Any]], index: int, total: int
) -> list[dict[str, str]]:
    user = (
        f"## 任务：长播客分段摘要（{index}/{total}）\n{COMPRESS_TASK.format(index=index, total=total)}\n\n"
        f"{_schema_block(COMPRESS_SCHEMA)}\n\n"
        f"{render_transcript(cues)}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
