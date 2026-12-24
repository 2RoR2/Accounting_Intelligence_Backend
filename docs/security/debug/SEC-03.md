# How to debug SEC-03 (company isolation check)

SEC-03 makes a Super Admin open a support session before reading a company's exceptions, audit log, AI audit,
processing jobs or the details of its users, and refuses a Super Admin's change to a stored permission.
Spec: [docs/specs/SEC-03.md](../../specs/SEC-03.md).

## Before the deploy (Jonathan)

- **Deploy only after FIX-01 is live on Vercel.** Until the frontend sends `X-Support-Session`, a Super Admin's
  dashboard tiles, audit page, user page and the bell's recent activity come back empty or as an error. The list of
  screens is in the spec, "What breaks on the Super Admin screens until FIX-01". Company users are not affected.
- No setting, migration or secret changes. Render needs no new variable.
- `GET /api/users` without a session answers with ids, name, email, role and status only (FIXES-18F1). With a session it
  gives the whole answer for that company.

### Quick check after the deploy

1. Sign in as a local admin: the Audit trail, Exceptions and Processing pages still show the company's own rows.
2. Sign in as the Super Admin without a support session: `/admin/audit` answers 403 `SUPPORT_SESSION_REQUIRED`.
3. Start a support session for one company (FIX-01's screen): the same page shows that company's rows only.

## Codes

Every refusal below answers 403 with `{"detail": {"code", "message", "requestId"}}` and the `X-Request-ID` header,
and writes one log line `security_refusal code=... status=403 request_id=<id> method=... path=... why=...`.

| Code | `why` in the log | When | What to do |
|---|---|---|---|
| `SUPPORT_SESSION_REQUIRED` | `no_support_session_header` | a Super Admin reads a protected path (now also `/api/exceptions`, `/api/audit`, `/api/ai-audit`, `/api/processing/jobs`, `/metrics`, `/trends`, and any path under `/api/users/`) without `X-Support-Session`. The list `GET /api/users` itself is not refused | start a support session for the company; the frontend must send its id in the header (FIX-01) |
| `SUPPORT_SESSION_INVALID` | `malformed_support_session_id` | the header is not a UUID | the frontend sent something else in the header |
| `SUPPORT_SESSION_INVALID` | `support_session_not_active` | the session is expired, revoked, another admin's, or for another company | start a new session |
| `SUPPORT_SESSION_OTHER_COMPANY` | `tenant_id_query_mismatch` | inside a session, the request's `tenant_id` query names a different company | drop the `tenant_id` query, or open a session for that company |
| `SUPPORT_READ_ONLY` | `write_in_support_mode` | a Super Admin sends a write (POST, PATCH, PUT, DELETE) to a protected path | support mode is read-only; a company user makes the change. Resending an invitation (`POST /api/users/{id}/resend-invitation`) is the one platform write that stays open |
| `SUPER_ADMIN_NOT_ALLOWED` | `super_admin_refused_route` | a Super Admin calls `PATCH /api/users/{id}/permissions`, with or without a session | stored permissions are set by the company's local admin |
| `COMPANY_REQUIRED` | `no_tenant_for_company_role` | a local admin or accountant whose account has no company reaches a company query | a data fault: the user row has no `tenant_id`. Fix the row; the account must not read anything meanwhile |

To find a refusal: take `requestId` from the answer (or `X-Request-ID` from the browser's network tab) and search
the Render log, or the local terminal, for `request_id=<id>`. The SEC-04 note explains the ID:
[docs/security/debug/SEC-04.md](SEC-04.md#the-request-id).

## A company sees too little, or too much

- **A local admin sees nothing on Audit, Exceptions or Processing.** The queries are now a plain
  `tenant_id = %s`. Check the user's `tenant_id` in a local copy of the data; a `COMPANY_REQUIRED` line in the log
  means it is empty.
- **The Super Admin's processing health shows a pending count with no session.** Intended: the count over every
  company is a platform number with no rows or ids (`_pending_job_count` in `services/routes/queue/routes.py`).
- **A support session shows another company's record ids on `GET /api/records/metadata`.** Known gap, outside
  SEC-03's files: that route ignores the session's company when no `tenant_id` is named. A strict xfail in the
  isolation test tracks it (spec, follow-up 1).

## Reproduce locally

A disposable PostgreSQL on your own machine only (AGENTS.md), never the shared one.

```powershell
$env:TEST_DATABASE_URL = "postgresql://postgres:<DB_PASSWORD>@127.0.0.1:5433/accounting_test"
.venv\Scripts\python -m pytest tests/integration/test_company_isolation_postgres.py -q -p no:cacheprovider

# one refusal by hand, with the API running on 127.0.0.1:8000 and a Super Admin's access cookie in $cookie
curl.exe -s -i http://127.0.0.1:8000/api/audit -H "Cookie: $cookie"
# HTTP/1.1 403 ... X-Request-ID: <id>
# {"detail":{"code":"SUPPORT_SESSION_REQUIRED","message":"A valid tenant-bound support session is required.","requestId":"<id>"}}
```

The walk prints the route, status and leaked ids when it finds a leak, for example
`('GET', '/api/processing/jobs', 200, ['<A id>', ...])`. Read that route's query for a missing `tenant_id` filter.

## Adding a route

- A new route that reads a company's rows takes the company from `tenant_scope(user)` and filters with a plain
  `tenant_id = %s`. If a Super Admin may call it, put its prefix in `PROTECTED_FINANCIAL_PREFIXES` in `main.py`.
- A Super Admin platform route that takes a company by design goes in the test's `PLATFORM_READS` or
  `PLATFORM_WRITES`, with its reason. A platform write under a protected prefix also goes in
  `SUPER_ADMIN_PLATFORM_WRITES` in `main.py`.
- The account list a Super Admin reads without a session is `account_list_row` in `services/routes/admin/routes.py`. A new
  field there needs Jonathan's decision, and `test_without_a_session_a_super_admin_lists_accounts_and_no_other_field`
  fails until it is changed too.
- A new path parameter needs a source in the test's `PARAM_SOURCES` (or `FIXED_VALUES`), or
  `test_every_walked_path_parameter_has_a_source` fails.
