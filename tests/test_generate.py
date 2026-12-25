import json

import pytest

from server.llm.generate import (
    build_condensed_transcript,
    effective_limit,
    generate_module,
    group_cues_for_compression,
)
from server.llm.provider import LLMError, clear_probe_cache
from server.llm.schemas import module_output_schema
from server.llm.validate import practice_context_from_modules
from tests.mock_llm import MockLLM, chat_response, error_response

CUES = [
    {"id": "c001", "start_ms": 0, "end_ms": 2000, "text": "Welcome back to the Daily English Podcast."},
    {
        "id": "c002",
        "start_ms": 2500,
        "end_ms": 6000,
        "text": "Today we're talking about how to practice shadowing with real conversations.",
    },
    {
        "id": "c003",
        "start_ms": 6500,
        "end_ms": 9000,
        "text": "I used to think that fluency was about speed, but now I know it's about rhythm.",
    },
    {
        "id": "c004",
        "start_ms": 9500,
        "end_ms": 12000,
        "text": "Once you get the hang of it, shadowing feels like singing along to a song.",
    },
    {
        "id": "c005",
        "start_ms": 12500,
        "end_ms": 15000,
        "text": "That's exactly my point: listen, repeat, and record yourself.",
    },
]


def settings(**limits):
    prefs = {
        "auto_generate_all": True,
        "enabled_modules": {m: True for m in ("overview", "vocabulary", "phrases", "expressions", "hard_sentences", "culture", "practice")},
        "max_vocabulary": 20,
        "max_phrases": 15,
        "max_expressions": 12,
        "max_hard_sentences": 8,
        "max_culture": 6,
        "max_practice": 5,
    }
    prefs.update(limits)
    return {"note_prefs": prefs}


def vocab_item(word, quote, cue_id, **extra):
    item = {
        "word": word,
        "phonetic": "/x/",
        "pos": "n.",
        "meaning_zh": "释义",
        "meaning_en": "definition",
        "quote": quote,
        "cue_id": cue_id,
        "usage_note": "用法",
        "exam_tag": "",
    }
    item.update(extra)
    return item


@pytest.fixture()
def llm():
    holder = {}

    def start(responder):
        srv = MockLLM(responder)
        holder["srv"] = srv
        return srv

    clear_probe_cache()
    yield start
    clear_probe_cache()
    if "srv" in holder:
        holder["srv"].close()


def test_schema_shapes():
    vocab_schema = module_output_schema("vocabulary", 20)
    assert vocab_schema["properties"]["items"]["maxItems"] == 20
    overview_schema = module_output_schema("overview")
    assert "summary_zh" in overview_schema["properties"]
    assert overview_schema["additionalProperties"] is False
    culture_schema = module_output_schema("culture", 6)
    grounding = culture_schema["properties"]["items"]["items"]["properties"]["grounding"]
    assert grounding["enum"] == ["in_transcript", "external_knowledge"]


def test_effective_limit_reads_prefs_and_clamps():
    assert effective_limit("vocabulary", settings()) == 20
    assert effective_limit("vocabulary", settings(max_vocabulary=7)) == 7
    assert effective_limit("vocabulary", settings(max_vocabulary=0)) == 1
    assert effective_limit("overview", settings()) is None


def test_generate_vocabulary_drops_invalid_items_without_repair_below_threshold(llm):
    items = [
        vocab_item("shadowing", "practice shadowing", "c002"),
        vocab_item("fluency", "fluency was about speed", "c003"),
        vocab_item("rhythm", "it's about rhythm", "c003"),
        vocab_item("point", "exactly my point", "c005"),
        vocab_item("ghost", "not in the transcript at all", "c004"),  # 1/5 = 20% invalid
    ]
    srv = llm(lambda _b, _s: (200, None, chat_response(json.dumps({"items": items}))))
    result = generate_module(srv.profile(), "vocabulary", CUES, settings(), sleep=lambda _s: None)
    kept = result.content["items"]
    assert [i["word"] for i in kept] == ["shadowing", "fluency", "rhythm", "point"]
    assert [i["id"] for i in kept] == ["vocab_001", "vocab_002", "vocab_003", "vocab_004"]
    assert all(i["anchor_verified"] for i in kept)
    assert result.stats["repair_attempted"] is False
    assert result.stats["invalid"] == 1
    assert result.model == "mock-model"
    assert len(srv.requests) == 1
    # The user prompt embeds the schema and the numbered transcript.
    user_prompt = srv.requests[0]["body"]["messages"][1]["content"]
    assert "[c003 00:00:06.500–00:00:09.000] I used to think" in user_prompt
    assert "## 输出 JSON Schema" in user_prompt


def test_generate_repairs_when_invalid_ratio_exceeds_30_percent(llm):
    first_items = [
        vocab_item("fluency", "fluency was about speed", "c003"),
        vocab_item("bad1", "totally invented quote one", "c002"),
        vocab_item("bad2", "totally invented quote two", "c004"),
    ]
    repair_items = [
        vocab_item("hang", "get the hang of it", "c004"),
        vocab_item("point", "exactly my point", "c005"),
    ]

    def responder(body, _srv):
        user = body["messages"][-1]["content"]
        if "未通过校验的条目" in user:
            return 200, None, chat_response(json.dumps({"items": repair_items}))
        return 200, None, chat_response(json.dumps({"items": first_items}))

    srv = llm(responder)
    result = generate_module(srv.profile(), "vocabulary", CUES, settings(), sleep=lambda _s: None)
    kept = result.content["items"]
    assert [i["word"] for i in kept] == ["fluency", "hang", "point"]
    assert [i["id"] for i in kept] == ["vocab_001", "vocab_002", "vocab_003"]
    assert result.stats["repair_attempted"] is True
    assert result.stats["repair_kept"] == 2
    assert len(srv.requests) == 2
    repair_prompt = srv.requests[1]["body"]["messages"][1]["content"]
    assert "bad1" in repair_prompt and "未出现在" in repair_prompt
    assert "[c004 " in repair_prompt  # transcript included again


def test_generate_truncates_to_limit_and_renumbers_by_transcript_order(llm):
    items = [
        vocab_item("point", "exactly my point", "c005"),
        vocab_item("shadowing", "practice shadowing", "c002"),
        vocab_item("fluency", "fluency was about speed", "c003"),
    ]
    srv = llm(lambda _b, _s: (200, None, chat_response(json.dumps({"items": items}))))
    result = generate_module(srv.profile(), "vocabulary", CUES, settings(max_vocabulary=2), sleep=lambda _s: None)
    kept = result.content["items"]
    assert [i["word"] for i in kept] == ["shadowing", "fluency"]
    assert [i["id"] for i in kept] == ["vocab_001", "vocab_002"]


def test_generate_overview_and_repairs_bad_sections(llm):
    bad_overview = {
        "summary_zh": "摘要",
        "summary_en": "Summary",
        "tags": ["a"],
        "difficulty": {"cefr": "B2", "ielts_band": "6.5-7.0", "toefl": "80-95", "rationale_zh": "中等"},
        "sections": [
            {"title_zh": "开场", "title_en": "Intro", "cue_id_start": "c001", "cue_id_end": "c999"},
        ],
    }
    good_overview = {
        "summary_zh": "摘要",
        "summary_en": "Summary",
        "tags": ["shadowing"],
        "difficulty": {"cefr": "B2", "ielts_band": "6.5-7.0", "toefl": "80-95", "rationale_zh": "中等"},
        "sections": [
            {"title_zh": "开场", "title_en": "Intro", "cue_id_start": "c001", "cue_id_end": "c002"},
            {"title_zh": "方法", "title_en": "Method", "cue_id_start": "c003", "cue_id_end": "c005"},
        ],
    }

    def responder(body, _srv):
        if "请整体修正 overview" in body["messages"][-1]["content"]:
            return 200, None, chat_response(json.dumps(good_overview))
        return 200, None, chat_response(json.dumps(bad_overview))

    srv = llm(responder)
    result = generate_module(srv.profile(), "overview", CUES, settings(), sleep=lambda _s: None)
    assert [s["cue_id_start"] for s in result.content["sections"]] == ["c001", "c003"]
    assert result.content["sections"][1]["start_ms"] == 6500
    assert result.stats["repair_attempted"] is True
    assert len(srv.requests) == 2


def test_generate_practice_includes_available_expressions(llm):
    practice_item = {
        "kind": "ielts_part3",
        "cue_id": "c003",
        "question_en": "Why is rhythm important?",
        "question_zh": "为什么节奏重要？",
        "target_expressions": ["get the hang of it"],
        "sample_answer_en": "Rhythm matters because ... " * 10,
        "tips_zh": "先回答再解释",
    }
    srv = llm(lambda _b, _s: (200, None, chat_response(json.dumps({"items": [practice_item]}))))
    existing = {
        "vocabulary": {"items": [{"word": "fluency", "meaning_zh": "流利"}]},
        "phrases": {"items": [{"phrase": "get the hang of it", "meaning_zh": "掌握窍门"}]},
        "expressions": {"items": [{"expression": "That's exactly my point.", "meaning_zh": "正是我的意思"}]},
    }
    result = generate_module(
        srv.profile(), "practice", CUES, settings(), existing_modules=existing, sleep=lambda _s: None
    )
    assert result.content["items"][0]["id"] == "practice_001"
    assert result.content["items"][0]["anchor_verified"] is True
    prompt = srv.requests[0]["body"]["messages"][1]["content"]
    assert "本期已整理出的可复用表达" in prompt
    assert "get the hang of it" in prompt
    assert "That's exactly my point." in prompt


def test_practice_context_helper():
    lines = practice_context_from_modules(
        {
            "vocabulary": {"items": [{"word": "fluency", "meaning_zh": "流利"}]},
            "phrases": {"items": [{"phrase": "get the hang of it", "meaning_zh": "掌握"}]},
            "expressions": {"items": [{"expression": "My point exactly", "meaning_zh": "正是"}]},
        }
    )
    assert lines == [
        "word: fluency — 流利",
        "phrase: get the hang of it — 掌握",
        "expression: My point exactly — 正是",
    ]


def test_generate_works_in_text_mode_with_fenced_json(llm):
    items = [vocab_item("fluency", "fluency was about speed", "c003")]
    content = "好的，结果如下：\n```json\n" + json.dumps({"items": items}, ensure_ascii=False) + "\n```"

    def responder(body, _srv):
        assert "response_format" not in body
        return 200, None, chat_response(content)

    srv = llm(responder)
    result = generate_module(
        srv.profile(json_mode="text"), "vocabulary", CUES, settings(), sleep=lambda _s: None
    )
    assert len(result.content["items"]) == 1
    assert result.stats["mode"] == "text"


def test_generate_raises_when_llm_always_fails(llm):
    srv = llm(lambda _b, _s: (401, None, error_response("invalid key")))
    with pytest.raises(LLMError) as exc_info:
        generate_module(srv.profile(), "vocabulary", CUES, settings(), sleep=lambda _s: None)
    assert "API Key" in str(exc_info.value)
    assert len(srv.requests) == 1


def test_generate_raises_when_structure_never_valid(llm):
    garbage = {"note": "no items array"}

    def responder(_body, _srv):
        return 200, None, chat_response(json.dumps(garbage))

    srv = llm(responder)
    with pytest.raises(LLMError) as exc_info:
        generate_module(srv.profile(), "vocabulary", CUES, settings(), sleep=lambda _s: None)
    assert "生成失败" in str(exc_info.value)
    assert len(srv.requests) == 2  # first attempt + one repair round


def test_generate_keeps_verified_items_when_repair_returns_nothing(llm):
    garbage = {"items": [vocab_item("ghost", "not there", "c002")]}

    def responder(body, _srv):
        if "未通过校验的条目" in body["messages"][-1]["content"]:
            return 200, None, chat_response(json.dumps({"items": []}))
        return 200, None, chat_response(json.dumps(garbage))

    srv = llm(responder)
    result = generate_module(srv.profile(), "vocabulary", CUES, settings(), sleep=lambda _s: None)
    assert result.content == {"items": []}
    assert result.stats["repair_attempted"] is True


def test_text_mode_survives_unparseable_first_then_valid_repair(llm):
    items = [vocab_item("fluency", "fluency was about speed", "c003")]

    def responder(body, _srv):
        if len(body["messages"]) > 2:
            return 200, None, chat_response(json.dumps({"items": items}))
        return 200, None, chat_response("I cannot output JSON, sorry.")

    srv = llm(responder)
    result = generate_module(srv.profile(), "vocabulary", CUES, settings(), sleep=lambda _s: None)
    assert len(result.content["items"]) == 1


def test_group_cues_for_compression_and_condensed_transcript(llm):
    parts = group_cues_for_compression(CUES, max_chars=200)
    assert len(parts) >= 2
    assert [c["id"] for p in parts for c in p] == [c["id"] for c in CUES]

    def responder(body, _srv):
        user = body["messages"][-1]["content"]
        if "长播客分段摘要" in user:
            return 200, None, chat_response(
                json.dumps(
                    {
                        "summary_zh": "这一段讲影子跟读。",
                        "summary_en": "This part is about shadowing.",
                        "key_quotes": [
                            {"cue_id": "c003", "quote": "fluency was about speed"},
                            {"cue_id": "c003", "quote": "this quote is fake"},
                        ],
                    },
                    ensure_ascii=False,
                )
            )
        return 500, None, {"error": {"message": "unexpected"}}

    srv = llm(responder)
    condensed = build_condensed_transcript(srv.profile(), CUES, max_chars=200, sleep=lambda _s: None)
    text = condensed["text"]
    assert "长播客压缩版" in text
    assert "这一段讲影子跟读。" in text
    assert "[c003 00:00:06.500–00:00:09.000] fluency was about speed" in text
    assert "this quote is fake" not in text
    assert len(condensed["parts"]) == len(parts)
