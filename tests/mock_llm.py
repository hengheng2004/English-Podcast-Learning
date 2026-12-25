"""Tiny local OpenAI-compatible mock server for tests (real HTTP, no external network)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

Responder = Callable[[dict[str, Any], "MockLLM"], tuple[int, dict[str, str] | None, Any]]


def chat_response(content: str, *, finish_reason: str = "stop", usage: dict | None = None) -> dict[str, Any]:
    return {
        "id": "chatcmpl-mock",
        "object": "chat.completion",
        "choices": [
            {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}
        ],
        "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def error_response(message: str, *, kind: str = "invalid_request_error") -> dict[str, Any]:
    return {"error": {"message": message, "type": kind}}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args: Any) -> None:  # silence test output
        pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = {}
        owner: MockLLM = self.server.owner  # type: ignore[attr-defined]
        request = {"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body}
        owner.requests.append(request)
        responder = owner.responder
        if responder is None:
            status, headers, payload = 500, None, error_response("no responder configured")
        else:
            try:
                status, headers, payload = responder(body, owner)
            except Exception as exc:  # noqa: BLE001
                status, headers, payload = 500, None, error_response(f"mock responder crashed: {exc}")
        if isinstance(payload, (bytes, bytearray)):
            data = bytes(payload)
        elif isinstance(payload, str):
            data = payload.encode("utf-8")
        else:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)


class MockLLM:
    def __init__(self, responder: Responder | None = None):
        self.responder = responder
        self.requests: list[dict[str, Any]] = []
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._server.owner = self  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def base_url(self, path: str = "/v1") -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def profile(self, **overrides: Any) -> dict[str, Any]:
        data = {
            "id": "prof_test",
            "name": "Mock LLM",
            "base_url": self.base_url(),
            "api_key": "sk-test-1234567890",
            "model": "mock-model",
            "temperature": 0.3,
            "json_mode": "auto",
            "timeout_s": 20,
            "max_output_tokens": 2048,
        }
        data.update(overrides)
        return data

    def close(self) -> None:
        try:
            self._server.shutdown()
            self._server.server_close()
        finally:
            self._thread.join(timeout=2)
