#!/usr/bin/env python
"""本地演示用 Mock LLM（OpenAI 兼容 /chat/completions，不联网、不需要 API Key）。

它会读取 data/library/ 下最新的 cues.json，用真实字幕句子拼出结构合法的 7 模块笔记，
用于在没有配置真实 LLM 时体验完整流程（锚点校验、跳转、收藏等全部照常工作）。

用法：
    uv run python scripts/mock_llm_server.py --port 18081
然后在设置页新增 Profile：
    Base URL = http://127.0.0.1:18081/v1
    API Key  = 任意非空（例如 demo）
    模型名   = mock-demo
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("PODCAST_STUDY_DATA_DIR") or ROOT / "data")
MODULES = ("overview", "vocabulary", "phrases", "expressions", "hard_sentences", "culture", "practice")
MODULE_RE = re.compile(r"（(" + "|".join(MODULES) + r")）")


def load_cues() -> list[dict[str, Any]]:
    files = sorted(
        (DATA_DIR / "library").glob("*/cues.json"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        cues = doc.get("cues") or []
        if cues:
            return cues
    return []


def _fmt(ms: int) -> str:
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, milli = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{milli:03d}"


def find_anchor(cues: list[dict[str, Any]], needle: str) -> tuple[dict[str, Any], str] | None:
    """Find a cue containing needle (case-insensitive) and return the verbatim slice."""
    target = re.sub(r"\s+", " ", needle).strip().lower()
    for cue in cues:
        text = str(cue.get("text") or "")
        idx = text.lower().find(target)
        if idx >= 0:
            return cue, text[idx : idx + len(target)]
    return None


def build_overview(cues: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(cues)
    if n == 0:
        return {
            "summary_zh": "（Mock）还没有可用的字幕。",
            "summary_en": "(Mock) No captions available yet.",
            "tags": ["mock"],
            "difficulty": {"cefr": "B1", "ielts_band": "5.5-6.0", "toefl": "60-78", "rationale_zh": "示例"},
            "sections": [],
        }
    cuts = [cues[: max(1, n // 3)], cues[max(1, n // 3) : max(2, 2 * n // 3)], cues[max(2, 2 * n // 3) :]]
    titles = [
        ("开场与主题", "Welcome & topic"),
        ("什么是影子跟读", "What is shadowing"),
        ("节奏与练习建议", "Rhythm & practice"),
    ]
    sections = []
    for (zh, en), part in zip(titles, cuts):
        if not part:
            continue
        sections.append(
            {
                "title_zh": zh,
                "title_en": en,
                "cue_id_start": part[0]["id"],
                "cue_id_end": part[-1]["id"],
            }
        )
    return {
        "summary_zh": "本期是一段影子跟读入门示例：主持人先介绍今天的话题，再解释影子跟读的含义——听完一句后立刻复述，模仿说话者的节奏和语调；最后用一组短句示范并鼓励听众再试一次。",
        "summary_en": "This sample episode introduces shadowing: listening to a sentence and repeating it immediately while copying the speaker's rhythm and intonation.",
        "tags": ["shadowing", "English learning", "speaking practice"],
        "difficulty": {
            "cefr": "B1",
            "ielts_band": "5.5-6.0",
            "toefl": "60-78",
            "rationale_zh": "句子较短、语速适中，以日常学习场景词汇为主，适合影子跟读入门。",
        },
        "sections": sections,
    }


def build_items(module: str, cues: list[dict[str, Any]]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []

    def add(candidate_needle: str, builder) -> None:
        found = find_anchor(cues, candidate_needle)
        if not found:
            return
        cue, quote = found
        item = builder()
        item["quote"] = quote
        item["cue_id"] = cue["id"]
        items.append(item)

    if module == "vocabulary":
        defs = [
            ("shadowing", "/ˈʃædəʊɪŋ/", "n.", "影子跟读（法）", "a technique of repeating speech right after hearing it", "language learning technique", "IELTS 备考高频"),
            ("fluency", "/ˈfluːənsi/", "n.", "流利；流畅", "the ability to speak a language easily and well", "常见搭配：oral fluency / fluency in English", "IELTS/TOEFL 高频"),
            ("rhythm", "/ˈrɪðəm/", "n.", "节奏；韵律", "a regular pattern of sound", "speech rhythm 指话语的节奏感", "IELTS 高频"),
            ("intonation", "/ˌɪntəˈneɪʃn/", "n.", "语调", "the rise and fall of the voice in speaking", "copy the speaker's intonation", "语音学习常用"),
            ("immediately", "/ɪˈmiːdiətli/", "adv.", "立刻；马上", "at once; without delay", "repeat immediately 立刻复述", "高频副词"),
        ]
        for word, phonetic, pos, zh, en, usage, tag in defs:
            add(
                word,
                lambda word=word, phonetic=phonetic, pos=pos, zh=zh, en=en, usage=usage, tag=tag: {
                    "word": word,
                    "phonetic": phonetic,
                    "pos": pos,
                    "meaning_zh": zh,
                    "meaning_en": en,
                    "usage_note": usage,
                    "exam_tag": tag,
                },
            )
    elif module == "phrases":
        defs = [
            ("used to", "过去常常；曾经", "to have done something regularly in the past", "used to + 动词原形；否定为 didn't use to"),
            ("listening to", "听……", "paying attention to a sound", "listen to + 名词/代词，注意 to 不可省略"),
            ("one more time", "再来一次", "once again", "try it one more time / one more time 表再次尝试"),
            ("Great job", "干得好；太棒了", "well done (praise)", "口语中用来表扬对方做得好"),
            ("deal with", "处理；应对", "to take action to solve something", "后接名词或动名词"),
        ]
        for phrase, zh, en, usage in defs:
            add(
                phrase,
                lambda phrase=phrase, zh=zh, en=en, usage=usage: {
                    "phrase": phrase,
                    "meaning_zh": zh,
                    "meaning_en": en,
                    "usage_note": usage,
                },
            )
    elif module == "expressions":
        defs = [
            ("I used to think", "我过去以为……", "用来对比过去的想法与现在的认识，自然地引出观点变化。", "used to contrast a past belief with a present realization", "spoken", "先说出过去的误解，再用 but now I know ... 转折。"),
            ("Let's begin with", "让我们从……开始", "自然地开启示范或课程的第一个环节。", "used to start a lesson or demonstration", "neutral / spoken", "Let's begin with + 名词 / 动名词。"),
            ("Let's try it one more time", "我们再试一次", "用 Let's 邀请对方一起再练一遍，语气友好不施压。", "a friendly way to invite someone to repeat an activity", "spoken", "鼓励练习时很好用：Let's try it one more time."),
            ("Great job", "干得漂亮", "简短有力的表扬，适合在对方完成任务后立即给出反馈。", "short, warm praise after someone finishes a task", "spoken", "可用于结尾鼓励：Great job. / Great job on ..."),
        ]
        for expr, literal, zh, en, register, tip in defs:
            add(
                expr,
                lambda expr=expr, literal=literal, zh=zh, en=en, register=register, tip=tip: {
                    "expression": expr,
                    "literal": literal,
                    "meaning_zh": zh,
                    "meaning_en": en,
                    "why_natural": "简短、口语化，贴合当下情境，不显得生硬。",
                    "register": register,
                    "reuse_tip": tip,
                },
            )
    elif module == "hard_sentences":
        defs = [
            ("I used to think that fluency was about speed", "我曾经以为流利就是语速快，但现在我知道它关乎掌控。", "I (主语) used to think (谓语) that ... (宾语从句)", ["that fluency was about speed (宾语从句，说明过去想法)"], ["but now I know it's about control (并列转折句，表达现在的认识)"], "used to 表示过去的想法；that 引导宾语从句；后半句用 but now 引出转折。", "I used to think ..., but now I know ..."),
            ("Shadowing means listening to a sentence and repeating it immediately", "影子跟读是指听一句话并立刻复述出来，复制说话者的节奏和语调。", "Shadowing (主语) means (谓语) listening ... and repeating ... (动名词并列作宾语)", ["listening to a sentence (动名词短语作 means 的宾语)", "repeating it immediately (与 listening 并列的动名词短语)"], ["copying the speaker's rhythm and intonation (现在分词短语作伴随状语)"], "means 后接动名词；and 连接两个并列的动名词短语；逗号后的 copying 进一步补充说明跟读的方式。", "X means doing A and doing B, ...ing ..."),
            ("Today we're talking about how to practice shadowing", "今天我们来聊聊如何练习影子跟读。", "we (主语) are talking about (谓语) how to practice shadowing (宾语)", ["how to practice shadowing (疑问词 + 不定式作宾语)"], ["with real conversations (介词短语修饰 shadowing)"], "talk about 后接“疑问词 + 不定式”结构；with 短语说明练习所用的材料。", "talk about how to + 动词 ..."),
        ]
        for needle, zh, main, clauses, modifiers, breakdown, pattern in defs:
            add(
                needle,
                lambda zh=zh, main=main, clauses=clauses, modifiers=modifiers, breakdown=breakdown, pattern=pattern: {
                    "translation_zh": zh,
                    "structure": {"main_clause": main, "clauses": clauses, "modifiers": modifiers},
                    "breakdown_zh": breakdown,
                    "pattern_to_reuse": pattern,
                },
            )
    elif module == "culture":
        defs = [
            ("Shadowing means", "影子跟读法 Shadowing", "in_transcript", "影子跟读是外语学习中常用的口语练习法：听到母语者说完一句后，尽量同步或立刻复述，模仿其语音、语调与节奏。", "Shadowing is a language-learning technique where learners repeat speech as soon as they hear it, imitating rhythm and intonation.", "理解 shadowing 的定义是听懂本期学习方法的基础。", ["shadowing", "repeat", "rhythm", "intonation"]),
            ("Great job", "英语课堂式鼓励语", "in_transcript", "在英语教学和播客中，主持人常用 “Great job.” 这类简短表扬来营造轻松的练习氛围。", "Teachers and hosts often use short praise such as 'Great job.' to keep learners relaxed and motivated.", "听懂鼓励语有助于跟上练习节奏，也可以直接用于自己的口语反馈。", ["praise", "encouragement"]),
        ]
        for needle, title, grounding, bg_zh, bg_en, why, terms in defs:
            add(
                needle,
                lambda title=title, grounding=grounding, bg_zh=bg_zh, bg_en=bg_en, why=why, terms=terms: {
                    "title": title,
                    "grounding": grounding,
                    "background_zh": bg_zh,
                    "background_en": bg_en,
                    "why_it_matters_zh": why,
                    "related_terms": terms,
                },
            )
    elif module == "practice":
        base = find_anchor(cues, "shadowing") or find_anchor(cues, "fluency")
        if base:
            cue, _ = base
            items.append(
                {
                    "kind": "retell",
                    "cue_id": cue["id"],
                    "question_en": "Retell in your own words what shadowing is and how to practice it.",
                    "question_zh": "用你自己的话复述什么是影子跟读，以及如何练习。",
                    "target_expressions": ["shadowing", "listening to", "one more time"],
                    "sample_answer_en": "Shadowing means listening to a sentence and repeating it immediately, copying the speaker's rhythm and intonation. To practice, choose a short audio clip and listen to one sentence carefully. Then pause and repeat it, trying to match the speaker's speed and melody. At first, I may feel it is hard, but if I try it one more time, it becomes easier. I think shadowing is a great way to build fluency and confidence in speaking English.",
                    "tips_zh": "先给定义（means listening to ... and repeating ...），再给练习步骤（choose, listen, pause, repeat），最后说感受与好处。",
                }
            )
            items.append(
                {
                    "kind": "ielts_part3",
                    "cue_id": cue["id"],
                    "question_en": "Why do some learners think fluency is about speed rather than control?",
                    "question_zh": "为什么有些学习者认为流利就是语速快，而不是掌控力？",
                    "target_expressions": ["fluency", "rhythm", "I used to think"],
                    "sample_answer_en": "I used to think that fluency was all about speed, but now I know it is really about control. Many learners feel nervous when they speak, so they try to talk as fast as possible. However, speaking quickly without rhythm or intonation can make them hard to understand. In my opinion, good speakers control their pace and use pauses naturally. That is why shadowing is so useful: it trains us to copy rhythm and intonation instead of just rushing through words.",
                    "tips_zh": "先回应问题（I used to think ... but now I know ...），解释原因（nervous → speak fast），再举例说明节奏与语调的重要性，最后回扣 shadowing。",
                }
            )
    return {"items": items}


def _section_after(text: str, prefix: str) -> str:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(prefix):
            out: list[str] = []
            for nxt in lines[i + 1 :]:
                if nxt.startswith("## "):
                    break
                if nxt.strip():
                    out.append(nxt.strip())
            return " ".join(out).strip()
    return ""


def build_custom_item(user_text: str, module: str) -> dict[str, Any]:
    """Answer selection-mode single-item prompts with a minimal valid object."""
    selected = _section_after(user_text, "## 用户选中片段")
    full = _section_after(user_text, "## 所在完整句")
    cue_match = re.search(r"cue_id\s*=\s*([A-Za-z0-9_]+)", user_text)
    cue_id = cue_match.group(1) if cue_match else "c001"
    words = re.findall(r"[A-Za-z][A-Za-z'’\-]*", selected) or re.findall(r"[A-Za-z][A-Za-z'’\-]*", full)
    if module == "vocabulary":
        word = max(words, key=len) if words else "word"
        return {
            "word": word,
            "phonetic": "",
            "pos": "n.",
            "meaning_zh": f"（Mock）{word} 的中文释义",
            "meaning_en": f"(Mock) an English definition of {word}",
            "quote": selected,
            "cue_id": cue_id,
            "usage_note": "（Mock）常见搭配与用法提示",
            "exam_tag": "IELTS 高频",
        }
    if module == "phrases":
        parts = selected.split()[:6] or full.split()[:3] or ["phrase"]
        phrase = " ".join(parts).strip(".,!?;:\"'“”")
        return {
            "phrase": phrase,
            "meaning_zh": "（Mock）短语释义",
            "meaning_en": "(Mock) phrase definition",
            "quote": selected,
            "cue_id": cue_id,
            "usage_note": "（Mock）使用场景与后接成分",
        }
    if module == "expressions":
        parts = selected.split()[:8] or full.split()[:4] or ["expression"]
        expression = " ".join(parts).strip(".,!?;:\"'“”")
        return {
            "expression": expression,
            "literal": "（Mock）字面意思",
            "meaning_zh": "（Mock）实际含义与使用场合",
            "meaning_en": "(Mock) meaning and usage",
            "why_natural": "（Mock）简短自然、贴合语境。",
            "register": "spoken",
            "reuse_tip": "（Mock）把关键结构换掉即可复用。",
            "quote": selected,
            "cue_id": cue_id,
        }
    # hard_sentences
    return {
        "quote": full or selected,
        "cue_id": cue_id,
        "translation_zh": f"（Mock）{full or selected} 的中文翻译",
        "structure": {
            "main_clause": full or selected,
            "clauses": ["（Mock）从句/非谓语结构说明"],
            "modifiers": ["（Mock）修饰成分说明"],
        },
        "breakdown_zh": "（Mock）语法拆解与理解要点。",
        "pattern_to_reuse": "（Mock）可复用句型框架",
    }


MOCK_TRANSLATIONS = {
    "welcome back to the daily english podcast.": "欢迎回到每日英语播客。",
    "today we're talking about how to practice shadowing with real conversations.": "今天我们来聊聊如何用真实对话练习影子跟读。",
    "shadowing means listening to a sentence and repeating it immediately,": "影子跟读是指听一句话并立刻复述，",
    "copying the speaker's rhythm and intonation.": "模仿说话者的节奏和语调。",
    "let's begin with a short example.": "我们先从一个简短的例子开始。",
    "i used to think that fluency was about speed,": "我曾经以为流利就是语速快，",
    "but now i know it's about control.": "但现在我知道它关乎掌控。",
    "great job.": "干得漂亮！",
    "let's try it one more time.": "我们再试一次。",
    "one more time": "再来一次。",
    "a short example": "一个简短的例子。",
    "short example": "简短的例子。",
    "real conversations": "真实对话。",
    "but now i know": "但现在我知道",
    "great": "干得漂亮！",
}


def build_translation(user_text: str) -> dict[str, Any]:
    body = _section_after(user_text, "## 选中原文")
    original = body.split("所在完整句（仅供理解语境）")[0].strip()
    key = re.sub(r"\s+", " ", original).strip().lower()
    translation = MOCK_TRANSLATIONS.get(key) or f"（示例译文）{original}"
    return {"translation": translation}


def build_digest(cues: list[dict[str, Any]], user_text: str) -> dict[str, Any]:
    quotes = []
    for cue in cues[:1] + cues[-1:]:
        quotes.append({"cue_id": cue["id"], "quote": cue["text"][: max(8, min(len(cue["text"]), 60))]})
    return {
        "summary_zh": "（Mock）长播客分段摘要：本段围绕英语学习与影子跟读展开。",
        "summary_en": "(Mock) This part is about English learning and shadowing.",
        "key_quotes": quotes,
    }


def respond(body: dict[str, Any]) -> dict[str, Any]:
    messages = body.get("messages") or []
    user_text = ""
    for message in reversed(messages):
        if message.get("role") == "user":
            user_text = str(message.get("content") or "")
            break
    cues = load_cues()
    if "## 选中原文" in user_text[:800]:
        content = build_translation(user_text)
    elif "基于用户选中的原文生成一条" in user_text[:600]:
        match = MODULE_RE.search(user_text[:400])
        module = match.group(1) if match else "vocabulary"
        content = build_custom_item(user_text, module)
    elif "长播客分段摘要" in user_text[:400]:
        content = build_digest(cues, user_text)
    else:
        match = MODULE_RE.search(user_text[:300])
        module = match.group(1) if match else "overview"
        content = build_overview(cues) if module == "overview" else build_items(module, cues)
    return {
        "id": f"chatcmpl-mock-{int(time.time() * 1000)}",
        "object": "chat.completion",
        "model": body.get("model") or "mock-demo",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(content, ensure_ascii=False)},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": len(user_text) // 4, "completion_tokens": 200, "total_tokens": len(user_text) // 4 + 200},
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        print(f"[mock-llm] {self.address_string()} {fmt % args}", flush=True)

    def _send(self, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send(200, {"object": "list", "data": [{"id": "mock-demo", "object": "model"}]})
        else:
            self._send(200, {"ok": True, "service": "podcast-study mock llm"})

    def do_POST(self) -> None:  # noqa: N802
        if not self.path.rstrip("/").endswith("/chat/completions"):
            self._send(404, {"error": {"message": "only /v1/chat/completions is implemented"}})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except ValueError:
            self._send(400, {"error": {"message": "invalid JSON body"}})
            return
        user_text = ""
        for message in reversed(body.get("messages") or []):
            if message.get("role") == "user":
                user_text = str(message.get("content") or "")
                break
        # Plain connectivity probe (设置页「测试连接」): answer without notes payload.
        if len(user_text) < 80 and "转写稿" not in user_text and "JSON" not in user_text.upper():
            self._send(
                200,
                {
                    "id": "chatcmpl-mock-probe",
                    "object": "chat.completion",
                    "model": body.get("model") or "mock-demo",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 8, "completion_tokens": 1, "total_tokens": 9},
                },
            )
            return
        self._send(200, respond(body))


def main() -> int:
    parser = argparse.ArgumentParser(description="Podcast Study 演示用 Mock LLM（OpenAI 兼容）")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18081)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Mock LLM listening on http://{args.host}:{args.port}/v1  (Base URL)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
