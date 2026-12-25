# Daily work

Company: **Teduhan Senja Kopitiam** (`co1`), unless a scenario says otherwise. D2 to D6 need document reading
switched on (guide, section 5): with it off, a bill cannot be approved.

## D1. Sign in with a second factor

- **Before you start:** an invited account and an authenticator app.
- **Steps:** open the application, sign in, set up the authenticator when asked, sign out, sign in again.
- **Screen:** the Dashboard of your own company only.
- **Ledger:** no change.
- **Log:** the sign-in appears for your account.
- **Kit check:** Not run.

## D2. Upload a supplier bill

- **Before you start:** signed in as `co1-acct-1`; the file `co1-bill-0026` from the upload set.
- **Steps:** Documents, Upload & capture; choose the file; open it when reading finishes.
- **Screen:** a supplier invoice from the printed supplier, number PS-06063, total RM 853.66, dated 27 Aug 2026.
- **Ledger:** no change.
- **Log:** `extraction.scheduled`, then `extraction.succeeded`.
- **Kit check:** Run, with the text model replaced by a stand-in. Reading by a real model was not run.

## D3. Correct and submit

- **Before you start:** D2 done.
- **Steps:** compare every field with the file; correct what differs; if the review asks you to accept the tax
  status, check the file prints no tax and accept it with a reason; submit for approval.
- **Screen:** the document's status becomes In review.
- **Ledger:** no change.
- **Log:** `document.submitted` with your note.
- **Kit check:** Run.

## D4. Approve

- **Before you start:** D3 done; sign in as `co1-admin-1`.
- **Steps:** Admin, Approval queue; open the bill; approve.
- **Screen:** the bill moves to Approved records.
- **Ledger:** no change until it is posted (some screens offer **Approve and post**, which does D4 and D5 together).
- **Log:** `document.approved`, then `document.standardised`.
- **Kit check:** Run.

## D5. Post the bill

- **Before you start:** D4 done, signed in as `co1-admin-1`.
- **Steps:** open the approved record and post it.
- **Screen:** the record shows as posted.
- **Ledger:** 5040 Food and Beverage Ingredients up RM 853.66; 2000 Trade Payables up RM 853.66.
- **Log:** `erp.scanned_posted` with the record number.
- **Kit check:** Run.

## D6. Upload an expense receipt

- **Before you start:** company **Binaan Kedondong Gelam** (`co3`); file `co3-case-rcpt-01`.
- **Steps:** upload, review, submit, approve.
- **Screen:** a receipt with the printed merchant and total, under Purchases, Expense receipts.
- **Ledger:** changes only when posted, and only by the printed total.
- **Log:** the same steps as D2 to D4.
- **Kit check:** Not run.

## D7. Raise a sales invoice

- **Before you start:** signed in as `co1-acct-1`.
- **Steps:** Sales, create an invoice for an existing customer with one line; submit; sign in as `co1-admin-1`,
  approve and issue it.
- **Screen:** the invoice is listed as issued with its number.
- **Ledger:** Trade Receivables up by the total; the sales account up by the same before tax.
- **Log:** each step with the person who did it; the person who raised it is not the one who approved it.
- **Kit check:** Not run.
