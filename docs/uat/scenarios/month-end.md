# Month-end

Company: **Binaan Kedondong Gelam** (`co3`), signed in as a company admin unless a scenario says otherwise.

## M1. Read the close board

- **Before you start:** the company loaded.
- **Steps:** Month-end, Month-end close; choose August 2026.
- **Screen:** the close steps with a score; on a fresh company the steps **Every bank line matched** and **Bank
  reconciliation completed** are not passed.
- **Ledger:** no change.
- **Log:** nothing new; reading is not an action.
- **Kit check:** Run.

## M2. Sign-off is refused while a check fails

- **Before you start:** M1 done.
- **Steps:**
  1. Choose September 2026 and press **Sign off and close the month**.
  2. Bank, Reconciliation: create a period for the bank account, 1 to 30 September 2026, with `500000.00` as opening
     balance, statement closing and book balance. Press **Complete reconciliation**. If you imported the sample
     statement (B1), first match or record every one of its lines, or the period cannot be completed.
  3. Month-end close: on the step **Bank reconciliation completed**, build the bank reconciliation evidence pack
     (as M4), then press **Sign** on that step.
  4. Press **Sign off and close the month**, then reopen the month under Month-end, Periods, with a reason.
- **Screen:** step 1 is refused and names the failing check. In step 3 the pack shows a difference, because
  `500000.00` is not the books' balance. The sign dialog gives the reason, its label reads **Note (needed)** and
  **Sign this step** waits for a note. With a note the step is signed. Step 4 then succeeds.
- **The note rule:** when the newest evidence pack of a bank account for the month shows a difference, does not know
  the statement balance or cannot be read, signing the step needs a note, and the screen says why. A pack with a
  difference of 0.00 asks for none.
- **Note for the tester:** **Sign off and close the month** does not ask for this note, and the reconciliation can be
  completed with figures that are not the books' balance. Read the difference on the pack before you sign off.
- **Ledger:** no change.
- **Log:** `close.sign_step` under Agents; `close.signed_off` and the reopening, each with its person.
- **Kit check:** Run.

## M3. The "Books balance" strip

- **Before you start:** the company loaded.
- **Steps:** Month-end close, September 2026; open **Books balance** and show the checks.
- **Screen:** debits equal credits, payables equal the open supplier bills, and receivables equal the open customer
  invoices. Bank and opening checks say **cannot be checked yet** until a statement closing balance and a
  reconciliation exist.
- **Ledger:** no change.
- **Log:** nothing new.
- **Kit check:** Run, in all six companies for June to September.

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

- **Before you start:** as a company admin.
- **Steps:** Month-end, Periods; close August 2026 with a reason; reopen it with a reason.
- **Screen:** August shows closed, then open.
- **Ledger:** no change.
- **Log:** `ledger.period_closed` and `ledger.period_reopened`, each with the reason.
- **Kit check:** Run.

## M6. Month pack

- **Before you start:** as a company admin.
- **Steps:** Reports; download the Monthly Accounting Pack for August 2026; open it.
- **Screen:** a spreadsheet downloads; its trial balance has equal debits and credits.
- **Ledger:** no change.
- **Log:** nothing required.
- **Kit check:** The download was run. The contents were not checked.
