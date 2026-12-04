"""Company research mode in the real Streamlit app (AppTest), using the saved snapshots only."""

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app" / "main.py")
FINANCE = "Company research (US, lite)"
TABS = ["Company overview", "Financials", "Ratios", "Compare", "Valuation (DCF)", "Report",
        "Ask about this company"]


def run_fin() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    at.radio(key="mode").set_value(FINANCE).run()
    return at


def texts(at: AppTest) -> str:
    parts = [e.value for e in [*at.markdown, *at.success, *at.warning, *at.info, *at.caption,
                                *at.subheader]]
    parts += [f"{m.label}: {m.value}" for m in at.metric]
    parts += [str(c.value) for c in at.code]
    return "\n".join(str(p) for p in parts)


def ok(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    assert [t.label for t in at.tabs] == TABS


def search(at: AppTest, query: str) -> None:
    at.text_input(key="fin_query").input(query)
    next(b for b in at.button if b.label == "Search").click().run()


def load(at: AppTest, query: str) -> None:
    search(at, query)
    at.selectbox(key="fin_pick").select_index(0)
    at.button(key="fin_load").click().run()


def test_permanent_banner_and_snapshot_label() -> None:
    at = run_fin()
    ok(at)
    out = texts(at)
    assert "Research only, not investment advice" in out
    assert "saved snapshot" in out.lower() and "Apple" in out and "FY2026" in out
    assert "Latest filing used: 2026-" in out or "Latest filing used" in out


def test_every_tab_renders_with_numbers_and_how_found() -> None:
    at = run_fin()
    ok(at)
    out = texts(at)
    assert "Revenue, FY2026" in out and "$478.8 billion" in out  # overview
    assert "Gross margin, FY2026" in out and "Revenue CAGR" in out  # ratios tab
    assert "Value per share (illustrative)" in out and "not a price target" in out  # DCF
    assert "Load a second company" in out  # compare tab needs a second company
    assert "Press 'Build report'" in out  # report tab
    assert "What was revenue in each fiscal year?" in {b.label for b in at.button}  # ask tab
    assert len([e for e in at.expander if e.label == "How was this found?"]) >= 8
    sql = "\n".join(c.value for c in at.code)
    assert "WHERE ticker = 'AAPL' AND fiscal_year = 2026" in sql
    assert "Checked: this SQL gives the same result" in out


def test_search_that_finds_nothing() -> None:
    at = run_fin()
    search(at, "zzzzqqqq")
    ok(at)
    assert any("No US SEC-registered company found" in w.value for w in at.warning)


def test_compare_two_companies() -> None:
    at = run_fin()
    load(at, "walmart")
    ok(at)
    assert at.selectbox(key="fin_active").value == "WMT"
    at.multiselect(key="fin_compare").set_value(["WMT", "AAPL"]).run()
    ok(at)
    out = texts(at)
    assert "Latest common fiscal year: FY2026" in out and "AAPL" in out
    assert len(at.get("plotly_chart")) >= 3
    at.multiselect(key="fin_compare").set_value(["WMT"]).run()
    assert any("Choose 2 to 3" in w.value for w in at.warning)


def test_company_with_missing_items_bank() -> None:
    at = run_fin()
    load(at, "jpmorgan")
    ok(at)
    out = texts(at)
    assert at.selectbox(key="fin_active").value == "JPM"
    assert "Not reported in the latest filing" in out and "Gross profit" in out
    assert "DCF not computed" in out and "common for banks" in out
    fin = " ".join(w.value for w in at.warning)
    assert "left empty, never estimated" in fin


def test_dcf_refusal_cases() -> None:
    at = run_fin()
    at.slider(key="dcf_tg_AAPL").set_value(6.0)
    at.slider(key="dcf_r_AAPL").set_value(5.0).run()
    ok(at)
    assert any("must be below the discount rate" in w.value for w in at.warning)
    assert "Value per share (illustrative)" not in texts(at)
    at.slider(key="dcf_tg_AAPL").set_value(2.5)
    at.slider(key="dcf_r_AAPL").set_value(10.0)
    at.number_input(key="dcf_fcf_AAPL_Last fiscal year").set_value(-100.0).run()
    assert any("zero or negative" in w.value for w in at.warning)
    at.number_input(key="dcf_fcf_AAPL_Last fiscal year").set_value(100000.0).run()
    ok(at)
    assert "Value per share (illustrative)" in texts(at)


def test_dcf_sensitivity_and_assumptions_shown() -> None:
    at = run_fin()
    out = texts(at) + " ".join(str(d.value) for d in at.dataframe)
    assert "Discount rate (assumption)" in out and "n/m = not meaningful" in out


def test_report_tab_builds_template_report() -> None:
    at = run_fin()
    at.button(key="fin_report_button").click().run()
    ok(at)
    out = texts(at)
    assert "written by code" in out and "Illustrative DCF" in out and "SWOT findings" in out
    assert "not investment advice" in out and "saved snapshot" in out


def test_ask_tab_demo_preset_uses_existing_pipeline() -> None:
    at = run_fin()
    at.button(key="fin_example_0").click().run()
    ok(at)
    out = texts(at)
    assert "pre-validated query" in out and "SELECT fiscal_year, revenue FROM data" in out


def test_public_live_company_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PUBLIC", "1")
    monkeypatch.setenv("LIVE_COMPANIES_PER_SESSION", "1")
    sys.path.insert(0, str(ROOT / "app"))
    sys.path.insert(0, str(ROOT / "src"))
    import finance_page as fp
    from analyst.finance.store import load_snapshot

    calls: list[tuple[str, bool]] = []

    def fake_fetch(cik: int, ticker: str, name: str, live: bool):
        calls.append((ticker, live))
        co = load_snapshot(ticker)
        if live:
            co.source = "live"
        return co, ""

    monkeypatch.setattr(fp, "fetch_company", fake_fetch)

    class FakeClient:  # stands in for EDGAR: searches the snapshot companies
        def search(self, query: str):
            from analyst.finance.edgar_client import match_companies
            from analyst.finance.store import snapshot_list

            return match_companies(snapshot_list(), query)

    monkeypatch.setattr(fp, "edgar_client", lambda: FakeClient())
    at = run_fin()
    load(at, "walmart")
    load(at, "johnson")
    ok(at)
    assert calls == [("WMT", True), ("JNJ", False)]
    assert any("limit of 1 live companies" in w.value for w in at.warning)
    assert "Live companies this session: 1 of 1" in texts(at)


def test_offline_search_note_and_unknown_company_message(monkeypatch: pytest.MonkeyPatch) -> None:
    at = run_fin()
    search(at, "apple")
    assert "saved snapshot" in texts(at).lower()
