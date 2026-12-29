#!/usr/bin/env python
"""Browser smoke test driving headless Chrome through CDP (no Playwright needed).

Prerequisites:
  - API + worker + mock LLM running on 127.0.0.1:8000 / 18081 (see README「端到端验证」)
  - Google Chrome installed
  - web/dist freshly built (`cd web && pnpm build`)

Usage:
    .venv/bin/python scripts/browser_smoke.py [--base http://127.0.0.1:8000] [--shots /tmp/podcast-study-shots]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from cdp_client import Chrome

SAMPLE_AUDIO = "/tmp/sample-en.mp3"
DEMO_TITLE = "示例播客 · 影子跟读入门"


def js_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def el_by_text(text: str, *, exact: bool = False, tags: str = 'button, a, [role="menuitem"], [role="tab"]') -> str:
    match = (
        f"e.textContent.trim() === {js_str(text)}"
        if exact
        else f"e.textContent.replace(/\\s+/g, ' ').includes({js_str(text)})"
    )
    return f"""[...document.querySelectorAll({js_str(tags)})].find(e => e.offsetParent !== null && {match})"""


def real_click(page: Chrome, js_el: str, label: str = "") -> None:
    rect = page.eval(
        f"""(() => {{ const el = ({js_el}); if (!el) return null; el.scrollIntoView({{block:'center', inline:'center'}}); const r = el.getBoundingClientRect(); return {{x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height}}; }})()""",
        await_promise=False,
    )
    if not rect or rect["w"] <= 0 or rect["h"] <= 0:
        raise AssertionError(f"element not clickable: {label or js_el}")
    page.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": rect["x"], "y": rect["y"], "button": "none", "clickCount": 0})
    page.send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": rect["x"], "y": rect["y"], "button": "left", "clickCount": 1})
    page.send("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": rect["x"], "y": rect["y"], "button": "left", "clickCount": 1})
    time.sleep(0.12)


def js_click(page: Chrome, js_el: str, label: str = "") -> None:
    result = page.eval(
        f"""(() => {{ const el = ({js_el}); if (!el) return 'NOT_FOUND'; el.scrollIntoView({{block:'center'}}); el.click(); return 'OK'; }})()""",
        await_promise=False,
    )
    if result != "OK":
        raise AssertionError(f"JS click failed: {label or js_el}")


def active_index(page: Chrome) -> int:
    return int(page.eval("[...document.querySelectorAll('.lyric-line')].findIndex(el => el.classList.contains('is-active'))", await_promise=False))


def active_cue_id(page: Chrome) -> str | None:
    return page.eval("(document.querySelector('.lyric-line.is-active') || {}).dataset ? document.querySelector('.lyric-line.is-active').dataset.cueId : null", await_promise=False)


def current_time(page: Chrome) -> str:
    return str(page.eval("document.querySelector('[data-testid=\"current-time\"]')?.textContent || ''", await_promise=False))


def is_playing(page: Chrome) -> bool:
    return page.eval("document.querySelector('[data-testid=\"play-toggle\"]')?.getAttribute('aria-label')", await_promise=False) == "暂停"


def body_text(page: Chrome) -> str:
    return str(page.eval("document.body.innerText", await_promise=False))


def ensure_no_overflow(page: Chrome, label: str) -> None:
    metrics = page.eval("({sw: document.documentElement.scrollWidth, iw: window.innerWidth})", await_promise=False)
    if metrics["sw"] > metrics["iw"] + 2:
        raise AssertionError(f"horizontal overflow in {label}: scrollWidth={metrics['sw']} innerWidth={metrics['iw']}")


def step(name: str) -> None:
    print(f"\n── {name}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--shots", default="/tmp/podcast-study-shots")
    parser.add_argument("--port", type=int, default=9333)
    args = parser.parse_args()
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    base = args.base.rstrip("/")
    errors: list[str] = []

    def drain(page: Chrome, where: str) -> None:
        found = page.js_errors()
        for item in found:
            line = f"[{where}] {item}"
            if line not in errors:
                errors.append(line)

    page = Chrome(port=args.port, width=1440, height=1000)
    try:
        # ------------------------------------------------------------------ Home
        step("1. 首页：历史列表与上传区")
        page.navigate(f"{base}/")
        page.wait_for(f"document.body.innerText.includes('精听库') && document.body.innerText.includes({js_str(DEMO_TITLE)})", label="home loaded")
        text = body_text(page)
        assert "拖入音视频" in text and "回声跟读" in text
        assert "Mock Demo LLM" not in text
        page.screenshot(str(shots / "01_home.png"), full_page=True)
        ensure_no_overflow(page, "home desktop")
        drain(page, "home")
        print("  ✓ 首页渲染、示例剧集可见")

        # ------------------------------------------------------------------ Upload via UI
        step("2. 上传新剧集（文件选择框 → 标题 → 开始上传 → 跳转详情页）")
        page.set_file_input('input[type="file"]', [SAMPLE_AUDIO])
        page.wait_for(f"document.body.innerText.includes('开始上传')", timeout=5, label="upload selection panel")
        assert "sample-en.mp3" in body_text(page)
        real_click(page, el_by_text("开始上传"), "开始上传")
        page.wait_for("location.pathname.startsWith('/episodes/')", timeout=15, label="navigate to episode")
        uploaded_id = str(page.eval("location.pathname.split('/').pop()", await_promise=False))
        print(f"  ✓ 已跳转到详情页：{uploaded_id}")
        page.wait_for(
            "document.querySelectorAll('.lyric-line').length >= 9 && document.body.innerText.includes('核心词汇') && !document.body.innerText.includes('正在处理 ·')",
            timeout=120,
            label="episode processed",
        )
        page.wait_for(
            "document.querySelectorAll('.lyric-line').length >= 9 && document.querySelectorAll('section[id^=\"note-\"]').length === 8 && [...document.querySelectorAll('span')].some(e => e.textContent.trim() === '已完成')",
            timeout=120,
            label="episode processed and notes ready",
        )
        print("  ✓ 后台处理完成：字幕行数 =", page.eval("document.querySelectorAll('.lyric-line').length", await_promise=False))
        drain(page, "episode-ready")

        # ------------------------------------------------------------------ Episode layout
        step("3. 详情页：字幕、目录、7 个模块 + 个人摘抄、播放器")
        line_count = int(page.eval("document.querySelectorAll('.lyric-line').length", await_promise=False))
        assert line_count == 9, line_count
        sections = int(page.eval("document.querySelectorAll('section[id^=\"note-\"]').length", await_promise=False))
        assert sections == 8, sections
        toc = int(page.eval("document.querySelectorAll('[data-toc-chip]').length", await_promise=False))
        assert toc == 8, f"toc chips={toc}"
        # left player sticky height sane
        dims = page.eval("(() => { const p = document.querySelector('.stage-panel'); const r = p.getBoundingClientRect(); return {h: Math.round(r.height), w: Math.round(r.width), top: Math.round(r.top)}; })()", await_promise=False)
        print("  ✓ player panel:", dims)
        assert dims["h"] > 600 and dims["w"] > 500
        page.screenshot(str(shots / "02_episode.png"))
        page.screenshot(str(shots / "02_episode_full.png"), full_page=True)
        ensure_no_overflow(page, "episode desktop")

        # ------------------------------------------------------------------ Lyric click seek
        step("4. 点击歌词跳转 + 高亮")
        before_time = current_time(page)
        js_click(page, "document.querySelectorAll('.lyric-line')[3]", "lyric line 4")
        page.wait_for("document.querySelectorAll('.lyric-line')[3].classList.contains('is-active')", timeout=4, label="line 4 active")
        page.wait_for("document.querySelectorAll('.lyric-line')[3].classList.contains('is-flash')", timeout=2, label="line 4 flash")
        page.wait_for(
            f"document.querySelector('[data-testid=\"current-time\"]').textContent !== {js_str(before_time)}",
            timeout=3,
            label="progress time updated after seek",
        )
        after_time = current_time(page)
        assert after_time != before_time, f"time did not change: {before_time} -> {after_time}"
        print(f"  ✓ 点击第 4 句：{before_time} → {after_time}，active/flash 状态正确")

        # ------------------------------------------------------------------ Play / pause / seek
        step("5. 播放、暂停、倍速、逐词高亮")
        real_click(page, "document.querySelector('[data-testid=\"play-toggle\"]')", "play")
        page.wait_for("document.querySelector('[data-testid=\"play-toggle\"]').getAttribute('aria-label') === '暂停'", timeout=3, label="playing")
        t1 = current_time(page)
        time.sleep(1.4)
        t2 = current_time(page)
        assert t1 != t2, f"playback time did not advance: {t1} == {t2}"
        real_click(page, "document.querySelector('[data-testid=\"play-toggle\"]')", "pause")
        page.wait_for("document.querySelector('[data-testid=\"play-toggle\"]').getAttribute('aria-label') === '播放'", timeout=3, label="paused")
        print(f"  ✓ 播放推进：{t1} → {t2}，暂停正常")

        # speed dropdown (Radix opens on pointerdown -> real click)
        real_click(page, el_by_text("1×", exact=True), "speed trigger")
        page.wait_for(f"!!({el_by_text('1.5×')})", timeout=3, label="speed menu open")
        real_click(page, el_by_text("1.5×"), "1.5x option")
        page.wait_for(f"!!({el_by_text('1.5×', exact=True)})", timeout=3, label="speed applied")
        print("  ✓ 倍速切换到 1.5×")
        # reset to 1x
        real_click(page, el_by_text("1.5×", exact=True), "speed trigger")
        page.wait_for(f"!!({el_by_text('1×')})", timeout=3, label="speed menu open 2")
        real_click(page, el_by_text("1×"), "1x option")
        page.wait_for(f"!!({el_by_text('1×', exact=True)})", timeout=3, label="speed reset")

        # word highlight
        real_click(page, el_by_text("Aa"), "word highlight")
        page.wait_for("!!document.querySelector('.lyric-line.is-active.word-hl')", timeout=3, label="word highlight on")
        assert page.eval("document.querySelectorAll('.lyric-line.is-active.word-hl .lyric-word').length", await_promise=False) > 0
        print("  ✓ 逐词高亮开关生效")

        # ------------------------------------------------------------------ Loops & keyboard
        step("6. 单句循环 / A-B 循环 / 快捷键")
        real_click(page, el_by_text("单句循环"), "loop cue")
        page.wait_for(f"!!({el_by_text('单句循环')}).classList.contains('is-on')", timeout=2, label="loop cue on")
        assert "1 次" in body_text(page) and "3 次" in body_text(page)
        real_click(page, el_by_text("单句循环"), "loop cue off")
        real_click(page, el_by_text("A-B 循环"), "ab loop")
        page.wait_for(f"!!({el_by_text('A-B 循环')}).classList.contains('is-on')", timeout=2, label="ab on")
        assert "设 A" in body_text(page) and "设 B" in body_text(page)
        real_click(page, el_by_text("A-B 循环"), "ab loop off")
        print("  ✓ 单句循环、A-B 循环开关与次数选项正常")

        start_idx = active_index(page)
        page.press_key("ArrowDown", "ArrowDown", 40)
        page.wait_for(f"[...document.querySelectorAll('.lyric-line')].findIndex(el => el.classList.contains('is-active')) === {start_idx + 1}", timeout=3, label="ArrowDown next cue")
        page.press_key("ArrowUp", "ArrowUp", 38)
        page.wait_for(f"[...document.querySelectorAll('.lyric-line')].findIndex(el => el.classList.contains('is-active')) === {start_idx}", timeout=3, label="ArrowUp prev cue")
        page.press_key("[", "BracketLeft", 219)
        page.wait_for(f"!!({el_by_text('0.75×', exact=True)})", timeout=3, label="slow down")
        page.press_key("]", "BracketRight", 221)
        page.wait_for(f"!!({el_by_text('1×', exact=True)})", timeout=3, label="speed up")
        print("  ✓ 方向键切句、[ / ] 调速正常")

        # ------------------------------------------------------------------ Shadowing mode
        step("7. 跟读模式：自动暂停 → 空格跳过停顿 → 进入下一句")
        js_click(page, "document.querySelector('.lyric-line[data-cue-id=\"c008\"]')", "cue c008")
        page.wait_for("document.querySelector('.lyric-line.is-active')?.dataset.cueId === 'c008'", timeout=3, label="c008 active")
        real_click(page, el_by_text("跟读模式"), "shadowing on")
        page.wait_for(f"!!({el_by_text('跟读模式')}).classList.contains('is-on')", timeout=2, label="shadowing chip on")
        page.wait_for("document.body.innerText.includes('跟读中')", timeout=4, label="shadowing wait appears")
        paused_during_wait = not is_playing(page)
        wait_text = str(page.eval("(document.body.innerText.match(/跟读中[^\\n]*/) || [''])[0]", await_promise=False))
        print("  ✓ 句子播完自动暂停，提示：", wait_text, "| paused:", paused_during_wait)
        assert paused_during_wait
        time.sleep(0.3)
        real_click(page, "document.querySelector('[data-testid=\"play-toggle\"]')", "skip wait via play button")
        page.wait_for("document.querySelector('.lyric-line.is-active')?.dataset.cueId === 'c009' && document.querySelector('[data-testid=\"play-toggle\"]').getAttribute('aria-label') === '暂停'", timeout=4, label="advanced to c009 and playing")
        print("  ✓ 空格/播放键跳过停顿并进入下一句 c009")
        # pause and turn shadowing off
        real_click(page, "document.querySelector('[data-testid=\"play-toggle\"]')", "pause")
        page.wait_for("document.querySelector('[data-testid=\"play-toggle\"]').getAttribute('aria-label') === '播放'", timeout=3, label="paused 2")
        real_click(page, el_by_text("跟读模式"), "shadowing off")

        # ------------------------------------------------------------------ Notes interactions
        step("8. 笔记：时间戳跳转、语言切换、收藏")
        js_click(page, "document.querySelector('[data-toc-chip=\"overview\"]')", "TOC overview")
        time.sleep(0.4)
        # note item timestamp
        ok = page.eval(
            """(() => { const btn = document.querySelector('#note-vocabulary button[title^="跳到原句"]'); if (!btn) return false; btn.scrollIntoView({block:'center'}); btn.click(); return true; })()""",
            await_promise=False,
        )
        assert ok, "vocabulary timestamp button not found"
        page.wait_for("document.querySelector('.lyric-line.is-active')?.dataset.cueId === 'c002'", timeout=4, label="note anchor seek")
        page.wait_for("document.querySelector('.lyric-line.is-flash')?.dataset.cueId === 'c002'", timeout=2, label="note anchor flash")
        flash_idx = active_index(page)
        assert flash_idx == 1, flash_idx
        print("  ✓ 点击词汇时间戳 → 跳到 c002 并闪烁高亮")

        # language switch: 仅英文
        visible_tabs = "[...document.querySelectorAll('[role=tablist] [role=tab]')].filter(e => e.offsetParent !== null)"
        js_click(page, f"{visible_tabs}.find(b => b.textContent.trim() === '仅英文')", "lang EN")
        page.wait_for("!document.body.innerText.includes('本期是一段影子跟读入门示例')", timeout=3, label="zh summary hidden")
        assert "This sample episode introduces shadowing" in body_text(page)
        js_click(page, f"{visible_tabs}.find(b => b.textContent.trim() === '仅中文')", "lang 中")
        page.wait_for("document.body.innerText.includes('本期是一段影子跟读入门示例')", timeout=3, label="zh summary shown")
        assert "This sample episode introduces shadowing" not in body_text(page)
        js_click(page, f"{visible_tabs}.find(b => b.textContent.trim() === '双语')", "lang both")
        page.wait_for("document.body.innerText.includes('This sample episode introduces shadowing')", timeout=3, label="en summary shown again")
        print("  ✓ 双语 / 仅中文 / 仅英文 切换正常")

        # favorite the first vocabulary item
        real_click(page, "document.querySelector('#note-vocabulary article button[title=\"收藏\"]')", "favorite vocab")
        page.wait_for("document.querySelector('#note-vocabulary article button[aria-pressed=\"true\"]') !== null", timeout=4, label="favorite toggled")
        print("  ✓ 收藏词汇条目")

        # regenerate single module (vocabulary) and wait until fresh content arrives
        before_updated = page.eval(
            f"fetch('/api/episodes/{uploaded_id}/notes').then(r => r.json()).then(d => d.modules.find(m => m.module === 'vocabulary').updated_at)",
        )
        js_click(page, el_by_text("重新生成", exact=True, tags="#note-vocabulary button"), "regenerate vocabulary")
        page.wait_for(
            f"fetch('/api/episodes/{uploaded_id}/notes').then(r => r.json()).then(d => {{ const m = d.modules.find(x => x.module === 'vocabulary'); return m.status === 'ready' && m.updated_at !== {js_str(before_updated)}; }})",
            timeout=20,
            label="regenerated vocabulary",
            interval=0.4,
        )
        page.wait_for("document.querySelectorAll('#note-vocabulary article').length >= 2", timeout=6, label="vocab cards rerendered")
        print("  ✓ 单模块重新生成完成并自动刷新")
        drain(page, "after-regenerate")

        # ------------------------------------------------------------------ Review page
        step("9. 复习页：收藏汇总与回到原句")
        page.navigate(f"{base}/review")
        page.wait_for(f"document.body.innerText.includes('复习') && document.body.innerText.includes('shadowing')", label="review loaded")
        assert "回到原句" in body_text(page)
        page.screenshot(str(shots / "03_review.png"), full_page=True)
        ensure_no_overflow(page, "review desktop")
        js_click(page, el_by_text("回到原句"), "back to cue from review")
        page.wait_for(f"location.pathname === '/episodes/{uploaded_id}'", timeout=6, label="review -> episode")
        page.wait_for("document.querySelector('.lyric-line.is-active')?.dataset.cueId === 'c002'", timeout=8, label="review cue seek")
        page.wait_for("document.querySelector('.lyric-line.is-flash')?.dataset.cueId === 'c002'", timeout=2, label="review cue flash")
        assert "cue=" not in str(page.eval("location.search", await_promise=False))
        print("  ✓ 从复习页回到原剧集并定位到收藏的句子")
        drain(page, "review")

        # ------------------------------------------------------------------ Settings
        step("10. 设置页：LLM Profile、转写后端、模型与存储")
        page.navigate(f"{base}/settings")
        page.wait_for("document.body.innerText.includes('LLM 笔记模型') && document.body.innerText.includes('Mock Demo LLM')", label="settings loaded")
        page.wait_for("document.body.innerText.includes('当前启用')", timeout=4, label="active profile badge")
        s_text = body_text(page)
        assert "Qwen3-ASR-0.6B" in s_text and "推荐 · 轻量" in s_text
        selected_backend = page.eval("document.querySelector('button[aria-pressed=\"true\"]')?.innerText || ''", await_promise=False)
        assert "Qwen3-ASR-0.6B" in selected_backend, selected_backend
        downloaded = int(page.eval("[...document.querySelectorAll('span')].filter(e => e.textContent.trim() === '已下载').length", await_promise=False))
        assert downloaded >= 3, downloaded
        page.screenshot(str(shots / "04_settings.png"), full_page=True)
        ensure_no_overflow(page, "settings desktop")
        # profile dialog + preset
        real_click(page, el_by_text("新增 Profile"), "add profile")
        page.wait_for("!!document.querySelector('[role=dialog]')", timeout=3, label="profile dialog")
        real_click(page, el_by_text("OpenAI", exact=True, tags="[role=dialog] button"), "preset OpenAI")
        page.wait_for("document.querySelector('[role=dialog] input[placeholder=\"https://api.deepseek.com/v1\"]')?.value === 'https://api.openai.com/v1'", timeout=3, label="preset applied")
        page.screenshot(str(shots / "04b_profile_dialog.png"))
        real_click(page, el_by_text("取消", exact=True, tags="[role=dialog] button"), "cancel dialog")
        page.wait_for("!document.querySelector('[role=dialog]')", timeout=3, label="dialog closed")
        print("  ✓ Profile 列表、默认 0.6B 后端、模型状态、新增 Profile 对话框与预设填充正常")
        drain(page, "settings")

        # ------------------------------------------------------------------ Delete uploaded test episode via UI
        step("11. 删除测试剧集（确认对话框）")
        page.navigate(f"{base}/episodes/{uploaded_id}")
        page.wait_for("!!document.querySelector('button[aria-label=\"删除该剧集\"]')", label="episode header loaded")
        real_click(page, "document.querySelector('button[aria-label=\"删除该剧集\"]')", "delete episode")
        page.wait_for("!!document.querySelector('[role=dialog]')", timeout=3, label="delete dialog")
        page.screenshot(str(shots / "05_delete_dialog.png"))
        real_click(page, "[...document.querySelectorAll('[role=dialog] button')].find(b => b.textContent.trim() === '删除')", "confirm delete")
        page.wait_for("location.pathname === '/'", timeout=6, label="back home after delete")
        page.wait_for("document.body.innerText.includes('精听库') && document.body.innerText.includes(" + js_str(DEMO_TITLE) + ")", timeout=8, label="home reloaded")
        cards = int(page.eval("[...document.querySelectorAll('article[role=link]')].length", await_promise=False))
        assert cards == 1, f"expected 1 remaining episode card, got {cards}"
        print("  ✓ 删除成功，列表恢复 1 期示例剧集")
        drain(page, "delete")

        # ------------------------------------------------------------------ Mobile
        step("12. 移动端：字幕/笔记切换、迷你播放条、无横向溢出")
        page.set_viewport(390, 844, mobile=True)
        page.navigate(f"{base}/")
        page.wait_for(f"document.body.innerText.includes({js_str(DEMO_TITLE)})", label="mobile home")
        page.screenshot(str(shots / "06_mobile_home.png"))
        ensure_no_overflow(page, "home mobile")

        demo_id = page.eval("(async () => { const r = await fetch('/api/episodes'); return (await r.json()).items[0].id; })()")
        page.navigate(f"{base}/episodes/{demo_id}")
        page.wait_for("document.querySelectorAll('.lyric-line').length >= 9", timeout=15, label="mobile episode loaded")
        time.sleep(0.5)
        page.screenshot(str(shots / "07_mobile_lyrics.png"))
        ensure_no_overflow(page, "episode mobile lyrics")
        js_click(page, el_by_text("笔记", exact=True, tags="[role=tab]"), "mobile notes tab")
        page.wait_for("!!document.querySelector('[data-testid=\"mini-player\"]') && document.querySelector('[data-testid=\"mini-player\"]').offsetParent !== null", timeout=3, label="mini player visible")
        time.sleep(0.4)
        page.screenshot(str(shots / "08_mobile_notes.png"))
        ensure_no_overflow(page, "episode mobile notes")
        # mini player play/pause works
        real_click(page, "[...document.querySelectorAll('[data-testid=\"mini-player\"] button')].find(b => b.getAttribute('aria-label') === '播放')", "mini play")
        page.wait_for("[...document.querySelectorAll('[data-testid=\"mini-player\"] button')].some(b => b.getAttribute('aria-label') === '暂停')", timeout=3, label="mini player playing")
        real_click(page, "[...document.querySelectorAll('[data-testid=\"mini-player\"] button')].find(b => b.getAttribute('aria-label') === '暂停')", "mini pause")
        print("  ✓ 移动端字幕/笔记切换、迷你播放条播放暂停正常")
        page.set_viewport(1440, 1000, mobile=False)
        drain(page, "mobile")

    finally:
        page.close()

    print("\n══════════ 结果 ══════════")
    if errors:
        print(f"发现 {len(errors)} 条浏览器错误/警告：")
        for item in errors:
            print("  -", item)
        return 1
    print("全部浏览器冒烟测试通过，无 console error / JS exception。")
    print("截图目录：", shots)
    return 0


if __name__ == "__main__":
    sys.exit(main())
