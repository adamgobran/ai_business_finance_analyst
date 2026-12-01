"""Run the real Streamlit app headless (AppTest): every tab renders for samples and uploads."""

import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app" / "main.py")
TABS = ["Overview", "Cleaning report", "Columns", "KPIs", "Trends", "Anomalies", "Forecast",
        "Dashboard"]


def run_app(source: str) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    at.radio[0].set_value(source).run()
    return at


def texts(at: AppTest) -> str:
    """All visible text: markdown, alerts, captions and metric labels/values."""
    parts = [e.value for e in [*at.markdown, *at.success, *at.warning, *at.info, *at.caption]]
    parts += [f"{m.label}: {m.value}" for m in at.metric]
    return "\n".join(str(p) for p in parts)


def check_ok(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    assert [t.label for t in at.tabs] == TABS


def test_retail_sample() -> None:
    at = run_app("Retail sales (synthetic)")
    check_ok(at)
    out = texts(at)
    assert "Rows: 19,872" in out
    assert "upward trend" in out
    assert "2024-08-14: revenue was 72,071.03" in out
    assert "2025-04-09: revenue was 476.44" in out
    assert "region = West: revenue fell" in out
    assert "Forecast for the next 6 months" in out
    assert "Backtest error (MAPE), model: 16.8%" in out
    assert "Total revenue" in out
    assert len(at.get("plotly_chart")) >= 6
    sql = "\n".join(c.value for c in at.code)
    assert "date_trunc('week', \"order_date\")" in sql and "\"region\" = 'West'" in sql


def test_saas_sample() -> None:
    at = run_app("SaaS subscriptions (synthetic)")
    check_ok(at)
    out = texts(at)
    assert "Rows: 3,000" in out
    assert "No statistically significant trend" in out
    assert "No anomalies found" in out
    assert "No reliable forecast" in out


def test_dashboard_selection_changes_sql() -> None:
    at = run_app("Retail sales (synthetic)")
    at.selectbox(key="dash_dim").set_value("category")
    at.date_input[0].set_value((pd.Timestamp("2025-01-01").date(),
                                pd.Timestamp("2025-01-31").date())).run()
    check_ok(at)
    sql = "\n".join(c.value for c in at.code)
    assert "TIMESTAMP '2025-02-01'" in sql and "\"category\" AS segment" in sql
    assert any(m.label == "Rows" and m.value != "19,872" for m in at.metric)


def small_table() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    days = pd.date_range("2024-01-01", periods=120)
    return pd.DataFrame({"Date": days, "Region": rng.choice(["A", "B"], 120),
                         "Sales": np.round(rng.uniform(80, 120, 120), 2)})


@pytest.mark.parametrize("name,mime", [("small.csv", "text/csv"), (
    "small.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")])
def test_upload(name: str, mime: str) -> None:
    df = small_table()
    if name.endswith(".csv"):
        content = df.to_csv(index=False).encode()
    else:
        buf = io.BytesIO()
        df.to_excel(buf, index=False)
        content = buf.getvalue()
    at = run_app("Upload a file")
    at.file_uploader[0].upload(name, content, mime).run()
    check_ok(at)
    out = texts(at)
    assert "Rows: 120" in out and "Total sales" in out
    assert "sales per week" in out.lower() or "trend" in out.lower()
