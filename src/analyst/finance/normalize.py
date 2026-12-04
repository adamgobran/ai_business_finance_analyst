"""Map raw XBRL company facts to a standard set of annual line items, with provenance.

Rules (also documented in docs/finance_methods.md):
- Only annual reports (form 10-K or 10-K/A). Flow items (income and cash flow) must cover a full
  fiscal year (350-380 days, which includes 52/53-week years). Balance sheet items must be dated
  on a fiscal year end found in the flow data.
- The same period appears in several filings (restatements, comparative columns): the value from
  the most recently filed report wins.
- A company often uses different tags for the same item. TAGS lists them in order of
  preference; each fiscal year uses the first tag that has a value for that year.
- Fiscal year = the calendar year in which the fiscal year ends (a year ending 1-7 January is
  counted in the previous year, because that is a 52/53-week December year). The exact period
  end date is always kept.
- Nothing is estimated. A missing item stays missing. Only two items may be derived from
  reported values, and they are labelled `derived`: gross profit (revenue - cost of revenue) and
  total debt (long-term debt + short-term debt parts).
"""

import re
from datetime import date

import pandas as pd

ANNUAL_FORMS = {"10-K", "10-K/A", "10-K405", "10-KT"}
MIN_DAYS, MAX_DAYS = 350, 380
MAX_YEARS = 10

# item -> (label, kind, unit, us-gaap tags in order of preference)
ITEMS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    # Revenue: `Revenues` (the company's headline total) first, then the narrower contract-revenue
    # tags. Each fiscal year uses the first tag with a value.
    "revenue": ("Revenue", "flow", "USD", (
        "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
        "SalesRevenueGoodsNet", "SalesRevenueServicesNet")),
    "cost_of_revenue": ("Cost of revenue", "flow", "USD", (
        "CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold", "CostOfServices")),
    "gross_profit": ("Gross profit", "flow", "USD", ("GrossProfit",)),
    "operating_income": ("Operating income", "flow", "USD", ("OperatingIncomeLoss",)),
    "net_income": ("Net income", "flow", "USD", ("NetIncomeLoss", "ProfitLoss")),
    "eps_diluted": ("Diluted EPS", "flow", "USD/shares", ("EarningsPerShareDiluted",)),
    "depreciation_amortization": ("Depreciation and amortization", "flow", "USD", (
        "DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
        "DepreciationAmortizationAndAccretionNet", "Depreciation")),
    "operating_cash_flow": ("Operating cash flow", "flow", "USD", (
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations")),
    "capital_expenditure": ("Capital expenditure", "flow", "USD", (
        "PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements")),
    "interest_expense": ("Interest expense", "flow", "USD", (
        "InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt",
        "InterestAndDebtExpense")),
    "diluted_shares": ("Diluted shares outstanding", "flow", "shares", (
        "WeightedAverageNumberOfDilutedSharesOutstanding",)),
    "total_assets": ("Total assets", "instant", "USD", ("Assets",)),
    "total_liabilities": ("Total liabilities", "instant", "USD", ("Liabilities",)),
    "shareholders_equity": ("Shareholders' equity", "instant", "USD", (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")),
    "cash_and_equivalents": ("Cash and equivalents", "instant", "USD", (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents")),
    "current_assets": ("Current assets", "instant", "USD", ("AssetsCurrent",)),
    "current_liabilities": ("Current liabilities", "instant", "USD", ("LiabilitiesCurrent",)),
    "total_debt": ("Total debt", "instant", "USD", ()),  # built from the DEBT_* tags below
}
ITEM_KEYS = list(ITEMS)

# Total debt: an explicit combined total, else long-term part + short-term part, else the
# long-term debt total (which includes its current part).
DEBT_COMBINED = ("DebtLongtermAndShorttermCombinedAmount",)
DEBT_LONG = ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations",
             "LongTermNotesPayable")
DEBT_SHORT_TOTAL = ("DebtCurrent",)
DEBT_SHORT_PARTS = ("LongTermDebtCurrent", "ShortTermBorrowings", "CommercialPaper")
DEBT_LONG_TOTAL = ("LongTermDebt",)
DEBT_TAGS = (DEBT_COMBINED + DEBT_LONG + DEBT_SHORT_TOTAL + DEBT_SHORT_PARTS + DEBT_LONG_TOTAL)

COLUMNS = ["item", "label", "fiscal_year", "period_end", "value", "unit", "status", "tag",
           "form", "filed", "accession", "source_url"]


def fiscal_year_of(end: date) -> int:
    """Fiscal year label for a period end date (see module docstring)."""
    return end.year - 1 if end.month == 1 and end.day <= 7 else end.year


def source_url(cik: int, accession: str) -> str:
    """Link to the filing's index page on sec.gov."""
    return (f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"
            f"{accession}-index.htm")


def annual_entries(entries: list[dict], kind: str) -> dict[str, dict]:
    """Annual 10-K facts keyed by period end; the most recently filed entry wins."""
    out: dict[str, dict] = {}
    for e in entries:
        end, val = e.get("end"), e.get("val")
        if e.get("form") not in ANNUAL_FORMS or not end or not isinstance(val, int | float):
            continue
        if kind == "flow":
            if not e.get("start"):
                continue
            days = (date.fromisoformat(end) - date.fromisoformat(e["start"])).days
            if not MIN_DAYS <= days <= MAX_DAYS:
                continue
        elif e.get("start"):
            continue
        cur = out.get(end)
        if cur is None or (e.get("filed", ""), e.get("accn", "")) > (cur.get("filed", ""),
                                                                      cur.get("accn", "")):
            out[end] = e
    return out


def normalize_facts(raw: dict, cik: int | None = None) -> pd.DataFrame:
    """Raw companyfacts JSON -> long table (one row per item and fiscal year, with provenance)."""
    cik = cik or int(raw["cik"])
    gaap = raw.get("facts", {}).get("us-gaap", {})

    def tag_entries(tag: str, kind: str, unit: str) -> dict[str, dict]:
        return annual_entries(gaap.get(tag, {}).get("units", {}).get(unit, []), kind)

    flows = {k: {t: tag_entries(t, "flow", u) for t in tags}
             for k, (_, kind, u, tags) in ITEMS.items() if kind == "flow"}
    ends = {end for per_tag in flows.values() for d in per_tag.values() for end in d}
    fy_end: dict[int, str] = {}
    for end in sorted(ends):  # later end dates win if two map to the same fiscal year
        fy_end[fiscal_year_of(date.fromisoformat(end))] = end
    years = sorted(fy_end)[-MAX_YEARS:]
    found: dict[tuple[str, int], dict] = {}  # (item, fy) -> row
    for key, (label, kind, unit, tags) in ITEMS.items():
        per_tag = flows[key] if kind == "flow" else {t: tag_entries(t, "instant", unit)
                                                      for t in tags}
        for fy in years:
            end = fy_end[fy]
            for tag in tags:
                if end in per_tag[tag]:
                    found[(key, fy)] = _row(key, label, unit, fy, end, per_tag[tag][end], tag,
                                            "reported", cik)
                    break
    debt = {t: tag_entries(t, "instant", "USD") for t in DEBT_TAGS}
    for fy in years:
        if row := _debt_row(debt, fy, fy_end[fy], cik):
            found[("total_debt", fy)] = row
        gp, rev, cost = (found.get((k, fy)) for k in ("gross_profit", "revenue",
                                                       "cost_of_revenue"))
        if gp is None and rev and cost:
            latest = max(rev, cost, key=lambda r: r["filed"])
            found[("gross_profit", fy)] = {**latest, "item": "gross_profit",
                                           "label": ITEMS["gross_profit"][0],
                                           "value": rev["value"] - cost["value"],
                                           "status": "derived",
                                           "tag": "derived: revenue - cost of revenue "
                                                  f"({rev['tag']} - {cost['tag']})"}
    rows = []
    for key, (label, _, unit, _) in ITEMS.items():
        for fy in years:
            rows.append(found.get((key, fy)) or {
                "item": key, "label": label, "fiscal_year": fy, "period_end": fy_end[fy],
                "value": None, "unit": unit, "status": "missing", "tag": "", "form": "",
                "filed": "", "accession": "", "source_url": ""})
    df = pd.DataFrame(rows, columns=COLUMNS)
    return df.sort_values(["item", "fiscal_year"]).reset_index(drop=True)


def _row(item: str, label: str, unit: str, fy: int, end: str, e: dict, tag: str, status: str,
         cik: int) -> dict:
    accn = e.get("accn", "")
    return {"item": item, "label": label, "fiscal_year": fy, "period_end": end,
            "value": float(e["val"]), "unit": unit, "status": status, "tag": tag,
            "form": e.get("form", ""), "filed": e.get("filed", ""), "accession": accn,
            "source_url": source_url(cik, accn) if accn else ""}


def _debt_row(debt: dict[str, dict], fy: int, end: str, cik: int) -> dict | None:
    """Total debt at a fiscal year end, from the first rule that applies, or None."""
    def first(tags: tuple[str, ...]) -> tuple[str, dict] | None:
        return next(((t, debt[t][end]) for t in tags if end in debt[t]), None)

    label = ITEMS["total_debt"][0]
    if combined := first(DEBT_COMBINED):
        return _row("total_debt", label, "USD", fy, end, combined[1], combined[0], "reported", cik)
    parts: list[tuple[str, dict]] = []
    if long := first(DEBT_LONG):
        parts.append(long)
        if short := first(DEBT_SHORT_TOTAL):
            parts.append(short)
        else:
            parts += [(t, debt[t][end]) for t in DEBT_SHORT_PARTS if end in debt[t]]
    elif total := first(DEBT_LONG_TOTAL):
        parts.append(total)
    if not parts:
        return None
    latest = max((p[1] for p in parts), key=lambda e: (e.get("filed", ""), e.get("accn", "")))
    row = _row("total_debt", label, "USD", fy, end, {**latest, "val": sum(
        p[1]["val"] for p in parts)}, " + ".join(p[0] for p in parts),
        "reported" if len(parts) == 1 else "derived", cik)
    if len(parts) > 1:
        row["tag"] = "derived: " + row["tag"]
    return row


def to_wide(long: pd.DataFrame) -> pd.DataFrame:
    """One row per fiscal year, one column per item (missing = NaN)."""
    wide = long.pivot(index="fiscal_year", columns="item", values="value")
    wide = wide.reindex(columns=ITEM_KEYS).astype(float)
    ends = long.groupby("fiscal_year")["period_end"].first()
    filed = long[long["filed"] != ""].groupby("fiscal_year")["filed"].max()
    wide.insert(0, "period_end", pd.to_datetime(ends))
    wide.insert(1, "latest_filing_date", pd.to_datetime(filed))
    return wide.reset_index()


def safe_name(text: str) -> str:
    """Letters, digits and underscores only (for column names and file names)."""
    return re.sub(r"\W+", "_", text).strip("_")
