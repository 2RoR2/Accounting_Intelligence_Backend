# FIXES-17A1 · Money and matching: four faults

**Status: built, 24 December 2026, on `origin/features` at `19d27a8`. No lane is on, and none was switched on.**
Items 5 to 10 are package FIXES-17A2, in its own pull request.

Rule of the package: each item starts with a test that fails on `features`; no migration; existing journals are not
changed.

## 1. A record that is not in ringgit could post at face value

Three routes posted a record's figures without reading its currency: `post_supplier_bill`, `post_customer_invoice` and
`post_document_adjustment` (`services/routes/accounting/routes.py`). A bill of USD 100 became a journal of RM 100. They now
answer 409, "Posting supports MYR only; foreign-currency conversion is not configured.", before anything is written.

Every caller of `record_journal` / `post_journal`:

| Caller | Currency |
|---|---|
| `post_supplier_bill`, `post_customer_invoice`, `post_document_adjustment` | **checked now** |
| Supplier payment and matched bank payment (`_post_settlement_payment`) | already checked, line and bill |
| Typed documents and bank expenses (`erp/documents.py`) | already checked |
| Approved scanned bills, and the bills agent's `document.post_bill` (`_prepare_scanned_post`) | already checked; the agent's playbook checks too |
| Opening balances (`imports/routes.py`) | no check needed: the file has no currency, it is the company's own ledger |
| `POST /api/ledger/journals` | no check needed: a local admin types the ledger figures, which may be an amount already converted |
| Reversals | no check needed: they mirror a journal that exists |

A record with no currency read is refused too, as the posting preview does.

**A difference that stays, described only.** Journals posted before this fix are not changed. For a company that has one
in another currency:

- the reports, and the books-balance checks (`services/close/books_balance.py`), leave it out; the checks say how many
  entries they left out;
- the closing checks that read an account's balance directly (`_ledger_balances` in `services/close/checks.py`) count it at
  face value.

So one closing check can disagree with the balance sheet. Neither side was changed.

## 2. A reversed bill was still offered as a match

`bank.match.unique` already refused a bill whose journal was reversed. Everything else went on offering it: the line's
candidates, the suggestions, the match search and the bank cards of the AI inbox. `bank.match.reference` could confirm it.

**Sales invoices too.** Before this fix a reversed sales invoice behaved the same way for money coming in: offered in all
four places, and confirmed by the reference lane. The tests run in both directions.

One rule now serves all of them, `services/bank/payable.py`: a record can be matched when it has a posted journal, or has
none that was reversed.

| The record | Offered and matched |
|---|---|
| approved, never posted | yes, as before |
| posted | yes |
| reversed | no |
| reversed, then posted again | yes |

- The AI inbox applies the rule inside its one query (`bank_records_by_amount`), not once per record.
- The match lanes read the same records with `reversed_too`. They never match a reversed one, but it still counts as a
  second explanation of a payment of that amount, so the line goes to a person. Leaving it out would have made the lanes
  less strict.

## 3. A retry during a reversal posted the payment twice

"Confirm and post" sent a second time checks that the payment was not reversed. It read the journals without locking
them, so a reversal about to commit was missed and the payment was posted again. Shown with two connections. The journals
are now locked first (`lock_payment_journals`), in the same order as the agent's posting, which shares the function.

## 4. A bank charge could post to an account nobody approved

The stored plan of `bank.record_charge` had the line and the expense account, not the bank side. If the statement's bank
account was linked to another ledger account after the approval was asked for, the charge posted there. The plan now
holds the whole journal. As in `bank.post_matched_payment`, the action compares it again under its locks, and compares
the lines it wrote; a difference undoes everything.

**After deploying:** a charge proposed before this change has an old plan, so approving it answers 409 "What this action
would do has changed". It has to be proposed again.

## How it was checked

| Item | Test | Before | After |
|---|---|---|---|
| 1 | `tests/integration/test_posting_currency_postgres.py` | posted (201) | refused (409) |
| 2 | `tests/integration/test_reversed_bill_match_postgres.py` | 6 of 12 fail: offered in all four places, and confirmed | 12 pass |
| 3 | `test_a_retry_that_meets_a_reversal_does_not_post_the_payment_again` in `test_bank_agent_races_postgres.py` | posted twice | 409 |
| 4 | `tests/integration/test_bank_charge_plan_postgres.py` | posted to the other account | nothing written |

"Before" is `origin/features` at `19d27a8`. The bank, posting, scanned-document, inbox, closing-assistant and agent unit
suites ran on this branch alone, against PostgreSQL 16 on a laptop: 958 passed, none failed. Ruff reports nothing that
`features` does not already have in the changed files.

**Not tested:** the frontend, the hosted server, and the rest of the suite (CI runs it).
