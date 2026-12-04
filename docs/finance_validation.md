# Data accuracy check (Mode 2)

Cross-check of normalized values against the figures printed in each company's own filing.
Checked on 2026-12-04 by downloading the main document of the latest 10-K (found through the
`source_url` stored with every number) and reading the statements.

| Company | Fiscal year (period end) | Filing | Item | App value | Value in the filing | Result |
|---|---|---|---|---|---|---|
| Apple (AAPL) | FY2026 (2026-09-26) | 0000320193-26-000026 | Revenue | $478,834 million | "Total net sales" 478,834 | Match |
| Apple | FY2026 | same | Net income | $132,175 million | "Net income" 132,175 | Match |
| Apple | FY2026 | same | Total assets | $404,548 million | "Total assets" 404,548 | Match |
| Walmart (WMT) | FY2026 (2026-01-31) | 0000104169-26-000055 | Net income | $21,893 million | "Consolidated net income attributable to Walmart" 21,893 | Match |
| Walmart | FY2026 | same | Total assets | $284,668 million | "Total assets" 284,668 | Match |
| Walmart | FY2026 | same | Revenue | $706,413 million | "Net sales" 706,413, but "Total revenues" is 713,163 | **Definition difference** |

## The one mismatch, and the fix (2026-12-04)
Originally Walmart's app revenue was **net sales** ($706,413 million, tag
`RevenueFromContractWithCustomerExcludingAssessedTax`), while the headline **total revenues** are
$713,163 million (tag `Revenues`, includes $6,750 million membership and other income). Fix: the
revenue tag order now puts `Revenues` first (see [finance_methods.md](finance_methods.md)). The
Walmart row above now shows $713,163 million and matches "Total revenues".

Latest fiscal year, million USD, checked against each company's own 10-K income statement:

| Company | Before | After | Headline line in the company's annual report | Result |
|---|---|---|---|---|
| Apple FY2026 | 478,834 | 478,834 | "Total net sales" 478,834 | Match, unchanged (no `Revenues` tag) |
| Walmart FY2026 | 706,413 (net sales) | 713,163 | "Total revenues" 713,163 | Fixed |
| Chevron FY2025 | 184,432 (sales and other operating revenues) | 189,031 | "Total revenues and other income" 189,031 | Matches the headline line, but see below |
| Johnson & Johnson FY2025 | 94,193 | 94,193 | "Sales to customers" | Match, unchanged |
| JPMorgan FY2025 | 182,447 | 182,447 | "Total net revenue" | Match, unchanged |

Chevron, Johnson & Johnson and JPMorgan values were compared with the SEC data fields; the
printed 10-K statements for these three were not re-opened in this check.

**Where the rule is not clearly right**
- Chevron: "total revenues and other income" includes equity-affiliate income and other income
  (gains, interest), which is not sales. Margins on it are lower than margins on sales alone.
  It is still the company's own headline, so the rule keeps it, and the tag is shown in the app.
- Series consistency: using `Revenues` first also makes Chevron's 10-year series one definition
  (before, FY2016-17 used `Revenues` and FY2018+ used the narrower tag, a silent break).
- A company that tags `Revenues` for something narrower than its headline would be wrong. None of
  the 5 snapshots does, but untested live companies could.
- Banks: JPMorgan's headline is net of interest expense, not gross revenue.

## What this check does not cover
- Only two companies, and only revenue, net income and total assets for the latest year.
- The other three snapshots (Chevron, Johnson & Johnson, JPMorgan) and all other items were not
  cross-checked against the filings. They come from the same SEC feed with the same code.
- Restated prior years were not compared with older filings.
