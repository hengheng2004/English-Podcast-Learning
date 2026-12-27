from server.transcription.backends.qwen3 import (
    _Token,
    attach_display_text,
    group_tokens,
    language_from_locale,
)


def test_language_from_locale():
    assert language_from_locale("en-US") == "English"
    assert language_from_locale("en-GB") == "English"
    assert language_from_locale("zh-CN") == "Chinese"
    assert language_from_locale("zh_TW") == "Chinese"
    assert language_from_locale("yue-CN") == "Chinese"
    assert language_from_locale("auto") is None
    assert language_from_locale(None) is None


def test_attach_punctuation_english():
    text = "Welcome back to the Podcast. Today we're talking."
    tokens = [
        _Token("Welcome", 0, 400),
        _Token("back", 400, 640),
        _Token("to", 640, 720),
        _Token("the", 720, 880),
        _Token("Podcast", 880, 1200),
        _Token("Today", 1300, 1600),
        _Token("we're", 1600, 1800),
        _Token("talking", 1800, 2200),
    ]
    out, cursor = attach_display_text(text, tokens)
    assert [t.text for t in out] == [
        "Welcome",
        "back",
        "to",
        "the",
        "Podcast.",
        "Today",
        "we're",
        "talking.",
    ]
    assert cursor == len(text)
    assert out[0].start_ms == 0 and out[-1].end_ms == 2200


def test_attach_punctuation_chinese_and_missing_token():
    text = "欢迎回到播客。今天聊一聊。"
    tokens = [
        _Token("欢", 0, 200),
        _Token("迎", 200, 400),
        _Token("回", 400, 600),
        _Token("到", 600, 800),
        _Token("播", 800, 1000),
        _Token("客", 1000, 1200),
        _Token("今", 1300, 1500),
        _Token("天", 1500, 1700),
        _Token("不存在", 1700, 1800),
        _Token("聊", 1800, 2000),
        _Token("一", 2000, 2100),
        _Token("聊", 2100, 2300),
    ]
    out, _ = attach_display_text(text, tokens)
    assert [t.text for t in out] == [
        "欢", "迎", "回", "到", "播", "客。", "今", "天", "聊", "一", "聊。",
    ]
    assert out[5].text == "客。"
    assert out[-1].text == "聊。"
    # "不存在" is not in full_text (aligner noise) → dropped instead of injecting text.
    assert all(t.text != "不存在" for t in out)


def test_group_tokens_sentence_and_pause():
    tokens = [
        _Token("Hello", 0, 400),
        _Token("world.", 400, 900),
        _Token("Next", 1000, 1300),
        _Token("part", 1300, 1600),
        _Token("after", 2600, 2900),
    ]
    segments = group_tokens(tokens, pause_ms=800)
    assert [s["text"] for s in segments] == ["Hello world.", "Next part", "after"]
    assert segments[0]["start_ms"] == 0 and segments[0]["end_ms"] == 900
    assert segments[1]["words"][0]["text"] == "Next"
