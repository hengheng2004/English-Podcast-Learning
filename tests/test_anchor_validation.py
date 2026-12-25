from server.llm.validate import normalize_text, validate_module_output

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


def vocab(word="fluency", quote="fluency was about speed", cue_id="c003", **extra):
    item = {
        "word": word,
        "phonetic": "/ˈfluːənsi/",
        "pos": "n.",
        "meaning_zh": "流利",
        "meaning_en": "the ability to speak easily",
        "quote": quote,
        "cue_id": cue_id,
        "usage_note": "oral fluency",
        "exam_tag": "IELTS 高频",
    }
    item.update(extra)
    return item


def test_normalize_text_handles_case_space_and_typography():
    assert normalize_text("  Hello   WORLD  ") == "hello world"
    assert normalize_text("That’s  it") == "that's it"
    assert normalize_text("Ｆｌｕｅｎｃｙ") == "fluency"


def test_valid_item_gets_anchor_fields_and_id():
    result = validate_module_output("vocabulary", {"items": [vocab()]}, CUES, limit=20)
    assert result.invalid == []
    assert result.raw_count == 1
    item = result.content["items"][0]
    assert item["id"] == "vocab_001"
    assert item["anchor_verified"] is True
    assert item["cue_id"] == "c003"
    assert item["start_ms"] == 6500 and item["end_ms"] == 9000
    assert item["quote"] == "fluency was about speed"


def test_normalized_match_restores_exact_quote():
    item = vocab(quote="  FLUENCY   was about speed ", cue_id="c003")
    result = validate_module_output("vocabulary", {"items": [item]}, CUES, limit=20)
    assert result.content["items"][0]["quote"] == "fluency was about speed"
    assert result.content["items"][0]["anchor_verified"] is True


def test_quote_from_neighbor_cue_is_relocated():
    # cue_id is wrong by one cue, quote uniquely lives in c004 (±2 neighbourhood).
    item = vocab(word="get the hang of", quote="get the hang of it", cue_id="c003")
    result = validate_module_output("vocabulary", {"items": [item]}, CUES, limit=20)
    assert result.invalid == []
    item = result.content["items"][0]
    assert item["cue_id"] == "c004"
    assert item["start_ms"] == 9500 and item["end_ms"] == 12000
    assert item["anchor_verified"] is True


def test_quote_outside_neighborhood_is_dropped():
    # c001 -> c004 is 3 cues away, outside ±2.
    item = vocab(word="hang", quote="get the hang of it", cue_id="c001")
    result = validate_module_output("vocabulary", {"items": [item]}, CUES, limit=20)
    assert result.content["items"] == []
    assert len(result.invalid) == 1
    assert "未出现" in result.invalid[0]["reason"]


def test_ambiguous_neighbor_match_is_dropped():
    result = validate_module_output("vocabulary", {"items": [vocab(quote="to", cue_id="c005")]}, CUES, limit=20)
    assert result.content["items"] == []
    assert "多个" in result.invalid[0]["reason"]


def test_unknown_cue_id_is_dropped():
    result = validate_module_output("vocabulary", {"items": [vocab(cue_id="c999")]}, CUES, limit=20)
    assert result.content["items"] == []
    assert "不存在" in result.invalid[0]["reason"]


def test_missing_required_field_is_dropped_by_pydantic():
    item = vocab()
    del item["meaning_zh"]
    result = validate_module_output("vocabulary", {"items": [item]}, CUES, limit=20)
    assert result.content["items"] == []
    assert result.raw_count == 1
    assert "字段校验失败" in result.invalid[0]["reason"]


def test_dedupe_keeps_first_in_transcript_order_and_renumbers():
    items = [
        vocab(word="shadowing", quote="practice shadowing", cue_id="c002"),
        vocab(word="fluency", quote="fluency was about speed", cue_id="c003"),
        vocab(word="Fluency", quote="fluency was about", cue_id="c003"),  # duplicate (case-insensitive)
        vocab(word="point", quote="exactly my point", cue_id="c005"),
    ]
    result = validate_module_output("vocabulary", {"items": items}, CUES, limit=20)
    kept = result.content["items"]
    assert [i["word"] for i in kept] == ["shadowing", "fluency", "point"]
    assert [i["id"] for i in kept] == ["vocab_001", "vocab_002", "vocab_003"]
    assert result.duplicates == 1


def test_items_are_ordered_by_first_appearance_and_truncated_to_limit():
    items = [
        vocab(word="point", quote="exactly my point", cue_id="c005"),
        vocab(word="shadowing", quote="practice shadowing", cue_id="c002"),
    ]
    result = validate_module_output("vocabulary", {"items": items}, CUES, limit=1)
    assert [i["word"] for i in result.content["items"]] == ["shadowing"]
    assert result.content["items"][0]["id"] == "vocab_001"


def test_invalid_ratio_detection():
    items = [
        vocab(word="fluency", quote="fluency was about speed", cue_id="c003"),
        vocab(word="shadowing", quote="not in any cue", cue_id="c002"),
    ]
    result = validate_module_output("vocabulary", {"items": items}, CUES, limit=20)
    assert result.raw_count == 2 and len(result.invalid) == 1
    assert result.invalid_ratio == 0.5


def test_expressions_register_field_is_preserved():
    item = {
        "expression": "That's exactly my point",
        "literal": "这正是我的观点",
        "meaning_zh": "用来强烈赞同",
        "meaning_en": "used to strongly agree",
        "why_natural": "简短有力",
        "register": "spoken",
        "reuse_tip": "先复述对方观点",
        "quote": "That's exactly my point",
        "cue_id": "c005",
    }
    result = validate_module_output("expressions", {"items": [item]}, CUES, limit=12)
    kept = result.content["items"][0]
    assert kept["register"] == "spoken"
    assert kept["id"] == "expr_001"
    assert kept["anchor_verified"] is True


def test_missing_items_array_is_invalid():
    result = validate_module_output("phrases", {"data": []}, CUES, limit=15)
    assert result.content is None
    assert result.invalid[0]["reason"] == "输出缺少 items 数组"


def test_practice_uses_cue_without_quote():
    item = {
        "kind": "ielts_part3",
        "cue_id": "c003",
        "question_en": "Why do some people find fluency hard?",
        "question_zh": "为什么流利表达很难？",
        "target_expressions": ["fluency"],
        "sample_answer_en": "Many learners focus on speed instead of rhythm. " * 8,
        "tips_zh": "先回答再解释",
    }
    result = validate_module_output("practice", {"items": [item]}, CUES, limit=5)
    kept = result.content["items"][0]
    assert kept["id"] == "practice_001"
    assert kept["anchor_verified"] is True
    assert kept["start_ms"] == 6500

    bad = dict(item, cue_id="c999")
    result2 = validate_module_output("practice", {"items": [bad]}, CUES, limit=5)
    assert result2.content["items"] == []
    assert "不存在" in result2.invalid[0]["reason"]


def test_overview_sections_are_checked_swapped_and_dropped():
    raw = {
        "summary_zh": "本期讨论影子跟读。",
        "summary_en": "This episode is about shadowing.",
        "tags": ["shadowing", "Shadowing", "English"],
        "difficulty": {"cefr": "B2", "ielts_band": "6.5-7.0", "toefl": "80-95", "rationale_zh": "语速中等"},
        "sections": [
            {"title_zh": "开场", "title_en": "Intro", "cue_id_start": "c001", "cue_id_end": "c002"},
            {"title_zh": "倒置", "title_en": "Swapped", "cue_id_start": "c005", "cue_id_end": "c003"},
            {"title_zh": "无效", "title_en": "Bad", "cue_id_start": "c001", "cue_id_end": "c999"},
        ],
    }
    result = validate_module_output("overview", raw, CUES, limit=8)
    content = result.content
    assert len(result.invalid) == 1
    assert result.invalid[0]["index"] == 2
    assert content["tags"] == ["shadowing", "English"]
    sections = content["sections"]
    assert len(sections) == 2
    # swapped ids were normalised so start <= end
    assert sections[1]["cue_id_start"] == "c003" and sections[1]["cue_id_end"] == "c005"
    assert sections[1]["start_ms"] == 6500 and sections[1]["end_ms"] == 15000
    assert content["difficulty"]["cefr"] == "B2"


def test_overview_missing_fields_returns_none_content():
    result = validate_module_output("overview", {"summary_zh": "只有摘要"}, CUES, limit=8)
    assert result.content is None
    assert "字段校验失败" in result.invalid[0]["reason"]
