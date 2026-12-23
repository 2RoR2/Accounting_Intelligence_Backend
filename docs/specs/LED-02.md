# LED-02: Books-balance checks

Plan round 16. Backend only; the strip on the screen is FE-14.

## Package

> - Goal and tier: five checks of the books against themselves, each a query that returns both sides. It reads only. Moves no tier.
> - Done when: for a company and a period the route returns five checks, each with its two figures and one of three states: "balances", "differs", or "cannot be checked yet" with the reason. The five: debits equal credits; the payables control account equals the open supplier bills; the receivables control account equals the open customer invoices; the bank account in the ledger equals the statement balance plus or minus the unmatched lines; the period opens where the last one closed. It reuses the sums of the tally command and of the close checks, and edits neither file. An accountant and a local admin read it for their own company only.
> - Measure: all five hold on the three world companies, and each of five planted errors turns exactly one check to "differs".

## What was built

| Part | File |
|---|---|
| The five checks | `services/close/books_balance.py` |
| `GET /api/close/{period}/books-balance` | `services/routes/close/books_balance.py`, registered in `services/routes/registry.py` |
| Role matrix row | `security/role_matrix/close.books_balance.toml` |
| Tests | `tests/integration/test_books_balance_postgres.py` |

There is no schema change, and nothing is written. `services/admin/company_tally.py` and `services/close/checks.py` are
not edited.

### Answer

`{period, asOf, currency: "MYR", checks: [...]}`. `period` is as in the close assistant. Each check has:

| Field | Meaning |
|---|---|
| `key` | `debits-equal-credits`, `payables-control`, `receivables-control`, `bank-balance`, `opening-continuity` |
| `title` | The check in words |
| `state` | `balances`, `differs` or `cannot be checked yet` |
| `figures` | Two `{label, amount}`. Both amounts are `null` when it cannot be checked |
| `difference` | The sum of the differences line by line, so two accounts never offset each other; `null` when it cannot be checked |
| `reason` | Why it cannot be checked, else `null` |
| `hint` | What may explain a difference, else `null`. Not `reason`, which only means evidence is missing. Set today for the continuity books line |
| `note` | What the sums leave out or do not cover, else `null` |
| `lines` | Bank and continuity only: one comparison per account, each with `bankAccountRef`, `label`, `state`, `reason`, `hint` and `figures` |

A check differs when any line differs; else it cannot be checked when any line cannot; else it balances. When a check
differs and another of its lines cannot be checked, the two figures cover the lines that can.

A period code or a `YYYY-MM` month is accepted (404 or 422 otherwise). Refusals: 401 signed out;
`SUPER_ADMIN_NOT_ALLOWED` (403), with or without a support session.

### How each side is worked out

| Check | Left | Right | Cannot be checked when |
|---|---|---|---|
| Debits equal credits | Net debit balances at the period's end | Net credit balances | Nothing is posted by then |
| Payables | The payables posting account, credit minus debit | `_ageing(..., "payables")` total | No payables account is set, or nothing is posted to it and nothing is open |
| Receivables | The receivables posting account, debit minus credit | `_ageing(..., "receivables")` total | As above |
| Bank, per statement account | Ledger balance | Statement closing balance, plus book entries not on it, minus statement lines not in the books (`report_pack.bank_reconciliation`) | No statement; no reconciliation ends on the period's last day; two statement accounts book to one ledger account; a statement line has no date or amount, or is not in ringgit; a ledger bank account holds money and has no statement |
| Opening, per statement account, statement | Closing balance of the reconciliation that ends the day before the period | Opening balance of the reconciliation that starts with the period | The last period is not closed, or either reconciliation is missing |
| Opening, per statement account, books | Book balance a person entered in that last reconciliation | What the ledger says today about that same day | The last period is not closed |

The book balance is not worked out or frozen by the system. A person types it when creating the reconciliation
(`create_reconciliation_period` in `services/routes/bank/routes.py`) and no route edits it afterwards. So the books line
can differ for two reasons, and its `hint` names both: an entry was dated into that month later, or the figure was typed
wrongly or before the month's last postings.

## Decisions (recommended default, for the owner to confirm)

1. **What shows where the last period closed.** No closing snapshot of the books exists, and comparing the ledger with
   itself cannot find an error. The one saved, independent record is the bank reconciliation, so it is used when it is
   signed off as completed **or** its month's accounting period is closed. An open reconciliation of an open month does
   not count. So continuity is checked for bank accounts only, and `note` says so. A snapshot of every account at
   sign-off would be a separate package with a table of its own.
2. **Which three companies.** The demo packs TKK, EHB and CDA: three months each, September closed, a reconciliation per
   month. The one-month world companies `co1`, `co3` and `co10` are not used: they have no reconciliation and no earlier
   month.
3. **More than one bank account.** One check, one line per account.
4. **Registration outside "Touches".** Approved: without the lines in `services/routes/registry.py` the route does not
   exist.

Also decided while building:

- **Other currencies.** Every sum is the reports' own, so entries in another currency are left out of **both** sides, as
  in the balance sheet and the ageing report, and `note` says how many posted entries. The close checks
  (`services/close/checks.py`) count them at face value, so their bank figure can differ from this one for that reason
  alone. A supplier bill in another currency posted by the older route (no currency check) is left out here the same way.
- **The statement must reach the period's end.** A reconciliation that stops earlier does not prove the last days, so
  the bank check says the date it reaches instead of comparing.
- **What honestly differs.** A payment not allocated to any bill or invoice, or an overpayment, leaves the control
  account unequal to the open items. That is shown as "differs"; the close check `contact_balances` names the contacts.

## Measure

On the three demo companies (`tests/integration/test_books_balance_postgres.py`):

| Month | Debits | Payables | Receivables | Bank | Opening |
|---|---|---|---|---|---|
| September | balances | balances | balances | balances | cannot (no earlier month) |
| October | balances | balances | balances | balances | balances |
| November | balances | balances | balances | cannot (statement stops on 23 November) | cannot (October is not closed) |

In October, each planted error turns exactly one check to "differs": one sen with no other side (debits), a payable with
no bill (payables), a receivable with no invoice (receivables), a wrong statement closing balance (bank), and a wrong
opening balance, saved closing balance or entered book balance (opening).

## Follow-ups

- A wrong book balance cannot be corrected after the reconciliation is created.

## How it was checked

PostgreSQL 16 in a throwaway local container, synthetic data only.

```
python -m pytest tests/integration/test_role_matrix_postgres.py tests/integration/test_books_balance_postgres.py \
  tests/integration/test_company_isolation_postgres.py tests/unit/docs -q -p no:cacheprovider
81 passed, 1 xfailed
```

`ruff check` passes on the new files. `services/routes/registry.py` already fails ruff's import order on `features`; its
order was left as it was.

Not tested: a company with two real bank accounts end to end (only the cases where they cannot be told apart or lack a
statement); a posting made while the route reads (it runs in a repeatable-read, read-only transaction); speed on large
books; the hosted database; a screen (FE-14).
