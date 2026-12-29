import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

import server.app.main as main
from server.app import config
from server.app.db import dumps, get_conn
from server.llm.provider import clear_probe_cache
from tests.mock_llm import MockLLM, chat_response, error_response

CUES_DOC = {
    "schema": "shadow.cues.v1",
    "options": {},
    "cue_count": 2,
    "cues": [
        {
            "id": "c001",
            "index": 1,
            "start_ms": 0,
            "end_ms": 2000,
            "duration_ms": 2000,
            "text": "Hello world.",
            "words": [{"text": "Hello", "start_ms": 0, "end_ms": 1000}, {"text": "world.", "start_ms": 1000, "end_ms": 2000}],
        },
        {
            "id": "c002",
            "index": 2,
            "start_ms": 2500,
            "end_ms": 5000,
            "duration_ms": 2500,
            "text": "This is a test.",
            "words": [{"text": "This", "start_ms": 2500, "end_ms": 3000}],
        },
    ],
}
TRANSCRIPT = {"schema": "shadow.transcript.v1", "backend": "test", "model": "fake", "duration_ms": 5000, "segments": []}
EXISTING_VOCAB = {
    "items": [
        {
            "id": "vocab_001",
            "word": "world",
            "phonetic": "/wɜːld/",
            "pos": "n.",
            "meaning_zh": "世界",
            "meaning_en": "the earth",
            "quote": "Hello world.",
            "cue_id": "c001",
            "start_ms": 0,
            "end_ms": 2000,
            "anchor_verified": True,
            "usage_note": "常见搭配",
            "exam_tag": "",
        }
    ]
}


def vocab_payload(word, quote, meaning="释义"):
    return {
        "word": word,
        "phonetic": "/x/",
        "pos": "n.",
        "meaning_zh": meaning,
        "meaning_en": "definition",
        "quote": quote,
        "cue_id": "c001",
        "usage_note": "用法",
        "exam_tag": "",
    }


def make_ready_episode(episode_id="ep_custom") -> str:
    lib = config.LIBRARY_DIR / episode_id
    lib.mkdir(parents=True, exist_ok=True)
    (lib / "cues.json").write_text(json.dumps(CUES_DOC, ensure_ascii=False), encoding="utf-8")
    (lib / "transcript.json").write_text(json.dumps(TRANSCRIPT, ensure_ascii=False), encoding="utf-8")
    now = "2026-01-01T00:00:00Z"
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO episodes(id, title, original_filename, duration_ms, status, phase, progress, backend, asr_model, last_played_ms, created_at, updated_at) "
            "VALUES(?, '测试播客', 'test.mp3', 5000, 'ready', 'done', 1.0, 'test', 'fake', 0, ?, ?)",
            (episode_id, now, now),
        )
        conn.execute(
            "INSERT INTO transcripts(episode_id, schema_version, data, transcript_hash, created_at) VALUES(?, 'shadow.transcript.v1', ?, 'hash', ?)",
            (episode_id, dumps(TRANSCRIPT), now),
        )
        conn.execute(
            "INSERT INTO note_modules(episode_id, module, status, content, model, prompt_version, cache_key, created_at, updated_at) "
            "VALUES(?, 'vocabulary', 'ready', ?, 'mock-model', 'v1', 'k', ?, ?)",
            (episode_id, dumps(EXISTING_VOCAB), now, now),
        )
    return episode_id


def configure_profile(client, srv: MockLLM) -> None:
    res = client.put("/api/settings", json={"llm_profiles": [srv.profile()]})
    assert res.status_code == 200, res.text


@pytest.fixture()
def client(clean_db):
    clear_probe_cache()
    with TestClient(main.app) as c:
        yield c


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


def notes_module(client, episode_id, module):
    data = client.get(f"/api/episodes/{episode_id}/notes").json()
    return next(m for m in data["modules"] if m["module"] == module)


def test_selection_add_vocabulary_duplicate_and_delete(client, llm):
    eid = make_ready_episode()
    srv = llm(lambda _b, _s: (200, None, chat_response(json.dumps(vocab_payload("hello", "Hello world.")))))
    configure_profile(client, srv)

    res = client.post(
        f"/api/episodes/{eid}/notes/vocabulary/items",
        json={"cue_id": "c001", "quote": "Hello world."},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    item = body["item"]
    assert body["count"] == 2
    assert item["word"] == "hello"
    assert item["source"] == "manual"
    assert item["id"].startswith("vocab_u_")
    assert item["cue_id"] == "c001" and item["quote"] == "Hello world."
    assert item["anchor_verified"] is True
    assert item["start_ms"] == 0 and item["end_ms"] == 2000
    vocab = notes_module(client, eid, "vocabulary")
    assert vocab["count"] == 2
    assert [i["word"] for i in vocab["content"]["items"]] == ["world", "hello"]
    assert "[c001 " in srv.requests[0]["body"]["messages"][1]["content"]
    assert "Hello world." in srv.requests[0]["body"]["messages"][1]["content"]

    # duplicate term -> 409 and nothing added
    res = client.post(
        f"/api/episodes/{eid}/notes/vocabulary/items",
        json={"cue_id": "c001", "quote": "Hello world."},
    )
    assert res.status_code == 409 and "已存在" in res.json()["detail"]
    assert notes_module(client, eid, "vocabulary")["count"] == 2

    # quote not in cue / unknown module
    res = client.post(
        f"/api/episodes/{eid}/notes/vocabulary/items",
        json={"cue_id": "c001", "quote": "This is not in the cue"},
    )
    assert res.status_code == 422
    res = client.post(
        f"/api/episodes/{eid}/notes/culture/items",
        json={"cue_id": "c001", "quote": "Hello"},
    )
    assert res.status_code == 400

    # deleting also clears its favorite; second delete -> 404
    fav = client.post(
        f"/api/episodes/{eid}/favorites",
        json={"module": "vocabulary", "item_id": item["id"], "front": "hello", "back": "释义"},
    )
    assert fav.status_code == 201
    res = client.delete(f"/api/episodes/{eid}/notes/vocabulary/items/{item['id']}")
    assert res.status_code == 200 and res.json()["count"] == 1
    assert client.get("/api/favorites").json()["total"] == 0
    assert notes_module(client, eid, "vocabulary")["count"] == 1
    assert client.delete(f"/api/episodes/{eid}/notes/vocabulary/items/{item['id']}").status_code == 404

    # AI item can be deleted too
    res = client.delete(f"/api/episodes/{eid}/notes/vocabulary/items/vocab_001")
    assert res.status_code == 200 and res.json()["count"] == 0


def test_hard_sentence_uses_full_cue_and_dedupes_before_llm(client, llm):
    eid = make_ready_episode()
    payload = {
        "quote": "test",
        "cue_id": "c002",
        "translation_zh": "这是一个测试。",
        "structure": {"main_clause": "This is a test.", "clauses": [], "modifiers": []},
        "breakdown_zh": "主系表结构",
        "pattern_to_reuse": "This is a ...",
    }
    srv = llm(lambda _b, _s: (200, None, chat_response(json.dumps(payload, ensure_ascii=False))))
    configure_profile(client, srv)

    res = client.post(
        f"/api/episodes/{eid}/notes/hard_sentences/items",
        json={"cue_id": "c002", "quote": "test"},
    )
    assert res.status_code == 200, res.text
    item = res.json()["item"]
    assert item["quote"] == "This is a test."  # forced to the whole cue sentence
    assert item["cue_id"] == "c002" and item["source"] == "manual"
    assert item["id"].startswith("hard_u_")
    assert item["translation_zh"] == "这是一个测试。"
    assert len(srv.requests) == 1

    # same sentence via another fragment -> 409 without another LLM call
    res = client.post(
        f"/api/episodes/{eid}/notes/hard_sentences/items",
        json={"cue_id": "c002", "quote": "This is"},
    )
    assert res.status_code == 409
    assert len(srv.requests) == 1
    mod = notes_module(client, eid, "hard_sentences")
    assert mod["status"] == "ready" and mod["count"] == 1


def test_selection_add_errors_without_or_with_failing_profile(client, llm):
    eid = make_ready_episode()
    res = client.post(
        f"/api/episodes/{eid}/notes/vocabulary/items",
        json={"cue_id": "c001", "quote": "Hello"},
    )
    assert res.status_code == 400 and "LLM Profile" in res.json()["detail"]

    srv = llm(lambda _b, _s: (401, None, error_response("invalid key")))
    configure_profile(client, srv)
    res = client.post(
        f"/api/episodes/{eid}/notes/vocabulary/items",
        json={"cue_id": "c001", "quote": "Hello"},
    )
    assert res.status_code == 502 and "API Key" in res.json()["detail"]
    assert notes_module(client, eid, "vocabulary")["count"] == 1


def test_regenerate_preserves_manual_items_and_manual_ids(client, llm):
    eid = make_ready_episode()
    srv = llm(lambda _b, _s: (200, None, chat_response(json.dumps(vocab_payload("hello", "Hello world.")))))
    configure_profile(client, srv)
    added = client.post(
        f"/api/episodes/{eid}/notes/vocabulary/items",
        json={"cue_id": "c001", "quote": "Hello world."},
    ).json()["item"]
    assert added["source"] == "manual"

    # regenerate returns a duplicate of the manual item + a new AI item
    regen_items = {
        "items": [
            vocab_payload("hello", "Hello world.", "问候"),
            vocab_payload("test", "This is a test.", "测试"),
        ]
    }
    srv.responder = lambda _b, _s: (200, None, chat_response(json.dumps(regen_items)))

    from server.pipeline.notes import regenerate_note_module

    result = regenerate_note_module(eid, "vocabulary")
    assert result["module"] == "vocabulary"
    mod = notes_module(client, eid, "vocabulary")
    items = mod["content"]["items"]
    assert [i["word"] for i in items] == ["hello", "test"]
    manual = next(i for i in items if i["word"] == "hello")
    assert manual["id"] == added["id"] and manual["source"] == "manual"
    assert manual["meaning_zh"] == "释义"  # manual content untouched
    ai_item = next(i for i in items if i["word"] == "test")
    assert ai_item.get("source") != "manual" and ai_item["cue_id"] == "c002"


def test_excerpts_crud_translation_failure_and_export(client, llm):
    eid = make_ready_episode()
    srv = llm(
        lambda _b, _s: (
            200,
            None,
            chat_response(json.dumps({"translation": "你好，世界。"}, ensure_ascii=False)),
        )
    )
    configure_profile(client, srv)

    res = client.post(
        f"/api/episodes/{eid}/excerpts",
        json={"original_text": "Hello world.", "cue_id": "c001"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    item = body["item"]
    assert body["translation_error"] is None
    assert item["original_text"] == "Hello world."
    assert item["translation"] == "你好，世界。"
    assert item["source"] == "selection" and item["anchor_verified"] is True
    assert item["cue_id"] == "c001" and item["start_ms"] == 0 and item["end_ms"] == 2000

    # duplicate original -> 409
    res = client.post(
        f"/api/episodes/{eid}/excerpts",
        json={"original_text": "Hello world.", "cue_id": "c001"},
    )
    assert res.status_code == 409

    # manual excerpt without cue: no LLM call, no anchor
    requests_before = len(srv.requests)
    res = client.post(
        f"/api/episodes/{eid}/excerpts",
        json={"original_text": "A manual note.", "translation": "手动翻译"},
    )
    assert res.status_code == 201
    manual = res.json()["item"]
    assert manual["cue_id"] is None and manual["anchor_verified"] is False
    assert manual["start_ms"] is None and manual["translation"] == "手动翻译"
    assert manual["source"] == "manual"
    assert len(srv.requests) == requests_before

    listing = client.get(f"/api/episodes/{eid}/excerpts").json()
    assert listing["total"] == 2

    # edit translation
    res = client.patch(
        f"/api/episodes/{eid}/excerpts/{manual['id']}",
        json={"translation": "新的翻译"},
    )
    assert res.status_code == 200 and res.json()["item"]["translation"] == "新的翻译"

    # editing anchored original to text outside the cue clears the anchor
    res = client.patch(
        f"/api/episodes/{eid}/excerpts/{item['id']}",
        json={"original_text": "Something else"},
    )
    assert res.status_code == 200
    edited = res.json()["item"]
    assert edited["cue_id"] is None and edited["anchor_verified"] is False

    # markdown + zip exports include personal excerpts
    md = client.get(f"/api/episodes/{eid}/export/md").content.decode("utf-8")
    assert "## 个人摘抄" in md
    assert "> Something else" in md and "新的翻译" in md
    archive = zipfile.ZipFile(io.BytesIO(client.get(f"/api/episodes/{eid}/export/zip").content))
    notes_json = json.loads(archive.read("notes.json"))
    assert len(notes_json["excerpts"]) == 2
    assert "## 个人摘抄" in archive.read("shadow.md").decode("utf-8")

    # delete excerpt
    assert client.delete(f"/api/episodes/{eid}/excerpts/{manual['id']}").status_code == 200
    assert client.delete(f"/api/episodes/{eid}/excerpts/{manual['id']}").status_code == 404
    assert client.get(f"/api/episodes/{eid}/excerpts").json()["total"] == 1

    # translation failure still saves the original with empty translation
    srv.responder = lambda _b, _s: (401, None, error_response("invalid key"))
    res = client.post(
        f"/api/episodes/{eid}/excerpts",
        json={"original_text": "This is", "cue_id": "c002"},
    )
    assert res.status_code == 201
    saved = res.json()["item"]
    assert saved["original_text"] == "This is"
    assert saved["translation"] == ""
    assert "API Key" in res.json()["translation_error"]

    # deleting the episode cleans excerpts
    assert client.delete(f"/api/episodes/{eid}").status_code == 200
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM excerpts WHERE episode_id = ?", (eid,)).fetchone()["n"] == 0


def test_excerpt_validation(client, llm):
    eid = make_ready_episode()
    srv = llm(lambda _b, _s: (200, None, chat_response(json.dumps({"translation": "x"}))))
    configure_profile(client, srv)

    res = client.post(
        f"/api/episodes/{eid}/excerpts",
        json={"original_text": "not in cue", "cue_id": "c001"},
    )
    assert res.status_code == 422
    res = client.post(
        f"/api/episodes/{eid}/excerpts",
        json={"original_text": "Hello", "cue_id": "c999"},
    )
    assert res.status_code == 422
    res = client.post(f"/api/episodes/{eid}/excerpts", json={"original_text": "   "})
    assert res.status_code in (400, 422)
    res = client.post("/api/episodes/ep_missing/excerpts", json={"original_text": "Hi"})
    assert res.status_code == 404
    res = client.patch(f"/api/episodes/{eid}/excerpts/excerpt_nope", json={"translation": "x"})
    assert res.status_code == 404
