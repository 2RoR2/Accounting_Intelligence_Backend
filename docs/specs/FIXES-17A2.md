# FIXES-17A2 · Agent locks, facts and lanes

**Status: items 5 to 9 and the reversed-bill refusal built, 24 December 2026, on `origin/features` at `2fd9a4c`. Item 10 is a proposal. No lane is
on, and none was switched on.** Items 1 to 4 are in the spec FIXES-17A1.

## 5. A bank run kept its locks from line to line

A run of up to 200 lines was one transaction. It kept the rows of every line it had confirmed, so a person confirming a
match that touched two of its lines could deadlock with it. Each line is now its own transaction
(`services/agents/playbooks/bank.py`). What follows from that:

- The policy, the stops and the usage are read again for each line. A stop waits for the line being worked on, not for
  the whole run, and holds from the next line.
- A line that a person or another run dealt with since the run began is skipped.
- A run that breaks keeps its finished lines. Its `agent_runs` row says `failed`, and the next run takes the rest. If the
  process dies, the row stays `running` until the job's next try marks it `interrupted`.
- The records and stored candidates are still read once, at the start. Before a match is confirmed the lane's own facts
  are read from the database again, as before.

The test of the old deadlock guard in `test_agent_bank_match_unique_postgres.py` expected the person to wait. It now
expects that they do not.

## 6. Rejecting a held message could deadlock with approving it

`filing.reject` locked the message and then the proposal; an approval locks them the other way round. It now rejects the
proposal first, then locks the message and checks it again. The refusals are the same.

**Found, not changed:** `filing.receive` takes the company's intake lock and then the agent log's lock, when it holds a
message. `filing.release` takes them the other way round. A message arriving while someone approves a release could
deadlock. This is read from the code, not shown by a test. The simple fix, taking the log's lock first, would hold up
all of the company's agents while files are stored, so it needs its own decision.

## 7. The facts of lanes that are off were worked out

`gather_facts` now works out only the facts of live and shadow lanes. A paused or unconfirmed lane still counts as in use.

- The reasons a live or shadow lane gives are the same; a test compares them with every fact worked out.
- What does change: a lane that is off reports only that it is off and its limit, with no fact lines. When one lane of an
  action is in use and another is off, the reasons are always those of the lane in use.

One bank run of 200 lines against 200 bills, every lane off, same data, on one laptop:

| Version | Seconds |
|---|---|
| `features` (`19d27a8`) | 22.8 |
| with item 5 only (two runs) | 24.8 and 31.5 |
| with items 5 and 7 | 7.7 |

These are single runs on a busy laptop: the size of the drop is clear, the exact figures are not.

## 8. Evidence before a lane goes live

A local admin could switch any lane live with no evidence at all. `set_lane` now reads the lane's evidence
(`services/agents/evidence.py`) and refuses with `409 AGENT_POLICY_EVIDENCE` and a plain message. No migration, and
nothing in the application skips the check.

The rule agreed with the coordinator:

- **50 checked items** (100 for `receipt.small`) and **no disagreement**. A lane with no outcome rule cannot go live: today
  that is every lane not in `jobs.outcomes.LANE_RULES`, such as `close.step_proven`.
- **Whose.** This company's own outcomes, for shadow proposals written since the lane's count began. A real company
  counts live outcomes only. A demo company counts replay outcomes instead, and the view, the lane's entry and the audit
  row say `replay`. AG-26's payment gate still takes live evidence only, for every company.
- **A disagreement** is a different decision, an agreed posting or match undone later, or the live lane's own bank match
  or payment undone. What people decided since the last nightly run is read too, without writing it.
- **The readers.** A count belongs to the readers in use when it began, for a lane whose facts include `model_unchanged`
  (`bill.prepare` and `bill.known_supplier`). With another reader in use, going live or confirming again is refused
  (`new_reader`); off and then shadow starts a count that includes it. A reader no longer in use is no reason to refuse.
  From live to shadow the lane keeps its count and the count's readers (`evidenceReaders` in its entry), so a new reader's
  bills do not join the old count, and no disagreement is lost. Bank lanes do not look at readers. Found in review.
- **Off, shadow, stops and changed figures always save.** A lane whose figure was changed is out of use (`unconfirmed`)
  until it is confirmed again, which needs the evidence again.
- **A new count** starts when a lane goes from off to shadow. After a disagreement it needs a note. The old number stays
  in the log, the report, the lane's entry and the view. Going from live to shadow keeps the count. Jonathan confirmed
  this on 24 December 2026: after a disagreement a lane goes off, then to shadow, and its count starts from zero with a
  note.
- **Locks.** The evidence is read under the policy lock and the nightly job's own lock (`agent_outcomes:`, now in
  `LOCK_ORDER`), so a disagreement being recorded is waited for and then seen. A person's undo that commits after the
  check is not waited for: the lane is live, and the undo then shows as a disagreement in the view.

Limits: a disagreement about work from before a restart does not count in the new count. A disagreement found while a
lane is live does not switch it off; it shows in the view and refuses the next confirmation. A live lane pauses itself
after two reversals in 30 days (AG-17), not after one; Jonathan confirmed this on 24 December 2026 too.

Tests about other things that need a live lane use `tests/integration/lane_evidence.py` (`proven()`), which answers the
check for them. `evaluation/agents/bank_match_replay.py` does the same in its throwaway local database, because it makes
the first evidence.

## 9. The known-supplier lane and `bank.match.unique` together

`tests/integration/test_bill_then_its_payment_postgres.py`, on made-up books. A bill posts under the first lane and its bank
line is matched under the second. No fault was found.

| Checked | Result |
|---|---|
| Stops of the company, a platform hold, the owner leaving, a missing or overdue batch | both lanes stop |
| A pause of one lane or one agent | that lane stops, the other works |
| Daily items and daily value | each lane has its own; a match does not count as a posting; the value holds to the sen |
| Review sample | the bill is in the next day's batch; the match is not, because the batch covers tier 2 only |
| The bill is reversed before the line is matched | not matched |
| Another bill of the supplier is still waiting for approval | the match goes to a person |

The last row will be common for a supplier who bills often: the match lane acts only when none of their bills is waiting.

## A reversed bill matched from a page opened before the reversal

Asked for after FIXES-17A1 was merged. A1 stopped offering a reversed bill, but three routes still accepted one: confirming
a stored suggestion (`decide_match`), match-many from the search, and an allocation made by hand
(`POST /api/ledger/allocations`). All three now answer 409 with a plain sentence (`refuse_reversed_records` in
`services/bank/payable.py`), for bills and sales invoices.

- Only a new confirmation or allocation is refused. Rejecting, undoing and retrying a confirmed match still work, and so
  does matching a bill that was posted again.
- The bank line, the settlement and its payment journals are locked first, as in A1, and then the bill's own journals, so
  a reversal about to commit is waited for and then seen.
- An allocation by hand is refused for any settlement, not only a bank line's.
- Found, not changed: a payment or payment voucher (`services/routes/erp/documents.py`) can still be allocated to a scanned
  bill that was reversed. It is a different screen with its own rules, so it needs a decision.

## 10. Proposal: a changed bank account that the reader misses raises nothing

**Jonathan decides. No code was written.**

*What happens today.* The check (`fraud.detect_bank_change`, SEC-06) compares the account printed on a bill with the
accounts on the supplier's earlier approved bills. It answers "no finding", the same answer as "the account is the
same", when:

1. no account was read on this bill, though one is printed;
2. no account can be read on any earlier bill. When no field holds it, the check reads the private OCR file on the server's
   disk, and a restart of the hosted server may lose those files;
3. it is the supplier's first bill, or the supplier's name was read differently.

For a person that is a gap in a warning. For the known-supplier lane it means a bill could post with nobody looking.
The lane starts no payment, but the posted bill is what a person later pays.

*What to store.* When a bill is approved, one row in a new append-only table: company, supplier, document, the account's
one-way key and last four digits (as `payee_call_backs` stores them), how it was read (`field`, `ocr` or `person`), or
`none` when no account was found. The check then compares with these rows and no longer needs old files. This needs a
migration. Bills approved earlier are filled in once, where an account can still be read.

*What must be true before the known-supplier lane may go live.*

- The check gives three answers: same, changed, **not known**. A new fact, `payee_account_same`, passes only on "same".
  "Not known" sends the bill to a person, who sees that no account was read.
- The supplier has at least one approved bill with a stored account.
- On the hold-out set, the share of bills with a printed account where the reader finds none is measured and shown. Every
  such bill costs a person's look, so this number decides how useful the lane is.

*The choice.* Suppliers who print no account at all would never pass. Either they always go to a person (recommended: it is
the safe side, and simple), or a person confirms once, for that supplier, that their bills carry no account, and an account
appearing later counts as "changed".

## How it was checked

Against a disposable PostgreSQL 16 on this laptop, with cryptography 50.0.2 from the new lock:

- Each fix has a test that failed on `features` first. For item 8, existing tests of `features` already switched a lane live
  with no evidence at all. For the reversed bill, 12 of the new tests failed before the change.
- The agent, bank, posting, policy, close, email, isolation and role suites pass (more than 1,900 tests, run in parts).
  In `tests/unit/security` ten tests fail, the same ten as on `features` on this laptop: it has no `.env`.
- `ruff` finds nothing that `features` does not already have in the files changed.
- Two tests of `test_agent_actions_postgres.py` fail after the unique match file or `tests/unit/agents` in one
  process, on `features` too. In the usual order they pass.

Not tested: Linux and Python 3.12 (CI does that), the settings screen (it does not show the new `evidence` fields yet), and
speed with a real company's number of outcomes.
