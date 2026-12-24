# SEC-03 · Company isolation check

Spec for the SEC-03 pull request. How to debug it: [docs/security/debug/SEC-03.md](../security/debug/SEC-03.md).
Background: [SPK-05](../spikes/SPK-05.md) (read first, as the package asks) and row 8 of the findings table in
`docs/plan/agentic_roles_design.md`.

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, approved 17 December 2026)

**SEC-03 · Company isolation check** (S, risk: medium)
- Goal and tier: no account sees another company's rows without a support session (12.2). Moves no tier.
- Touches: `main.py` (the protected path list, after SEC-04); `services/routes/workspace/routes.py`;
  `services/routes/queue/routes.py`; new `tests/integration/test_company_isolation_postgres.py`.
- Needs: SEC-04 first on `main.py`, and SEC-01 for the refusal helper. Both merge before AG-03 starts. The
  exceptions and users lists live in two files that AG-03 owns; they are closed through the path list.
- Done when: a Super Admin with no support session gets no other company's exceptions, audit log, AI audit,
  processing jobs or users; a test calls every registered route as a second company's user, and as a Super
  Admin without a session, and finds none of the first company's rows; each refusal carries a reason code
  and the request ID.
- Measure: the route-walk test passes, and fails when one filter is removed.
- Added on 17 December: SEC-03 is deployed only together with FIX-01, which is live on Vercel first. The builder
  shows what breaks before `/api/users` is added to the session path list. The readiness check reads SPK-05's page
  first. The readiness check adds one more route to SEC-03's list, the route that sets a stored permission. It is a
  one-line refusal that closes the Super Admin's reach there.

Row 8 of the findings table: eleven path prefixes were guarded by `PROTECTED_FINANCIAL_PREFIXES`; exceptions, the
audit log, the AI audit, processing jobs and users were not.

## What was wrong

`tenant_scope(user)` returns `None` for a Super Admin outside a support session. Most list queries filter with
`(%s IS NULL OR tenant_id = %s)`, so `None` matched every company. On the five areas above, a Super Admin with no
support session read every company's rows. Inside the eleven protected prefixes the middleware already demanded a
support session and pinned the company.

## What changed

Two commits, so the second can be dropped on its own (see "Decision for Jonathan").

**Commit 1: the lists, the refusals and the walk.**

| Where | Change |
|---|---|
| `main.py`, `PROTECTED_FINANCIAL_PREFIXES` | adds `/api/exceptions`, `/api/audit`, `/api/ai-audit`, `/api/processing/jobs`, `/api/processing/metrics`, `/api/processing/trends`. A Super Admin now needs `X-Support-Session` to read them, and cannot write there at all |
| `main.py`, `SUPER_ADMIN_REFUSED_ROUTES` (new) | `PATCH /api/users/{user_id}/permissions` is refused for a Super Admin, with or without a session (`SUPER_ADMIN_NOT_ALLOWED`). The local admin keeps it |
| `main.py`, `_support_session_for_request` and the middleware | the support-session refusals now go through SEC-01's `refuse()`: each carries a reason code, the request ID and a log line. A `tenant_id` query that names a company other than the session's is refused (`SUPPORT_SESSION_OTHER_COMPANY`) |
| `main.py`, `tenant_scope` | a local admin or accountant with no company is refused (`COMPANY_REQUIRED`) instead of being scoped to `None`, which would match every company (SPK-05 recommendation 2) |
| `services/routes/queue/routes.py` | the fail-open branch is removed from the jobs list, metrics and trends. The health check's pending-job count keeps a platform-wide number for the Super Admin (no rows, no ids); everyone else gets their own company's count |
| `services/routes/workspace/routes.py` | the fail-open branch is removed from the audit log and the AI audit |
| `tests/integration/test_company_isolation_postgres.py` (new) | the route walk; see "Test design" |
| `tests/unit/security/test_list_filters.py` | **outside Touches.** Two assertions pinned the audit query's old parameter tuple `(scope, scope)`. They now expect one company parameter. The alternative was adding two tests to `.github/known-test-failures.txt`, which would hide a check that still means something |

**Commit 2: `/api/users`.** `/api/users` joins the prefix list, so `GET /api/users` needs a support session.
`POST /api/users/{user_id}/resend-invitation` is listed in `SUPER_ADMIN_PLATFORM_WRITES` and stays open to a
Super Admin without a session: it is platform administration (SPK-05's list of routes that take the company from
the request). The other `/api/users` writes (invite, status, credentials) were local-admin only already; for a
Super Admin their refusal code changes from the role check's to `SUPPORT_READ_ONLY`.

**Changed by [FIXES-18F1](FIXES-18F1.md), 25 December 2026.** Jonathan decided "Yes, list only": without a support session
`GET /api/users` now answers a Super Admin with each account's id, company id, name, email, role and status, and
nothing else. With a session it is as above, and so is every other path under `/api/users`.

## Routes and tables in scope

| Route | Table | Before | After |
|---|---|---|---|
| `GET /api/exceptions` (+ sub-paths) | `exceptions` | Super Admin: every company | needs a session; the session's company |
| `GET /api/audit` | `audit_logs` | every company | needs a session; plain `tenant_id = %s` |
| `GET /api/ai-audit` | `raw_extractions` via `documents` | every company | needs a session; plain `tenant_id = %s` |
| `GET /api/processing/jobs`, `/jobs/{id}` | `pending_jobs` | every company | needs a session; plain `tenant_id = %s` |
| `GET /api/processing/metrics`, `/trends` | `pending_jobs`, `exceptions`, `documents` | every company | needs a session; plain `tenant_id = %s` |
| `GET /api/processing/health` | `pending_jobs` (count only) | count over every company | unchanged for the Super Admin (a number); others: own company |
| `GET /api/users` | `users` | every company, or any `tenant_id` named | needs a session for the whole answer; without one, the short list (FIXES-18F1). In a session another company's `tenant_id` is refused |
| `PATCH /api/users/{id}/permissions` | `user_permissions` | Super Admin allowed | Super Admin refused |

## Out of scope, and why

- **The files AG-03 owns** (`services/routes/validation/routes.py`, `services/routes/admin/routes.py`) are closed
  through the path list, as the package says. Their `IS NULL OR` queries stay; a Super Admin only reaches them
  inside a session now, where the company is pinned.
- **Platform administration** stays open to a Super Admin without a session, by design (SPK-05): `GET /api/tenants`,
  `GET /api/account-limit-requests`, the tenant status/limit/users writes, company-request approval, support-session
  start and end, and resending an invitation. The walk lists these in `PLATFORM_READS` and `PLATFORM_WRITES`, each
  with its reason; that list is reviewed like code.
- **Remaining `IS NULL OR` filters.** 28 on `features`, 20 after this PR (19 queries and one comment). 13 sit in
  `services/routes/documents/routes.py` and `services/routes/bank/routes.py`, under prefixes that were already
  protected; the rest are in the AG-03 files above, `services/queue/scope.py`, and `main.py`'s document loader and
  support-session lookup. Replacing all of them with plain `tenant_id = %s` is SPK-05's "better still" and is outside
  Touches; it is a follow-up.

## Test design

The walk follows SPK-05's harness (`evaluation/spikes/spk05_firm_access/run_spike.py`), as SPK-05 recommends.

- **World.** One disposable database per run, made from `TEST_DATABASE_URL` (loopback only) and dropped at the end.
  The schema file and every migration are applied. Two companies, A and B, are seeded by direct SQL (a pack seed
  takes about three minutes a company): rows in 37 tables the routes read, every name carrying a marker
  such as `sec03alpha1a2b3c4d5e`. Synthetic data only. The app's connection pool is set to 4 for the run (2.5 minutes
  instead of 7.5 on Windows) and emptied at the end.
- **Fingerprint.** Every id A owns: each table with a `tenant_id` column, plus the rows that hang off A's
  documents and users. A response leaks when it contains one of these ids, or A's marker, that the request did not
  itself send (an echo of a path id is not a leak).
- **Walk 1: company B's local admin against A.** Every registered route method is called once with A's ids in the
  path, query and body. For a read with path parameters, the same route is first called with B's own ids: a 2xx there
  is a confirmation that the route works, so a 404 for A means something. A table snapshot (row count and content hash
  per table) of A is taken before and after; no A row may change.
- **Walk 2: a Super Admin without a support session against A.** Every route except the platform writes. No A id or
  marker may come back outside the platform reads, and no A row may change.
- **Positive control.** B's own documents, audit log, exceptions, processing jobs and users come back on B's own
  routes; at least 15 routes confirm with B's ids. This shows the scan sees data when it is there.
- **Refusals.** Each closed list, called by a Super Admin without a session, answers 403 `SUPPORT_SESSION_REQUIRED`
  with `requestId` equal to the `X-Request-ID` header. Support mode stays read-only (`SUPPORT_READ_ONLY`). A session
  for A reads A's lists and none of B's rows; naming B's `tenant_id` is refused (`SUPPORT_SESSION_OTHER_COMPANY`).
  The stored-permission route is refused for a Super Admin with and without a session, and still works for the local
  admin. Resending an invitation still works for a Super Admin without a session (the email sender is replaced, so
  nothing is sent). `tenant_scope` refuses a company role with no company (`COMPANY_REQUIRED`).
- **Measure, automated.** `test_the_walk_finds_a_leak_when_the_company_filter_is_removed` makes `tenant_scope`
  return `None` everywhere it is imported, as a forgotten filter would, and the read walk must then report A's rows.
- **Known gap, recorded as a strict xfail.** `test_records_metadata_in_a_support_session_shows_only_that_company`:
  `GET /api/records/metadata` inside a session for B with no `tenant_id` still shows A's rows (SPK-05 follow-up 2).
  The file is outside Touches. The xfail is strict, so the test fails the day it is fixed and the marker must go.
- **No silent placeholders.** `test_every_walked_path_parameter_has_a_source` fails when a route has a path
  parameter the walk has no source for.

## Done when, and how it was met

| Done when | Evidence |
|---|---|
| A Super Admin with no support session gets no other company's exceptions, audit log, AI audit, processing jobs or users | walk 2 has no leak; the closed-list test refuses all seven lists |
| A test calls every registered route as a second company's user, and as a Super Admin without a session, and finds none of the first company's rows | walks 1 and 2 (`report["called"] == _registered()`; the Super Admin walk minus the platform writes) |
| Each refusal carries a reason code and the request ID | every new or changed refusal goes through `refuse()`; tests check `requestId == X-Request-ID` |
| Measure: the walk passes, and fails when one filter is removed | see below |
| `/api/users`: what breaks is shown first | "What breaks on the Super Admin screens" below |
| The stored-permission route is refused for a Super Admin | `test_a_super_admin_cannot_set_a_stored_permission_in_any_company` |

## How it was checked

A throwaway PostgreSQL 18 cluster on `127.0.0.1` (trust authentication, a scratch data folder), Python 3.13.7,
Windows. Never the shared database.

```powershell
$env:TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:<port>/accounting_test"
$env:DATABASE_URL = ""; $env:APP_ENV = "test"; $env:AI_EXTRACTION = "off"
$env:AUTH_SECRET = "<any 32+ characters>"
.venv\Scripts\python -m pytest tests/integration/test_company_isolation_postgres.py -q -p no:cacheprovider
```

```
18 passed, 1 xfailed in 94.28s
```

**Measure by hand: one real filter removed.** In `list_processing_jobs`,
`WHERE tenant_id=%s::uuid` was deleted (the query read every company's jobs), and walk 1 was run again:

```
E   Left contains one more item: ('GET', '/api/processing/jobs', 200, ['85d730e0-…', 'da60c2c8-…', 'e58247f3-…'])
1 failed in 70.52s
```

The three ids are company A's pending job, document and company. The file was restored afterwards.

**Lint.** `ruff check` on every changed file: no new finding (`main.py` 37 on `features`, 36 now; the two route
files unchanged at 14 and 10; the new test file clean).

**Full suite.** See the pull request: the CI command, with `.github/known-test-failures.txt`, on this branch and on
`origin/features`, run the same way.

## What breaks on the Super Admin screens until FIX-01

The frontend (`Accounting_Intelligence_Frontend_Phase0`, `features`) never sends `X-Support-Session`; FIX-01 adds it.
Until FIX-01 is live on Vercel, these Super Admin screens lose data. Company users (local admin, accountant) are not
affected.

| Screen | Call | Effect |
|---|---|---|
| Every page: the app shell (`src/components/common/layout/app-shell.tsx:308`) | `GET /api/audit` | the bell's recent activity and the approvals badge are empty |
| `/admin/dashboard` (`dashboard.tsx:64-68`) | users, exceptions, metrics, audit | those tiles are empty (`optional()` swallows the 403) |
| `/admin/audit` (`monitoring.tsx`) | audit, AI audit | page error |
| `/admin/users` (`user-management.tsx:50`) | `GET /api/users` | page error (**commit 2 only**); resend invitation keeps working |
| `/admin/tenants`, `/admin/tenants/[id]` (`management.tsx:368-376`) | documents, records, users, audit | already broken on `features` (documents and records were protected before SEC-03); users and audit now too |
| `/admin/processing`, `/admin/performance`, `/admin/reports`, `/admin/records` | documents, records metadata | already broken on `features`; unchanged |

No screen calls `PATCH /api/users/{id}/permissions` (`workflow.service.ts:178` defines it; nothing uses it).

## Decision for Jonathan

1. **Keep commit 2 (`/api/users`)?** It closes the last of the five lists, as the package asks, and breaks the
   Super Admin's user page until FIX-01. Dropping it leaves `GET /api/users` reading every company's users for a
   Super Admin without a session. Recommendation: keep it, since SEC-03 ships only with FIX-01 anyway.
2. **Deploy only after FIX-01 is live on Vercel** (package text). Nothing here deploys.

## Not tested

- The accountant role was not walked; walk 1 uses B's local admin, which reaches more routes.
- Tables the seed leaves empty (document versions, record attachments, settlement allocations, benchmark datasets)
  are walked with placeholder ids, and an anomaly finding id is a computed hash, so these handlers' company checks are
  not exercised with data.
- Writes are called with generated bodies; many stop at validation (422) before the handler's company check runs. As
  in SPK-05, the write result is "no A row changed and no A data returned", not proof that every write handler checks.
- The scan finds ids and marker text. A leak of numbers alone (a total with no id or name) would not be seen.
- The frontend was not run; the breakage table comes from reading its code.
- Linux and PostgreSQL 16 (CI) were not run locally; CI runs them.

## Follow-ups (not in this diff)

1. `GET /api/records/metadata` ignores the support session's company when no `tenant_id` is named
   (`services/routes/documents/routes.py:641`; SPK-05 follow-up 2). The strict xfail tracks it.
2. `list_users` honours a Super Admin's `tenant_id` query (`services/routes/admin/routes.py:136`). Inside a session the
   middleware now refuses another company's id, so this is not reachable; the line can still go (AG-03's file).
3. Replace the remaining 19 `IS NULL OR` queries with plain `tenant_id = %s` and give the Super Admin platform views
   their own queries (SPK-05 recommendation 2, "better still").
4. `user_permissions` has no company column (SPK-05 follow-up 5).
5. Walk the accountant role too, and seed the empty tables above.
