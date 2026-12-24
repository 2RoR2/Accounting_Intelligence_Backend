# SEC-04 · Fail closed and expose less

Debugging note, with the settings to check on Render before the deploy:
[docs/security/debug/SEC-04.md](../security/debug/SEC-04.md).

## Package text (agreed plan, section 9, approved 17 December 2026)

- Goal and tier: errors and missing settings refuse, and the public surface shrinks (12.2). Moves no tier.
- Touches: `main.py` (first of three, 9.8); `security/upload_guard.py`; `database/connection.py`;
  `services/routes/reporting/routes.py`; new `tests/unit/security/test_fail_closed.py`. (The brief also allows
  `.env.example`, names only, and docs.) The review of PR #110 added `database/schema_compatibility.py`
  (`apply_migrations`) and approved `services/routes/erp/attachments.py` (one refusal).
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
6. **Statement timeout** (changed after review): `DB_STATEMENT_TIMEOUT_MS`, default 60 s, set at the start of
   every transaction with `SET LOCAL statement_timeout`. `connect()` opens its connections with
   `cursor_factory=TimedCursor` (psycopg's public hook); the cursor sends the `SET LOCAL` before the first statement
   after a commit or rollback, which is where psycopg opens a transaction. `SET LOCAL` comes before any query, so
   the many `SET TRANSACTION ISOLATION LEVEL ...` calls still work (tested). The first version set it once per
   session; through Neon's pooler (PgBouncer, transaction mode) the next transaction may run on a server
   connection that never had it, and Neon's guide recommends `SET LOCAL` for exactly this. The session setting is
   gone, so nothing is left on a pooled server connection for another client. Cost: one round trip per
   transaction. `execute`, `executemany`, `stream` and `copy` are covered (`stream` and `copy` after the
   re-check). Not covered: autocommit connections (`connect()` makes none) and a `with db.transaction():` that
   is the first thing on an idle connection (psycopg sends that BEGIN itself; all five blocks in the code today
   follow a query). A `psycopg.Connection` subclass would cover `transaction()`, but it has to be opened with
   its own `TimedConnection.connect()`, which bypasses `psycopg.connect`: the seam the connection-retry tests in
   `tests/unit/accounting/test_demo_integration_contracts.py` (outside this package's files) patch, so they would
   break. The other ways in (swapping `__class__` after connecting, overriding psycopg's internal BEGIN) are not
   clean. Recorded as a follow-up; the optional `ALTER ROLE` in the debug note covers both on the server. Not a startup parameter: PgBouncer refuses the ones it does not track. The
   start-up log prints the timeout a fresh transaction gets and the role's server default.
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
   and the package asks only that a scanner error refuse when scanning is on. After review, an `UPLOAD_MALWARE_SCAN`
   that is not `off`, `clamd` or `required` is refused too.
8b. **`APP_ENV` is one rule** (added after review): `app_env()` and `is_production_env()` in
   `database/connection.py`, used by `main.is_production()` and by `encryption_options()`. The API refuses to start
   unless `APP_ENV` is `production`, `development` or `test` (`app_env_problem`). On Render, which sets `RENDER`
   on every service, an unset `APP_ENV` counts as production, `development` or `test` refuse to start (re-check:
   a dashboard value of `development` would have switched off the encryption and start checks and brought back
   `/docs`), and the production rules apply whatever `APP_ENV` says, so `manage.py migrate`, which has no start
   check, still requires encryption there. A misspelt value gets the production rules until the start refuses
   it; only a local run with `APP_ENV` unset counts as not production, and it is refused at start. `/docs`,
   `/redoc` and `/openapi.json` are served only with `APP_ENV=development` off Render. `.env.example` now says `APP_ENV=development`
   (was empty), so a fresh local `.env` still starts; `docs/LOCALHOST.md` already asks for that value.
9. **Scanner errors fail closed.** `clamd` now behaves like `required`: a scanner that cannot be reached or gives
   no clear answer refuses the upload. In `validate_uploaded_bytes` these errors (`SCANNER_ERROR_CODES`) answer 503
   through the refusal helper with the scanner's code, because the fault is the server's and the person can try
   again. Infected files and bad files keep their existing 422 string answers, so the upload screen's messages do
   not change. After review, ERP attachments (`add_file`) answer the same way: a coded 503 for a scanner fault and
   a coded 422 `UPLOAD_MALWARE_DETECTED`, both with `requestId`, instead of plain 422 strings.
9b. **Migrations run without the timeout** (added after review): `apply_migrations` starts its one transaction with
   `SET LOCAL statement_timeout = 0`, so a slow backfill does not fail Render's pre-deploy `manage.py migrate`.
10. **CSV check** strips leading whitespace before looking for `=`, `+`, `-`, `@`, and still escapes a cell that
    starts with a tab or carriage return. A number with leading spaces (`" -125.50"`) is left alone, as before.
11. **Raw exception text in `main.py`**: the one place was `secret()`, which sent the `RuntimeError` text. It now
    answers "Sign-in is not configured on the server." and logs the reason. A test walks `main.py`'s syntax tree
    (`ast`, after review; the first version matched single lines) for any answer (`HTTPException`, a response,
    `refuse`) built inside an `except ... as name:` block from that name, in any spelling: `str(exc)`, an f-string,
    `exc.args`, a dict, several lines. `why=` (log only) and our own fields `code`, `detail`, `status_code`,
    `headers` are allowed. A second test proves the check catches each spelling.
12. **Session timeout applied, not removed.** `issue_session` reads the company's
    `workspace_settings.session_timeout_minutes` (15, 30, 60 or 480) and ends the session that many minutes after
    sign-in, never above the existing 8 hours, never below 15 minutes. It is an absolute limit, because the refresh
    already keeps the session's end time; an idle timer would need a schema change. No row: 8 hours, as before.
13. **Found while building: `main.py` used `json.dumps` without importing `json`** (`_audit_support_read`, the
    audit row for a Super Admin's support read). Ruff reported it as F821 on `features`. A support-session read
    would have failed with `NameError` and a 503. Fixed with the import, because it is a one-line fix in this
    package's file. The SPK-05 spike found the same bug independently (on `features` since commit 170ac11, 1
    December). After review a test sends a support-session read through the middleware and checks the audit row is
    written and the answer is not 503; on `features` the same test gets 503 (`NameError`).
14. **Log prefix of the unexpected-error line** (after review): that handler runs after `RequestGuard` has
    cleared the request, so its line said `request_id=-`. It now puts the request back for its own line. The size
    cap's message says KB (or bytes) below 1 MB instead of "0 MB".

## Review of PR #110 (merge after fixes): what was done

1. HIGH, timeout through the pooler: fixed, `SET LOCAL` per transaction (decision 6); pre-deploy step and optional
   `ALTER ROLE` in the debug note; start-up log line.
2. MEDIUM, `APP_ENV`: fixed (decision 8b).
3. CI does not run `tests/unit/security/`: not changed here; SEC-02 (PR #112) owns `.github/workflows/ci-cd.yml`
   and brings the whole suite with PostgreSQL.
4. LOW, migrations inherit the timeout: fixed (decision 9b), with a unit test and a PostgreSQL test.
5. LOW, refusal shape: fixed for ERP attachments (decision 9); an unknown `UPLOAD_MALWARE_SCAN` refuses a
   production start (decision 8).
6. LOW, "0 MB": fixed (decision 14).
7. LOW, log prefix: fixed for the app's line (decision 14). uvicorn's access and traceback lines: follow-up below.
8. LOW, exception-text test: replaced by the `ast` walk (decision 11).
9. Follow-ups recorded below, no code change.
10. `json` import: already fixed in the first commit; the test was added (decision 13).

## Re-check of PR #110 at c132f32 (merge, after three small fixes): what was done

1. `development` or `test` on Render: fixed, refused at start, and Render always gets the production rules
   (decision 8b).
2. ERP attachment 422: no change to the shape needed. The frontend's API client (`src/lib/api/client.ts`,
   `readError`, on the frontend's `features` at d2c4c47) shows `detail.message` when `detail` is an object, and
   `uploadAttachment` goes through that client; `detail.message` is the same sentence as before SEC-04 ("The
   attached file failed the malware scan."), now pinned by a test. No frontend change.
3. `stream` and `copy`: covered, with a PostgreSQL test. `transaction()` and autocommit: follow-up, reason in
   decision 6.

## How it was checked

- After the re-check fixes: 82 tests in `tests/unit/security/test_fail_closed.py`, all passing on a schema-loaded local
  database; the security and unit suites show 113 failed / 1769 passed / 2 skipped against 113 failed / 1689
  passed on `origin/features` 40a063d, with the same 84 failing names (no new one). The support-session and
  slow-migration checks fail on `features` and pass here.
- First version: 40 tests, one group per "Done when" item, all passing against a
  disposable local PostgreSQL 18 on 127.0.0.1:55442 with the schema loaded (`manage.py migrate`, which also ran
  through the new connection code). The same file cannot even be collected against `origin/features` (the names it
  tests do not exist there).
- The security and unit suites, before (`origin/features` at 40a063d) and after, run the same way: the comparison
  is in the pull request.
- `ruff check` on the four changed source files: the same findings as on `features`, less F821 (the `json` fix).
- A production import (`APP_ENV=production`) shows `/docs`, `/redoc` and `/openapi.json` answer 404.

## Not tested

- Nothing ran against Render or Neon, and no PgBouncer ran locally. That `SET LOCAL` holds through Neon's pooler
  rests on Neon's connection-pooling page and on PostgreSQL's rules for `SET LOCAL`; the local test shows each
  fresh transaction gets the timeout and the session keeps none.
- The production start refusal was tested through `lifespan` in-process, not by starting uvicorn on Render.
  Whether Render keeps the previous deploy serving when the new one refuses to start was not tested.
- No real ClamAV daemon; the scanner was replaced by a fake in the tests.
- The frontend was not run. Its API client was read (frontend `features`, d2c4c47): it shows `detail.message` for
  an object `detail`, so the coded refusals (origin, size cap, scanner, ERP attachments) still show their
  sentence.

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
- **`ALTER ROLE ... SET statement_timeout = '60s'`** on the hosted database, to cover the two cases the
  per-transaction setting does not (Jonathan's call: a shared-database change; steps in the debug note).
- **The timeout for `transaction()` from idle, and autocommit, in code** (`transaction()` done in FIXES-18C): a `TimedConnection` subclass opened
  with its own `connect()`, together with moving the connection-retry tests in
  `tests/unit/accounting/test_demo_integration_contracts.py` to patch that call (decision 6).
- **Team note**: once this merges, every local `.env` needs `APP_ENV=development` (or `test`).
- **`sslmode=verify-full` with `sslrootcert=system`**, which also checks the server's certificate and name. It
  needs libpq 16 or later. `requirements.txt` installs `psycopg[binary]`, which bundles its own libpq; on the
  machine that ran these tests it reports libpq 18.0.4 (`psycopg.pq.version()` = 180004, Windows wheel). Check the
  same call on Render (Linux wheel) before switching `DATABASE_URL`.
- **Settings label**: the session timeout is a maximum session length from sign-in, not an idle timer, so the
  frontend's Settings page should call it "maximum session length".
- **CORS headers on the 413, 403 and 503 answers**: `RequestGuard`'s 413, `protect_requests`' 403 and the 503
  handler are all made outside `CORSMiddleware` (the innermost middleware), so they carry no
  `Access-Control-Allow-Origin`, and a browser calling the API directly from another origin sees a CORS error
  instead of the coded body. Not checked here how the deployed frontend calls the API; if it calls it directly,
  add the headers to those three answers.
- **uvicorn's access and traceback lines** have no `request_id`: they need a `--log-config` file in Render's start
  command (`render.yaml`), which is deployment configuration outside SEC-04's files.
- **CI coverage** of `tests/unit/security/` arrives with SEC-02 (PR #112).
