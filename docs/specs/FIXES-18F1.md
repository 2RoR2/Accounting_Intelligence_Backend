# FIXES-18F1 · Backend faults the chain walk found

**Status: items 1, 2, 3, 5 and 6 built 25 December 2026 on `origin/features` at `05134df`. Item 4 waits for fixes E
(PR 190).** No migration.

The package is the coordinator's brief for round 18, "fixes F", section F1. UAT-02 found these on a real local backend.

## 1. A bank row imported into a completed bank period

The database refuses such a row, and nothing turned that refusal into an answer, so the person saw a server error. The
refusal is now a 409 with the database's own sentence: "This bank account period is completed. Reopen it before adding
bank rows to it." Nothing of the import is kept, including rows before the refused one.

The same fault was in the statement file's preview, and in confirming, discarding or replacing a preview that was made
before the period was completed. All answer 409 now.

## 2. A pack that does not agree is not proof

UAT-02 built a pack for co1 whose difference was RM 18,000.00. It said Reviewed, and the close step could be signed on it
without a word. The coordinator agreed these rules on 25 December 2026:

- **A pack is Reviewed only when its difference is exactly 0.00.** Otherwise it says Review pending, with "the pack shows a
  difference of RM 18,000.00" or "the statement balance is not known". The amounts are compared as they are, not rounded.
- **The Close agent cannot complete the step on such a pack**, and nor can a person who approves its proposal: both need
  proof, and a pending pack is none.
- **A person may still sign, with a note.** A real difference can have a known reason. When the newest pack of a bank
  account for the period shows a difference, does not know the statement balance or cannot be read, signing without a note
  answers 409 `CLOSE_NOTE_REQUIRED`. A note of only spaces is none. The note and the reason go in the agent log.
- **The board says so first.** Each step has `noteRequired` and `noteReason`, for the sign dialog (package F2).
- The bank period's own rule for "completed" is unchanged. So is signing with no pack at all, which needs no note.

There is one way to sign a step, `POST /api/agents/close-board/{period}/steps/{step_key}/sign`, and no bulk one. The rule is
in `board.sign`, under it, so another route would keep it too.

**Stored packs.** No stored pack is edited; the table refuses it. The packs that change meaning are those already labelled
Reviewed whose Difference is not 0.00. They keep that label and their files, and a list of packs still shows it, but they
stop counting:

- The board works out what a pack built now would hold. That now says pending, so the stored one no longer matches.
- A step the agent ticked on one goes back to ready the next time the board is read, if its period is still open.
- The note rule reads the difference in the stored workbook, not the label.
- A step a person already signed stays signed. Reviewed packs with 0.00 match as before and still count.

**Where the 18,000.00 comes from.** co1 was seeded in a throwaway database, in both sizes, with the world's own statement
balances. The seed posts the opening as a plain journal, so the report counts it as a book entry missing from the statement:

| Seed | Month end | Difference | With only that entry marked as an opening |
|---|---|---|---|
| demo | 30 June 2026 | 18,000.00 | 0.00 |
| uat | 30 June 2026 | 18,000.00 | 0.00 |
| uat | 31 July 2026 | 18,000.00 | 0.00 |
| uat | 31 August 2026 | 18,000.00 | 0.00 |

Item 4 posts the opening through the opening-balances import, which marks it. Until then a co1 pack says Review pending.

## 3. The "never" ceiling comes first

`policy.decide` answered tier 3 when the policy could not be read, under a stop, and with a daily batch missing or overdue,
before it looked at the ceiling. Tier 3 is a proposal another admin can approve, so a change that is never allowed could be
approved in just those moments. The `never` answer now comes before all of them: every `config` action, and paying or
releasing a payment. The order of everything that ends in tier 3 is unchanged.

Rows already stored as tier 3 keep their tier. `set_mode` still refuses to widen the mailbox without a fresh code when
such a row is approved, and a test keeps that.

## 5. A test that sometimes failed

`test_a_new_source_is_one_new_file` writes a module and imports it at once. Python may have listed the folder just before.
The test now clears that list after each write.

## 6. A Super Admin's list of accounts without a support session

SEC-03 put `GET /api/users` behind a support session, which broke the Super Admin's Companies and Users screens. Jonathan
decided on 25 December 2026: "Yes, list only".

| Who asks | Answer |
|---|---|
| Super Admin, no session | `id`, `tenantId`, `name`, `email`, `role`, `status` for each account; `?tenant_id=` narrows it to one company |
| Super Admin, in a session | As before: the whole answer, for the session's company only |
| A company's own users | As before |

- The route reads only those six columns, so no other field can slip into the answer.
- Agent users stay out of it. Super Admin accounts are in it, with an empty `tenantId`, as they were before SEC-03.
- A session that is sent but is wrong, expired or another admin's is still refused, not treated as none.
- Only `GET /api/users` itself is open. Every path under it, every write and every other protected path keeps its rule.
- Reading the short list writes no audit row. Only a read inside a support session does, as before.
- An invalid `tenant_id` answers 422.

## How it was checked

Run on Windows against a throwaway local PostgreSQL 18. The test of the short answer failed on the old code with 403. It
compares each row with the database, whole, so an extra field fails it. The tests of items 1 and 3 also failed on the old
code: the import tests with the server error, the policy tests with tier 3. So did the tests of item 2: the agent ticked the
step on a pack with a difference, both a new one and one stored as Reviewed before. The company isolation, agent schema, role matrix,
admin action and power change suites pass. `tests/unit/security` has no new failure: nine are on CI's known list, and one needs an
`AUTH_SECRET` that this computer does not set and fails on `features` too.

## Not tested

- The full suite (CI runs it), PostgreSQL 16, and the screens, which are package F2.
- The frontend's chain walk. It expects co1's pack to be Reviewed and signs without a note, so it fails until item 4 is
  merged and the demo is seeded again, or the walk is changed.
- Books that change after a pack with 0.00: the pack stops being proof, but a person can sign without a note, as they can
  with no pack.
