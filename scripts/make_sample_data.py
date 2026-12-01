"""Generate the synthetic sample datasets in data/sample/ (seeded, reproducible).

Run from the repo root:  python scripts/make_sample_data.py
Everything here is SYNTHETIC. See docs/sample_data.md for the injected anomalies and defects.
"""

from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
OUT = Path(__file__).resolve().parents[1] / "data" / "sample"

START, END = "2024-01-01", "2025-12-31"
TARGET_ORDERS = 19_900
SPIKE_DAY = "2024-08-14"  # order volume x6
DROP_DAY = "2025-04-09"  # order volume x0.1
COLLAPSE_REGION = "West"
COLLAPSE_START, COLLAPSE_END = "2025-06-02", "2025-06-15"  # 90% of West orders removed

REGIONS = {"North": 0.30, "South": 0.25, "East": 0.25, "West": 0.20}
PRODUCTS = {  # category -> {product: base unit price}
    "Electronics": {"Laptop": 900, "Smartphone": 650, "Monitor": 250, "Headphones": 120},
    "Home": {"Vacuum": 180, "Coffee Maker": 85, "Blender": 60},
    "Clothing": {"Jacket": 90, "Sneakers": 75, "T-Shirt": 20},
    "Sports": {"Bicycle": 450, "Dumbbells": 55, "Yoga Mat": 30},
}
COST_RATIO = {"Electronics": 0.75, "Home": 0.62, "Clothing": 0.50, "Sports": 0.58}
MONTH_FACTOR = {1: 0.85, 2: 0.85, 3: 0.95, 4: 1.0, 5: 1.0, 6: 1.05,
                7: 1.05, 8: 1.0, 9: 0.95, 10: 1.05, 11: 1.5, 12: 1.8}


def daily_order_counts(rng: np.random.Generator) -> pd.Series:
    """Orders per day with upward trend, Nov/Dec peak and the spike/drop anomalies."""
    days = pd.date_range(START, END, freq="D")
    trend = np.linspace(1.0, 1.6, len(days))
    season = days.month.map(MONTH_FACTOR).to_numpy()
    lam = trend * season
    lam = lam / lam.sum() * TARGET_ORDERS
    lam[days == SPIKE_DAY] *= 6
    lam[days == DROP_DAY] *= 0.1
    return pd.Series(rng.poisson(lam), index=days)


def make_clean_retail(rng: np.random.Generator) -> pd.DataFrame:
    """Build the clean retail orders table (anomalies included, defects not yet)."""
    counts = daily_order_counts(rng)
    dates = np.repeat(counts.index.to_numpy(), counts.to_numpy())
    n = len(dates)
    region = rng.choice(list(REGIONS), n, p=list(REGIONS.values()))
    category = rng.choice(list(PRODUCTS), n, p=[0.35, 0.25, 0.25, 0.15])
    product = np.array([rng.choice(list(PRODUCTS[c])) for c in category])
    base = np.array([PRODUCTS[c][p] for c, p in zip(category, product, strict=True)])
    unit_price = np.round(base * rng.uniform(0.95, 1.05, n), 2)
    quantity = rng.choice([1, 1, 1, 2, 2, 3, 4, 5], n)
    discount = rng.choice([0, 0, 0, 0.05, 0.1, 0.15, 0.2], n)
    revenue = np.round(quantity * unit_price * (1 - discount), 2)
    cost = np.round(quantity * unit_price * np.array([COST_RATIO[c] for c in category]), 2)
    df = pd.DataFrame({
        "order_id": [f"ORD-{i:06d}" for i in range(1, n + 1)],
        "order_date": pd.to_datetime(dates),
        "customer_id": [f"C{c:05d}" for c in rng.integers(1, 4001, n)],
        "region": region, "category": category, "product": product,
        "quantity": quantity, "unit_price": unit_price, "discount": discount,
        "revenue": revenue, "cost": cost,
    })
    in_collapse = (
        (df["region"] == COLLAPSE_REGION)
        & df["order_date"].between(COLLAPSE_START, COLLAPSE_END)
    )
    drop = in_collapse & (rng.random(n) < 0.9)
    return df[~drop].reset_index(drop=True)


def mess_up(df: pd.DataFrame, rng: np.random.Generator) -> tuple[pd.DataFrame, dict[str, int]]:
    """Inject realistic defects; return the messy table and exact defect counts."""
    df = df.astype(object)
    n = len(df)
    stats: dict[str, int] = {}
    for col in ["customer_id", "region", "discount"]:
        idx = rng.choice(n, int(n * 0.02), replace=False)
        df.loc[idx, col] = np.nan
        stats[f"missing_{col}"] = len(idx)
    variants = [str.lower, str.upper, lambda s: f"  {s}", lambda s: f"{s} ",
                lambda s: f" {s.lower()} "]
    for col in ["region", "category"]:
        pick = rng.choice(n, int(n * 0.10), replace=False)
        idx = [i for i in pick if isinstance(df.at[i, col], str)]
        for i in idx:
            df.at[i, col] = variants[rng.integers(len(variants))](df.at[i, col])
        stats[f"messy_text_{col}"] = len(idx)
    slash = rng.random(n) < 0.30
    df["order_date"] = [
        d.strftime("%d/%m/%Y") if s else d.strftime("%Y-%m-%d")
        for d, s in zip(df["order_date"], slash, strict=True)
    ]
    stats["dates_dd_mm_yyyy"] = int(slash.sum())
    big = df.index[df["revenue"].astype(float) >= 1000].to_numpy()
    sep_idx = rng.choice(big, 100, replace=False)
    rest = np.setdiff1d(np.arange(n), sep_idx)
    cur_idx = rng.choice(rest, 100, replace=False)
    df.loc[sep_idx, "revenue"] = [f"{float(v):,.2f}" for v in df.loc[sep_idx, "revenue"]]
    df.loc[cur_idx, "revenue"] = [f"${float(v):,.2f}" for v in df.loc[cur_idx, "revenue"]]
    stats["revenue_thousands_separator"] = len(sep_idx)
    stats["revenue_currency_symbol"] = len(cur_idx)
    dup_src = rng.choice(n, 60, replace=False)
    df = pd.concat([df, df.loc[dup_src]]).sort_index(kind="stable").reset_index(drop=True)
    stats["exact_duplicate_rows"] = len(dup_src)
    return df, stats


def make_saas(rng: np.random.Generator) -> pd.DataFrame:
    """Build the SaaS subscriptions table (clean; proves the engine is domain-agnostic)."""
    n = 3000
    plans = {"Starter": 29, "Growth": 99, "Business": 299, "Enterprise": 999}
    plan = rng.choice(list(plans), n, p=[0.45, 0.30, 0.18, 0.07])
    signup = pd.to_datetime("2023-01-01") + pd.to_timedelta(rng.integers(0, 1065, n), unit="D")
    seats = rng.choice([1, 1, 2, 3, 5], n)
    return pd.DataFrame({
        "customer_id": [f"S{i:05d}" for i in range(1, n + 1)],
        "signup_date": signup.strftime("%Y-%m-%d"),
        "plan": plan,
        "country": rng.choice(["US", "UK", "Germany", "Egypt", "India", "Brazil"], n,
                              p=[0.35, 0.15, 0.15, 0.10, 0.15, 0.10]),
        "mrr": [plans[p] * s for p, s in zip(plan, seats, strict=True)],
        "churned": rng.random(n) < 0.18,
    }).sort_values("signup_date", ignore_index=True)


def main() -> None:
    """Write both CSVs and print the injected defect counts."""
    rng = np.random.default_rng(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    clean = make_clean_retail(rng)
    messy, stats = mess_up(clean, rng)
    messy.to_csv(OUT / "retail_sales.csv", index=False)
    make_saas(rng).to_csv(OUT / "saas_subscriptions.csv", index=False)
    print(f"retail clean rows: {len(clean)}, file rows: {len(messy)}")
    for k, v in stats.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
