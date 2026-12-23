"""The page (``src/mmw60/webui/www``): rules checked from its text (it speaks only routes the host
answers, it types no result number, it loads nothing from elsewhere), and the page in a real
Chromium against the real host on the shipped baseline — the form marks numbers stale instead of
clearing them, a job runs and its result is what the page then shows, the phone layout switches.
Assertions are on wiring and on numbers landing in the right cell, not on pixels.

Needs Playwright and a browser: the browser tests skip without them, except when
MMW60_REQUIRE_BROWSER=1 (CI's test-gui job), where the skip is a failure so a green run that tested
nothing cannot pass for one that did.  MMW60_BROWSER picks the engine (chromium, the default;
firefox; webkit — the engine of the phone browsers the layout is for): CI runs one job per engine.
"""
from __future__ import annotations

import glob
import json
import os
import re
import threading

import pytest

from mmw60 import guistore, selfcheck
from mmw60 import guiutil as g
from mmw60.webhost import GET_ROUTES, POST_HEADER, POST_ROUTES, WWW, State, make_server

B32 = "be_upclocked 11ac 20M K=32 @60.48 GHz"
#: be rows of the shipped table that carry the stored PER check's mark (data/spec: derived.decoder_cap_per_check)
N_BE_MARKED = 18
STALE_IN_TABLE = "document.querySelectorAll('#screen-table [data-state=\"stale\"]').length"
SOURCES = sorted(WWW.glob("*.js")) + sorted(WWW.glob("*.html"))


def _js() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(WWW.glob("*.js")))


# ------------------------------------------------------------------ rules checked from the text
def test_the_page_speaks_only_routes_the_host_answers():
    """Every ``api("...")`` in the page is a route ``webhost`` serves, and POSTs carry the header
    the host demands."""
    js = _js()
    routes = set(re.findall(r'api\(\s*"([a-z_/]+)"', js))
    assert routes, "no api(\"route\") call found"
    served = set(GET_ROUTES) | set(POST_ROUTES) | {"jobs/", "results/"}        # the prefixes of the id routes
    assert routes <= served, routes - served
    assert {"state", "report", "run", "jobs", "system", "row"} <= routes
    assert POST_HEADER in js and "onHostReply" in js and "window.host.call(" in js
    assert not re.search(r"""fetch\(\s*["'`]/""", js), "absolute URL: a WebView has no server root"


def test_the_page_loads_nothing_from_elsewhere_and_names_no_model():
    for path in SOURCES + sorted(WWW.glob("*.css")):
        text = path.read_text(encoding="utf-8")
        urls = [u for u in re.findall(r"""https?://[^\s"'`)<>]+""", text) if "www.w3.org" not in u]
        assert not urls, (path.name, urls[:3])
        assert not re.search(r"@import|<link[^>]+href=[\"']https?:|<script[^>]+src=[\"'](https?:)?//", text), path.name
        names = r"\b(claude|anthropic|opus|sonnet|haiku|gpt|openai|gemini|copilot)\b"
        assert not re.search(names, text, re.I), path.name
        assert path.stat().st_size < 90_000, f"{path.name}: {path.stat().st_size} bytes (split it)"


#: digits a user-facing string may carry: names of standards, bands, modulations and symbols — never a result
_NAMES = re.compile(
    r"802\.11\w*|IEEE 802\.\d+\w*|FCC 15\.255|Wi-?Fi ?[67]|\b(sub-)?[67] ?GHz|\b60 ?GHz|\d+-?QAM|\b\d/\d\b|π/2|"
    r"\bx ?1\b|[×x] ?K\b|\bK ?= ?1\b|\bN ?= ?1\b|L-STF|L-LTF|[A-Za-z_]+\d+[a-z]?\b|\{\d+\}|%\d|\$\d|&#\d+;|\bH[1-6]\b")


def _strings(js: str) -> list[str]:
    """The string literals of the page's dictionaries and templates that hold words (a letter or a
    CJK character next to the digits), without code-like ones (selectors, paths, colours, ids)."""
    out = []
    for m in re.finditer(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'', js):
        s = m.group(1) if m.group(1) is not None else m.group(2)
        if re.search(r"\d", s) and re.search(r"[一-鿿]|[A-Za-z]{3,} [A-Za-z]{2,}", s):
            out.append(s)
    return out


def test_no_result_number_is_typed_into_the_page():
    """A sentence in the page that carries a number must have got it from a payload: after the names
    of standards and symbols are set aside, no user-facing string literal holds a digit.  (The
    mock-up's prose quoted "53.6 dB", "8 %", ranges in metres: copies that drift.)"""
    html = "\n".join(p.read_text(encoding="utf-8") for p in sorted(WWW.glob("*.html")))
    attrs = re.findall(r'data-(?:zh|en)="([^"]*)"', html)
    bad = [s for s in _strings(_js()) + attrs if re.search(r"\d", _NAMES.sub("", s))]
    assert not bad, bad[:8]


def test_bilingual_markup_is_paired_and_wraps_no_controls():
    """A [data-zh] element's content is replaced on every language switch: one that wraps another
    element would delete it (the pitfall array_tx's page met)."""
    html = (WWW / "index.html").read_text(encoding="utf-8")
    assert html.count("data-zh=") == html.count("data-en=") >= 10
    for m in re.finditer(r"<(\w+)([^>]*\bdata-zh=[^>]*)>(.*?)</\1>", html, flags=re.S):
        assert "<" not in m.group(3), f"data-zh element wraps markup: {m.group(0)[:80]}"


# ------------------------------------------------------------------ the page in a browser
#: the engines the page is tested in; CI's test-gui job runs one job per engine
ENGINES = ("chromium", "firefox", "webkit")


def _browser():
    required = os.environ.get("MMW60_REQUIRE_BROWSER") == "1"
    engine = os.environ.get("MMW60_BROWSER", "chromium")
    if engine not in ENGINES:
        raise RuntimeError(f"MMW60_BROWSER={engine!r} is not one of {ENGINES}")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        if required:
            raise
        pytest.skip("playwright not installed")
    pw = sync_playwright().start()
    if engine != "chromium":
        try:
            return pw, getattr(pw, engine).launch()
        except Exception as exc:                # noqa: BLE001 (not installed here)
            pw.stop()
            if required:
                raise RuntimeError(f"no {engine}: {exc}") from exc
            pytest.skip(f"no {engine}: {exc}")
    # MMW60_CHROMIUM, else Playwright's own download, else any Chromium under PLAYWRIGHT_BROWSERS_PATH
    exes = [os.environ.get("MMW60_CHROMIUM"), None] + sorted(glob.glob(
        os.path.join(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""), "chromium-*", "chrome-linux*", "chrome")))
    last = None
    for exe in exes:
        if exe == "" or (exe is None and exes[0]):
            continue
        try:
            return pw, (pw.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe
                        else pw.chromium.launch(args=["--no-sandbox"]))
        except Exception as exc:                # noqa: BLE001 (try the next one)
            last = exc
    pw.stop()
    if required:
        raise RuntimeError(f"no Chromium: {last}")
    pytest.skip(f"no Chromium: {last}")


@pytest.fixture(scope="module")
def browser():
    pw, b = _browser()
    yield b
    b.close()
    pw.stop()


#: packet sizes at which the canned job fails / runs until cancelled
FAILS_AT, HOLDS_AT = 1300, 1400
#: what the canned self-check says (the real one runs in ``tests/test_android.py``)
CHECKED = {
    "ok": True, "tolerance": selfcheck.TOL, "seconds": 51.5, "at": 1795000000.0, "summary": "ok: canned",
    "stack": {"python": "3.10.13", "numpy": "1.23.3", "scipy": "1.8.1", "machine": "aarch64", "system": "Linux",
              "matplotlib_imported": False, "numba_imported": False},
    "checks": [{"name": "the four shipped reports answer through the page's route", "zh": "四份随包报告读得出来",
                "ok": True, "detail": {"table": True}},
               {"name": "every part is fresh on the presets", "zh": "预设下每个部分都是新鲜的", "ok": True,
                "detail": {}},
               {"name": "the analytic table recomputed here agrees with the shipped one", "zh": "解析列与随包的一致",
                "ok": True, "detail": {"rows": 19, "numbers": 777, "identical": 570, "worst_scaled": 3.6e-15,
                                       "worst": None, "mismatches": [], "tolerance": selfcheck.TOL,
                                       "job_seconds": 48.25}}],
    "speed": {"job": selfcheck.JOB, "seconds_here": 48.25, "seconds_reference": 24, "ratio": 48.25 / 24,
              "reference_note": "24 s on a 4-core container"}}


def _canned_runner(job, st, params, emit, cancelled=None):
    """The queue's job for the page tests: the shipped result of that job re-labelled for the study
    (the page is tested on what it does with a result; the real jobs run in ``test_webhost``).
    ``calibration_be`` waits to be let through so the page can be seen while it runs."""
    import time
    if job == selfcheck.NAME:
        emit("progress", [1, selfcheck.STEPS, "reading"])
        time.sleep(0.3)
        emit("done", {"selfcheck": CHECKED})
        return
    base = guistore.load_baseline()[job if job != "table_analytic" else "table"]
    for i in range(3):
        emit("progress", [i + 1, 3, f"step {i + 1}"])
        time.sleep(0.3)
        if cancelled is not None and cancelled():
            emit("cancelled", None)
            return
    # two studies the tests use to see a failure and a cancel on the page
    if st.get("phy.packet_bytes") == FAILS_AT:
        emit("error", "Traceback (most recent call last):\n  the canned failure\nRuntimeError: no such luck")
        return
    t0 = time.time()
    while st.get("phy.packet_bytes") == HOLDS_AT and time.time() - t0 < 60:
        if cancelled is not None and cancelled():
            emit("cancelled", None)
            return
        time.sleep(0.05)
    cal = params.get("calibration")
    report = base["report"]
    if job == "table_analytic":                 # what an analytic-only run returns: no time-domain column, no ay rows
        td = g.TD_ROW_FIELDS
        report = dict(report, time_domain=False, ay_rows=[], lo_models=None,
                      rows=[{k: (None if k in td else v) for k, v in r.items()} for r in report["rows"]])
    out = g.job_result(job, st, report, seconds=0.9,
                       built_on={"calibration.be": cal["study"]} if cal else None)
    out["quick"] = False
    emit("done", out)


@pytest.fixture()
def host():
    """A fresh host per test on the shipped baseline, results in memory, jobs on threads."""
    state = State(backend="thread", store=guistore.Store(None), runner=_canned_runner)
    srv = make_server(0, state=state)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/", state
    srv.shutdown()
    srv.server_close()


def _open(browser, url, width=1440, height=900):
    page = browser.new_page(viewport={"width": width, "height": height})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("requestfailed", lambda r: errors.append(f"request failed: {r.url}"))
    page.goto(url)
    page.wait_for_selector(f'#screen-table [data-label="{B32}"]', timeout=30000)
    return page, errors


def _row(page, label):
    return page.text_content(f'#screen-table [data-label="{label}"]')


def test_the_page_opens_on_the_shipped_table_with_the_engine_line(host, browser):
    url, _ = host
    page, errors = _open(browser, url)
    table = guistore.load_baseline()["table"]["report"]
    labels = page.evaluate("[...document.querySelectorAll('#screen-table [data-label]')].map(e => e.dataset.label)")
    assert set(labels) >= {r["label"] for r in table["rows"] + table["ay_rows"]}
    # the numbers in the row are that row's, rounded once to the report's decimals
    r = next(x for x in table["rows"] if x["label"] == B32)
    d = table["display"]
    text = _row(page, B32)
    assert f"{r['rate_mbps']:.{d['rate_mbps']}f}" in text.replace(",", "").replace(" ", "").replace(" ", "")
    assert f"MCS{r['max_mcs']}" in text or f"MCS {r['max_mcs']}" in text
    other = next(x for x in table["rows"] if x["label"].startswith("be 11be 80M K=1 "))
    assert f"{other['rate_mbps']:.0f}" not in text.replace(",", "") or other["rate_mbps"] == r["rate_mbps"]
    assert "not endorsed" in page.text_content("body") or "不能背书" in page.text_content("body") \
        or "不背书" in page.text_content("body")
    assert page.evaluate(STALE_IN_TABLE) == 0
    assert not errors, errors
    page.close()


def test_editing_the_form_marks_numbers_stale_and_keeps_them_and_reset_restores(host, browser):
    url, state = host
    page, errors = _open(browser, url)
    before = _row(page, B32)
    knob = page.locator('[data-knob="frontend.pa.obo_db"]').first
    if not knob.is_visible():                       # the form may live in a drawer
        page.click("#nav-form")
    knob.fill("9.5")
    knob.press("Tab")
    page.wait_for_function(STALE_IN_TABLE + " > 0", timeout=15000)
    assert state.study == {"frontend.pa.obo_db": 9.5}             # the host was told: the page did not keep it
    if not page.locator(f'#screen-table [data-label="{B32}"]').first.is_visible():
        page.click("#nav-table")
    assert "MCS" in _row(page, B32)                                # the numbers are still there
    for part in ("table.analytic", "table.td", "calibration.be", "array"):
        assert page.evaluate(f"!!document.querySelector('[data-part=\"{part}\"][data-state=\"stale\"]')"), part
    assert page.evaluate("!!document.querySelector('[data-part=\"thresholds.be\"][data-state=\"fresh\"]')")
    body = page.text_content("body")
    assert "frontend.pa.obo_db" in body or "回退" in body
    assert "assumed" in page.text_content('[data-knob-row="frontend.pa.obo_db"]')
    # reset: fresh again, the same row text as before the edit
    page.click("#form-reset")
    page.wait_for_function(STALE_IN_TABLE + " === 0", timeout=15000)
    assert state.study == {} and _row(page, B32) == before
    assert not errors, errors
    page.close()


def test_a_job_runs_from_the_page_and_its_result_is_what_the_page_then_shows(host, browser):
    url, state = host
    state.study = {"frontend.pa.obo_db": 9.5}
    page, errors = _open(browser, url)
    page.click("#nav-runs")
    page.click('#screen-runs [data-job="calibration_be"]')
    # every wait on a job in this test says what happened instead when it times out (``_shown``): the Firefox
    # run of 2026-12-11 stopped at the table's wait below with nothing but the selector
    _shown(page, state, errors, lambda: page.wait_for_function(
        "document.querySelectorAll('#screen-runs [data-job-id]').length >= 1", timeout=15000))
    _shown(page, state, errors, lambda: page.wait_for_function(
        "!!document.querySelector('[data-part=\"calibration.be\"][data-state=\"fresh\"]')", timeout=30000))
    done = [j for j in state.jobs.listing() if j["status"] == "done"]
    assert len(done) == 1 and done[0]["job"] == "calibration_be" and done[0]["study"] == state.study
    assert state.store.pick("calibration", state.study)["id"] == done[0]["result_id"]
    # the table was not recomputed: still stale, and it says its calibration is not the one it was built on
    assert page.evaluate("!!document.querySelector('[data-part=\"table.analytic\"][data-state=\"stale\"]')")
    # now the table: it builds on that calibration and reads fresh for its own knobs
    page.click('#screen-runs [data-job="table"]')
    _shown(page, state, errors, lambda: page.wait_for_function(
        "!!document.querySelector('[data-part=\"table.td\"][data-state=\"fresh\"]')", timeout=30000))
    tab = state.store.pick("table", state.study)["result"]
    assert tab["built_on"] == {"calibration.be": state.study}
    assert g.freshness(state.study, state.store.envelopes(state.study))["table.analytic"]["state"] == "fresh"
    assert not errors, errors
    page.close()


def test_every_screen_draws_from_the_baseline_without_errors(host, browser):
    url, _ = host
    page, errors = _open(browser, url)
    base = guistore.load_baseline()
    for name in ("system", "table", "calibration", "array", "ay", "runs", "sources"):
        page.click(f"#nav-{name}")
        page.wait_for_function(f"getComputedStyle(document.getElementById('screen-{name}')).display !== 'none'")
        page.wait_for_function(f"document.getElementById('screen-{name}').textContent.trim().length > 200",
                               timeout=20000)
    # a number of each report lands on its screen
    cal = base["calibration_be"]["report"]
    page.click("#nav-calibration")
    assert f"{cal['irr_after_cal_db']['20000000.0']:.1f}" in page.text_content("#screen-calibration")
    assert "degraded" in page.text_content("#screen-calibration") or "降级" in page.text_content("#screen-calibration")
    # what the DPD step trained on is the report's, column by column, and so is the minimum it is held to
    trained = page.eval_on_selector_all("#screen-calibration [data-dpd-train]",
                                        "els => els.map(e => e.textContent.trim())")
    want = [c["dpd_train_symbols"] for c in cal["columns"]]
    assert trained and trained == [str(n) for n in want if n is not None]
    assert str(cal["dpd_min_train_samples"]) in page.text_content("#screen-calibration")
    head = g.sc_vs_ofdm_headline(base["array"]["report"])
    page.click("#nav-ay")
    assert f"{head['same_modulation_16qam_3_4']['sc_advantage_pct']:.0f}" in page.text_content("#screen-ay")
    page.click("#nav-array")
    assert str(base["array"]["report"]["eirp_limit"]["binds_from_n"]) in page.text_content("#screen-array")
    # a row opens to its detail with its config hash
    page.click("#nav-table")
    page.click(f'#screen-table [data-label="{B32}"]')
    sha = next(r["cfg_sha"] for r in base["table"]["report"]["rows"] if r["label"] == B32)
    page.wait_for_function(f"document.body.textContent.includes('{sha[:12]}')", timeout=15000)
    assert not errors, errors
    page.close()


def test_phone_width_has_bottom_navigation_and_no_sideways_scroll(host, browser):
    url, _ = host
    page = browser.new_page(viewport={"width": 400, "height": 860})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector(f'#screen-table [data-label="{B32}"]', state="attached", timeout=30000)
    assert page.evaluate("getComputedStyle(document.getElementById('bottom-nav')).display") != "none"
    for name in ("table", "array", "runs"):
        page.click(f'#bottom-nav [data-nav="{name}"]')
        page.wait_for_function(f"getComputedStyle(document.getElementById('screen-{name}')).display !== 'none'")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), name
    assert not errors, errors
    page.close()


def test_language_toggle_switches_the_words_not_the_numbers(host, browser):
    url, _ = host
    page, errors = _open(browser, url)
    zh = _row(page, B32)
    page.click("#lang-toggle")
    page.wait_for_function("document.documentElement.lang.startsWith('en')")
    en = _row(page, B32)
    assert re.findall(r"-?\d+(?:\.\d+)?", zh) == re.findall(r"-?\d+(?:\.\d+)?", en)
    assert json.dumps(page.text_content("#nav-table")) != json.dumps("")
    assert not errors, errors
    page.close()


def test_with_nothing_stored_the_page_says_missing_and_offers_the_jobs(browser):
    """No baseline, no results: no part reads fresh on the strength of numbers the page cannot show."""
    state = State(backend="thread", store=guistore.Store(None, {}), runner=_canned_runner)
    srv = make_server(0, state=state)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{srv.server_address[1]}/")
        page.wait_for_selector('#screen-table [data-empty="table"]', timeout=30000)
        for part in ("table.analytic", "calibration.be", "array", "ay"):
            assert page.evaluate(f"!!document.querySelector('[data-part=\"{part}\"][data-state=\"missing\"]')"), part
        assert page.evaluate("!!document.querySelector('[data-part=\"thresholds.be\"][data-state=\"fresh\"]')")
        assert page.evaluate("document.querySelectorAll('#screen-table [data-label]').length") == 0
        # the job it offers fills the screen
        page.click('#screen-table [data-job="table"]')
        page.wait_for_selector(f'#screen-table [data-label="{B32}"]', timeout=30000)
        assert page.evaluate("!!document.querySelector('[data-part=\"table.td\"][data-state=\"fresh\"]')")
        assert not errors, errors
        page.close()
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_data_the_page_lacked_is_drawn_from_the_payloads(host, browser):
    """Which guesses decide, each term's share of the floor, the rows that cannot carry data, and SC
    against OFDM item by item: computed in the compute layer, drawn here, each in its own cell."""
    url, _ = host
    page, errors = _open(browser, url)
    base = guistore.load_baseline()
    table = base["table"]["report"]
    # 1. the sensitivity section: one line per knob end, with the count of rows whose caps moved
    sens = table["sensitivity"]
    page.wait_for_selector("#sens [data-sens-knob]", state="attached", timeout=15000)
    assert page.evaluate("document.querySelectorAll('#sens [data-sens-knob]').length") == len(sens["knobs"]) == 13
    k = next(x for x in sens["knobs"] if x["knob"] == "PA back-off" and x["value_text"] == "-2")
    line = page.text_content(f'#sens [data-sens-knob="{k["knob"]}|{k["value_text"]}"]')
    assert str(len(k["mcs_moved"])) in line and str(len(k["dec_mcs_moved"])) in line
    assert f"{k['pj_ratio_max']:.{table['display']['pj_ratio']}f}" in line
    # 2. a row that cannot carry data is marked, keeps its numbers and comes after every usable row
    #    — on the column on show: calibrated (the default) or raw.  The 2.56 GHz row cannot carry data raw
    #    (its IQ image blocks every MCS) and is the fastest row once calibrated
    def marked():
        order = page.evaluate("[...document.querySelectorAll('#screen-table [data-label]')]"
                              ".map(e => [e.dataset.label, e.dataset.usable || 'true'])")
        flags = [u for _, u in order]
        assert flags == sorted(flags, reverse=True), "an unusable row is ranked among the usable ones"
        return {lab for lab, u in order if u == "false"}
    assert marked() == {r["label"] for r in table["rows"] if not r["usable_cal"]} and len(marked()) == 1
    page.click('#screen-table [data-col="raw"]')
    assert marked() == {r["label"] for r in table["rows"] if not r["usable"]} and len(marked()) == 2
    page.click('#screen-table [data-col="cal"]')
    assert len(marked()) == 1
    # 3. the row detail: each term's share of the floor
    r = next(x for x in table["rows"] if x["label"] == B32)
    page.click(f'#screen-table [data-label="{B32}"]')
    page.wait_for_selector('[data-term="iq_image"] [data-share]', timeout=15000)
    d = table["display"]["terms_share_pct"]
    for term, share in r["terms_share"].items():
        if share is not None:
            assert f"{100 * share:.{d}f}" in page.text_content(f'[data-term="{term}"]'), term
    assert f"{r['power_dec_cal']['pj_per_bit']:.0f}" in page.text_content("#screen-row")
    # 4. SC against OFDM, item by item
    items = g.sc_vs_ofdm_items(table, base["array"]["report"], base["ay"]["report"])
    page.click("#nav-ay")
    page.wait_for_selector("#items [data-item]", timeout=15000)
    assert page.evaluate("document.querySelectorAll('#items [data-item]').length") == len(items) == 16
    for it in items:
        row = page.locator(f'#items [data-item="{it["id"]}"]')
        assert row.get_attribute("data-winner") == it["winner"], it["id"]
        assert f"{abs(it['sc_over_ofdm_pct']):.1f}" in row.text_content(), it["id"]
    assert not errors, errors
    page.close()


def test_the_calibrated_chain_as_run_and_the_per_mark_are_drawn_beside_the_lookup_columns(host, browser):
    """The calibrated chain is read twice (the IRR lookup; the chain run after calibration) and its decoder
    cap a third time (the packet error rate): every reading is the payload's, each beside the other."""
    url, state = host
    page, errors = _open(browser, url)
    table = guistore.load_baseline()["table"]["report"]
    d, rows = table["display"], table["rows"]
    cell = "[...document.querySelectorAll('#screen-table [data-label]')].map(e => [e.dataset.label, " \
           "(e.querySelector('%s') || {textContent: null}).textContent])"
    # 1. the floor the calibrated chain was run at, and the conformance cap over it
    run = dict(page.evaluate(cell % "[data-cal-run]"))
    cap = dict(page.evaluate(cell % "[data-cap-measured]"))
    assert len(rows) == 19 and all(r["td_cal_evm_db"] is not None for r in rows)
    for r in rows:
        assert f"{r['td_cal_evm_db']:.{d['td_cal_evm_db']}f}".replace("-", "\u2212") in run[r["label"]] \
            or f"{r['td_cal_evm_db']:.{d['td_cal_evm_db']}f}" in run[r["label"]], r["label"]
        assert str(len(r["td_cal_packets_db"])) in run[r["label"]]
        assert cap[r["label"]].endswith("MCS%s" % r["max_mcs_cal_td"] if r["max_mcs_cal_td"] is not None else "—")
    assert {lab for lab, v in run.items() if v is not None} == {r["label"] for r in rows}      # no ay row
    # 2. "fastest" and "fewest pJ/bit" name the reading that puts a row first, each with its MCS
    best, best_m = table["be_best_at_calibrated_cap"], table["be_best_at_calibrated_cap_measured"]
    for key in ("fastest", "fewest_pj_per_bit"):
        at = page.evaluate("[...document.querySelectorAll('#screen-table [data-best-measured=\"%s\"]')]"
                           ".map(e => [e.closest('[data-label]').dataset.label, e.textContent, "
                           "e.closest('.vd').textContent])" % key)
        assert len(at) == 1 and at[0][0] == best_m[key]
        r = next(x for x in rows if x["label"] == best_m[key])
        assert at[0][1].endswith(f"MCS{r['max_mcs_cal_td']}")
        if best[key] == best_m[key]:
            assert f"MCS{r['max_mcs_cal']}" in at[0][2] and r["max_mcs_cal"] != r["max_mcs_cal_td"]
    # 3. on the decoder basis: the cap over the measured floor, and the PER mark where the chain was swept
    page.click('#screen-table [data-act="basis"][data-v="dec"]')
    page.wait_for_selector("#screen-table [data-per-verdict]", timeout=15000)
    cap = dict(page.evaluate(cell % "[data-cap-measured]"))
    marks = page.evaluate("[...document.querySelectorAll('#screen-table [data-per-verdict]')]"
                          ".map(e => [e.closest('[data-label]').dataset.label, e.dataset.perVerdict, e.textContent])")
    swept = {r["label"]: r for r in rows if r["dec_cal_td_per_verdict"]}
    ay_marked = {r["label"]: r for r in table["ay_rows"] if r["dec_cal_per_verdict"]}
    n_marks = len(swept) + len(ay_marked)
    assert len(swept) == N_BE_MARKED and len(ay_marked) == 2
    assert len(marks) == n_marks and {m[0] for m in marks} == set(swept) | set(ay_marked)
    assert {r["dec_cal_td_per_verdict"] for r in swept.values()} == {"holds", "on the line", "does not hold"}
    for lab, verdict, text in marks:
        if lab in ay_marked:
            # the 802.11ay rows: the fastest MCS the PER carries, the verdict on the table's cap, and the
            # packets that cap loses with no noise where it loses any
            r = ay_marked[lab]
            lost, sent = r["dec_cal_per_lost"]
            assert verdict == r["dec_cal_per_verdict"] and f"MCS{r['dec_mcs_cal_per']}" in text
            assert (f"{lost}/{sent}" in text) == (lost > 0)
            assert r["dec_cal_per_margin_db"] is None \
                or f"{abs(r['dec_cal_per_margin_db']):.{d['dec_cal_per_margin_db']}f}" in text
            continue
        r = swept[lab]
        assert verdict == r["dec_cal_td_per_verdict"] and f"MCS{r['dec_mcs_cal_td_per']}" in text
        assert f"{abs(r['dec_cal_td_per_margin_db']):.{d['dec_cal_td_per_margin_db']}f}" in text
        for end in r["dec_cal_td_per_margin_ci_db"]:
            assert end is None or f"{abs(end):.{d['dec_cal_td_per_margin_db']}f}" in text
    for r in rows:
        assert cap[r["label"]].endswith(r["dec_cap_cal_td_display"] or "—"), r["label"]
    assert sum(r["dec_cap_cal_td_display"] is None for r in rows) == 1      # the K = 1 11ac row at 60 GHz: no MCS
    # 4. the row's own page: both caps over the measured floor, their pJ/bit, the mark — or that there is none
    r = next(x for x in rows if x["dec_cal_td_per_verdict"] == "does not hold")
    page.click(f'#screen-table [data-label="{r["label"]}"]')
    page.wait_for_selector('#screen-row [data-cap-measured="dec"]', timeout=15000)
    assert page.text_content('#screen-row [data-cap-measured="conf"]') == f"MCS{r['max_mcs_cal_td']}"
    assert page.text_content('#screen-row [data-cap-measured="dec"]') == r["dec_cap_cal_td_display"]
    assert page.get_attribute("#screen-row [data-per-verdict]", "data-per-verdict") == "does not hold"
    assert f"MCS{r['dec_mcs_cal_td_per']}" in page.text_content("#screen-row [data-per-verdict]")
    pj = f"{r['power_dec_cal_td']['pj_per_bit']:.{d['pj_per_bit']}f}"
    assert pj in page.text_content("#screen-row [data-pj-dec-cal-td]")
    points = sum(r[k] is not None for k in ("power", "power_cal", "power_dec", "power_dec_cal", "power_cal_td",
                                            "power_dec_cal_td"))
    text = page.text_content("#screen-row")
    assert points == 6 and (f"{points} 个工作点" in text or f"{points} operating points" in text)
    assert "校准后实跑" in page.inner_html('#screen-row [data-chart="power"]')       # the chart lists them too
    page.click("#nav-table")
    other = next(x for x in rows if not x["dec_cal_td_per_verdict"])
    page.click(f'#screen-table [data-label="{other["label"]}"]')
    page.wait_for_selector('#screen-row [data-cap-measured="dec"]', timeout=15000)
    assert page.get_attribute("#screen-row [data-per-verdict]", "data-per-verdict") == ""
    # 5. they go stale with the results they come from: a threshold-only knob leaves the run fresh
    page.click("#nav-table")
    page.wait_for_selector('#screen-table [data-cal-run]', timeout=15000)
    assert page.evaluate(STALE_IN_TABLE) == 0
    knob = page.locator('[data-knob="frontend.pa.obo_db"]').first
    if not knob.is_visible():
        page.click("#nav-form")
    knob.fill("9.5")
    knob.press("Tab")
    page.wait_for_function(STALE_IN_TABLE + " > 0", timeout=15000)
    for sel in ("[data-cal-run]", "[data-cap-measured]", "[data-per-verdict]"):
        n, stale = page.evaluate("(l => [l.length, l.filter(e => e.closest('[data-state=stale]') || "
                                 "e.querySelector('[data-state=stale]')).length])"
                                 "([...document.querySelectorAll('#screen-table %s')])" % sel)
        assert n == stale == (n_marks if "per" in sel else 19), (sel, n, stale)
    # 6. an 802.11ay row's own page: the mark with the rate at the PER's MCS
    page.click("#nav-table")
    page.wait_for_selector('#screen-table [data-cal-run]', timeout=15000)
    r = next(x for x in table["ay_rows"] if x["dec_cal_per_verdict"] == "error floor")
    assert {x["dec_cal_per_verdict"] for x in table["ay_rows"]} == {"error floor", "does not hold"}
    page.click(f'#screen-table [data-label="{r["label"]}"]')
    page.wait_for_selector("#screen-row [data-per-rate]", timeout=15000)
    assert page.get_attribute("#screen-row [data-per-verdict]", "data-per-verdict") == "error floor"
    text = page.text_content("#screen-row [data-per-verdict]")
    assert f"MCS{r['dec_mcs_cal_per']}" in text and "{}/{}".format(*r["dec_cal_per_lost"]) in text
    rate = f"{r['dec_rate_cal_per_mbps']:.{d['dec_rate_cal_per_mbps']}f}"
    assert rate in page.text_content("#screen-row [data-per-rate]")
    assert page.text_content("#screen-row [data-dec-cap-cal]") == f"MCS{r['dec_mcs_cal']}"     # the reading stays
    assert not errors, errors
    page.close()


def test_the_lo_models_the_ay_caps_and_the_preview_that_hides_nothing(host, browser):
    url, state = host
    page, errors = _open(browser, url)
    table = guistore.load_baseline()["table"]["report"]
    d = table["display"]
    # 1. the LO models side by side: one cell group per (model, K), with that row's numbers
    lo = table["lo_models"]["rows"]
    page.wait_for_selector("#lo-models [data-lo-model]", state="attached", timeout=15000)
    assert page.evaluate("document.querySelectorAll('#lo-models [data-lo-model][data-k]').length") == len(lo) == 18
    for r in (lo[2], lo[5], lo[-1]):
        text = page.text_content(f'#lo-models [data-lo-model="{r["model"]}"][data-k="{r["k"]}"]')
        for key in ("pn_ici_db", "floor_db", "td_evm_db"):
            assert f"{abs(r[key]):.{d[key]}f}" in text, (r["model"], r["k"], key)
        assert f"MCS{r['max_mcs']}" in text.replace("MCS ", "MCS")
    # the integrated phase noise is the model's, shown once in its head and not again per K
    models = table["lo_models"]["models"]
    assert page.evaluate("document.querySelectorAll('#lo-models [data-lo-ipn]').length") == len(models) == 6
    for mo in models:
        head = page.text_content(f'#lo-models [data-lo-head="{mo["model"]}"] [data-lo-ipn]')
        assert f"{abs(mo['ipn_dbc']):.{d['ipn_dbc']}f}" in head, mo["model"]
        assert mo["label"]["zh"] in page.text_content(f'#lo-models [data-lo-head="{mo["model"]}"]')
    # 2. an 802.11ay row opens to its own decoder cap
    ay = next(r for r in table["ay_rows"] if r["waveform"] == "ay_sc")
    page.click(f'#screen-table [data-label="{ay["label"]}"]')
    page.wait_for_function(f"document.getElementById('screen-row').textContent.includes('{ay['cfg_sha'][:12]}')")
    detail = page.text_content("#screen-row").replace("MCS ", "MCS")
    assert f"MCS{ay['dec_mcs_cal']}" in detail and f"{ay['power_dec_cal']['pj_per_bit']:.0f}" in detail
    # 3. the preview: an analytic-only run for an edited form sits beside the full table
    page.click("#nav-form") if not page.locator('[data-knob="frontend.pa.obo_db"]').first.is_visible() else None
    knob = page.locator('[data-knob="frontend.pa.obo_db"]').first
    knob.fill("9.5")
    knob.press("Tab")
    page.wait_for_function("!!document.querySelector('[data-part=\"table.analytic\"][data-state=\"stale\"]')")
    page.click("#nav-runs")
    page.click('#screen-runs [data-job="table_analytic"]')
    # the analytic columns are the new run's (their field group is fresh); the part itself stays stale,
    # because the calibration it leans on was not rerun for the edited back-off
    page.wait_for_function("!!document.querySelector('[data-field-group=\"table.analytic\"][data-state=\"fresh\"]')",
                           timeout=30000)
    part = "#screen-runs [data-part=\"table.analytic\"]"
    assert page.evaluate(f"!!document.querySelector('{part}[data-state=\"stale\"]')")
    assert not page.evaluate(f"!!document.querySelector('{part}[data-state=\"fresh\"]')")
    parts = state.store.table_parts(state.study)
    assert parts["table.analytic"]["result"]["job"] == "table_analytic"
    assert parts["table.td"]["id"] == parts["table.ay"]["id"] == "baseline-table"
    page.click("#nav-table")
    page.wait_for_selector('#screen-table [data-part-result="table.analytic"]', timeout=15000)
    ids = {p: page.get_attribute(f'#screen-table [data-part-result="{p}"]', "data-result-id")
           for p in guistore.TABLE_PARTS}
    assert ids == {p: e["id"] for p, e in parts.items()}
    labels = page.evaluate("[...document.querySelectorAll('#screen-table [data-label]')].map(e => e.dataset.label)")
    assert {r["label"] for r in table["rows"] + table["ay_rows"]} <= set(labels)      # nothing vanished
    r32 = next(r for r in table["rows"] if r["label"] == B32)
    assert f"{r32['td_evm_db']:.{d['td_evm_db']}f}".lstrip("-") in _row(page, B32)   # the full run's column, kept
    for part in ("table.td", "table.ay"):
        assert page.evaluate(f"!!document.querySelector('[data-part=\"{part}\"][data-state=\"stale\"]')"), part
    assert page.evaluate("!!document.getElementById('assembled-note')")
    assert not errors, errors
    page.close()


def _set_knob(page, knob, value):
    if not page.locator(f'[data-knob="{knob}"]').first.is_visible():
        page.click("#nav-form")
    box = page.locator(f'[data-knob="{knob}"]').first
    box.fill(str(value))
    box.press("Tab")


def _what_happened(page, state, errors) -> str:
    """Where a job that should have shown on the page got to: what the host ran and stored, and what
    the page holds.  A timeout alone says none of this (two Firefox runs of 2026-11-25 failed here
    with nothing but the selector they were waiting for)."""
    host_jobs = [(j["id"], j["job"], j["status"], j["study"]) for j in state.jobs.listing()]
    stored = [(e["id"], e["origin"]) for e in state.store.entries()]
    try:
        held = page.evaluate("""() => JSON.stringify({
            study: S.study, screen: S.screen, polling: !!S.polling, pollAgain: !!S.pollAgain, lastJobs: S.lastJobs,
            submitting: Object.keys(S.submitting || {}), jobs: (S.jobs || []).map(j => [j.id, j.job, j.status]),
            toast: [document.getElementById('toast').hidden, document.getElementById('toast').textContent],
            chips: [...document.querySelectorAll('[data-field-group]')].map(
                e => [e.dataset.fieldGroup, e.dataset.state, e.dataset.running || '']),
            deletes: [...document.querySelectorAll('[data-delete]')].map(e => e.dataset.delete)})""")
    except Exception as exc:                # noqa: BLE001 (the page may be past answering)
        held = f"(the page did not answer: {exc})"
    return f"host jobs {host_jobs}; stored {stored}; page {held}; page errors {errors[-6:]}"


def _shown(page, state, errors, wait) -> None:
    """``wait()``, and when it times out, the timeout with what happened instead."""
    try:
        wait()
    except Exception as exc:                # noqa: BLE001
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        raise AssertionError(f"{first} -- {_what_happened(page, state, errors)}") from None


def test_the_self_check_runs_from_the_page_and_says_what_this_machine_said(host, browser):
    url, state = host
    page, errors = _open(browser, url)
    page.click("#nav-runs")
    page.wait_for_selector("#selfcheck", state="attached")
    assert page.get_attribute("#selfcheck", "data-ok") in (None, "")              # nothing checked yet: no verdict
    page.click('#screen-runs [data-job="selfcheck"]')
    page.wait_for_selector('#selfcheck[data-ok="true"]', timeout=20000)
    text = page.text_content("#selfcheck")
    d = CHECKED["checks"][2]["detail"]
    for word in (CHECKED["stack"]["python"], CHECKED["stack"]["numpy"], CHECKED["stack"]["scipy"],
                 CHECKED["stack"]["machine"], str(d["numbers"]), str(d["identical"])):
        assert word in text, word
    assert page.evaluate("document.querySelectorAll('#selfcheck [data-check]').length") == len(CHECKED["checks"])
    assert page.evaluate("[...document.querySelectorAll('#selfcheck [data-check]')]"
                         ".every(e => e.dataset.ok === 'true')")
    # how fast this machine is: the analytic table's seconds here beside the quoted ones, as the payload gave them
    speed = page.text_content("#selfcheck-speed")
    assert "48" in speed and str(g.JOBS[selfcheck.JOB]["seconds"][0]) in speed
    assert state.selfcheck == CHECKED and not errors, errors
    page.close()


def test_a_failed_job_shows_its_error_a_running_one_can_be_cancelled_and_a_result_deleted(host, browser):
    url, state = host
    page, errors = _open(browser, url)
    # a failure: the card says so and carries the engine's last line; nothing is stored
    _set_knob(page, "phy.packet_bytes", FAILS_AT)
    page.click("#nav-runs")
    page.click('#screen-runs [data-job="table_analytic"]')
    _shown(page, state, errors, lambda: page.wait_for_selector('#screen-runs [data-job-error]', timeout=20000))
    assert "no such luck" in page.text_content('#screen-runs [data-job-error]')
    assert [e for e in state.store.entries() if e["origin"] == "user"] == []
    # a running job: cancelled from the page, it reads cancelled and stores nothing
    _set_knob(page, "phy.packet_bytes", HOLDS_AT)
    page.click("#nav-runs")
    page.click('#screen-runs [data-job="table_analytic"]')
    page.wait_for_selector('#screen-runs [data-cancel]', timeout=20000)
    page.click('#screen-runs [data-cancel]')
    _shown(page, state, errors, lambda: page.wait_for_selector('#screen-runs [data-status="cancelled"]', timeout=20000))
    assert [e for e in state.store.entries() if e["origin"] == "user"] == []
    # a finished one: its result is listed, deleted from the page, and the baseline cannot be
    _set_knob(page, "phy.packet_bytes", 2048)
    page.click("#nav-runs")
    page.click('#screen-runs [data-job="table_analytic"]')
    # (the analytic columns do not read the packet length, so their freshness says nothing here: until
    # 2026-11-21 this waited for a field group that was fresh before the job had run)
    _shown(page, state, errors,
           lambda: page.wait_for_selector("#screen-runs [data-delete]", state="attached", timeout=30000))
    mine = [e["id"] for e in state.store.entries() if e["origin"] == "user"]
    assert len(mine) == 1
    _shown(page, state, errors, lambda: page.wait_for_selector(
        f'[data-delete="{mine[0]}"]', state="attached", timeout=15000))
    assert page.evaluate("document.querySelectorAll('[data-delete^=\"baseline-\"]').length") == 0
    page.click(f'[data-delete="{mine[0]}"]')
    _shown(page, state, errors, lambda: page.wait_for_function(
        f"!document.querySelector('[data-delete=\"{mine[0]}\"]')", timeout=15000))
    assert [e for e in state.store.entries() if e["origin"] == "user"] == []
    assert not [e for e in errors if "no such luck" not in e], errors
    page.close()


def _press(page, selector):
    """Put the mouse on ``selector`` and press, without releasing."""
    # read in one go: the queue is redrawn once a second while a job runs, and a handle would go stale
    x, y = page.evaluate("""s => { const e = document.querySelector(s); e.scrollIntoView({block: 'center'});
                            const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }""",
                         selector)
    page.mouse.move(x, y)
    page.mouse.down()


def test_a_redraw_that_lands_while_a_button_is_pressed_does_not_lose_the_click(host, browser):
    """The answers that redraw the screen arrive on their own time.  A redraw between the press and the
    release used to take the pressed button out of the document, and the click then went to no button:
    the job never reached the host and the page said nothing (``test-gui (firefox)``, 2026-11-25 and
    2026-12-11: ``host jobs []`` with nothing submitting).  Here the redraw is made to land there."""
    url, state = host
    page, errors = _open(browser, url)
    page.click("#nav-runs")
    run = '#screen-runs [data-job="table_analytic"]'
    page.wait_for_selector(run)
    # held while the pointer is down, drawn once it is up.  (The button is marked after the press: before
    # it, the screen's own late redraw -- the one this test is about -- could still take the mark away.)
    # Each of the three redraws is held on its own: the screen, the queue with its field groups, the form.
    marks = {"render": run, "drawQueue": "#field-groups > *", "renderForm": "#form-body > *"}
    _press(page, "#screen-runs h2")
    for sel in marks.values():
        page.eval_on_selector(sel, "e => { e.dataset.before = '1'; }")
    for fn, sel in marks.items():
        page.evaluate(f"{fn}()")
        left = {f: page.evaluate(f"!!document.querySelector('{q}[data-before]')") for f, q in marks.items()}
        assert all(left.values()), (fn, left)                                     # not redrawn under the press
    page.mouse.up()
    for sel in marks.values():                                                    # and not dropped
        page.wait_for_function(f"!document.querySelector('{sel}[data-before]')", timeout=5000)
    assert state.jobs.listing() == []
    # what a click asks for is still drawn at once, not after the release: the click lets redraws through
    assert page.evaluate("""() => {
        document.dispatchEvent(new PointerEvent('pointerdown',
            {pointerType: 'mouse', button: 0, buttons: 1, bubbles: true}));
        document.querySelector('#nav-table').click();
        const drawn = !document.getElementById('screen-table').hidden;
        document.querySelector('#nav-runs').click();
        return drawn && !document.getElementById('screen-runs').hidden; }""")
    page.wait_for_selector(run)
    # the whole screen redrawn under a pressed job button: the job is submitted all the same
    _press(page, run)
    page.evaluate("render()")
    page.mouse.up()
    _shown(page, state, errors, lambda: page.wait_for_function(
        "document.querySelectorAll('#screen-runs [data-job-id]').length >= 1", timeout=15000))
    assert [j["job"] for j in state.jobs.listing()] == ["table_analytic"]
    _shown(page, state, errors, lambda: page.wait_for_function(
        "!!document.querySelector('#screen-runs [data-job-id][data-status=\"done\"]')", timeout=30000))
    # the queue redrawn under a pressed cancel button (the poll does this once a second while a job runs)
    _set_knob(page, "phy.packet_bytes", HOLDS_AT)
    page.click("#nav-runs")
    page.click(run)
    _shown(page, state, errors, lambda: page.wait_for_selector('#screen-runs [data-cancel]', timeout=20000))
    _press(page, "#screen-runs [data-cancel]")
    page.evaluate("drawQueue()")
    page.mouse.up()
    _shown(page, state, errors, lambda: page.wait_for_selector('#screen-runs [data-status="cancelled"]', timeout=20000))
    # a release the page never sees must not leave it frozen: the window losing focus, or the mouse moving
    # with no button down, lets the held redraw through
    def pointer(kind, button, buttons):
        return (f"document.dispatchEvent(new PointerEvent('{kind}', "
                f"{{pointerType: 'mouse', button: {button}, buttons: {buttons}, bubbles: true}}))")

    for lets_go in ("window.dispatchEvent(new Event('blur'))", pointer("pointermove", -1, 0)):
        page.evaluate(pointer("pointerdown", 0, 1))
        page.eval_on_selector(run, "e => { e.dataset.before = '1'; }")
        page.evaluate("render()")
        assert page.evaluate(f"!!document.querySelector('{run}[data-before]')"), lets_go
        page.evaluate(lets_go)
        assert page.evaluate(f"!document.querySelector('{run}[data-before]')"), lets_go
    # a press of another button (the context menu's) holds nothing
    page.eval_on_selector(run, "e => { e.dataset.before = '1'; }")
    page.evaluate(pointer("pointerdown", 2, 2))
    page.evaluate("render()")
    assert page.evaluate(f"!document.querySelector('{run}[data-before]')")
    assert not errors, errors
    page.close()


def test_a_preview_then_a_full_table_come_back_to_one_result(host, browser):
    url, state = host
    page, errors = _open(browser, url)
    _set_knob(page, "frontend.pa.obo_db", 9.5)
    page.click("#nav-runs")
    page.click('#screen-runs [data-job="table_analytic"]')
    _shown(page, state, errors, lambda: page.wait_for_function(
        "!!document.querySelector('[data-field-group=\"table.analytic\"][data-state=\"fresh\"]')", timeout=30000))
    page.click("#nav-table")
    _shown(page, state, errors,
           lambda: page.wait_for_selector("#assembled-note", state="attached", timeout=15000))
    # the caveat names rows: the ones the payload flags, no others
    report, _ = state.table(state.study)
    flagged = report["assembled"]["rows_whose_decoder_cap_may_be_lower"]
    drawn = page.evaluate("[...document.querySelectorAll('#screen-table [data-may-be-lower=\"true\"]')]"
                          ".map(e => e.dataset.label)")
    assert sorted(drawn) == sorted(flagged) and 0 < len(flagged) < len(report["rows"])
    # the full table for the same form: four parts, one result, the caveat gone
    page.click("#nav-runs")
    page.click('#screen-runs [data-job="table"]')
    _shown(page, state, errors, lambda: page.wait_for_function(
        "!!document.querySelector('[data-field-group=\"table.td\"][data-state=\"fresh\"]')", timeout=30000))
    page.click("#nav-table")
    page.wait_for_function("!document.getElementById('assembled-note')", timeout=15000)
    ids = {page.get_attribute(f'#screen-table [data-part-result="{p}"]', "data-result-id")
           for p in guistore.TABLE_PARTS}
    assert len(ids) == 1 and next(iter(ids)).startswith("table-")
    assert page.evaluate("document.querySelectorAll('#screen-table [data-may-be-lower=\"true\"]').length") == 0
    assert not errors, errors
    page.close()


def test_one_language_at_a_time_and_an_ay_row_lights_its_blocks(host, browser):
    url, state = host
    page, errors = _open(browser, url)
    table = guistore.load_baseline()["table"]["report"]
    row = next(r for r in table["rows"] if r["label"] == B32)
    cjk = re.compile(r"[\u4e00-\u9fff]")
    # English: the row's reason is the payload's English, and no Chinese is left in the row
    if page.evaluate("document.documentElement.lang") != "en":
        page.click("#lang-toggle")
    page.wait_for_function(f"document.querySelector('#screen-table [data-label=\"{B32}\"]').textContent"
                           f".includes({json.dumps(row['reason_en'])})")
    assert not cjk.search(_row(page, B32))
    # ... and the LO section names its models in English, the sensitivity ends in their source's unit
    lo = table["lo_models"]["models"]
    text = page.text_content("#lo-models")
    assert all(m["label"]["en"] in text for m in lo) and not any(m["label"]["zh"] in text for m in lo)
    walden = next(k for k in table["sensitivity"]["knobs"] if k["knob"] == "Walden FoM")
    assert walden["value_display"]["unit"] == "fJ/conv.-step"
    assert walden["value_display"]["text"] in page.text_content(
        f'#sens [data-sens-knob="{walden["knob"]}|{walden["value_text"]}"]')
    # Chinese: the same row in Chinese
    page.click("#lang-toggle")
    page.wait_for_function(f"document.querySelector('#screen-table [data-label=\"{B32}\"]').textContent"
                           f".includes({json.dumps(row['reason'])})")
    assert all(m["label"]["zh"] in page.text_content("#lo-models") for m in lo)
    # an 802.11ay row selected: the system diagram lights the blocks its report measured alone
    terms = g.ay_block_terms(guistore.load_baseline()["ay"]["report"])["waveforms"]["ay_sc"]["terms"]
    ay = next(r for r in table["ay_rows"] if r["waveform"] == "ay_sc")
    page.click(f'#screen-table [data-label="{ay["label"]}"]')
    page.click("#nav-system")
    page.wait_for_selector("#screen-system [data-ay-term]", state="attached", timeout=20000)
    drawn = page.evaluate("[...new Set([...document.querySelectorAll('#screen-system [data-ay-term]')]"
                          ".map(e => e.dataset.ayTerm))]")
    assert sorted(drawn) == sorted(t["impairment"] for t in terms)
    worst = next(t for t in terms if t["dominant"])
    assert f"{abs(worst['evm_db']):.1f}" in page.text_content(
        f'#screen-system [data-ay-term="{worst["impairment"]}"]')
    assert not errors, errors
    page.close()

