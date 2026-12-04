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

## The one mismatch, explained honestly
For Walmart the app's "revenue" is **net sales** ($706,413 million), taken from the XBRL tag
`RevenueFromContractWithCustomerExcludingAssessedTax`, which is first in our tag preference list.
Walmart's headline **total revenues** ($713,163 million) also include membership and other income
($6,750 million) and are reported under the tag `Revenues`. Both numbers are correct and appear in
the filing; they are different definitions. The app does not hide this: the source link and tag
are shown in every "How was this found?" expander. Consequence: Walmart margins in the app are
slightly higher than margins computed on total revenues. Not changed, because preferring
`Revenues` first would change the meaning for other companies.

## What this check does not cover
- Only two companies, and only revenue, net income and total assets for the latest year.
- The other three snapshots (Chevron, Johnson & Johnson, JPMorgan) and all other items were not
  cross-checked against the filings. They come from the same SEC feed with the same code.
- Restated prior years were not compared with older filings.
