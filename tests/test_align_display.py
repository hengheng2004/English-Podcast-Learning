from server.transcription.backends.qwen3 import _Token, attach_display_text


def _tokens(texts, step_ms=200):
    out = []
    t = 0
    for text in texts:
        out.append(_Token(text=text, start_ms=t, end_ms=t + step_ms - 20))
        t += step_ms
    return out


def _norm(s):
    return "".join(ch.lower() for ch in s if ch.isalnum())


def test_concatenated_aligner_tokens_are_restored_from_full_text():
    """Reproduces the BBC cue #120 failure: aligner tokens like onif/20/twentysix."""
    text = (
        "But hold on—if CRS 2.0 doesn't fully kick in for places like Hong Kong "
        "until 2028, why was there this massive 24 billion dollar panic payout right "
        "now in the fall of 2026?"
    )
    raw = [
        "But", "hold", "onif", "CRS", "20", "doesn't", "fully", "kick", "in", "for",
        "places", "like", "Hong", "Kong", "until", "2028", "why", "was", "there",
        "this", "massive", "24", "billion", "dollar", "panic", "payout", "right",
        "now", "in", "the", "fall", "of", "2026",
    ]
    out, cursor = attach_display_text(text, _tokens(raw))
    assert cursor == len(text)
    assert [t.text for t in out] == [
        "But", "hold", "on—if", "CRS", "2.0", "doesn't", "fully", "kick", "in", "for",
        "places", "like", "Hong", "Kong", "until", "2028,", "why", "was", "there",
        "this", "massive", "24", "billion", "dollar", "panic", "payout", "right",
        "now", "in", "the", "fall", "of", "2026?",
    ]
    assert max(len(t.text) for t in out) <= 20
    assert _norm("".join(t.text for t in out)) == _norm(text)
    # No text duplication: every word in the output appears exactly once.
    words = [w for t in out for w in t.text.split()]
    assert len(words) == len(raw)
    assert sum(1 for t in out if t.text == "2028,") == 1


def test_concatenated_compound_tokens():
    text = "Twenty-One is the ninety-day rule, introduced in twenty twenty-six as a two-pronged plan."
    raw = [
        "TwentyOne", "is", "the", "ninetyday", "rule", "introduced", "in", "twenty",
        "twentysix", "as", "a", "twopronged", "plan",
    ]
    out, _ = attach_display_text(text, _tokens(raw))
    assert [t.text for t in out] == [
        "Twenty-One", "is", "the", "ninety-day", "rule,", "introduced", "in", "twenty",
        "twenty-six", "as", "a", "two-pronged", "plan.",
    ]


def test_numeric_token_matching_respects_word_boundaries():
    # Raw aligner token "20" means "2.0" here and must not match inside "2028".
    text = "Code 2028 ships with version 2.0 today."
    raw = ["Code", "ships", "with", "version", "20", "today"]
    out, _ = attach_display_text(text, _tokens(raw))
    assert [t.text for t in out] == ["Code", "2028", "ships", "with", "version", "2.0", "today."]
    assert _norm("".join(t.text for t in out)) == _norm(text)
    # The missing word "2028" gets times interpolated between Code and ships.
    assert out[1].start_ms >= out[0].end_ms and out[1].end_ms <= out[2].start_ms


def test_missing_aligner_words_are_inserted_with_interpolated_times():
    text = "Hello brave new world."
    tokens = [
        _Token("Hello", 0, 200),
        _Token("world", 1000, 1400),
    ]
    out, _ = attach_display_text(text, tokens)
    assert [t.text for t in out] == ["Hello", "brave", "new", "world."]
    times = [(t.start_ms, t.end_ms) for t in out]
    assert times[0] == (0, 200) and times[-1] == (1000, 1400)
    for start, end in times[1:-1]:
        assert 200 <= start < end <= 1000
    assert times[1][0] <= times[2][0]


def test_extra_aligner_tokens_not_in_full_text_are_dropped():
    text = "Hello world."
    tokens = [
        _Token("Hello", 0, 300),
        _Token("garbage", 300, 400),
        _Token("world", 500, 900),
    ]
    out, _ = attach_display_text(text, tokens)
    assert [t.text for t in out] == ["Hello", "world."]
    assert _norm("".join(t.text for t in out)) == _norm(text)


def test_repeated_prefix_punctuation_and_quotes_are_kept_on_their_own_token():
    text = "“Go home,” she said. Then silence!"
    raw = ["Go", "home", "she", "said", "Then", "silence"]
    out, _ = attach_display_text(text, _tokens(raw))
    assert [t.text for t in out] == ["“Go", "home,”", "she", "said.", "Then", "silence!"]
    assert _norm("".join(t.text for t in out)) == _norm(text)


def test_empty_inputs():
    assert attach_display_text("", [_Token("x", 0, 10)]) == ([], 0)
    assert attach_display_text("Hello.", []) == ([], 0)
    # No usable aligner tokens: full_text words are still emitted with estimated times.
    out, cursor = attach_display_text("Hello.", [_Token("!!!", 0, 10), _Token("...", 10, 20)])
    assert [t.text for t in out] == ["Hello."]
    assert cursor == len("Hello.")
    assert out[0].end_ms > out[0].start_ms
