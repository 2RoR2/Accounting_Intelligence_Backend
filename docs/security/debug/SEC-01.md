# How to debug SEC-01 refusals (sign-in and authenticator recovery)

Every refusal SEC-01 adds answers in one shape, with the same ID in the `X-Request-ID` response header:

```json
{"detail": {"code": "AUTH_INVALID_CREDENTIALS", "message": "Invalid email or password, or account is not active.", "requestId": "3f0c9b..."}}
```

The message never says why in detail. The reason is on the server's log line and, for most refusals, in an
`audit_logs` row, both found by the request ID.

## Codes

| Code | Status | Route | What it means | Reasons in the log (`why=`) |
|---|---|---|---|---|
| `AUTH_INVALID_CREDENTIALS` | 401 | login, recover-authenticator | Email or password wrong, or the account (or its company) is not active. Recovery also gives it to a non-privileged account. One code on purpose, so the answer does not show which accounts exist | `unknown_account`, `wrong_password`, `account_not_active`, `not_privileged` |
| `AUTH_TOO_MANY_ATTEMPTS` | 429 | login, verify-mfa, recover-authenticator | A limit was reached. `Retry-After` gives the window in seconds | `account_limit`, `address_limit` |
| `MFA_CODE_INVALID` | 400 | verify-mfa | The code is wrong, was already used, the backup code is unknown or used, or the challenge expired (60 s, 5 tries) | `wrong_code`, `code_already_used`, `backup_code_invalid`, `no_live_challenge`, `account_not_active` |
| `RECOVERY_SECOND_FACTOR_REQUIRED` | 403 | recover-authenticator | The password was right but no current code or backup code was sent. A password alone never replaces an authenticator | `password_only` |
| `RECOVERY_FACTOR_INVALID` | 400 | recover-authenticator | The current code or backup code was wrong or already used | `wrong_code`, `code_already_used`, `backup_code_invalid` |
| `RECOVERY_CHALLENGE_EXPIRED` | 401 | mfa-recovery-requests/lost-authenticator | No live sign-in challenge for a privileged account. Sign in with the password first | `no_challenge_cookie`, `no_live_privileged_challenge` |
| `RECOVERY_TARGET_NOT_FOUND` | 404 | mfa-recovery-requests | The email is not a privileged account | `no_privileged_target` |
| `RECOVERY_NOT_ALLOWED` | 403 | mfa-recovery-requests | Only the person or a Super Admin may ask | `not_owner_or_super_admin` |
| `RECOVERY_SUPER_ADMIN_REQUIRED` | 403 | admin list and approve | Only a Super Admin sees or approves recovery requests | `list_not_super_admin`, `approve_not_super_admin` |
| `RECOVERY_REQUEST_NOT_FOUND` | 404 | admin approve | No pending request with that ID | `no_pending_request` |

## Limits

All counters are rows in `auth_rate_limits`. The key is a SHA-256 digest of the name in the table, so look rows up
by digest (below).

| Name | Counts | Limit | Window |
|---|---|---|---|
| `login:<email>` | every sign-in attempt for the account (unchanged from before SEC-01) | 10 | 15 min |
| `login-address:<address>` | failed sign-ins from the address | 50 | 15 min |
| `mfa-account:<user id>` | wrong codes for the account | 10 | 15 min |
| `mfa-address:<address>` | wrong codes from the address | 50 | 15 min |
| `recover:<email>` | every recovery attempt for the account | 5 | 1 hour |
| `recovery-address:<address>` | failed recoveries from the address | 20 | 1 hour |

Used one-time codes are rows whose key starts with `totp-used:`. They hold a digest of the user, the seed and the
time step, never the code, and are pruned after 10 minutes.

To clear one counter on a local database (never on the shared one without Jonathan's approval):

```sql
DELETE FROM auth_rate_limits WHERE key = encode(sha256(convert_to('login:someone@example.test', 'UTF8')), 'hex');
```

## The client address

Uvicorn sees Render's proxy, not the browser. Render's proxy keeps any `X-Forwarded-For` the caller sent and
adds the address that connected to it on the right, so the left end can be forged. The code takes the entry
`CLIENT_ADDRESS_PROXY_HOPS` places from the right (default 1), and falls back to the socket address.

The browser reaches the API through the frontend's Vercel rewrite, so behind Render the address is most likely a
Vercel egress address that many users share. That is why the address limits count failures only and are high.
Once an address is over its limit, every attempt from it is refused for the rest of the window, so on a shared
address 50 deliberate failures can block sign-in through it for up to 15 minutes. If that happens, clear the
`login-address:<address>` row (SQL above, with approval on the shared database) or wait for the window to end.
**Not verified on the host:** no request was sent to Render for SEC-01. After the deploy, sign in once with a
wrong password and read the `address=` value on the `SIGNIN_FAILED` row. If it is a Render-internal address
(10.x, 172.16-31.x), set `CLIENT_ADDRESS_PROXY_HOPS=2` and check again.

## Find a refusal by its request ID

1. Take `requestId` from the answer, or the `X-Request-ID` header in the browser's network tab.
2. Server log (Render logs, or the terminal locally): search for it.
   - `security_refusal code=... status=... request_id=<id> ... why=<reason>`
   - `security_event action=... user_id=... outcome=... reason=... address=... request_id=<id>`
3. Database: `SELECT created_at, action, user_id, resource, details FROM audit_logs WHERE details LIKE '%request_id=<id>%';`
   Rate-limited refusals (429) are logged only, not written to `audit_logs`, so an attack cannot fill the table.

## Events written to `audit_logs`

`SIGNIN_FAILED`, `SIGNIN_PASSWORD_ACCEPTED`, `SIGNIN_SUCCEEDED` (with `method=` authenticator, backup_code,
email_code or new_authenticator), `MFA_CODE_REJECTED`, `BACKUP_CODE_USED`, `BACKUP_CODES_GENERATED`,
`AUTHENTICATOR_ENROLLED`, `TOTP_SEED_REKEYED`, `RECOVERY_FAILED`, `RECOVERY_REFUSED`, `RECOVERY_STARTED`,
`RECOVERY_REQUESTED`, `RECOVERY_APPROVED`. For an email that matches no account, the row holds no email, only
`email_hint=` (the first 12 characters of its SHA-256 digest), with `role` `system` and no user.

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
# Try an address limit from a chosen address
curl.exe -i -X POST http://127.0.0.1:8000/api/auth/login -H "X-Forwarded-For: 203.0.113.9" -H "Content-Type: application/json" -H "X-Requested-With: AccountingIntelligence" -H "Origin: http://localhost:3000" -d '{"email":"nobody@example.test","password":"Wrong123!"}'
```

## The seed key, `TOTP_ENCRYPTION_KEY`

- **Unset:** seeds stay under the key derived from `AUTH_SECRET`, as before, and the log says
  `TOTP_ENCRYPTION_KEY is not set` once per process. Sign-in works.
- **Set (32 characters or more):** new seeds use it. A seed under the old key still decrypts, and the next
  successful sign-in stores it again under the new key (`TOTP_SEED_REKEYED`).
- **Shorter than 32 characters or a `replace-` placeholder:** ignored, with a warning. The old key is used.
- **Do not remove or change it once set.** Seeds already re-encrypted under it cannot be read without it, and
  verify-mfa then answers 503 (`Stored TOTP secret cannot be decrypted`). The fix is to put the old value back. If
  it is lost, a Super Admin approves a recovery request for each affected account, which clears the authenticator
  so the person enrols again. If no Super Admin can sign in either, the only way back is to clear
  `totp_enabled` and `totp_secret_enc` for the affected accounts on the database, which needs Jonathan's approval.
  Keep a copy of the value where the other secrets are kept.
- Changing `AUTH_SECRET` still breaks seeds that have not been re-encrypted yet, as it did before SEC-01.
