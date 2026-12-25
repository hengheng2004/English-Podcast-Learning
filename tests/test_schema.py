import json

import pytest

from server.transcription.schema import (
    TRANSCRIPT_SCHEMA,
    SchemaError,
    Transcript,
    Word,
    load_transcript,
    save_transcript,
)


def make_transcript():
    return Transcript.from_dict(
        {
            "schema": TRANSCRIPT_SCHEMA,
            "backend": "test",
            "model": "fake",
            "locale": "en_US",
            "audio_path": "/tmp/a.wav",
            "duration_ms": 3000,
            "segments": [
                {
                    "start_ms": 0,
                    "end_ms": 1500,
                    "text": "Hello world.",
                    "words": [
                        {"text": "Hello", "start_ms": 0, "end_ms": 700, "confidence": 0.91},
                        {"text": "world.", "start_ms": 700, "end_ms": 1500},
                    ],
                }
            ],
        }
    )


def test_round_trip(tmp_path):
    transcript = make_transcript()
    path = save_transcript(transcript, tmp_path / "nested" / "t.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema"] == TRANSCRIPT_SCHEMA
    assert data["segments"][0]["words"][0] == {
        "text": "Hello",
        "start_ms": 0,
        "end_ms": 700,
        "confidence": 0.91,
    }
    assert "confidence" not in data["segments"][0]["words"][1]
    loaded = load_transcript(path)
    assert loaded.to_dict() == data
    assert loaded.word_count() == 2


def test_rejects_wrong_schema():
    with pytest.raises(SchemaError):
        Transcript.from_dict({"schema": "something-else", "segments": []})


def test_clamps_times_and_falls_back_to_word_text():
    transcript = Transcript.from_dict(
        {
            "schema": TRANSCRIPT_SCHEMA,
            "backend": "test",
            "model": "fake",
            "segments": [
                {
                    "start_ms": 100,
                    "end_ms": 50,  # end before start -> clamped
                    "text": "",
                    "words": [
                        {"text": "  hi ", "start_ms": 100, "end_ms": 20, "confidence": "oops"},
                        "not-a-dict",
                    ],
                }
            ],
        }
    )
    segment = transcript.segments[0]
    assert segment.start_ms == 100 and segment.end_ms == 100
    assert segment.text == "hi"
    assert segment.words[0].text == "hi"
    assert segment.words[0].end_ms == 100
    assert segment.words[0].confidence is None


def test_conf_none_omitted():
    assert Word("a", 0, 10).to_dict() == {"text": "a", "start_ms": 0, "end_ms": 10}
