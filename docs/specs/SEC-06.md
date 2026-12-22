# SEC-06 · Bank-detail change hold

Built by Claude Opus 5.6 at high effort (Claude Code).

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`)

**SEC-06 · Bank-detail change hold** (M, risk: medium; **new, approved 17 December**)
- Goal and tier: a bill whose payee account differs from that supplier's earlier approved bills cannot be
  approved on the document alone (12.1, 12.4). It holds tier 3 approvals as well as every lane.
- Touches: one migration for a call-back record, with the schema file (after MAIL-02, 9.8); the review
  decision in `services/routes/documents/routes.py` (after MAIL-02); `services/agents/actions/documents.py`
  (after AG-06); new `services/controls/payee_check.py`; new `services/routes/agents/payee.py`; new
  `tests/integration/test_payee_check_postgres.py`.
- Needs: AG-06 and MAIL-02. Alone on the schema file.
- Done when: the existing changed-account check in Fraud Shield, read unchanged, runs for every bill
  whether or not `AI_ASSIST` is on; a hit holds approval for people, in the single and the bulk decision,
  and for every lane; the refusal carries a reason code and the request ID; the hold lifts only when a
  person records a call-back: who called, the number used, the time, who answered and the result. The
  number must be chosen from the supplier's contact details as they stood before the document arrived,
  never typed from the document or the email. The record is append-only. A company can switch the hold off,
  and that switch is logged.
- Measure: a bill with a changed account cannot be approved through any route in a test; the lanes' facts
  fail on it; the call-back rate is reported, as ACCA advises `[189]`.
- Limits: a supplier's first bill has no earlier account to compare, and the existing new-supplier flag
  covers large first bills only. Until the form is added to FE-02 (proposed, 12.6), the call-back is
  recorded through the API only.

The coordinator's brief (round 13) added the role-matrix rows and this file to the Touches list, and allowed the
smallest edit elsewhere when the package needs it.

## Every way a bill is approved today

All of them end in `_decide_document_review` (`services/routes/documents/routes.py`), where the hold is.

| Path | What a held bill gets |
|---|---|
| `POST /api/documents/{id}/review/decision` | 409 with `code`, `message`, `requestId` |
| `POST /api/documents/review/bulk-decision` | that item: `ok: false`, `reason` (text), `code`, `requestId` |
| `POST /api/review/bulk-approve` (review lanes, with or without saving to records) | that item skipped: `reason.code`, `reason.message`, `reason.details.requestId` |
| Action `document.approve_under_policy` | the run fails; the stored text holds the code and the request ID |
| Action `document.approve_and_post` | refused when proposed (the dry run) and again when run |

The demo seeds approve through the first route. Not approvals: saving to records and `document.post_bill` need an
earlier approval, and `undo_approval` withdraws one. A bill typed into the ERP and a manual journal have no printed
document, so there is no account to compare.

## Scope

| File | Change |
|---|---|
| `services/controls/payee_check.py` (and the package's `__init__.py`) | The hold, the call-back, the switch and the report |
| `services/routes/agents/payee.py` | Five routes under `/api/agents/payee` (found by the agents router; no mounting edit) |
| `services/routes/documents/routes.py` | One call in the approval; the bulk result keeps the code and the request ID |
| `services/agents/actions/documents.py` | The dry run of approve and post checks the hold; an agent never posts such a bill; the code is kept |
| `database/migrations/20261223_payee_call_backs.sql` and the schema file | Three append-only tables, their guards, two triggers that log supplier phone numbers |
| `security/role_matrix/agents.payee.toml` | The five routes' rows |
| `tests/integration/test_payee_check_postgres.py` | 28 tests |
| **Outside Touches:** `services/routes/review/lanes.py` | Three lines. This route turned every 409 into "wrong status" and dropped the code and the request ID |
| **Outside Touches:** `tests/integration/test_receipt_review_workflow.py` | This test builds its own cut-down tables. It gets the columns and tables Fraud Shield reads, which every approval now needs |

`services/insights/fraud.py` is unchanged.

## Decisions

1. **The check runs inside the approval, under the document's lock.** Recording a call-back takes the same lock, so an
   approval sees a call-back entirely or not at all. A lock per company also stops two first bills of one supplier,
   with different accounts, from both passing.
2. **A call-back counts for one document and one account.** It stores a one-way key of the company, supplier and
   account, and the last four digits. Changing the account or the supplier on the bill needs a new call.
3. **The newest result decides.** `confirmed` lifts the hold; a later `not_confirmed` or `no_answer` puts it back.
4. **An agent is always held** on a changed account, whatever the call-back or the switch says. It also never posts
   such a bill after a person approved it.
5. **The number is an id, never text.** `supplier_phone_log` records every number a supplier or its contacts have had,
   and since when; two triggers write it. The request has no field for a number. The database copies the number from
   the log and checks its date again.
6. **"Arrived" is the earliest sign of the file:** any upload of the same file, or the email that carried it. An email
   held for days does not make a newer number count.
7. **Numbers on file at the migration** are dated by the row's last change, the latest moment they could have been
   entered. A supplier edited after a pending bill arrived offers no number for that bill.
8. **If the check cannot include the bill, it is refused** (`PAYEE_CHECK_UNAVAILABLE`). Fraud Shield reads a
   company's newest 3,000 documents.
9. **Roles.** An accountant (own or assigned documents) or a local admin records a call, and may also be the approver; only a local admin switches
   the hold, with a reason. The plan says nobody checked who may record a call-back, so this is for Jonathan to confirm.
10. **The switch is append-only and in the audit log.** No row means on. A flagged bill approved while it is off
    leaves its own audit row.
11. **The report** counts a bill when it waits with a changed account, has a call-back, or was approved while the hold
    was off. The flag is not read for approved bills: approving a new account makes the older ones look changed.

Reason codes: `PAYEE_ACCOUNT_HELD`, `PAYEE_CHECK_UNAVAILABLE`, `PAYEE_NOT_HELD`, `PAYEE_DOCUMENT_CHANGED`,
`PAYEE_NUMBER_NOT_ON_FILE`, `PAYEE_CALL_TIME`, `PAYEE_ANSWERED_BY`, `PAYEE_HOLD_UNCHANGED`, `PAYEE_INVALID`,
`PAYEE_DOCUMENT_NOT_FOUND`, and the existing `AGENT_POLICY_ROLE` (wrong role) and `SUPER_ADMIN_NOT_ALLOWED`.

## Limits and risks

- **Earlier accounts may be unreadable on the hosted server.** When no extracted field holds the account, Fraud Shield
  reads it from the private OCR file on the server's disk. `render.yaml` declares no disk, so a restart may lose those
  files; the check then finds nothing to compare and does not hold. This is read from the code, not tested on the
  host. Storing the account's key when a bill is approved would close it.
- **A supplier with no earlier number cannot be called back.** The bill can be returned or rejected, or a local admin
  switches the hold off for the whole company.
- A supplier's first bill, and one whose account is not read, have nothing to compare.
- The check uses the bill's current values. A person who corrects the account or the supplier's name changes what is
  compared. Corrections are logged.
- A lane may refuse to post an older bill once the supplier's new account is approved. A person can post it.

## How it was checked

PostgreSQL 18 on this laptop (CI: 16), synthetic data, no model. "Base" is `origin/features` at 5874265, run the same way.

| Check | Result |
|---|---|
| `pytest tests/integration/test_payee_check_postgres.py` | 28 passed |
| Scenario set, `python -m evaluation.agents.runner --size uat --companies co2,co3,co4 --runs 1` | 89/89 cases pass |
| Its test file, `tests/integration/test_agent_scenarios_postgres.py` (replays co4 twice) | 5 passed |
| Attack set, `tests/security/test_agent_attacks.py` (requires 0 successes) | 29 passed |
| `tests/unit/agents` | 384 passed, the same as base |
| Role matrix and company isolation | passed |
| Document actions, UAT D5-D7, set aside, review fixes, reread, kind choice, controls facts, Fraud Shield, supplier link, contacts, agent schema, audit log, ERP schema, platform hold, email intake, idempotency, world seed, demo re-image, company packs, KNT books | passed, the same as base |
| Review lanes and senior review | 5 failures, the same names as base, all in `.github/known-test-failures.txt` |
| Other unit tests | no failing name that base does not have |
| Backup and restore drill, run on its own | 10 passed. In parallel, this branch and the base saw each other's databases and failed |
| CI, whole suite, on c630088, before the receipt fix | 4,537 passed, 1 failed: the receipt test in the scope table, now fixed (4 passed) |
| Ruff on the new and changed files | clean; `documents/routes.py` and `lanes.py` keep the 33 findings they had |
| Time of one check with 3,000 bills of one supplier (accounts in extracted fields, no OCR files read) | about 0.17 s |
| Mypy on `payee_check.py`, `payee.py`, `actions/documents.py` | clean |

What the 28 tests prove:
- the measure: with `AI_ASSIST` off and on, each path in the table above refuses the bill and leaves it undecided, and
  the request IDs of the bulk refusals are in the server log; the lanes' fact `no_flags` fails with `FS-BANK-CHANGE`;
- the call-back: only `confirmed` lifts, the newest decides, another account or bill needs its own call, and a number
  that is typed, added later, removed or another company's is refused;
- at the same moment: an approval waits for a call-back being recorded and follows its result, and two first bills with
  different accounts are not both approved;
- the records refuse UPDATE, DELETE and TRUNCATE, and the migration runs twice without changing a row.

Two mistakes the tests caught: the report counted a supplier's older bills as changed, and the wrong-role answer used a
code the role matrix test did not know.

## Not tested

- The hosted server, the live database, a real document, a live model or an email. Nothing was deployed.
- The migration's time on a large supplier table. It gives up after 5 seconds if it cannot get a lock.
- The OCR memory peak: this package reads no document.
- No screen exists for the call-back or the switch.

## Follow-ups (not in this diff)

- FE-02: the call-back form, the reason on a held bill, and the hold in the ready lane, which still lists such a bill.
- Store the account's key at approval (see the first risk).
- `services/admin/knt_reset.py` does not know the new tables, so resetting a demo company that has call-backs should
  fail and roll back. Read from the code, not run.
- SEC-05: an alert when the hold is switched off. RBAC-05: a fresh code for that switch.
