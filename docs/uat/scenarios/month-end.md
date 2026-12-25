# Month-end

Company: **Binaan Kedondong Gelam** (`co3`), signed in as a local admin unless a scenario says otherwise.

## M1. Read the close board

- **Before you start:** the company loaded.
- **Steps:** Month-end, Month-end close; choose August 2026.
- **Screen:** the close steps with a score; on a fresh company the steps **Every bank line matched** and **Bank
  reconciliation completed** are not passed.
- **Ledger:** no change.
- **Log:** nothing new; reading is not an action.
- **Kit check:** Run.

## M2. Sign-off is refused while a check fails — check again after FIXES F1

- **Before you start:** M1 done.
- **Steps:** press **Sign off and close the month**.
- **Screen:** refused, naming the failing checks. After the bank lines are matched and the reconciliation is
  completed, sign-off succeeds; then reopen it with a reason.
- **Ledger:** no change.
- **Log:** the sign-off and the reopening, each with its person.
- **Kit check:** The refusal was run. A successful sign-off and reopening were not.

## M3. The "Books balance" strip — check again after FIXES F1

- **Before you start:** FIXES F1 merged and the company reset.
- **Steps:** Month-end close, September 2026; open **Books balance** and show the checks.
- **Screen:** debits equal credits, payables equal the open supplier bills, receivables equal the open customer
  invoices. Bank and opening checks say **cannot be checked yet** until a statement closing balance and a
  reconciliation exist.
- **Ledger:** no change.
- **Log:** nothing new.
- **Kit check:** Run, and today it **differs** on payables and receivables in all six companies, June to
  September.

## M4. Figures and their sources

- **Before you start:** M1 done, as `co3-acct-1`.
- **Steps:** on the close board build the bank reconciliation evidence pack as at 30 September 2026; open
  **Figures**; open one figure and follow it to its entries; download the workbook.
- **Screen:** each figure lists the entries it is made of. With no closing balance entered, the statement balance
  is blank rather than zero.
- **Ledger:** no change.
- **Log:** `evidence.build_pack` under Agents.
- **Kit check:** Run up to the figures. The download was not run.

## M5. Close and reopen a period

- **Before you start:** as a local admin.
- **Steps:** Month-end, Periods; close August 2026 with a reason; reopen it with a reason.
- **Screen:** August shows closed, then open.
- **Ledger:** no change.
- **Log:** `ledger.period_closed` and `ledger.period_reopened`, each with the reason.
- **Kit check:** Run.

## M6. Month pack

- **Before you start:** as a local admin.
- **Steps:** Reports; download the Monthly Accounting Pack for August 2026; open it.
- **Screen:** a spreadsheet downloads; its trial balance has equal debits and credits.
- **Ledger:** no change.
- **Log:** nothing required.
- **Kit check:** The download was run. The contents were not checked.
