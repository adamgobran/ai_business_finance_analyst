"""Trends, anomalies and forecasts: ground truth from docs/sample_data.md, plus edge cases."""

import numpy as np
import pandas as pd
import pytest

from analyst.anomalies import detect_anomalies, robust_scores
from analyst.forecast import run_forecast
from analyst.store import DataStore
from analyst.trends import AnalysisError, aggregate, analyse_trend


def daily(values: list[float], start: str = "2024-01-01") -> pd.DataFrame:
    return pd.DataFrame({"day": pd.date_range(start, periods=len(values)), "sales": values})


# ---- ground truth: retail_sales.csv ------------------------------------------------------

@pytest.mark.parametrize("measure", ["revenue", None])
def test_injected_retail_anomalies_are_found(retail: tuple, measure: str | None) -> None:
    df = retail[0]
    res = detect_anomalies(df, "order_date", measure, ["region", "category", "product"])
    found = {(f.kind, f.when, f.segment) for f in res.findings}
    assert ("spike", "2024-08-14", None) in found
    assert ("drop", "2025-04-09", None) in found
    west = [f for f in res.findings if f.segment == "region = West"]
    assert len(west) == 1 and west[0].kind == "segment drop"
    assert pd.Timestamp("2025-06-02") <= west[0].start < pd.Timestamp("2025-06-16")
    assert len(res.findings) == 3  # nothing else is flagged


def test_retail_anomaly_values_match_docs(retail: tuple) -> None:
    res = detect_anomalies(retail[0], "order_date", None, ["region"])
    observed = {f.kind: f.observed for f in res.findings}
    assert observed == {"spike": 140, "drop": 3, "segment drop": 12}  # orders, see the docs
    west = res.findings[-1]
    assert west.when == "2025-06-02 to 2025-06-15"


@pytest.mark.parametrize("measure", ["revenue", None])
def test_every_finding_sql_reproduces_its_value(retail: tuple, measure: str | None) -> None:
    df = retail[0]
    store = DataStore(df)
    res = detect_anomalies(df, "order_date", measure, ["region"])
    for f in res.findings:
        assert f.description and f.method and f.threshold and f.expected > 0
        assert store.run_sql(f.sql).iloc[0, 0] == pytest.approx(f.observed), f.description


def test_series_sql_matches_pandas(retail: tuple) -> None:
    df = retail[0]
    for grain in ("day", "week", "month"):
        ts = aggregate(df, "order_date", "revenue", grain)
        out = DataStore(df).run_sql(ts.sql).set_index("period")["value"]
        expected = ts.values[ts.values != 0]
        assert len(out) == len(expected)
        np.testing.assert_allclose(out.to_numpy(), expected.to_numpy())


def test_retail_trend_is_up(retail: tuple) -> None:
    t = analyse_trend(retail[0], "order_date", "revenue")
    assert t.series.grain == "week" and len(t.series.values) == 104
    assert t.direction == "up" and t.p_value < 0.05 and t.strength in ("moderate", "strong")
    assert "incomplete last period" in t.series.notes[0]
    assert t.change.period == pd.Timestamp("2025-12-22")
    assert "upward trend" in t.summary


def test_retail_forecast_beats_naive(retail: tuple) -> None:
    f = run_forecast(retail[0], "order_date", "revenue")
    assert f.ok and f.series.grain == "month" and f.horizon == 6
    assert f.mape < f.naive_mape
    fc = f.forecast
    assert len(fc) == 6 and fc["period"].iloc[0] == pd.Timestamp("2026-01-01")
    assert (fc["lower"] <= fc["forecast"]).all() and (fc["forecast"] <= fc["upper"]).all()


def test_weekly_retail_forecast_is_refused_honestly(retail: tuple) -> None:
    f = run_forecast(retail[0], "order_date", "revenue", grain="week")
    assert not f.ok and f.forecast is None
    assert f.mape >= f.naive_mape and "No reliable forecast" in f.message


# ---- saas_subscriptions.csv: clean, no injected anomalies -----------------------------------

def test_saas_gives_sensible_output(saas: tuple) -> None:
    df = saas[0]
    assert detect_anomalies(df, "signup_date", "mrr", ["plan", "country"]).findings == []
    t = analyse_trend(df, "signup_date", "mrr")
    assert t.series.grain == "month" and t.direction == "flat"
    f = run_forecast(df, "signup_date", "mrr")
    assert f.mape is not None and f.naive_mape is not None
    if f.ok:
        assert f.mape < f.naive_mape
    else:
        assert "No reliable forecast" in f.message and f.forecast is None


# ---- edge cases --------------------------------------------------------------------------

def test_no_date_column() -> None:
    df = pd.DataFrame({"sales": [1.0, 2.0, 3.0]})
    with pytest.raises(AnalysisError, match="no date column"):
        analyse_trend(df, None, "sales")
    with pytest.raises(AnalysisError, match="no date column"):
        detect_anomalies(df, None, "sales")
    f = run_forecast(df, None, "sales")
    assert not f.ok and "no date column" in f.message


def test_constant_series() -> None:
    df = daily([5.0] * 60)
    t = analyse_trend(df, "day", "sales")
    assert t.direction == "flat" and t.slope == 0
    assert detect_anomalies(df, "day", "sales").findings == []
    f = run_forecast(df, "day", "sales")
    assert not f.ok and "same in every" in f.message


def test_constant_series_with_one_spike() -> None:
    values = [5.0] * 60
    values[30] = 50.0
    findings = detect_anomalies(daily(values), "day", "sales").findings
    assert [(f.kind, f.when) for f in findings] == [("spike", "2024-01-31")]


def test_very_short_series() -> None:
    df = daily([1.0, 2.0, 3.0])
    with pytest.raises(AnalysisError, match="at least 4"):
        analyse_trend(df, "day", "sales")
    with pytest.raises(AnalysisError, match="at least 8"):
        detect_anomalies(df, "day", "sales")
    f = run_forecast(df, "day", "sales")
    assert not f.ok and "At least 26 are needed" in f.message


def test_missing_values_are_skipped() -> None:
    df = daily([10.0, np.nan, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0])
    df.loc[9, "day"] = pd.NaT
    ts = aggregate(df, "day", "sales")
    assert len(ts.values) == 9 and ts.values.iloc[1] == 0 and ts.values.sum() == 430
    assert analyse_trend(df, "day", "sales").direction == "up"
    detect_anomalies(df, "day", "sales")  # runs without error


def test_robust_scores_handle_negative_values() -> None:
    s = pd.Series([-1.0, 1.0] * 10 + [40.0] + [-1.0, 1.0] * 10)
    score, _, log = robust_scores(s, 7)
    assert not log and score.abs().idxmax() == 20
