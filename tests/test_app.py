"""Run the real Streamlit app headless (AppTest): every tab renders for samples and uploads."""

import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app" / "main.py")
TABS = ["Overview", "Cleaning report", "Columns", "KPIs", "Trends", "Anomalies", "Forecast",
        "Dashboard", "Ask your data", "Insights"]


def run_app(source: str) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    at.radio(key="source").set_value(source).run()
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


def ask_tab_text(at: AppTest) -> str:
    return texts(at) + "\n" + "\n".join(str(e.value) for e in at.code)


def test_ask_tab_demo_mode_without_key() -> None:
    at = run_app("Retail sales (synthetic)")
    check_ok(at)
    assert "Demo mode: no AI key is configured" in texts(at)
    at.button(key="example_0").click().run()  # "What is the total revenue?"
    check_ok(at)
    out = ask_tab_text(at)
    assert "pre-validated query" in out and 'SUM("revenue") AS total_revenue' in out
    assert "10,296,030.94" in out
    at.text_input[0].input("What is the meaning of life?")
    next(b for b in at.button if b.label == "Ask").click().run()  # not a preset: friendly
    check_ok(at)
    assert any("only answers the preset questions" in w.value for w in at.warning)


def test_ask_tab_with_fake_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    from analyst import llm
    from analyst.nlq import SQL_SYSTEM

    def respond(system: str, prompt: str) -> str:
        if system == SQL_SYSTEM:
            return ('{"sql": "SELECT \\"category\\", SUM(\\"revenue\\") AS revenue FROM data '
                    'GROUP BY 1 ORDER BY 2 DESC"}')
        return "Electronics has the highest revenue."

    monkeypatch.setattr(llm, "get_provider", lambda: llm.FakeProvider(respond))
    at = run_app("SaaS subscriptions (synthetic)")
    at.radio(key="source").set_value("Retail sales (synthetic)").run()
    at.text_input[0].input("Revenue per category, please")
    next(b for b in at.button if b.label == "Ask").click().run()
    check_ok(at)
    out = ask_tab_text(at)
    assert "Demo mode" not in out and "AI questions used this session: 1 of 15" in out
    assert "Electronics has the highest revenue." in out
    assert "Grounding check passed" in out and "Answered by: fake" in out
    assert 'SUM("revenue")' in out
    assert len(at.get("plotly_chart")) >= 7  # the automatic bar chart was added


def test_insights_tab_demo_template() -> None:
    at = run_app("Retail sales (synthetic)")
    at.button(key="insights_button").click().run()
    check_ok(at)
    out = texts(at)
    assert "written by code" in out and "Linked finding A1" in out
    assert "Written by: template." in out


def test_insights_tab_with_fake_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    from analyst import llm

    reply = ('{"summary": "Revenue grows steadily, with a few unusual periods.", '
             '"recommendations": [{"finding_id": "A1", "action": "Review the spike."}, '
             '{"finding_id": "T1", "action": "Plan for growth."}, '
             '{"finding_id": "F1", "action": "Use the forecast as a baseline."}]}')
    monkeypatch.setattr(llm, "get_provider", lambda: llm.FakeProvider([reply]))
    at = run_app("Retail sales (synthetic)")
    at.button(key="insights_button").click().run()
    check_ok(at)
    out = texts(at)
    assert "Revenue grows steadily" in out and "Linked finding T1" in out
    assert "Grounding check passed" in out and "Written by: fake." in out


def test_public_mode_notices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PUBLIC", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    at = run_app("Retail sales (synthetic)")
    check_ok(at)
    warnings = " ".join(w.value for w in at.warning)
    assert "do not upload private or sensitive data" in warnings
    assert "synthetic sample data" in warnings
    assert "Demo mode: no AI key is configured" in texts(at)
