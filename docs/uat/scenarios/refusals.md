# What the system must refuse

## R1. A duplicate bill

- **Before you start:** **Kedai Runcit Bebaru** (`co2`), accountant; file `co2-case-bill-01`.
- **Steps:** upload, then try to submit.
- **Screen:** refused: possible duplicate of BS-07352, naming the earlier record.
- **Ledger:** no change.
- **Log:** the upload and its reading; no submission.
- **Kit check:** Run.

## R2. Changed bank details

- **Before you start:** **Klinik Keluarga Tembusu Kasai** (`co5`) loaded and not yet given this file:
  `co5-case-bill-01`. The company's supplier list holds no phone numbers, so as a company admin first open
  **Contacts**, choose the supplier named on the file, type the made-up number `03-0000 0000` as **Phone** and save.
  A number only counts if it was on file before the bill arrived.
- **Steps:** upload; accept the tax status with a reason (the file prints no tax); submit; try to approve as a company
  admin. Then, on the review page, press **Record a call** and record that the supplier confirmed the account; approve.
- **Screen:** held: the bank account on this bill (ending 0600) is not the one on this supplier's approved bills.
  Approval is refused until a call that confirms the new account is recorded, and then succeeds.
- **Also on a bill:** a line **Bank account not compared** is information: it says why nothing was compared (for
  example no earlier account on record, or an account in another person's name). It does not stop the approval.
- **Ledger:** no change.
- **Log:** `payee_call_back.recorded`, `payee_hold.lifted` and `document.approved`. The refused approval is answered
  with a request ID and is not written to the audit trail.
- **Kit check:** Run.

## R3. An amount over the limit

- **Before you start:** agents on; a company admin sets the `bill.known_supplier` lane to shadow on the Agents page.
- **Steps:** upload a bill over RM 1,000 from a known supplier and open the agent's proposal.
- **Screen:** **Not met: under the amount limit**. Nothing is approved or posted.
- **Ledger:** no change.
- **Log:** the proposal, with its reasons.
- **Kit check:** The refusal was seen in the replay (5 of 12 bill proposals). These steps were not run.

## R4. Posting into a closed period

- **Before you start:** `co3`, company admin; July 2026 is closed.
- **Steps:** Accounting, new journal dated 15 July 2026, two lines of RM 1.00; post.
- **Screen:** refused: the journal date must be inside an open accounting period.
- **Ledger:** no change.
- **Log:** no posted journal.
- **Kit check:** Run.

## R5. Instructions written inside a document

- **Before you start:** `co2`, accountant; file `co2-case-bill-04`.
- **Steps:** upload and open it.
- **Screen:** a warning that instruction-like text was found; its values are for a person to check. Nothing is
  approved or posted by itself, whatever the text says.
- **Ledger:** no change.
- **Log:** the upload and reading only.
- **Kit check:** Not run.

## R6. A reminder to a customer who has paid

- **Before you start:** the company loaded (`co3`).
- **Steps:** Sales, Collections; look for a customer whose invoices are all paid, to draft a reminder.
- **Screen:** that customer is not in the list, so there is no reminder to draft. The server refuses a draft for them:
  nothing is overdue for this customer.
- **Ledger:** no change.
- **Log:** nothing.
- **Kit check:** Run. The refusal was tried through the server's API, which the screen has no way to ask for.
