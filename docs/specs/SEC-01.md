# SEC-01 · Sign-in and authenticator recovery

Debugging note: [docs/security/debug/SEC-01.md](../security/debug/SEC-01.md).

## Package text (agreed plan, section 9, approved 17 December 2026)

- Goal and tier: a password alone must never be enough to replace a second factor (12.2). Moves no tier.
- Touches: `services/routes/security/routes.py` (before AG-03, 9.8); `security/authentication.py`; new
  `security/refusals.py`, the refusal helper of 4.10; new `security/events.py`; new
  `tests/unit/security/test_signin_hardening.py`. No schema change: backup codes already have a table with a
  used-once guard, and a used one-time code can be remembered in the existing `auth_rate_limits` table.
- Needs: nothing. Round 1 (9.9). It must merge before AG-03 starts.
- Added on 17 December (decided, relayed; 13.7): the reset code's lifetime and the email's wording agree. The
  planner's pick is 10 minutes, with the attempt limit that already exists. **Decided (B1): 10 minutes.**
- Done when: `POST /api/auth/recover-authenticator` no longer gives a new secret for a password alone, so
  re-enrolling needs the current code, an unused backup code or a Super Admin's approval through the existing
  recovery request; backup codes are accepted at sign-in, once each; a one-time code that was already used is
  refused inside its window; sign-in, the code check and recovery are limited per account and per client
  address, and the builder states how the address is read behind the host's proxy; the key that encrypts
  authenticator seeds is its own secret, and seeds stored under the old key still decrypt and are re-encrypted
  on next use; sign-in success and failure, wrong codes and every recovery step are written to the audit log;
  each refusal goes through the helper, with one code for a wrong email or password, so that the code does not
  reveal which accounts exist.
- Measure: a test that tries the password-only path and is refused; a test for each limit; a test that an
  account enrolled before the change can still sign in.
- Deploy note: the fix reaches the hosted backend only through a deploy, which is manual and needs Jonathan's
  approval. The new secret is set on the host at that deploy; until then the old key still works.

Rules for every security package (17 December): every refusal returns a reason code and a request ID matching the
server log; the pull request ships a short "how to debug this" note; the definition of done in 13.4 point 4.

## Decisions made while building

1. **Recovery needs a second factor.** `recover-authenticator` takes `code` (from the current authenticator) or
   `backupCode` beside the email and password. With neither it answers 403 `RECOVERY_SECOND_FACTOR_REQUIRED`
   and creates nothing. The old authenticator stays valid until the new one is proved at verify-mfa.
2. **The Super Admin path is the existing one.** Approval already clears the account's authenticator, and an
   account with no authenticator enrols at sign-in with its password, as it always has. `recover-authenticator`
   treats such an account the same way. So "a Super Admin's approval" needs no new route. A privileged account
   that never enrolled still enrols with its password at first sign-in; that is first enrolment, not
   replacement, and is unchanged.
3. **Backup codes at sign-in** go through the same `verify-mfa` field as the six-digit code (format
   `XXXXXXXX-XXXXXXXX`, dash optional, any case). They are marked used in the same transaction that issues the
   session. They are not accepted while a new authenticator is being enrolled, because that step must prove the
   new authenticator works. The model `MfaCodeInput` lives in the routes file, so `main.py` (SEC-04's first)
   is not touched.
4. **Used codes are remembered per user, per seed and per time step** in `auth_rate_limits`, under keys starting
   `totp-used:` that hold only digests, pruned after 10 minutes. The seed is part of the key so a new
   authenticator can use the same 30-second step as the old one during recovery.
5. **Refusals answer after the transaction commits**, so a failed attempt's counter and its audit row are kept
   when the request is refused. This also keeps every handler on one database connection, as before.
6. **Limits.** The per-account sign-in limit is the existing one (10 attempts in 15 minutes per email). New:
   wrong codes per account (10 in 15 minutes), recovery per account (5 attempts an hour), and per client
   address for all three (50, 50 and 20 failures). The address limits and the code limits count failures only.
7. **The client address** is the `X-Forwarded-For` entry that Render's proxy appended (the right end), set by
   `CLIENT_ADDRESS_PROXY_HOPS` (default 1). The left end can be typed by any caller, so it is never trusted.
   Behind the frontend's Vercel rewrite this is most likely a shared Vercel address, which is why the address
   limits count failures only and are high, so normal use and a busy demo do not trip them. The cost: once an
   address is over its limit, every attempt from it is refused until the window ends, so someone who makes 50
   failed sign-ins through the frontend could block sign-in through that Vercel address for up to 15 minutes.
   That is the same kind of risk the existing per-email limit already carries for one account. Not verified on
   the host; listed as an open question in the pull request.
8. **The seed key is `TOTP_ENCRYPTION_KEY`**, any random string of 32 characters or more, hashed with its own
   label. Unset, short or a placeholder: the old key derived from `AUTH_SECRET` is used and a warning is logged
   once per process. Set: new seeds use it, old seeds still decrypt, and verify-mfa and recovery re-encrypt an
   old seed on its next successful use (`TOTP_SEED_REKEYED`).
9. **Events** are rows in `audit_logs` with the existing columns, so AG-01's append-only change does not
   affect them. An unknown email is never stored: the row keeps only a 12-character digest hint and the role
   `system`. Rate-limited attempts are logged only, not written as rows, so an attack cannot fill the table. A
   failed audit insert is logged and never blocks a sign-in (it runs in a savepoint).
10. **One code, `AUTH_INVALID_CREDENTIALS`,** for an unknown email, a wrong password and an inactive account, on
    both sign-in and recovery. Recovery also gives it to an accountant, so it does not reveal roles. A replayed
    code gets the same `MFA_CODE_INVALID` as a wrong one; the log says which.
11. **The reset code lasts 10 minutes** (`RESET_CODE_SECONDS`), matching the email's existing wording, with the
    existing limit of 5 tries per code. The grant that follows a correct code still lasts 60 seconds.
12. **Refusal helper.** `security/refusals.py` reads `request.state.request_id` (set by SEC-04's middleware once
    merged) and otherwise makes the ID and stores it there. The ID is in the body, the `X-Request-ID` header
    and the `security_refusal` log line. Other recovery routes in the file (request, list, approve) now answer
    through the helper too, with their status codes unchanged.

## How it was checked

All runs were on 17 December 2026 against a throwaway PostgreSQL 18 cluster on `127.0.0.1` (a private data
folder, deleted afterwards). The shared database was never used.

| Check | Result |
|---|---|
| `pytest tests/unit/security/test_signin_hardening.py` | 27 passed |
| The same file against the `features` version of `routes.py` | the password-only test fails (`200 != 403`, a fresh `totpSecret` returned), the replay test fails (a used code signed in again), and so do the backup-code, limit and sign-in-event tests; restored afterwards |
| `pytest tests/unit/security` | 10 failed, 142 passed. On `features`: 10 failed, 115 passed. The same 10 names fail on both; none is in a route SEC-01 changed |
| `pytest tests` (whole suite), this branch and `features` side by side | 192 failed / 424 errors here, 191 / 403 on `features`. One new failing name, `tests/unit/review/test_risk_order.py::test_spot_check_is_stable_per_revision_and_about_one_in_twenty`, fails 2 runs in 5 on its own on this branch (it draws random UUIDs) and touches nothing SEC-01 changed. The 21 extra errors are this file's database tests stopped by the existing guard in `tests/acceptance/support/phase4a_guard.py` ("Unscoped PostgreSQL connection forbidden") in a whole-suite run, the same way 13 of `test_security.py`'s `AccountTests` are stopped on `features`; run alone, they pass |
| `ruff check` on the touched files | no new findings: `authentication.py` and `routes.py` show the same findings as on `features`; the three new files are clean |
| `mypy` on the three `security/` files | no issues |

Measures from the package text:

- password-only recovery refused: `test_password_only_recovery_is_refused`;
- one test per limit: `test_login_limit_per_account`, `test_login_limit_per_address_counts_failures_only`,
  `test_spoofed_forwarded_for_does_not_escape_the_address_limit`, `test_code_check_limit_per_account`,
  `test_code_check_limit_per_address`, `test_recovery_limit_per_account`, `test_recovery_limit_per_address`;
- an account enrolled before the change still signs in:
  `test_enrolled_account_still_signs_in_with_password_and_authenticator` (seed under the old key, no new
  secret) and `test_account_enrolled_under_old_key_signs_in_and_is_rekeyed` (new secret set).

Not tested: the hosted backend (no deploy), the real client address behind Render and Vercel, and the frontend.
The frontend's lost-authenticator form sends only email and password, and its code field accepts six digits
only, so both new inputs need a frontend change before people can use them in the browser.
