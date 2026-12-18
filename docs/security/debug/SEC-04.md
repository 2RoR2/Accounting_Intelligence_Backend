# How to debug SEC-04 (fail closed and expose less)

SEC-04 makes errors and missing settings refuse instead of letting things through, and gives every request an ID.
Spec: [docs/specs/SEC-04.md](../../specs/SEC-04.md).

## Before the deploy: settings to check on Render

**Read this first.** With `APP_ENV=production` the API now refuses to start when a setting below is unsafe. The
start-up error names the variables, never their values:

```
RuntimeError: Refusing to start in production: AI_DAILY_LIMIT must be above 0; AI_INJECTION_GUARD must not be off. See docs/security/debug/SEC-04.md.
```

Render normally keeps the previous deploy serving when a new one fails its health check, but that was not tested
for SEC-04. Check every row on the backend service's **Environment** page before deploying. "Unset" is always
safe: the default applies.

| Variable | What SEC-04 refuses in production | Safe value | Default when unset |
|---|---|---|---|
| `APP_ENV` | (turns the checks on) | `production` (already in `render.yaml`) | not production |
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

Two settings are not refused but change behaviour:

| Variable | What changed | What to do |
|---|---|---|
| `UPLOAD_MALWARE_SCAN` | `clamd` used to let a file through when the scanner failed. Now `clamd` and `required` both refuse the upload with 503 when ClamAV cannot be reached or gives no clear answer | Keep `off` (today's `render.yaml` value) until a ClamAV daemon is reachable on `CLAMAV_SOCKET`. Switching it on without one refuses every upload |
| `LOG_LEVEL` | The app's own log lines now reach the log at this level, each with `request_id=`. Before, only warnings and errors did, without an ID | `INFO` (today's value) is fine. Expect more lines in Render's log (every INFO line, from the app and its libraries) |

Also after the deploy:
- `/docs`, `/redoc` and `/openapi.json` answer 404 on the hosted API. Use a local run (`APP_ENV` unset) to browse them.
- `manage.py migrate` (Render's pre-deploy step) goes through the same connection code, so an unencrypted
  `DATABASE_URL` stops the migration too, with the same message.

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
| `UPLOAD_MALWARE_SCAN_MODE_INVALID` | 503 | uploads | `UPLOAD_MALWARE_SCAN` is not `off`, `clamd` or `required` | `UPLOAD_MALWARE_SCAN_MODE_INVALID` |

ERP attachments (`services/routes/erp/attachments.py`) call the scanner directly and already refused any scanner
error with 422 "The attachment could not be security-scanned."; with `clamd` that now happens on a scanner failure
too. Their answer shape belongs to that file's owner.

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
  extraction worker's own loop) say `request_id=-`.
- `main.current_request_id()` and `main.current_request()` give the ID and the request to code that has no
  `request` argument.

### Find a request by its ID

1. Take `requestId` from the answer, or `X-Request-ID` from the browser's network tab.
2. Search Render's log (or the local terminal) for `request_id=<id>`. A refusal has
   `security_refusal code=... status=... request_id=<id> method=... path=... why=...`.
3. Sign-in events written by SEC-01 also hold it: `SELECT created_at, action, details FROM audit_logs WHERE
   details LIKE '%request_id=<id>%';` (a local database; never the shared one without Jonathan's approval).

## The statement timeout

`DB_STATEMENT_TIMEOUT_MS` (default 60 s) is set on each new database connection with
`set_config('statement_timeout', ...)`, before the caller's first transaction. A statement that runs longer is
cancelled with `QueryCanceled` ("canceling statement due to statement timeout"); a request then gets the
general 503 and the log line names `QueryCanceled`. Lock waits count too: a request waiting more than 60 s for
a row lock is cancelled rather than hanging.

It is a session setting, not a startup parameter, because PgBouncer (Neon's `-pooler` endpoint) refuses startup
parameters it does not track. Through a transaction pooler a session setting stays on the server connection it
was made on and is not guaranteed for the next transaction (Neon's connection-pooling page says
`statement_timeout` carries over between clients). Every client of this app sets the same value, so nothing is
set wrongly, but on a pooled URL a transaction can run on a server connection no client has set yet. The sure
way there is a role setting, `ALTER ROLE <app role> SET statement_timeout = '60s'`: a change to the shared
database, so Jonathan's call. A direct (non-pooled) URL always has it.

## The session timeout

The Settings page's "session timeout" (`workspace_settings.session_timeout_minutes`: 15, 30, 60 or 480) was saved
but never used. Now `issue_session` reads the company's value and the session (the refresh token) ends that many
minutes after sign-in, never later than 8 hours. It is the longest a sign-in lasts, not an idle timer: the
refresh keeps the original end time, as before. A company with no saved row keeps 8 hours. Sessions issued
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
```

A scanner refusal needs `UPLOAD_MALWARE_SCAN=clamd` and no ClamAV daemon on `CLAMAV_SOCKET`; any upload then
answers 503 `UPLOAD_MALWARE_SCANNER_UNAVAILABLE`.
