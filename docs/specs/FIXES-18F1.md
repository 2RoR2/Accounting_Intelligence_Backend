# FIXES-18F1 · Backend faults the chain walk found

**Status: items 1, 3, 5 and 6 built 25 December 2026 on `origin/features` at `05134df`. Item 2 waits for an answer and
item 4 for fixes E (PR 190).** No migration.

The package is the coordinator's brief for round 18, "fixes F", section F1. UAT-02 found these on a real local backend.

## 1. A bank row imported into a completed bank period

The database refuses such a row, and nothing turned that refusal into an answer, so the person saw a server error. The
refusal is now a 409 with the database's own sentence: "This bank account period is completed. Reopen it before adding
bank rows to it." Nothing of the import is kept, including rows before the refused one.

The same fault was in the statement file's preview, and in confirming, discarding or replacing a preview that was made
before the period was completed. All answer 409 now.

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
code: the import tests with the server error, the policy tests with tier 3. The company isolation, agent schema, role matrix,
admin action and power change suites pass. `tests/unit/security` has no new failure: nine are on CI's known list, and one needs an
`AUTH_SECRET` that this computer does not set and fails on `features` too.

## Not tested

- The full suite (CI runs it), PostgreSQL 16, and the screens, which are package F2.
