"""Streamlit entry point. Thin UI: all logic lives in src/analyst."""

import hashlib
import os
import re
import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "app"))
SETTINGS = ("GEMINI_API_KEY", "LLM_MODEL", "DEMO_PUBLIC", "QUESTIONS_PER_SESSION",
            "DAILY_QUESTION_LIMIT", "SEC_USER_AGENT", "LIVE_COMPANIES_PER_SESSION")


def load_settings() -> None:
    """Settings come from the environment or Streamlit secrets; a local .env only when not public.

    Environment variables win. A public demo never reads a file from the repository.
    """
    try:
        secrets = dict(st.secrets)
    except Exception:  # noqa: BLE001 - no secrets file configured: that is fine
        secrets = {}
    for name in SETTINGS:
        if name in secrets and name not in os.environ:
            os.environ[name] = str(secrets[name])
    if os.environ.get("DEMO_PUBLIC", "").strip().lower() not in {"1", "true", "yes", "on"}:
        load_dotenv(ROOT / ".env")  # keeps variables that are already set


load_settings()

from analyst import llm  # noqa: E402
from analyst.anomalies import AnomalyResult, detect_anomalies  # noqa: E402
from analyst.charts import (  # noqa: E402
    auto_chart,
    bar_chart,
    distribution_chart,
    forecast_chart,
    line_chart,
    time_series_chart,
)
from analyst.cleaning import clean  # noqa: E402
from analyst.dashboard import build_dashboard  # noqa: E402
from analyst.forecast import ForecastResult, run_forecast  # noqa: E402
from analyst.insights import collect_findings, generate_insights  # noqa: E402
from analyst.kpi import TracedMetric, detect_kpis, main_measures, verify  # noqa: E402
from analyst.loader import LoadError, limits, load_bytes  # noqa: E402
from analyst.nlq import (  # noqa: E402
    MAX_QUESTION_CHARS,
    Answer,
    answer_preset,
    answer_question,
    check_question,
    example_questions,
    find_preset,
    load_presets,
    schema_description,
)
from analyst.profiling import by_role, profile, profiles_frame  # noqa: E402
from analyst.sql_guard import SQLGuardError  # noqa: E402
from analyst.store import DataStore, QueryError  # noqa: E402
from analyst.trends import AnalysisError, TrendResult, analyse_trend  # noqa: E402
from analyst.usage import (  # noqa: E402
    DEFAULT_DAILY_LIMIT,
    DEFAULT_SESSION_LIMIT,
    DailyLimit,
    env_int,
    is_public,
)

SAMPLES = {
    "Retail sales (synthetic)": ROOT / "data/sample/retail_sales.csv",
    "SaaS subscriptions (synthetic)": ROOT / "data/sample/saas_subscriptions.csv",
}
ROWS = "Number of rows"

st.set_page_config(page_title="AI Business and Finance Analyst", layout="wide")


@st.cache_data(show_spinner="Analysing...", max_entries=8)
def analyse(data: bytes, filename: str, sheet: str | None) -> dict:
    """Load, clean, profile and compute KPIs; check each KPI's SQL against DuckDB."""
    loaded = load_bytes(data, filename, sheet)
    cleaned, report = clean(loaded.df)
    profiles = profile(cleaned)
    kpis = detect_kpis(cleaned, profiles)
    store = DataStore(cleaned)
    return {"loaded": loaded, "cleaned": cleaned, "report": report, "profiles": profiles,
            "kpis": [(k, verify(k, store)) for k in kpis]}


@st.cache_resource(max_entries=4)
def get_store(data: bytes, filename: str, sheet: str | None) -> DataStore:
    """One DuckDB store per dataset, shared by reruns."""
    return DataStore(analyse(data, filename, sheet)["cleaned"])


@st.cache_data(show_spinner="Finding trends...", max_entries=16)
def get_trend(data: bytes, filename: str, sheet: str | None, date_col: str | None,
              measure: str | None) -> TrendResult | str:
    try:
        return analyse_trend(analyse(data, filename, sheet)["cleaned"], date_col, measure)
    except AnalysisError as exc:
        return str(exc)


@st.cache_data(show_spinner="Looking for anomalies...", max_entries=16)
def get_anomalies(data: bytes, filename: str, sheet: str | None, date_col: str | None,
                  measure: str | None, dims: tuple[str, ...]) -> AnomalyResult | str:
    try:
        return detect_anomalies(analyse(data, filename, sheet)["cleaned"], date_col, measure,
                                list(dims))
    except AnalysisError as exc:
        return str(exc)


@st.cache_data(show_spinner="Testing a forecast...", max_entries=16)
def get_forecast(data: bytes, filename: str, sheet: str | None, date_col: str | None,
                 measure: str | None, grain: str | None) -> ForecastResult:
    return run_forecast(analyse(data, filename, sheet)["cleaned"], date_col, measure, grain)


def fmt(metric: TracedMetric) -> str:
    """Format a KPI value for a card."""
    if metric.kind == "label":
        return str(metric.value)
    if metric.kind == "percent":
        return f"{metric.value:,.1f}%"
    if metric.kind == "count":
        return f"{metric.value:,.0f}"
    return f"{metric.value:,.2f}"


def how_found(method: str, threshold: str, sql: str, note: str = "") -> None:
    """The 'How was this found?' expander used by every finding and forecast."""
    with st.expander("How was this found?"):
        st.write(f"**Method:** {method}")
        st.write(f"**Threshold:** {threshold}")
        if note:
            st.write(note)
        st.write("**SQL that reproduces the numbers** (run it on the cleaned data):")
        st.code(sql, language="sql")


def pick_measure(key: str) -> str | None:
    """Measure selector; 'Number of rows' means a row count."""
    options = [*measures, ROWS]
    default = options.index(mains[0]) if mains else len(options) - 1
    choice = st.selectbox("Measure", options, index=default, key=key)
    return None if choice == ROWS else choice


@st.cache_resource
def daily_limit() -> DailyLimit:
    """One counter of AI questions per day, shared by every session of this app process."""
    return DailyLimit(env_int("DAILY_QUESTION_LIMIT", DEFAULT_DAILY_LIMIT))


@st.cache_resource
def answer_cache() -> dict:
    """Answers to repeated questions, shared by sessions: (data, provider, question) -> Answer."""
    return {}


def provider_or_none() -> llm.Provider | None:
    """The AI provider, or None (demo mode) if there is no key or it cannot start."""
    try:
        return llm.get_provider()
    except llm.LLMError:
        return None


def plain(text: str) -> str:
    """Escape Markdown so AI text shows as plain text ($ would start LaTeX, [] a link)."""
    return re.sub(r"([\\`*_{}\[\]()#+!|$<>~])", r"\\\1", text)


def ask(question: str, provider: llm.Provider | None, demo: bool, presets: list[dict],
        store: DataStore, schema: str, digest: str) -> Answer:
    """Answer from the cache, the AI, or (demo mode, limits) a pre-validated preset."""
    if problem := check_question(question):
        return Answer(question, error=problem)
    preset = find_preset(question, presets)
    if demo or provider is None:
        return answer_preset(preset, store) if preset else Answer(
            question, error="Demo mode only answers the preset questions shown above.")
    key = (digest, provider.name, " ".join(question.lower().split()))
    cache = answer_cache()
    if key in cache:
        return cache[key]
    if not daily_limit().try_use():
        return answer_preset(preset, store) if preset else Answer(
            question, error="The daily AI question limit for this demo was reached.")
    st.session_state.questions_used += 1
    ans = answer_question(question, store, schema, provider)
    if ans.rate_limited and preset:
        ans = answer_preset(preset, store)
        ans.notice = "The AI usage limit was reached. " + ans.notice
    if not ans.error and ans.provider == provider.name and not ans.notice.startswith(
            "AI explanation unavailable"):
        if len(cache) > 500:  # ponytail: crude bound; use an LRU if memory ever matters
            cache.clear()
        cache[key] = ans
    return ans


def show_answer(ans: Answer) -> None:
    """Explanation, notice, result table, chart, and the SQL and checks."""
    st.markdown(f"**Question:** {plain(ans.question)}")
    if ans.error:
        st.warning(ans.error)
        return
    st.markdown(f"**Answer:** {plain(ans.explanation)}")
    if ans.notice:
        st.info(ans.notice)
    st.dataframe(ans.result, hide_index=True)
    fig = auto_chart(ans.result)
    if fig is not None:
        st.plotly_chart(fig, width="stretch", key="answer_chart")
    with st.expander("SQL and checks"):
        st.code(ans.sql or "", language="sql")
        if ans.grounded is True:
            st.success("Grounding check passed: every number in the explanation is in the "
                       "result table (or a correct rounding or percentage of it).")
        elif ans.grounded is False:
            st.warning("Grounding check failed: the AI explanation was replaced by a summary "
                       "written by code.")
        else:
            st.caption("Grounding check: not needed, the summary was written by code.")
        st.caption(f"Answered by: {ans.provider}. The SQL passed the SQL guard (one read-only "
                   "SELECT, row limit) and ran on the cleaned data.")


def demo_reason_for(provider: llm.Provider | None) -> str:
    """Why the app is in demo mode (preset questions only), or '' when AI questions are allowed."""
    st.session_state.setdefault("questions_used", 0)
    return ("no AI key is configured" if provider is None else
            f"you used all {env_int('QUESTIONS_PER_SESSION', DEFAULT_SESSION_LIMIT)} AI "
            "questions for this session"
            if st.session_state.questions_used >= env_int("QUESTIONS_PER_SESSION",
                                                          DEFAULT_SESSION_LIMIT) else
            "the daily AI question limit for this demo was reached"
            if daily_limit().used >= daily_limit().limit else "")


BUSINESS, FINANCE = "Business data", "Company research (US, lite)"
st.title("AI Business and Finance Analyst")
PUBLIC = is_public()
mode = st.sidebar.radio("Mode", [BUSINESS, FINANCE], key="mode")
if mode == FINANCE:
    import finance_page

    finance_page.render(ask, show_answer, provider_or_none(),
                        demo_reason_for(provider_or_none()),
                        env_int("QUESTIONS_PER_SESSION", DEFAULT_SESSION_LIMIT),
                        lambda: daily_limit().try_use())
    st.stop()
if PUBLIC:
    st.warning("Public demo on a shared server. Uploaded files are processed in memory on shared "
               "infrastructure: do not upload private or sensitive data. Use the synthetic "
               "sample datasets if in doubt.")

with st.sidebar:
    st.header("Data")
    choice = st.radio("Source", [*SAMPLES, "Upload a file"], key="source")
    if choice == "Upload a file":
        max_bytes, max_rows = limits()
        upload = st.file_uploader(
            f"CSV or Excel (max {max_bytes // 1024 // 1024} MB, {max_rows:,} rows)",
            type=["csv", "txt", "tsv", "xlsx"], max_upload_size=max_bytes // 1024 // 1024)
        if PUBLIC:
            st.caption("Do not upload private or sensitive data.")
        if upload is None:
            st.info("Upload a CSV or Excel file, or pick a sample dataset.")
            st.stop()
        data, filename = upload.getvalue(), upload.name
    else:
        data, filename = SAMPLES[choice].read_bytes(), SAMPLES[choice].name
    sheet = None
    if filename.lower().endswith(".xlsx"):
        try:
            sheets = analyse(data, filename, None)["loaded"].sheets
        except LoadError as exc:
            st.error(str(exc))
            st.stop()
        sheet = st.selectbox("Sheet", sheets) if len(sheets) > 1 else None

try:
    result = analyse(data, filename, sheet)
except LoadError as exc:
    st.error(str(exc))
    st.stop()
except Exception:  # noqa: BLE001 - show a friendly message instead of a stack trace
    st.error("Sorry, this file could not be analysed. Please check it is a valid table.")
    st.stop()

cleaned, report, profiles = result["cleaned"], result["report"], result["profiles"]
dates = by_role(profiles, "date")
date_col = dates[0] if dates else None
measures = by_role(profiles, "measure")
mains = main_measures(profiles)
dims = by_role(profiles, "dimension")
key = (data, filename, sheet)
if "synthetic" in choice:
    st.warning("This is synthetic sample data (made up, not real), generated by "
               "scripts/make_sample_data.py.")

(overview, cleaning_tab, columns_tab, kpi_tab, trends_tab, anomalies_tab, forecast_tab,
 dashboard_tab, ask_tab, insights_tab) = st.tabs(
    ["Overview", "Cleaning report", "Columns", "KPIs", "Trends", "Anomalies", "Forecast",
     "Dashboard", "Ask your data", "Insights"])
digest = hashlib.sha256(data).hexdigest()[:16] + str(sheet)
provider = provider_or_none()
presets = load_presets().get(filename, []) if choice in SAMPLES else []
session_limit = env_int("QUESTIONS_PER_SESSION", DEFAULT_SESSION_LIMIT)
demo_reason = demo_reason_for(provider)

with overview:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Rows", f"{len(cleaned):,}")
    c2.metric("Columns", len(cleaned.columns))
    if date_col:
        lo, hi = cleaned[date_col].min(), cleaned[date_col].max()
        c3.metric(f"Date range ({date_col})", f"{lo:%Y-%m-%d} to {hi:%Y-%m-%d}")
    else:
        c3.metric("Date range", "No date column")
    c4.metric("Quality score", f"{report.quality_score}%",
              help="Percent of raw cells that needed no fix (see Cleaning report).")
    st.subheader("Cleaned data (first 100 rows)")
    st.dataframe(cleaned.head(100), width="stretch")

with cleaning_tab:
    st.write(f"Rows: {report.rows_before:,} before, {report.rows_after:,} after. "
             f"Columns: {report.columns_before} before, {report.columns_after} after. "
             "The original file is never changed.")
    if report.steps:
        st.dataframe(report.to_frame(), width="stretch", hide_index=True)
    else:
        st.success("No changes were needed.")

with columns_tab:
    st.dataframe(profiles_frame(profiles), width="stretch", hide_index=True)

with kpi_tab:
    if not result["kpis"]:
        st.info("No KPIs could be detected for this table.")
    cols = st.columns(3)
    for i, (metric, ok) in enumerate(result["kpis"]):
        with cols[i % 3]:
            st.metric(metric.name, fmt(metric))
            with st.expander("How is this calculated?"):
                st.write(metric.definition)
                st.write(f"**Formula:** `{metric.formula}`")
                st.write(f"**Columns:** {', '.join(metric.columns)}")
                st.code(metric.sql, language="sql")
                if ok:
                    st.success("Checked: this SQL gives the same value in DuckDB.")
                else:
                    st.warning("The SQL result did not match the pandas value.")

with trends_tab:
    trend = get_trend(*key, date_col, pick_measure("trend_measure"))
    if isinstance(trend, str):
        st.info(trend)
    else:
        ts = trend.series
        st.markdown(trend.summary)
        c1, c2, c3 = st.columns(3)
        c1.metric("Direction", f"{trend.direction.capitalize()} ({trend.strength})")
        ch = trend.change
        c2.metric(f"Latest {ts.grain} ({ch.period:%Y-%m-%d})", f"{ch.value:,.2f}",
                  None if ch.change_pct is None else f"{ch.change_pct:+.1f}% vs previous")
        c3.metric("Seasonality", "Yes" if trend.seasonality.seasonal else
                  "Not checked" if not trend.seasonality.checked else "No clear pattern")
        st.caption(trend.seasonality.message)
        for note in ts.notes:
            st.caption(note)
        st.plotly_chart(time_series_chart(ts), width="stretch", key="trend_chart")
        how_found(f"Ordinary least squares line through {ts.label} per {ts.grain} "
                  f"({len(ts.values)} periods). Seasonality: autocorrelation of the detrended "
                  "series at one cycle.",
                  "Trend counts only if p-value < 0.05. Strength from R²: >= 0.5 strong, "
                  ">= 0.2 moderate, else weak. Seasonal if autocorrelation >= 0.3.", ts.sql,
                  f"Previous {ts.grain} ({ch.previous_period:%Y-%m-%d}): "
                  f"{ch.previous_value:,.2f}.")

with anomalies_tab:
    found = get_anomalies(*key, date_col, pick_measure("anomaly_measure"), tuple(dims))
    if isinstance(found, str):
        st.info(found)
    else:
        st.plotly_chart(time_series_chart(found.series, found.findings), width="stretch",
                        key="anomaly_chart")
        if not found.findings:
            st.success(f"No anomalies found in {found.series.label} per {found.series.grain}, "
                       f"or in any segment of {', '.join(dims) or 'the data'}.")
        for f in found.findings:
            st.markdown(f"**{f.kind.capitalize()}**: {f.description}")
            how_found(f.method, f.threshold, f.sql,
                      f"Observed {f.observed:,.2f}, expected {f.expected:,.2f}, "
                      f"score {f.score:,.1f}.")

with forecast_tab:
    st.caption("Forecasts are estimates from past data, not guarantees.")
    c1, c2 = st.columns(2)
    with c1:
        fc_measure = pick_measure("forecast_measure")
    with c2:
        grain_choice = st.selectbox("Time grain", ["Automatic", "day", "week", "month"])
    fc = get_forecast(*key, date_col, fc_measure,
                      None if grain_choice == "Automatic" else grain_choice)
    (st.success if fc.ok else st.warning)(fc.message)
    if fc.mape is not None:
        c1, c2 = st.columns(2)
        c1.metric("Backtest error (MAPE), model", f"{fc.mape:.1f}%")
        c2.metric("Backtest error (MAPE), naive", f"{fc.naive_mape:.1f}%")
    if fc.series is not None:
        st.plotly_chart(forecast_chart(fc), width="stretch", key="forecast_chart")
        if fc.ok:
            st.dataframe(fc.forecast, hide_index=True)
        how_found(f"{fc.model or 'Holt-Winters exponential smoothing'} (statsmodels ETS), "
                  f"backtested on the last {fc.horizon or 'few'} {fc.series.grain}s. Naive "
                  "baseline: repeat the last value before the test period.",
                  "Shown only if the model's MAPE is lower than the naive baseline's. "
                  "Band = 95% prediction interval.", fc.series.sql)

with dashboard_tab:
    c1, c2, c3 = st.columns(3)
    with c1:
        db_measure = pick_measure("dash_measure")
    with c2:
        db_dim = st.selectbox("Dimension", [*dims, "(none)"], key="dash_dim")
    start = end = None
    with c3:
        if date_col:
            lo, hi = cleaned[date_col].min().date(), cleaned[date_col].max().date()
            picked = st.date_input("Date range", (lo, hi), min_value=lo, max_value=hi)
            if isinstance(picked, tuple) and len(picked) == 2:
                start, end = picked
            else:
                st.caption("Pick an end date; showing all dates for now.")
    try:
        dash = build_dashboard(get_store(*key), db_measure,
                               None if db_dim == "(none)" else db_dim, date_col, start, end)
    except (QueryError, SQLGuardError) as exc:
        st.error(str(exc))
        st.stop()
    cards = st.columns(len(dash.kpis))
    for card, metric in zip(cards, dash.kpis, strict=True):
        card.metric(metric.name, fmt(metric))
    label = db_measure or "rows"
    if dash.over_time is not None and not dash.over_time.empty:
        title = next(k for k in dash.sql if k.startswith("Per "))
        st.plotly_chart(line_chart(dash.over_time, "period", "value", f"{label} {title.lower()}",
                                   label), width="stretch", key="dash_line")
    c1, c2 = st.columns(2)
    if dash.by_dimension is not None and not dash.by_dimension.empty:
        c1.plotly_chart(bar_chart(dash.by_dimension, "segment", label,
                                  f"{label} by {db_dim} (top 20)"), width="stretch", key="dash_bar")
    if dash.histogram is not None and not dash.histogram.empty:
        c2.plotly_chart(distribution_chart(dash.histogram, f"Distribution of {label} per row",
                                           label), width="stretch", key="dash_hist")
    with st.expander("SQL used for this selection"):
        for metric in dash.kpis:
            st.write(f"**{metric.name}**")
            st.code(metric.sql, language="sql")
        for name, sql in dash.sql.items():
            st.write(f"**{name}**")
            st.code(sql, language="sql")

with ask_tab:
    demo = bool(demo_reason)
    if demo:
        st.info(f"Demo mode: {demo_reason}. Preset questions still work, using pre-validated "
                "SQL stored in the app." + ("" if presets else " Presets exist only for the "
                                                               "sample datasets."))
    usage_line = st.empty()  # filled after the question is handled
    examples = [p["question"] for p in presets] if demo else (
        [p["question"] for p in presets][:5] or example_questions(profiles))
    asked = None
    st.write("**Example questions**")
    for i, text in enumerate(examples):
        if st.button(text, key=f"example_{i}"):
            asked = text
    with st.form("ask_form"):
        typed = st.text_input("Your question", max_chars=MAX_QUESTION_CHARS,
                              placeholder="e.g. What is the total revenue by region?")
        if st.form_submit_button("Ask") and typed:
            asked = typed
    if asked:
        with st.spinner("Answering..."):
            st.session_state.answer = (digest, ask(
                asked, provider, demo, presets, get_store(*key),
                schema_description(cleaned, profiles), digest))
    saved = st.session_state.get("answer")
    if saved and saved[0] == digest:
        show_answer(saved[1])
    if not demo:
        usage_line.caption(f"AI questions used this session: {st.session_state.questions_used} "
                           f"of {session_limit}. Only column names, types and a few category "
                           "values are sent to the AI, plus the small result table of each "
                           "query.")

with insights_tab:
    st.caption("A short summary and recommendations built only from the verified findings in "
               "the other tabs (KPIs, trend, anomalies, forecast). Every number must come from "
               "those findings. This is analysis, not financial advice.")
    if st.button("Generate summary and recommendations", key="insights_button"):
        main = mains[0] if mains else None
        findings = collect_findings(result["kpis"], get_trend(*key, date_col, main),
                                    get_anomalies(*key, date_col, main, tuple(dims)),
                                    get_forecast(*key, date_col, main, None))
        use_ai = provider is not None and not demo_reason and daily_limit().try_use()
        with st.spinner("Writing the summary..."):
            st.session_state.insights = (digest, generate_insights(
                findings, provider if use_ai else None))
    saved = st.session_state.get("insights")
    if saved and saved[0] == digest:
        ins = saved[1]
        if ins.notice:
            st.info(ins.notice)
        st.subheader("Executive summary")
        st.markdown(plain(ins.summary))
        st.subheader("Recommendations")
        by_id = {f.id: f for f in ins.findings}
        for i, (fid, action) in enumerate(ins.recommendations, 1):
            st.markdown(f"**{i}.** {plain(action)}")
            st.caption(f"Linked finding {fid}: {plain(by_id[fid].text)}")
        if ins.grounded:
            st.success("Grounding check passed: every number is in the findings.")
        st.caption(f"Written by: {ins.source}.")
