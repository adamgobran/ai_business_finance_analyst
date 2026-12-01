"""Charts return valid Plotly figures; dashboard numbers come from SQL and match pandas."""

from datetime import date

import plotly.graph_objects as go
import pytest

from analyst.anomalies import detect_anomalies
from analyst.charts import (
    bar_chart,
    distribution_chart,
    forecast_chart,
    line_chart,
    time_series_chart,
)
from analyst.dashboard import build_dashboard
from analyst.forecast import run_forecast
from analyst.store import DataStore


def test_time_series_chart_marks_anomalies(retail: tuple) -> None:
    res = detect_anomalies(retail[0], "order_date", "revenue", ["region"])
    fig = time_series_chart(res.series, res.findings)
    assert isinstance(fig, go.Figure)
    names = [t.name for t in fig.data]
    assert names == ["revenue", "Spike", "Drop"]
    assert len(fig.layout.shapes) == 1  # the West segment drop
    fig.to_json()  # serialisable, so it renders


@pytest.mark.parametrize("grain,band", [(None, True), ("week", False)])
def test_forecast_chart(retail: tuple, grain: str | None, band: bool) -> None:
    fig = forecast_chart(run_forecast(retail[0], "order_date", "revenue", grain))
    names = [t.name for t in fig.data]
    assert names[:3] == ["Actual", "Backtest: model", "Backtest: naive"]
    assert ("95% interval" in names) is band
    fig.to_json()


def test_dashboard_matches_pandas_and_charts_render(retail: tuple) -> None:
    df = retail[0]
    d = build_dashboard(DataStore(df), "revenue", "region", "order_date",
                        date(2025, 1, 1), date(2025, 3, 31))
    sel = df[(df["order_date"] >= "2025-01-01") & (df["order_date"] < "2025-04-01")]
    k = {m.name: m.value for m in d.kpis}
    assert k["Rows"] == len(sel)
    assert k["Total revenue"] == pytest.approx(sel["revenue"].sum())
    assert k["Average revenue"] == pytest.approx(sel["revenue"].mean())
    by_region = sel.groupby("region")["revenue"].sum()
    assert d.by_dimension.set_index("segment")["revenue"].to_dict() == pytest.approx(
        by_region.to_dict())
    assert d.over_time["value"].sum() == pytest.approx(sel["revenue"].sum())
    assert d.histogram["row_count"].sum() == len(sel)
    assert all(m.sql for m in d.kpis) and len(d.sql) == 3
    for fig in (bar_chart(d.by_dimension, "segment", "revenue", "Revenue by region"),
                distribution_chart(d.histogram, "Distribution", "revenue"),
                line_chart(d.over_time, "period", "value", "Per day", "revenue")):
        assert isinstance(fig, go.Figure) and len(fig.data) == 1
        fig.to_json()


def test_dashboard_without_measure_or_dates(saas: tuple) -> None:
    d = build_dashboard(DataStore(saas[0]), None, "plan", None)
    assert [m.name for m in d.kpis] == ["Rows"] and d.kpis[0].value == 3000
    assert d.over_time is None and d.histogram is None
    assert d.by_dimension["rows"].sum() == 3000
