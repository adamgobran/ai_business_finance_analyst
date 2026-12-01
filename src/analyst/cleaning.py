"""Clean a raw table with simple, documented rules. Every change is reported.

Rules, in order:
1. Column names become snake_case (unique).
2. Text cells: trim and collapse whitespace; blank text becomes missing.
3. Fully empty rows and columns are dropped.
4. Text columns that are >= 95% numbers after removing currency symbols ($ EUR GBP JPY),
   thousands separators (comma) and spaces become numeric. Values with a leading zero
   (codes such as zip codes) and *_id columns are left as text.
5. Text columns that are >= 95% dates become dates. The most common format is tried first;
   ambiguous dd/mm vs mm/dd is decided by whichever parses more values (day-first on a tie).
6. Casing variants of the same text ("north", "NORTH") are merged into the most frequent spelling.
7. Exact duplicate rows are removed (keeping the first).
8. Missing values: category-like text columns (<= 50 distinct values) get "Unknown".
   Numbers and dates stay missing (excluded from sums and averages) and are reported.
Values that could not be converted in steps 4 and 5 become missing and are reported.
"""

import re
from dataclasses import dataclass, field

import pandas as pd

NUMBER_JUNK = re.compile(r"[\s$€£¥,]")
DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%m/%d/%Y",
                "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y"]
THRESHOLD = 0.95
MAX_CATEGORIES = 50
UNKNOWN = "Unknown"


@dataclass
class CleaningStep:
    """One change applied to the data."""

    action: str
    column: str | None
    count: int
    detail: str
    issue: bool = True  # counts against the quality score


@dataclass
class CleaningReport:
    """Every change made, plus a simple quality score."""

    rows_before: int
    columns_before: int
    rows_after: int = 0
    columns_after: int = 0
    steps: list[CleaningStep] = field(default_factory=list)

    def add(self, action: str, column: str | None, count: int, detail: str,
            issue: bool = True) -> None:
        """Record a step if it changed anything."""
        if count:
            self.steps.append(CleaningStep(action, column, int(count), detail, issue))

    @property
    def quality_score(self) -> float:
        """Percent of raw cells that needed no fix (duplicate rows count all their cells)."""
        total = self.rows_before * self.columns_before
        if not total:
            return 0.0
        bad = sum(s.count * (self.columns_before if s.action == "Removed duplicate rows" else 1)
                  for s in self.steps if s.issue)
        return round(max(0.0, 100 * (1 - bad / total)), 1)

    def to_frame(self) -> pd.DataFrame:
        """Steps as a table for display."""
        return pd.DataFrame([{"action": s.action, "column": s.column, "count": s.count,
                              "detail": s.detail} for s in self.steps])


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, CleaningReport]:
    """Return (cleaned copy, report). The input DataFrame is never modified."""
    df = raw.copy(deep=True)
    report = CleaningReport(rows_before=len(df), columns_before=len(df.columns))
    df = _rename_columns(df, report)
    _trim_text(df, report)
    df = _drop_empty(df, report)
    for col in _text_columns(df):
        if not _to_numbers(df, col, report):
            _to_dates(df, col, report)
    for col in _text_columns(df):
        _merge_casing(df, col, report)
    dupes = int(df.duplicated().sum())
    df = df.drop_duplicates(ignore_index=True)
    report.add("Removed duplicate rows", None, dupes, "Exact copies of an earlier row")
    _handle_missing(df, report)
    report.rows_after, report.columns_after = df.shape
    return df, report


def snake_case(name: object) -> str:
    """'Order Date' / 'OrderDate' -> 'order_date'."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name).strip())
    return re.sub(r"[^0-9a-zA-Z]+", "_", s).strip("_").lower()


def _rename_columns(df: pd.DataFrame, report: CleaningReport) -> pd.DataFrame:
    new: list[str] = []
    for i, col in enumerate(df.columns):
        base = snake_case(col) or f"column_{i + 1}"
        name, k = base, 2
        while name in new:
            name, k = f"{base}_{k}", k + 1
        new.append(name)
        if name != str(col):
            report.add("Renamed column", name, 1, f"'{col}' -> '{name}'", issue=False)
    df.columns = new
    return df


def _text_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns
            if df[c].dtype == object or pd.api.types.is_string_dtype(df[c].dtype)]


def _trim_text(df: pd.DataFrame, report: CleaningReport) -> None:
    for col in _text_columns(df):
        before = df[col]
        after = before.map(lambda v: " ".join(v.split()) if isinstance(v, str) else v)
        changed = int((before.notna() & (before != after)).sum())
        blank = int((after == "").sum())
        df[col] = after.mask(after == "")
        report.add("Trimmed whitespace", col, changed - blank, "Removed extra spaces")
        report.add("Blank text to missing", col, blank, "Empty text treated as missing",
                   issue=False)


def _drop_empty(df: pd.DataFrame, report: CleaningReport) -> pd.DataFrame:
    empty_cols = [c for c in df.columns if df[c].isna().all()]
    for c in empty_cols:
        report.add("Dropped empty column", c, 1, "Column had no values", issue=False)
    df = df.drop(columns=empty_cols)
    empty_rows = int(df.isna().all(axis=1).sum())
    report.add("Dropped empty rows", None, empty_rows, "Rows with no values at all", issue=False)
    return df.dropna(how="all").reset_index(drop=True)


def _to_numbers(df: pd.DataFrame, col: str, report: CleaningReport) -> bool:
    vals = df[col].dropna().astype(str)
    if vals.empty or col.endswith("_id") or col == "id" or vals.str.match(r"^0\d").any():
        return False
    stripped = vals.str.replace(NUMBER_JUNK, "", regex=True)
    nums = pd.to_numeric(stripped, errors="coerce")
    if nums.notna().mean() < THRESHOLD:
        return False
    df[col] = pd.to_numeric(df[col].astype(str).str.replace(NUMBER_JUNK, "", regex=True),
                            errors="coerce").where(df[col].notna())
    report.add("Converted text to numbers", col, int((stripped != vals).sum()),
               "Removed currency symbols / thousands separators")
    report.add("Unreadable numbers to missing", col, int(nums.isna().sum()),
               "Values that are not numbers")
    return True


def _to_dates(df: pd.DataFrame, col: str, report: CleaningReport) -> bool:
    vals = df[col].dropna().astype(str)
    sample = vals.head(500)
    hits = {f: int(pd.to_datetime(sample, format=f, errors="coerce").notna().sum())
            for f in DATE_FORMATS}
    if not vals.size or max(hits.values()) < 0.5 * len(sample):
        return False
    order = sorted((f for f in DATE_FORMATS if hits[f]), key=lambda f: -hits[f])
    if "%d/%m/%Y" in order and "%m/%d/%Y" in order:  # decide on all values, not the sample
        full = {f: pd.to_datetime(vals, format=f, errors="coerce").notna().sum()
                for f in ("%d/%m/%Y", "%m/%d/%Y")}
        if full["%m/%d/%Y"] > full["%d/%m/%Y"]:
            order.remove("%d/%m/%Y")
        else:
            order.remove("%m/%d/%Y")
    out = pd.Series(pd.NaT, index=vals.index, dtype="datetime64[ns]")
    used: dict[str, int] = {}
    for f in order:
        todo = out.isna()
        parsed = pd.to_datetime(vals[todo], format=f, errors="coerce")
        out[todo] = parsed
        used[f] = int(parsed.notna().sum())
    if out.notna().mean() < THRESHOLD:
        return False
    df[col] = out.reindex(df.index)
    formats = ", ".join(f"{f}: {n}" for f, n in used.items() if n)
    report.add("Parsed dates", col, len(vals), f"Formats found: {formats}", issue=False)
    report.add("Inconsistent date formats", col, sum(used.values()) - max(used.values()),
               "Dates not in the most common format (parsed correctly)")
    report.add("Unreadable dates to missing", col, int(out.isna().sum()), "Values not dates")
    return True


def _merge_casing(df: pd.DataFrame, col: str, report: CleaningReport) -> None:
    counts = df[col][df[col].map(lambda v: isinstance(v, str))].value_counts()
    canon: dict[str, str] = {}
    # most frequent first; on a tie prefer mixed case ("North" over "north"/"NORTH")
    for spelling in sorted(counts.index, key=lambda s: (-counts[s], s.islower() or s.isupper(), s)):
        canon.setdefault(spelling.lower(), spelling)
    mapping = {s: canon[s.lower()] for s in counts.index if canon[s.lower()] != s}
    if mapping:
        changed = int(df[col].isin(list(mapping)).sum())
        df[col] = df[col].map(lambda v: mapping.get(v, v))
        report.add("Normalised text casing", col, changed,
                   f"Merged {len(mapping)} spelling variant(s) into the most common form")


def _handle_missing(df: pd.DataFrame, report: CleaningReport) -> None:
    for col in df.columns:
        missing = int(df[col].isna().sum())
        if not missing:
            continue
        is_text = col in _text_columns(df)
        distinct = df[col].nunique()
        if is_text and distinct <= MAX_CATEGORIES and distinct <= 0.5 * df[col].notna().sum():
            df[col] = df[col].fillna(UNKNOWN)
            report.add("Filled missing values", col, missing, f"Set to '{UNKNOWN}'")
        else:
            report.add("Left missing values", col, missing,
                       "Kept as missing; excluded from sums, averages and counts")
