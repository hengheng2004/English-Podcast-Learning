import pytest

from server.llm.provider import (
    LLMError,
    LLMHTTPError,
    chat_completion,
    chat_json,
    clear_probe_cache,
    parse_json_response,
    test_connection as probe_connection,
)
from tests.mock_llm import MockLLM, chat_response, error_response

SIMPLE_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}


@pytest.fixture(autouse=True)
def _clear_cache():
    clear_probe_cache()
    yield
    clear_probe_cache()


@pytest.fixture()
def server():
    holder = {}

    def start(responder):
        srv = MockLLM(responder)
        holder["srv"] = srv
        return srv

    yield start
    if "srv" in holder:
        holder["srv"].close()


MESSAGES = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": "hi"},
]


def test_auto_mode_degrades_json_schema_to_json_object_and_caches(server):
    def responder(body, _srv):
        fmt = (body.get("response_format") or {}).get("type")
        if fmt == "json_schema":
            return 400, None, error_response("response_format json_schema is not supported")
        if fmt == "json_object":
            return 200, None, chat_response('{"ok": true}')
        return 200, None, chat_response('{"ok": true}')

    srv = server(responder)
    profile = srv.profile()
    result = chat_completion(profile, MESSAGES, json_schema=SIMPLE_SCHEMA, schema_name="demo")
    assert result.mode == "json_object"
    assert result.text == '{"ok": true}'
    assert len(srv.requests) == 2
    assert srv.requests[0]["headers"]["authorization"] == "Bearer sk-test-1234567890"
    assert srv.requests[0]["path"] == "/v1/chat/completions"
    assert srv.requests[0]["body"]["response_format"]["type"] == "json_schema"

    # Second call starts from the cached mode: no more json_schema attempts.
    srv.requests.clear()
    result2 = chat_completion(profile, MESSAGES, json_schema=SIMPLE_SCHEMA, schema_name="demo")
    assert result2.mode == "json_object"
    assert len(srv.requests) == 1


def test_auto_mode_degrades_to_text(server):
    def responder(body, _srv):
        if body.get("response_format"):
            return 422, None, error_response("Unprocessable: response_format not supported")
        return 200, None, chat_response("not json at all")

    srv = server(responder)
    result = chat_completion(srv.profile(), MESSAGES, json_schema=SIMPLE_SCHEMA)
    assert result.mode == "text"
    assert [r["body"].get("response_format") for r in srv.requests] == [
        {"type": "json_schema", "json_schema": {"name": "response", "strict": True, "schema": SIMPLE_SCHEMA}},
        {"type": "json_object"},
        None,
    ]


def test_explicit_json_object_does_not_degrade(server):
    srv = server(lambda body, _s: (400, None, error_response("bad response_format")))
    with pytest.raises(LLMHTTPError) as exc_info:
        chat_completion(srv.profile(json_mode="json_object"), MESSAGES, json_schema=SIMPLE_SCHEMA)
    assert exc_info.value.status == 400
    assert len(srv.requests) == 1


def test_retries_on_429_and_500_respect_retry_after(server):
    calls = {"n": 0}

    def responder(_body, _srv):
        calls["n"] += 1
        if calls["n"] == 1:
            return 429, {"Retry-After": "2"}, error_response("rate limited")
        if calls["n"] == 2:
            return 500, None, error_response("server error")
        return 200, None, chat_response("done")

    srv = server(responder)
    sleeps: list[float] = []
    result = chat_completion(srv.profile(), MESSAGES, json_schema=SIMPLE_SCHEMA, sleep=sleeps.append)
    assert result.text == "done"
    assert len(srv.requests) == 3
    assert sleeps == [2.0, 4.0]


def test_retries_exhausted_raises_retryable_error(server):
    srv = server(lambda _b, _s: (503, None, error_response("overloaded")))
    sleeps: list[float] = []
    with pytest.raises(LLMHTTPError) as exc_info:
        chat_completion(srv.profile(), MESSAGES, json_schema=SIMPLE_SCHEMA, sleep=sleeps.append)
    assert exc_info.value.retryable is True
    assert len(srv.requests) == 3
    assert sleeps == [1.0, 4.0]


def test_auth_error_is_not_retried(server):
    srv = server(lambda _b, _s: (401, None, error_response("invalid api key")))
    with pytest.raises(LLMHTTPError) as exc_info:
        chat_completion(srv.profile(), MESSAGES, json_schema=SIMPLE_SCHEMA, sleep=lambda _s: None)
    assert exc_info.value.status == 401
    assert "API Key" in str(exc_info.value)
    assert len(srv.requests) == 1


def test_parse_json_response_variants():
    assert parse_json_response('{"a": 1}') == {"a": 1}
    assert parse_json_response('```json\n{"a": 2}\n```') == {"a": 2}
    assert parse_json_response('Sure! Here you go:\n{"a": {"b": 3}}\nHope this helps.') == {"a": {"b": 3}}
    with pytest.raises(ValueError):
        parse_json_response("no braces here")
    with pytest.raises(ValueError):
        parse_json_response("[1, 2, 3]")


def test_chat_json_repairs_unparseable_output_once(server):
    def responder(body, _srv):
        if len(body["messages"]) > len(MESSAGES):
            return 200, None, chat_response('{"ok": true}')
        return 200, None, chat_response("Sorry, I forgot to output JSON.")

    srv = server(responder)
    result = chat_json(srv.profile(), MESSAGES, json_schema=SIMPLE_SCHEMA)
    assert result.repaired_parse is True
    assert result.data == {"ok": True}
    assert len(srv.requests) == 2
    repair_messages = srv.requests[1]["body"]["messages"]
    assert repair_messages[-2]["role"] == "assistant"
    assert "不是合法的 JSON" in repair_messages[-1]["content"]


def test_chat_json_raises_when_repair_also_fails(server):
    srv = server(lambda _b, _s: (200, None, chat_response("still not json")))
    with pytest.raises(LLMError):
        chat_json(srv.profile(), MESSAGES, json_schema=SIMPLE_SCHEMA, sleep=lambda _s: None)
    assert len(srv.requests) == 2


def test_chat_json_accepts_fenced_json(server):
    srv = server(lambda _b, _s: (200, None, chat_response('```json\n{"ok": true}\n```')))
    result = chat_json(srv.profile(), MESSAGES, json_schema=SIMPLE_SCHEMA)
    assert result.data == {"ok": True}
    assert result.repaired_parse is False
    assert len(srv.requests) == 1


def test_test_connection_ok_and_failure(server):
    srv = server(lambda _b, _s: (200, None, chat_response("OK")))
    ok = probe_connection(srv.profile(), sleep=lambda _s: None)
    assert ok["ok"] is True
    assert ok["latency_ms"] is not None
    body = srv.requests[0]["body"]
    assert "response_format" not in body
    assert body["max_tokens"] == 16

    srv.responder = lambda _b, _s: (401, None, error_response("invalid api key"))
    bad = probe_connection(srv.profile(json_mode="json_schema"), sleep=lambda _s: None)
    assert bad["ok"] is False
    assert "API Key" in bad["message"]


def test_test_connection_validates_inputs():
    res = probe_connection({"base_url": "ftp://x", "model": "m"})
    assert res["ok"] is False
    res2 = probe_connection({"base_url": "http://127.0.0.1:1/v1", "model": ""})
    assert res2["ok"] is False
