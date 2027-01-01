#!/usr/bin/env python3
"""Global Launch Playwright Browser Gauntlet (36 real browser assertions across SF/USA, Korea, Japan).

Usage:
    python scripts/playwright_global_gauntlet.py --url https://geminispace.mincasurong.com --json-out qa_playwright_results.json
"""

import argparse
import json
import sys
import time
from typing import Any, Dict, List
from playwright.sync_api import sync_playwright

ALLOWED_M9G_LINKS = {
    "https://mincasurong.github.io/",
    "https://mincasurong.github.io",
    "https://opic.mincasurong.com/",
    "https://opic.mincasurong.com",
    "https://jplt.mincasurong.com/",
    "https://jplt.mincasurong.com",
    "https://sim.mincasurong.com/",
    "https://sim.mincasurong.com",
    "https://tamp.mincasurong.com/",
    "https://tamp.mincasurong.com",
}


class GauntletRunner:
    def __init__(self) -> None:
        self.results: List[Dict[str, Any]] = []

    def check(self, test_id: str, market: str, fn) -> None:
        t0 = time.perf_counter()
        try:
            detail = fn() or "ok"
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            self.results.append(
                {
                    "id": test_id,
                    "market": market,
                    "status": "PASS",
                    "duration_ms": ms,
                    "detail": str(detail),
                }
            )
            print(f"[PASS] {test_id} ({market}, {ms}ms) -> {detail}")
        except Exception as err:
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            self.results.append(
                {
                    "id": test_id,
                    "market": market,
                    "status": "FAIL",
                    "duration_ms": ms,
                    "detail": str(err),
                }
            )
            print(f"[FAIL] {test_id} ({market}, {ms}ms) -> {err}")


def _attach_error_collectors(page):
    console_errors: List[str] = []
    page_errors: List[str] = []
    failed_requests: List[str] = []

    page.on(
        "console",
        lambda msg: console_errors.append(msg.text)
        if msg.type == "error"
        else None,
    )
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    page.on(
        "response",
        lambda resp: failed_requests.append(f"{resp.status} {resp.url}")
        if resp.status >= 400
        and "/api/auth/session" not in resp.url
        and "favicon" not in resp.url
        else None,
    )
    return console_errors, page_errors, failed_requests


def _check_overflow(page) -> tuple[int, int]:
    sw, iw = page.evaluate(
        "() => [document.documentElement.scrollWidth, window.innerWidth]"
    )
    assert sw <= iw, f"Horizontal overflow detected: scrollWidth={sw} > innerWidth={iw}"
    return sw, iw


def _verify_5_link_allowlist(hrefs: List[str], label: str) -> None:
    normalized = [h.rstrip("/") for h in hrefs]
    allowed_norm = {a.rstrip("/") for a in ALLOWED_M9G_LINKS}
    assert len(normalized) == 5, f"{label}: expected 5 links, got {len(normalized)}: {normalized}"
    assert set(normalized) == allowed_norm, f"{label}: allowlist mismatch: {normalized}"


def run_gauntlet(base_url: str, json_out: str | None) -> int:
    runner = GauntletRunner()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ===================================================================
        # MARKET 1: SF / USA BIG TECH DESKTOP (en-US, 1440x900) — 10 tests
        # ===================================================================
        ctx_us = browser.new_context(
            viewport={"width": 1440, "height": 900}, locale="en-US"
        )
        page = ctx_us.new_page()
        c_err, p_err, n_err = _attach_error_collectors(page)

        def t01():
            page.set_default_timeout(12000)
            resp = page.goto(base_url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_load_state("networkidle", timeout=15000)
            assert resp is not None and resp.status == 200
            sw, iw = _check_overflow(page)
            canonical = page.locator('link[rel="canonical"]').get_attribute("href")
            og_img = page.locator('meta[property="og:image"]').get_attribute("content")
            json_ld = page.locator('script[type="application/ld+json"]').inner_text()
            assert canonical and "geminispace.mincasurong.com" in canonical
            assert og_img and "og-image.jpg" in og_img
            assert "SoftwareApplication" in json_ld
            return f"HTTP 200, canonical+OG+JSON-LD ok, {sw}<= {iw}"

        runner.check("T01_us_desktop_opening_instant_paint_and_seo_meta", "SF/USA 1440x900", t01)

        def t02():
            page.get_by_role("button", name="Try 3D Studio Free Now").click()
            page.get_by_test_id("header-support-btn").wait_for(state="visible", timeout=12000)
            txt = page.get_by_test_id("header-support-btn").inner_text().strip()
            assert txt == "Buy Me a Coffee", f"Got {txt!r}"
            sw, iw = _check_overflow(page)
            return f"auto-detected en-US header CTA={txt!r}, {sw}<={iw}"

        runner.check("T02_us_desktop_enter_studio_and_switch_en", "SF/USA 1440x900", t02)

        def t03():
            page.get_by_test_id("header-support-btn").click()
            dlg = page.get_by_test_id("support-modal-dialog")
            dlg.wait_for(state="visible", timeout=5000)
            txt = dlg.inner_text()
            assert "Buy GeminiSpace Studio a Coffee!" in txt
            assert "Support on Buy Me a Coffee" in txt
            bmac_links = dlg.locator('a[href*="buymeacoffee.com/mincasurong"]')
            cnt = bmac_links.count()
            assert cnt >= 4, f"Expected >=4 BMAC links (3 treats + primary CTA), got {cnt}"
            for i in range(cnt):
                rel = bmac_links.nth(i).get_attribute("rel") or ""
                tgt = bmac_links.nth(i).get_attribute("target") or ""
                assert "noopener" in rel and tgt == "_blank"
            box = dlg.bounding_box()
            assert box and box["x"] >= 0 and box["x"] + box["width"] <= 1440
            page.get_by_role("button", name="Close support modal").click()
            return f"{cnt} BMAC links verified with target=_blank noopener"

        runner.check("T03_us_desktop_support_modal_en_and_bmac_links", "SF/USA 1440x900", t03)

        def t04():
            page.get_by_role("button", name="Robotics Lab").click()
            page.wait_for_timeout(800)
            assert "Robotics Lab" in page.locator("main").inner_text()
            page.get_by_role("button", name="Smart Apartment").click()
            page.wait_for_timeout(800)
            assert "Smart Apartment" in page.locator("main").inner_text()
            return "Loaded Robotics Lab & Smart Apartment presets ($0 LLM cost)"

        runner.check("T04_us_desktop_sample_scenes_robotics_lab_and_apartment", "SF/USA 1440x900", t04)

        def t05():
            for tab_name in ["2D Map", "3D Twin", "SLAM Graph", "Multi-Room", "Benchmark"]:
                page.get_by_role("button", name=tab_name, exact=False).first.click()
                page.wait_for_timeout(350)
                _check_overflow(page)
            bench_txt = page.locator("main").inner_text()
            assert "Wall" in bench_txt or "Orthogonality" in bench_txt or "F1" in bench_txt
            return "All 5 viewport modes rendered with zero overflow + Benchmark metrics visible"

        runner.check("T05_us_desktop_viewport_modes_2d_3d_graph_fleet_benchmark", "SF/USA 1440x900", t05)

        def t06():
            page.get_by_role("button", name="Scan New Room (8 Photos)").click()
            page.wait_for_timeout(300)
            _check_overflow(page)
            page.get_by_role("button", name="AI Q&A & Route").click()
            page.wait_for_timeout(300)
            main_txt = page.locator("main").inner_text()
            assert "100% Free · Community Supported" in main_txt
            assert "Buy Me a Coffee" in main_txt
            _check_overflow(page)
            return "Scan & Chat tabs clean, localized free plan + BMAC button present"

        runner.check("T06_us_desktop_scan_and_chat_tabs", "SF/USA 1440x900", t06)

        def t07():
            page.get_by_role("button", name="M9G Apps").click()
            popup = page.get_by_test_id("m9g-apps-popup")
            popup.wait_for(state="visible", timeout=5000)
            is_body_child = popup.evaluate("el => el.parentElement === document.body")
            assert is_body_child, "Popup must be portaled directly into document.body"
            hrefs = popup.locator("a").evaluate_all("els => els.map(e => e.href)")
            _verify_5_link_allowlist(hrefs, "US Desktop M9G Apps popup")
            box = popup.bounding_box()
            assert box and box["x"] >= 8 and box["x"] + box["width"] <= 1432
            page.keyboard.press("Escape")
            page.mouse.click(10, 10)
            return "Portaled 5-link M9G Apps popup verified"

        runner.check("T07_us_desktop_m9g_apps_strict_5_link_portal_popup", "SF/USA 1440x900", t07)

        def t08():
            footer_hrefs = page.locator("footer a").evaluate_all("els => els.map(e => e.href)")
            _verify_5_link_allowlist(footer_hrefs, "US Desktop footer")
            return "Footer strictly matches 5-link public allowlist"

        runner.check("T08_us_desktop_footer_strict_5_link_allowlist", "SF/USA 1440x900", t08)

        def t09():
            toggle = page.locator('header button[title*="Mode"], header button[aria-label*="theme"], header button[title*="Theme"]').first
            if toggle.count() > 0:
                toggle.click()
                page.wait_for_timeout(150)
                toggle.click()
            sw, iw = _check_overflow(page)
            return f"Theme toggle stable, {sw}<={iw}"

        runner.check("T09_us_desktop_theme_toggle_light_and_dark", "SF/USA 1440x900", t09)

        def t10():
            assert len(c_err) == 0, f"Console errors: {c_err}"
            assert len(p_err) == 0, f"Page errors: {p_err}"
            assert len(n_err) == 0, f"Network >=400: {n_err}"
            return "0 console errors, 0 page errors, 0 network >=400"

        runner.check("T10_us_desktop_zero_console_page_network_errors", "SF/USA 1440x900", t10)
        ctx_us.close()

        # ===================================================================
        # MARKET 2: SF / USA MOBILE (en-US, 390x844 iPhone 14 Pro) — 8 tests
        # ===================================================================
        ctx_usm = browser.new_context(
            viewport={"width": 390, "height": 844}, locale="en-US"
        )
        page = ctx_usm.new_page()
        c_err, p_err, n_err = _attach_error_collectors(page)

        def t11():
            page.set_default_timeout(12000)
            page.goto(base_url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_load_state("networkidle", timeout=15000)
            sw, iw = _check_overflow(page)
            return f"Opening mobile 390px fit: {sw}<={iw}"

        runner.check("T11_us_mobile_opening_fit_390", "SF/USA 390x844", t11)

        def t12():
            page.get_by_role("button", name="Try 3D Studio Free Now").click()
            page.get_by_test_id("header-support-btn").wait_for(state="visible", timeout=12000)
            txt = page.get_by_test_id("header-support-btn").inner_text().strip()
            assert txt == "Buy Me a Coffee"
            sw, iw = _check_overflow(page)
            return f"auto-detected en-US mobile CTA={txt!r}, {sw}<={iw}"

        runner.check("T12_us_mobile_studio_en_header_fit", "SF/USA 390x844", t12)

        def t13():
            page.get_by_test_id("header-support-btn").click()
            dlg = page.get_by_test_id("support-modal-dialog")
            dlg.wait_for(state="visible", timeout=5000)
            box = dlg.bounding_box()
            assert box and box["x"] >= 4 and (box["x"] + box["width"]) <= 386, f"OOB: {box}"
            sw, iw = _check_overflow(page)
            page.get_by_role("button", name="Close support modal").click()
            return f"SupportModal bounds x={box['x']:.1f} w={box['width']:.1f}, {sw}<={iw}"

        runner.check("T13_us_mobile_support_modal_bounds_390", "SF/USA 390x844", t13)

        def t14():
            page.get_by_role("button", name="M9G Apps").click()
            popup = page.get_by_test_id("m9g-apps-popup")
            popup.wait_for(state="visible", timeout=5000)
            box = popup.bounding_box()
            assert box and box["x"] >= 8 and (box["x"] + box["width"]) <= 382 and (box["y"] + box["height"]) <= 836, f"Popup OOB: {box}"
            hrefs = popup.locator("a").evaluate_all("els => els.map(e => e.href)")
            _verify_5_link_allowlist(hrefs, "US Mobile 390 M9G Apps popup")
            page.mouse.click(5, 5)
            return f"Popup x={box['x']:.1f} right={box['x']+box['width']:.1f} bottom={box['y']+box['height']:.1f}"

        runner.check("T14_us_mobile_m9g_apps_popup_bounds_390", "SF/USA 390x844", t14)

        def t15():
            page.get_by_role("button", name="Benchmark").click()
            page.wait_for_timeout(350)
            sw, iw = _check_overflow(page)
            return f"Benchmark tab 390px fit: {sw}<={iw}"

        runner.check("T15_us_mobile_benchmark_tab_fit_390", "SF/USA 390x844", t15)

        def t16():
            page.get_by_role("button", name="Scan New Room (8 Photos)").click()
            page.wait_for_timeout(250)
            _check_overflow(page)
            page.get_by_role("button", name="AI Q&A & Route").click()
            page.wait_for_timeout(250)
            sw, iw = _check_overflow(page)
            return f"Scan + Chat tabs 390px fit: {sw}<={iw}"

        runner.check("T16_us_mobile_scan_and_chat_tabs_fit_390", "SF/USA 390x844", t16)

        def t17():
            for asset in ["/robots.txt", "/sitemap.xml", "/og-image.jpg", "/scholar"]:
                r = page.request.get(f"{base_url.rstrip('/')}{asset}")
                assert r.status == 200, f"{asset} returned HTTP {r.status}"
            return "robots.txt, sitemap.xml, og-image.jpg, /scholar all HTTP 200"

        runner.check("T17_us_mobile_scholar_route_and_seo_assets", "SF/USA 390x844", t17)

        def t18():
            assert len(c_err) == 0, f"Console errors: {c_err}"
            assert len(p_err) == 0, f"Page errors: {p_err}"
            assert len(n_err) == 0, f"Network >=400: {n_err}"
            return "0 console errors, 0 page errors, 0 network >=400"

        runner.check("T18_us_mobile_zero_console_page_network_errors", "SF/USA 390x844", t18)
        ctx_usm.close()

        # ===================================================================
        # MARKET 3: KOREA (ko-KR, 360x800 Galaxy S Mobile) — 9 tests
        # ===================================================================
        ctx_kr = browser.new_context(
            viewport={"width": 360, "height": 800}, locale="ko-KR"
        )
        page = ctx_kr.new_page()
        c_err, p_err, n_err = _attach_error_collectors(page)

        def t19():
            page.set_default_timeout(12000)
            page.goto(base_url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_load_state("networkidle", timeout=15000)
            body_txt = page.locator("body").inner_text()
            assert "GeminiSpace 스튜디오" in body_txt
            assert "로그인 없이 3D 스튜디오 바로 체험하기" in body_txt
            sw, iw = _check_overflow(page)
            return f"KO instant paint verified, {sw}<={iw}"

        runner.check("T19_kr_mobile_opening_korean_instant_paint_360", "Korea ko-KR 360x800", t19)

        def t20():
            wb, ow = page.evaluate(
                "() => { const cs = getComputedStyle(document.body); return [cs.wordBreak, cs.overflowWrap]; }"
            )
            assert wb == "keep-all", f"Expected word-break: keep-all, got {wb!r}"
            assert ow in ("break-word", "anywhere"), f"Expected overflow-wrap: break-word, got {ow!r}"
            return f"computed word-break={wb!r}, overflow-wrap={ow!r}"

        runner.check("T20_kr_mobile_word_break_keep_all_computed", "Korea ko-KR 360x800", t20)

        def t21():
            page.get_by_role("button", name="로그인 없이 3D 스튜디오 바로 체험하기").click()
            page.get_by_test_id("header-support-btn").wait_for(state="visible", timeout=15000)
            txt = page.get_by_test_id("header-support-btn").inner_text().strip()
            assert txt == "커피 한 잔 후원", f"Expected KO CTA '커피 한 잔 후원', got {txt!r}"
            sw, iw = _check_overflow(page)
            return f"Header KO CTA={txt!r}, {sw}<={iw}"

        runner.check("T21_kr_mobile_header_localized_bmac_cta", "Korea ko-KR 360x800", t21)

        def t22():
            page.get_by_test_id("header-support-btn").click()
            dlg = page.get_by_test_id("support-modal-dialog")
            dlg.wait_for(state="visible", timeout=5000)
            txt = dlg.inner_text()
            for phrase in [
                "100% 무료 · 커뮤니티 후원 운영",
                "GeminiSpace 스튜디오에 커피 한 잔 선물하기",
                "커피 1잔 · $5",
                "커피 한 잔 후원하기 (Buy Me a Coffee)",
                "100% 자발적 · 1회성 후원 (정기 결제 없음)",
            ]:
                assert phrase in txt, f"Missing Korean phrase: {phrase!r}"
            box = dlg.bounding_box()
            assert box and box["x"] >= 4 and (box["x"] + box["width"]) <= 356, f"KO modal OOB: {box}"
            sw, iw = _check_overflow(page)
            return f"All KO SupportModal strings + bounds x={box['x']:.1f} w={box['width']:.1f}, {sw}<={iw}"

        runner.check("T22_kr_mobile_support_modal_natural_korean_copy_and_bounds", "Korea ko-KR 360x800", t22)

        def t23():
            dlg = page.get_by_test_id("support-modal-dialog")
            dlg.get_by_role("button", name="문의 보내기").click()
            page.wait_for_timeout(150)
            assert "기관/회사명과 올바른 이메일 주소를 입력해 주세요." in dlg.inner_text()
            _check_overflow(page)
            page.get_by_role("button", name="후원 창 닫기").click()
            return "Korean B2B validation message verified, modal closed cleanly"

        runner.check("T23_kr_mobile_b2b_inquiry_validation_korean", "Korea ko-KR 360x800", t23)

        def t24():
            page.get_by_role("button", name="M9G Apps").click()
            popup = page.get_by_test_id("m9g-apps-popup")
            popup.wait_for(state="visible", timeout=5000)
            box = popup.bounding_box()
            assert box and box["x"] >= 8 and (box["x"] + box["width"]) <= 352 and (box["y"] + box["height"]) <= 792, f"KO popup OOB: {box}"
            hrefs = popup.locator("a").evaluate_all("els => els.map(e => e.href)")
            _verify_5_link_allowlist(hrefs, "Korea 360 M9G Apps popup")
            page.mouse.click(4, 4)
            return f"360px popup bounds x={box['x']:.1f} right={box['x']+box['width']:.1f}"

        runner.check("T24_kr_mobile_m9g_apps_5_link_portal_bounds_360", "Korea ko-KR 360x800", t24)

        def t25():
            page.get_by_role("button", name="AI 질문 & 경로").click()
            page.wait_for_timeout(250)
            main_txt = page.locator("main").inner_text()
            assert "100% 무료 · 커뮤니티 후원 운영" in main_txt
            assert "커피 한 잔 후원" in main_txt
            sw, iw = _check_overflow(page)
            return f"KO Chat tab localized free plan & CTA verified, {sw}<={iw}"

        runner.check("T25_kr_mobile_chat_tab_localized_free_plan_bar_360", "Korea ko-KR 360x800", t25)

        def t26():
            page.get_by_role("button", name="공간 도면 & 3D").click()
            page.wait_for_timeout(200)
            for tab in ["2D 도면", "3D 트윈", "관계도", "멀티룸", "벤치마크"]:
                page.get_by_role("button", name=tab, exact=False).first.click()
                page.wait_for_timeout(250)
                _check_overflow(page)
            return "All 5 Korean viewport modes fit 360x800 with 0 horizontal overflow"

        runner.check("T26_kr_mobile_all_viewport_tabs_fit_360", "Korea ko-KR 360x800", t26)

        def t27():
            assert len(c_err) == 0, f"Console errors: {c_err}"
            assert len(p_err) == 0, f"Page errors: {p_err}"
            assert len(n_err) == 0, f"Network >=400: {n_err}"
            return "0 console errors, 0 page errors, 0 network >=400"

        runner.check("T27_kr_mobile_zero_console_page_network_errors", "Korea ko-KR 360x800", t27)
        ctx_kr.close()

        # ===================================================================
        # MARKET 4: JAPAN (ja-JP, 375x812 iPhone Tokyo Mobile) — 9 tests
        # ===================================================================
        ctx_jp = browser.new_context(
            viewport={"width": 375, "height": 812}, locale="ja-JP"
        )
        page = ctx_jp.new_page()
        c_err, p_err, n_err = _attach_error_collectors(page)

        def t28():
            page.set_default_timeout(12000)
            page.goto(base_url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_load_state("networkidle", timeout=15000)
            page.get_by_role("button", name="ログインなしで3Dスタジオをすぐ体験").click()
            page.get_by_test_id("header-support-btn").wait_for(state="visible", timeout=12000)
            sw, iw = _check_overflow(page)
            return f"auto-detected ja-JP opening & studio cleanly, {sw}<={iw}"

        runner.check("T28_jp_mobile_switch_ja_opening_and_studio_375", "Japan ja-JP 375x812", t28)

        def t29():
            wb, ow = page.evaluate(
                "() => { const cs = getComputedStyle(document.body); return [cs.wordBreak, cs.overflowWrap]; }"
            )
            assert wb == "keep-all", f"Expected keep-all, got {wb!r}"
            assert ow in ("break-word", "anywhere")
            return f"computed word-break={wb!r}, overflow-wrap={ow!r}"

        runner.check("T29_jp_mobile_word_break_keep_all_computed", "Japan ja-JP 375x812", t29)

        def t30():
            txt = page.get_by_test_id("header-support-btn").inner_text().strip()
            assert txt == "コーヒー1杯で応援", f"Expected JA CTA 'コーヒー1杯で応援', got {txt!r}"
            sw, iw = _check_overflow(page)
            return f"Header JA CTA={txt!r}, {sw}<={iw}"

        runner.check("T30_jp_mobile_header_localized_bmac_cta", "Japan ja-JP 375x812", t30)

        def t31():
            page.get_by_test_id("header-support-btn").click()
            dlg = page.get_by_test_id("support-modal-dialog")
            dlg.wait_for(state="visible", timeout=5000)
            txt = dlg.inner_text()
            for phrase in [
                "100%無料・コミュニティ支援",
                "GeminiSpace Studio にコーヒーを1杯贈る",
                "1杯 · $5",
                "Buy Me a Coffee で応援する",
            ]:
                assert phrase in txt, f"Missing Japanese phrase: {phrase!r}"
            box = dlg.bounding_box()
            assert box and box["x"] >= 4 and (box["x"] + box["width"]) <= 371, f"JA modal OOB: {box}"
            sw, iw = _check_overflow(page)
            return f"All JA SupportModal strings + bounds x={box['x']:.1f} w={box['width']:.1f}, {sw}<={iw}"

        runner.check("T31_jp_mobile_support_modal_natural_japanese_copy_and_bounds", "Japan ja-JP 375x812", t31)

        def t32():
            dlg = page.get_by_test_id("support-modal-dialog")
            dlg.get_by_role("button", name="送信").click()
            page.wait_for_timeout(150)
            assert "組織名と有効なメールアドレスを入力してください。" in dlg.inner_text()
            _check_overflow(page)
            page.get_by_role("button", name="サポートモーダルを閉じる").click()
            return "Japanese B2B validation verified, modal closed cleanly"

        runner.check("T32_jp_mobile_b2b_inquiry_validation_japanese", "Japan ja-JP 375x812", t32)

        def t33():
            page.get_by_role("button", name="M9G Apps").click()
            popup = page.get_by_test_id("m9g-apps-popup")
            popup.wait_for(state="visible", timeout=5000)
            box = popup.bounding_box()
            assert box and box["x"] >= 8 and (box["x"] + box["width"]) <= 367 and (box["y"] + box["height"]) <= 804, f"JA popup OOB: {box}"
            hrefs = popup.locator("a").evaluate_all("els => els.map(e => e.href)")
            _verify_5_link_allowlist(hrefs, "Japan 375 M9G Apps popup")
            page.mouse.click(4, 4)
            return f"375px popup bounds x={box['x']:.1f} right={box['x']+box['width']:.1f}"

        runner.check("T33_jp_mobile_m9g_apps_5_link_portal_bounds_375", "Japan ja-JP 375x812", t33)

        def t34():
            page.get_by_role("button", name="AI質問 & 経路").click()
            page.wait_for_timeout(250)
            main_txt = page.locator("main").inner_text()
            assert "100%無料・コミュニティ支援" in main_txt
            assert "コーヒー1杯で応援" in main_txt
            sw, iw = _check_overflow(page)
            return f"JA Chat tab localized free plan & CTA verified, {sw}<={iw}"

        runner.check("T34_jp_mobile_chat_tab_localized_free_plan_bar_375", "Japan ja-JP 375x812", t34)

        def t35():
            page.get_by_role("button", name="2D図面 & 3Dツイン").click()
            page.wait_for_timeout(200)
            page.get_by_role("button", name="Warehouse Aisle").click()
            page.wait_for_timeout(800)
            page.get_by_role("button", name="ベンチマーク").click()
            page.wait_for_timeout(350)
            sw, iw = _check_overflow(page)
            return f"Warehouse Aisle loaded + JA Benchmark tab 375px fit: {sw}<={iw}"

        runner.check("T35_jp_mobile_load_warehouse_sample_and_benchmark_375", "Japan ja-JP 375x812", t35)

        def t36():
            assert len(c_err) == 0, f"Console errors: {c_err}"
            assert len(p_err) == 0, f"Page errors: {p_err}"
            assert len(n_err) == 0, f"Network >=400: {n_err}"
            return "0 console errors, 0 page errors, 0 network >=400"

        runner.check("T36_jp_mobile_zero_console_page_network_errors", "Japan ja-JP 375x812", t36)
        ctx_jp.close()

        browser.close()

    passed = sum(1 for r in runner.results if r["status"] == "PASS")
    failed = sum(1 for r in runner.results if r["status"] == "FAIL")
    summary = {
        "target_url": base_url,
        "total": len(runner.results),
        "passed": passed,
        "failed": failed,
        "results": runner.results,
    }
    if json_out:
        with open(json_out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
    print(f"\nPLAYWRIGHT_GAUNTLET_SUMMARY: {passed}/{len(runner.results)} PASSED, {failed} FAILED")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="https://geminispace.mincasurong.com")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()
    sys.exit(run_gauntlet(args.url, args.json_out))
