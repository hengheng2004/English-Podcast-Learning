import pytest

from server.pipeline.postprocess import build_cues_document, cue_build_config_from_settings
from server.transcription.cues import (
    CueOptions,
    SentenceCueOptions,
    build_cues_v2,
    cues_document,
)
from server.transcription.schema import TRANSCRIPT_SCHEMA, Transcript


def tx(words, segments=None):
    """Build a transcript from (text, start_ms, end_ms) tuples (one segment unless given)."""
    if segments is None:
        segments = [
            {
                "start_ms": words[0][1],
                "end_ms": words[-1][2],
                "text": " ".join(w[0] for w in words),
                "words": [{"text": t, "start_ms": s, "end_ms": e} for t, s, e in words],
            }
        ]
    return Transcript.from_dict(
        {
            "schema": TRANSCRIPT_SCHEMA,
            "backend": "test",
            "model": "fake",
            "audio_path": "/tmp/a.wav",
            "segments": segments,
        }
    )


def words_from_sentence(text, start=0, per_word=200):
    out = []
    for i, token in enumerate(text.split()):
        s = start + i * per_word
        out.append((token, s, s + per_word - 20))
    return out


def texts(cues):
    return [cue.text for cue in cues]


def test_complete_sentences_become_one_cue_each():
    words = words_from_sentence("Welcome back to the show. Today we talk about shadowing.", start=0)
    cues = build_cues_v2(tx(words))
    assert texts(cues) == [
        "Welcome back to the show.",
        "Today we talk about shadowing.",
    ]
    assert cues[0].start_ms == 0 and cues[0].end_ms == 5 * 200 - 20
    assert [cue.index for cue in cues] == [1, 2]


def test_fragmented_words_are_merged_into_one_sentence():
    # Old v1 would split at pauses / word budgets; v2 keeps the whole sentence together.
    words = [
        ("He", 0, 150),
        ("explicitly", 150, 400),
        ("noted", 400, 600),
        ("that", 600, 700),
        ("while", 850, 1000),  # small pause, still same sentence
        ("hard", 1000, 1150),
        ("skills", 1150, 1350),
        ("you", 1350, 1450),
        ("know,", 1450, 1600),
        ("knowing", 1600, 1900),
        ("how", 1900, 2000),
        ("to", 2000, 2050),
        ("code,", 2050, 2350),
        ("understanding", 2350, 2650),
        ("the", 2650, 2700),
        ("financial", 2700, 2950),
        ("models,", 2950, 3200),
        ("those", 3200, 3350),
        ("are", 3350, 3450),
        ("obvious", 3450, 3700),
        ("prerequisites.", 3700, 4100),
    ]
    cues = build_cues_v2(tx(words))
    assert len(cues) == 1
    assert cues[0].text.endswith("prerequisites.")
    assert len(cues[0].words) == len(words)


def test_long_sentence_splits_at_clause_punctuation():
    text = "He explicitly noted that while hard skills you know, knowing how to code, understanding the financial models, those are obvious prerequisites."
    cues = build_cues_v2(tx(words_from_sentence(text)), SentenceCueOptions(max_units=16))
    assert len(cues) == 2
    assert texts(cues) == [
        "He explicitly noted that while hard skills you know,",
        "knowing how to code, understanding the financial models, those are obvious prerequisites.",
    ]


def test_long_sentence_prefers_conjunction_when_no_punctuation():
    text = "We wanted to go outside but the weather was terrible and everyone stayed home with their books."
    cues = build_cues_v2(
        tx(words_from_sentence(text)),
        SentenceCueOptions(max_units=10, min_piece_units=4),
    )
    assert len(cues) == 2
    assert texts(cues) == [
        "We wanted to go outside but the weather was terrible",
        "and everyone stayed home with their books.",
    ]


def test_short_complete_sentence_is_kept_and_not_merged_with_next():
    words = words_from_sentence("That is what really matters. It is simple.")
    cues = build_cues_v2(tx(words), SentenceCueOptions(min_piece_units=5))
    assert texts(cues) == ["That is what really matters.", "It is simple."]


def test_unpunctuated_speech_splits_only_at_long_pause():
    base = [
        ("we", 0, 100),
        ("practice", 100, 400),
        ("together", 400, 700),
        ("and", 700, 800),
        ("it", 800, 900),
        ("works", 900, 1200),
    ]
    # 200 ms gap: stays one sentence/cue
    near = base + [("every", 1400, 1600), ("day", 1600, 1800)]
    assert len(build_cues_v2(tx(near))) == 1
    # 1500 ms gap: soft sentence boundary
    far = base + [("every", 2700, 2900), ("day", 2900, 3100)]
    cues = build_cues_v2(tx(far))
    assert texts(cues) == ["we practice together and it works", "every day"]


def test_max_duration_splits_slow_sentence():
    words = [(f"word{i}", i * 900, i * 900 + 800) for i in range(6)]
    cues = build_cues_v2(tx(words), SentenceCueOptions(max_duration_ms=3000, clause_pause_ms=300))
    assert len(cues) == 2
    assert all((cue.end_ms - cue.start_ms) <= 3000 for cue in cues)
    assert texts(cues) == ["word0 word1 word2", "word3 word4 word5"]


def test_cjk_units_and_punctuation():
    words = [
        ("今天", 0, 200),
        ("我们", 200, 400),
        ("聊聊", 400, 600),
        ("影子", 600, 800),
        ("跟读", 800, 1000),
        ("，", 1000, 1050),
        ("因为", 1050, 1250),
        ("它", 1250, 1350),
        ("能", 1350, 1450),
        ("提升", 1450, 1650),
        ("口语", 1650, 1850),
        ("。", 1850, 1900),
    ]
    cues = build_cues_v2(
        tx(words),
        SentenceCueOptions(max_units=5, min_piece_units=3),
    )
    assert texts(cues) == ["今天我们聊聊影子跟读，", "因为它能提升口语。"]
    assert all(cue.end_ms >= cue.start_ms for cue in cues)


def test_no_boundary_long_run_hard_splits_balanced():
    words = [(f"w{i}", i * 100, i * 100 + 80) for i in range(31)]
    cues = build_cues_v2(tx(words), SentenceCueOptions(max_units=30, min_piece_units=5))
    assert len(cues) == 2
    assert [len(cue.words) for cue in cues] == [15, 16]


def test_single_huge_token_does_not_loop():
    words = [("supercalifragilisticexpialidocious", 0, 20000)]
    cues = build_cues_v2(tx(words), SentenceCueOptions(max_duration_ms=3000))
    assert texts(cues) == ["supercalifragilisticexpialidocious"]


def test_closing_quote_and_standalone_punctuation_tokens_end_sentences():
    words = [
        ("He", 0, 100),
        ("said,", 100, 250),
        ("“Go", 250, 400),
        ("home.”", 400, 700),
        ("She", 900, 1100),
        ("left", 1100, 1300),
        ("!", 1300, 1350),
        ("Then", 1500, 1650),
        ("silence", 1650, 1900),
        (".", 1900, 1950),
    ]
    cues = build_cues_v2(tx(words))
    assert texts(cues) == ["He said, “Go home.”", "She left!", "Then silence."]
    assert len(cues) == 3


def test_title_abbreviation_does_not_split_sentence():
    words = words_from_sentence("Dr. Smith went home. He was tired.")
    cues = build_cues_v2(tx(words))
    assert texts(cues) == ["Dr. Smith went home.", "He was tired."]


def test_title_abbreviation_with_separate_period_token_does_not_split():
    words = [
        ("Dr", 0, 180),
        (".", 180, 200),
        ("Smith", 200, 400),
        ("went", 400, 600),
        ("home.", 600, 800),
        ("He", 1000, 1150),
        ("left.", 1150, 1350),
    ]
    cues = build_cues_v2(tx(words))
    assert texts(cues) == ["Dr. Smith went home.", "He left."]


def test_inline_abbreviation_does_not_split_sentence():
    words = words_from_sentence("Use tools, e.g. a dictionary helps. Next sentence.")
    cues = build_cues_v2(tx(words))
    assert texts(cues) == ["Use tools, e.g. a dictionary helps.", "Next sentence."]


def test_dotted_initialism_uses_next_token_heuristic():
    cues = build_cues_v2(tx(words_from_sentence("He paid one hundred U.S. dollars. She left.")))
    assert texts(cues) == ["He paid one hundred U.S. dollars.", "She left."]
    # followed by a new capitalized sentence: p.m. still closes the sentence
    cues2 = build_cues_v2(tx(words_from_sentence("It is nine p.m. She left.")))
    assert texts(cues2) == ["It is nine p.m.", "She left."]


def test_segments_without_words_fall_back_to_single_tokens():
    transcript = Transcript.from_dict(
        {
            "schema": TRANSCRIPT_SCHEMA,
            "backend": "test",
            "model": "fake",
            "audio_path": "/tmp/a.wav",
            "segments": [
                {"start_ms": 0, "end_ms": 1000, "text": "First part.", "words": []},
                {"start_ms": 2500, "end_ms": 4000, "text": "Second part.", "words": []},
            ],
        }
    )
    cues = build_cues_v2(transcript)
    assert texts(cues) == ["First part.", "Second part."]


def test_cue_build_config_from_settings_selects_version():
    legacy_settings = {"transcription": {"cue": {"version": "classic-v1", "max_units": 20, "pause_ms": 800}}}
    version, opts = cue_build_config_from_settings(legacy_settings)
    assert version == "classic-v1" and isinstance(opts, CueOptions)
    assert opts.max_units == 20 and opts.pause_ms == 800

    v2_settings = {
        "transcription": {
            "cue": {
                "version": "sentence-v2",
                "max_sentence_units": 24,
                "max_sentence_duration_ms": 10000,
                "min_piece_units": 4,
                "sentence_pause_ms": 1000,
                "clause_pause_ms": 250,
            }
        }
    }
    version, opts = cue_build_config_from_settings(v2_settings)
    assert version == "sentence-v2" and isinstance(opts, SentenceCueOptions)
    assert opts.max_units == 24 and opts.max_duration_ms == 10000
    assert opts.min_piece_units == 4 and opts.sentence_pause_ms == 1000 and opts.clause_pause_ms == 250

    # missing version defaults to sentence-v2
    version, opts = cue_build_config_from_settings({"transcription": {"cue": {"max_sentence_units": 28}}})
    assert version == "sentence-v2" and isinstance(opts, SentenceCueOptions) and opts.max_units == 28


def test_build_cues_document_v2_options_and_ids():
    transcript = tx(words_from_sentence("One sentence here. Another sentence follows."))
    version, opts = cue_build_config_from_settings({"transcription": {"cue": {"version": "sentence-v2"}}})
    doc = build_cues_document(transcript, opts, version=version)
    assert doc["options"]["version"] == "sentence-v2"
    assert doc["options"]["max_units"] == 30.0
    assert doc["cue_count"] == 2
    assert [cue["id"] for cue in doc["cues"]] == ["c001", "c002"]
    assert doc["source"]["backend"] == "test"


def test_cues_document_v1_options_shape_unchanged():
    transcript = tx(words_from_sentence("Hello world."))
    cues = build_cues_v2(transcript)
    opts = CueOptions()
    doc = cues_document([], transcript, opts)
    assert doc["options"] == {
        "max_units": 16.0,
        "max_duration_ms": 9000,
        "pause_ms": 600,
        "clause_break_min_units": 8.0,
    }
