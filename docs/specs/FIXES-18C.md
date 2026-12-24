# FIXES-18C · Backend fixes before user testing

**Status: built 24 and 25 December 2026 on `origin/features` at `c180a55`. No migration. No lane was switched on.**

The package is the coordinator's brief for round 18, "fixes C": eight follow-ups from rounds 15 to 17, in order, each with
a test that fails on `features` first.

## 1. Two close checks counted entries the reports leave out

The brief names the books-balance strip. The strip was right already: `books_balance.py` uses the reports' rule
(`financial.POSTED_JOURNALS`) on both sides and says how many entries it left out. A test now holds it to that.
`checks._ledger_balances` feeds two other checks, both of which can block a month-end sign-off, and there the fault was
real: a foreign entry was added in as if it were ringgit.

- **`bank_cash_positive`** counts ringgit only, through the balance sheet's own query. An account with no entries is
  still listed at zero.
- **`suspense_empty`** also counts ringgit only, but an account stays open while its entries in any other currency do not
  net to zero. That amount is shown in its own currency. Currencies are never added together. An entry and its reversal
  net to zero.
- Both say how many entries were left out, on a pass and on a fail. No journal was changed.

## 2. A reversed scanned bill could still be paid

A payment, a payment voucher or a supplier credit note could be set against a scanned bill whose posting had been reversed.
`POST` of such a document now answers 409 in plain words, before anything is written. It uses the rule FIXES-17A1 added
for matching (`services/bank/payable.py`).

- A bill reversed and then posted again can be paid. So can an approved bill that was never posted, as before.
- Saving a draft and voiding stay allowed; the check is where the document is made ready.
- The scanned records are locked before the check, so a reversal at the same moment is either seen or waits.

## 3. Two mail actions locked in opposite orders

`filing.receive` took the company's mail lock and then the agent log's lock; `filing.release` took them the other way
round. A two-connection test showed PostgreSQL stopping one of them with a deadlock.

`receive` still checks a message under the company lock alone. Only when the message must be held does it give that lock
back, take the agent log's lock, take the company lock again and repeat the checks. The company's agents therefore do not
wait while ordinary mail is stored, which was the worry in FIXES-17A2.

## 4. Accepting mail from more senders needs a fresh code

- **When.** Only when the new mode accepts a kind of sender that the mode in force does not: today, from staff only to
  staff and known suppliers. Never for narrowing or for the mode already set. It follows `FRESH_CODE_REQUIRED`, which is
  off by default, as the lanes do.
- **Where.** The route passes the check in, and `filing.set_mode` itself refuses a widening that comes with none
  (`INTAKE_MODE_CODE_REQUIRED`). The check comes before the first write, so a refusal leaves no action, event or notice.
- **Locks.** The agent log's lock, then the company's, as in item 3. The mode is read after them, so two changes at once
  send one notice.
- **Notices.** The company's other active local admins get one in the app when the mode really changes, either way. No
  email.
- **The frontend** calls this route nowhere (its whole tree at `origin/features` was searched).

**A person's proposal and the "never" ceiling.** An agent cannot propose this action at all. A person can. The policy
normally stores that proposal as `never`, and `runner.decide` refuses to approve it. But `policy.decide` answers before it
reaches the ceiling when the policy cannot be read, or when the company or an agent is stopped or a daily batch is
missing or overdue. The proposal is then stored as tier 3, and another admin can approve it. On `features` a test
widened the mode that way. No route or service makes such a proposal today. With this change the action fails and the
mode stays as it was. The same holds for any other `config` action, so the order in `policy.decide` is worth its own
fix; it is not changed here.

## 5. An email that failed five times was stuck

`POST /api/agents/intake/retry`, for a company admin only, gives each stuck message of that company one more try.
Every call writes `intake.retry_requested` to the audit log with the number of messages.

- **Who and how often:** any local admin of the company, with no daily limit. A second call before the next hourly mail run
  finds nothing stuck, so in practice it is at most one try an hour.
- One call is one try: a message that fails again is stuck again.
- The route files nothing itself. The next mail run does, and it recognises a message it has stored already, so the same
  message arriving twice is stored once.
- A failed message with no known company cannot be reached by a company admin, because it belongs to no company.

## 6. A statement could run with no time limit

The limit of SEC-04 was set by the cursor, before the first statement. `with db.transaction():` on an idle connection
sends its `BEGIN` another way, so the limit was not set. This was live code: `services/agents/jobs/security_digest.py` and
`services/agents/playbooks/bank.py` begin like that.

`database/connection.py` now opens a connection class that sets the limit in `transaction()` as well, and named cursors
do too. One case is left: a single statement on an autocommit connection, which `connect()` never makes.

## 7. Tests that failed on some computers

The brief says these pass in CI. Ten of them did not run there: they were on `.github/known-test-failures.txt`, which CI
skips. Their lines are deleted, with three more that the same fixes repaired in `test_processing_attempts.py`.

| Tests | Cause | Fix |
|---|---|---|
| `test_schema_remediation`, startup (2, not on the list) | `APP_ENV` is unset without a `.env`; CI sets it | The tests set it |
| the same file, admin command (2) | `manage.py` moved to `services/admin/` | Import it from there |
| the same file, migration (1) | The separate file was folded into the schema file | Check the same statement there |
| the same file, uploads (5), and `test_processing_attempts` (3) | A renamed test, a patch on the wrong module, a missing column in the stand-in database, and the fixture's own waiting job | Each corrected |
| `test_senior_review_postgres` (2) | The inbox uses today's month; the books are for November 2026 | The test fixes today's date |
| `test_agent_actions_postgres` (2) | See below | The test sets the lanes it needs |
| `test_ocr_child` | Two test runs in one checkout shared `.pytest-tmp`; the second emptied it under the first | Each run has its own folder in it |

- **`test_agent_actions`:** the tests replace the action registry. Run alone, the app's real lanes could not be read against
  it, so the policy failed to load and the tests expected exactly that failure ("policy unavailable"). After another agent
  file the lanes were already read, and the right answer came back. The tests now give the registry no lanes and expect the
  real answers: `no_lane` for a proposal, and `never` for a configuration action, which is stricter than before.
- **Migration test:** it now looks at the one statement that adds `content_revision`, and also requires `IF NOT EXISTS`.
- **`test_ocr_child`:** reproduced by starting a second run nine seconds after the first; it fails with `FileNotFoundError`.
  With separate folders the same overlap passes. No other cause was seen, so a pure timing failure is not ruled out.
  A passing run removes its folder. What a failed run leaves is removed after a day.

## 8. Small

- `ai/manifests` and `ai/annotations` are checked out with Unix line endings everywhere.
- Dependabot watches the base images of both Dockerfiles, weekly, into `features`. New Python versions and new major
  PostgreSQL versions are not proposed, because Render, CI and Neon run the present ones. **Recommended default, for the owner
  to confirm.**
- The README and the runbook link the staging guide, OPS-01 (`OPS-01-staging.md`) and OPS-05.
- `FIXES-17A2.md` now records two rules Jonathan confirmed on 24 December 2026.

## How it was checked

Run on Windows against a throwaway local PostgreSQL 18, one or two suites at a time. Each fault had a
test that failed on the old code first. A few new tests hold behaviour that was right already, such as the strip's rule and
an account listed at zero.

- Every changed test file passes, with the close, mail, power-change, agent-action, attack, ERP document and bank match
  suites around them.
- `tests/unit/close/test_board.py::test_a_new_source_is_one_new_file` failed once in four runs and passes alone. It
  imports a file it has just written, and Python can miss a file that new. Not changed here.
- Ruff: no new finding compared with `c180a55` in any file touched.

## Not tested

- The full suite (CI runs it), PostgreSQL 16, a real mailbox, and a hosted database.
- The Dependabot entry on GitHub, which reads it only from the default branch.

## Follow-ups

- `policy.decide` should apply the "never" ceiling before the stops (item 4).
- `test_board.py` should call `importlib.invalidate_caches()` after writing its file.
