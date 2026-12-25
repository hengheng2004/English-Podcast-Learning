"""Minimal Chrome DevTools Protocol client (headless Chrome via websockets)."""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any

from websockets.sync.client import connect

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


class Chrome:
    def __init__(self, port: int = 9333, width: int = 1440, height: int = 1000):
        self.port = port
        self.profile = Path(f"/tmp/podcast-study-chrome-{port}")
        shutil.rmtree(self.profile, ignore_errors=True)
        self.proc = subprocess.Popen(
            [
                CHROME,
                "--headless=new",
                f"--remote-debugging-port={port}",
                f"--user-data-dir={self.profile}",
                f"--window-size={width},{height}",
                "--mute-audio",
                "--autoplay-policy=no-user-gesture-required",
                "--hide-scrollbars",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-networking",
                "--disable-features=Translate,MediaRouter",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 20
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1) as resp:
                    targets = json.loads(resp.read().decode())
                pages = [t for t in targets if t.get("type") == "page"]
                if pages:
                    self.ws_url = pages[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            if time.time() > deadline:
                raise RuntimeError("Chrome did not start")
            time.sleep(0.25)
        self.ws = connect(self.ws_url, max_size=50 * 1024 * 1024, open_timeout=20)
        self.next_id = 0
        self.events: list[dict[str, Any]] = []
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("Log.enable")
        self.send("DOM.enable")
        self.send("Network.enable")
        self.set_viewport(width, height, mobile=False)

    def send(self, method: str, params: dict[str, Any] | None = None, timeout: float = 30.0) -> dict[str, Any]:
        self.next_id += 1
        msg_id = self.next_id
        self.ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while True:
            remaining = max(0.1, deadline - time.time())
            raw = self.ws.recv(timeout=remaining)
            msg = json.loads(raw)
            if msg.get("id") == msg_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)

    def pump(self, seconds: float = 0.3) -> None:
        """Collect events for a while."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                raw = self.ws.recv(timeout=max(0.05, deadline - time.time()))
            except TimeoutError:
                break
            self.events.append(json.loads(raw))

    def eval(self, expression: str, *, await_promise: bool = True, timeout: float = 30.0) -> Any:
        result = self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": await_promise,
                "returnByValue": True,
                "userGesture": True,
            },
            timeout=timeout,
        )
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            text = details.get("exception", {}).get("description") or details.get("text") or str(details)
            raise RuntimeError(f"JS exception: {text}\nExpression: {expression[:400]}")
        return result.get("result", {}).get("value")

    def wait_for(self, js_condition: str, timeout: float = 20.0, interval: float = 0.2, label: str = "") -> Any:
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            last = self.eval(js_condition)
            if last:
                return last
            time.sleep(interval)
        raise TimeoutError(f"wait_for timed out ({label or js_condition[:80]}); last={last!r}")

    def navigate(self, url: str, wait_ready: float = 0.6) -> None:
        self.send("Page.navigate", {"url": url})
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                state = self.eval("document.readyState", await_promise=False)
                if state == "complete":
                    break
            except Exception:
                pass
            time.sleep(0.15)
        time.sleep(wait_ready)

    def set_viewport(self, width: int, height: int, mobile: bool = False) -> None:
        self.send(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": 1 if not mobile else 2, "mobile": mobile},
        )
        if mobile:
            self.send(
                "Emulation.setUserAgentOverride",
                {
                    "userAgent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
                },
            )
        else:
            self.send(
                "Emulation.setUserAgentOverride",
                {"userAgent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"},
            )

    def click(self, selector_or_js: str) -> Any:
        """Click via JS: selector strings run querySelector; otherwise treat as JS expression returning an element."""
        js = (
            f"(() => {{ const el = document.querySelector({json.dumps(selector_or_js)}); if (!el) return 'NOT_FOUND'; el.scrollIntoView({{block:'center'}}); el.click(); return 'OK'; }})()"
            if not selector_or_js.startswith(("return", "(", "["))
            else f"(() => {{ const el = (() => {{ {selector_or_js} }})(); if (!el) return 'NOT_FOUND'; el.scrollIntoView({{block:'center'}}); el.click(); return 'OK'; }})()"
        )
        return self.eval(js, await_promise=False)

    def press_key(self, key: str, code: str | None = None, key_code: int = 0) -> None:
        code = code or key
        self.send(
            "Input.dispatchKeyEvent",
            {"type": "keyDown", "key": key, "code": code, "windowsVirtualKeyCode": key_code, "nativeVirtualKeyCode": key_code},
        )
        self.send(
            "Input.dispatchKeyEvent",
            {"type": "keyUp", "key": key, "code": code, "windowsVirtualKeyCode": key_code, "nativeVirtualKeyCode": key_code},
        )

    def set_file_input(self, selector: str, files: list[str]) -> None:
        doc = self.send("DOM.getDocument", {"depth": -1})
        node = self.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": selector})
        if not node.get("nodeId"):
            raise RuntimeError(f"file input not found: {selector}")
        self.send("DOM.setFileInputFiles", {"nodeId": node["nodeId"], "files": files})

    def screenshot(self, path: str, full_page: bool = False) -> str:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        kwargs: dict[str, Any] = {"format": "png", "captureBeyondViewport": full_page}
        if full_page:
            metrics = self.send("Page.getLayoutMetrics")
            size = metrics.get("cssContentSize") or metrics.get("contentSize")
            kwargs["clip"] = {"x": 0, "y": 0, "width": size["width"], "height": size["height"], "scale": 1}
        result = self.send("Page.captureScreenshot", kwargs, timeout=60)
        Path(path).write_bytes(base64.b64decode(result["data"]))
        return path

    def js_errors(self) -> list[str]:
        errors: list[str] = []
        self.pump(0.2)
        for event in self.events:
            method = event.get("method")
            params = event.get("params") or {}
            if method == "Runtime.exceptionThrown":
                details = params.get("exceptionDetails") or {}
                desc = (details.get("exception") or {}).get("description") or details.get("text") or str(details)
                errors.append(f"exception: {desc}")
            elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
                args = " ".join(str(a.get("value") or a.get("description") or "") for a in params.get("args") or [])
                errors.append(f"console.error: {args}")
            elif method == "Log.entryAdded":
                entry = params.get("entry") or {}
                if entry.get("level") == "error":
                    errors.append(f"log: {entry.get('text')} {entry.get('url') or ''}")
        self.events = [e for e in self.events if e.get("method") not in ("Runtime.exceptionThrown", "Runtime.consoleAPICalled", "Log.entryAdded")]
        return errors

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        shutil.rmtree(self.profile, ignore_errors=True)
