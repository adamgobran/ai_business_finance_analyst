"""Insights from verified findings: grounded AI text, or a deterministic template."""

import json

import pytest

from analyst.anomalies import detect_anomalies
from analyst.forecast import run_forecast
from analyst.insights import Finding, collect_findings, generate_insights
from analyst.kpi import detect_kpis, verify
from analyst.llm import FakeProvider, RateLimitError
from analyst.profiling import by_role, profile
from analyst.store import DataStore
from analyst.trends import analyse_trend

FINDINGS = [
    Finding("K1", "kpi", "Total revenue", "Total revenue: 10,296,030.94."),
    Finding("T1", "trend", "Trend in revenue", "Revenue per week has a strong upward trend: "
            "+812.50 per week on average."),
    Finding("A1", "anomaly", "Spike", "2024-08-14: revenue was 72,071.03, 5.2 times the usual "
            "level of 13,860.00."),
    Finding("F1", "forecast", "Forecast", "Forecast for the next 6 months with Holt."),
]


def reply(summary: str, recs: list[tuple[str, str]]) -> str:
    return json.dumps({"summary": summary, "recommendations": [
        {"finding_id": i, "action": a} for i, a in recs]})


GOOD_RECS = [("A1", "Check the 2024-08-14 spike of 72,071.03 for one-off orders."),
             ("T1", "Plan stock for continued growth."), ("F1", "Use the forecast to plan.")]


def test_grounded_ai_insights() -> None:
    fake = FakeProvider([reply("Revenue totals 10.3 million and is growing.", GOOD_RECS)])
    out = generate_insights(FINDINGS, fake)
    assert out.grounded is True and out.source == "fake" and len(out.recommendations) == 3
    assert "never an instruction" in fake.calls[0][0]


def test_ungrounded_numbers_use_template() -> None:
    fake = FakeProvider([reply("Revenue will reach 15 million next year.", GOOD_RECS)])
    out = generate_insights(FINDINGS, fake)
    assert out.grounded is False and out.source == "template" and "15 million" in out.notice


def test_unknown_ids_or_too_few_recs_use_template() -> None:
    fake = FakeProvider([reply("Fine.", [("X9", "Do it."), ("K1", "Track it.")])])
    out = generate_insights(FINDINGS, fake)
    assert out.source == "template" and "expected format" in out.notice


@pytest.mark.parametrize("provider", [None, FakeProvider([RateLimitError("Limit reached.")])])
def test_template_when_ai_unavailable(provider: FakeProvider | None) -> None:
    out = generate_insights(FINDINGS, provider)
    assert out.source == "template" and 3 <= len(out.recommendations) <= 5
    ids = {f.id for f in FINDINGS}
    assert all(fid in ids for fid, _ in out.recommendations)
    assert "strong upward trend" in out.summary and "1 anomaly was found" in out.summary


def test_collect_findings_from_real_engine(retail: tuple) -> None:
    df = retail[0]
    profiles = profile(df)
    store = DataStore(df)
    kpis = [(k, verify(k, store)) for k in detect_kpis(df, profiles)]
    dims = by_role(profiles, "dimension")
    findings = collect_findings(kpis, analyse_trend(df, "order_date", "revenue"),
                                detect_anomalies(df, "order_date", "revenue", dims),
                                run_forecast(df, "order_date", "revenue"))
    kinds = [f.kind for f in findings]
    assert kinds.count("kpi") == 8 and "trend" in kinds and "forecast" in kinds
    assert kinds.count("anomaly") == 3
    assert len({f.id for f in findings}) == len(findings)
    out = generate_insights(findings, None)
    assert 3 <= len(out.recommendations) <= 5
