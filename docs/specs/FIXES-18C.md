# FIXES-18C · Backend fixes before user testing

**Status: items 2, 3 and 5 to 8 built 24 and 25 December 2026 on `origin/features` at `c180a55`. Items 1 and 4 wait for the coordinator's answer on their rules. No migration. No lane was switched on.**

The package is the coordinator's brief for round 18, "fixes C": eight follow-ups from rounds 15 to 17, in order, each with
a test that fails on `features` first.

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

## 5. An email that failed five times was stuck

`POST /api/agents/intake/retry`, for a company admin only, gives each stuck message of that company one more try.
Every call writes `intake.retry_requested` to the audit log with the number of messages.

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
