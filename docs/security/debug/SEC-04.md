# How to debug SEC-04 (fail closed and expose less)

SEC-04 makes errors and missing settings refuse instead of letting things through, and gives every request an ID.
Spec: [docs/specs/SEC-04.md](../../specs/SEC-04.md).

## Before the deploy: settings to check on Render

**Read this first.** The API now refuses to start unless `APP_ENV` is `production`, `development` or `test`, and
in production it also refuses to start when a setting below is unsafe. The start-up error names the variables,
never their values:

```
RuntimeError: Refusing to start: APP_ENV must be production, development or test (on Render an unset APP_ENV counts as production). See docs/security/debug/SEC-04.md.
RuntimeError: Refusing to start: on Render APP_ENV must be production (development and test switch off the production checks). See docs/security/debug/SEC-04.md.
RuntimeError: Refusing to start in production: AI_DAILY_LIMIT must be above 0; AI_INJECTION_GUARD must not be off. See docs/security/debug/SEC-04.md.
```

Render normally keeps the previous deploy serving when a new one fails its health check, but that was not tested
for SEC-04. Check every row on the backend service's **Environment** page before deploying. Apart from
`APP_ENV`, "unset" is always safe: the default applies.

| Variable | What SEC-04 refuses | Safe value | Default when unset |
|---|---|---|---|
| `APP_ENV` | anything but `production`, `development` or `test` (any case, spaces trimmed), everywhere; on Render (which sets `RENDER` itself) anything but `production`. Render always gets the production rules, and a misspelt value such as `prod` gets them anywhere, until the start refuses it | exactly `production` on Render (already in `render.yaml`) | on Render: `production`. Anywhere else: refused |
| `DATABASE_URL` | an `sslmode` of `disable`, `allow` or `prefer` | Neon's URL as given, with `sslmode=require` (or no `sslmode`: the app then asks for `require`) | none |
| `PGSSLMODE` | `disable`, `allow` or `prefer` when the URL names no `sslmode` | unset (`render.yaml` does not set it) | unset |
| `AI_DAILY_LIMIT` | 0, below 0, or not a whole number | unset, or a number above 0 | 500 extraction AI calls per company per day |
| `UPLOAD_RATE_LIMIT` | as above | unset, or above 0 | 60 uploads per user per 10 minutes |
| `AI_ASSIST_USER_LIMIT` | as above | unset, or above 0 | 20 Ask questions per user per 10 minutes |
| `AI_ASSIST_TENANT_DAILY_LIMIT` | as above | unset, or above 0 | 200 Ask questions per company per day |
| `AI_ASSIST_TENANT_DAILY_TOKENS` | as above | unset, or above 0 | 150000 Ask tokens per company per day |
| `MAX_REQUEST_BYTES` (new) | as above | unset, or at least 22000000 so a 20 MB upload still fits | 26214400 (25 MB) |
| `DB_STATEMENT_TIMEOUT_MS` (new) | as above | unset, or a number of milliseconds above 0 | 60000 (60 s) |
| `AI_INJECTION_GUARD` | `off`, `0`, `false`, `no` (any case) | unset, or `on` | on |
| `UPLOAD_MALWARE_SCAN` | anything but `off`, `clamd` or `required` (any case) | `off` (today's `render.yaml` value) until a ClamAV daemon is reachable; see below | `off` |

### Before the deploy: the database statement timeout (Jonathan)

1. Look at the host in `DATABASE_URL` on Render (do not paste the URL anywhere). A host with `-pooler` in its
   first part (`ep-...-pooler.<region>.aws.neon.tech`) goes through Neon's PgBouncer in transaction mode; one
   without it is a direct connection.
2. Either way SEC-04 sets the timeout inside every transaction (`SET LOCAL`), so it holds through the pooler. One
   small gap remains: a single statement on an autocommit connection (the app makes none). A
   `with db.transaction():` block that is the first thing on an idle connection is covered since FIXES-18C. To close
   the gap on the server too, **optionally** run, on the Neon database, as its owner:

   ```sql
   ALTER ROLE <the role in DATABASE_URL> SET statement_timeout = '60s';
   ```

   This changes the shared database, so it is Jonathan's to run or approve; SEC-04 does not run it. It applies to
   new server connections only (Neon: pooled connections already open keep the old value until they close), and
   to every client using that role, `psql` sessions included. `manage.py migrate` is not affected: it switches
   the timeout off for its own transaction. To undo: `ALTER ROLE <role> RESET statement_timeout;`.
3. After the deploy, the start-up log shows what is in effect:
   `Database statement_timeout: 1min in each transaction (server default for this role: 0ms)`. The second value
   becomes `60000ms` once the `ALTER ROLE` is in place.

Two settings are not refused but change behaviour:

| Variable | What changed | What to do |
|---|---|---|
| `UPLOAD_MALWARE_SCAN` | `clamd` used to let a file through when the scanner failed. Now `clamd` and `required` both refuse the upload with 503 when ClamAV cannot be reached or gives no clear answer, for Inbox uploads and ERP attachments alike | Keep `off` (today's `render.yaml` value) until a ClamAV daemon is reachable on `CLAMAV_SOCKET`. Switching it on without one refuses every upload |
| `LOG_LEVEL` | The app's own log lines now reach the log at this level, each with `request_id=`. Before, only warnings and errors did, without an ID | `INFO` (today's value) is fine. Expect more lines in Render's log (every INFO line, from the app and its libraries) |

Also after the deploy:
- `/docs`, `/redoc` and `/openapi.json` answer 404 everywhere except `APP_ENV=development`. Browse them on a local
  run with `APP_ENV=development` (the `.env.example` value).
- `manage.py migrate` (Render's pre-deploy step) goes through the same connection code, so an unencrypted
  `DATABASE_URL` stops the migration too, with the same message. The migration itself runs without the
  statement timeout, so a slow backfill does not fail the deploy.
- **For the team:** once this merges, every local `.env` needs `APP_ENV=development` (or `test`); an empty
  `APP_ENV` refuses to start. `.env.example` already has it.

### Quick check after the deploy

```powershell
curl.exe -i https://<the API host>/api/health            # 200, with an X-Request-ID header
curl.exe -s -o NUL -w "%{http_code}" https://<the API host>/docs   # 404
```

## Codes

Every refusal answers `{"detail": {"code": "...", "message": "...", "requestId": "..."}}` with the same ID in the
`X-Request-ID` header, through SEC-01's helper (`security/refusals.py`).

| Code | Status | Where | What it means | Reason in the log (`why=`) |
|---|---|---|---|---|
| `ORIGIN_NOT_ALLOWED` | 403 | any non-GET request (`main.py`, `protect_requests`) | The `X-Requested-With: AccountingIntelligence` marker is missing, or `Origin` is not an allowed frontend. Before SEC-04 this was the plain string "Request origin is not allowed." | `missing_marker`, `origin_not_allowed` |
| `REQUEST_TOO_LARGE` | 413 | any request with a body (`RequestGuard` in `main.py`) | The body is over `MAX_REQUEST_BYTES`. Refused from the `Content-Length` before the handler runs, or while the body is read when no length was sent | `declared_length`, `streamed_length` |
| `UPLOAD_MALWARE_SCANNER_UNAVAILABLE` | 503 | uploads (`validate_uploaded_bytes`) | Scanning is on and ClamAV could not be reached | the error type, for example `ConnectionRefusedError` |
| `UPLOAD_MALWARE_SCAN_FAILED` | 503 | uploads | ClamAV answered something other than clean or infected | `UPLOAD_MALWARE_SCAN_FAILED` |
| `UPLOAD_MALWARE_SCAN_MODE_INVALID` | 503 | uploads | `UPLOAD_MALWARE_SCAN` is not `off`, `clamd` or `required` (production no longer starts with such a value) | `UPLOAD_MALWARE_SCAN_MODE_INVALID` |
| the three codes above | 503 | ERP attachments (`services/routes/erp/attachments.py`, `add_file`) | The same, for a file attached to a bill or invoice. Before the review fix this was a plain 422 "The attachment could not be security-scanned." | as above |
| `UPLOAD_MALWARE_DETECTED` | 422 | ERP attachments | ClamAV found malware in the attachment | - |

Not refusals, but changed answers:
- **Unexpected error (503).** `{"detail": "Account service is unavailable. Check the backend configuration.",
  "requestId": "..."}`. The `detail` text is unchanged so the frontend still shows its message. The log line is
  `API failure at <path>: <error type> request_id=<id>` with the traceback.
- **Signing secret missing (503).** "Sign-in is not configured on the server." The reason is on the log line
  `Signing secret unavailable: ...`. Before SEC-04 the reason text itself was sent to the browser.

## The request ID

- `RequestGuard`, the outermost middleware in `main.py`, makes a new random ID (32 hex characters) for every
  HTTP request. A client's own `X-Request-ID` is ignored, so nobody can put text of their choosing into the log.
- It is kept in `request.state.request_id`, where `security/refusals.py` reads it, and returned in the
  `X-Request-ID` header of every answer (exposed to the browser through CORS).
- Every log line written while the request is served carries it: the format is
  `<time> <level> <logger> request_id=<id> <message>`. Lines from outside a request (start-up, the inline
  extraction worker's own loop) say `request_id=-`. The unexpected-error handler runs after `RequestGuard` has
  finished, so it puts the request back for its own line, which carries the right ID.
- Not covered: uvicorn's own lines (the access line `"GET /api/... HTTP/1.1" 200` and its "Exception in ASGI
  application" traceback) use uvicorn's format, which has no `request_id`. Adding it needs a `--log-config` file
  in Render's start command (`render.yaml`), outside SEC-04; it is a follow-up in the spec. The app's own
  `API failure at ... request_id=<id>` line carries the same traceback with the ID.
- `main.current_request_id()` and `main.current_request()` give the ID and the request to code that has no
  `request` argument.

### Find a request by its ID

1. Take `requestId` from the answer, or `X-Request-ID` from the browser's network tab.
2. Search Render's log (or the local terminal) for `request_id=<id>`. A refusal has
   `security_refusal code=... status=... request_id=<id> method=... path=... why=...`.
3. Sign-in events written by SEC-01 also hold it: `SELECT created_at, action, details FROM audit_logs WHERE
   details LIKE '%request_id=<id>%';` (a local database; never the shared one without Jonathan's approval).

## The statement timeout

`DB_STATEMENT_TIMEOUT_MS` (default 60 s) is set at the start of every transaction: each cursor of `connect()`
(`TimedCursor` in `database/connection.py`) sends `SET LOCAL statement_timeout = <ms>` before the first statement
after a commit or rollback, whether that statement is `execute`, `executemany`, `stream` or `copy`. A `with db.transaction():` block that opens
the transaction itself, and a named cursor, are covered by `TimedConnection` (FIXES-18C). That costs one extra round trip per transaction. A statement that runs longer is
cancelled with `QueryCanceled` ("canceling statement due to statement timeout"); a request then gets the
general 503 and the log line names `QueryCanceled`. Lock waits count too: a request waiting more than 60 s for
a row lock is cancelled rather than hanging.

Why per transaction: Neon's `-pooler` endpoint is PgBouncer in transaction mode, so each transaction may run on
a different server connection, and a session `SET` stays on the one it ran on, where another client inherits it
(Neon's connection-pooling page lists `statement_timeout` among the settings that carry over, and recommends
`SET LOCAL`). `SET LOCAL` ends with its transaction, so nothing is left behind. A startup parameter is not an
option either: PgBouncer refuses the ones it does not track. The first SEC-04 version used a session `SET`; the
review found it did not hold through the pooler.

What is not covered, and the optional server-side cover (`ALTER ROLE`), is in the pre-deploy section above.
`apply_migrations` (`manage.py migrate`) runs `SET LOCAL statement_timeout = 0` first, so the whole migration,
one transaction, has no limit. To see the value a transaction gets, run `SHOW statement_timeout;` through the app's
connection (`1min`), or read the start-up log line `Database statement_timeout: ...`.

## The session timeout

The Settings page's "session timeout" (`workspace_settings.session_timeout_minutes`: 15, 30, 60 or 480) was saved
but never used. Now `issue_session` reads the company's value and the session (the refresh token) ends that many
minutes after sign-in, never later than 8 hours. It is the longest a sign-in lasts, not an idle timer: the
refresh keeps the original end time, as before (the Settings label should say "maximum session length"; a
frontend follow-up). A company with no saved row keeps 8 hours. Sessions issued
before a change keep their end time; the new value applies from the next sign-in.

## Reproduce locally

Use a disposable local PostgreSQL. Never the shared database.

```powershell
$env:TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:55442/sec04_check"   # a database with the schema loaded
.venv\Scripts\python.exe -m pytest tests/unit/security/test_fail_closed.py -q -p no:cacheprovider
```

By hand, against `uvicorn main:app` on a local database:

```powershell
# ORIGIN_NOT_ALLOWED: no marker header
curl.exe -i -X POST http://127.0.0.1:8000/api/auth/login -H "Content-Type: application/json" -d "{}"
# REQUEST_TOO_LARGE: start the API with $env:MAX_REQUEST_BYTES = "100", then send more than 100 bytes
curl.exe -i -X POST http://127.0.0.1:8000/api/auth/login -H "X-Requested-With: AccountingIntelligence" -H "Origin: http://localhost:3000" -H "Content-Type: application/json" -d "{\"email\":\"someone@example.test\",\"password\":\"$('x' * 200)\"}"
# The production start refusal, without touching any database
$env:APP_ENV = "production"; $env:AI_DAILY_LIMIT = "0"; .venv\Scripts\python.exe -c "import main; print(main.production_setting_problems())"
# Which environment the app thinks it is in (production, development, test, or "" = refused at start)
.venv\Scripts\python.exe -c "from database.connection import app_env, is_production_env; print(repr(app_env()), is_production_env())"
```

A scanner refusal needs `UPLOAD_MALWARE_SCAN=clamd` and no ClamAV daemon on `CLAMAV_SOCKET`; any upload then
answers 503 `UPLOAD_MALWARE_SCANNER_UNAVAILABLE`.
