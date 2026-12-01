"""Load CSV or Excel files with limits suitable for a free public demo."""

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from analyst.usage import is_public

MAX_BYTES = 20 * 1024 * 1024
MAX_ROWS = 200_000
PUBLIC_MAX_BYTES = 5 * 1024 * 1024  # DEMO_PUBLIC mode
PUBLIC_MAX_ROWS = 50_000
CSV_EXT = {".csv", ".txt", ".tsv"}
EXCEL_EXT = {".xlsx", ".xlsm"}
ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")  # latin-1 never fails, so it is the last resort


class LoadError(ValueError):
    """A file could not be loaded; the message is safe to show to users."""


@dataclass
class LoadResult:
    """A loaded table plus how it was read."""

    df: pd.DataFrame
    filename: str
    sheets: list[str] = field(default_factory=list)
    sheet: str | None = None
    encoding: str | None = None
    delimiter: str | None = None


def limits() -> tuple[int, int]:
    """(max bytes, max rows): stricter when DEMO_PUBLIC is on."""
    return (PUBLIC_MAX_BYTES, PUBLIC_MAX_ROWS) if is_public() else (MAX_BYTES, MAX_ROWS)


def load_path(path: str | Path, sheet: str | None = None) -> LoadResult:
    """Load a file from disk."""
    path = Path(path)
    return load_bytes(path.read_bytes(), path.name, sheet)


def load_bytes(data: bytes, filename: str, sheet: str | None = None) -> LoadResult:
    """Load CSV or Excel content. Raises LoadError with a friendly message."""
    max_bytes, max_rows = limits()
    if len(data) > max_bytes:
        raise LoadError(f"File is {len(data) / 1e6:.1f} MB. "
                        f"The limit is {max_bytes / 1024 / 1024:g} MB.")
    if not data.strip():
        raise LoadError("The file is empty.")
    ext = Path(filename).suffix.lower()
    if ext in CSV_EXT:
        result = _load_csv(data, filename)
    elif ext in EXCEL_EXT:
        result = _load_excel(data, filename, sheet)
    else:
        raise LoadError(f"Unsupported file type '{ext}'. Please upload a CSV or .xlsx file.")
    if len(result.df) > max_rows:
        raise LoadError(f"The file has more than {max_rows:,} rows, the limit for this demo.")
    if result.df.empty or len(result.df.columns) == 0:
        raise LoadError("No data rows were found in the file.")
    return result


def _decode(data: bytes) -> tuple[str, str]:
    """Return (text, encoding) using the first encoding that works."""
    for enc in ENCODINGS:
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise LoadError("Could not detect the file's text encoding.")  # pragma: no cover


def _sniff_delimiter(text: str) -> str:
    """Pick the delimiter that splits the header into the most fields, consistently.

    Each candidate is scored by (share of lines with the header's field count, field count),
    so decimal commas such as `1,5` in a semicolon file are not taken as delimiters.
    """
    lines = [line for line in text.splitlines()[:50] if line.strip()]
    best, best_score = ",", (0.0, 0)
    for d in ",;\t|":
        counts = [len(next(csv.reader([line], delimiter=d))) for line in lines]
        if not counts or counts[0] < 2:
            continue
        score = (sum(c == counts[0] for c in counts) / len(counts), counts[0])
        if score > best_score:
            best, best_score = d, score
    return best


def _load_csv(data: bytes, filename: str) -> LoadResult:
    text, enc = _decode(data)
    sep = _sniff_delimiter(text)
    try:
        # All cells as text: cleaning decides number formats (1.234,56 vs 1,234.56) per column.
        df = pd.read_csv(io.StringIO(text), sep=sep, nrows=limits()[1] + 1, dtype=str)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise LoadError(f"Could not read this CSV file: {exc}") from exc
    return LoadResult(df, filename, encoding=enc, delimiter=sep)


def _load_excel(data: bytes, filename: str, sheet: str | None) -> LoadResult:
    # ponytail: 20 MB cap is on the compressed file; a crafted xlsx can still expand large.
    try:
        book = pd.ExcelFile(io.BytesIO(data), engine="openpyxl")
    except Exception as exc:  # openpyxl raises many types for corrupt files
        raise LoadError("Could not open this Excel file. Is it a valid .xlsx?") from exc
    sheets = [str(s) for s in book.sheet_names]
    chosen = sheet if sheet is not None else sheets[0]
    if chosen not in sheets:
        raise LoadError(f"Sheet '{chosen}' not found. Available: {', '.join(sheets)}")
    df = pd.read_excel(book, sheet_name=chosen, nrows=limits()[1] + 1)
    return LoadResult(df, filename, sheets=sheets, sheet=chosen)
