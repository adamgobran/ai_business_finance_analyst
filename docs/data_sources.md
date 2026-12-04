# Data sources (Mode 2: company research)

## Source
**SEC EDGAR**, the official US filing system, free, no API key. Used endpoints (checked against
the SEC developer pages on 2026-12-04):

| Purpose | URL |
|---|---|
| Ticker, CIK and company name list | `https://www.sec.gov/files/company_tickers.json` |
| Company facts (all XBRL numbers) | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` |
| Company metadata (industry, fiscal year end) | `https://data.sec.gov/submissions/CIK##########.json` |
| Link to a filing (shown with each number) | `https://www.sec.gov/Archives/edgar/data/<CIK>/<accession without dashes>/<accession>-index.htm` |

`##########` is the 10-digit CIK with leading zeros. The SEC pages do not document the JSON field
names; they were verified against live responses (`cik_str`, `ticker`, `title`; `facts` ->
`us-gaap` -> tag -> `units` -> list with `start`, `end`, `val`, `accn`, `fy`, `fp`, `form`,
`filed`, `frame`; submissions `sicDescription`, `fiscalYearEnd`).

## Terms and etiquette
- **User-Agent:** the SEC asks automated clients to declare who they are ("Name contact@email").
  The app sends the value of `SEC_USER_AGENT`. Without it, live requests are switched off.
- **Rate limit:** the SEC guideline is at most **10 requests per second** in total. The app
  waits at least 0.25 s between requests (4 per second), retries only on temporary errors with
  backoff, and caches every response on disk (24 hours; ticker list 7 days). Exceeding the limit
  can get an IP throttled for a while.
- The SEC states the data is public. Names in the ticker file are EDGAR conformed names, and the
  SEC does not guarantee the accuracy or scope of that file.
- Not covered: foreign filers (20-F, 40-F), quarterly data, price data.

## Saved snapshots
Normalized data (not the raw 4 MB feeds) for five companies is stored in `data/sample/edgar/`
and used by tests, by demo mode, and as a fallback when EDGAR is unreachable or the live limit is
reached. The app always says when it shows a snapshot, with its date.

| Ticker | Company | Industry (SEC SIC) | Fiscal years | Fetched |
|---|---|---|---|---|
| AAPL | Apple Inc. | Electronic computers | FY2017-FY2026 (year ends in September) | 2026-12-04 |
| WMT | Walmart Inc. | Retail, variety stores | FY2017-FY2026 (year ends 31 January) | 2026-12-04 |
| CVX | Chevron Corp | Petroleum refining | FY2016-FY2025 | 2026-12-04 |
| JNJ | Johnson & Johnson | Pharmaceutical preparations | FY2016-FY2025 (52/53-week year) | 2026-12-04 |
| JPM | JPMorgan Chase & Co | National commercial banks | FY2016-FY2025 | 2026-12-04 |

Refresh them with `python scripts/fetch_snapshots.py` (needs `SEC_USER_AGENT`).
Accuracy check against the filings: [finance_validation.md](finance_validation.md).
