# Bank and matching

Company: **Binaan Kedondong Gelam** (`co3`). B1 to B5 are one run, in order, on a freshly reset company. The
statement is [co3-2026-09-SAMPLE.csv](../statements/co3-2026-09-SAMPLE.csv), made up for this kit.

## B1. Import a statement

- **Before you start:** signed in as `co3-acct-1`; August is already loaded.
- **Steps:** Bank, Bank accounts, import a statement for account BTB 0111; map Date, Transaction Details,
  Reference, Withdrawal and Deposit; date order day, month, year; currency MYR; confirm the preview.
- **Screen:** four lines. One (RM 16,547.68) has a suggested match.
- **Ledger:** no change.
- **Log:** `bank.import_confirmed` with 4 rows and 1 candidate.
- **Kit check:** Run.

## B2. Confirm a match by reference and post the payment

- **Before you start:** B1 done; sign in as `co3-admin-1` (a company admin).
- **Steps:** open the RM 16,547.68 line (reference MP-06372); check the bill; **Confirm and post**.
- **Screen:** the line shows as matched.
- **Ledger:** 1010 Bank down RM 16,547.68; 2000 Trade Payables down RM 16,547.68.
- **Log:** `bank.match_confirmed`, then `ledger.supplier_payment_posted`.
- **Kit check:** Run.

## B3. One payment for several bills

- **Before you start:** B1 done, as a company admin.
- **Steps:** open the RM 46,756.59 line; **Match to several**; choose bills SB-05411 (RM 26,629.56) and PM-02311
  (RM 20,127.03); save; then **Post payment to ledger**.
- **Screen:** allocated RM 46,756.59, nothing remaining, line matched.
- **Ledger:** no change when saved; on posting, 1010 Bank down and 2000 Trade Payables down RM 46,756.59.
- **Log:** `bank.match_many`, then `ledger.supplier_payment_posted`.
- **Kit check:** Run.

## B4. Part payment

- **Before you start:** B1 done.
- **Steps:** open the RM 3,000.00 line; **Match to several**; choose bill RM-02131 (RM 6,411.31) and allocate
  3,000.00; save; post the payment.
- **Screen:** the line is matched; the bill still shows RM 3,411.31 open.
- **Ledger:** 1010 Bank down and 2000 Trade Payables down RM 3,000.00, on posting.
- **Log:** `bank.match_many`, then `ledger.supplier_payment_posted`.
- **Kit check:** Run up to saving the match. Posting this line was not run.

## B5. Code a bank charge

- **Before you start:** B1 done, as a company admin.
- **Steps:** open the RM 10.00 SERVICE CHARGE line; record it as an expense to 6230 Bank Charges.
- **Screen:** the line is matched and a money-out document is shown.
- **Ledger:** 6230 Bank Charges up RM 10.00; 1010 Bank down RM 10.00.
- **Log:** `erp.document_posted`, then `bank.expense_recorded`.
- **Kit check:** Run.

## B6. Money in from a customer

- **Before you start:** the company loaded (`co3`).
- **Steps:** Bank, Money in; open the RM 81,865.66 deposit of 1 August 2026. Under **Already recorded as a payment**,
  press **Find payments**, choose receipt RV-0066 and press **Confirm match**.
- **Screen:** the receipt is offered: RV-0066, which already settled invoice INV-2606-0005. The invoice is not
  offered, because nothing is open on it. No match is suggested by itself; the person searches.
- **Ledger:** no change. The receipt was posted already.
- **Log:** `bank.match_recorded_document`.
- **Kit check:** Run.
