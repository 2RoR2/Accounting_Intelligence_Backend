# OPS-01 · Let an idle API leave the database alone

## Package text (brief from the coordinating session, 18 December 2026)

- Why: the Neon free plan gives 100 compute-unit-hours (CU-hours) per project per month, and a compute is
  suspended only after 5 minutes with no queries. The old project ran out on 16 December 2026 because its
  compute never suspended (about 110 CU-hours by mid-month), which took the site down. The new project
  (0.25-0.5 CU) would run out again in mid-January.
- Goal: find everything that touches the database while the app is idle, and make the idle app leave
  PostgreSQL alone long enough for Neon to scale to zero, without breaking job processing.
- Touches: `services/queue/inline.py`, `services/routes/workspace/routes.py` (the health route), `main.py`
  (one call in the request middleware), `render.yaml` (one new setting), docs; new tests
  `tests/unit/ops/test_idle_database.py` and `tests/integration/test_idle_queue_postgres.py`.
- Done when: an idle app makes no query and holds no connection for at least 10 minutes, apart from anything
  justified; upload processing and stale-job recovery still work, with tests.
- Measure: every query and connection during 15 idle minutes against a throwaway local PostgreSQL with
  `log_statement=all`, with the `render.yaml` queue settings and a health check every 5 seconds, before and
  after.
- Not allowed: connecting to Neon, changing Render or Neon settings, deploying.

## What kept the database awake

Measured on `origin/features` (7a51e3f), API started with the `render.yaml` queue settings
(`QUEUE_BACKEND=inline`, `INLINE_WORKERS=1`, `INLINE_SUPERVISOR=true`, `INLINE_RECOVER_ON_START=true`,
`QUEUE_SUPERVISOR_INTERVAL_SECONDS=5`, `DB_POOL_SIZE=0`), nothing uploaded, `GET /api/health` every 5 s:

| Source | Code | In 15 idle minutes |
|---|---|---|
| Queue supervisor, lease release | `inline.release_orphaned_leases` (`UPDATE pending_jobs`) | 164 |
| Queue supervisor, recovery | `durable.recover_expired_jobs` (`SELECT ... FOR UPDATE OF d SKIP LOCKED`) | 164 |
| Queue supervisor, dispatch | `durable.dispatch_due_jobs` (`SELECT ... LIMIT %s`) | 165 |
| Health check | `workspace/routes.py health()` (`SELECT 1 FROM web_sessions LIMIT 1`) | 161 |
| Every connection | `BEGIN`, `SET LOCAL statement_timeout`, `COMMIT` (`database/connection.py`) | 654 each |

654 connections and 2,616 statements; the longest gap between two statements was 6.1 s. Either source alone
(the supervisor every ~5.5 s, Render's health check every few seconds) keeps a Neon compute awake around the
clock. No connection stayed open between queries (`pg_stat_activity` showed 0 app connections at every
sample), because `DB_POOL_SIZE=0` opens and closes one per `connect()`.

Live evidence from the coordinating session (Neon console figures, not measured here): the new project's main
branch, created at 07:03 UTC on 18 December 2026, had been active 11,836 s (about 3.3 h) of the first 5.2 h by
12:15 UTC, with about 1.5 h of that real seeding. The rest is consistent with the idle polling above.

Neon's [compute lifecycle](https://neon.com/docs/introduction/compute-lifecycle) page: a compute is suspended
when "there are no active queries for 5 minutes"; an idle-in-transaction session counts as active, and "only
the truly inactive connections are closed". So an idle open connection does not by itself stop scale to zero;
queries do. The optional pool (`DB_POOL_SIZE>0`) keeps only connections that ended idle and clean, and checks
one with `SELECT 1` before reuse after 60 s, so it needs no change. Render runs the health check every few
seconds and the interval cannot be changed ([Render health checks](https://render.com/docs/health-checks)).

## Decisions made while building

1. **`/api/health` no longer queries the database.** It is a liveness check: Render restarts an instance that
   fails it for 60 s, and restarting the API does not fix a database outage. Start-up still refuses to come
   up without a reachable database with the expected schema (`check_schema_compatibility` in the lifespan),
   so a deploy is never marked live without one. No separate deep check was added; any API call that signs
   in shows the database is reachable.
2. **The supervisor polls only while there is work.** After each cycle it asks one question,
   `has_open_jobs()`: is any job in the queue scope `pending` (due now or later), `dispatched` or
   `processing`? If not, and nothing runs in this process, it stops polling. Finished jobs never change again,
   so with no open job a cycle can find nothing until a new job is written. While a job is open it polls every
   `QUEUE_SUPERVISOR_INTERVAL_SECONDS` as before, so lease recovery, held re-reads and retry back-offs behave
   exactly as they did. A failing cycle (the database waking up) also keeps polling.
3. **What wakes it.** Every job this process starts goes through `inline.submit()`, which now wakes the
   supervisor, so a running document's lease is watched. Uploads already dispatch at once
   (`attempts.dispatch_scheduled`), unchanged. A job written by another process (a stopped
   `manage.py reread-documents`, a teammate's API on the same database) sends no wake-up, so a signed-in
   user's request calls `inline.nudge()` once it has been answered (`main._nudge_queue_after`), which runs one
   cycle if the supervisor is idle and the last cycle is at least a minute old. The database is awake for
   that request anyway, so the extra cycle costs no compute time. Only a request under `/api/` (not
   `/api/health`, not `OPTIONS`) that succeeded (status below 400) and carries a validly signed access token
   counts. The token check is a local signature check with no query. The Render URL is public, and scanners
   and bots (`GET /`, `/wp-login.php`, `/.env`, 404s, 401s, forged cookies) hit it a few times an hour; if
   each one ran a cycle it would wake Neon for 5 minutes and undo much of the saving (coordinator review). As a last safety net an idle supervisor runs one cycle every
   `QUEUE_SUPERVISOR_IDLE_SECONDS` (default 21600, 6 hours; `0` waits only for a wake-up; otherwise 60-86400,
   checked at start-up). Four wake-ups a day cost about 4 × 5 minutes at 0.25 CU, about 2.5 CU-hours a month.
4. **Start-up is unchanged.** The first cycle runs at once, so a lease left by the previous process (a deploy
   or a crash) is still found; its open job keeps the supervisor polling until
   `INLINE_STALE_LEASE_SECONDS` passes, the lease is released, and the retry runs.
5. **Not changed:** the legacy RQ supervisor (`services/queue/queue_supervisor.py`), which is off on Render;
   the connection pool (see above); `INLINE_RECOVER_ON_START`.

## Settings for Render

`render.yaml` adds `QUEUE_SUPERVISOR_IDLE_SECONDS=21600`. Values to have on the live service (one 512 MB
instance; its current values are not visible to the tools, so check them in the dashboard):

| Variable | Value |
|---|---|
| `QUEUE_SUPERVISOR_IDLE_SECONDS` | `21600` (new) |
| `QUEUE_BACKEND` | `inline` |
| `INLINE_SUPERVISOR` | `true` |
| `INLINE_WORKERS` | `1` |
| `INLINE_RECOVER_ON_START` | `true` |
| `QUEUE_SUPERVISOR_INTERVAL_SECONDS` | `5` (now used only while a job is open) |
| `WEB_CONCURRENCY` | `1` (each worker process runs its own supervisor) |
| `DB_POOL_SIZE` | `0` |
| Health check path | `/api/health` | If the service is not synced from the Blueprint, add the
variable in the dashboard; when it is missing the code uses 21600 anyway. Neon's own scale-to-zero setting
must stay at its default 5 minutes.

## How it was checked

Idle measurement, 15 minutes each, throwaway PostgreSQL 18 on 127.0.0.1 with `log_statement=all` and
connection logging, `render.yaml` queue settings, `APP_ENV=development` (production refuses to start without
object storage; the queue and health code paths are the same), `GET /api/health` every 5 s, and
`pg_stat_activity` sampled about once a minute. Counts are for the app's database only, after start-up.

| | Before (`origin/features` 7a51e3f) | After (this branch) |
|---|---|---|
| Health checks answered | 161 | 159, all 200 |
| Connections opened | 654 | 0 |
| Statements | 2,616 | 0 |
| Longest gap between statements | 6.1 s | the whole 15 minutes |
| App connections open at any sample | 0 | 0 |

Start-up is the same once-off burst on both sides: 6 connections and 26 statements within about 2 seconds
(schema check, statement-timeout log line, first queue cycle). After it the new API logs
`Queue idle: no open jobs; the supervisor stops polling until there is work` and stays silent.

Public-URL traffic while idle (after the coordinator's review): the API was started idle and sent, every
10 s for 2.5 minutes (13 rounds), `GET /`, `/wp-login.php`, `/.env`, `/api/health`, `/api/does-not-exist`,
`/api/auth/me` and `/api/documents` without a session, `/api/documents` with a forged session cookie, and a
login `POST` from a foreign origin. Result: 0 statements, so no queue cycle ran. One request at a time:

| Request | Status | Connections opened |
|---|---|---|
| `/`, `/wp-login.php`, `/.env`, `/api/does-not-exist`, `/api/dashboard` | 404 | 0 |
| `/api/health` | 200 | 0 |
| `POST /api/auth/login` from a foreign origin | 403 | 0 |
| `/api/auth/me`, `/api/users`, signed out | 401 | 1, no statement |
| `/api/documents`, signed out or forged cookie | 401 | 2, no statement |

The last two rows are older behaviour that this package does not change: routes open a connection and then
check the token inside it (`require_workspace_user`, `session_user`, and the financial-path check in
`protect_requests`). An empty connection still wakes a suspended Neon compute. Scanners usually probe paths
like the first row, so this is a follow-up rather than part of this diff (see below).

Tests:

- `tests/unit/ops/test_idle_database.py` (no database): the health check opens no connection; health checks, scanner
  paths, 404s, `OPTIONS`, signed-out requests and a forged session cookie never nudge the queue, and only a
  successful `/api/` request with a valid access token does; with no open job the supervisor runs one cycle and waits; an open
  job or a failing cycle keeps it polling; a document handed to a worker wakes it; a request wakes it at most
  once a minute; the safety-net wait runs a cycle; `QUEUE_SUPERVISOR_IDLE_SECONDS` validation; the open-job
  query keeps the queue scope.
- `tests/integration/test_idle_queue_postgres.py` (full schema, disposable loopback database, real
  supervisor thread, dispatcher, claim fence and recovery; only OCR is replaced by a stub that claims and
  completes through the normal fences):
  an idle supervisor opens no connection and an upload is still read, then it goes quiet again;
  a lease left by a stopped process (valid for 20 more minutes, no heartbeat for 10) is released, failed as
  `LEASE_EXPIRED`, retried and read after a restart; a lease another live process still heartbeats is not cut
  and keeps the supervisor polling; a held job is dispatched when it falls due; a job another process wrote
  is found on the next request; the supervisor stops promptly while idle.

Results on this branch:

- `pytest tests/unit/ops tests/infrastructure/test_inline_queue.py tests/integration/test_inline_queue_flood.py
  tests/unit/docs/test_doc_paths.py`: 67 passed (after the review change).
- `pytest tests/integration/test_idle_queue_postgres.py` with `TEST_DATABASE_URL` on a local PostgreSQL 18:
  6 passed, run three times.
- Full suite without a database (`--ignore=tests/acceptance --ignore=tests/live`), this branch against
  `origin/features` run the same way: 125 failed on both; after the review change 124 failed, every name also
  failing on `origin/features`. The only name that differed was
  `test_risk_order.py::test_spot_check_is_stable_per_revision_and_about_one_in_twenty`, failing on
  `origin/features` only (a random spot check), and `test_doc_paths.py[docs/ARCHITECTURE.md]`, which failed on
  this branch until this file existed.
- `ruff check` on the changed Python files: no new findings (`main.py` and `workspace/routes.py` keep their
  existing ones, the same counts as on `origin/features`). `mypy services/queue/inline.py`: no issues.

## Monthly CU-hours for a quiet month

A CU-hour is one compute unit running for one hour. Neon bills the time the compute is active, and it stays
active until 5 minutes after the last query.

- Before: the compute never suspended, so even at the 0.25 CU minimum a month costs 0.25 × 744 h ≈ 186
  CU-hours, more when it scales towards 0.5. That matches the old project passing 100 by mid-month.
- After, a quiet month (the team uses the app on 20 days, about three separate half-hour sessions a day):
  sessions 20 × 3 × (30 + 5) minutes = 35 hours, 9-18 CU-hours at 0.25-0.5 CU; safety-net wake-ups
  4 a day × 5 minutes × 30 days = 10 hours, 2.5 CU-hours; deploys and migrations about 1 CU-hour.
  **About 12-22 CU-hours**, against the 100 allowed.
- A busy month (8 hours a day on 22 days) is 44-88 CU-hours, still inside the plan. An open browser tab on a
  page that polls counts as use (see follow-ups); a tab left open all month would cost the same as before.
- `QUEUE_SUPERVISOR_IDLE_SECONDS=0` saves the 2.5 CU-hours of safety-net wake-ups, at the cost of a job left
  by another process waiting until the next API request.

## Not tested

- Against Neon itself (not allowed): the suspend after 5 minutes is taken from Neon's documentation and the
  local query log, not observed on the Neon console. Check the compute's state in the console a few minutes
  after the deploy with no one using the app.
- The real OCR path inside the Postgres test (stubbed; it is unchanged by this package).
- The frontend. Pages that poll keep the database awake while a tab is open (see follow-ups).

## Follow-ups (not in this diff)

- The next biggest cost after this package. Frontend (`Accounting_Intelligence_Frontend`, `origin/features` a31b924): `validation-overview.tsx` refreshes every 10 s even in a
  hidden tab, and `dashboard.tsx` every 15 s while visible. A forgotten open tab keeps Neon awake; pause
  polling when the tab is hidden and stop after a few idle minutes.
- If an uptime monitor (UptimeRobot or similar) watches the site, point it at `/api/health` only.
- Signed-out requests to real API routes open a database connection before the token is checked (table
  above). Decoding the access token before `connect()` in `require_workspace_user`, `protect_requests` and the
  nine direct `session_user(db, request)` callers would stop that; about 28 tests replace `session_user`
  directly and would need the same pre-check in mind.
- The company seed tool keeps one transaction open for the whole seed: `company_lock` in
  `services/admin/company_seed.py` takes `pg_advisory_xact_lock` on a connection that then sits idle in a
  transaction while the seed works on other connections (`company_commands.py`). Neon ends sessions left idle
  in a transaction for 5 minutes, so seeding Neon from a laptop needed
  `PGOPTIONS="-c idle_in_transaction_session_timeout=0"`. A session-level `pg_advisory_lock` on an autocommit
  connection, released in a `finally`, would hold the same lock without an open transaction. Such a session
  also counts as active for Neon, so it keeps the compute awake for as long as it lasts.
