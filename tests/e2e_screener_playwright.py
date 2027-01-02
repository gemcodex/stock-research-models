#!/usr/bin/env python3
"""Playwright E2E QA verification for the HKEX 100x Dual-Mode Screener Workbench.

Serves the repository root over an ephemeral localhost port using stdlib http.server
and verifies Tab 1 (HKEX Quant Screener), Tab 2 (Backtest Lab), and Tab 3 (Legacy
184-stock multi-market pool) across desktop (1440x900) and mobile (390x844) viewports.

Screenshots are saved strictly outside the git repository in the QA scratch directory.
"""

from __future__ import annotations

import csv
import functools
import http.server
import io
import json
import os
from pathlib import Path
import re
import socketserver
import sys
import threading
import time
from typing import Any

from playwright.sync_api import Page, Response, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[1]
SCREENSHOT_DIR = Path(
    os.environ.get("QA_SCREENSHOT_DIR", "/tmp/hkex_screener_qa_screenshots")
)
BANNED_HOST = "".join(["web", ".ifzq", ".gtimg.cn"])
RULE_STORAGE_KEY = "gemcodex_hkex_quant_rules_v1"
AUTHORIZED_TENCENT_HOST = "proxy.finance.qq.com"
FORBIDDEN_DOLLAR = chr(36)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_static_server(root: Path) -> tuple[ThreadedHTTPServer, int]:
    handler = functools.partial(QuietHandler, directory=str(root))
    server = ThreadedHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def canvas_stats(page: Page, selector: str) -> dict[str, Any]:
    return page.evaluate(
        """(sel) => {
            const c = document.querySelector(sel);
            if (!c) return { found: false, width: 0, height: 0, nonZeroPixels: 0, uniqueColors: 0 };
            const w = c.width;
            const h = c.height;
            if (!w || !h) return { found: true, width: w, height: h, nonZeroPixels: 0, uniqueColors: 0 };
            const ctx = c.getContext('2d');
            if (!ctx) return { found: true, width: w, height: h, nonZeroPixels: 0, uniqueColors: 0 };
            const sw = Math.min(w, 800);
            const sh = Math.min(h, 450);
            const data = ctx.getImageData(0, 0, sw, sh).data;
            let nonZero = 0;
            const colors = new Set();
            const step = Math.max(4, Math.floor(data.length / 8000) * 4);
            for (let i = 0; i < data.length; i += step) {
                const a = data[i + 3];
                if (a > 0) {
                    nonZero++;
                    if (colors.size < 32) {
                        colors.add(`${data[i]},${data[i+1]},${data[i+2]},${a}`);
                    }
                }
            }
            return { found: true, width: w, height: h, nonZeroPixels: nonZero, uniqueColors: colors.size };
        }""",
        selector,
    )


def check_no_horizontal_overflow(page: Page, label: str) -> dict[str, int]:
    metrics = page.evaluate(
        """() => ({
            scrollWidth: document.documentElement.scrollWidth,
            clientWidth: document.documentElement.clientWidth,
            bodyScrollWidth: document.body.scrollWidth,
            innerWidth: window.innerWidth,
        })"""
    )
    assert metrics["scrollWidth"] <= metrics["clientWidth"], (
        f"Horizontal overflow on {label}: {metrics}"
    )
    assert metrics["bodyScrollWidth"] <= metrics["clientWidth"], (
        f"Body horizontal overflow on {label}: {metrics}"
    )
    return metrics


def attach_monitors(
    page: Page,
    base_url: str,
    console_errors: list[str],
    page_errors: list[str],
    bad_local_responses: list[str],
    banned_requests: list[str],
    tencent_requests: list[str],
    ignored_external_errors: list[str],
) -> None:
    def on_console(msg: Any) -> None:
        if msg.type == "error":
            text = msg.text
            if (
                AUTHORIZED_TENCENT_HOST in text
                or "qt.gtimg.cn" in text
                or "Failed to load resource" in text
                and ("qq.com" in text or "gtimg.cn" in text)
            ):
                ignored_external_errors.append(text)
                return
            console_errors.append(text)

    def on_pageerror(err: Any) -> None:
        page_errors.append(str(err))

    def on_request(req: Any) -> None:
        url = req.url
        if BANNED_HOST in url:
            banned_requests.append(url)
        if AUTHORIZED_TENCENT_HOST in url:
            tencent_requests.append(url)

    def on_response(resp: Response) -> None:
        url = resp.url
        if BANNED_HOST in url:
            banned_requests.append(f"{resp.status} {url}")
            return
        if url.startswith(base_url):
            if resp.status >= 400:
                bad_local_responses.append(f"LOCAL_HTTP_{resp.status} {url}")

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("request", on_request)
    page.on("response", on_response)


def check_no_banned_host_or_dollar(text: str, label: str) -> None:
    assert BANNED_HOST not in text, f"Banned legacy host text found in {label}"
    assert FORBIDDEN_DOLLAR not in text and "\uff04" not in text, (
        f"Literal dollar sign found in new HKEX UI text ({label})"
    )


def parse_match_count(text: str) -> int:
    m = re.search(r"([\d,]+)\s*隻", text)
    if not m:
        raise AssertionError(f"Could not parse stock match count from: {text!r}")
    return int(m.group(1).replace(",", ""))


def verify_desktop(base_url: str, summary: dict[str, Any]) -> list[str]:
    saved: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    bad_local_responses: list[str] = []
    banned_requests: list[str] = []
    tencent_requests: list[str] = []
    ignored_external_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            accept_downloads=True,
        )
        page = context.new_page()
        attach_monitors(
            page,
            base_url,
            console_errors,
            page_errors,
            bad_local_responses,
            banned_requests,
            tencent_requests,
            ignored_external_errors,
        )

        # 1. Initial load: Tab 1 default active
        page.goto(f"{base_url}/screener/", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_selector("#q-tbody tr", timeout=20000)
        page.wait_for_timeout(500)

        assert page.locator("#panel-quant").is_visible(), "Tab 1 (#panel-quant) should be visible by default"
        assert not page.locator("#panel-lab").is_visible(), "Tab 2 (#panel-lab) should be hidden by default"
        assert not page.locator("#panel-legacy").is_visible(), "Tab 3 (#panel-legacy) should be hidden by default"
        check_no_horizontal_overflow(page, "desktop tab1")

        # 2. Verify Regime Radar & Southbound Stock Connect Radar
        regime_text = page.locator("#hkex-regime-bar").inner_text()
        assert "bear" in regime_text.lower() or "熊市" in regime_text, (
            f"Expected bear regime in radar bar, got: {regime_text[:200]}"
        )
        assert "22,773" in regime_text or "22773" in regime_text, "HSI close missing from regime bar"
        assert "3,528" in regime_text or "3528" in regime_text, "HSTECH close missing from regime bar"
        check_no_banned_host_or_dollar(page.locator("#panel-quant").inner_text(), "desktop #panel-quant")

        sb_bar = page.locator("#hkex-southbound-bar")
        assert sb_bar.is_visible(), "Expected #hkex-southbound-bar visible on Tab 1"
        sb_text = sb_bar.inner_text()
        assert "南向港股通" in sb_text and "2026-12-" in sb_text, f"Unexpected Southbound bar text: {sb_text[:200]}"
        check_no_banned_host_or_dollar(sb_text, "desktop #hkex-southbound-bar")

        # 3. Verify 2A Amended: sub-1 HKD active stocks visible immediately on default load with 3-4dp
        total_match_text = page.locator("#q-match-summary").inner_text()
        total_default = parse_match_count(total_match_text)
        assert total_default >= 2400, f"Expected full Main Board (~2473) on default load, got {total_default}"

        # Test Layer 5 Southbound filter narrows rows and reset restores total
        page.select_option("#q-sb", "eligible")
        page.wait_for_timeout(150)
        sb_elig_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 500 <= sb_elig_cnt < total_default, f"Unexpected Southbound eligible count: {sb_elig_cnt}"
        page.locator("#q-reset-filters").click()
        page.wait_for_timeout(150)
        assert parse_match_count(page.locator("#q-match-summary").inner_text()) == total_default

        table_text = page.locator("#q-tbody").inner_text()
        assert "01728" in table_text, "Expected sub-1 HKD stock 01728 on default page 1"
        assert re.search(r"0\.\d{3,4}", table_text), "Expected 3-4dp precision for sub-1 HKD stock price on page 1"
        sub1_summary = page.locator("#q-sub1-summary").inner_text()
        assert "1,19" in sub1_summary or "119" in sub1_summary, f"Expected sub-1 HKD count summary, got: {sub1_summary}"

        # Save Tab 1 desktop screenshot (from top so Regime + Southbound radar bars are captured)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(150)
        shot = SCREENSHOT_DIR / "tab1_desktop.png"
        page.screenshot(path=str(shot), full_page=False)
        saved.append(shot.name)

        # Price-tier pill filtering
        page.locator('#hkex-price-pills button[data-q-price="lt_1_hkd"]').click()
        page.wait_for_timeout(200)
        lt1_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 1100 <= lt1_cnt <= 1250, f"Unexpected lt_1_hkd count: {lt1_cnt}"

        page.locator('#hkex-price-pills button[data-q-price="gte_20_hkd"]').click()
        page.wait_for_timeout(200)
        gte20_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 200 <= gte20_cnt <= 400, f"Unexpected gte_20_hkd count: {gte20_cnt}"

        page.locator('#hkex-price-pills button[data-q-price="ALL"]').click()
        page.wait_for_timeout(200)
        assert parse_match_count(page.locator("#q-match-summary").inner_text()) == total_default

        # 4. F1-F7 preset filter chips
        for fam in ["F1", "F2", "F3", "F4", "F5", "F6", "F7"]:
            chip = page.locator(f'#hkex-strategy-chips button[data-q-family="{fam}"]')
            assert chip.count() == 1, f"Missing preset chip {fam}"
        page.locator('#hkex-strategy-chips button[data-q-family="F1"]').click()
        page.wait_for_timeout(200)
        assert page.locator("#hkex-subvariant-row").is_visible(), "Expected F1 sub-variant row"
        f1_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 0 < f1_cnt < total_default, f"F1 filter should narrow pool, got {f1_cnt}"
        page.locator('#hkex-strategy-chips button[data-q-family="ALL"]').click()
        page.wait_for_timeout(200)

        # 5. 6-layer trap shield filters
        page.locator("#q-hide-stale-chk").check()
        page.wait_for_timeout(200)
        active_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 2300 <= active_cnt < total_default, f"Expected active-only count (~2369), got {active_cnt}"

        page.select_option("#q-liq", "core_10m")
        page.wait_for_timeout(150)
        liq_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 550 <= liq_cnt <= 700, f"Expected core_10m active count (~632), got {liq_cnt}"

        page.select_option("#q-liq", "bt_verified_10m")
        page.wait_for_timeout(150)
        bt_liq_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 550 <= bt_liq_cnt <= liq_cnt, f"Expected bt_verified_10m count (~622 <= {liq_cnt}), got {bt_liq_cnt}"

        page.select_option("#q-liq", "core_10m")
        page.wait_for_timeout(150)

        page.select_option("#q-short", "yes")
        page.wait_for_timeout(150)
        short_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 0 < short_cnt <= liq_cnt, f"Short-sell filter should narrow pool, got {short_cnt}"

        page.select_option("#q-div", "bottom_div")
        page.wait_for_timeout(150)
        div_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 0 <= div_cnt <= short_cnt

        page.locator("#q-reset-filters").click()
        page.wait_for_timeout(200)
        assert parse_match_count(page.locator("#q-match-summary").inner_text()) == total_default
        row_01728_badge_txt = page.locator('#q-tbody tr[data-q-open="01728"]').inner_text()
        assert "低流動未驗證" in row_01728_badge_txt, f"Expected 低流動未驗證 badge on 01728, got: {row_01728_badge_txt}"

        # 6. Table <-> Mini-Chart Grid toggle (60D sparklines)
        page.locator("#btn-view-grid").click()
        page.wait_for_timeout(300)
        assert page.locator("#q-grid-view").is_visible(), "Grid view should be visible"
        svg_count = page.locator("#q-grid-view svg").count()
        assert svg_count >= 25, f"Expected >= 25 sparkline SVGs in grid view, got {svg_count}"
        shot_grid = SCREENSHOT_DIR / "tab1_desktop_grid.png"
        page.screenshot(path=str(shot_grid), full_page=False)
        saved.append(shot_grid.name)
        page.locator("#btn-view-table").click()
        page.wait_for_timeout(200)
        assert page.locator("#q-table-view").is_visible(), "Table view should be visible again"

        # 7. Trade Execution & Mini-Backtest Drawer on sub-1 HKD stock 01728
        page.locator('#q-tbody tr[data-q-open="01728"] button[data-q-open="01728"]').click()
        page.wait_for_selector("#hkex-drawer-dialog[open]", timeout=10000)
        page.wait_for_selector(".hkex-tc-card", timeout=10000)
        drawer_text = page.locator("#drawer-trade-card-mount").inner_text()
        check_no_banned_host_or_dollar(drawer_text, "Trade Card drawer")
        assert "0.1127%" in drawer_text, "Expected statutory one-way fee 0.1127%"
        assert "0.0042%" in drawer_text, "Expected CCASS flat settlement fee 0.0042%"
        assert "手" in drawer_text, "Expected integer board-lot calculation"
        assert "0.2650" in drawer_text or "0.265" in drawer_text, "Expected sub-1 HKD 3-4dp price precision in trade card"

        # Test Phase 1/2 toggle & Futu/IBKR broker switch
        before_fees = page.locator('[data-tc="fees"]').inner_text()
        page.locator('.hkex-tc-card select[data-tc-in="broker"]').select_option("ibkr")
        page.wait_for_timeout(150)
        after_fees = page.locator('[data-tc="fees"]').inner_text()
        assert before_fees != after_fees, "Switching broker Futu -> IBKR should update itemized fees"
        page.locator('.hkex-tc-card select[data-tc-in="broker"]').select_option("futu")
        page.locator('.hkex-tc-card select[data-tc-in="phase"]').select_option("1")
        page.wait_for_timeout(150)
        phase1_badge = page.locator('[data-tc="tick-badge"]').inner_text()
        page.locator('.hkex-tc-card select[data-tc-in="phase"]').select_option("2")
        page.wait_for_timeout(150)
        phase2_badge = page.locator('[data-tc="tick-badge"]').inner_text()
        assert phase1_badge and phase2_badge, "Expected tick-size badges for Phase 1 and Phase 2"

        # Verify deep links
        hrefs = page.eval_on_selector_all(
            ".hkex-tc-links a", "els => els.map(e => e.getAttribute('href') || '')"
        )
        assert any("rsi-divergence" in h and "01728" in h for h in hrefs), f"Missing rsi-divergence link: {hrefs}"
        assert any("aastocks" in h.lower() for h in hrefs), f"Missing AAStocks link: {hrefs}"
        assert any("tradingview" in h.lower() for h in hrefs), f"Missing TradingView link: {hrefs}"
        assert any("futunn" in h.lower() or "moomoo" in h.lower() for h in hrefs), f"Missing Futu link: {hrefs}"

        # Wait up to 15s for 2,000-bar mini-backtest to finish (either rendered canvas OR graceful error)
        mb_outcome = "pending"
        deadline = time.time() + 15.0
        while time.time() < deadline:
            err_vis = page.locator('[data-mb="error"]').is_visible()
            cstats = canvas_stats(page, '[data-mb="canvas"]')
            kpis_txt = page.locator('[data-mb="kpis"]').inner_text().strip()
            if err_vis:
                mb_outcome = f"graceful_error: {page.locator('[data-mb=\"error-text\"]').inner_text()[:120]}"
                break
            if cstats["nonZeroPixels"] > 100 and cstats["uniqueColors"] >= 3 and len(kpis_txt) > 10:
                mb_outcome = f"rendered_canvas {cstats}"
                break
            page.wait_for_timeout(300)
        assert mb_outcome != "pending", "Mini-backtest neither rendered canvas nor showed graceful error within 15s"
        summary["miniBacktest01728"] = mb_outcome

        # Capture drawer screenshot
        shot_drawer = SCREENSHOT_DIR / "tab1_desktop_drawer.png"
        page.screenshot(path=str(shot_drawer), full_page=False)
        saved.append(shot_drawer.name)

        # Close drawer
        page.locator("#hkex-drawer-dialog button.close").click()
        page.wait_for_timeout(200)
        assert not page.locator("#hkex-drawer-dialog").evaluate("el => el.open"), "Drawer should close"

        # 7b. Verify half-cent .xx5 3dp precision on 01228 (table + Trade Card drawer)
        page.locator("#q-search").fill("01228")
        page.wait_for_timeout(300)
        row_1228_txt = page.locator('#q-tbody tr[data-q-open="01228"]').inner_text()
        assert "2.065" in row_1228_txt, f"Expected 2.065 in 01228 table row, got: {row_1228_txt}"
        page.locator('#q-tbody tr[data-q-open="01228"] button[data-q-open="01228"]').click()
        page.wait_for_selector("#hkex-drawer-dialog[open]", timeout=10000)
        page.wait_for_selector(".hkex-tc-card", timeout=10000)
        page.wait_for_timeout(500)
        d1228_sub = page.locator("#drawer-sub").inner_text()
        d1228_tc = page.locator("#drawer-trade-card-mount").inner_text()
        assert "2.065 港元" in d1228_sub, f"Expected '2.065 港元' in 01228 drawer subtitle, got: {d1228_sub}"
        assert "2.065 港元" in d1228_tc and ("2,065" in d1228_tc), (
            f"Expected 2.065 港元 and 2,065 lot cost in 01228 Trade Card, got: {d1228_tc[:400]}"
        )
        shot_1228 = SCREENSHOT_DIR / "tab1_desktop_drawer_01228.png"
        page.screenshot(path=str(shot_1228), full_page=False)
        saved.append(shot_1228.name)
        page.locator("#hkex-drawer-dialog button.close").click()
        page.wait_for_timeout(150)
        page.locator("#q-reset-filters").click()
        page.wait_for_timeout(200)

        # 8. Visual AND/OR Rule Builder + localStorage persistence + reload + clean reset
        page.locator("#hkex-rb-details > summary").click()
        page.wait_for_timeout(200)
        page.locator('.hkex-rb-wrap button[data-rb-action="add-rule"]').first.click()
        page.wait_for_timeout(150)
        page.locator('.hkex-rb-wrap select[data-rb-role="field"]').first.select_option("avgTo20M")
        page.wait_for_timeout(100)
        page.locator('.hkex-rb-wrap select[data-rb-role="op"]').first.select_option("gte")
        page.locator('.hkex-rb-wrap input[data-rb-role="value"]').first.fill("10")
        page.locator('.hkex-rb-wrap input[data-rb-role="value"]').first.dispatch_event("change")
        page.wait_for_timeout(250)
        rb_filtered_cnt = parse_match_count(page.locator("#q-match-summary").inner_text())
        assert 550 <= rb_filtered_cnt <= 700, f"Rule avgTo20M >= 10 should yield ~641 stocks, got {rb_filtered_cnt}"

        preset_name = "QA測試核心流動10M"
        page.locator('.hkex-rb-wrap input[data-rb-in="preset-name"]').fill(preset_name)
        page.locator('.hkex-rb-wrap button[data-rb-action="save"]').click()
        page.wait_for_timeout(200)
        ls_raw = page.evaluate(f"() => localStorage.getItem('{RULE_STORAGE_KEY}')")
        assert ls_raw and preset_name in ls_raw, f"Rule preset not persisted to {RULE_STORAGE_KEY}: {ls_raw}"

        # Reload and confirm persistence
        page.reload(wait_until="domcontentloaded", timeout=30000)
        page.wait_for_selector("#q-tbody tr", timeout=20000)
        page.locator("#hkex-rb-details > summary").click()
        page.wait_for_timeout(200)
        saved_options = page.eval_on_selector_all(
            '.hkex-rb-wrap select[data-rb-in="saved-select"] option',
            "els => els.map(e => e.textContent || '')",
        )
        assert any(preset_name in opt for opt in saved_options), (
            f"Saved rule preset did not persist across reload: {saved_options}"
        )
        # Load saved preset, then delete & clear cleanly
        page.locator('.hkex-rb-wrap select[data-rb-in="saved-select"]').select_option(preset_name)
        page.locator('.hkex-rb-wrap button[data-rb-action="load"]').click()
        page.wait_for_timeout(200)
        assert parse_match_count(page.locator("#q-match-summary").inner_text()) == rb_filtered_cnt
        page.locator('.hkex-rb-wrap button[data-rb-action="delete"]').click()
        page.wait_for_timeout(150)
        page.locator('.hkex-rb-wrap button[data-rb-action="clear"]').click()
        page.wait_for_timeout(200)
        assert parse_match_count(page.locator("#q-match-summary").inner_text()) == total_default
        page.locator("#hkex-rb-details > summary").click()

        # 9. 4-stock compare modal with normalized Canvas chart
        chks = page.locator("#q-tbody input[data-q-cmp]")
        assert chks.count() >= 4, "Need at least 4 stocks on page 1"
        for i in range(4):
            chks.nth(i).check()
            page.wait_for_timeout(80)
        assert page.locator("#hkex-compare-dock").is_visible(), "Compare dock should be visible"
        dock_cnt = page.locator("#hkex-compare-dock-cnt").inner_text()
        assert "4 / 4" in dock_cnt, f"Expected 4 / 4 in compare dock, got {dock_cnt}"
        page.locator("#btn-open-compare").click()
        page.wait_for_selector("#hkex-compare-dialog[open]", timeout=10000)
        page.wait_for_timeout(350)
        cmp_stats = canvas_stats(page, "#hkex-compare-canvas")
        assert cmp_stats["nonZeroPixels"] > 100 and cmp_stats["uniqueColors"] >= 4, (
            f"Compare canvas appears blank or single-color: {cmp_stats}"
        )
        cmp_clip = page.evaluate(
            """() => {
                const dlg = document.querySelector('#hkex-compare-dialog');
                const wrap = dlg.querySelector('.canvas-wrap');
                const cv = dlg.querySelector('#hkex-compare-canvas');
                return { wrapH: wrap.getBoundingClientRect().height, canvasH: cv.getBoundingClientRect().height };
            }"""
        )
        assert cmp_clip["wrapH"] + 1 >= cmp_clip["canvasH"], (
            f"Compare canvas is vertically clipped by .canvas-wrap: {cmp_clip}"
        )
        cmp_table_text = page.locator("#hkex-compare-tbody").inner_text()
        assert "[object Object]" not in cmp_table_text, "Compare table contains [object Object]"
        check_no_banned_host_or_dollar(cmp_table_text, "Compare dialog table")
        shot_cmp = SCREENSHOT_DIR / "tab1_desktop_compare.png"
        page.screenshot(path=str(shot_cmp), full_page=False)
        saved.append(shot_cmp.name)
        page.locator("#hkex-compare-dialog button.close").click()
        page.wait_for_timeout(150)
        page.locator("#btn-clear-compare").click()
        page.wait_for_timeout(100)

        # 10. CSV export on Tab 1
        with page.expect_download(timeout=15000) as dl_info:
            page.locator("#btn-export-csv").click()
        download = dl_info.value
        csv_path = download.path()
        assert csv_path is not None, "CSV download path is None"
        csv_raw = Path(csv_path).read_text(encoding="utf-8-sig")
        assert "NaN" not in csv_raw, "CSV export contains NaN"
        assert "undefined" not in csv_raw, "CSV export contains undefined"
        assert "[object Object]" not in csv_raw, "CSV export contains [object Object]"
        assert FORBIDDEN_DOLLAR not in csv_raw, "CSV export contains literal $"
        rows = list(csv.reader(io.StringIO(csv_raw)))
        assert len(rows) >= 2400, f"Expected >= 2400 CSV rows (incl header), got {len(rows)}"
        assert len(rows[0]) >= 10, f"Expected >= 10 CSV columns, got {rows[0]}"
        summary["tab1CsvRows"] = len(rows) - 1
        summary["tab1CsvCols"] = len(rows[0])

        # 11. Tab 2: Strategy Backtest Lab (24 strategies, 50/75/100 bps, <1 vs >=1, 4 baselines, risk signals, disclosure)
        page.locator("#tab-lab").click()
        page.wait_for_timeout(300)
        assert page.locator("#panel-lab").is_visible(), "Tab 2 (#panel-lab) should be visible"
        check_no_horizontal_overflow(page, "desktop tab2")
        lab_text = page.locator("#panel-lab").inner_text()
        check_no_banned_host_or_dollar(lab_text, "desktop #panel-lab")

        lab_rows = page.locator("#lab-tbody tr").count()
        assert lab_rows == 24, f"Expected 24 strategy rows in Tab 2, got {lab_rows}"
        assert "倖存者偏差" in page.locator("#lab-survivorship-banner").inner_text(), "Missing survivorship disclosure"

        baselines_txt = page.locator("#lab-baselines").inner_text()
        for bkey in ["恒生指數", "02800", "等權", "隨機"]:
            assert bkey in baselines_txt, f"Missing baseline {bkey!r} in Tab 2: {baselines_txt[:300]}"

        risk_txt = page.locator("#lab-risk-signals").inner_text()
        assert len(risk_txt) > 50 and ("熊市" in risk_txt or "bear" in risk_txt.lower()), (
            f"Risk signals missing expected content: {risk_txt[:200]}"
        )

        # Cost stress switcher 50 -> 75 -> 100 bps updates numbers
        t50 = page.locator("#lab-tbody").inner_text()
        page.locator('[data-q-cost="75"]').click()
        page.wait_for_timeout(200)
        t75 = page.locator("#lab-tbody").inner_text()
        page.locator('[data-q-cost="100"]').click()
        page.wait_for_timeout(200)
        t100 = page.locator("#lab-tbody").inner_text()
        assert t50 != t75 and t75 != t100, "Cost stress switcher 50/75/100 bps must update leaderboard numbers"
        page.locator('[data-q-cost="50"]').click()
        page.wait_for_timeout(200)

        # Detail panel shows < 1 HKD vs >= 1 HKD breakdown
        detail_txt = page.locator("#lab-detail-panel").inner_text()
        assert ("低於 1 港元" in detail_txt or "< 1" in detail_txt) and ("1 港元以上" in detail_txt or "≥ 1" in detail_txt or ">= 1" in detail_txt), (
            f"Detail panel missing < 1 HKD vs >= 1 HKD breakdown: {detail_txt[:400]}"
        )

        shot_lab = SCREENSHOT_DIR / "tab2_desktop.png"
        page.screenshot(path=str(shot_lab), full_page=False)
        saved.append(shot_lab.name)

        # 11b. Tab 2 v2 Portfolio Simulator & Delisted Archive
        page.wait_for_selector('#lab-portfolio-panel [data-ps="canvas"]', timeout=20000)
        page.wait_for_timeout(500)
        ps_stats = canvas_stats(page, '#lab-portfolio-panel [data-ps="canvas"]')
        assert ps_stats["nonZeroPixels"] > 100 and ps_stats["uniqueColors"] >= 4, (
            f"Portfolio Simulator canvas appears blank or flat: {ps_stats}"
        )
        assert page.locator('#lab-portfolio-panel [data-ps="yearly-tbody"] tr').count() > 0, (
            "Portfolio Simulator yearly breakdown table should have rows"
        )
        # v4/v5 rankMode default (rs_liq_blend -> rs_desc -> liq_desc -> fifo_code), impact, participation cap, ATR14 sizing & diag-bar
        assert page.locator("#ps-rank-mode").count() == 1, "Missing #ps-rank-mode selector"
        assert page.locator("#ps-impact").count() == 1, "Missing #ps-impact selector"
        assert page.locator("#ps-part-cap").count() == 1, "Missing #ps-part-cap selector"
        assert page.locator("#ps-sizing").count() == 1, "Missing #ps-sizing selector"
        assert page.locator("#ps-rank-mode").input_value() == "rs_liq_blend", "Default rank_mode should be rs_liq_blend"
        assert page.locator("#ps-sizing").input_value() == "equal_slot", "Default sizing_mode should be equal_slot"
        rank_diff_blend = page.locator('[data-ps="rank-diff"]').inner_text()
        assert "RS × 流動性雙因子" in rank_diff_blend and "Sharpe 差異" in rank_diff_blend, (
            f"Unexpected blend rank-diff: {rank_diff_blend}"
        )
        diag_init = page.locator('[data-ps="diag-bar"]').inner_text()
        assert (
            "週／月頻 Sharpe" in diag_init
            and "+0.14 / +0.13" in diag_init
            and "零變動日" in diag_init
            and "70.5%" in diag_init
            and "執行成交中位數 ADT20" in diag_init
            and "執行中位數 ATR14" in diag_init
            and "4.30%" in diag_init
            and "前 5 大盈利股集中度" in diag_init
            and "00358" in diag_init
        ), f"Unexpected initial diag-bar: {diag_init}"
        check_no_banned_host_or_dollar(diag_init, "initial [data-ps=diag-bar]")
        kpi_blend = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert "508,506 港元" in kpi_blend, f"Expected 508,506 港元 under rs_liq_blend, got: {kpi_blend}"

        # Test v5/v6 ATR14% sizing modes & honest A/B delta line
        page.select_option("#ps-sizing", "inv_atr_300_def")
        page.wait_for_timeout(200)
        kpi_def = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert kpi_def != kpi_blend and "14.50%" in kpi_def, f"Expected 14.50% MDD under inv_atr_300_def, got: {kpi_def}"
        diff_def = page.locator('[data-ps="rank-diff"]').inner_text()
        assert "倉位配置對照" in diff_def and "反 ATR 防守降回撤" in diff_def and "等槽位" in diff_def, (
            f"Missing sizing A/B delta line: {diff_def}"
        )
        check_no_banned_host_or_dollar(diff_def, "v5 sizing rank-diff")
        page.select_option("#ps-sizing", "inv_atr_400")
        page.wait_for_timeout(150)
        assert "19.70%" in page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        page.select_option("#ps-sizing", "inv_atr_400_balanced")
        page.wait_for_timeout(150)
        kpi_bal = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert "519,946 港元" in kpi_bal and "21.87%" in kpi_bal, f"Unexpected inv_atr_400_balanced KPIs: {kpi_bal}"
        assert "反 ATR 均衡防餓死" in page.locator('[data-ps="rank-diff"]').inner_text()
        page.select_option("#ps-sizing", "risk_1pct_2atr")
        page.wait_for_timeout(150)
        assert "23.09%" in page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        page.select_option("#ps-sizing", "equal_slot")
        page.wait_for_timeout(150)

        page.select_option("#ps-impact", "micro_tick")
        page.wait_for_timeout(200)
        kpi_micro = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert kpi_micro != kpi_blend and "502,156 港元" in kpi_micro, f"Expected 502,156 港元 under micro_tick, got: {kpi_micro}"
        page.select_option("#ps-impact", "fixed")
        page.wait_for_timeout(150)

        page.select_option("#ps-rank-mode", "rs_desc")
        page.wait_for_timeout(200)
        kpi_rs = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert kpi_rs != kpi_blend and "559,420 港元" in kpi_rs, f"Switching to rs_desc failed: {kpi_rs}"

        page.select_option("#ps-rank-mode", "liq_desc")
        page.wait_for_timeout(200)
        kpi_liq = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert kpi_liq != kpi_rs and "462,106 港元" in kpi_liq, f"Switching to liq_desc failed: {kpi_liq}"

        page.select_option("#ps-rank-mode", "fifo_code")
        page.wait_for_timeout(200)
        kpi_fifo = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert kpi_fifo != kpi_liq and "240,439 港元" in kpi_fifo, f"Switching to fifo_code failed: {kpi_fifo}"
        assert "v2 基準" in page.locator('[data-ps="rank-diff"]').inner_text()

        # Test v4/v6 market-impact & participation cap at 10,000,000 HKD
        page.select_option("#ps-rank-mode", "rs_liq_blend")
        page.locator("#ps-capital").fill("10000000")
        page.locator("#ps-capital").dispatch_event("change")
        page.wait_for_timeout(200)
        kpi_10m_fixed = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        page.select_option("#ps-impact", "sqrt_hkex")
        page.wait_for_timeout(200)
        kpi_10m_imp = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert kpi_10m_fixed != kpi_10m_imp, "Changing #ps-impact fixed -> sqrt_hkex should update KPIs"
        diag_10m_imp = page.locator('[data-ps="diag-bar"]').inner_text()
        assert "衝擊" in diag_10m_imp, f"Expected impact bps note in diag-bar: {diag_10m_imp}"
        page.select_option("#ps-impact", "sqrt_stress")
        page.wait_for_timeout(200)
        kpi_10m_stress = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert kpi_10m_imp != kpi_10m_stress, "Changing #ps-impact sqrt_hkex -> sqrt_stress should update KPIs"
        page.select_option("#ps-impact", "sqrt_hkex")
        page.select_option("#ps-part-cap", "2")
        page.wait_for_timeout(200)
        diag_10m_cap = page.locator('[data-ps="diag-bar"]').inner_text()
        assert "流動性縮倉" in diag_10m_cap and "13 筆" in diag_10m_cap, (
            f"Expected 13 capped trades at 10M 2% cap under rs_liq_blend: {diag_10m_cap}"
        )
        check_no_banned_host_or_dollar(diag_10m_cap, "10M cap2 [data-ps=diag-bar]")

        # Reset back to default 500k fixed native all for clean screenshot
        page.locator("#ps-capital").fill("500000")
        page.locator("#ps-capital").dispatch_event("change")
        page.select_option("#ps-impact", "fixed")
        page.select_option("#ps-part-cap", "none")
        page.select_option("#ps-sizing", "equal_slot")
        page.select_option("#ps-bear", "cash_100")
        page.wait_for_timeout(200)
        kpi_cash = page.locator('#lab-portfolio-panel [data-ps="kpis"]').inner_text()
        assert kpi_cash != kpi_blend, "Changing #ps-bear native -> cash_100 should update KPIs"
        page.select_option("#ps-bear", "native")
        page.select_option("#ps-price", "all")
        page.wait_for_timeout(200)
        page.locator("#lab-portfolio-panel").scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        shot_ps = SCREENSHOT_DIR / "tab2_desktop_portfolio.png"
        page.screenshot(path=str(shot_ps), full_page=False)
        saved.append(shot_ps.name)

        page.wait_for_selector("#q-delisted-tbody tr", timeout=15000)
        delisted_panel = page.locator("#lab-delisted-panel")
        check_no_banned_host_or_dollar(delisted_panel.inner_text(), "desktop #lab-delisted-panel")
        assert page.locator("#q-surv-audit-box").is_visible(), "Expected #q-surv-audit-box survivorship comparison section"
        assert "倖存者偏差實證對照" in delisted_panel.inner_text()
        page.locator("#q-delisted-search").fill("00011")
        page.wait_for_timeout(150)
        delisted_row_txt = page.locator("#q-delisted-tbody").inner_text()
        assert "00011" in delisted_row_txt, f"Expected 00011 in delisted search results, got: {delisted_row_txt}"
        page.locator("#q-delisted-search").fill("")
        page.wait_for_timeout(150)
        delisted_panel.scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        shot_del = SCREENSHOT_DIR / "tab2_desktop_delisted.png"
        page.screenshot(path=str(shot_del), full_page=False)
        saved.append(shot_del.name)

        # 12. Tab 3: Legacy 184-stock pool intact
        page.locator("#tab-legacy").click()
        page.wait_for_timeout(500)
        assert page.locator("#panel-legacy").is_visible(), "Tab 3 (#panel-legacy) should be visible"
        check_no_horizontal_overflow(page, "desktop tab3")
        page.wait_for_selector("#screener-tbody tr", timeout=15000)
        legacy_rows = page.locator("#screener-tbody tr").count()
        assert legacy_rows >= 180, f"Expected ~184 legacy pool rows, got {legacy_rows}"
        summary["legacyPoolRows"] = legacy_rows

        browser.close()

    # Check monitors
    assert not banned_requests, f"Banned legacy host requested: {banned_requests}"
    assert not bad_local_responses, f"Local 4xx/5xx responses: {bad_local_responses}"
    assert not page_errors, f"Desktop pageerror(s): {page_errors}"
    assert not console_errors, f"Desktop console.error(s): {console_errors}"
    summary["desktopTencentRequests"] = len(tencent_requests)
    summary["desktopIgnoredExternalErrors"] = len(ignored_external_errors)
    summary["totalDefaultStocks"] = total_default
    summary["activeStocks"] = active_cnt
    summary["core10mActiveStocks"] = liq_cnt
    summary["lt1HkdStocks"] = lt1_cnt
    return saved


def verify_mobile(base_url: str, summary: dict[str, Any]) -> list[str]:
    saved: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    bad_local_responses: list[str] = []
    banned_requests: list[str] = []
    tencent_requests: list[str] = []
    ignored_external_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 390, "height": 844},
            has_touch=True,
            is_mobile=True,
        )
        page = context.new_page()
        attach_monitors(
            page,
            base_url,
            console_errors,
            page_errors,
            bad_local_responses,
            banned_requests,
            tencent_requests,
            ignored_external_errors,
        )

        page.goto(f"{base_url}/screener/", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_selector("#q-tbody tr", timeout=20000)
        page.wait_for_timeout(400)

        # Verify ALL 3 workbench tabs fit completely inside 390px viewport with zero clipping
        for tid in ("#tab-quant", "#tab-lab", "#tab-legacy"):
            box = page.locator(tid).bounding_box()
            assert box is not None, f"Missing bounding box for {tid}"
            assert box["x"] >= -0.5 and box["x"] + box["width"] <= 390.5, (
                f"Mobile tab {tid} clips outside 390px viewport: {box}"
            )

        m1 = check_no_horizontal_overflow(page, "mobile 390x844 tab1")
        shot_m1 = SCREENSHOT_DIR / "tab1_mobile.png"
        page.screenshot(path=str(shot_m1), full_page=False)
        saved.append(shot_m1.name)

        # Open drawer on mobile and check zero horizontal overflow
        page.locator('#q-tbody tr[data-q-open="01728"] button[data-q-open="01728"]').click()
        page.wait_for_selector("#hkex-drawer-dialog[open]", timeout=10000)
        page.wait_for_selector(".hkex-tc-card", timeout=10000)
        page.wait_for_timeout(800)
        m_drawer = check_no_horizontal_overflow(page, "mobile 390x844 tab1 drawer")
        shot_md = SCREENSHOT_DIR / "tab1_mobile_drawer.png"
        page.screenshot(path=str(shot_md), full_page=False)
        saved.append(shot_md.name)
        page.locator("#hkex-drawer-dialog button.close").click()
        page.wait_for_timeout(200)

        # Tab 2 on mobile
        page.locator("#tab-lab").click()
        page.wait_for_selector('#lab-portfolio-panel [data-ps="canvas"]', timeout=20000)
        page.wait_for_timeout(400)
        m2 = check_no_horizontal_overflow(page, "mobile 390x844 tab2")
        shot_m2 = SCREENSHOT_DIR / "tab2_mobile.png"
        page.screenshot(path=str(shot_m2), full_page=False)
        saved.append(shot_m2.name)

        page.locator("#lab-portfolio-panel").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        for ctrl_id in (
            "#ps-capital",
            "#ps-slots",
            "#ps-cost",
            "#ps-bear",
            "#ps-price",
            "#ps-rank-mode",
            "#ps-impact",
            "#ps-part-cap",
            "#ps-sizing",
        ):
            cbox = page.locator(ctrl_id).bounding_box()
            assert cbox is not None and cbox["width"] >= 300, (
                f"Mobile control {ctrl_id} should span single-column full width (>=300px): {cbox}"
            )
        m2p = check_no_horizontal_overflow(page, "mobile 390x844 tab2 portfolio")
        shot_m2p = SCREENSHOT_DIR / "tab2_mobile_portfolio.png"
        page.screenshot(path=str(shot_m2p), full_page=False)
        saved.append(shot_m2p.name)

        # Tab 3 on mobile
        page.locator("#tab-legacy").click()
        page.wait_for_timeout(400)
        m3 = check_no_horizontal_overflow(page, "mobile 390x844 tab3")

        browser.close()

    assert not banned_requests, f"Mobile banned legacy host requested: {banned_requests}"
    assert not bad_local_responses, f"Mobile local 4xx/5xx responses: {bad_local_responses}"
    assert not page_errors, f"Mobile pageerror(s): {page_errors}"
    assert not console_errors, f"Mobile console.error(s): {console_errors}"
    summary["mobileOverflow"] = {"tab1": m1, "drawer": m_drawer, "tab2": m2, "tab2Portfolio": m2p, "tab3": m3}
    summary["mobileIgnoredExternalErrors"] = len(ignored_external_errors)
    return saved


def main() -> int:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    server, port = start_static_server(REPO_ROOT)
    base_url = f"http://127.0.0.1:{port}"
    summary: dict[str, Any] = {}
    try:
        desktop_shots = verify_desktop(base_url, summary)
        mobile_shots = verify_mobile(base_url, summary)
        summary["screenshots"] = desktop_shots + mobile_shots
        print("E2E_SCREENER_PLAYWRIGHT_OK")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
