"""OpenAI-compatible ``/chat/completions`` client with JSON-mode fallback, retries and repair.

Only the plain chat-completions protocol is implemented; any provider that
speaks it (DeepSeek, Qwen/DashScope compatible mode, OpenRouter, OpenAI,
Ollama, vLLM, …) works by changing the profile.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

import httpx

JSONMode = Literal["auto", "json_schema", "json_object", "text"]
MODES: tuple[str, ...] = ("json_schema", "json_object", "text")
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529}

# (base_url, model) -> effective mode discovered by the auto strategy
_PROBE_CACHE: dict[tuple[str, str], str] = {}


class LLMError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False, detail: str = ""):
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.detail = detail


class LLMHTTPError(LLMError):
    pass


class LLMJsonError(LLMError):
    pass


@dataclass
class ChatResult:
    text: str
    mode: str
    latency_ms: int
    usage: dict[str, Any] = field(default_factory=dict)
    finish_reason: str | None = None


@dataclass
class ChatJsonResult:
    data: dict[str, Any]
    text: str
    mode: str
    latency_ms: int
    usage: dict[str, Any] = field(default_factory=dict)
    repaired_parse: bool = False


def clear_probe_cache() -> None:
    _PROBE_CACHE.clear()


def _get(profile: Any, key: str, default: Any = None) -> Any:
    if isinstance(profile, dict):
        return profile.get(key, default)
    return getattr(profile, key, default)


def endpoint_url(base_url: str) -> str:
    url = (base_url or "").strip().rstrip("/")
    if not url:
        raise LLMError("LLM Base URL 不能为空")
    if url.endswith("/chat/completions"):
        return url
    return url + "/chat/completions"


def _mask(text: str, limit: int = 400) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit]


def _extract_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return _mask(resp.text)
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            return _mask(str(err.get("message") or err.get("code") or err))
        if err:
            return _mask(str(err))
        if data.get("detail"):
            return _mask(str(data["detail"]))
        if data.get("message"):
            return _mask(str(data["message"]))
    return _mask(resp.text)


def _friendly_http_error(status: int, detail: str) -> str:
    if status in (401, 403):
        return f"鉴权失败（{status}），请检查 API Key：{detail}"
    if status == 404:
        return f"接口或模型不存在（404），请检查 Base URL（通常以 /v1 结尾）与模型名：{detail}"
    if status == 429:
        return f"请求过于频繁或额度不足（429）：{detail}"
    if status in (400, 422):
        return f"请求被拒绝（{status}）：{detail}"
    return f"LLM 服务返回 {status}：{detail}"


def _retry_after(resp: httpx.Response, default: float) -> float:
    raw = resp.headers.get("retry-after") or resp.headers.get("Retry-After")
    if not raw:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


def _post_with_retries(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_s: float,
    sleep: Callable[[float], None],
    max_retries: int = 2,
) -> httpx.Response:
    last_error: LLMError | None = None
    for attempt in range(max_retries + 1):
        try:
            with httpx.Client(timeout=httpx.Timeout(timeout_s, connect=min(15.0, timeout_s))) as client:
                resp = client.post(url, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            last_error = LLMError(f"LLM 请求超时（{timeout_s:.0f}s）", retryable=True)
            if attempt < max_retries:
                sleep(1.0 * (4**attempt))
                continue
            raise last_error from exc
        except httpx.HTTPError as exc:
            last_error = LLMError(f"无法连接 LLM 服务：{type(exc).__name__}: {_mask(str(exc))}", retryable=True)
            if attempt < max_retries:
                sleep(1.0 * (4**attempt))
                continue
            raise last_error from exc

        status = resp.status_code
        if 200 <= status < 300:
            return resp
        detail = _extract_error(resp)
        message = _friendly_http_error(status, detail)
        if status in (400, 422):
            raise LLMHTTPError(message, status=status, retryable=False, detail=detail)
        if status in RETRYABLE_STATUS and attempt < max_retries:
            delay = min(_retry_after(resp, 1.0 * (4**attempt)), 30.0)
            last_error = LLMHTTPError(message, status=status, retryable=True, detail=detail)
            sleep(delay)
            continue
        raise LLMHTTPError(message, status=status, retryable=status in RETRYABLE_STATUS, detail=detail)
    raise last_error or LLMError("LLM 请求失败")


def _extract_content(data: dict[str, Any]) -> tuple[str, str | None]:
    choices = data.get("choices") or []
    if not choices:
        raise LLMError("LLM 响应缺少 choices")
    choice = choices[0] or {}
    message = choice.get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            str(part.get("text") or "") for part in content if isinstance(part, dict)
        )
    if not content:
        content = message.get("reasoning_content") or ""
    text = str(content or "").strip()
    if not text:
        raise LLMError("LLM 返回了空内容")
    return text, choice.get("finish_reason")


def _candidate_modes(profile: Any, cache_key: tuple[str, str]) -> list[str]:
    requested = _get(profile, "json_mode", "auto") or "auto"
    if requested == "auto":
        cached = _PROBE_CACHE.get(cache_key)
        if cached in MODES:
            return list(MODES[MODES.index(cached) :])
        return list(MODES)
    if requested not in MODES:
        raise LLMError(f"不支持的 json_mode：{requested}")
    return [requested]


def chat_completion(
    profile: Any,
    messages: list[dict[str, str]],
    *,
    json_schema: dict[str, Any] | None = None,
    schema_name: str = "response",
    max_tokens: int | None = None,
    temperature: float | None = None,
    sleep: Callable[[float], None] = time.sleep,
    timeout_s: float | None = None,
) -> ChatResult:
    model = str(_get(profile, "model", "") or "").strip()
    if not model:
        raise LLMError("LLM 模型名不能为空")
    base_url = str(_get(profile, "base_url", "") or "").strip()
    url = endpoint_url(base_url)
    headers = {"Content-Type": "application/json"}
    api_key = str(_get(profile, "api_key", "") or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    requested_mode = _get(profile, "json_mode", "auto") or "auto"
    cache_key = (base_url, model)
    modes = _candidate_modes(profile, cache_key)
    temp = float(_get(profile, "temperature", 0.3) if temperature is None else temperature)
    limit = int(_get(profile, "max_output_tokens", 8192) if max_tokens is None else max_tokens)
    timeout = float(_get(profile, "timeout_s", 120) if timeout_s is None else timeout_s)
    auto = requested_mode == "auto"

    last_error: LLMError | None = None
    for index, mode in enumerate(modes):
        if mode == "json_schema" and json_schema is None:
            # Nothing to enforce structurally; fall through to text.
            if auto:
                continue
            raise LLMError("json_schema 模式需要提供 JSON Schema")
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temp,
            "max_tokens": limit,
            "stream": False,
        }
        if mode == "json_schema":
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": json_schema},
            }
        elif mode == "json_object":
            body["response_format"] = {"type": "json_object"}

        started = time.monotonic()
        try:
            resp = _post_with_retries(url, headers, body, timeout, sleep)
        except LLMHTTPError as exc:
            last_error = exc
            has_next = index < len(modes) - 1
            if auto and exc.status in (400, 422) and has_next:
                # Provider rejects this structured-output mode: degrade and retry.
                continue
            raise
        latency_ms = int((time.monotonic() - started) * 1000)
        try:
            data = resp.json()
        except ValueError as exc:
            raise LLMError(f"LLM 响应不是合法 JSON：{_mask(resp.text)}", detail=resp.text[:500]) from exc
        text, finish_reason = _extract_content(data)
        if auto:
            _PROBE_CACHE[cache_key] = mode
        return ChatResult(
            text=text,
            mode=mode,
            latency_ms=latency_ms,
            usage=data.get("usage") or {},
            finish_reason=finish_reason,
        )
    raise last_error or LLMError("LLM 请求失败")


_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def parse_json_response(text: str) -> dict[str, Any]:
    """Parse a JSON object from raw model text (direct / fenced / first-brace slice)."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("响应为空")
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            return value
        raise ValueError("顶层 JSON 不是对象")
    except json.JSONDecodeError as first_error:
        for match in _FENCE_RE.finditer(raw):
            block = match.group(1).strip()
            try:
                value = json.loads(block)
                if isinstance(value, dict):
                    return value
            except json.JSONDecodeError:
                continue
        for opener, closer in (("{", "}"), ("[", "]")):
            start = raw.find(opener)
            end = raw.rfind(closer)
            if start != -1 and end > start:
                try:
                    value = json.loads(raw[start : end + 1])
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    return value
        raise ValueError(f"无法解析为 JSON 对象：{first_error}") from first_error


def chat_json(
    profile: Any,
    messages: list[dict[str, str]],
    *,
    json_schema: dict[str, Any],
    schema_name: str = "response",
    max_tokens: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> ChatJsonResult:
    """One chat completion expecting JSON, with a single parse-repair round."""
    result = chat_completion(
        profile,
        messages,
        json_schema=json_schema,
        schema_name=schema_name,
        max_tokens=max_tokens,
        sleep=sleep,
    )
    try:
        data = parse_json_response(result.text)
        return ChatJsonResult(data=data, text=result.text, mode=result.mode, latency_ms=result.latency_ms, usage=result.usage)
    except ValueError as exc:
        parse_error = str(exc)

    repair_messages = list(messages) + [
        {"role": "assistant", "content": result.text},
        {
            "role": "user",
            "content": (
                f"上次输出不是合法的 JSON 对象（{parse_error}）。"
                "请只输出一个符合给定 JSON Schema 的合法 JSON 对象，不要任何额外文字或代码块。"
            ),
        },
    ]
    retry = chat_completion(
        profile,
        repair_messages,
        json_schema=json_schema,
        schema_name=schema_name,
        max_tokens=max_tokens,
        sleep=sleep,
    )
    try:
        data = parse_json_response(retry.text)
    except ValueError as exc:
        raise LLMJsonError(f"LLM 返回内容无法解析为 JSON：{exc}") from exc
    return ChatJsonResult(
        data=data,
        text=retry.text,
        mode=retry.mode,
        latency_ms=result.latency_ms + retry.latency_ms,
        usage=retry.usage,
        repaired_parse=True,
    )


def test_connection(profile: Any, *, sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Minimal request to verify URL / API key / model name."""
    base_url = str(_get(profile, "base_url", "") or "").strip()
    model = str(_get(profile, "model", "") or "").strip()
    if not base_url.startswith(("http://", "https://")):
        return {"ok": False, "message": "Base URL 需以 http:// 或 https:// 开头", "latency_ms": None}
    if not model:
        return {"ok": False, "message": "请填写模型名", "latency_ms": None}
    probe = dict(profile) if isinstance(profile, dict) else {
        "base_url": profile.base_url,
        "api_key": profile.api_key,
        "model": profile.model,
        "timeout_s": profile.timeout_s,
    }
    probe["json_mode"] = "text"
    probe["timeout_s"] = min(float(probe.get("timeout_s") or 30), 30.0)
    try:
        result = chat_completion(
            probe,
            [
                {"role": "system", "content": "You are a connectivity probe."},
                {"role": "user", "content": "ping. Reply with OK only."},
            ],
            max_tokens=16,
            temperature=0,
            sleep=sleep,
            timeout_s=probe["timeout_s"],
        )
    except LLMError as exc:
        return {"ok": False, "message": str(exc), "latency_ms": None}
    return {
        "ok": True,
        "message": f"连接成功：模型 {model} 已响应",
        "latency_ms": result.latency_ms,
        "reply": result.text[:80],
    }
