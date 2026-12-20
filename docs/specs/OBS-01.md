# OBS-01 · Logs and error reports

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, 13.7, approved 17 December)

- Goal and tier: when a request fails, a person is told and can find it (13.2). Moves no tier.
- Touches: new `services/observability/logging_config.py`; new `services/observability/errors.py`; new
  `services/routes/observability/routes.py`; `main.py` (one call at start-up, the handler for unhandled errors and
  the new routes; after AG-03); `requirements.txt` and `requirements.lock` if a client library is added (after
  SEC-02); new `tests/unit/observability/test_logging.py`.
- Needs: SEC-04 for the request ID; AG-03 merged first, because of `main.py`; SEC-02 for the lock file.
  `render.yaml` is not touched: the two settings are set in the host's dashboard and named in the runbook.
- Done when: each log line is one JSON object with the time, level, logger, request ID, company, user and route;
  `LOG_LEVEL` is honoured; a filter keeps document text, passwords, codes and keys out of log lines; an unhandled
  error is logged with its trace and request ID, and the response carries a code and the request ID and no longer
  says the account service is unavailable; when `ERROR_TRACKER_DSN` is set, unhandled errors go to the tracker with
  the request ID and without request bodies; a readiness route checks the database, for the uptime check to call.
- Measure: a seeded error gives one log line and one tracker event with the same request ID; a seeded secret in a
  log call comes out masked.
- **Decided (relayed), 17 December (4.11):** no error tracker until a staging host exists. Until then the builder
  adds no client library, so the two requirement files are not touched, and the tracker step of "Done when" and the
  tracker half of the measure wait. The error handler calls one function that only logs for now, so that a tracker
  is added in one place.
- Coordinator, round 8: the readiness route must not keep Neon awake. Reuse OPS-01's idle rules, or show it touches
  the database no more than `/api/health` does; otherwise make it a decision and take the conservative option. Add
  role-matrix rows for the new routes.

## What was built

- **`services/observability/logging_config.py`.** `main.py` calls `configure(_request_scope.get)` once at start-up,
  in place of the old record factory and `basicConfig`.
  - **Every record gets four fields:** `request_id` (SEC-04's), `company`, `user`, and `route` (the method and the
    route's template, e.g. `GET /api/documents/{document_id}`, never the path's query string).
  - **Company and user** come from `bind_identity`. `main.session_user` calls it when a session is read, and
    `main.require_workspace_user` calls it again when a support session binds a Super Admin to a company.
  - **The JSON handler.** When the process has no handler (as under uvicorn), one handler goes on the root logger.
    It writes one JSON object per line to standard error: `time` (UTC, milliseconds), `level`, `logger`, `message`,
    `requestId`, `company`, `user`, `route`, and `trace` when there is one. uvicorn's own loggers are sent to it, so
    access lines are JSON too.
  - **`LOG_LEVEL`** takes `DEBUG`, `INFO`, `WARNING` (or `WARN`), `ERROR` or `CRITICAL`. Anything else gives `INFO`
    and one warning line.
- **`MaskingFilter`**, on that handler, rewrites the message and the trace before a line is written.
  - **Labelled secrets** (passwords, tokens, keys, cookies, session IDs, DSNs, signatures, one-time and recovery
    codes) in `key=value`, `key: value` and JSON or dict form become `[masked]`.
  - **Pattern secrets** are masked wherever they appear: `Bearer` and `Basic` credentials, the password in a
    database URL, any JWT, and provider keys with a known prefix (`gsk_`, `sk-`, `ghp_`, `AKIA`, `AIza`, …).
  - **Labelled document text** (`raw_text=`, `ocr_text`, `document_text`, `page_text`, `full_text`, `markdown`)
    becomes `[document text]`.
  - **Long lines are cut.** A message over 2,000 characters is cut, since a long message is most likely document
    text. A trace is cut at 12,000.
- **`services/observability/errors.py`.** `report(exc, request_id=, route=)` is the one place an unhandled error
  goes. Today it writes one ERROR line with the trace and the request ID, on the `main` logger, with the message
  `API failure at <route>: <type> request_id=<id>` as before. `response_body(request_id)` is the answer:
  `{"detail": {"code": "UNEXPECTED_ERROR", "message": "Something went wrong on our side and the request was not
  completed. Quote this reference if you contact support.", "requestId": …}}`. That is the same shape as a security
  refusal, with no cause, exception text or connection detail.
- **`main.unexpected_error`** now calls `errors.report` and answers with `errors.response_body`. The answer keeps
  status 503 and the `X-Request-ID` header.
- **`GET /api/ready`** (`services/routes/observability/routes.py`, registered from `main.py`) checks the database
  (`SELECT 1`) without keeping a suspended Neon compute awake (below). It answers:
  - 200 `{"status": "ready", "database": "ok" | "idle", "checkedSecondsAgo": n | null}`;
  - 503 `{"status": "not_ready", "database": "unreachable", "code": "DATABASE_UNREACHABLE", "requestId": …}`.
  - No sign-in is needed, and nothing about any company is in the answer.
- **Role matrix:** `security/role_matrix/observability.routes.toml` has the row for `GET /api/ready` (anyone; Super
  Admin always), as `/api/health` has.

### Why the readiness route does not keep Neon awake

Neon suspends a compute after 5 minutes without queries, and any query, a `SELECT 1` included, restarts that clock.
`/api/health` stays as OPS-01 left it: no database at all, for Render's health check every few seconds. `/api/ready`
queries only in two cases:

1. **A signed-in request succeeded in the last 60 seconds.** This is OPS-01's own rule for real use, in
   `main._nudge_queue_after`: an `/api/` request, status below 400, with a validly signed access token, not
   `/api/health` and not `/api/ready`. That function now also calls `database_in_use()`. The database is awake
   then anyway, and the check can move its suspension by 60 seconds at most.
2. **The last check failed.** The route keeps checking until a check succeeds, so an outage stays visible after
   the users have gone.

Otherwise it answers `"database": "idle"` from the last check, without a query. There is at most one query every
30 seconds however often the route is called. The route's own query never counts as use, and neither does a
signed-in browser calling `/api/ready`. So an uptime check alone never wakes the database or keeps it awake.

## Decisions made while building (the conservative option each time)

1. **No error tracker and no client library** (decided 17 December). `requirements*` and `render.yaml` are
   untouched. `errors.report` is the single place a tracker joins later, with the request ID and without request
   bodies.
2. **The readiness route checks the database only while it is awake** (above). The trade-off is that while nobody
   uses the API, `/api/ready` says `idle` and does not prove the database is reachable. Start-up checks the schema,
   and the first signed-in request after an outage fails visibly and is logged with its request ID. Checking every
   time would keep Neon awake around the clock, which OPS-01 removed. A dedicated uptime check therefore sees
   "API up" while idle, and "API up and database reachable" while in use.
3. **The unhandled-error answer keeps status 503.** The package asks for a code, the request ID and no "account
   service" text; it does not ask for a new status. Moving to 500 could change how the frontend treats a failed
   request, so it is left as a follow-up.
4. **The answer's shape is a security refusal's** (`detail.code`, `detail.message`, `detail.requestId`), which the
   frontend already reads for refusals. Before, `detail` was a string and `requestId` sat beside it.
5. **The log message for an unhandled error is unchanged** (`API failure at … request_id=…`, logger `main`), so
   existing searches and the SEC-04 test keep working. The route in it is now the route's template.
6. **Masking errs towards hiding.**
   - Any label ending in `key`, `token`, `secret`, `password`, `code` and the like is masked, apart from a short list
     of names that are not secrets (`field_key`, `agent_key`, `period_code`, `tax_code`, …).
   - After `code=`, a value that looks like a reason code (`ORIGIN_NOT_ALLOWED`, `FS-BANK-CHANGE`) is kept, so
     refusals can still be found. Digits and mixed tokens (one-time, recovery and OAuth codes) are masked.
   - Unlabelled document text can only be caught by length. A short unlabelled fragment would pass, so no log
     call should put document text in a message: a follow-up checks the existing calls.
7. **Masking happens on the JSON handler, not on the record before every handler.** pytest's capture handlers
   still see the raw message, so existing log assertions keep working. Under uvicorn the JSON handler is the only
   one, so every line written is masked.
8. **Under pytest, or anywhere a handler already exists, `configure` adds the record fields and nothing else**, as
   `basicConfig` did before. The worker (`services/queue/worker.py`) and the RQ supervisor keep their own
   `basicConfig`: they are separate processes and outside the Touches (follow-up).
9. **`main.py` registers the readiness route itself**, as the Touches say ("the new routes" in `main.py`), rather
   than in `services/routes/registry.py`, which is outside the Touches.
10. **`main.py` changes beyond "one call, the handler and the routes":**
    - two `bind_identity` calls (in `session_user` and `require_workspace_user`), so the log lines can name the
      company and user;
    - one line in `_nudge_queue_after`, so the readiness route can reuse OPS-01's real-use rule.

    Both are needed for "Done when", and both are in `main.py`.
11. **Tests outside the Touches:**
    - `tests/unit/security/test_fail_closed.py`, the SEC-04 test that asserted the old answer text, now asserts the
      code and the request ID.
    - The role-matrix row (`security/role_matrix/observability.routes.toml`), which the coordinator asked for.

12. **`.gitleaksignore` (new, outside the Touches).** CI's secret scan flagged two synthetic values in the masking
    tests of the first commit (`7ee99db`): a `token=` in a seeded access line, and `AUTH_SECRET=`. The next commit
    rewrote both so they no longer look like keys. Pushed history cannot be rewritten (no force pushes), and the
    pull request's scan reads every commit in it. So the file lists exactly those two fingerprints, with the
    reason. The alternative is a fresh branch with one clean commit and this one closed; that is the coordinator's
    choice.

## How it was checked

On this laptop: PostgreSQL 18 on 127.0.0.1 (disposable local databases), Python 3.13, synthetic data only,
20 December 2026 (Kuching time). Base `origin/features` `d33c44f`.

```text
> .venv\Scripts\python -m pytest tests/unit/observability -q -p no:cacheprovider
43 passed

> $env:TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:55433/<disposable db>"
> .venv\Scripts\python -m pytest tests/integration/test_role_matrix_postgres.py tests/integration/test_idle_queue_postgres.py `
    tests/unit/observability tests/unit/security tests/unit/ops tests/unit/agents -q -p no:cacheprovider
10 failed, 524 passed, 2 skipped
# the same 10 fail on origin/features d33c44f, run the same way (test_api_hardening document preview x5,
# test_integration_safety x3, test_security TOTP and CSRF): no .env in the checkout, so no DATABASE_URL

> .venv\Scripts\python -m ruff check services/observability services/routes/observability tests/unit/observability `
    tests/unit/security/test_fail_closed.py
All checks passed!
> .venv\Scripts\python -m ruff check main.py      # 36 findings, the same 36 as origin/features' main.py
> .venv\Scripts\python -m mypy services/observability services/routes/observability/routes.py --ignore-missing-imports --explicit-package-bases
# no error in these files (one in database/connection.py, already on features)
```

**The measure:**
- *A seeded error gives one log line with the request ID.* `test_a_seeded_error_gives_one_log_line_with_the_request_id_and_a_coded_answer`
  breaks the database connection with an exception whose text holds a password and a database URL, then calls
  `GET /api/documents`. The result:
  - exactly one `API failure` line, at ERROR, with the answer's `X-Request-ID` and the route;
  - the trace is in the line, with the password and URL masked;
  - the answer is the coded body with no exception text in it.
- *A seeded secret in a log call comes out masked.* `test_a_seeded_secret_in_a_log_call_comes_out_masked` seeds 16
  secrets and texts: passwords, one-time and recovery codes, a reset token in a URL, a Bearer header, a database
  URL, a JWT, Groq and AWS keys, `AUTH_SECRET`, and labelled OCR text. None of them reaches the written line.
  Reason codes and ordinary lines are kept.
- *Neon stays asleep.*
  - `test_an_uptime_check_alone_never_touches_the_database`: 50 calls 5 minutes apart open no connection.
  - With use, there is at most one query per 30 seconds, and none once use stops.
  - A failure answers 503 with the code and keeps being checked until it recovers.
  - Only OPS-01's real-use requests count as use; a signed-in browser polling `/api/ready` does not.
- **The real server.** uvicorn ran with `LOG_LEVEL=INFO` against a disposable local database, and `/api/health`,
  `/api/health?token=…`, `/api/ready` and two refused sign-ins were called.
  - All 14 lines on standard error were JSON objects. That includes uvicorn's start-up and access lines.
  - The access lines carried the request ID and the route.
  - The `token` in the query string came out `[masked]`.
  - Refusal codes stayed readable.
  - `/api/ready` answered `{"status":"ready","database":"idle","checkedSecondsAgo":null}` without a query.

Full suite, run the same way on both sides: each side in its own scratch worktree, against its own new local
PostgreSQL 18 database, with no `.env`.

```
pytest tests -q -p no:cacheprovider -rfE --ignore=tests/acceptance --ignore=tests/live     -p tests.ci_known_failures --known-failures=.github/known-test-failures.txt
features d33c44f: 6 failed, 3915 passed, 31 skipped, 117 deselected, 1 xfailed
OBS-01 56c8a10:   4 failed, 3960 passed, 31 skipped, 117 deselected, 1 xfailed
```

No new failing test name. OBS-01's four failures are also on `features`:
- `test_lite_extraction::test_lifespan_warms_ocr_after_starting_the_supervisor`;
- the two `test_schema_remediation::StartupTests` tests;
- `test_security::test_totp_generation_and_secret_encryption`.

The two `test_statement_of_account_postgres` tests that failed only on the `features` side broke across Malaysian
midnight; #137 fixed them.

## Not tested

- The error tracker (decided: waits for a staging host).
- A signed-in request's log line naming its company and user was checked on a request scope in a unit test, not on
  the live server with a demo login.
- On Render: the uptime check, the dashboard settings and how Render's log view shows JSON lines. No hosted
  environment was used.

## Follow-ups (outside OBS-01's Touches)

- **Host settings (Jonathan):** set `LOG_LEVEL` on the Render service, and point an uptime check at `/api/ready`.
  Keep Render's health check on `/api/health`. Name both in `docs/RUNBOOK.md`.
- **The tracker**, when a staging host exists: add the client in `errors.report`, add `ERROR_TRACKER_DSN`, and
  update the requirement files after SEC-02.
- **Status 500 for unhandled errors**, if the frontend treats 500 and 503 alike.
- **Worker processes:** `services/queue/worker.py` and `services/queue/queue_supervisor.py` should call
  `logging_config.configure` too.
- **Check the existing log calls** for document text or other values that are not labelled.
