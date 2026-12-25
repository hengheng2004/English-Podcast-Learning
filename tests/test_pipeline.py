import json
import math
import re
import struct
import wave

import pytest

from server.app import config, events
from server.app.constants import MODULES
from server.app.db import dumps, get_conn, loads, now_iso
from server.app.settings_store import load_settings, save_settings, update_settings
from server.llm.provider import clear_probe_cache
from server.media.ffmpeg import plan_chunks
from server.pipeline import ingest
from server.transcription.schema import TRANSCRIPT_SCHEMA, Transcript
from tests.mock_llm import MockLLM, chat_response


def make_wav(path, seconds=2.0, rate=16000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = b"".join(
            struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
            for i in range(int(rate * seconds))
        )
        handle.writeframes(frames)
    return path


def fake_transcript(*_args, **_kwargs) -> Transcript:
    data = {
        "schema": TRANSCRIPT_SCHEMA,
        "backend": "qwen3",
        "model": "Qwen/Qwen3-ASR-0.6B",
        "locale": "auto",
        "audio_path": "asr16k.wav",
        "duration_ms": 2000,
        "segments": [
            {
                "start_ms": 0,
                "end_ms": 1800,
                "text": "Welcome back to the Daily English Podcast.",
                "words": [
                    {"text": t, "start_ms": s, "end_ms": e}
                    for t, s, e in [
                        ("Welcome", 0, 300),
                        ("back", 300, 500),
                        ("to", 500, 600),
                        ("the", 600, 700),
                        ("Daily", 700, 900),
                        ("English", 900, 1200),
                        ("Podcast.", 1200, 1800),
                    ]
                ],
            },
            {
                "start_ms": 2500,
                "end_ms": 4000,
                "text": "Today we're talking about shadowing.",
                "words": [
                    {"text": t, "start_ms": s, "end_ms": e}
                    for t, s, e in [
                        ("Today", 2500, 2800),
                        ("we're", 2800, 2900),
                        ("talking", 2900, 3200),
                        ("about", 3200, 3400),
                        ("shadowing.", 3400, 4000),
                    ]
                ],
            },
        ],
        "metadata": {"detected_language": "English"},
    }
    return Transcript.from_dict(data)


MODULE_RESPONSES = {
    "overview": {
        "summary_zh": "欢迎回到每日英语播客，今天聊影子跟读。",
        "summary_en": "Welcome back; today we talk about shadowing.",
        "tags": ["shadowing", "English learning"],
        "difficulty": {"cefr": "B1", "ielts_band": "5.5-6.0", "toefl": "60-78", "rationale_zh": "短句为主"},
        "sections": [{"title_zh": "整期", "title_en": "Whole episode", "cue_id_start": "c001", "cue_id_end": "c002"}],
    },
    "vocabulary": {
        "items": [
            {
                "word": "shadowing",
                "phonetic": "/ˈʃædəʊɪŋ/",
                "pos": "n.",
                "meaning_zh": "影子跟读",
                "meaning_en": "a language practice of repeating speech just after hearing it",
                "quote": "talking about shadowing",
                "cue_id": "c002",
                "usage_note": "language learning technique",
                "exam_tag": "IELTS 高频",
            }
        ]
    },
    "phrases": {
        "items": [
            {
                "phrase": "talking about",
                "meaning_zh": "谈论",
                "meaning_en": "discussing",
                "quote": "talking about shadowing",
                "cue_id": "c002",
                "usage_note": "talk about sth",
            }
        ]
    },
    "expressions": {
        "items": [
            {
                "expression": "Welcome back",
                "literal": "欢迎回来",
                "meaning_zh": "欢迎回到节目中",
                "meaning_en": "a warm greeting to returning listeners",
                "why_natural": "播客开场常用",
                "register": "spoken",
                "reuse_tip": "Welcome back to ...",
                "quote": "Welcome back",
                "cue_id": "c001",
            }
        ]
    },
    "hard_sentences": {
        "items": [
            {
                "quote": "Welcome back to the Daily English Podcast.",
                "cue_id": "c001",
                "translation_zh": "欢迎回到每日英语播客。",
                "structure": {"main_clause": "Welcome back", "clauses": [], "modifiers": ["to the Daily English Podcast"]},
                "breakdown_zh": "祈使句 + 介词短语",
                "pattern_to_reuse": "Welcome back to ...",
            }
        ]
    },
    "culture": {
        "items": [
            {
                "title": "播客开场白",
                "quote": "Welcome back to the Daily English Podcast.",
                "cue_id": "c001",
                "grounding": "in_transcript",
                "background_zh": "英语播客常用 Welcome back 开场。",
                "background_en": "Podcasts often open with a warm welcome.",
                "why_it_matters_zh": "帮助进入节目语境。",
                "related_terms": ["podcast"],
            }
        ]
    },
    "practice": {
        "items": [
            {
                "kind": "retell",
                "cue_id": "c002",
                "question_en": "Retell the episode's topic in your own words.",
                "question_zh": "用你自己的话复述本期主题。",
                "target_expressions": ["shadowing", "talking about"],
                "sample_answer_en": "The host welcomes listeners back and says today's episode is talking about shadowing, "
                "a technique where learners repeat speech right after hearing it. " * 3,
                "tips_zh": "先说主题，再解释方法。",
            }
        ]
    },
}

_MODULE_RE = re.compile(r"（(overview|vocabulary|phrases|expressions|hard_sentences|culture|practice)）")


def llm_responder(body, _srv):
    user = body["messages"][-1]["content"]
    match = _MODULE_RE.search(user[:200])
    module = match.group(1) if match else None
    if module is None:
        return 400, None, {"error": {"message": "could not detect module"}}
    return 200, None, chat_response(json.dumps(MODULE_RESPONSES[module], ensure_ascii=False))


@pytest.fixture()
def llm():
    clear_probe_cache()
    srv = MockLLM(llm_responder)
    yield srv
    srv.close()
    clear_probe_cache()


@pytest.fixture()
def outbox(clean_db):
    """Create an episode with an uploaded WAV and no queued jobs."""
    eid = "ep_pipe"
    lib = config.LIBRARY_DIR / eid
    wav = make_wav(lib / "original.wav", seconds=2.0)
    now = now_iso()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO episodes(id, title, original_filename, source_path, status, phase, progress, last_played_ms, created_at, updated_at) "
            "VALUES(?, 'Pipeline Test', 'original.wav', ?, 'queued', NULL, 0, 0, ?, ?)",
            (eid, str(wav), now, now),
        )
    return eid


def save_profile(srv: MockLLM):
    update_settings(
        {
            "llm_profiles": [srv.profile()],
            "active_profile_id": "prof_test",
            "transcription": {"backend": "qwen3-0.6b"},
        }
    )


def test_plan_chunks():
    assert plan_chunks(100_000, []) == [(0, 100_000)]
    assert plan_chunks(600_000, []) == [(0, 280_000), (280_000, 560_000), (560_000, 600_000)]
    silences = [(268_000, 274_000), (540_000, 545_000), (10_000, 11_000)]
    chunks = plan_chunks(600_000, silences)
    assert chunks == [(0, 271_000), (271_000, 542_500), (542_500, 600_000)]
    assert all(e - s <= 280_000 for s, e in chunks)


def test_full_pipeline_ready_with_mock_asr_and_llm(outbox, llm, monkeypatch):
    eid = outbox
    save_profile(llm)
    calls = {"asr": 0}

    def fake_asr(*args, **kwargs):
        calls["asr"] += 1
        return fake_transcript()

    monkeypatch.setattr(ingest, "transcribe_audio", fake_asr)
    result = ingest.run_process_job({"id": 1, "episode_id": eid, "kind": "process"})
    assert result["status"] == "ready"
    assert calls["asr"] == 1

    lib = config.LIBRARY_DIR / eid
    assert (lib / "audio.m4a").is_file()
    assert (lib / "cues.json").is_file()
    assert (lib / "transcript.json").is_file()
    assert not (lib / "asr16k.wav").exists(), "intermediate WAV should be cleaned up"
    assert not (lib / "transcript.raw.json").exists()
    assert not (lib / "original.wav").exists(), "original should be deleted when retain_original=false"

    episode = events.get_episode_row(eid)
    assert episode["status"] == "ready"
    assert episode["phase"] == "done"
    assert episode["progress"] == 1.0
    assert episode["backend"] == "qwen3-0.6b"
    assert episode["language"] == "English"
    assert episode["source_path"] is None
    assert episode["duration_ms"] == 2000

    cues_doc = loads((lib / "cues.json").read_text(), {})
    assert cues_doc["cue_count"] == 2
    assert [c["id"] for c in cues_doc["cues"]] == ["c001", "c002"]
    assert cues_doc["cues"][0]["text"] == "Welcome back to the Daily English Podcast."
    assert cues_doc["cues"][1]["text"] == "Today we're talking about shadowing."

    with get_conn() as conn:
        rows = {r["module"]: dict(r) for r in conn.execute("SELECT * FROM note_modules WHERE episode_id = ?", (eid,))}
    assert set(rows) == set(MODULES)
    for module in MODULES:
        assert rows[module]["status"] == "ready", module
        assert rows[module]["cache_key"] and rows[module]["model"] == "mock-model"
    vocab = loads(rows["vocabulary"]["content"])
    item = vocab["items"][0]
    assert item["id"] == "vocab_001" and item["anchor_verified"] is True
    assert item["cue_id"] == "c002" and item["start_ms"] == 2500
    overview = loads(rows["overview"]["content"])
    assert overview["sections"][0]["cue_id_start"] == "c001"
    assert overview["sections"][0]["end_ms"] == 4000

    # 7 module calls; practice must be requested last and include reusable expressions.
    module_calls = [_MODULE_RE.search(r["body"]["messages"][-1]["content"][:200]).group(1) for r in llm.requests]
    assert sorted(module_calls) == sorted(MODULES)
    assert module_calls[-1] == "practice"
    practice_prompt = llm.requests[-1]["body"]["messages"][-1]["content"]
    assert "本期已整理出的可复用表达" in practice_prompt
    assert "shadowing" in practice_prompt

    # Event log drives SSE.
    types = [e["type"] for e in events.list_events(eid)]
    assert types.count("note_ready") == 7
    assert "transcript_ready" in types and types[-1] == "done"
    assert types.index("transcript_ready") < types.index("note_ready")
    snapshot = events.build_snapshot(eid)
    assert snapshot["status"] == "ready" and snapshot["active_jobs"] == []


def test_pipeline_partial_without_llm_profile_then_resume_skips_asr(outbox, llm, monkeypatch):
    eid = outbox
    update_settings({"llm_profiles": [], "active_profile_id": None, "transcription": {"backend": "qwen3-0.6b"}})
    calls = {"asr": 0}

    def fake_asr(*args, **kwargs):
        calls["asr"] += 1
        return fake_transcript()

    monkeypatch.setattr(ingest, "transcribe_audio", fake_asr)
    result = ingest.run_process_job({"id": 1, "episode_id": eid, "kind": "process"})
    assert result["status"] == "partial"
    episode = events.get_episode_row(eid)
    assert episode["status"] == "partial" and episode["phase"] == "done"
    with get_conn() as conn:
        rows = {r["module"]: dict(r) for r in conn.execute("SELECT * FROM note_modules WHERE episode_id = ?", (eid,))}
    assert all(r["status"] == "failed" for r in rows.values())
    assert "LLM Profile" in rows["overview"]["error"]

    # Now configure a profile and retry: ASR / cue building must be skipped.
    save_profile(llm)
    result2 = ingest.run_process_job({"id": 2, "episode_id": eid, "kind": "process"})
    assert result2["status"] == "ready"
    assert calls["asr"] == 1
    assert events.get_episode_row(eid)["status"] == "ready"
    assert len(llm.requests) == 7


def test_pipeline_failure_is_recorded_and_retry_resumes_from_failed_phase(outbox, llm, monkeypatch):
    eid = outbox
    save_profile(llm)

    def broken_asr(*args, **kwargs):
        raise RuntimeError("simulated ASR crash")

    monkeypatch.setattr(ingest, "transcribe_audio", broken_asr)
    result = ingest.run_process_job({"id": 1, "episode_id": eid, "kind": "process"})
    assert result["status"] == "failed"
    episode = events.get_episode_row(eid)
    assert episode["status"] == "failed"
    assert episode["failed_phase"] == "transcribing"
    assert "simulated ASR crash" in episode["error"]
    types = [e["type"] for e in events.list_events(eid)]
    assert "error" in types and types[-1] == "done"
    lib = config.LIBRARY_DIR / eid
    assert (lib / "audio.m4a").is_file() and (lib / "asr16k.wav").is_file()
    assert not (lib / "cues.json").exists()

    # Fix the backend and retry from the failed phase.
    monkeypatch.setattr(ingest, "transcribe_audio", lambda *a, **k: fake_transcript())
    result2 = ingest.run_process_job({"id": 2, "episode_id": eid, "kind": "process"})
    assert result2["status"] == "ready"
    assert events.get_episode_row(eid)["status"] == "ready"


def test_pipeline_module_failure_isolated_and_skipped_on_retry(outbox, llm, monkeypatch):
    eid = outbox
    save_profile(llm)
    monkeypatch.setattr(ingest, "transcribe_audio", lambda *a, **k: fake_transcript())

    state = {"fail_culture": True}

    # A 400 is rejected in every json mode (no backoff sleeps), so the module fails fast.
    def responder(body, _srv):
        user = body["messages"][-1]["content"]
        match = _MODULE_RE.search(user[:200])
        module = match.group(1) if match else None
        if module == "culture" and state["fail_culture"]:
            return 400, None, {"error": {"message": "culture exploded"}}
        return 200, None, chat_response(json.dumps(MODULE_RESPONSES[module], ensure_ascii=False))

    llm.responder = responder
    result = ingest.run_process_job({"id": 1, "episode_id": eid, "kind": "process"})
    assert result["status"] == "partial"
    with get_conn() as conn:
        rows = {r["module"]: dict(r) for r in conn.execute("SELECT * FROM note_modules WHERE episode_id = ?", (eid,))}
    assert rows["culture"]["status"] == "failed"
    assert "culture exploded" in rows["culture"]["error"]
    for module in MODULES:
        if module != "culture":
            assert rows[module]["status"] == "ready", module

    # Retry: only the failed module is regenerated.
    state["fail_culture"] = False
    llm.requests.clear()
    result2 = ingest.run_process_job({"id": 2, "episode_id": eid, "kind": "process"})
    assert result2["status"] == "ready"
    requested = [_MODULE_RE.search(r["body"]["messages"][-1]["content"][:200]).group(1) for r in llm.requests]
    assert requested == ["culture"]
    with get_conn() as conn:
        row = conn.execute("SELECT status, error, content FROM note_modules WHERE episode_id = ? AND module = 'culture'", (eid,)).fetchone()
    assert row["status"] == "ready" and row["error"] is None
    assert loads(row["content"])["items"][0]["id"] == "culture_001"


def test_regenerate_note_module_updates_only_that_module(outbox, llm, monkeypatch):
    eid = outbox
    save_profile(llm)
    monkeypatch.setattr(ingest, "transcribe_audio", lambda *a, **k: fake_transcript())
    ingest.run_process_job({"id": 1, "episode_id": eid, "kind": "process"})
    llm.requests.clear()
    old_uc = MODULE_RESPONSES["vocabulary"]["items"][0]["usage_note"]
    MODULE_RESPONSES["vocabulary"]["items"][0]["usage_note"] = "updated usage note"
    try:
        result = ingest.run_regenerate_job({"id": 2, "episode_id": eid, "kind": "regenerate_note", "payload": {"module": "vocabulary"}})
    finally:
        MODULE_RESPONSES["vocabulary"]["items"][0]["usage_note"] = old_uc
    assert result["status"] == "ready"
    assert len(llm.requests) == 1
    requested = _MODULE_RE.search(llm.requests[0]["body"]["messages"][-1]["content"][:200]).group(1)
    assert requested == "vocabulary"
    assert "本期已整理出的可复用表达" not in llm.requests[0]["body"]["messages"][-1]["content"]
    with get_conn() as conn:
        content_raw = conn.execute(
            "SELECT content FROM note_modules WHERE episode_id = ? AND module = 'vocabulary'", (eid,)
        ).fetchone()[0]
    after = loads(content_raw)
    assert after["items"][0]["usage_note"] == "updated usage note"
    assert after["items"][0]["id"] == "vocab_001"
    types = [e["type"] for e in events.list_events(eid)]
    assert types[-1] == "done"
    assert events.get_episode_row(eid)["status"] == "ready"


def test_pipeline_manual_notes_mode_generates_on_demand(outbox, llm, monkeypatch):
    eid = outbox
    save_profile(llm)
    update_settings({"note_prefs": {"auto_generate_all": False}})
    monkeypatch.setattr(ingest, "transcribe_audio", lambda *a, **k: fake_transcript())

    result = ingest.run_process_job({"id": 1, "episode_id": eid, "kind": "process"})
    assert result["status"] == "partial"
    assert llm.requests == []
    episode = events.get_episode_row(eid)
    assert episode["status"] == "partial" and episode["phase"] == "done"
    with get_conn() as conn:
        rows = {r["module"]: dict(r) for r in conn.execute("SELECT * FROM note_modules WHERE episode_id = ?", (eid,))}
    assert rows == {}

    # Generate modules one at a time via regenerate jobs (the detail page buttons).
    for module in MODULES[:-1]:
        res = ingest.run_regenerate_job({"id": 2, "episode_id": eid, "kind": "regenerate_note", "payload": {"module": module}})
        assert res["status"] == "partial", module
    assert events.get_episode_row(eid)["phase"] == "done"
    # practice last -> now everything configured is ready
    res = ingest.run_regenerate_job({"id": 3, "episode_id": eid, "kind": "regenerate_note", "payload": {"module": "practice"}})
    assert res["status"] == "ready"
    assert events.get_episode_row(eid)["status"] == "ready"
    assert len(llm.requests) == len(MODULES)
    practice_prompt = llm.requests[-1]["body"]["messages"][-1]["content"]
    assert "本期已整理出的可复用表达" in practice_prompt
