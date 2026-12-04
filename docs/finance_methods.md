# Methods and definitions (Mode 2)

Research, not investment advice. All numbers are computed by Python, pandas and SQL from SEC
annual reports. The AI never calculates; it may only word verified findings, and a grounding
check rejects any number it invents.

## Normalization (`src/analyst/finance/normalize.py`)
- Only annual reports (10-K, 10-K/A). Flow items must cover 350-380 days (full fiscal year,
  including 52/53-week years); balance sheet items must sit on a fiscal year end.
- The same period appears in several filings. The **most recently filed** value wins (restatements).
- Each item has an ordered list of XBRL tags; each fiscal year uses the first tag with a value.
  The tag used is stored with the number.
- **Revenue rule:** the company's headline total comes first: `Revenues`, then
  `RevenueFromContractWithCustomerExcludingAssessedTax`, `...IncludingAssessedTax`,
  `SalesRevenueNet`, `SalesRevenueGoodsNet`, `SalesRevenueServicesNet`. A year with no `Revenues`
  value falls back to the next tag. Reason: `Revenues` is the "total revenues" line of the income
  statement where a company reports one (Walmart, Chevron, JPMorgan); the contract-revenue tags
  are narrower (Walmart: net sales only; Chevron: sales and other operating revenues only).
  Apple and Johnson & Johnson have no `Revenues` tag in recent years, so they are unchanged.
- **Fiscal year** = the calendar year in which the fiscal year ends (a year ending 1-7 January
  counts as the previous year). Example: Walmart's year ended 2026-01-31 is FY2026; Target-style
  companies that call a year ending in early February "fiscal 2025" will show FY2026 here. The
  exact period end date is always shown.
- Missing items stay missing. Two items can be **derived** from reported parts and are labelled
  `derived`: gross profit = revenue - cost of revenue, and total debt = long-term debt +
  short-term debt parts (a combined total tag is used first, and a lone long-term debt total last).
- Provenance for every value: tag, fiscal year, period end, filing date, form, accession number, link.

## Ratios (`ratios.py`), year-end balances (no averages)
| Ratio | Formula | Not meaningful when |
|---|---|---|
| Gross / operating / net margin | 100 x gross profit, operating income, net income / revenue | an input is missing or revenue <= 0 |
| Return on equity | 100 x net income / shareholders' equity | equity <= 0 or missing |
| Return on assets | 100 x net income / total assets | missing or assets <= 0 |
| Current ratio | current assets / current liabilities | liabilities <= 0 or missing |
| Debt to equity | total debt / shareholders' equity | equity <= 0 or missing |
| Net debt | total debt - cash and equivalents | an input is missing |
| Interest coverage | operating income / interest expense | interest expense missing or <= 0 |
| Free cash flow | operating cash flow - capital expenditure | an input is missing |
| FCF margin | 100 x free cash flow / revenue | FCF missing or revenue <= 0 |
| Year-over-year growth | 100 x (this year - last year) / last year, for revenue, net income, FCF | last year missing or <= 0 |
| CAGR | 100 x ((last / first) ^ (1 / years) - 1), up to 5 years | first or last <= 0 or missing |

Each ratio is a `TracedMetric` with formula, inputs (with provenance) and SQL on table `data`.
Tests run every SQL and compare it with pandas.

## Comparison
Up to 3 companies chosen by the user, on fiscal years all of them report. Charts rebase to
100 in the first common year.

## DCF (`dcf.py`), illustrative only
Starting free cash flow (last year, or the 3-year average) is grown for 5 years at one rate. Terminal
value = FCF year 5 x (1 + g) / (r - g). Everything is discounted at r; net debt is subtracted;
the result is divided by diluted shares. **Default growth** = historical free cash flow CAGR
(else revenue CAGR, else 3%), kept between **0% and 15%**. Defaults: discount rate 10%, terminal
growth 2.5%. **Refused** when starting FCF is missing or not positive, discount rate <= 0,
terminal growth >= discount rate, or net debt or diluted shares are missing (the user can enter them).
Caveats: the result is extremely sensitive to the discount rate and growth rates, which are
assumptions; it ignores stock-based compensation, cash that is trapped abroad, and anything
outside the filings; it is not a price target. Banks and insurers do not report capital
expenditure in a comparable way, so the DCF is usually refused for them.

## SWOT findings (`swot.py`)
Rules on the latest fiscal year (3-year look-back for trends). Thresholds (in `THRESHOLDS`):

| Finding | Rule |
|---|---|
| Strength / weakness: operating margin trend | change over 3 years of at least +2 / -2 percentage points |
| Strength: high net margin; weakness: net loss | net margin >= 15%; < 0% |
| Strength: low leverage; risk: high leverage | debt to equity <= 0.5; >= 2.0 |
| Risk: negative equity | equity <= 0 with debt outstanding |
| Weakness: rising leverage | debt to equity up by >= 0.5 over 3 years |
| Strength / weakness: liquidity | current ratio >= 1.5; < 1.0 |
| Strength / weakness: cash conversion | operating cash flow / net income >= 1.0; < 0.8 (skipped for banks) |
| Strength / weakness: growth consistency | revenue up in all of the last 3 years; down in at least 2 of 3 |
| Opportunity: sustained growth | 3-year revenue CAGR >= 8% |
| Opportunity: cash generation with moderate debt | FCF margin >= 10% and debt to equity <= 1.0 |
| Opportunity: operating leverage | revenue growing and operating margin rising |
| Risk: thin interest coverage | operating income / interest expense < 3 |
| Risk: negative free cash flow; sharp earnings drop | FCF < 0; net income change <= -20% |

Each finding shows its rule, threshold, numbers, SQL and provenance. Competition, management,
products, regulation and the economy are **not** covered.

## Known data limits
- Definitions differ between companies (for example Chevron "revenue" here is "total revenues
  and other income", which includes equity income and other income; see
  [finance_validation.md](finance_validation.md)). Chevron's "cost of revenue" tag covers only
  part of its costs, so its derived gross margin is not comparable with other companies.
- Banks have no current assets, gross profit or capex in the usual sense: those show "not reported".
- Apple stopped tagging interest expense after FY2023; Walmart does not tag total liabilities.
- The ticker `XOM` now points to a new holding company with no annual history on EDGAR, so
  the app says there is no annual data (the old Exxon Mobil Corp is not found under that ticker).
