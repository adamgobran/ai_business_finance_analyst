"""Streamlit page for Mode 2: company research (US, SEC EDGAR). Thin UI over analyst.finance."""

import hashlib

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analyst.charts import line_chart
from analyst.finance import dcf as dcfmod
from analyst.finance.compare import MAX_COMPANIES, compare, indexed_chart
from analyst.finance.edgar_client import CompanyRef, EdgarClient, EdgarError
from analyst.finance.fmt import metric_text, money
from analyst.finance.normalize import ITEMS
from analyst.finance.ratios import FinMetric, cagr_metrics, ratio_metrics, verify_metric
from analyst.finance.report import (
    FIN_ROWS,
    RATIO_ROWS,
    build_report,
    summary_table,
    to_html,
    to_markdown,
)
from analyst.finance.service import get_company, preset_questions, search_companies
from analyst.finance.store import Company, finance_store, load_snapshot
from analyst.nlq import MAX_QUESTION_CHARS, schema_description
from analyst.profiling import profile
from analyst.store import DataStore
from analyst.usage import env_int, is_public

BANNER = ("**Research only, not investment advice.** US public companies, SEC filings (EDGAR), "
          "annual data. Data dates and sources are shown.")
DEFAULT_LIVE_LIMIT = 3
MAX_LOADED = 6
TABS = ["Company overview", "Financials", "Ratios", "Compare", "Valuation (DCF)", "Report",
        "Ask about this company"]


@st.cache_resource
def edgar_client() -> EdgarClient | None:
    """The EDGAR client (None when SEC_USER_AGENT is not configured: snapshots only)."""
    return EdgarClient.from_env()


@st.cache_data(ttl=6 * 3600, max_entries=24, show_spinner="Loading company data...")
def fetch_company(cik: int, ticker: str, name: str, live: bool) -> tuple[Company | None, str]:
    """(company, error). Live from EDGAR when allowed, else (or if EDGAR is down) a snapshot."""
    try:
        return get_company(CompanyRef(cik, ticker, name), edgar_client() if live else None), ""
    except EdgarError as exc:
        return None, str(exc)


@st.cache_resource(max_entries=6)
def get_fin_store(key: tuple, _companies: list[Company]) -> DataStore:
    """DuckDB store with the wide table of all loaded companies as table `data`."""
    return finance_store(_companies)


def _live_limit() -> int:
    return env_int("LIVE_COMPANIES_PER_SESSION", DEFAULT_LIVE_LIMIT)


def _load_selected() -> None:
    """Callback of the Load button: fetch the picked company within the session limits."""
    ticker = st.session_state.fin_pick.split(":")[0]
    ref: CompanyRef = next(c for c in st.session_state.fin_results[1] if c.ticker == ticker)
    live_set: set[str] = st.session_state.fin_live
    loaded: dict[str, Company] = st.session_state.fin_loaded
    if ref.ticker not in loaded and len(loaded) >= MAX_LOADED:
        st.session_state.fin_notice = (f"You already loaded {MAX_LOADED} companies in this "
                                       "session. Reload the page to start again.")
        return
    client = edgar_client()
    over = is_public() and ref.ticker not in live_set and len(live_set) >= _live_limit()
    co, err = fetch_company(ref.cik, ref.ticker, ref.name, client is not None and not over)
    if co is None:
        st.session_state.fin_notice = err
        return
    notes = []
    if co.source == "live":
        live_set.add(co.ticker)
    elif over:
        notes.append(f"This session reached its limit of {_live_limit()} live companies, so a "
                     "saved snapshot is shown.")
    elif client is not None:
        notes.append("SEC EDGAR could not be reached, so a saved snapshot is shown.")
    else:
        notes.append("Live EDGAR access is not configured, so only saved snapshots are "
                     "available.")
    loaded[co.ticker] = co
    st.session_state.fin_active = co.ticker
    st.session_state.fin_notice = " ".join(notes)


def provenance_frame(inputs: list[dict]) -> pd.DataFrame:
    """Input facts with their provenance, as a table."""
    rows = [{"Item": i.get("label", i["item"]), "Fiscal year": i["fiscal_year"],
             "Value": ("not reported" if i.get("value") is None or pd.isna(i["value"])
                       else f"{i['value']:,.2f}"),
             "Tag used": i.get("tag", ""), "Period end": i.get("period_end", ""),
             "Filed": i.get("filed", ""), "Form": i.get("form", ""),
             "Accession": i.get("accession", ""), "Filing link": i.get("source_url", "")}
            for i in inputs]
    return pd.DataFrame(rows)


def show_provenance(inputs: list[dict]) -> None:
    """Table of input values with tag, dates, accession number and link to the filing."""
    st.dataframe(provenance_frame(inputs), hide_index=True, width="stretch", column_config={
        "Filing link": st.column_config.LinkColumn("Filing link", display_text="open filing")})


def metric_card(m: FinMetric, store: DataStore, key: str) -> None:
    """A metric with its 'How was this found?' expander (formula, inputs, SQL, check)."""
    st.metric(m.name, metric_text(m))
    with st.expander("How was this found?"):
        st.write(m.definition)
        st.write(f"**Formula:** `{m.formula}`")
        if not m.meaningful:
            st.warning(f"Not meaningful: {m.reason}")
        st.write("**Inputs and where they come from:**")
        show_provenance(m.inputs)
        st.write("**SQL that reproduces it** (runs on the table `data`):")
        st.code(m.sql, language="sql")
        if verify_metric(m, store):
            st.success("Checked: this SQL gives the same result in DuckDB as the Python code.")
        else:
            st.warning("The SQL result did not match the Python value.")


def status_strip(co: Company) -> None:
    """Fiscal year, latest filing, and whether the data is live or a saved snapshot."""
    last = co.wide.sort_values("fiscal_year").iloc[-1]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Latest fiscal year", f"FY{co.latest_year}")
    c2.metric("Fiscal year ended", f"{last['period_end']:%Y-%m-%d}")
    c3.metric("Latest filing used", co.latest_filing)
    c4.metric("Data", "Live from EDGAR" if co.source == "live" else "Saved snapshot",
              help=f"Downloaded on {co.fetched:%Y-%m-%d}")
    if co.source == "snapshot":
        st.info(f"You are looking at a **saved snapshot** from {co.fetched:%Y-%m-%d} (stored in "
                "the app), not live data from EDGAR.")
    else:
        st.caption(f"Live data downloaded from SEC EDGAR on {co.fetched:%Y-%m-%d} "
                   "(cached for up to 24 hours).")


def render(ask, show_answer, provider, demo_reason: str, session_limit: int,
           try_use_ai) -> None:
    """Draw the whole finance mode."""
    st.info(BANNER)
    ss = st.session_state
    if "fin_loaded" not in ss:
        ss.fin_loaded, ss.fin_live, ss.fin_active, ss.fin_notice = (
            {"AAPL": load_snapshot("AAPL")}, set(), "AAPL", "")
    client = edgar_client()
    with st.sidebar:
        st.header("Company")
        with st.form("fin_search"):
            query = st.text_input("Search by company name or ticker", key="fin_query",
                                  max_chars=60, placeholder="e.g. Microsoft or MSFT")
            searched = st.form_submit_button("Search")
        if searched and query.strip():
            ss.fin_results = (query.strip(), *search_companies(query, client))
        if res := ss.get("fin_results"):
            q, matches, offline = res
            if offline:
                st.caption("EDGAR search is not available, so only the saved snapshot "
                           "companies were searched.")
            if not matches:
                st.warning(f"No US SEC-registered company found for '{q}'. Try the ticker "
                           "symbol or part of the company name.")
            else:
                st.selectbox("Matches", [f"{c.ticker}: {c.name}" for c in matches],
                             key="fin_pick")
                st.button("Load company", key="fin_load", on_click=_load_selected)
        if ss.fin_notice:
            st.warning(ss.fin_notice)
        st.selectbox("Company shown", list(ss.fin_loaded), key="fin_active")
        if client is None:
            st.caption("Live EDGAR is off (no SEC_USER_AGENT): saved snapshots only.")
        elif is_public():
            st.caption(f"Live companies this session: {len(ss.fin_live)} of {_live_limit()}.")
    co: Company = ss.fin_loaded[ss.fin_active]
    companies = list(ss.fin_loaded.values())
    skey = tuple((c.ticker, c.source, str(c.fetched)) for c in companies)
    store = get_fin_store(skey, companies)
    st.subheader(f"{co.name} ({co.ticker})")
    status_strip(co)
    tabs = st.tabs(TABS)
    with tabs[0]:
        overview_tab(co, store)
    with tabs[1]:
        financials_tab(co, store)
    with tabs[2]:
        ratios_tab(co, store)
    with tabs[3]:
        compare_tab(co, companies, store)
    with tabs[4]:
        dcf_tab(co, store)
    with tabs[5]:
        report_tab(co, companies, provider, demo_reason, try_use_ai)
    with tabs[6]:
        ask_tab(co, companies, skey, store, ask, show_answer, provider, demo_reason,
                session_limit)


def overview_tab(co: Company, store: DataStore) -> None:
    """Profile, headline numbers and a revenue chart."""
    st.write(f"**Industry (SEC SIC):** {co.industry or 'not available'}  \n"
             f"**SEC CIK:** {co.cik}  \n**Source:** SEC EDGAR XBRL company facts, annual 10-K "
             f"filings  \n**Data downloaded:** {co.fetched:%Y-%m-%d} ({co.source})")
    metrics = {m.name.split(",")[0]: m for m in ratio_metrics(co, co.latest_year)}
    row = co.wide.sort_values("fiscal_year").iloc[-1]
    cols = st.columns(3)
    cols[0].metric(f"Revenue, FY{co.latest_year}", money(row["revenue"]),
                   None if pd.isna(row["revenue_growth_pct"])
                   else f"{row['revenue_growth_pct']:+.1f}% vs previous year")
    cols[1].metric(f"Net income, FY{co.latest_year}", money(row["net_income"]))
    cols[2].metric(f"Free cash flow, FY{co.latest_year}", money(row["free_cash_flow"]))
    with st.expander("How was this found? (revenue, net income, free cash flow)"):
        st.write("Values come straight from the company's annual report (10-K) via SEC XBRL "
                 "data; free cash flow = operating cash flow - capital expenditure.")
        show_provenance([_fact(co, i, co.latest_year) for i in
                         ("revenue", "net_income", "operating_cash_flow", "capital_expenditure")])
        st.code(f"SELECT revenue, net_income, free_cash_flow\nFROM data WHERE ticker = "
                f"'{co.ticker}' AND fiscal_year = {co.latest_year}", language="sql")
    st.plotly_chart(_bars(co), width="stretch", key="fin_overview_chart")
    if miss := co.missing_items():
        st.warning("Not reported in the latest filing (left empty, never estimated): "
                   + ", ".join(miss) + ".")
    st.write("**Free cash flow margin and net margin**")
    c1, c2 = st.columns(2)
    for col, name in zip((c1, c2), ("Net margin", "Free cash flow margin"), strict=True):
        with col:
            metric_card(metrics[name], store, f"ov_{name}")


def _fact(co: Company, item: str, fy: int) -> dict:
    from analyst.finance.ratios import _input

    return _input(co.long, item, fy)


def _bars(co: Company) -> go.Figure:
    w = co.wide.sort_values("fiscal_year")
    fig = go.Figure()
    for col, name, color in (("revenue", "Revenue", "#2563eb"), ("net_income", "Net income",
                                                                 "#059669")):
        fig.add_trace(go.Bar(x=w["fiscal_year"], y=w[col], name=name, marker_color=color))
    fig.update_layout(title="Revenue and net income (US dollars)", barmode="group",
                      xaxis={"dtick": 1}, margin={"l": 10, "r": 10, "t": 50, "b": 10},
                      legend={"orientation": "h", "y": -0.15})
    return fig


def financials_tab(co: Company, store: DataStore) -> None:
    """Five-year table, plus provenance for any single number."""
    st.dataframe(summary_table(co, FIN_ROWS), width="stretch")
    st.caption("US dollars as reported. 'not reported' = the filing has no such item (never "
               "estimated). Total debt and gross profit can be derived from reported parts; "
               "the provenance below says when.")
    c1, c2 = st.columns(2)
    label_to_item = {v[0]: k for k, v in ITEMS.items()}
    item = label_to_item[c1.selectbox("Check a number: item", list(label_to_item),
                                      key="fin_check_item")]
    years = sorted(co.wide["fiscal_year"], reverse=True)
    fy = c2.selectbox("Fiscal year", years, key="fin_check_year")
    with st.expander("How was this found?"):
        fact = _fact(co, item, int(fy))
        show_provenance([fact])
        if fact["status"] == "derived":
            st.info("This value is derived from reported parts: " + str(fact["tag"]))
        sql = f"SELECT {item} FROM data WHERE ticker = '{co.ticker}' AND fiscal_year = {fy}"
        st.code(sql, language="sql")
        got = store.run_sql(sql).iloc[0, 0]
        same = (pd.isna(got) and fact["value"] is None) or (
            fact["value"] is not None and got == fact["value"])
        (st.success if same else st.warning)(
            "Checked: the SQL returns the same value." if same else "The SQL value differs.")
    long = co.long[co.long["status"] == "missing"]
    if not long.empty:
        with st.expander("Items not reported (by fiscal year)"):
            st.dataframe(long.groupby("label")["fiscal_year"].apply(
                lambda s: ", ".join(f"FY{y}" for y in s)).rename("Missing in"), width="stretch")


def ratios_tab(co: Company, store: DataStore) -> None:
    """Ratios for a chosen year, CAGR cards and a ratio trend."""
    years = sorted(co.wide["fiscal_year"], reverse=True)
    fy = int(st.selectbox("Fiscal year", years, key="fin_ratio_year"))
    st.dataframe(summary_table(co, RATIO_ROWS), width="stretch")
    metrics = ratio_metrics(co, fy) + cagr_metrics(co)
    cols = st.columns(3)
    for i, m in enumerate(metrics):
        with cols[i % 3]:
            metric_card(m, store, f"ratio_{i}")
    label = st.selectbox("Trend of", [b for _, b, _ in RATIO_ROWS], key="fin_ratio_trend")
    pick = next(a for a, b, _ in RATIO_ROWS if b == label)
    w = co.wide.dropna(subset=[pick])
    if len(w) >= 2:
        st.plotly_chart(line_chart(w, "fiscal_year", pick, f"{label} by fiscal year", label),
                        width="stretch", key="fin_ratio_chart")
    else:
        st.info("Fewer than two years with a meaningful value, so no trend is drawn.")


def compare_tab(co: Company, companies: list[Company], store: DataStore) -> None:
    """Choose up to 3 loaded companies; aligned table and normalized chart."""
    if len(companies) < 2:
        st.info("Load a second company with the search box in the sidebar to compare. "
                "Companies are chosen by you; none are suggested.")
        return
    tickers = [c.ticker for c in companies]
    default = [co.ticker, next(t for t in tickers if t != co.ticker)]
    chosen = st.multiselect(f"Companies to compare (2 to {MAX_COMPANIES})", tickers,
                            default=default, key="fin_compare")
    if len(chosen) > MAX_COMPANIES or len(chosen) < 2:
        st.warning(f"Choose 2 to {MAX_COMPANIES} companies.")
        return
    comp = compare([c for c in companies if c.ticker in chosen])
    t = comp.table.copy()
    from analyst.finance.report import cell_text

    for col in t.columns:
        t[col] = [cell_text(v, "money" if lbl in ("Revenue", "Net income", "Free cash flow")
                            else "pct" if "%" in lbl else "x") for lbl, v in t[col].items()]
    st.write(f"**Latest common fiscal year: FY{comp.years[-1]}**")
    st.dataframe(t, width="stretch")
    for note in comp.notes:
        st.caption(note)
    label = st.selectbox("Chart", ["Revenue", "Net income", "Free cash flow"],
                         key="fin_compare_metric")
    metric = label.lower().replace(" ", "_")
    st.plotly_chart(indexed_chart(comp, metric, label),
                    width="stretch", key="fin_compare_chart")
    with st.expander("How was this found?"):
        st.write("Values and ratios come from each company's annual report (see the Financials "
                 "and Ratios tabs for provenance). Years are aligned by the calendar year in "
                 "which each fiscal year ends. The chart rebases each company to 100 in the "
                 f"first common year (FY{comp.years[0]}).")
        st.code(comp.sql, language="sql")
        st.dataframe(store.run_sql(comp.sql), hide_index=True, width="stretch")


def dcf_tab(co: Company, store: DataStore) -> None:
    """DCF with sliders, results, sensitivity table and refusals."""
    st.warning("Illustrative only. This is not a price target and not investment advice. The "
               "discount rate and growth rates are assumptions you choose, not computed facts.")
    method = st.radio("Starting free cash flow", ["Last fiscal year", "3-year average"],
                      horizontal=True, key=f"dcf_method_{co.ticker}")
    d = dcfmod.defaults_for(co, "last" if method == "Last fiscal year" else "3y")
    k = co.ticker
    st.caption(d.fcf_note + " " + d.growth_note)
    c1, c2, c3 = st.columns(3)
    growth = c1.slider("Growth for 5 years (% a year)", -10.0, 30.0,
                       round(100 * d.inputs.growth, 1), 0.5, key=f"dcf_g_{k}")
    terminal = c2.slider("Terminal growth (% a year)", 0.0, 6.0,
                         round(100 * d.inputs.terminal_growth, 1), 0.1, key=f"dcf_tg_{k}")
    rate = c3.slider("Discount rate (% a year, an assumption)", 3.0, 20.0,
                     round(100 * d.inputs.discount_rate, 1), 0.5, key=f"dcf_r_{k}")
    c4, c5, c6 = st.columns(3)
    start = d.inputs.start_fcf
    start_m = c4.number_input("Starting free cash flow (USD million)",
                              value=None if start is None else round(start / 1e6, 1),
                              key=f"dcf_fcf_{k}_{method}", placeholder="not reported")
    nd = d.inputs.net_debt
    net_m = c5.number_input("Net debt (USD million)", value=None if nd is None else
                            round(nd / 1e6, 1), key=f"dcf_nd_{k}", placeholder="not reported")
    sh = d.inputs.shares
    sh_m = c6.number_input("Diluted shares (million)", value=None if sh is None else
                           round(sh / 1e6, 1), key=f"dcf_sh_{k}", placeholder="not reported")
    inputs = dcfmod.DcfInputs(
        None if start_m is None else start_m * 1e6, growth / 100, terminal / 100, rate / 100,
        None if net_m is None else net_m * 1e6, None if sh_m is None else sh_m * 1e6)
    try:
        r = dcfmod.run_dcf(inputs)
    except dcfmod.DcfRefusal as exc:
        st.warning(f"**DCF not computed.** {exc}")
        _dcf_sql(co, store)
        return
    c1, c2, c3 = st.columns(3)
    c1.metric("Enterprise value", money(r.enterprise_value))
    c2.metric("Equity value", money(r.equity_value))
    c3.metric("Value per share (illustrative)", f"${r.value_per_share:,.2f}")
    st.write("**Assumptions used**")
    st.dataframe(pd.DataFrame({"Assumption": [
        "Starting free cash flow", "Growth, years 1-5", "Terminal growth",
        "Discount rate (assumption)", "Net debt", "Diluted shares"], "Value": [
        money(inputs.start_fcf), f"{growth:.1f}%", f"{terminal:.1f}%", f"{rate:.1f}%",
        money(inputs.net_debt), f"{inputs.shares:,.0f}"]}), hide_index=True)
    st.write("**Sensitivity: value per share (USD), discount rate vs terminal growth**")
    sens = r.sensitivity.copy()
    sens.index = [f"{x:.1%}" for x in sens.index]
    sens.columns = [f"{x:.1%}" for x in sens.columns]
    st.dataframe(sens.map(lambda v: "n/m" if pd.isna(v) else f"{v:,.2f}"), width="stretch")
    st.caption("n/m = not meaningful (terminal growth is not below the discount rate). "
               + r.disclaimer)
    with st.expander("How was this found?"):
        st.write("Free cash flow is projected for 5 years at the growth rate, a terminal value "
                 "is added (FCF year 5 x (1 + terminal growth) / (discount rate - terminal "
                 "growth)), everything is discounted at the discount rate, net debt is "
                 "subtracted and the result is divided by diluted shares.")
        st.dataframe(r.projection.round(4), hide_index=True, width="stretch")
        st.write(f"Present value of 5 years of cash flow {money(r.pv_fcf)}; terminal value "
                 f"{money(r.terminal_value)}, discounted {money(r.pv_terminal)}.")
        _dcf_sql(co, store)


def _dcf_sql(co: Company, store: DataStore) -> None:
    sql = dcfmod.dcf_sql(co)
    st.write("**Data-based inputs (SQL):**")
    st.code(sql, language="sql")
    st.dataframe(store.run_sql(sql), hide_index=True)


def report_tab(co: Company, companies: list[Company], provider, demo_reason: str,
               try_use_ai) -> None:
    """Build the report, show it and offer Markdown and HTML downloads."""
    st.caption("A structured report from the verified data. The AI (if available) only writes "
               "the short summary, and every number in it is checked against the findings.")
    if st.button("Build report", key="fin_report_button"):
        peers = None
        chosen = st.session_state.get("fin_compare") or []
        if co.ticker in chosen and 2 <= len(chosen) <= MAX_COMPANIES:
            peers = compare([c for c in companies if c.ticker in chosen])
        d = dcfmod.defaults_for(co)
        try:
            dcf = dcfmod.run_dcf(d.inputs)
        except dcfmod.DcfRefusal as exc:
            dcf = str(exc)
        use_ai = provider is not None and not demo_reason and try_use_ai()
        with st.spinner("Building the report..."):
            st.session_state.fin_report = (co.ticker, build_report(
                co, peers, dcf, provider if use_ai else None))
    saved = st.session_state.get("fin_report")
    if not saved or saved[0] != co.ticker:
        st.info("Press 'Build report'. The DCF section uses default assumptions, and the peer "
                "section uses the companies chosen in the Compare tab.")
        return
    rep = saved[1]
    if rep.notice:
        st.info(rep.notice)
    md = to_markdown(rep)
    c1, c2 = st.columns(2)
    c1.download_button("Download Markdown", md, f"{co.ticker}_research_report.md",
                       "text/markdown", key="fin_dl_md")
    c2.download_button("Download HTML", to_html(rep), f"{co.ticker}_research_report.html",
                       "text/html", key="fin_dl_html")
    st.markdown(md.replace("$", r"\$"))


def ask_tab(co: Company, companies: list[Company], skey: tuple, store: DataStore, ask,
            show_answer, provider, demo_reason: str, session_limit: int) -> None:
    """Natural-language questions on the wide table with the existing validated pipeline."""
    demo = bool(demo_reason)
    presets = preset_questions(co.ticker)
    if demo:
        st.info(f"Demo mode: {demo_reason}. Preset questions still work, using pre-validated "
                "SQL stored in the app.")
    st.caption("Questions run on the table `data`: one row per company and fiscal year. "
               "Python and SQL compute the numbers; the AI never does.")
    wide = store.run_sql("SELECT * FROM data")
    digest = hashlib.sha256(repr(skey).encode()).hexdigest()[:16]
    asked = None
    st.write("**Example questions**")
    for i, p in enumerate(presets):
        if st.button(p["question"], key=f"fin_example_{i}"):
            asked = p["question"]
    with st.form("fin_ask_form"):
        typed = st.text_input("Your question", max_chars=MAX_QUESTION_CHARS,
                              placeholder=f"e.g. What was {co.ticker}'s operating margin in "
                                          "the latest year?")
        if st.form_submit_button("Ask") and typed:
            asked = typed
    if asked:
        with st.spinner("Answering..."):
            schema = schema_description(wide, profile(wide))
            st.session_state.fin_answer = (digest, ask(asked, provider, demo, presets, store,
                                                       schema, digest))
    saved = st.session_state.get("fin_answer")
    if saved and saved[0] == digest:
        show_answer(saved[1])
    if not demo:
        st.caption(f"AI questions used this session: {st.session_state.questions_used} of "
                   f"{session_limit}.")
