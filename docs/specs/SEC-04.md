# SEC-04 · Fail closed and expose less

Debugging note, with the settings to check on Render before the deploy:
[docs/security/debug/SEC-04.md](../security/debug/SEC-04.md).

## Package text (agreed plan, section 9, approved 17 December 2026)

- Goal and tier: errors and missing settings refuse, and the public surface shrinks (12.2). Moves no tier.
- Touches: `main.py` (first of three, 9.8); `security/upload_guard.py`; `database/connection.py`;
  `services/routes/reporting/routes.py`; new `tests/unit/security/test_fail_closed.py`. (The brief also allows
  `.env.example`, names only, and docs.)
- Needs: nothing. SEC-03 and then AG-03 follow it on `main.py`.
- Done when: `/docs`, `/redoc` and `/openapi.json` are off in production; a scanner error refuses the
  upload when scanning is on; in production a cap of 0 or a switched-off injection guard refuses to start,
  and the database connection must be encrypted; a statement timeout and a request-size cap exist; the CSV
  check strips leading spaces; `main.py` no longer sends raw exception text; every request gets an ID that
  is returned in an `X-Request-ID` header, written on that request's log lines and added to the two general
  error answers (4.10); the saved session-timeout setting is applied when a session is issued, or removed.
- Measure: one test per item.
- Deploy note: a production host whose caps are 0 today will refuse to start after this. The debugging note
  lists the settings to check before the deploy.

Rules for every security package (4.10): every refusal returns a reason code and a request ID matching the server
log; the pull request ships a "how to debug this" note.

## Decisions made while building

1. **One outermost middleware, `RequestGuard`, in `main.py`**, a plain ASGI class rather than another
   `@app.middleware("http")`, so it can watch the body as it is read. It does two things: the request ID and the
   size cap. It is added after `protect_requests`, so it wraps it and every answer, refusals included, gets the
   header. SEC-03 and AG-03 should leave it last.
2. **The request ID** is a new random 32-hex value per request. A client's own `X-Request-ID` is ignored, so no
   caller can choose what goes into the log. It lives in `request.state.request_id` (the name 4.10 fixed, which
   SEC-01's `security/refusals.py` already reads) and in a context variable, so code with no `request` argument
   can reach it (`main.current_request_id()`, `main.current_request()`). The header is exposed through CORS.
3. **Log lines** get the ID through a log-record factory (`record.request_id`, `-` outside a request). Under
   uvicorn the root logger had no handler, so the app's INFO lines were dropped and warnings were printed bare.
   `main.py` now adds one handler, only when none exists, with the format
   `<time> <level> <logger> request_id=<id> <message>` at `LOG_LEVEL`. Kept minimal: OBS-01 owns structured logs.
4. **"The two general error answers"** read as the two answers `main.py` itself writes for any route: the
   unexpected-error 503 and the origin refusal 403. The 503 keeps its `detail` string (the frontend shows a
   string `detail` and falls back to a generic message otherwise) and adds a top-level `requestId`; its log line
   names the ID too, because the handler runs outside `RequestGuard`. The 403 is a security refusal, so it now
   goes through SEC-01's helper: `ORIGIN_NOT_ALLOWED` with `requestId`. FastAPI's own 422 validation answer is
   unchanged (it carries the header, not a body field).
5. **Request-size cap**: `MAX_REQUEST_BYTES`, default 25 MB (a 20 MB upload plus its form encoding). A declared
   `Content-Length` over the cap is refused before the app runs. A body sent without a length is counted as it is
   read and refused once over; that refusal is raised as an `HTTPException` so FastAPI's body parsing passes it on
   as 413 instead of turning it into a 400. Code `REQUEST_TOO_LARGE`.
6. **Statement timeout**: `DB_STATEMENT_TIMEOUT_MS`, default 60 s, set with `set_config('statement_timeout', ...,
   false)` on each new connection in autocommit, before the caller's first transaction, so the many
   `SET TRANSACTION ISOLATION LEVEL ...` calls still come first in theirs. Not a startup parameter: PgBouncer
   (Neon's pooled endpoint) refuses startup parameters it does not track, which would stop every connection.
   Through a transaction pooler the session setting is best effort (the debug note explains, and names the role
   setting as the sure fix, which is a shared-database change for Jonathan). The setting is skipped for anything
   that is not a real `psycopg.Connection`, which keeps the existing connection-retry tests (they return a
   placeholder) working.
7. **Encrypted database connection in production**: a URL that names no `sslmode` gets `sslmode=require`; one
   that names `disable`, `allow` or `prefer` (or a `PGSSLMODE` of those when the URL names none) is refused before
   any connection is made. `verify-ca` and `verify-full` are accepted. Outside production nothing changes, so a
   laptop's plain local database still works. The check is in `connect()`, so `manage.py migrate` gets it too.
8. **Production start check** (`production_setting_problems`, called in `lifespan`). Refused: any of
   `AI_DAILY_LIMIT`, `UPLOAD_RATE_LIMIT`, `AI_ASSIST_USER_LIMIT`, `AI_ASSIST_TENANT_DAILY_LIMIT`,
   `AI_ASSIST_TENANT_DAILY_TOKENS`, `MAX_REQUEST_BYTES`, `DB_STATEMENT_TIMEOUT_MS` set to 0, below 0 or not a whole
   number; `AI_INJECTION_GUARD` set to `off`, `0`, `false` or `no`; an unencrypted `DATABASE_URL`. These are every
   cap in the code that 0 switches off (searched: `int_setting(..., 0, ...)`, `<= 0: return`, `> 0:` guards). An
   unset or empty variable is accepted, because its default is above 0. The message lists names only, never
   values. `UPLOAD_MALWARE_SCAN=off` is still allowed in production: Render has no ClamAV today (`render.yaml`),
   and the package asks only that a scanner error refuse when scanning is on.
9. **Scanner errors fail closed.** `clamd` now behaves like `required`: a scanner that cannot be reached or gives
   no clear answer refuses the upload. In `validate_uploaded_bytes` these errors (`SCANNER_ERROR_CODES`) answer 503
   through the refusal helper with the scanner's code, because the fault is the server's and the person can try
   again. Infected files and bad files keep their existing 422 string answers, so the upload screen's messages do
   not change.
10. **CSV check** strips leading whitespace before looking for `=`, `+`, `-`, `@`, and still escapes a cell that
    starts with a tab or carriage return. A number with leading spaces (`" -125.50"`) is left alone, as before.
11. **Raw exception text in `main.py`**: the one place was `secret()`, which sent the `RuntimeError` text. It now
    answers "Sign-in is not configured on the server." and logs the reason. A test also scans `main.py` for an
    answer built from exception text.
12. **Session timeout applied, not removed.** `issue_session` reads the company's
    `workspace_settings.session_timeout_minutes` (15, 30, 60 or 480) and ends the session that many minutes after
    sign-in, never above the existing 8 hours, never below 15 minutes. It is an absolute limit, because the refresh
    already keeps the session's end time; an idle timer would need a schema change. No row: 8 hours, as before.
13. **Found while building: `main.py` used `json.dumps` without importing `json`** (`_audit_support_read`, the
    audit row for a Super Admin's support read). Ruff reported it as F821 on `features`. A support-session read
    would have failed with `NameError` and a 503. Fixed with the import, because it is a one-line fix in this
    package's file.

## How it was checked

- `tests/unit/security/test_fail_closed.py`: 40 tests, one group per "Done when" item, all passing against a
  disposable local PostgreSQL 18 on 127.0.0.1:55442 with the schema loaded (`manage.py migrate`, which also ran
  through the new connection code). The same file cannot even be collected against `origin/features` (the names it
  tests do not exist there).
- The security and unit suites, before (`origin/features` at 40a063d) and after, run the same way: the comparison
  is in the pull request.
- `ruff check` on the four changed source files: the same findings as on `features`, less F821 (the `json` fix).
- A production import (`APP_ENV=production`) shows `/docs`, `/redoc` and `/openapi.json` answer 404.

## Not tested

- Nothing ran against Render or Neon. Whether Neon's pooled endpoint keeps the timeout on every transaction is
  documented from Neon's connection-pooling page, not measured.
- The production start refusal was tested through `lifespan` in-process, not by starting uvicorn on Render.
  Whether Render keeps the previous deploy serving when the new one refuses to start was not tested.
- No real ClamAV daemon; the scanner was replaced by a fake in the tests.
- The frontend: the origin refusal's `detail` is now an object, so a browser that ever met it would show the
  frontend's generic message instead of "Request origin is not allowed." The frontend always sends the marker,
  so it should not meet it.

## Follow-ups (not in this diff)

- **Raw exception text outside `main.py`** (the later sweep in 4.10). On the branch's base these answers pass
  an exception's text to the client: `services/routes/accounting/routes.py:1063`,
  `services/routes/anomalies/routes.py:28`, `services/routes/bank/routes.py:478, 547, 938`,
  `services/routes/collections/routes.py:124, 138`, `services/routes/documents/routes.py:816, 1052, 1227, 1272`,
  `services/routes/effort/routes.py:55`, `services/routes/erp/documents.py:633`,
  `services/routes/imports/routes.py:45, 85`. Most carry a validation message; the `split('\n')[0]` ones and the
  effort route can carry a database or provider error.
- **Support-session refusals** (`SUPPORT_SESSION_REQUIRED`, `SUPPORT_SESSION_INVALID`, `SUPPORT_READ_ONLY` in
  `main.py`) get the header but no `requestId` in the body yet: SEC-03 owns them.
- **ERP attachments** answer a scanner failure with a 422 string, not a coded 503 (`services/routes/erp/attachments.py`).
- **`ALTER ROLE ... SET statement_timeout`** on the hosted database, if the pooled endpoint is used and the timeout
  must hold on every transaction (Jonathan's call: a shared-database change).
