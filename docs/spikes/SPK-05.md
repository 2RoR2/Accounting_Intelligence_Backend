# SPK-05 · One user, several companies

- Package: [docs/specs/SPK-05.md](../specs/SPK-05.md). Plan: N12 and SPK-05 in `docs/plan/agentic_ai_brainstorm.md`.
- Code: [evaluation/spikes/spk05_firm_access/](../../evaluation/spikes/spk05_firm_access/README.md). Raw results:
  `results/summary.json`, `results/walk.json`, `results/static_audit.json`, `results/super_admin_probe.json`.
- Run: 18 December 2026, on `features` at `40a063d`. A throwaway PostgreSQL 18 on `127.0.0.1:55441`, three synthetic
  company packs: **A = KNT**, **B = TKK**, **C = EHB**. Deleted after the run.

## Answer

1. **Yes, one place.** A firm user can be given several companies by changing one function, `session_user`
   (`main.py:451`). The prototype wrapped it so that the company comes from the session's active company, checked
   against the user's assignments, and every one of the 321 registered route methods followed without change.
2. **Nothing crossed the boundary.** A firm user assigned to A (as local admin) and B (as accountant) called every
   read route with company C's identifiers: 1,120 read calls, 662 of them carrying C's ids. No answer contained any of
   C's 1,517 row ids or 278 distinctive values. All 168 write route methods were called with C's ids too (250 calls);
   none answered with C's data, and none of C's rows in 78 tables changed.
3. **No company route takes the company from the request.** Seven routes read a company from a request field. Four
   are Super Admin platform routes, one is the support-session grant, one is the public registration form, and
   one, `GET /api/records/metadata`, is a fault (see 4). Thirteen handlers take no session at all: sign-in, the public
   share link, registration and health. None of them is open to an accountant or local admin.
4. **What SEC-03 must allow for** (detail and recommendation at the end):
   - 27 queries read `tenant_id IS NULL OR tenant_id = …`. A `None` company makes them return every company's rows.
   - A Super Admin's reach today, outside the protected paths and inside a support session, is wider than its
     session's company (probe below).
   - Support sessions are broken on `features`: `main.py:304` calls `json.dumps`, but `main.py` never imports
     `json`, so every support-session read of a protected path answers 503.
5. **FIRM-01 needs no route changed for isolation.** It needs one function, two tables, one switch route, and
   then 11 membership lookups and 3 sign-in rules made company-aware. Detail at the end.

## Method

**The prototype** (`firm_access.py`). Two spike tables: `spk05_firm_assignments(user_id, tenant_id, role)` and
`spk05_active_company(session_id → web_sessions, tenant_id)`. A wrapped `session_user`:

- a user with no assignments is unchanged;
- a firm user must have an active company for this web session that is one of their assignments and is active;
  otherwise `403 ACTIVE_COMPANY_REQUIRED` or `403 COMPANY_NOT_ASSIGNED`;
- the returned user carries `tenant_id`, `tenant_code`, `tenant_name` and `role` of the active company.

`POST /api/spk05/active-company` switches company; `GET /api/spk05/companies` lists the assignments. Both pass
through the normal middleware.

Why `session_user` is the one place: `require_workspace_user` (`main.py:803`) calls it through `main`'s globals at
call time. Every route reaches the signed-in user through `require_workspace_user`, either directly or through
`erp_user` (`services/routes/erp/common.py:20`), the `_user` helpers of close, collections, insights, financial
reports, assistant, demo and account suggestions, `_authorised_document`, or the idempotency wrapper
(`services/routes/idempotency.py:81`). `services/routes/security/routes.py` calls `session_user` directly (lines
251, 506, 581, 599, 640, 650), as does the support-session middleware (`main.py:344`). A spike cannot edit a
function's body, so the harness also replaced the copies that `from main import *` left in 21 route modules. In
production it is one edit to the body of `session_user`, and every copy runs it.

**The walk** (`run_spike.py`). It runs in-process: FastAPI `TestClient`, the real middleware, routes and
database, and a real web session and access cookie for the firm user.

- **Fingerprint of C.** The id of every row in every table with a `tenant_id` column (1,517 ids), plus text values
  (names, numbers, codes, file names, descriptions, references) that C holds and A and B do not (278). Each answer
  is decoded (JSON, CSV, the XML inside XLSX, the streams inside PDF) and searched for them. An id the request itself
  carried, echoed back, counts as an echo, not a leak. There were no echoes.
- **Reads (153 GET methods), walked twice:** once with A active and once with B active. For each route with path
  ids, the harness first calls it with the active company's own id of the same kind. When that succeeds, the route
  is "confirmed", and the C call that follows differs only in whose id it carries. Query fields that name a row or a
  company (`tenant_id`, `documentId`, `contactId`, `accountId`, `candidateId`, `customerId`) get C's values.
- **Writes (168 other methods):** a fresh session each call, with A active, C's ids in the path and in every body
  field whose name ends in `Id`. Before and after, the row count and content hash of each of C's 78 tables.
- **Signed out:** every GET again with no cookie.
- **Static audit** (`static_audit.py`): company fields in path, query and body models; handlers whose body asks for
  no session; fail-open queries; handlers that reuse a loaded row's `tenant_id`.
- **Super Admin probe** (`probe_super_admin.py`): the routes the static audit flagged, called by a Super Admin with
  no support session and with a support session for A.

## Results

### The prototype

| Check | Result |
|---|---|
| Firm user, no active company, `GET /api/documents` | 403 `ACTIVE_COMPANY_REQUIRED` |
| Choose C (not assigned) | 403 `COMPANY_NOT_ASSIGNED` |
| List companies | 2 (A and B) |
| A active: `GET /api/auth/me` | company A, role `LOCAL_ADMIN`; `GET /api/erp/contacts` shows A's contacts, none of C's |
| B active: `GET /api/auth/me` | company B, role `ACCOUNTANT`; `GET /api/erp/contacts` shows B's contacts, none of C's |

### The walk

| Measure | Result |
|---|---|
| Registered route methods | 321 (153 GET, 168 other) |
| Every registered route method called | yes |
| Read calls (A active and B active, own-id confirmations included) | 1,120 |
| Read calls carrying C's identifiers | 662: 208 × 200, 366 × 404, 52 × 422, 30 × 403, 2 × 401, 4 × 503 |
| Read answers containing C's data | **0** |
| Read routes that returned the active company's own data (positive control) | 65 of 153 |
| Read routes with path ids | 55; 43 confirmed with the active company's own id |
| Write calls with C's identifiers | 250: 85 × 404, 125 × 422, 12 × 403, 13 × 2xx, others 400/405/409/401/503 |
| Write answers containing C's data | **0** |
| C's rows changed (78 tables, count and hash) | **none** |
| GET routes that answer when signed out | `GET /api/health` only |

The 208 reads that answered 200 with C's ids are list and report routes that ignore an unknown id, or lists filtered
to the active company. The 13 writes that answered 2xx created rows in company A (a period, a cost centre, a
supplier, a customer, a tag, a reconciliation period, profile and backup codes), or were sign-out. C's hashes are
unchanged. The two 401s are `GET /api/auth/reset-status`, which needs a reset cookie; the 503s are follow-ups 3 and 4
below.

**The 12 read routes not confirmed** with the active company's own id were read instead. Each takes its company from
the session:

| Route | Why not confirmed | Company filter |
|---|---|---|
| `GET /api/documents/{document_id}/versions/{version_id}/file` | no versions in the packs | `services/routes/documents/routes.py:1778` |
| `GET /api/erp/documents/{document_type}/{document_id}/shares` | share links switched off | `services/routes/erp/sharing.py:100` |
| `GET /api/erp/attachments/{attachment_id}/file` | no attachments in the packs | `_owned`, `services/routes/erp/attachments.py:257` |
| `GET /api/processing/jobs/{job_id}` | no jobs in the packs | `services/routes/queue/routes.py:15` |
| `GET /api/exports/{export_id}/download` | no completed export of the firm user's company | `services/routes/reporting/routes.py:116` |
| `GET /api/accountant/batches/{batch_id}` | no batches in the packs | `services/routes/review/routes.py:33` |
| `GET /api/contacts/{contact_id}/statement` | 422 for the harness's contact ids | `statement()`, `services/routes/reporting/statement.py:296` |
| `GET /api/reports/lists/{report}` | 422 for the harness's query | `_respond`, `services/routes/reporting/report_pack.py:639` |
| `GET /api/documents/{document_id}/account-suggestions` | feature switched off (403) | `services/routes/review/account_suggestions.py:69` |
| `GET /api/backups/{backup_id}` | Super Admin only (403); platform table, no company | `services/routes/reporting/routes.py:50` |
| `GET /api/public/erp-share/{token}` | no session by design; the token is the permission | `services/routes/erp/sharing.py:120` |
| `GET /api/effort-study/files/{sample_file}` | not a company's file | `services/routes/effort/routes.py:89` |

### Routes that take the company from anywhere but the session

From `results/static_audit.json`:

| Route | Where | The company comes from | Who may call it |
|---|---|---|---|
| `PATCH /api/tenants/{tenant_id}/status` | `services/routes/admin/routes.py:88` | path | Super Admin |
| `PATCH /api/tenants/{tenant_id}/limit` | `services/routes/admin/routes.py:96` | path | Super Admin |
| `POST /api/tenants/{tenant_id}/users` | `services/routes/admin/routes.py:149` | path | Super Admin |
| `GET /api/users` | `services/routes/admin/routes.py:134` | query `tenant_id`, honoured for a Super Admin only (line 136) | Super Admin, local admin, accountant |
| `GET /api/records/metadata` | `services/routes/documents/routes.py:641` | query `tenant_id`; **all companies when it is left out** | Super Admin |
| `POST /api/support-sessions` | `services/routes/workspace/routes.py:102` | body `tenantId` (the grant itself) | Super Admin |
| `POST /api/company-requests` | `services/routes/admin/routes.py:213` | body: a new company's name (registration) | anyone |

Handlers that ask for no session (13): `POST /api/company-requests` (registration), `GET /api/public/erp-share/{token}`
(`services/routes/erp/sharing.py:120`, the token names one document), `GET /api/health`
(`services/routes/workspace/routes.py:260`), and ten sign-in flows in `services/routes/security/routes.py`. The sign-in
flows identify the person by email or by a cookie: `resend-mfa` 351, `recover-authenticator` 263, `refresh` 469,
`logout` 487, `forgot-password` 511, `verify-reset-code` 534, `reset-status` 555, `reset-password` 563,
`mfa-recovery-requests/lost-authenticator` 614, `activate` 664. The audit flagged 27 more handlers. Each delegates to
a helper that takes the session first; they are listed in `static_audit.json` with `delegates_to`.

Routes that take a company from a request field, and are open to an accountant or local admin: **none** (`GET
/api/users` ignores the field for them).

### Fail-open queries

These 27 lines read `(%s IS NULL OR tenant_id = %s)`. With a company of `None` they return every company's rows.
Today only a Super Admin outside a support session has `None`, through `tenant_scope` (`main.py:830`).

- `main.py:290`: the support-session lookup. Harmless: it matches a session, not data.
- `main.py:977`: `_authorised_document`.
- `services/routes/admin/routes.py:111`, `:138`: account limit requests, users.
- `services/routes/bank/routes.py:407`, `:422`, `:848`, `:1051`: bank transactions, imports, reconciliation
  suggestions, one transaction.
- `services/routes/documents/routes.py:212`, `:380`, `:406`, `:424`, `:596`, `:608`, `:644`, `:651`, `:678`:
  documents, one document, its file, records, record metadata, one record, amendments.
- `services/routes/queue/routes.py:9`, `:30`, `:51`, `:68`, `:75`, `:105`: processing jobs, health, metrics, trends.
- `services/routes/validation/routes.py:22`: exceptions.
- `services/routes/workspace/routes.py:164`, `:167`, `:181`: audit log, AI audit.

The prototype refuses before any of them runs. A firm user never has a `None` company.

### Super Admin probe (for SEC-03)

`results/super_admin_probe.json`. "C ids" counts company C's identifiers found in the answer.

| Route | No support session | Support session for A (today) | Support session for A, `json` import patched in |
|---|---|---|---|
| `GET /api/records/metadata?tenant_id=C` | 403 | 503 | **200, 22 C ids** |
| `GET /api/records/metadata` (no field) | 403 | 503 | **200, every company** |
| `GET /api/users`, `GET /api/users?tenant_id=C` | 200, C's users | 200, C's users | 200, C's users |
| `GET /api/tenants` | 200, all companies | same | same |
| `GET /api/exceptions` | 200, C's exceptions | same | same |
| `GET /api/audit` | 200, 489 C ids | same | same |
| `GET /api/ai-audit`, `/api/processing/*`, `/api/account-limit-requests` | 200, no C rows (the packs have none to show) | same | same |
| `GET /api/documents`, `/api/records`, `/api/bank/*` | 403 `SUPPORT_SESSION_REQUIRED` | 503 | 200, A only |

The third column does not change `main.py`. The probe adds `json` to the imported module, in its own process only, to
show what the handlers do once the import is fixed.

### Found on the way (not fixed here; follow-ups)

1. **Support-session reads answer 503 on `features`.** `_audit_support_read` (`main.py:298`) calls `json.dumps`
   (line 304), and `main.py` has no `import json`. The function was added on 1 December in `170ac11`. Every
   support-session read of a protected path raises `NameError`, which the generic handler turns into 503. Fix: one
   import line. `main.py` belongs to SEC-04 now.
2. **`GET /api/records/metadata` ignores the support session's company** (`services/routes/documents/routes.py:641`).
   With the import fixed, a support session for A reads C's record ids, or every company's. SEC-03 should make it use
   `tenant_scope(user)`, or remove it.
3. **`GET /api/records/{record_id}/amendments` answers 503 for a record code** (`services/routes/documents/routes.py:676`):
   `a.original_record_id=%s` casts `REC-10024` to uuid. The record route itself accepts codes. Not an isolation fault.
4. **`POST /api/review-reminders` answers 503 for a malformed `assignedTo`** (`services/routes/review/routes.py:46`): the
   value reaches a uuid cast unvalidated. Not an isolation fault.
5. **`user_permissions` has no company column** (`services/routes/admin/routes.py:269`). Nothing reads it yet. Once
   RBAC-05 enforces it, a grant in one company would follow a firm member into every company.

## Limits

- Three companies, seeded from packs. Tables the packs leave empty were not exercised with data: document versions,
  attachments, shares, processing jobs and batches. Their routes were read instead (the table above).
- Writes were called with placeholder bodies. 125 stopped at validation (422), so their handlers' company checks did not
  all run. The write result is "no C data returned and no C row changed", not proof that each write handler checks.
- One firm user with two roles. No test of two people at once, or of one person switching in two browser tabs. The
  active company is per web session, so two tabs share it.
- The scan finds C's ids and distinctive text. A leak of C's numbers alone, such as a total in a report with no id or
  name, would not be seen. The positive control (65 routes returned the active company's own ids or text) shows the
  scan works on real answers.

## Recommendation for SEC-03's check

1. **Write the check against `session_user`'s result, not against the route.** The walk shows that every company route
   takes its company from `user["tenant_id"]`. SEC-03's isolation test should do what `run_spike.py` does: sign in as
   one company's user, walk every registered route with a second company's ids, and search answers for that company's
   fingerprint. Then firm mode inherits the test unchanged. The harness's confirmation step, which calls first with the
   user's own id of the same kind, is what makes a 404 mean something; keep it.
2. **Fail closed on a missing company.** Add one guard in `require_workspace_user`/`tenant_scope` (`main.py:803`,
   `main.py:830`): a `local_admin` or `accountant` whose company is `None` is refused, never scoped to `None`. Better
   still, replace the 27 `IS NULL OR` filters with a plain `tenant_id = %s`, and give the Super Admin platform views
   their own queries. That is the part of SEC-03 that matters most for firm mode. Firm mode's riskiest state, a signed-in
   user with no active company, is exactly a `None` company.
3. **Close the Super Admin paths the probe found:** `GET /api/records/metadata` (use the session's company); and, as
   SEC-03 already plans, `GET /api/users`, `GET /api/exceptions`, `GET /api/audit`, `GET /api/ai-audit` and
   `/api/processing/*` without a support session. `GET /api/tenants` and the tenant routes are platform
   administration and can stay.
4. **Fix the `json` import before SEC-03's support-session tests**, or they will see 503 rather than the behaviour
   under test.
5. **Allow for a user whose company and role change per session.** SEC-03's refusal helper should read
   `user["tenant_id"]` and `user["role"]` as `session_user` returns them, never from the `users` table again. Its
   test should include a user with two assignments, and a refusal code for "no active company".
6. **Keep the company out of the request.** SEC-03 can assert this statically, as `static_audit.py` does: no route
   open to an accountant or local admin has a path, query or body field named for a company. Today the list is empty.

## How FIRM-01 should be cut

**Routes that must change for isolation: 0 of 321.** The company is set in `session_user`, and every route follows
it. What does have to change:

| Cut | Touches | Size |
|---|---|---|
| **FIRM-01a · Membership and the active company** | One migration plus the schema file: firms, firm members, the firm's clients with the role per client, and the active company per web session. The body of `session_user` (`main.py:451`). New `services/routes/firm/routes.py` for list and switch (register in `services/routes/registry.py`). Refusal codes through SEC-01's helper. The isolation test from SEC-03 with a two-company user. | 1 function, 1 new route file, 1 migration. Needs SEC-03 |
| **FIRM-01b · Company membership lookups** | Code that asks "who belongs to this company" from `users.tenant_id` must also count assignments. Handlers: `list_users` `services/routes/admin/routes.py:138`, `change_user_status` `:162`, `update_user_credentials` `:176`, `set_user_permission` `:267`, `change_tenant_limit` `:99`, `assign_exception` `services/routes/validation/routes.py:51`. Helpers: `_lock_tenant_with_seat` `services/routes/admin/routes.py:29` (seats), `_notify_tenant_users` `services/routes/documents/routes.py:13` (who is told about a submission), `_user_names` `:943`, `_assign_documents` `:1676`, `_rename_after_extraction` `services/extraction/persistence/persistence.py:93`. | 6 route handlers and 5 helpers (11 places, 5 files). Covers about 16 routes. Can follow 01a. Decides whether a firm member uses a seat |
| **FIRM-01c · Sign-in and roles across companies** | The second factor is chosen from `users.role` at sign-in (`services/routes/security/routes.py:194`, `:220`, `:226`, `:241`): a firm member who is local admin in any client must meet the local admin rule (authenticator), whatever their home role. `active()` (`main.py:437`) blocks sign-in when the home company is disabled; firm members need the firm's status instead. `users_check` requires a company for every non-Super-Admin (decide: keep a home company, as the prototype does, or relax the constraint). `user_permissions` gains a company column before RBAC-05 enforces it. | 3 sign-in rules, 1 constraint, 1 table. Needs RBAC-05's decision |

The order is 01a, then 01b and 01c in either order. The frontend (FE-09) needs only the list and switch routes from
01a, plus `GET /api/auth/me`, which already returns the active company's id and role through the wrapped
`session_user`. FIRM-02 (one queue across clients) is the first piece that reads several companies at once on
purpose. It should loop over the user's assignments and run the existing single-company code for each, not widen
any query.
