"""Company data in DuckDB: a long table with provenance and a wide annual table.

The wide table (one row per company and fiscal year, one column per line item and ratio) is
registered as table `data`, exactly like uploaded data, so the validated natural-language-to-SQL
pipeline works on it unchanged. The long table is `facts_long` in a separate connection.
"""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from analyst.finance.normalize import COLUMNS, ITEMS, to_wide
from analyst.finance.ratios import add_ratios
from analyst.store import DataStore

SNAPSHOT_DIR = Path(__file__).resolve().parents[3] / "data" / "sample" / "edgar"
SOURCE_NAME = "SEC EDGAR (XBRL company facts)"
DATE_COLUMNS = ["period_end", "latest_filing_date"]


@dataclass
class Company:
    """One company's normalized annual data, with where and when it came from."""

    ticker: str
    name: str
    cik: int
    industry: str
    fiscal_year_end: str  # MMDD as reported by the SEC, e.g. "0925"
    long: pd.DataFrame
    source: str  # "live" or "snapshot"
    fetched: date
    wide: pd.DataFrame

    @property
    def latest_year(self) -> int:
        """Most recent fiscal year with data."""
        return int(self.wide["fiscal_year"].max())

    @property
    def latest_filing(self) -> str:
        """Date of the most recent filing used (YYYY-MM-DD)."""
        return f"{self.wide['latest_filing_date'].max():%Y-%m-%d}"

    def missing_items(self, fy: int | None = None) -> list[str]:
        """Labels of items not reported in the given year (default: the latest)."""
        fy = fy or self.latest_year
        m = self.long[(self.long["fiscal_year"] == fy) & (self.long["status"] == "missing")]
        return [ITEMS[i][0] for i in m["item"]]


def make_company(ticker: str, name: str, cik: int, industry: str, fye: str, long: pd.DataFrame,
                 source: str, fetched: date) -> Company:
    """Build a Company: wide table with ratios from the long table."""
    wide = add_ratios(to_wide(long))
    wide.insert(0, "company", name)
    wide.insert(0, "ticker", ticker)
    return Company(ticker, name, cik, industry, fye, long, source, fetched, wide)


def combined_wide(companies: list[Company]) -> pd.DataFrame:
    """The wide tables of several companies in one table."""
    return pd.concat([c.wide for c in companies], ignore_index=True)


def finance_store(companies: list[Company]) -> DataStore:
    """DuckDB store with the wide table registered as `data` (works with the NLQ pipeline)."""
    return DataStore(combined_wide(companies))


def long_connection(companies: list[Company]) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB connection with the long provenance table as `facts_long`."""
    frames = [c.long.assign(ticker=c.ticker) for c in companies]
    df = pd.concat(frames, ignore_index=True)
    con = duckdb.connect(":memory:")
    con.register("_long", df)
    con.execute("CREATE TABLE facts_long AS SELECT * FROM _long")
    con.unregister("_long")
    return con


def save_snapshot(co: Company, directory: Path = SNAPSHOT_DIR) -> Path:
    """Write the normalized data of a company (not the raw 4 MB feed) with its fetch date."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{co.ticker}.json"
    rows = json.loads(co.long.to_json(orient="records"))
    path.write_text(json.dumps({
        "ticker": co.ticker, "name": co.name, "cik": co.cik, "industry": co.industry,
        "fiscal_year_end": co.fiscal_year_end, "fetched": co.fetched.isoformat(),
        "source": SOURCE_NAME, "rows": rows}, indent=1), encoding="utf-8")
    return path


def load_snapshot(ticker: str, directory: Path = SNAPSHOT_DIR) -> Company | None:
    """A saved snapshot, or None if there is none for this ticker."""
    path = directory / f"{ticker.upper()}.json"
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    long = pd.DataFrame(d["rows"], columns=COLUMNS)
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    long[["tag", "form", "filed", "accession", "source_url"]] = long[
        ["tag", "form", "filed", "accession", "source_url"]].fillna("")
    return make_company(d["ticker"], d["name"], d["cik"], d["industry"], d["fiscal_year_end"],
                        long, "snapshot", date.fromisoformat(d["fetched"]))


def snapshot_list(directory: Path = SNAPSHOT_DIR) -> list[dict]:
    """Rows ({cik_str, ticker, title}) for the saved snapshots, for offline search."""
    out = []
    for p in sorted(directory.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out.append({"cik_str": d["cik"], "ticker": d["ticker"], "title": d["name"]})
    return out
