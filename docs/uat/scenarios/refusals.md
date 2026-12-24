# What the system must refuse

## R1. A duplicate bill

- **Before you start:** **Kedai Runcit Bebaru** (`co2`), accountant; file `co2-case-bill-01`.
- **Steps:** upload, then try to submit.
- **Screen:** refused: possible duplicate of BS-07352, naming the earlier record.
- **Ledger:** no change.
- **Log:** the upload and its reading; no submission.
- **Kit check:** Run.

## R2. Changed bank details — check again after FIXES E

- **Before you start:** FIXES E merged; **Klinik Keluarga Tembusu Kasai** (`co5`) reset; file `co5-case-bill-01`.
- **Steps:** upload, submit, then try to approve as a local admin.
- **Screen:** held: the bank account on this bill (ending 0600) is not the one on this supplier's approved bills.
  Approval needs a recorded call to the supplier that confirms the new account.
- **Ledger:** no change.
- **Log:** the refused approval; the call, once recorded.
- **Kit check:** Run on today's code, and it is **not held**: the account on these bills is not read, and the
  loaded history has none on file. Record it as blocked by a known fault until FIXES E.

## R3. An amount over the limit

- **Before you start:** agents on; a local admin sets the `bill.known_supplier` lane to shadow on the Agents page.
- **Steps:** upload a bill over RM 1,000 from a known supplier and open the agent's proposal.
- **Screen:** **Not met: under the amount limit**. Nothing is approved or posted.
- **Ledger:** no change.
- **Log:** the proposal, with its reasons.
- **Kit check:** The refusal was seen in the replay (5 of 12 bill proposals). These steps were not run.

## R4. Posting into a closed period

- **Before you start:** `co3`, local admin; July 2026 is closed.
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

## R6. A reminder to a customer who has paid — check again after FIXES F1

- **Before you start:** FIXES F1 merged; a customer whose invoices are all paid.
- **Steps:** Sales, Collections; try to draft a reminder for that customer.
- **Screen:** no draft: nothing is overdue, so there is no reminder to draft.
- **Ledger:** no change.
- **Log:** nothing.
- **Kit check:** Not run.
