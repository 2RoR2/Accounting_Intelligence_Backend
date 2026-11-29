# Report pack API: the reports accountants use most, each with its own checks

Seven read-only reports, added beside the existing statements under `/api/reports/financial/`. Code:
`services/routes/reporting/report_pack.py`. Tests: `tests/unit/test_report_pack.py`,
`tests/integration/test_report_pack_postgres.py` (KNT demo books).

Rules that shape the contract:

- Every figure comes from posted MYR journals for the signed-in user's company, through the existing report queries
  (`financial._account_balances`, `_profit_and_loss`, `_balance_sheet`, `business_summary._by_contact`,
  `business_summary._cash_accounts`). No new tables, no migration.
- Tax is never calculated. Amounts exclude recorded tax where the profit and loss does; the recorded tax summary is
  unchanged.
- Each report answers in one `REPEATABLE READ, READ ONLY` snapshot, so its figures and its checks agree.
- Who may call: `local_admin` and `accountant` (same as the other reports). Another company's data is never read.
- Money is a string with two decimals (`"1234.50"`); percentages are numbers with one decimal, or `null` when the base
  is zero; dates are `YYYY-MM-DD`; months are `YYYY-MM`.

## Common shape

```jsonc
{
  "report": "sales-by-customer", "title": "Sales by customer", "currency": "MYR", "company": "KNT Trading Sdn. Bhd.",
  "rows": [...], "totals": {...},
  "checks": [
    {"key": "ties-to-profit-and-loss", "label": "Total sales equals the profit and loss",
     "passed": true, "expected": "12450.00", "actual": "12450.00", "difference": "0.00"}
  ],
  "passed": true,          // every check passed
  "note": "Amounts exclude recorded tax. ..."
}
```

A check names two figures that must be equal: `expected` comes from an existing report (the profit and loss, the
balance sheet, the statement), `actual` from this report. A failed check is shown, never hidden.

Exports download the same rows on shared templates (`services/routes/reporting/exports.py`), used by every report
(this pack, the list reports, and the older P&L, balance sheet, general ledger, ageing and tax summary):

- `format=xlsx` (the working paper): title block (company and registration number, report, period, currency, generated
  date and user, "Unaudited management report", the note), bold filled header row with the panes frozen below it,
  fitted column widths, amounts as numbers in `#,##0.00;(#,##0.00)`, percentages as `0.0%`, codes and document numbers
  as text with Excel's "number stored as text" warning switched off for the sheet, bold totals with a top rule and a
  double bottom rule on grand totals (net profit, total, difference), a "Checks" sheet, and print setup (A4, fit to one
  page wide, header row repeated, landscape over six number columns, footer with page x of y). The Monthly Accounting
  Pack keeps its compact layout (title row, note row, header) with the same cell formatting.
- `format=pdf` (to send to the owner, client or auditor): letterhead from the company settings (name, registration
  number, address, phone, email), report title, period, currency, "Unaudited management report", the table with
  right-aligned amounts and negatives in parentheses, single rules over totals and a double rule under grand totals,
  the checks, a Prepared / Reviewed / Approved sign-off block (prepared by the user who exported), and on every page the
  generated date, time and user and "Page x of y". Landscape over six number columns; long headers wrap. It uses the
  dependency-free writer in `services/routes/erp/pdf.py` (no new library).
- `format=csv`: unchanged, for importing into other software.

Anything else is `422`.

## Endpoints

| Path | Parameters | Rows | Checks |
| --- | --- | --- | --- |
| `trial-balance` | `asOf` | each account with a non-zero balance, on its debit or credit side (income and expense since the books began, as in the month pack) | debit balances = credit balances; posted debits = posted credits; balance sheet balances |
| `sales-by-customer` | `fromDate`, `toDate` | customer, entries, amount, share %, previous period amount, change, change % | total = P&L income, for this and the previous period |
| `purchases-by-supplier` | `fromDate`, `toDate` | supplier (purchases and expenses), as above | total = P&L expenses, for both periods |
| `expenses-by-month` | `toMonth` (last of 12 months) | expense account × 12 month columns, plus total | 12-month total = P&L expenses; each month = that month's P&L expenses |
| `comparative-profit-and-loss` | `fromDate`, `toDate` | P&L sections and accounts for this period, the previous period and the same period last year, with change and % | each period's sections add up to its net profit |
| `cash-flow` | `fromDate`, `toDate` | receipts from customers, payments to suppliers and for expenses, recorded tax, owner and financing, other, opening balances entered (money in, money out, net, entries, up to 50 journal ids each) | opening cash + net movement = closing cash; closing cash = the balance sheet's cash and bank accounts |
| `bank-reconciliation` | `asOf`, `bankAccountRef` (optional; the first account when left out), `accountId` (optional ledger override), `statementBalance` (optional) | statement lines not in the books, book entries not on the statement, summary | adjusted statement = adjusted book balance; book balance before the first statement line = the statement's opening balance |
| `bank-accounts` | none | statement accounts from confirmed imports, with the ledger account each books to | none |

### Periods

- *Previous period*: whole months move back by the same number of months (November -> October, Q1 -> Q4 of the year
  before). **A month to date compares with the same days of the month before**: 1-29 Nov 2026 with 1-29 Oct 2026, held
  to the month's last day (1-30 Mar with 1-28 Feb, or 1-29 Feb in a leap year), as accountants and Insights compare it.
  Any other range moves back by its own length in days.
- *Same period last year*: the same months a year earlier (February 2024 -> February 2023, to the 28th); a month to
  date or other range moves each date back a year (29 February -> 28 February).
- Labels: `periodLabel` ("November 2026 to date (1-29 Nov)") and `previous.label` / `lastYear.label` ("October 2026,
  same days (1-29 Oct)") are shown on screen and in the export column headers.

### Cash flow (direct method)

Cash and bank accounts are the ones the business summary uses. Each posted journal that moves them is one entry, grouped
by its other side in this order: an opening balance entry; receivables or an income account (receipts from customers,
refunds included); payables or an expense account (payments to suppliers and for expenses); the recorded tax accounts;
equity or another liability (owner and financing); anything else. A transfer between two cash or bank accounts nets to
zero and is left out.

### Bank reconciliation

- The statement account is the bank account reference on confirmed bank imports. Its ledger account is the
  bank-account catalog entry with that account number, code or name, else the bank posting account (`accountId`
  overrides).
- Statement balance: the latest reconciliation period ending by `asOf` (its closing balance plus later statement lines),
  or the period containing `asOf` (its opening balance plus its lines to `asOf`). `statementBalance` replaces it (shown
  as `statementSource: {"source": "entered"}`). With no period and nothing entered it is `null` and the check fails.
- A statement line is in the books through its settlement journal (a matched payment) or the journal of the money
  document it recorded. A line the bank page shows as `matched` with no such link is paired with an unlinked book
  entry of the same date and amount (`clearedByDateAndAmount`).
- Reconciling items start at the first statement line. What the books held before it (often a manual opening entry) is
  compared, as one figure, with the first period's opening balance. Opening balance imports and journals reversed by
  `asOf` (with their reversals) are never reconciling items.
- `adjustedStatementBalance = statementBalance + bookOnly`, `adjustedBookBalance = bookBalance + statementOnly`,
  `difference = adjustedStatement - adjustedBook`.

On the KNT demo books the reconciliation ties out for September, October and November, listing the same unmatched
"Transfer pending identification" lines (125.00, -35.00, 80.00) that the seeded reconciliation periods adjust for.

## Ask AccordAI

The frontend's "Explain this report" and "Ask about this" open the existing Ask panel with
`page_context = {page: "reports", reportType, period: "<YYYY-MM the report ends in>"}`. `POST /api/assistant/ask`
accepts only `profit-and-loss`, `balance-sheet`, `ageing` and `business-summary` as `reportType` (422 otherwise;
`services/routes/assistant/routes.py`, owned by the Ask work), so the frontend sends the nearest one: trial balance →
`balance-sheet`; comparative P&L and expenses by month → `profit-and-loss`; sales, purchases, cash flow and bank
reconciliation → `business-summary`. The panel label still names the exact report. Follow-up for the assistant: accept
the seven report keys and give its prompt and tools a way to read these reports, then switch the frontend to send the
report key (`ASK_REPORT_TYPE` in `report-pack-logic.ts`).

## List reports: `GET /api/reports/lists/{report}`

Twelve list-style reports (Bukku's ageing, sales and purchase lists) in one shape. Code:
`services/routes/reporting/list_reports.py`. Parameters: `fromDate` and `toDate` (ageing: `asOf`), optional `contact`
("name contains", up to 80 characters, `%` and `_` taken literally), `format=xlsx|pdf|csv`. Unknown report: `404`.

```jsonc
{
  "report": "sales-orders-by-customer", "title": "Sales orders by customer", "group": "sales",
  "fromDate": "2026-09-01", "toDate": "2026-11-23", "contact": null, "partyLabel": "Customer",
  "columns": [{"key": "documentDate", "label": "Date", "kind": "date"}, {"key": "total", "label": "Total", "kind": "money"}],
  "sections": [{"label": "Kuini Office Works Sdn. Bhd.", "count": 2, "rows": [...], "totals": {"total": "15400.00"}}],
  "totals": {"total": "41293.05"}, "count": 5,
  "basis": "Sales orders dated in the period that are not drafts or voided. ...",   // also `note`
  "checks": [], "passed": true, "company": "..."
}
```

A flat list has one section with `label: null`. Every money total (section and grand) is added up by the server.
`basis` is the footnote that says which records are counted.

| Report | Counted | Checks |
| --- | --- | --- |
| `aged-receivables-summary`, `aged-payables-summary` | the existing ageing (`financial._ageing`): typed ready documents, approved scanned documents, opening balances, less allocations by `asOf`; one row per contact with bucket columns | buckets add up to the total; open items = the control account (shown when no name filter) |
| `aged-receivables-detail`, `aged-payables-detail` | the same items, grouped by contact, with days overdue and the amount in its bucket | as above |
| `invoice-summary`, `bill-summary` | typed documents with status `ready` (posted) and approved scanned documents (not set aside; a scanned copy of a typed document once), dated in the period; subtotal, recorded tax, total, outstanding at `toDate` from the ageing | none |
| `sales-credit-note-summary`, `purchase-credit-note-summary` | typed credit notes that are ready, approved scanned credit notes | none |
| `sales-payment-summary`, `purchase-payment-summary` | typed payments that are ready, plus bank lines matched to scanned documents whose settlement journal is posted; amount, allocated, not yet allocated, applied to | none |
| `sales-orders-by-customer`, `delivery-orders-by-customer` | typed orders not draft or void, grouped by customer with subtotals; orders are records, not postings | none |

Ask: ageing reports pin `reportType: "ageing"`; the other list reports pin `business-summary` (see above).
