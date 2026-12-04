"""SWOT rules, comparison and report (templated and with a fake LLM)."""

import json

import pytest

from analyst.finance.compare import compare, indexed_series
from analyst.finance.dcf import defaults_for, run_dcf
from analyst.finance.report import build_report, to_html, to_markdown
from analyst.finance.store import load_snapshot
from analyst.finance.swot import CATEGORIES, THRESHOLDS, swot_findings
from analyst.llm import FakeProvider, ProviderError
from finance_fixtures import simple_company


def test_swot_findings_have_rule_threshold_numbers_and_provenance() -> None:
    for t in ("AAPL", "WMT", "CVX", "JNJ"):
        findings = swot_findings(load_snapshot(t))
        assert findings
        for f in findings:
            assert f.category in CATEGORIES and f.rule and f.threshold and f.text and f.sql
            assert f.inputs and all(i["source_url"] for i in f.inputs if i["value"] is not None)


def test_swot_rules_trigger_on_constructed_company() -> None:
    bad = {"revenue": 100.0, "net_income": -5.0, "operating_cash_flow": 5.0,
           "capital_expenditure": 20.0, "current_assets": 10.0, "current_liabilities": 20.0,
           "shareholders_equity": -10.0, "total_debt": 50.0}
    co = simple_company({2019: bad, 2020: bad, 2021: bad, 2022: bad})
    titles = {f.title for f in swot_findings(co)}
    assert {"The company made a net loss", "Negative free cash flow",
            "Current liabilities exceed current assets",
            "Shareholders' equity is zero or negative"} <= titles
    assert THRESHOLDS["high_leverage_de"] == 2.0


def test_swot_skips_cash_conversion_for_banks() -> None:
    titles = {f.title for f in swot_findings(load_snapshot("JPM"))}
    assert "Weak cash conversion" not in titles


def test_compare_aligns_years_and_limits_to_three() -> None:
    cos = [load_snapshot(t) for t in ("AAPL", "WMT", "JNJ")]
    c = compare(cos)
    assert c.years == sorted(set.intersection(*(set(x.wide["fiscal_year"]) for x in cos)))
    assert list(c.table.columns) == ["AAPL", "WMT", "JNJ"] and "FROM data" in c.sql
    idx = indexed_series(c)
    assert (idx.iloc[0] == 100).all()
    with pytest.raises(ValueError):
        compare([*cos, load_snapshot("CVX")])
    with pytest.raises(ValueError):
        compare(cos[:1])
    with pytest.raises(ValueError):
        compare([cos[0], cos[0]])


def test_template_report_has_all_sections_and_disclaimer() -> None:
    co = load_snapshot("AAPL")
    dcf = run_dcf(defaults_for(co).inputs)
    peers = compare([co, load_snapshot("WMT")])
    rep = build_report(co, peers, dcf, None)
    md, html = to_markdown(rep), to_html(rep)
    for needle in ("not investment advice", "SEC EDGAR", "saved snapshot", "Illustrative DCF",
                   "Peer comparison", "SWOT findings", "Data sources and dates", "FY2026",
                   "https://www.sec.gov/Archives/", "not a price target"):
        assert needle in md, needle
    assert html.startswith("<!DOCTYPE html>") and "<table>" in html
    assert rep.narrative_source == "template" and "AI is off" in rep.notice


def test_report_dcf_refusal_is_explained() -> None:
    co = load_snapshot("JPM")
    rep = build_report(co, None, "Free cash flow cannot be computed ...", None)
    assert "Not computed. Free cash flow cannot be computed" in to_markdown(rep)
    assert "not reported" in to_markdown(rep)


def test_narrative_grounded_vs_ungrounded_and_errors() -> None:
    co = load_snapshot("AAPL")
    good = "Apple reported revenue of $478.8 billion in FY2026."
    rep = build_report(co, provider=FakeProvider([good]))
    assert rep.grounded is True and good in to_markdown(rep) and rep.narrative_source == "fake"
    rep = build_report(co, provider=FakeProvider(["Revenue was $999.0 billion in FY2026."]))
    assert rep.grounded is False and "999.0" in rep.notice and "$999.0" not in to_markdown(rep)
    rep = build_report(co, provider=FakeProvider([ProviderError("down")]))
    assert rep.grounded is None and rep.narrative_source == "template"


def test_html_escapes_text() -> None:
    co = load_snapshot("AAPL")
    co.name = "<script>x</script>"
    assert "<script>x" not in to_html(build_report(co))


def test_json_dump_of_report_inputs_is_serialisable() -> None:
    f = swot_findings(load_snapshot("AAPL"))[0]
    json.dumps(f.inputs, default=str)
