import json

import pytest
from fastapi.testclient import TestClient

import server.app.main as main
from server.app import config
from server.app.db import dumps, get_conn, now_iso
from server.app.settings_store import update_settings
from server.llm.provider import clear_probe_cache
from server.pipeline.postprocess import canonical_transcript_hash

EP = "ep_reseg"

TRANSCRIPT_DICT = {
    "schema": "shadow.transcript.v1",
    "backend": "qwen3",
    "model": "Qwen/Qwen3-ASR-0.6B",
    "locale": "auto",
    "audio_path": "asr16k.wav",
    "duration_ms": 2000,
    "segments": [
        {
            "start_ms": 0,
            "end_ms": 2000,
            "text": "Hello world. This is a test.",
            "words": [
                {"text": "Hello", "start_ms": 0, "end_ms": 300},
                {"text": "world.", "start_ms": 300, "end_ms": 700},
                {"text": "This", "start_ms": 1200, "end_ms": 1400},
                {"text": "is", "start_ms": 1400, "end_ms": 1500},
                {"text": "a", "start_ms": 1500, "end_ms": 1550},
                {"text": "test.", "start_ms": 1550, "end_ms": 2000},
            ],
        }
    ],
}

OLD_CUES_DOC = {
    "schema": "shadow.cues.v1",
    "options": {"max_units": 16.0, "max_duration_ms": 9000, "pause_ms": 600, "clause_break_min_units": 8.0},
    "cue_count": 3,
    "cues": [
        {
            "id": "c001",
            "index": 1,
            "start_ms": 0,
            "end_ms": 700,
            "duration_ms": 700,
            "text": "Hello world.",
            "words": [
                {"text": "Hello", "start_ms": 0, "end_ms": 300},
                {"text": "world.", "start_ms": 300, "end_ms": 700},
            ],
        },
        {
            "id": "c002",
            "index": 2,
            "start_ms": 1200,
            "end_ms": 1550,
            "duration_ms": 350,
            "text": "This is a",
            "words": [
                {"text": "This", "start_ms": 1200, "end_ms": 1400},
                {"text": "is", "start_ms": 1400, "end_ms": 1500},
                {"text": "a", "start_ms": 1500, "end_ms": 1550},
            ],
        },
        {
            "id": "c003",
            "index": 3,
            "start_ms": 1550,
            "end_ms": 2000,
            "duration_ms": 450,
            "text": "test.",
            "words": [{"text": "test.", "start_ms": 1550, "end_ms": 2000}],
        },
    ],
}

OVERVIEW = {
    "summary_zh": "摘要",
    "summary_en": "Summary",
    "tags": ["test"],
    "difficulty": {"cefr": "B1", "ielts_band": "", "toefl": "", "rationale_zh": ""},
    "sections": [
        {"title_zh": "开场", "title_en": "Intro", "cue_id_start": "c001", "cue_id_end": "c001", "start_ms": 0, "end_ms": 700},
        {"title_zh": "测试", "title_en": "Test", "cue_id_start": "c002", "cue_id_end": "c003", "start_ms": 1200, "end_ms": 2000},
    ],
}

VOCAB = {
    "items": [
        {"id": "vocab_001", "word": "world", "phonetic": "", "pos": "n.", "meaning_zh": "世界", "meaning_en": "earth", "quote": "Hello world.", "cue_id": "c001", "start_ms": 0, "end_ms": 700, "anchor_verified": True, "usage_note": "", "exam_tag": ""},
        {"id": "vocab_002", "word": "test", "phonetic": "", "pos": "n.", "meaning_zh": "测试", "meaning_en": "exam", "quote": "is a test.", "cue_id": "c002", "start_ms": 1200, "end_ms": 1550, "anchor_verified": True, "usage_note": "", "exam_tag": ""},
    ]
}
PHRASES = {
    "items": [
        {"id": "phrase_001", "phrase": "This is a", "meaning_zh": "这是", "meaning_en": "this is", "quote": "This is a", "cue_id": "c002", "start_ms": 1200, "end_ms": 1550, "anchor_verified": True, "usage_note": ""}
    ]
}
HARD = {
    "items": [
        {"id": "hard_001", "quote": "not present anywhere", "cue_id": "c002", "start_ms": 1200, "end_ms": 1550, "translation_zh": "x", "structure": {"main_clause": "", "clauses": [], "modifiers": []}, "breakdown_zh": "", "pattern_to_reuse": "", "anchor_verified": True}
    ]
}
PRACTICE = {
    "items": [
        {"id": "practice_001", "kind": "retell", "cue_id": "c003", "question_en": "Q?", "question_zh": "题", "target_expressions": ["world"], "sample_answer_en": "A.", "tips_zh": "", "start_ms": 1550, "end_ms": 2000, "anchor_verified": True}
    ]
}

MODULES = {
    "overview": OVERVIEW,
    "vocabulary": VOCAB,
    "phrases": PHRASES,
    "hard_sentences": HARD,
    "practice": PRACTICE,
}


def seed_episode(episode_id: str = EP, *, with_files: bool = True) -> None:
    lib = config.LIBRARY_DIR / episode_id
    lib.mkdir(parents=True, exist_ok=True)
    if with_files:
        (lib / "cues.json").write_text(json.dumps(OLD_CUES_DOC, ensure_ascii=False), encoding="utf-8")
        (lib / "transcript.json").write_text(json.dumps(TRANSCRIPT_DICT, ensure_ascii=False), encoding="utf-8")
    now = now_iso()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO episodes(id, title, original_filename, duration_ms, status, phase, progress, backend, asr_model, last_played_ms, created_at, updated_at) "
            "VALUES(?, '测试播客', 'x.mp3', 2000, 'ready', 'done', 1.0, 'qwen3-0.6b', 'Qwen/Qwen3-ASR-0.6B', 0, ?, ?)",
            (episode_id, now, now),
        )
        conn.execute(
            "INSERT INTO transcripts(episode_id, schema_version, data, transcript_hash, created_at) VALUES(?, 'shadow.transcript.v1', ?, 'oldhash', ?)",
            (episode_id, dumps(TRANSCRIPT_DICT), now),
        )
        for module, content in MODULES.items():
            conn.execute(
                "INSERT INTO note_modules(episode_id, module, status, content, model, prompt_version, cache_key, created_at, updated_at) "
                "VALUES(?, ?, 'ready', ?, 'mock-model', 'v1', 'k', ?, ?)",
                (episode_id, module, dumps(content), now, now),
            )
        conn.execute(
            "INSERT INTO favorites(episode_id, module, item_id, front, back, anchor_ms, cue_id, created_at) VALUES(?, 'vocabulary', 'vocab_001', 'world', '世界', 250, 'c001', ?)",
            (episode_id, now),
        )
        conn.execute(
            "INSERT INTO favorites(episode_id, module, item_id, front, back, anchor_ms, cue_id, created_at) VALUES(?, 'cue', 'c003', 'test.', '第 3 句', 1600, 'c003', ?)",
            (episode_id, now),
        )


def module_content(client: TestClient, episode_id: str, module: str) -> dict:
    data = client.get(f"/api/episodes/{episode_id}/notes").json()
    return next(m for m in data["modules"] if m["module"] == module)["content"]


@pytest.fixture()
def client(clean_db):
    clear_probe_cache()
    with TestClient(main.app) as c:
        yield c


def test_resegment_v2_rebuilds_cues_and_remaps_notes_and_favorites(client):
    seed_episode()
    res = client.post(f"/api/episodes/{EP}/resegment")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True and body["version"] == "sentence-v2"
    assert body["cues_before"] == 3 and body["cues_after"] == 2
    assert body["notes_updated"] == 5
    assert body["items_remapped"] == 5 and body["items_unverified"] == 1
    assert body["sections_remapped"] == 2 and body["sections_dropped"] == 0
    assert body["favorites_updated"] == 2

    lib = config.LIBRARY_DIR / EP
    cues_doc = json.loads((lib / "cues.json").read_text(encoding="utf-8"))
    assert cues_doc["options"]["version"] == "sentence-v2"
    assert [c["text"] for c in cues_doc["cues"]] == ["Hello world.", "This is a test."]
    assert [c["id"] for c in cues_doc["cues"]] == ["c001", "c002"]
    assert cues_doc["cues"][1]["start_ms"] == 1200 and cues_doc["cues"][1]["end_ms"] == 2000

    with get_conn() as conn:
        row = conn.execute("SELECT transcript_hash FROM transcripts WHERE episode_id = ?", (EP,)).fetchone()
    assert row["transcript_hash"] != "oldhash"
    assert row["transcript_hash"] == canonical_transcript_hash(cues_doc)

    vocab = module_content(client, EP, "vocabulary")["items"]
    assert vocab[0]["cue_id"] == "c001" and vocab[0]["anchor_verified"] is True
    # quote "is a test." now lives inside the merged sentence c002
    assert vocab[1]["cue_id"] == "c002" and vocab[1]["anchor_verified"] is True
    assert vocab[1]["start_ms"] == 1200 and vocab[1]["end_ms"] == 2000

    phrase = module_content(client, EP, "phrases")["items"][0]
    assert phrase["cue_id"] == "c002" and phrase["anchor_verified"] is True
    assert phrase["end_ms"] == 2000

    hard = module_content(client, EP, "hard_sentences")["items"][0]
    assert hard["cue_id"] == "c002" and hard["anchor_verified"] is False
    assert hard["start_ms"] == 1200

    practice = module_content(client, EP, "practice")["items"][0]
    assert practice["cue_id"] == "c002" and practice["anchor_verified"] is True
    assert practice["start_ms"] == 1200

    sections = module_content(client, EP, "overview")["sections"]
    assert [(s["cue_id_start"], s["cue_id_end"], s["start_ms"], s["end_ms"]) for s in sections] == [
        ("c001", "c001", 0, 700),
        ("c002", "c002", 1200, 2000),
    ]

    favorites = {f["module"]: f for f in client.get("/api/favorites").json()["items"]}
    assert favorites["vocabulary"]["cue_id"] == "c001" and favorites["vocabulary"]["anchor_ms"] == 0
    assert favorites["cue"]["cue_id"] == "c002" and favorites["cue"]["anchor_ms"] == 1200

    # Re-running with the same settings is stable.
    again = client.post(f"/api/episodes/{EP}/resegment").json()
    assert again["cues_after"] == 2 and again["notes_updated"] == 0
    assert json.loads((lib / "cues.json").read_text())["cue_count"] == 2


def test_resegment_can_switch_back_to_classic_v1(client):
    seed_episode()
    res = update_settings({"transcription": {"cue": {"version": "classic-v1", "max_units": 2}}})
    assert res["transcription"]["cue"]["version"] == "classic-v1"
    body = client.post(f"/api/episodes/{EP}/resegment").json()
    assert body["version"] == "classic-v1"
    # classic max_units=2: "Hello world." | "This is" | "a test."
    assert body["cues_after"] == 3
    cues_doc = json.loads((config.LIBRARY_DIR / EP / "cues.json").read_text(encoding="utf-8"))
    assert cues_doc["options"]["version"] == "classic-v1"
    assert [c["text"] for c in cues_doc["cues"]] == ["Hello world.", "This is", "a test."]
    vocab = module_content(client, EP, "vocabulary")["items"]
    # "Hello world." still matches verbatim; "is a test." is now split across cues → timing fallback, unverified
    assert vocab[0]["cue_id"] == "c001" and vocab[0]["anchor_verified"] is True
    assert vocab[1]["cue_id"] in {"c002", "c003"} and vocab[1]["anchor_verified"] is False
    practice = module_content(client, EP, "practice")["items"][0]
    assert practice["anchor_verified"] is True


def test_resegment_remaps_excerpt_anchor(client):
    seed_episode("ep_reseg_excerpt")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO excerpts(id, episode_id, original_text, translation, cue_id, start_ms, end_ms, "
            "anchor_verified, source, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("excerpt_x", "ep_reseg_excerpt", "This is a", "这是", "c002", 1200, 1550, 1, "selection", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        )
    body = client.post("/api/episodes/ep_reseg_excerpt/resegment").json()
    assert body["excerpts_updated"] == 1
    items = client.get("/api/episodes/ep_reseg_excerpt/excerpts").json()["items"]
    assert len(items) == 1
    assert items[0]["cue_id"] == "c002" and items[0]["anchor_verified"] is True
    assert items[0]["start_ms"] == 1200 and items[0]["end_ms"] == 2000
    assert items[0]["original_text"] == "This is a"


def test_resegment_errors(client):
    assert client.post("/api/episodes/ep_nope/resegment").status_code == 404

    seed_episode("ep_reseg_nofiles", with_files=False)
    res = client.post("/api/episodes/ep_reseg_nofiles/resegment")
    assert res.status_code == 409 and "尚未完成" in res.json()["detail"]

    seed_episode("ep_reseg_busy")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO jobs(episode_id, kind, payload, status, created_at) VALUES('ep_reseg_busy', 'process', '{}', 'queued', ?)",
            (now_iso(),),
        )
    res = client.post("/api/episodes/ep_reseg_busy/resegment")
    assert res.status_code == 409 and "任务" in res.json()["detail"]
