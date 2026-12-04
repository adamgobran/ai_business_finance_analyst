"""Find and load companies: live from EDGAR when possible, saved snapshots as the fallback."""

from analyst.finance.edgar_client import (
    CompanyNotFound,
    CompanyRef,
    EdgarClient,
    EdgarUnavailable,
    match_companies,
)
from analyst.finance.normalize import normalize_facts
from analyst.finance.store import Company, load_snapshot, make_company, snapshot_list


def search_companies(query: str, client: EdgarClient | None) -> tuple[list[CompanyRef], bool]:
    """(matches, offline). Offline means the saved snapshot companies were searched instead of
    all of EDGAR, because EDGAR is unreachable or not configured."""
    if client is not None:
        try:
            return client.search(query), False
        except EdgarUnavailable:
            pass
    return match_companies(snapshot_list(), query), True


def fetch_live(ref: CompanyRef, client: EdgarClient) -> Company:
    """Download, normalize and wrap one company. Raises EdgarUnavailable or CompanyNotFound."""
    raw, fetched = client.company_facts(ref.cik)
    long = normalize_facts(raw, ref.cik)
    if long["value"].notna().sum() == 0:
        raise CompanyNotFound(f"{ref.name} has no annual (10-K) XBRL data on EDGAR. This tool "
                              "covers US companies that file 10-K reports.")
    try:
        sub, _ = client.submissions(ref.cik)
    except (EdgarUnavailable, CompanyNotFound):
        sub = {}
    return make_company(ref.ticker, raw.get("entityName") or ref.name, ref.cik,
                        sub.get("sicDescription") or "", sub.get("fiscalYearEnd") or "", long,
                        "live", fetched)


def get_company(ref: CompanyRef, client: EdgarClient | None) -> Company:
    """Live data when available; otherwise the saved snapshot (marked source='snapshot')."""
    error: Exception | None = None
    if client is not None:
        try:
            return fetch_live(ref, client)
        except EdgarUnavailable as exc:
            error = exc
    snap = load_snapshot(ref.ticker)
    if snap is not None:
        return snap
    raise error or EdgarUnavailable(
        f"Live EDGAR access is off and there is no saved snapshot for {ref.ticker}.")


def preset_questions(ticker: str) -> list[dict[str, str]]:
    """Pre-validated questions (with SQL) about one company, used in demo mode."""
    where = f"WHERE ticker = '{ticker}'"
    qs = [("What was revenue in each fiscal year?",
           f"SELECT fiscal_year, revenue FROM data {where} ORDER BY fiscal_year"),
          ("What was net income in each fiscal year?",
           f"SELECT fiscal_year, net_income FROM data {where} ORDER BY fiscal_year"),
          ("How did the net margin change over the years?",
           f"SELECT fiscal_year, net_margin_pct FROM data {where} ORDER BY fiscal_year"),
          ("What was free cash flow in each fiscal year?",
           f"SELECT fiscal_year, free_cash_flow FROM data {where} ORDER BY fiscal_year"),
          ("In which fiscal year was revenue growth the highest?",
           f"SELECT fiscal_year, revenue_growth_pct FROM data {where} "
           "ORDER BY revenue_growth_pct DESC LIMIT 1"),
          ("What was debt to equity in the latest fiscal year?",
           f"SELECT fiscal_year, debt_to_equity FROM data {where} "
           "ORDER BY fiscal_year DESC LIMIT 1")]
    return [{"question": q, "sql": s} for q, s in qs]
