from server.transcription.cues import (
    CueOptions,
    build_cues,
    cues_document,
    ends_clause,
    ends_sentence,
    join_tokens,
    unit_weight,
)
from server.transcription.schema import TRANSCRIPT_SCHEMA, Transcript


def tx(words, **kwargs):
    """Build a transcript from (text, start, end) tuples."""
    return Transcript.from_dict(
        {
            "schema": TRANSCRIPT_SCHEMA,
            "backend": "test",
            "model": "fake",
            "audio_path": "/tmp/a.wav",
            "segments": [
                {
                    "start_ms": words[0][1],
                    "end_ms": words[-1][2],
                    "text": " ".join(w[0] for w in words),
                    "words": [
                        {"text": t, "start_ms": s, "end_ms": e} for t, s, e in words
                    ],
                }
            ],
        }
    )


def texts(cues):
    return [cue.text for cue in cues]


def test_sentence_punctuation_and_pause_split():
    words = [
        ("Welcome", 0, 480),
        ("back", 480, 660),
        ("to", 660, 780),
        ("the", 780, 900),
        ("Daily", 900, 1200),
        ("English", 1200, 1440),
        ("podcast.", 1440, 2340),
        ("Today", 2500, 2800),  # gap 160ms, but previous word ends a sentence
        ("we", 2800, 2900),
        ("begin.", 2900, 3200),
    ]
    cues = build_cues(tx(words))
    assert texts(cues) == [
        "Welcome back to the Daily English podcast.",
        "Today we begin.",
    ]
    assert cues[0].start_ms == 0 and cues[0].end_ms == 2340
    assert [c.index for c in cues] == [1, 2]


def test_v1_title_abbreviation_does_not_split_sentence():
    words = [
        ("Dr.", 0, 180),
        ("Smith", 200, 400),
        ("went", 400, 600),
        ("home.", 600, 900),
    ]
    cues = build_cues(tx(words))
    assert texts(cues) == ["Dr. Smith went home."]


def test_pause_gap_forces_break_before_sentence_end():
    words = [("Hello", 0, 400), ("world", 500, 900), ("again", 2000, 2400)]
    cues = build_cues(tx(words), CueOptions(pause_ms=600))
    assert texts(cues) == ["Hello world", "again"]


def test_max_units_splits_without_punctuation():
    words = [(w, i * 200, i * 200 + 100) for i, w in enumerate("a b c d e".split())]
    cues = build_cues(tx(words), CueOptions(max_units=3))
    assert texts(cues) == ["a b c", "d e"]


def test_max_duration_splits():
    words = [("one", 0, 400), ("two", 400, 800), ("three", 800, 1200), ("four", 1200, 1600)]
    cues = build_cues(tx(words), CueOptions(max_duration_ms=900))
    assert texts(cues) == ["one two", "three four"]


def test_clause_break_only_after_minimum_size():
    words = [
        ("one", 0, 100),
        ("two", 100, 200),
        ("three", 200, 300),
        ("four,", 300, 400),
        ("five", 400, 500),
        ("six", 500, 600),
    ]
    # "four," is a clause boundary, but cue has only 4 units < 8 -> keep going.
    assert texts(build_cues(tx(words), CueOptions())) == ["one two three four, five six"]
    cues = build_cues(tx(words), CueOptions(clause_break_min_units=4))
    assert texts(cues) == ["one two three four,", "five six"]


def test_chinese_join_and_punctuation_token():
    words = [
        ("欢", 0, 150),
        ("迎", 150, 300),
        ("回", 300, 450),
        ("到", 450, 600),
        ("。", 600, 700),
        ("今", 700, 800),
        ("天", 800, 950),
    ]
    cues = build_cues(tx(words))
    assert texts(cues) == ["欢迎回到。", "今天"]
    assert cues[0].end_ms == 700


def test_cjk_weight_means_32_chars_fit_default_budget():
    chars = [("字", i * 60, i * 60 + 50) for i in range(40)]
    cues = build_cues(tx(chars))
    assert [len(c.text) for c in cues] == [32, 8]


def test_segment_without_words_becomes_single_cue():
    transcript = Transcript.from_dict(
        {
            "schema": TRANSCRIPT_SCHEMA,
            "backend": "test",
            "model": "fake",
            "segments": [{"start_ms": 1000, "end_ms": 2500, "text": "No word timings here."}],
        }
    )
    cues = build_cues(transcript)
    assert texts(cues) == ["No word timings here."]
    assert cues[0].start_ms == 1000 and cues[0].end_ms == 2500


def test_join_tokens_spacing_rules():
    assert join_tokens(["Hello", ",", "world", "!"]) == "Hello, world!"
    assert join_tokens(["你", "好", "，", "world"]) == "你好，world"
    assert join_tokens(["a", "b"]) == "a b"
    assert join_tokens(["Hello", "(", "world", ")"]) == "Hello (world)"


def test_classifiers():
    assert ends_sentence("done.")
    assert ends_sentence("done.\"")
    assert not ends_sentence("done,")
    assert not ends_sentence("Dr.")
    assert not ends_sentence("Dr.", "Smith")
    assert not ends_sentence("p.m.", "tomorrow")
    assert ends_sentence("p.m.", "She")
    assert ends_clause("first,")
    assert not ends_clause("first")
    assert unit_weight("hello") == 1.0
    assert unit_weight("你") == 0.5
    assert unit_weight("AI") == 1.0


def test_cues_document_shape():
    transcript = tx([("Hello", 0, 100), ("world.", 100, 200)])
    cues = build_cues(transcript)
    doc = cues_document(cues, transcript, CueOptions())
    assert doc["schema"] == "shadow.cues.v1"
    assert doc["cue_count"] == 1
    assert doc["cues"][0]["duration_ms"] == 200
    assert doc["source"]["backend"] == "test"
