"""Infer a role for each column and compute basic stats."""

from dataclasses import asdict, dataclass

import pandas as pd

FLAG_VALUES = {"0", "1", "true", "false", "yes", "no", "y", "n", "t", "f"}
ID_SUFFIXES = ("_id", "_key", "_code", "_uuid")
MAX_CATEGORIES = 50


@dataclass
class ColumnProfile:
    """Role, reason and stats for one column."""

    name: str
    role: str
    reason: str
    dtype: str
    non_null: int
    missing: int
    missing_pct: float
    distinct: int
    min: object = None
    max: object = None
    mean: float | None = None
    total: float | None = None


def profile(df: pd.DataFrame) -> list[ColumnProfile]:
    """Profile every column of a (cleaned) DataFrame."""
    return [_profile_column(df[c]) for c in df.columns]


def profiles_frame(profiles: list[ColumnProfile]) -> pd.DataFrame:
    """Profiles as a table for display."""
    return pd.DataFrame([asdict(p) for p in profiles])


def by_role(profiles: list[ColumnProfile], role: str) -> list[str]:
    """Names of columns with the given role, in table order."""
    return [p.name for p in profiles if p.role == role]


def infer_role(s: pd.Series) -> tuple[str, str]:
    """Return (role, reason) for a column."""
    name = str(s.name).lower()
    vals = s.dropna()
    distinct = vals.nunique()
    if pd.api.types.is_datetime64_any_dtype(s):
        return "date", "Values are dates"
    if pd.api.types.is_bool_dtype(s):
        return "flag", "True/false values"
    if 0 < distinct <= 2 and {str(v).lower() for v in vals.unique()} <= FLAG_VALUES:
        return "flag", "Only two values, like yes/no or 0/1"
    if name == "id" or name.endswith(ID_SUFFIXES):
        return "identifier", "Name looks like an ID"
    if pd.api.types.is_numeric_dtype(s):
        if pd.api.types.is_integer_dtype(s) and len(vals) > 50 and distinct == len(vals):
            return "identifier", "Every value is a unique whole number"
        return "measure", "Numeric values that can be summed or averaged"
    if vals.astype(str).str.len().mean() > 30:
        return "free text", "Long text values"
    if distinct <= MAX_CATEGORIES:
        return "dimension", f"Few distinct values ({distinct}), good for grouping"
    if distinct > 0.9 * len(vals):
        return "identifier", "Almost every value is unique"
    return "dimension", f"Repeated text values ({distinct} distinct)"


def _profile_column(s: pd.Series) -> ColumnProfile:
    role, reason = infer_role(s)
    missing = int(s.isna().sum())
    p = ColumnProfile(
        name=str(s.name), role=role, reason=reason, dtype=str(s.dtype),
        non_null=int(s.notna().sum()), missing=missing,
        missing_pct=round(100 * missing / len(s), 2) if len(s) else 0.0,
        distinct=int(s.nunique()),
    )
    if role == "measure":
        p.min, p.max = float(s.min()), float(s.max())
        p.mean, p.total = float(s.mean()), float(s.sum())
    elif role == "date":
        p.min, p.max = s.min(), s.max()
    return p
