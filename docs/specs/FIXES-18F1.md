# FIXES-18F1 · Backend faults the chain walk found

**Status: item 6 built 25 December 2026 on `origin/features` at `05134df`. The other items follow in a second pull
request.** No migration.

The package is the coordinator's brief for round 18, "fixes F", section F1. UAT-02 found these on a real local backend.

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
compares each row with the database, whole, so an extra field fails it. The company isolation, agent schema, role matrix,
admin action and power change suites pass. `tests/unit/security` has no new failure: nine are on CI's known list, and one needs an
`AUTH_SECRET` that this computer does not set and fails on `features` too.

## Not tested

- The full suite (CI runs it), PostgreSQL 16, and the screens, which are package F2.
