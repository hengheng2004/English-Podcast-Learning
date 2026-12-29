#!/usr/bin/env python
"""Browser smoke test for selection mode, excerpts, delete/copy and manual-item preservation.

Run against an isolated data dir + API/mock LLM (see README or dev notes). Example:
    PODCAST_STUDY_DATA_DIR=/tmp/ps-e2e python -m uvicorn server.app.main:app --port 8010
    PODCAST_STUDY_DATA_DIR=/tmp/ps-e2e python scripts/mock_llm_server.py --port 18082
    python scripts/selection_smoke.py --base http://127.0.0.1:8010 --episode ep_845b7364cfb9
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from cdp_client import Chrome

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
    time.sleep(0.15)


def body_text(page: Chrome) -> str:
    return str(page.eval("document.body.innerText", await_promise=False))


def select_in_cue(page: Chrome, cue_id: str, substring: str) -> str:
    result = page.eval(
        f"""(() => {{
            const line = document.querySelector('.lyric-line[data-cue-id={js_str(cue_id)}]');
            if (!line) return 'NO_LINE';
            const walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
            const nodes = [];
            let full = '';
            while (walker.nextNode()) {{
                const n = walker.currentNode;
                if (n.parentElement && n.parentElement.closest('.lyric-index')) continue;
                nodes.push({{ node: n, start: full.length }});
                full += n.textContent || '';
            }}
            const idx = full.indexOf({js_str(substring)});
            if (idx < 0) return 'NOT_FOUND:' + full;
            const endIdx = idx + {len(substring)};
            let startNode = null, startOff = 0, endNode = null, endOff = 0;
            for (const item of nodes) {{
                const len = item.node.textContent.length;
                if (!startNode && idx >= item.start && idx < item.start + len) {{
                    startNode = item.node;
                    startOff = idx - item.start;
                }}
                if (endIdx > item.start && endIdx <= item.start + len) {{
                    endNode = item.node;
                    endOff = endIdx - item.start;
                }}
            }}
            if (!startNode || !endNode) return 'SPAN_FAILED';
            const range = document.createRange();
            range.setStart(startNode, startOff);
            range.setEnd(endNode, endOff);
            const sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
            document.dispatchEvent(new Event('selectionchange'));
            return sel.toString();
        }})()""",
        await_promise=False,
    )
    return str(result)


def select_across_cues(page: Chrome, cue_a: str, max_chars: int = 8) -> str:
    result = page.eval(
        f"""(() => {{
            const lineA = document.querySelector('.lyric-line[data-cue-id={js_str(cue_a)}] .lyric-word');
            const lines = [...document.querySelectorAll('.lyric-line')];
            const idxA = lines.findIndex(el => el.dataset.cueId === {js_str(cue_a)});
            const lineB = lines[idxA + 1];
            if (!lineA || !lineB) return 'NO_LINES';
            const nodeA = lineA.firstChild;
            const walker = document.createTreeWalker(lineB, NodeFilter.SHOW_TEXT);
            let nodeB = null;
            while (walker.nextNode()) {{
                const n = walker.currentNode;
                if (n.parentElement && n.parentElement.closest('.lyric-index')) continue;
                nodeB = n;
                break;
            }}
            if (!nodeA || !nodeB || !nodeB.textContent) return 'NO_TEXT';
            const range = document.createRange();
            range.setStart(nodeA, 0);
            range.setEnd(nodeB, Math.min({max_chars}, nodeB.textContent.length));
            const sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
            document.dispatchEvent(new Event('selectionchange'));
            return sel.toString();
        }})()""",
        await_promise=False,
    )
    return str(result)


def clear_selection(page: Chrome) -> None:
    page.eval("window.getSelection()?.removeAllRanges(); document.dispatchEvent(new Event('selectionchange')); true", await_promise=False)
    time.sleep(0.15)


def note_count(page: Chrome, module: str) -> int:
    return int(page.eval(f"document.querySelectorAll('#note-{module} article').length", await_promise=False))


def wait_notes_count(page: Chrome, module: str, expected: int, timeout: float = 12.0) -> None:
    page.wait_for(
        f"document.querySelectorAll('#note-{module} article').length === {expected}",
        timeout=timeout,
        label=f"{module} cards = {expected}",
    )


def step(name: str) -> None:
    print(f"\n── {name}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8010")
    parser.add_argument("--episode", default="ep_845b7364cfb9")
    parser.add_argument("--shots", default="/tmp/podcast-study-selection-shots")
    parser.add_argument("--port", type=int, default=9334)
    args = parser.parse_args()
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    base = args.base.rstrip("/")
    errors: list[str] = []

    def drain(page: Chrome, where: str) -> None:
        for item in page.js_errors():
            errors.append(f"[{where}] {item}")

    page = Chrome(port=args.port, width=1440, height=1000)
    try:
        try:
            page.send(
                "Browser.grantPermissions",
                {"permissions": ["clipboardReadWrite", "clipboardSanitizedWrite"], "origin": base},
            )
        except Exception as exc:  # noqa: BLE001
            print(f"  (clipboard permission grant skipped: {exc})")

        step("1. 打开示例剧集详情页（8 个区块 + 目录 8 项）")
        page.navigate(f"{base}/episodes/{args.episode}")
        page.wait_for(
            "document.querySelectorAll('.lyric-line').length >= 9 && document.querySelectorAll('section[id^=\"note-\"]').length === 8",
            timeout=20,
            label="episode ready",
        )
        page.wait_for("!!document.querySelector('#note-excerpts')", timeout=4, label="excerpts section")
        assert int(page.eval("document.querySelectorAll('[data-toc-chip]').length", await_promise=False)) == 8
        assert "个人摘抄" in body_text(page)
        page.screenshot(str(shots / "01_episode.png"))
        drain(page, "episode")

        step("2. 播放中进入选择模式 → 自动暂停、禁止点击跳句、滚轮仍可滚动")
        real_click(page, "document.querySelector('[data-testid=\"play-toggle\"]')", "play")
        page.wait_for(
            "document.querySelector('[data-testid=\"play-toggle\"]').getAttribute('aria-label') === '暂停'",
            timeout=4,
            label="playing",
        )
        real_click(page, "document.querySelector('[data-testid=\"selection-mode-toggle\"]')", "selection mode")
        page.wait_for(
            "document.querySelector('[data-testid=\"selection-mode-toggle\"]').getAttribute('aria-pressed') === 'true'",
            timeout=3,
            label="selection mode on",
        )
        page.wait_for(
            "document.querySelector('[data-testid=\"play-toggle\"]').getAttribute('aria-label') === '播放'",
            timeout=3,
            label="paused by selection mode",
        )
        assert page.eval("document.querySelectorAll('button.lyric-line').length", await_promise=False) == 0
        active_before = page.eval("document.querySelector('.lyric-line.is-active')?.dataset.cueId", await_promise=False)
        js_click_line = page.eval(
            "(() => { const el = document.querySelectorAll('.lyric-line')[3]; el.click(); return el.dataset.cueId; })()",
            await_promise=False,
        )
        time.sleep(0.2)
        active_after = page.eval("document.querySelector('.lyric-line.is-active')?.dataset.cueId", await_promise=False)
        assert active_before == active_after, f"click should not seek in selection mode: {active_before} -> {active_after} ({js_click_line})"
        wheel = page.eval(
            """(() => {
                const v = document.querySelector('.lyrics-viewport');
                const t = document.querySelector('.lyrics-track');
                const before = t.style.transform;
                v.dispatchEvent(new WheelEvent('wheel', { deltaY: -160, bubbles: true, cancelable: true }));
                return { before, after: t.style.transform };
            })()""",
            await_promise=False,
        )
        assert wheel["before"] != wheel["after"], f"wheel did not pan: {wheel}"
        print(f"  ✓ 进入模式自动暂停；点击不跳句（active={active_after}）；滚轮可滚动")

        step("3. 跨句选择提示「请在同一句内选择」")
        selected = select_across_cues(page, "c001")
        assert selected and not selected.startswith("NO_"), f"cross select failed: {selected}"
        page.wait_for(
            f"document.querySelector('[data-testid=\"selection-action-bar\"]')?.innerText.includes('请在同一句内选择')",
            timeout=3,
            label="cross-cue warning",
        )
        page.screenshot(str(shots / "02_cross_cue_warning.png"))
        clear_selection(page)
        page.wait_for("!document.querySelector('[data-testid=\"selection-action-bar\"]')", timeout=2, label="warning cleared")
        print("  ✓ 跨句选择被拦截并提示")

        step("4. 同句划词 → ＋单词（真实点击操作条）")
        vocab_before = note_count(page, "vocabulary")
        picked = select_in_cue(page, "c002", "real conversations")
        assert picked == "real conversations", picked
        page.wait_for("!!document.querySelector('[data-testid=\"selection-action-bar\"]')", timeout=3, label="action bar")
        page.wait_for(
            "!!document.querySelector('[data-selection-action=\"vocabulary\"]')",
            timeout=2,
            label="vocab button",
        )
        page.screenshot(str(shots / "03_selection_bar.png"))
        real_click(page, "document.querySelector('[data-selection-action=\"vocabulary\"]')", "add vocabulary")
        wait_notes_count(page, "vocabulary", vocab_before + 1)
        page.wait_for("!document.querySelector('[data-testid=\"selection-action-bar\"]')", timeout=3, label="bar cleared")
        assert page.eval(
            "[...document.querySelectorAll('#note-vocabulary article')].some(a => a.innerText.includes('手动'))",
            await_promise=False,
        )
        manual_vocab_id = page.eval(
            "(() => { const a = [...document.querySelectorAll('#note-vocabulary article')].find(a => a.innerText.includes('手动')); return a ? a.dataset.itemId : null; })()",
            await_promise=False,
        )
        assert manual_vocab_id and manual_vocab_id.startswith("vocab_u_"), manual_vocab_id
        print(f"  ✓ 已添加手动单词条目 {manual_vocab_id}（卡片高亮/标记）")

        step("5. ＋词组 / ＋地道表达 / ＋长难句（整句）")
        phrases_before = note_count(page, "phrases")
        picked = select_in_cue(page, "c005", "a short example")
        assert picked == "a short example", picked
        page.wait_for("!!document.querySelector('[data-selection-action=\"phrases\"]')", timeout=3, label="phrases btn")
        real_click(page, "document.querySelector('[data-selection-action=\"phrases\"]')", "add phrase")
        wait_notes_count(page, "phrases", phrases_before + 1)
        page.wait_for("!document.querySelector('[data-testid=\"selection-action-bar\"]')", timeout=3, label="bar clear 2")

        expressions_before = note_count(page, "expressions")
        picked = select_in_cue(page, "c007", "but now I know")
        assert picked == "but now I know", picked
        page.wait_for("!!document.querySelector('[data-selection-action=\"expressions\"]')", timeout=3, label="expr btn")
        real_click(page, "document.querySelector('[data-selection-action=\"expressions\"]')", "add expression")
        wait_notes_count(page, "expressions", expressions_before + 1)
        page.wait_for("!document.querySelector('[data-testid=\"selection-action-bar\"]')", timeout=3, label="bar clear 3")

        hard_before = note_count(page, "hard_sentences")
        # select only a fragment in c008; stored quote must be the full cue sentence
        picked = select_in_cue(page, "c008", "Great")
        assert picked == "Great", picked
        page.wait_for("!!document.querySelector('[data-selection-action=\"hard_sentences\"]')", timeout=3, label="hard btn")
        real_click(page, "document.querySelector('[data-selection-action=\"hard_sentences\"]')", "add hard sentence")
        wait_notes_count(page, "hard_sentences", hard_before + 1)
        page.wait_for("!document.querySelector('[data-testid=\"selection-action-bar\"]')", timeout=3, label="bar clear 4")
        hard_ok = page.eval(
            "[...document.querySelectorAll('#note-hard_sentences article')].some(a => a.innerText.includes('Great job.') && a.innerText.includes('手动'))",
            await_promise=False,
        )
        assert hard_ok, "hard sentence card should use the full cue sentence"
        print("  ✓ 词组、地道表达、长难句（整句）均已追加并刷新")

        step("6. ＋摘抄（选择片段）→ 原文 + 中文翻译")
        picked = select_in_cue(page, "c009", "one more time")
        assert picked == "one more time", picked
        page.wait_for("!!document.querySelector('[data-selection-action=\"excerpts\"]')", timeout=3, label="excerpt btn")
        real_click(page, "document.querySelector('[data-selection-action=\"excerpts\"]')", "add excerpt")
        page.wait_for(
            "document.querySelectorAll('#note-excerpts article').length === 1",
            timeout=12,
            label="excerpt added",
        )
        page.wait_for("!document.querySelector('[data-testid=\"selection-action-bar\"]')", timeout=3, label="bar clear 5")
        excerpt_ok = page.eval(
            "(() => { const a = document.querySelector('#note-excerpts article'); return a ? { text: a.innerText, ts: !!a.querySelector('button[title^=\"跳到原句\"]') } : null; })()",
            await_promise=False,
        )
        assert excerpt_ok and "one more time" in excerpt_ok["text"] and "再来一次" in excerpt_ok["text"], excerpt_ok
        assert excerpt_ok["ts"], "selection excerpt should have timestamp jump"
        page.screenshot(str(shots / "04_excerpt_added.png"))
        print("  ✓ 划词摘抄写入第 8 区块：原文 + 中文翻译 + 时间戳")

        step("7. 手动添加/编辑/复制/删除摘抄")
        real_click(page, "document.querySelector('[data-testid=\"add-excerpt\"]')", "add excerpt manually")
        page.wait_for("!!document.querySelector('[role=dialog]')", timeout=3, label="excerpt dialog")
        page.eval(
            """(() => {
                const setText = (el, value) => {
                    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
                    setter.call(el, value);
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                };
                const areas = [...document.querySelectorAll('[role=dialog] textarea')];
                setText(areas[0], 'Manual E2E excerpt.');
                setText(areas[1], '手动端到端测试。');
                return true;
            })()""",
            await_promise=False,
        )
        real_click(page, "[...document.querySelectorAll('[role=dialog] button')].find(b => b.textContent.trim() === '保存')", "save excerpt")
        page.wait_for("!document.querySelector('[role=dialog]')", timeout=4, label="excerpt saved")
        page.wait_for("document.querySelectorAll('#note-excerpts article').length === 2", timeout=8, label="manual excerpt card")
        manual_excerpt_id = page.eval(
            "(() => { const a = [...document.querySelectorAll('#note-excerpts article')].find(a => a.innerText.includes('Manual E2E excerpt.')); return a ? a.dataset.itemId : null; })()",
            await_promise=False,
        )
        assert manual_excerpt_id, "manual excerpt card missing"
        no_ts = page.eval(
            f"(() => {{ const a = document.querySelector('#note-excerpts article[data-item-id=\"{manual_excerpt_id}\"]'); return a && !a.querySelector('button[title^=\"跳到原句\"]'); }})()",
            await_promise=False,
        )
        assert no_ts, "manual excerpt should not show timestamp"
        # edit translation
        real_click(
            page,
            f"document.querySelector('#note-excerpts article[data-item-id=\"{manual_excerpt_id}\"] button[title=\"编辑摘抄\"]')",
            "edit excerpt",
        )
        page.wait_for("!!document.querySelector('[role=dialog] textarea')", timeout=3, label="edit dialog")
        page.eval(
            """(() => {
                const el = [...document.querySelectorAll('[role=dialog] textarea')][1];
                const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
                setter.call(el, '修改后的翻译。');
                el.dispatchEvent(new Event('input', { bubbles: true }));
                return true;
            })()""",
            await_promise=False,
        )
        real_click(page, "[...document.querySelectorAll('[role=dialog] button')].find(b => b.textContent.trim() === '保存')", "save edit")
        page.wait_for("!document.querySelector('[role=dialog]')", timeout=4, label="edit saved")
        page.wait_for(
            f"document.querySelector('#note-excerpts article[data-item-id=\"{manual_excerpt_id}\"]')?.innerText.includes('修改后的翻译。')",
            timeout=6,
            label="edited translation visible",
        )

        # copy excerpt card
        real_click(
            page,
            f"document.querySelector('#note-excerpts article[data-item-id=\"{manual_excerpt_id}\"] button[title=\"复制摘抄\"]')",
            "copy excerpt",
        )
        time.sleep(0.25)
        clipped = page.eval("navigator.clipboard.readText().catch(e => 'ERR:' + e.message)", await_promise=True)
        assert "Manual E2E excerpt." in str(clipped) and "修改后的翻译。" in str(clipped), clipped
        print(f"  ✓ 手动摘抄：无时间戳；编辑与复制正常（剪贴板={str(clipped)!r}）")

        # copy a vocab card (the manual one)
        real_click(
            page,
            f"document.querySelector('#note-vocabulary article[data-item-id=\"{manual_vocab_id}\"] button[title=\"复制整张卡片\"]')",
            "copy vocab",
        )
        time.sleep(0.25)
        clipped2 = str(page.eval("navigator.clipboard.readText().catch(e => 'ERR:' + e.message)", await_promise=True))
        assert "conversations" in clipped2 and "原文：" in clipped2, clipped2
        print(f"  ✓ 复制整张词汇卡片（剪贴板={clipped2!r}）")

        step("8. 重新生成单词模块：保留手动条目（id 不变）")
        before_updated = page.eval(
            f"fetch('/api/episodes/{args.episode}/notes').then(r => r.json()).then(d => d.modules.find(m => m.module === 'vocabulary').updated_at)",
            await_promise=True,
        )
        real_click(
            page,
            "document.querySelector('#note-vocabulary button[title^=\"重新生成本模块\"]')",
            "regenerate vocabulary",
        )
        page.wait_for(
            f"fetch('/api/episodes/{args.episode}/notes').then(r => r.json()).then(d => {{ const m = d.modules.find(x => x.module === 'vocabulary'); return m.status === 'ready' && m.updated_at !== {js_str(str(before_updated))}; }})",
            timeout=20,
            interval=0.4,
            label="vocabulary regenerated",
        )
        page.wait_for(
            f"!!document.querySelector('#note-vocabulary article[data-item-id=\"{manual_vocab_id}\"]')",
            timeout=8,
            label="manual vocab kept after regenerate",
        )
        assert "手动" in page.eval(
            f"document.querySelector('#note-vocabulary article[data-item-id=\"{manual_vocab_id}\"]').innerText",
            await_promise=False,
        )
        print("  ✓ 重新生成后手动单词条目仍在且 id 未变")

        step("9. 删除条目（二次确认）与删除摘抄")
        vocab_now = note_count(page, "vocabulary")
        real_click(
            page,
            f"document.querySelector('#note-vocabulary article[data-item-id=\"{manual_vocab_id}\"] button[title=\"删除条目\"]')",
            "delete vocab request",
        )
        page.wait_for(
            f"document.querySelector('#note-vocabulary article[data-item-id=\"{manual_vocab_id}\"]')?.innerText.includes('删除这条？')",
            timeout=3,
            label="inline confirm",
        )
        real_click(
            page,
            f"document.querySelector('#note-vocabulary article[data-item-id=\"{manual_vocab_id}\"]') && [...document.querySelectorAll('#note-vocabulary article[data-item-id=\"{manual_vocab_id}\"] button')].find(b => b.textContent.trim() === '确认')",
            "confirm delete vocab",
        )
        wait_notes_count(page, "vocabulary", vocab_now - 1)
        assert not page.eval(
            f"!!document.querySelector('#note-vocabulary article[data-item-id=\"{manual_vocab_id}\"]')",
            await_promise=False,
        )
        real_click(
            page,
            f"document.querySelector('#note-excerpts article[data-item-id=\"{manual_excerpt_id}\"] button[title=\"删除摘抄\"]')",
            "delete excerpt request",
        )
        real_click(
            page,
            f"document.querySelector('#note-excerpts article[data-item-id=\"{manual_excerpt_id}\"]') && [...document.querySelectorAll('#note-excerpts article[data-item-id=\"{manual_excerpt_id}\"] button')].find(b => b.textContent.trim() === '确认')",
            "confirm delete excerpt",
        )
        page.wait_for("document.querySelectorAll('#note-excerpts article').length === 1", timeout=8, label="excerpt deleted")
        print("  ✓ 删除手动单词条目与手动摘抄成功")

        step("10. Esc 退出选择模式；再次进入后点播放退出并恢复点击跳句")
        page.press_key("Escape", "Escape", 27)
        page.wait_for(
            "document.querySelector('[data-testid=\"selection-mode-toggle\"]').getAttribute('aria-pressed') === 'false'",
            timeout=3,
            label="esc exits selection",
        )
        page.wait_for("document.querySelectorAll('button.lyric-line').length >= 9", timeout=3, label="buttons restored")
        before_idx = page.eval(
            "[...document.querySelectorAll('.lyric-line')].findIndex(e => e.classList.contains('is-active'))",
            await_promise=False,
        )
        page.eval("document.querySelectorAll('.lyric-line')[3].click(); true", await_promise=False)
        page.wait_for(
            f"[...document.querySelectorAll('.lyric-line')].findIndex(e => e.classList.contains('is-active')) === 3",
            timeout=3,
            label="click seek works after exit",
        )
        # re-enter selection mode then press play -> exits mode and starts playing
        real_click(page, "document.querySelector('[data-testid=\"selection-mode-toggle\"]')", "selection mode again")
        page.wait_for(
            "document.querySelector('[data-testid=\"selection-mode-toggle\"]').getAttribute('aria-pressed') === 'true'",
            timeout=3,
            label="selection mode on again",
        )
        real_click(page, "document.querySelector('[data-testid=\"play-toggle\"]')", "play exits selection mode")
        page.wait_for(
            "document.querySelector('[data-testid=\"selection-mode-toggle\"]').getAttribute('aria-pressed') === 'false' && document.querySelectorAll('button.lyric-line').length >= 9",
            timeout=4,
            label="play exits selection mode",
        )
        page.wait_for(
            "document.querySelector('[data-testid=\"play-toggle\"]').getAttribute('aria-label') === '暂停'",
            timeout=3,
            label="playing after exit",
        )
        real_click(page, "document.querySelector('[data-testid=\"play-toggle\"]')", "pause final")
        print("  ✓ Esc/播放退出选择模式并恢复原有点击跳句与播放")

        page.screenshot(str(shots / "05_final_notes.png"), full_page=True)
        ensure = page.eval("({sw: document.documentElement.scrollWidth, iw: window.innerWidth})", await_promise=False)
        assert ensure["sw"] <= ensure["iw"] + 2, f"horizontal overflow: {ensure}"
        drain(page, "final")
        if errors:
            print("\nJS errors:")
            for e in errors:
                print(" ", e)
            return 1
        print("\n全部选择模式 / 摘抄 / 删除 / 复制 / 重生成保留 流程通过 ✓")
        return 0
    finally:
        page.close()


if __name__ == "__main__":
    sys.exit(main())
