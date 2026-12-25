# Security architecture

How the backend keeps accounts, companies and the books safe, as built on `features` on 21 December 2026. Each
claim names the code and, where one exists, the test that proves it. The threat model is `docs/THREAT_MODEL.md`;
the rules for AI use are `docs/AI_USE_AND_SECURITY_POLICY.md` (GOV-01); the AI controls are `docs/AI_SECURITY.md`;
the agent runtime is in `services/agents/`; test evidence is `docs/SECURITY_TEST_RESULTS.md`; the debugging
notes of the security packages are in `docs/security/debug/`.

## Trust boundaries

1. **Browser to API.** Everything from the browser is untrusted: bodies, uploaded files, headers. The API accepts
   only the frontend's origins (`main.py`, `CORSMiddleware`), and every non-GET request must carry
   `X-Requested-With: AccountingIntelligence` and an allowed `Origin`, or `protect_requests` in `main.py` answers 403.
2. **API to database.** One PostgreSQL. It has no row-level security, so every query filters by company in code
   (below). In production the connection must be encrypted, and a statement timeout and a request-size cap
   (`MAX_REQUEST_BYTES`, 25 MB by default) apply (`main.py`, `database/connection.py`).
3. **API to outside services.** Object storage for files, the mail provider, and the model provider for reading
   documents (`docs/AI_ARCHITECTURE.md`). Uploaded text and model output are treated as data, never instructions.

## Sign-in and sessions (SEC-01)

- Passwords are hashed with Argon2id (`security/authentication.py`); a new password needs 8 to 256 characters with
  upper and lower case, a digit and a symbol.
- A session is two `HttpOnly` cookies: a 15-minute access token under `/api` and a refresh token under `/api/auth`,
  for at most 8 hours (`main.py`, `security/authentication.py`).
- Second factor: an authenticator code (TOTP). A code already used is refused inside its window; backup codes work
  once each. The authenticator seeds are encrypted under their own key, `TOTP_ENCRYPTION_KEY`, with
  `TOTP_ENCRYPTION_KEY_PREVIOUS` for rotation; older seeds still decrypt and are re-encrypted on next use.
- A password alone never replaces the second factor: re-enrolling needs the current code, a backup code, or a
  Super Admin's approval of a recovery request.
- Limits (`services/routes/security/routes.py`): 10 failed sign-ins or 10 wrong codes per account in 15 minutes,
  and 50 failures per client address in 15 minutes. The address is read from the proxy header
  `CLIENT_ADDRESS_PROXY_HOPS` places from the right (`security/events.py`). A wrong email and a wrong password get
  the same code, so the answer does not reveal which accounts exist. A reset code lasts 10 minutes.
- Every sign-in, failure, wrong code and recovery step is written to `audit_logs` without the password, code or
  secret (`security/events.py`).
- Test: `tests/unit/security/test_signin_hardening.py`.

## Roles and who may call what (RBAC-01, RBAC-03)

- Three roles sign in: accountant, local admin (both inside one company) and Super Admin (the platform). Agents are
  `users` rows with role `agent` and cannot sign in (`services/agents/principals.py`).
- `security/role_matrix/` holds one file per route module, giving for every route the roles it accepts and whether a
  Super Admin may call it never, only inside a support session, only outside one, or always. A test calls every
  registered route as each role and as nobody and compares the answer with the file; a route without a row fails:
  `tests/integration/test_role_matrix_postgres.py`.
- The agent routes refuse a Super Admin on every company route. A Super Admin places and lifts platform holds only
  (`services/routes/agents/platform_hold.py`; `tests/integration/test_platform_hold_postgres.py`).

## Company isolation and support sessions (SEC-03)

- Every company route takes the company from `tenant_scope(user)` in `main.py`. A Super Admin has a company only
  inside a support session.
- A **support session** is created with `POST /api/support-sessions` for one active company, a reason and 1 to 30
  minutes. It is read-only, bound to the admin who created it, expires and can be revoked. The paths in
  `PROTECTED_FINANCIAL_PREFIXES` (`main.py`: documents, records, bank, ledger, reports, exports, ERP, search,
  audit, AI audit, processing, users and others) need one for a Super Admin, except the short account list (`GET /api/users`: ids, name,
  email, role and status only, FIXES-18F1); each read through it writes a
  `PRIVILEGED_FINANCIAL_READ` audit row. A Super Admin is refused on the stored-permissions route in all cases.
- Test: `tests/integration/test_company_isolation_postgres.py` calls every route as another company's user and as a
  Super Admin without a session and finds none of the first company's rows; also
  `tests/unit/security/test_list_filters.py`.

## Uploads and fail-closed settings (SEC-04)

- `security/upload_guard.py` checks each upload before it is read: ZIP entry counts and expanded size, image pixel
  limits, and the virus scan (`UPLOAD_MALWARE_SCAN`: `off`, `clamd` or `required`). A scanner error refuses the
  upload when scanning is on.
- In production the API refuses to start when a cap (`AI_DAILY_LIMIT`, `UPLOAD_RATE_LIMIT`, the assistant limits,
  `MAX_REQUEST_BYTES`, `DB_STATEMENT_TIMEOUT_MS`) is 0, when `AI_INJECTION_GUARD` is off, or when the database
  connection is not encrypted (`production_setting_problems` in `main.py`). `/docs`, `/redoc` and `/openapi.json`
  are served in development only.
- Every answer carries `Cache-Control: no-store`, `X-Content-Type-Options`, `X-Frame-Options: SAMEORIGIN`,
  `Referrer-Policy` and `Permissions-Policy`, and HSTS in production (`main.py`).
- Test: `tests/unit/security/test_fail_closed.py`.

## Refusals, request IDs and logs (SEC-04, OBS-01)

- `RequestGuard` in `main.py` gives every request an ID, returned in `X-Request-ID`. Every security refusal goes
  through `security/refusals.py`: the answer is a reason code, a plain message and the request ID, and the server
  log line carries the same ID and an internal reason the client never sees.
- An unhandled error answers a code and the request ID, never exception text; the trace goes to the log
  (`services/observability/errors.py`).
- Log lines are JSON with the time, level, request ID, company, user and route. A filter masks passwords, codes,
  tokens, keys, database credentials and document text before a line is written
  (`services/observability/logging_config.py`; `tests/unit/observability/test_logging.py`). `GET /api/ready`
  checks the database for an uptime check (`services/routes/observability/routes.py`).

## Secrets

Secrets live only in environment variables, set on the host, and in a git-ignored `.env` on a laptop; `.env.example`
holds placeholders. `AUTH_SECRET` signs tokens and keys the audit hashes; `TOTP_ENCRYPTION_KEY` encrypts the
authenticator seeds. No route returns a key. The pipeline scans every push, and the whole history weekly, for
secrets (below).

## The audit log and alerts (SEC-05)

- `audit_logs` is append-only: a trigger refuses UPDATE, DELETE and TRUNCATE
  (`database/migrations/20261217_audit_logs_append_only.sql`; `tests/integration/test_audit_append_only_postgres.py`).
  The agent log is append-only and hash-chained per company (`services/agents/ledger.py`).
- `services/alerts/rules.py` raises an alert for: an authenticator set up again, repeated failed sign-ins (5 in 15
  minutes), a lane or agent paused, a lane stepped down, an agent-log chain check that failed, the stop switch used
  (including a platform hold), and a platform ceiling raised. The hourly job `services/agents/jobs/security_digest.py`
  mails each new alert once to the company's local admins and the platform admin, within daily caps, and sends a
  daily digest. It runs only while `AGENTS` is on; the events stay in the audit log either way.
- Test: `tests/unit/security/test_alert_rules.py`.

## The supply chain (SEC-02)

`.github/workflows/ci-cd.yml` installs every package with `--require-hashes` from `requirements.lock` or
`requirements-dev.lock`, pins every action by commit, checks downloaded tools against a SHA-256, audits both lock
files for known flaws (`pip-audit`, with expiring exceptions in `.github/pip-audit-known.txt`), scans for secrets
with gitleaks, and runs the test suite. The deploy job waits for a named approver in the "production" environment.
Dependabot proposes updates after a cooldown (`.github/dependabot.yml`).

## Not built yet

Postgres row-level security, an enforced content security policy, and SEC-08 to SEC-11, which are held until after
the core slice (plan 4.11). Two permission routes are marked "stored, not enforced" in
`security/role_matrix/admin.routes.toml`.
