import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

import server.app.main as main
from server.app import config
from server.app.db import dumps, get_conn
from server.app.settings_store import load_settings
from server.llm.provider import clear_probe_cache
from tests.mock_llm import MockLLM, chat_response

CUES_DOC = {
    "schema": "shadow.cues.v1",
    "options": {"max_units": 16.0, "max_duration_ms": 9000, "pause_ms": 600, "clause_break_min_units": 8.0},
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

OVERVIEW = {
    "summary_zh": "一段测试摘要。",
    "summary_en": "A test summary.",
    "tags": ["testing"],
    "difficulty": {"cefr": "B1", "ielts_band": "5.5-6.0", "toefl": "60-78", "rationale_zh": "简单"},
    "sections": [
        {"title_zh": "开场", "title_en": "Intro", "cue_id_start": "c001", "cue_id_end": "c002", "start_ms": 0, "end_ms": 5000}
    ],
}
VOCAB = {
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


@pytest.fixture()
def client(clean_db):
    clear_probe_cache()
    with TestClient(main.app) as c:
        yield c


def make_ready_episode(episode_id="ep_ready", *, status="ready", with_audio=True) -> str:
    lib = config.LIBRARY_DIR / episode_id
    lib.mkdir(parents=True, exist_ok=True)
    (lib / "cues.json").write_text(json.dumps(CUES_DOC, ensure_ascii=False), encoding="utf-8")
    (lib / "transcript.json").write_text(json.dumps(TRANSCRIPT, ensure_ascii=False), encoding="utf-8")
    if with_audio:
        (lib / "audio.m4a").write_bytes(b"0123456789")
    now = "2026-01-01T00:00:00Z"
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO episodes(id, title, original_filename, duration_ms, status, phase, progress, backend, asr_model, last_played_ms, created_at, updated_at) "
            "VALUES(?, '测试播客', 'test.mp3', 5000, ?, 'done', 1.0, 'test', 'fake', 1200, ?, ?)",
            (episode_id, status, now, now),
        )
        conn.execute(
            "INSERT INTO note_modules(episode_id, module, status, content, model, prompt_version, cache_key, created_at, updated_at) "
            "VALUES(?, 'overview', 'ready', ?, 'mock-model', 'v1', 'k1', ?, ?)",
            (episode_id, dumps(OVERVIEW), now, now),
        )
        conn.execute(
            "INSERT INTO note_modules(episode_id, module, status, content, model, prompt_version, cache_key, created_at, updated_at) "
            "VALUES(?, 'vocabulary', 'ready', ?, 'mock-model', 'v1', 'k2', ?, ?)",
            (episode_id, dumps(VOCAB), now, now),
        )
    return episode_id


def upload(client, name="demo.mp3", content=b"fake-audio-bytes", title=None):
    data = {"title": title} if title else {}
    return client.post("/api/episodes", files={"file": (name, content, "application/octet-stream")}, data=data)


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200 and res.json()["ok"] is True


def test_upload_rejects_bad_extension_and_empty_file(client):
    res = upload(client, "notes.txt", b"abc")
    assert res.status_code == 400
    assert "不支持的文件格式" in res.json()["detail"]
    res = upload(client, "empty.mp3", b"")
    assert res.status_code == 400
    assert "为空" in res.json()["detail"]


def test_upload_creates_episode_and_queues_job(client):
    res = upload(client, "My Episode.MP3", b"abc123", title="  第一期  测试  ")
    assert res.status_code == 201
    eid = res.json()["id"]
    detail = client.get(f"/api/episodes/{eid}").json()
    assert detail["title"] == "第一期 测试"
    assert detail["original_filename"] == "My Episode.MP3"
    assert detail["status"] == "queued"
    assert detail["notes"]["overview"] == "pending"
    assert detail["notes_total"] == 7
    assert len(detail["active_jobs"]) == 1 and detail["active_jobs"][0]["kind"] == "process"
    path = config.LIBRARY_DIR / eid / "original.mp3"
    assert path.read_bytes() == b"abc123"
    # Default title = file stem
    res2 = upload(client, "plain-name.m4a", b"x")
    assert client.get(f"/api/episodes/{res2.json()['id']}").json()["title"] == "plain-name"


def test_upload_respects_size_limit(client):
    res = client.put("/api/settings", json={"upload": {"max_file_mb": 1}})
    assert res.status_code == 200
    big = b"x" * (1024 * 1024 + 10)
    res = upload(client, "big.mp3", big)
    assert res.status_code == 413
    assert "大小上限" in res.json()["detail"]
    # no orphan episode row or directory left behind
    assert client.get("/api/episodes").json()["total"] == 0
    assert list(config.LIBRARY_DIR.glob("*")) == []


def test_list_search_sort_and_patch(client):
    a = upload(client, "alpha.mp3", b"a", title="Alpha Show").json()["id"]
    b = upload(client, "beta.mp3", b"b", title="Beta Show").json()["id"]
    # make deterministic timestamps and durations
    with get_conn() as conn:
        conn.execute("UPDATE episodes SET created_at = '2026-01-01T00:00:00Z', duration_ms = 6000 WHERE id = ?", (a,))
        conn.execute("UPDATE episodes SET created_at = '2026-01-02T00:00:00Z', duration_ms = 9000 WHERE id = ?", (b,))
    listing = client.get("/api/episodes").json()
    assert [i["id"] for i in listing["items"]] == [b, a]
    assert [i["id"] for i in client.get("/api/episodes?sort=oldest").json()["items"]] == [a, b]
    assert [i["id"] for i in client.get("/api/episodes?sort=duration").json()["items"]] == [b, a]
    assert [i["id"] for i in client.get("/api/episodes?q=alp").json()["items"]] == [a]
    assert client.get("/api/episodes?q=zzz").json()["total"] == 0
    # escape LIKE wildcards
    assert client.get("/api/episodes?q=%25").json()["total"] == 0

    res = client.patch(f"/api/episodes/{a}", json={"title": "  Renamed  ", "last_played_ms": 4321})
    assert res.status_code == 200
    body = res.json()
    assert body["title"] == "Renamed" and body["last_played_ms"] == 4321
    assert client.patch(f"/api/episodes/{a}", json={"title": "   "}).status_code == 400
    # last_played_ms clamped to duration
    body = client.patch(f"/api/episodes/{b}", json={"last_played_ms": 999999}).json()
    assert body["last_played_ms"] == 9000
    assert client.get("/api/episodes/ep_missing").status_code == 404


def test_retry_and_delete(client):
    eid = upload(client, "demo.mp3", b"abc").json()["id"]
    with get_conn() as conn:
        conn.execute("UPDATE episodes SET status = 'failed', failed_phase = 'transcribing', error = 'boom' WHERE id = ?", (eid,))
        conn.execute("UPDATE jobs SET status = 'failed' WHERE episode_id = ?", (eid,))
    res = client.post(f"/api/episodes/{eid}/retry")
    assert res.status_code == 200 and res.json()["ok"] is True
    detail = client.get(f"/api/episodes/{eid}").json()
    assert detail["status"] == "queued" and detail["error"] is None
    assert len(detail["active_jobs"]) == 1
    # retry while active -> conflict
    assert client.post(f"/api/episodes/{eid}/retry").status_code == 409

    assert client.delete(f"/api/episodes/{eid}").status_code == 200
    assert client.get(f"/api/episodes/{eid}").status_code == 404
    assert not (config.LIBRARY_DIR / eid).exists()
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM jobs WHERE episode_id = ?", (eid,)).fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM events WHERE episode_id = ?", (eid,)).fetchone()["n"] == 0
    assert client.delete(f"/api/episodes/{eid}").status_code == 404


def test_audio_range_and_cover(client):
    eid = make_ready_episode()
    res = client.get(f"/api/episodes/{eid}/audio")
    assert res.status_code == 200
    assert res.content == b"0123456789"
    assert res.headers["accept-ranges"] == "bytes"
    assert res.headers["content-type"].startswith("audio/mp4")

    res = client.get(f"/api/episodes/{eid}/audio", headers={"Range": "bytes=2-5"})
    assert res.status_code == 206
    assert res.content == b"2345"
    assert res.headers["content-range"] == "bytes 2-5/10"
    assert res.headers["content-length"] == "4"

    res = client.get(f"/api/episodes/{eid}/audio", headers={"Range": "bytes=-3"})
    assert res.status_code == 206 and res.content == b"789"
    assert res.headers["content-range"] == "bytes 7-9/10"

    res = client.get(f"/api/episodes/{eid}/audio", headers={"Range": "bytes=6-"})
    assert res.status_code == 206 and res.content == b"6789"
    assert res.headers["content-range"] == "bytes 6-9/10"

    res = client.get(f"/api/episodes/{eid}/audio", headers={"Range": "bytes=20-30"})
    assert res.status_code == 416
    assert res.headers["content-range"] == "bytes */10"

    assert client.get(f"/api/episodes/{eid}/cover").status_code == 404
    (config.LIBRARY_DIR / eid / "cover.jpg").write_bytes(b"jpegdata")
    res = client.get(f"/api/episodes/{eid}/cover")
    assert res.status_code == 200 and res.content == b"jpegdata"
    # episode detail reports artifacts
    detail = client.get(f"/api/episodes/{eid}").json()
    assert detail["has_audio"] is True and detail["has_cover"] is True and detail["has_transcript"] is True


def test_settings_profiles_masking_and_preservation(client):
    res = client.get("/api/settings")
    assert res.status_code == 200
    defaults = res.json()
    assert defaults["transcription"]["backend"] == "qwen3-0.6b"
    assert defaults["note_prefs"]["max_vocabulary"] == 20
    assert defaults["active_profile_id"] is None

    p1 = {
        "name": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "sk-secret-1234567890",
        "model": "deepseek-chat",
        "temperature": 0.4,
        "json_mode": "auto",
        "timeout_s": 90,
        "max_output_tokens": 4096,
    }
    p2 = {
        "name": "Qwen",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "api_key": "sk-qwen-abcdefgh",
        "model": "qwen-plus",
    }
    res = client.put("/api/settings", json={"llm_profiles": [p1, p2]})
    assert res.status_code == 200
    body = res.json()
    assert len(body["llm_profiles"]) == 2
    ids = [p["id"] for p in body["llm_profiles"]]
    assert all(pid.startswith("prof_") for pid in ids)
    assert body["active_profile_id"] == ids[0]
    serialized = json.dumps(body)
    assert "sk-secret-1234567890" not in serialized
    assert "sk-qwen-abcdefgh" not in serialized
    masked_key = body["llm_profiles"][0]["api_key"]
    assert masked_key == "sk-••••7890"
    assert body["llm_profiles"][0]["has_api_key"] is True
    assert body["llm_profiles"][0]["timeout_s"] == 90 and body["llm_profiles"][0]["temperature"] == 0.4

    # Edit name + send masked key back -> raw key must stay untouched in the DB.
    edited = dict(body["llm_profiles"][0], name="DeepSeek 主力")
    res = client.put("/api/settings", json={"llm_profiles": [edited, body["llm_profiles"][1]], "active_profile_id": ids[1]})
    assert res.status_code == 200
    assert res.json()["active_profile_id"] == ids[1]
    stored = load_settings()
    assert stored["llm_profiles"][0]["name"] == "DeepSeek 主力"
    assert stored["llm_profiles"][0]["api_key"] == "sk-secret-1234567890"
    assert stored["llm_profiles"][1]["api_key"] == "sk-qwen-abcdefgh"

    # Replacing the key works
    edited2 = dict(res.json()["llm_profiles"][0], api_key="sk-new-key-0000")
    client.put("/api/settings", json={"llm_profiles": [edited2, res.json()["llm_profiles"][1]]})
    assert load_settings()["llm_profiles"][0]["api_key"] == "sk-new-key-0000"

    # Validation errors
    assert client.put("/api/settings", json={"llm_profiles": [dict(p1, base_url="ftp://bad")]}).status_code == 400
    assert client.put("/api/settings", json={"llm_profiles": [dict(p1, model="")]}).status_code == 400
    assert client.put("/api/settings", json={"active_profile_id": "prof_nope"}).status_code == 400
    assert client.put("/api/settings", json={"transcription": {"backend": "whisper"}}).status_code == 400
    assert client.put("/api/settings", json={"note_prefs": {"max_vocabulary": 0}}).status_code == 400
    assert client.put("/api/settings", json={"note_prefs": {"max_vocabulary": 12}, "transcription": {"backend": "qwen3-0.6b"}}).status_code == 200
    assert load_settings()["note_prefs"]["max_vocabulary"] == 12
    assert load_settings()["transcription"]["backend"] == "qwen3-0.6b"


def test_settings_segmentation_options(client):
    defaults = client.get("/api/settings").json()["transcription"]["cue"]
    assert defaults["version"] == "sentence-v2"
    assert defaults["max_sentence_units"] == 30.0
    assert defaults["max_sentence_duration_ms"] == 12000
    assert defaults["min_piece_units"] == 5.0
    assert defaults["sentence_pause_ms"] == 1200
    assert defaults["clause_pause_ms"] == 300

    res = client.put(
        "/api/settings",
        json={"transcription": {"cue": {"version": "classic-v1", "max_units": 20, "pause_ms": 800}}},
    )
    assert res.status_code == 200
    cue = res.json()["transcription"]["cue"]
    assert cue["version"] == "classic-v1" and cue["max_units"] == 20.0 and cue["pause_ms"] == 800
    assert client.put("/api/settings", json={"transcription": {"cue": {"version": "nope"}}}).status_code == 400
    assert client.put("/api/settings", json={"transcription": {"cue": {"max_sentence_units": 100}}}).status_code == 400
    assert client.put("/api/settings", json={"transcription": {"cue": {"min_piece_units": 1}}}).status_code == 400

    res = client.put(
        "/api/settings",
        json={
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
        },
    )
    assert res.status_code == 200
    cue = load_settings()["transcription"]["cue"]
    assert cue["version"] == "sentence-v2"
    assert cue["max_sentence_units"] == 24.0 and cue["max_sentence_duration_ms"] == 10000
    assert cue["min_piece_units"] == 4.0 and cue["sentence_pause_ms"] == 1000 and cue["clause_pause_ms"] == 250


def test_settings_llm_test_endpoint_uses_stored_key(client):
    srv = MockLLM(lambda _b, _s: (200, None, chat_response("OK")))
    try:
        saved = client.put(
            "/api/settings",
            json={
                "llm_profiles": [
                    {"name": "Mock", "base_url": srv.base_url(), "api_key": "sk-keep-me-9876", "model": "mock-model"}
                ]
            },
        ).json()
        prof = saved["llm_profiles"][0]
        # masked api_key from GET -> server resolves the stored key
        res = client.post("/api/settings/llm/test", json={"profile": prof})
        assert res.status_code == 200
        assert res.json()["ok"] is True
        assert srv.requests[-1]["headers"]["authorization"] == "Bearer sk-keep-me-9876"

        # draft with new key (unsaved)
        draft = dict(prof, api_key="sk-draft-key-1111", model="other-model")
        res = client.post("/api/settings/llm/test", json={"profile": draft})
        assert res.json()["ok"] is True
        assert srv.requests[-1]["headers"]["authorization"] == "Bearer sk-draft-key-1111"
        assert srv.requests[-1]["body"]["model"] == "other-model"
    finally:
        srv.close()


def test_notes_regenerate_and_transcript(client):
    eid = make_ready_episode()
    data = client.get(f"/api/episodes/{eid}/notes").json()
    assert [m["module"] for m in data["modules"]] == [
        "overview",
        "vocabulary",
        "phrases",
        "expressions",
        "hard_sentences",
        "culture",
        "practice",
    ]
    vocab = next(m for m in data["modules"] if m["module"] == "vocabulary")
    assert vocab["status"] == "ready" and vocab["count"] == 1 and vocab["content"]["items"][0]["word"] == "world"
    assert next(m for m in data["modules"] if m["module"] == "phrases")["status"] == "pending"

    transcript = client.get(f"/api/episodes/{eid}/transcript").json()
    assert transcript["cue_count"] == 2
    assert transcript["cues"][0]["id"] == "c001" and transcript["cues"][0]["words"][0]["text"] == "Hello"

    assert client.post(f"/api/episodes/{eid}/notes/unknown/regenerate").status_code == 400
    res = client.post(f"/api/episodes/{eid}/notes/phrases/regenerate")
    assert res.status_code == 200 and res.json()["queued"] is True
    notes_after = client.get(f"/api/episodes/{eid}/notes").json()
    phrases = next(m for m in notes_after["modules"] if m["module"] == "phrases")
    assert phrases["status"] == "generating"
    # while the regenerate job is active, another request is rejected
    assert client.post(f"/api/episodes/{eid}/notes/phrases/regenerate").status_code == 409

    # no transcript yet -> 409 / 404
    eid2 = upload(client, "new.mp3", b"zzz").json()["id"]
    assert client.get(f"/api/episodes/{eid2}/transcript").status_code == 404
    assert client.post(f"/api/episodes/{eid2}/notes/overview/regenerate").status_code == 409


def test_exports_srt_vtt_md_zip(client):
    eid = make_ready_episode()
    res = client.get(f"/api/episodes/{eid}/export/srt")
    assert res.status_code == 200
    text = res.content.decode("utf-8")
    assert "00:00:00,000 --> 00:00:02,000" in text and "Hello world." in text and "This is a test." in text
    assert "attachment" in res.headers["content-disposition"]
    assert "%E6%B5%8B%E8%AF%95" in res.headers["content-disposition"]  # UTF-8 filename*

    vtt = client.get(f"/api/episodes/{eid}/export/vtt").content.decode("utf-8")
    assert vtt.startswith("WEBVTT") and "00:00:02.500 --> 00:00:05.000" in vtt

    md = client.get(f"/api/episodes/{eid}/export/md").content.decode("utf-8")
    assert "# 测试播客" in md
    assert "## 内容概览" in md and "## 核心词汇" in md
    assert "> Hello world. — [0:00]" in md
    assert "[0:00]" in md and "测试播客" in md

    zres = client.get(f"/api/episodes/{eid}/export/zip")
    assert zres.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(zres.content))
    names = set(archive.namelist())
    assert {"audio.m4a", "transcript.txt", "transcript.md", "shadow.md", "shadow.srt", "shadow.vtt", "notes.json", "transcript.json", "cues.json"} <= names
    notes = json.loads(archive.read("notes.json"))
    assert len(notes["modules"]) == 7
    assert archive.read("audio.m4a") == b"0123456789"
    assert "[0:00] Hello world." in archive.read("transcript.txt").decode("utf-8")
    assert "- [0:02] This is a test." in archive.read("transcript.md").decode("utf-8")
    assert client.get(f"/api/episodes/{eid}/export/pdf").status_code == 400
    # not transcribed yet
    eid2 = upload(client, "x.mp3", b"x").json()["id"]
    assert client.get(f"/api/episodes/{eid2}/export/srt").status_code == 404


def test_export_transcript_txt_and_plain_merges_split_cues(client):
    eid = make_ready_episode("ep_txt")
    lib = config.LIBRARY_DIR / eid
    # Fragmented cues: c001+c002 form one sentence, c003 ends with closing quote,
    # c004 is an unterminated trailing fragment that must still be flushed.
    cues_doc = {
        "schema": "shadow.cues.v1",
        "options": {},
        "cue_count": 4,
        "cues": [
            {"id": "c001", "index": 1, "start_ms": 0, "end_ms": 900, "duration_ms": 900, "text": "Hello", "words": [{"text": "Hello", "start_ms": 0, "end_ms": 900}]},
            {"id": "c002", "index": 2, "start_ms": 1000, "end_ms": 2000, "duration_ms": 1000, "text": "world. How are", "words": [{"text": "world.", "start_ms": 1000, "end_ms": 2000}]},
            {"id": "c003", "index": 3, "start_ms": 61000, "end_ms": 63000, "duration_ms": 2000, "text": "you?” she asked.", "words": []},
            {"id": "c004", "index": 4, "start_ms": 3680000, "end_ms": 3682000, "duration_ms": 2000, "text": "Trailing fragment", "words": []},
        ],
    }
    (lib / "cues.json").write_text(json.dumps(cues_doc, ensure_ascii=False), encoding="utf-8")
    with get_conn() as conn:
        conn.execute("UPDATE episodes SET duration_ms = 4000000, asr_model = 'Qwen/Qwen3-ASR-0.6B' WHERE id = ?", (eid,))

    res = client.get(f"/api/episodes/{eid}/export/txt")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/plain")
    assert "attachment" in res.headers["content-disposition"]
    assert 'filename="podcast-study.txt"' in res.headers["content-disposition"]
    assert "%E5%8E%9F%E7%A8%BF.txt" in res.headers["content-disposition"]  # 原稿.txt (filename*)
    text = res.content.decode("utf-8")
    lines = text.splitlines()
    assert lines[0] == "测试播客"
    assert "时长 1:06:40" in text and "2 句" in text and "Qwen/Qwen3-ASR-0.6B" in text
    body_lines = [line for line in lines if line.startswith("[")]
    assert body_lines == [
        "[0:00] Hello world. How are you?” she asked.",
        "[1:01:20] Trailing fragment",
    ], body_lines

    res_plain = client.get(f"/api/episodes/{eid}/export/plain")
    assert res_plain.status_code == 200
    plain = res_plain.content.decode("utf-8")
    assert "%E5%8E%9F%E7%A8%BF-%E7%BA%AF%E6%96%87%E6%9C%AC.txt" in res_plain.headers["content-disposition"]
    plain_body = [line for line in plain.splitlines() if line and not line.startswith(("测试播客", "时长 "))]
    assert plain_body == ["Hello world. How are you?” she asked.", "Trailing fragment"]
    assert "[0:00]" not in plain

    res_md = client.get(f"/api/episodes/{eid}/export/transcript-md")
    assert res_md.status_code == 200
    assert res_md.headers["content-type"].startswith("text/markdown")
    assert 'filename="podcast-study.md"' in res_md.headers["content-disposition"]
    assert "%E5%8E%9F%E7%A8%BF.md" in res_md.headers["content-disposition"]
    md_lines = res_md.content.decode("utf-8").splitlines()
    assert md_lines[0] == "# 测试播客"
    assert md_lines[1] == ""
    assert md_lines[2].startswith("> 时长 1:06:40") and "2 句" in md_lines[2] and "Qwen/Qwen3-ASR-0.6B" in md_lines[2]
    bullets = [line for line in md_lines if line.startswith("- ")]
    assert bullets == [
        "- [0:00] Hello world. How are you?” she asked.",
        "- [1:01:20] Trailing fragment",
    ], bullets

    # episodes without a transcript still 404
    eid2 = upload(client, "nope.mp3", b"x").json()["id"]
    assert client.get(f"/api/episodes/{eid2}/export/txt").status_code == 404
    assert client.get(f"/api/episodes/{eid2}/export/transcript-md").status_code == 404


def test_sse_snapshot_events_and_last_event_id(client):
    eid = make_ready_episode("ep_sse")
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO events(episode_id, type, payload, created_at) VALUES(?, 'note_ready', ?, '2026-01-01T00:00:01Z')",
            (eid, dumps({"module": "vocabulary", "status": "ready", "count": 1})),
        )
        first_id = cur.lastrowid
        conn.execute(
            "INSERT INTO events(episode_id, type, payload, created_at) VALUES(?, 'done', ?, '2026-01-01T00:00:02Z')",
            (eid, dumps({"status": "ready"})),
        )
    with client.stream("GET", f"/api/episodes/{eid}/events") as stream:
        assert stream.status_code == 200
        assert stream.headers["content-type"].startswith("text/event-stream")
        raw = "".join(stream.iter_text())
    assert "event: snapshot" in raw
    assert '"status": "ready"' in raw or '"status":"ready"' in raw
    assert f"id: {first_id}\nevent: note_ready" in raw
    assert "event: done" in raw

    with client.stream("GET", f"/api/episodes/{eid}/events", headers={"Last-Event-ID": str(first_id)}) as stream:
        raw2 = "".join(stream.iter_text())
    assert "event: snapshot" in raw2
    assert "event: note_ready" not in raw2
    assert "event: done" in raw2


def test_favorites(client):
    eid = make_ready_episode("ep_fav")
    payload = {
        "module": "vocabulary",
        "item_id": "vocab_001",
        "front": "world",
        "back": "世界",
        "anchor_ms": 0,
        "cue_id": "c001",
    }
    res = client.post(f"/api/episodes/{eid}/favorites", json=payload)
    assert res.status_code == 201
    assert res.json()["front"] == "world"
    # upsert on conflict
    res = client.post(f"/api/episodes/{eid}/favorites", json=dict(payload, back="世界；地球"))
    assert res.status_code == 201 and res.json()["back"] == "世界；地球"
    listing = client.get("/api/favorites").json()
    assert listing["total"] == 1
    assert listing["items"][0]["episode_title"] == "测试播客"
    assert client.post("/api/episodes/ep_missing/favorites", json=payload).status_code == 404

    res = client.delete(f"/api/episodes/{eid}/favorites/vocabulary/vocab_001")
    assert res.status_code == 200
    assert client.get("/api/favorites").json()["total"] == 0
    assert client.delete(f"/api/episodes/{eid}/favorites/vocabulary/vocab_001").status_code == 404


def test_system_models_and_storage(client):
    res = client.get("/api/system/models").json()
    keys = {m["key"] for m in res["models"]}
    assert keys == {"qwen3-asr-1.7b", "qwen3-asr-0.6b", "aligner"}
    backend_ids = {b["id"] for b in res["backends"]}
    assert backend_ids == {"qwen3-1.7b", "qwen3-0.6b", "apple-en"}
    assert all(isinstance(b["ready"], bool) for b in res["backends"])
    storage = client.get("/api/system/storage").json()
    assert storage["episode_count"] == 0
    assert storage["disk_total_bytes"] > storage["disk_free_bytes"] > 0
    assert "data_dir" in storage
