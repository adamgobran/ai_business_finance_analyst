"""Download 5 well-known US companies from SEC EDGAR and save normalized snapshots.

Usage: python scripts/fetch_snapshots.py   (needs SEC_USER_AGENT in .env)
"""

import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")

from analyst.finance.edgar_client import EdgarClient  # noqa: E402
from analyst.finance.service import fetch_live  # noqa: E402
from analyst.finance.store import save_snapshot  # noqa: E402

TICKERS = ["AAPL", "WMT", "CVX", "JNJ", "JPM"]  # tech, retail, energy, health, bank

client = EdgarClient.from_env()
if client is None:
    sys.exit("Set SEC_USER_AGENT in .env first.")
for t in TICKERS:
    ref = next(r for r in client.search(t) if r.ticker == t)
    co = fetch_live(ref, client)
    path = save_snapshot(co)
    missing = co.long[co.long["status"] == "missing"].groupby("item").size().to_dict()
    print(f"{t}: FY{co.wide.fiscal_year.min()}-{co.latest_year}, saved {path.name}, "
          f"missing (item: years) {missing}")
