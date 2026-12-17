# How to debug SEC-01 refusals (sign-in and authenticator recovery)

Every refusal on the sign-in and recovery routes answers in one shape, with the same ID in the `X-Request-ID`
response header:

```json
{"detail": {"code": "AUTH_INVALID_CREDENTIALS", "message": "Invalid email or password, or account is not active.", "requestId": "3f0c9b..."}}
```

The message never says why in detail. The reason is on the server's log line and, for most refusals, in an
`audit_logs` row, both found by the request ID.

## Codes

| Code | Status | Route | What it means | Reasons in the log (`why=`) |
|---|---|---|---|---|
| `AUTH_INVALID_CREDENTIALS` | 401 | login, recover-authenticator | Email or password wrong, or the account (or its company) is not active. Recovery also gives it to a non-privileged account. One code on purpose, so the answer does not show which accounts exist | `unknown_account`, `wrong_password`, `account_not_active`, `not_privileged` |
| `AUTH_TOO_MANY_ATTEMPTS` | 429 | login, verify-mfa, recover-authenticator | A limit was reached. `Retry-After` gives the window in seconds | `account_limit`, `address_limit`, `account_address_limit`, `signin_limit`, `code_limit` |
| `AUTH_INPUT_INVALID` | 422 | the SEC-01 routes | A field is missing or in the wrong format (for example a code that is neither six digits nor a backup code). The message names the fields | `invalid_input:<fields>` |
| `AUTH_CODE_DELIVERY_FAILED` | 503 | login, resend-mfa | The emailed sign-in code could not be sent | `delivery_<error type>` |
| `AUTH_SEED_KEY_UNAVAILABLE` | 503 | verify-mfa, login, recover-authenticator | A stored authenticator seed cannot be decrypted with the configured keys. See "The seed key" below | `seed_key_cannot_decrypt` |
| `MFA_CHALLENGE_EXPIRED` | 400 | verify-mfa | No live sign-in challenge (60 s, 5 tries). Nothing is counted | `no_live_challenge` |
| `MFA_CODE_INVALID` | 400 | verify-mfa | The code is wrong or was already used, or the backup code is unknown or used | `wrong_code`, `code_already_used`, `backup_code_invalid`, `account_not_active` |
| `RECOVERY_INPUT_REQUIRED` | 400 | recover-authenticator | Email or password missing | `missing_email_or_password` |
| `RECOVERY_SECOND_FACTOR_REQUIRED` | 403 | recover-authenticator | The password was right but no current code or backup code was sent. A password alone never replaces an authenticator | `password_only` |
| `RECOVERY_FACTOR_INVALID` | 400 | recover-authenticator | The current code or backup code was wrong or already used | `wrong_code`, `code_already_used`, `backup_code_invalid` |
| `RECOVERY_REASON_REQUIRED` | 400 | both mfa-recovery-requests routes | No reason was given | `no_reason` |
| `RECOVERY_CHALLENGE_EXPIRED` | 401 | mfa-recovery-requests/lost-authenticator | No live sign-in challenge for a privileged account. Sign in with the password first | `no_challenge_cookie`, `no_live_privileged_challenge` |
| `RECOVERY_NOT_ALLOWED` | 403 | mfa-recovery-requests | Only the person or a Super Admin may ask. Checked before the email is looked up, so the answer reveals nothing about other accounts | `not_owner_or_super_admin` |
| `RECOVERY_TARGET_NOT_FOUND` | 404 | mfa-recovery-requests | The email is not a privileged account | `no_privileged_target` |
| `RECOVERY_SUPER_ADMIN_REQUIRED` | 403 | admin list and approve | Only a Super Admin sees or approves recovery requests | `list_not_super_admin`, `approve_not_super_admin` |
| `RECOVERY_REQUEST_NOT_FOUND` | 404 | admin approve | No pending request with that ID | `no_pending_request` |

## Limits

All counters are rows in `auth_rate_limits`. The key is a SHA-256 digest of the name in the table, so look rows up
by digest (below).

| Name | Counts | Limit | Window | Over the limit |
|---|---|---|---|---|
| `login:<email>` | every sign-in attempt for the account (unchanged from before SEC-01), plus wrong passwords at recovery | 10 | 15 min | refused |
| `login-address:<address>` | failed sign-ins from the address | 50 | 15 min | refused once `CLIENT_IP_HEADER_SECRET` is set, otherwise logged (see "The client address") |
| `mfa-account:<user id>` | wrong codes for the account, at sign-in and at recovery | 10 | 15 min | refused |
| `mfa-address:<address>` | wrong codes from the address (only with a live challenge) | 50 | 15 min | as `login-address` |
| `recovery-account:<email>\|<address>` | failed recoveries for this email from this address | 5 | 1 hour | refused |
| `recovery-address:<address>` | failed recoveries from the address | 20 | 1 hour | as `login-address` |

Successes never count, and neither does a recovery that is refused for having no second factor. A code check
without a live challenge is refused before anything is counted.

Each limit is read at the start of a request and counted at its end, in the same transaction. Requests that run
at the same moment can therefore pass a limit by at most the number in flight at once. That is accepted: the
overshoot is bounded and small, and making the read-and-count atomic would mean counting before the password is
checked, which would also count successes.

Used one-time codes are rows whose key starts with `totp-used:`. They hold a digest of the user, the seed and the
time step, never the code, and are pruned after 10 minutes.

To clear one counter on a local database (never on the shared one without Jonathan's approval):

```sql
DELETE FROM auth_rate_limits WHERE key = encode(sha256(convert_to('login:someone@example.test', 'UTF8')), 'hex');
```

## The client address

The address comes from the first of these that applies (`security/events.py`, `client_address_info`):

1. **Trusted: `X-Client-IP`, sent by the frontend's server.** Used only when `CLIENT_IP_HEADER_SECRET` is set
   on the backend and the request's `X-Client-IP-Secret` header equals it (constant-time comparison). Per-address
   limits block a trusted address that is over them.
2. **Untrusted: `X-Forwarded-For`.** Uvicorn sees Render's proxy, not the browser. Render's proxy keeps any
   `X-Forwarded-For` the caller sent and adds the address that connected to it on the right, so the left end can
   be forged. The code takes the entry `CLIENT_ADDRESS_PROXY_HOPS` places from the right (default 1), and falls
   back to the socket address. **Set `CLIENT_ADDRESS_PROXY_HOPS=0` when nothing sits in front of uvicorn**
   (docker-compose, a local run): with 1 and no proxy, a caller could choose its own address.

Whether a per-address limit **blocks** depends on `CLIENT_IP_HEADER_SECRET`:

| `CLIENT_IP_HEADER_SECRET` | Request | Address used | Over the limit |
|---|---|---|---|
| unset (today) | any | case 2 | logged, allowed |
| set | valid trusted header (came through the frontend) | `X-Client-IP` | refused |
| set | no valid trusted header (did not come through the frontend, for example straight to `*.onrender.com`) | case 2, the Render-appended address | refused |

Today the browser reaches the API through the frontend's Vercel rewrite, so case 2 gives a Vercel egress address
that many users share. With the secret unset, an address over a limit is therefore **logged, not refused**:
`security_event action=ADDRESS_LIMIT_REACHED ... outcome=allowed enforced=no limit=<name>` on the server log. The
per-account limits still apply to every request. Before SEC-01 there were no per-address limits, so this is no
weaker than before, and no one can block everyone's sign-in by failing on purpose. It also means a caller going
straight to the Render URL is not address-limited until the secret is set.

Once the secret is set, every request is expected to carry the trusted header, so one without it is limited on
its own address. **Two consequences:**
- **Order of deployment:** set `CLIENT_IP_HEADER_SECRET` on Render only after the frontend middleware is live
  on Vercel with the same value. Set on Render first, every browser request would arrive without the header and
  share the Vercel address again, and that shared address would then be blocked.
- **The middleware's matcher must cover all of `/api/:path*`.** Any path it skips reaches the backend without the
  header, so all browsers using that path share one Vercel address that can be blocked.

### What the frontend must send (a separate small frontend package)

On every request it forwards to the backend under `/api/:path*`, the frontend's server (Next.js middleware, for
example `src/middleware.ts` with `matcher: "/api/:path*"`, covering every API path with no exclusions) must:

1. Delete any `x-client-ip` and `x-client-ip-secret` headers that came from the browser.
2. Read the browser's address the way Vercel documents it, for example `ipAddress(request)` from
   `@vercel/functions`, which reads `x-real-ip`. Do not read the left end of a browser-supplied header.
3. If that address and the server-only variable `CLIENT_IP_HEADER_SECRET` (never a `NEXT_PUBLIC_` variable) are
   both present, set `x-client-ip: <address>` and `x-client-ip-secret: <the variable>`. Otherwise send neither.
4. Pass the headers on to the backend (`NextResponse.next({ request: { headers } })` before the
   `next.config.mjs` rewrite, or `NextResponse.rewrite(backendUrl, { request: { headers } })`).

The same random value (32 characters or more) goes into `CLIENT_IP_HEADER_SECRET` on Vercel and on Render.
**Check after both deploys:** sign in once with a wrong password and read `address=` on the newest
`SIGNIN_FAILED` row. It should be your own public address. If it is a Vercel or Render address, the header is
not arriving.

## Find a refusal by its request ID

1. Take `requestId` from the answer, or the `X-Request-ID` header in the browser's network tab.
2. Server log (Render logs, or the terminal locally): search for it.
   - `security_refusal code=... status=... request_id=<id> ... why=<reason>`
   - `security_event action=... user_id=... outcome=... reason=... address=... request_id=<id>`
3. Database: `SELECT created_at, action, user_id, resource, details FROM audit_logs WHERE details LIKE '%request_id=<id>%';`
   Rate-limited refusals (429), `ADDRESS_LIMIT_REACHED` and `MFA_CHALLENGE_EXPIRED` are logged only, not written to
   `audit_logs`, so an attack cannot fill the table.

## Events written to `audit_logs`

`SIGNIN_FAILED`, `SIGNIN_PASSWORD_ACCEPTED`, `SIGNIN_SUCCEEDED` (with `method=` authenticator, backup_code,
email_code or new_authenticator), `MFA_CODE_REJECTED`, `BACKUP_CODE_USED`, `BACKUP_CODES_GENERATED`,
`AUTHENTICATOR_ENROLLED` (on replacement with `backup_codes_removed=` and `sessions_revoked=`), `TOTP_SEED_REKEYED`,
`RECOVERY_FAILED`, `RECOVERY_REFUSED`, `RECOVERY_STARTED`, `RECOVERY_REQUESTED`, `RECOVERY_APPROVED` (also with
`backup_codes_removed=` and `sessions_revoked=`). For an email that matches no account, the row holds no email,
only `email_hint=`: 12 characters of an HMAC-SHA256 of the email under a key derived from `AUTH_SECRET`, so
attempts on one email can be grouped but the hint cannot be matched against a list of emails without the secret.
`role` is `system` and there is no user.

Replacing an authenticator (after recovery) and a Super Admin's approval both delete the account's unused backup
codes and every session, so nothing issued under the old authenticator outlives it. The person makes new backup
codes after signing in.

## Reproduce locally

Use a disposable local PostgreSQL and the synthetic accounts in the tests. Never use the shared database.

```powershell
$env:TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:5498/sec01_test"
.venv\Scripts\python.exe -m pytest tests/unit/security/test_signin_hardening.py -q
```

By hand, against `uvicorn main:app` on a local database:

```powershell
# Password-only recovery is refused with RECOVERY_SECOND_FACTOR_REQUIRED
curl.exe -i -X POST http://127.0.0.1:8000/api/auth/recover-authenticator -H "Content-Type: application/json" -H "X-Requested-With: AccountingIntelligence" -H "Origin: http://localhost:3000" -d '{"email":"admin@example.test","password":"<the test password>"}'
# Re-enrol with the current code, or with "backupCode": "XXXXXXXX-XXXXXXXX"
curl.exe -i -X POST http://127.0.0.1:8000/api/auth/recover-authenticator -H "Content-Type: application/json" -H "X-Requested-With: AccountingIntelligence" -H "Origin: http://localhost:3000" -d '{"email":"admin@example.test","password":"<the test password>","code":"123456"}'
# Try an address limit from a trusted address (set CLIENT_IP_HEADER_SECRET to the same test value first)
curl.exe -i -X POST http://127.0.0.1:8000/api/auth/login -H "X-Client-IP: 203.0.113.9" -H "X-Client-IP-Secret: <the test value>" -H "Content-Type: application/json" -H "X-Requested-With: AccountingIntelligence" -H "Origin: http://localhost:3000" -d '{"email":"nobody@example.test","password":"Wrong123!"}'
```

## The seed key, `TOTP_ENCRYPTION_KEY`

Seeds are decrypted with each configured key in turn: `TOTP_ENCRYPTION_KEY`, then `TOTP_ENCRYPTION_KEY_PREVIOUS`,
then the old key derived from `AUTH_SECRET`. New seeds always use the first. A seed that only a later key can
read is stored again under the first at its next successful use (`TOTP_SEED_REKEYED`).

- **Unset:** seeds stay under the key derived from `AUTH_SECRET`, as before, and the log says
  `TOTP_ENCRYPTION_KEY is not set` once per process. Sign-in works.
- **Set (32 characters or more):** new seeds use it, old seeds still decrypt and are re-encrypted on use.
- **Set but shorter than 32 characters or a `replace-` placeholder, or `_PREVIOUS` set without the current one:**
  the app refuses to start (`RuntimeError` at import), so a typo cannot quietly put seeds under a key nobody
  meant. Render normally keeps the previous deploy serving when a new one fails to start (not tested for SEC-01).
- **Removed or changed without rotation:** seeds already re-encrypted under the old value cannot be read.
  verify-mfa then answers 503 `AUTH_SEED_KEY_UNAVAILABLE`, and the log says which variables to check. The fix is
  to put the old value back, as `TOTP_ENCRYPTION_KEY` or as `TOTP_ENCRYPTION_KEY_PREVIOUS` beside a new key.
  If the value is lost, a Super Admin approves a recovery request for each affected account, which clears the
  authenticator so the person enrols again. If no Super Admin can sign in either, the only way back is to clear
  `totp_enabled` and `totp_secret_enc` for the affected accounts on the database, which needs Jonathan's approval.
  Keep a copy of the value where the other secrets are kept.
- Changing `AUTH_SECRET` still breaks seeds that have not been re-encrypted yet, as it did before SEC-01.

### Rotating the key

1. Make a new random value: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. On the host, set `TOTP_ENCRYPTION_KEY_PREVIOUS` to the current value and `TOTP_ENCRYPTION_KEY` to the new one,
   in the same change, then deploy.
3. Each account's seed moves to the new key at its next successful sign-in (`TOTP_SEED_REKEYED` rows).
4. Remove `TOTP_ENCRYPTION_KEY_PREVIOUS` only when every enrolled account has signed in since step 2, or after a
   one-off re-encryption (a follow-up in `docs/specs/SEC-01.md`). Until then, keep it.
