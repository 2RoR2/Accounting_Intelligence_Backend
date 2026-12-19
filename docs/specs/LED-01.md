# LED-01 · Scanned receipts can be posted

## Package text (agreed plan, section 9)

- Goal and tier: give receipts a posting path. Moves no tier by itself. The `receipt.small` lane needs it,
  because today the scanned posting path refuses anything but an invoice, bill or credit note (verified).
- Touches: `services/routes/erp/posting.py` (new `plan_for_receipt`) and `services/routes/erp/documents.py`
  (the scanned posting path accepts an approved receipt).
- Needs: nothing. Parallel with everything. No schema change: the account the receipt was paid from is an
  argument the caller supplies, so nothing is added to `erp_posting_accounts`.
- Done when: an approved receipt posts once, as a debit to the expense account, a debit of the printed tax to
  the input-tax account when tax is printed, and a credit to the paid-from account, which must be an asset or
  a liability account; no tax is calculated; MYR only; the period lock and the idempotency key work as for
  bills; a receipt is never credited to accounts payable; existing posting tests pass unchanged. The API
  takes the paid-from account as a field; the screen for it comes with FE-02.
- Measure: new tests for cash, for printed tax and for a closed period.

New test file (allowed by the definition of done): `tests/integration/test_receipt_posting_postgres.py`.

## The posting rule

A scanned receipt is a purchase that was paid on the spot, so it never creates a payable. For an approved
receipt with total `T` and printed tax `X`:

| Line | Account | Debit | Credit |
|---|---|---|---|
| 1 | Expense account | `T - X` | |
| 2 | Input-tax account (`tax_input`), only when `X > 0` | `X` | |
| 3 | Paid-from account (supplied by the caller) | | `T` |

- **Expense account**: the same choice the scanned bill path makes, in the same order: the `accountId` the
  caller sends; else the latest coding decision on the record; else the supplier's default expense account;
  else the company's `expense` posting account (code 5000). The code that chooses it is moved out of
  `plan_for_scanned` into one helper that both plans call, so bills choose exactly as before.
- **Tax**: the `tax_amount` printed on the receipt, as read and approved. Nothing is calculated. A negative tax,
  or a tax that is not smaller than the total, is treated as no tax, as for bills.
- **Paid-from account**: a new field, `paidFromAccountId`, on the scanned post request (and an optional query
  parameter of the same name on the post preview). It must be an active ledger account of the company, of type
  asset or liability (cash in hand, a bank account, a credit card or a director's account). It may not be one
  of the company's control or tax posting accounts: payable, receivable, input tax or output tax. That is how
  "never credited to accounts payable" is kept: the payable account is refused by purpose, whatever code the
  company gave it.
- **Currency**: MYR only, as for every scanned posting (409 otherwise).
- **Date**: the journal date the caller sends, else the receipt's date (`invoice_date`).

## What blocks a receipt from posting

All of these leave nothing written:

| Case | Answer |
|---|---|
| Not the current approved record | 409, as for bills |
| A set-aside document | the existing set-aside refusal |
| A sales receipt (`accounts_receivable`), or one where the company is the seller | 409, the existing captured-sales refusal |
| No `paidFromAccountId` | 422 "Choose the account the receipt was paid from." |
| Paid-from account inactive, another company's, or not an asset or liability | 422 |
| Paid-from account is the payable, receivable, input-tax or output-tax account | 422 |
| Total not positive | 422 |
| Not MYR | 409 |
| A ready typed bill already records the same supplier and number | 409, the existing typed-copy refusal |
| No accounting period covers the date, or the period is closed | 409, the existing period refusal |
| The preview changed since `expectedPlanHash` was taken | 409, as for bills |
| `paidFromAccountId` sent for an invoice, bill or credit note | 422 (the field means nothing there) |

## Reuse

Nothing new is written for the ledger. The receipt goes through `_post_scanned_record`, as bills do:

- `_load_scanned_record` with a row lock, then `_require_scanned_postable`, which now also accepts the kind
  `receipt`.
- `_prepare_scanned_post`: the MYR check, the typed-copy check, the date, then `plan_for_receipt` instead of
  `plan_for_scanned` when the kind is `receipt`.
- `posting.post_plan` → `open_period` → `record_journal`: the period lock (an accounting period that is not
  `open` refuses), the balanced-journal check, the append-only ledger and the idempotency key. The database
  trigger `trg_ledger_journal_guard` checks the balance again at commit.
- The idempotency key is the one `scanned_key` already gives an accounts-payable record:
  `supplier-bill:<record>:revision:<n>`. Keeping it matters: the older route
  `POST /api/ledger/journals/from-supplier-bill/{record}` still accepts any accounts-payable record, receipts
  included, and uses that key. Sharing it means a receipt posts once across both paths, and the first journal
  wins. `scanned_posted_journal` (by source document) also returns the earlier journal before any key is tried.
- The bulk post (`POST /api/erp/scanned/post-bulk`) sends no paid-from account, so a receipt in a bulk post
  is refused with the 422 reason and the others carry on.

On locks: migration 019 locks bank rows inside a completed bank reconciliation period. A receipt posting
writes no bank row, so the lock that applies to it is the accounting-period lock in `open_period` and
`record_journal`, the same as for bills. A closed period refuses the post with 409.

## How a posted receipt shows in the audit log

One `audit_logs` row, written in the same transaction as the journal, only when a journal was written (a
repeated request writes nothing):

- action `erp.scanned_posted` (the action bills use, so existing audit filters find it);
- resource: the record id;
- details: `journalId`, `recordCode`, and for a receipt also `kind: "receipt"` and `paidFromAccountId`.

The journal itself has `source_type = 'document'`, `source_id` = the document id, and the description
`Scanned receipt <number>`, so the lookups that go by source document (posted-state, trace) find it.

## Decisions made while building

1. **Same endpoint, one new field.** `POST /api/erp/scanned/{record}/post` takes `paidFromAccountId`; no new
   route. Only a local admin posts, as for bills (`POST_ROLES`).
2. **The payable account is refused by purpose**, and so are the receivable and the two tax accounts. The
   plan names accounts payable only; crediting the receivable or a tax account with a cash payment is the same
   kind of error, so they are refused too.
3. **The key is shared with the older supplier-bill route** (see Reuse). A distinct `receipt:` key would let
   that route post the same receipt a second time, to accounts payable.
4. **The expense-account choice is shared** with bills through one helper, including the supplier default.
5. **The preview takes the paid-from account as a query parameter**, so the posting screen can show the
   journal and its hash before posting. Without it, the preview of a receipt shows the 422 reason as its
   `problem`.

## Left for other packages (follow-ups)

- **Older supplier-bill route** (`services/routes/accounting/routes.py`, outside Touches): it still accepts
  an accounts-payable receipt and credits accounts payable with the full total and no tax line. With the
  shared key, whichever path posts first wins. It should refuse the kind `receipt`.
- **"To post" list** (`services/routes/home/lanes.py`, `records_to_post`, outside Touches): it leaves out
  receipts on purpose ("an approved expense receipt is kept as a record and never waits here"), and the close
  check `records_posted` uses it. Adding receipts there would make every unposted receipt block a month's
  close. That is a product decision for Jonathan, best taken with AG-30 (`receipt.small`).
- **Frontend**: the posting screen needs a paid-from account picker (asset and liability accounts) for a
  receipt, sent as `paidFromAccountId` to the preview and the post. The plan puts that screen in FE-02.
- **Duplicate receipts** (the same receipt scanned twice as two documents) and the bank-line check are later
  packages; LED-01 only makes one record post once.

## Done when

- An approved MYR receipt posts once: expense debit, printed tax to input tax when printed, paid-from credit.
- A second request returns the same journal (`idempotent: true`); the older route returns it too.
- A closed or missing period refuses with 409; no journal is written.
- No paid-from account, a payable account, an income or expense account, or another company's account: 422.
- Company B cannot preview or post company A's receipt (404).
- The existing scanned-posting tests pass unchanged; the trial balance still balances.

## How it was checked

19 December 2026, on a throwaway local PostgreSQL 18 (loopback, its own cluster), with Python 3.13 and a venv
installed from `requirements-dev.lock` with `--require-hashes`. Base: `origin/features` 49ad330.

- **New file** `tests/integration/test_receipt_posting_postgres.py`: 9 passed.
  - With the two source files reverted to the base, 8 of the 9 fail. The company-B test also passes on the base,
    as it should.
  - Measure: cash, printed tax and closed period each have their own test.
- **Existing Postgres tests on the same database**: 121 passed, 1 xfailed. The xfail is SEC-03's strict xfail
  for the records/metadata gap. The run covered:
  - scanned and typed posting: `test_erp_documents_postgres`;
  - the SEC-03 company-isolation route walk;
  - financial reports, including the trial balance;
  - the company-pack seed and tally;
  - account suggestions, the H2 and P1 fixes, Plan M sales and the statement of account;
  - UAT D5–D7 and trace search.
- **Full suite without a database**, run the same way on both sides: 124 failed / 2999 passed on both.
  - The failing test names are the same 95, so none is new.
  - The branch has 9 more skips: the new tests, which need a database.
- **Ruff** on the touched files: 33 findings on the base and 33 now, all of them older. The new test file is
  clean.
