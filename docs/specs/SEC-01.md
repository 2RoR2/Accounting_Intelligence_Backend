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
6. **Limits** (revised after review, see 13 and 16). The per-account sign-in limit is the existing one (10
   attempts in 15 minutes per email). New: wrong codes per account (10 in 15 minutes), recovery failures per
   email and address (5 an hour), and per client address for all three (50, 50 and 20 failures). Every new
   limit counts failures only.
7. **The client address** (revised after review, see 13). A trusted address comes from `X-Client-IP`, believed
   only with the matching `X-Client-IP-Secret`. Otherwise it is the `X-Forwarded-For` entry that Render's proxy
   appended (the right end), set by `CLIENT_ADDRESS_PROXY_HOPS` (default 1; 0 when nothing sits in front of
   uvicorn). The left end can be typed by any caller, so it is never trusted. Not verified on the host.
8. **The seed key is `TOTP_ENCRYPTION_KEY`** (revised after review, see 14), any random string of 32 characters
   or more, hashed with its own label. Unset: the old key derived from `AUTH_SECRET` is used and a warning is
   logged once per process. Set: new seeds use it, old seeds still decrypt, and verify-mfa and recovery
   re-encrypt an old seed on its next successful use (`TOTP_SEED_REKEYED`).
9. **Events** are rows in `audit_logs` with the existing columns, so AG-01's append-only change does not
   affect them. An unknown email is never stored: the row keeps only a 12-character keyed hint (HMAC-SHA256 under
   a key derived from `AUTH_SECRET`, after review) and the role `system`. Rate-limited attempts, address-limit
   warnings and code checks without a challenge are logged only, not written as rows, so an attack cannot fill
   the table. A failed audit insert is logged and never blocks a sign-in (it runs in a savepoint).
10. **One code, `AUTH_INVALID_CREDENTIALS`,** for an unknown email, a wrong password and an inactive account, on
    both sign-in and recovery. Recovery also gives it to an accountant, so it does not reveal roles. A replayed
    code gets the same `MFA_CODE_INVALID` as a wrong one; the log says which.
11. **The reset code lasts 10 minutes** (`RESET_CODE_SECONDS`), matching the email's existing wording, with the
    existing limit of 5 tries per code. The grant that follows a correct code still lasts 60 seconds.
12. **Refusal helper.** `security/refusals.py` reads `request.state.request_id` (set by SEC-04's middleware once
    merged) and otherwise makes the ID and stores it there. The ID is in the body, the `X-Request-ID` header
    and the `security_refusal` log line. Other recovery routes in the file (request, list, approve) now answer
    through the helper too, with their status codes unchanged.

### After the coordinator's security review of PR #105 (18 December 2026)

13. **Shared address (High 1).**
    - (a) verify-mfa without a live challenge answers 400 `MFA_CHALLENGE_EXPIRED` before anything is counted
      or written.
    - (b) Optional trusted header: the frontend's server may send `X-Client-IP` with `X-Client-IP-Secret`, checked
      in constant time against the new optional `CLIENT_IP_HEADER_SECRET`. What the frontend must send is in the
      debug note ("What the frontend must send"); that middleware is a separate frontend package.
    - (c) Until the trusted header arrives, a per-address limit that is reached is **logged and not enforced**
      (`ADDRESS_LIMIT_REACHED`, server log). I chose this over higher thresholds or a delay. A higher threshold
      still lets anyone block everyone, only with more requests. A delay holds a worker thread per request in
      this sync API, so it would turn the same attack into a way to tie up the server. Before SEC-01 there were no
      per-address limits, so logging only is no weaker than before. Per-account limits are unchanged and still
      refuse. With the trusted header, the address limits block as before (50, 50, 20).
14. **Seed key rotation (Medium 2).**
    - Decryption is a `MultiFernet` over `TOTP_ENCRYPTION_KEY`, the new optional `TOTP_ENCRYPTION_KEY_PREVIOUS`
      and the legacy key, in that order; new seeds use the first.
    - A set but unusable value (under 32 characters or `replace-`), or `_PREVIOUS` without the current key, now
      stops the app at startup (called from `register()` while `main` builds its routes) instead of being
      ignored.
    - A seed no configured key can read answers 503 `AUTH_SEED_KEY_UNAVAILABLE` with an error log naming the
      variables.
    - Rotation steps are in the debug note.
    - Removing the key after re-encryption is tested: it gives the coded 503, and putting the value back as
      `_PREVIOUS` beside a new key restores sign-in. No code can make a lost key readable again; the note says
      to keep a copy.
15. **Old factor after replacement (Medium 3).** When verify-mfa replaces an existing authenticator, and when a
    Super Admin approves a recovery, the account's unused backup codes are deleted and every session is revoked
    (`revoke_user_sessions`). The session that verify-mfa then issues is the only one left. Counts go on the
    event (`backup_codes_removed=`, `sessions_revoked=`). First enrolment is unchanged.
16. **Recovery limit (Medium 4).** The old `recover:<email>` limit counted every attempt, so anyone could use up
    a person's recovery allowance by naming their email. It is replaced:
    - Failures are counted per email **and** address (`recovery-account:<email>|<address>`, 5 an hour), so naming
      an email from elsewhere does not block its owner.
    - So that recovery is not a cheaper place to guess, a wrong password there also counts against the email's
      sign-in limit (`login:<email>`, the same row `main.rate_limit` uses), and a wrong code against the
      account's code limit (`mfa-account:<id>`).
    - That shares the per-email sign-in limit's existing weakness: anyone can use up 10 sign-in attempts for a
      named email in 15 minutes. That weakness predates SEC-01 and the review asked to keep per-account limits
      as they are.
17. **Coded refusals (Medium 5).** These now go through the refusal helper:
    - "Email and password are required" (`RECOVERY_INPUT_REQUIRED`);
    - code-delivery failures at login and resend (`AUTH_CODE_DELIVERY_FAILED`);
    - an unreadable seed (`AUTH_SEED_KEY_UNAVAILABLE`);
    - a missing recovery reason (`RECOVERY_REASON_REQUIRED`);
    - validation errors (`AUTH_INPUT_INVALID`, naming the fields).

    The validation handler is a route class, `AuthRoute`, applied only to the SEC-01 routes when they are
    registered, so `main.py` is untouched and other routes keep FastAPI's own 422 answer (a test checks
    forgot-password still does).
18. **Low items.**
    - (6) mfa-recovery-requests checks permission before looking the email up, so a signed-in accountant gets
      403 for every email and learns nothing.
    - (7) The email hint is keyed (above, 9).
    - (9) The address limits stay read-then-count; the overshoot is bounded by the number of requests in flight
      and documented in the debug note, as is `CLIENT_ADDRESS_PROXY_HOPS=0` without a proxy.

19. **Direct callers once the secret is set (re-review, 18 December).** With `CLIENT_IP_HEADER_SECRET` set,
    every browser request is expected to carry the trusted header. A request without a valid one did not come
    through the frontend (for example straight to `*.onrender.com`), so the per-address limits block on its
    Render-appended address instead of only logging. Without this, one address could spray passwords across
    accounts, each costing an argon2 hash on the 512 MB instance. With the secret unset, nothing changes.
    Consequences, in the debug note: set the secret on Render only after the frontend middleware is live, and
    the middleware's matcher must cover all of `/api/:path*`.

## Follow-ups (not built here)

- **Startup check that one stored seed decrypts (re-review a).** Optional: at startup, decrypt one stored
  authenticator seed with the configured keys and refuse to start if it fails. That catches a removed or unset
  `TOTP_ENCRYPTION_KEY` at deploy time instead of at the first sign-in. It needs a database read during startup
  (in `main.py`'s lifespan), so it was left out of SEC-01.
- **`login:<email>` also blocks recovery (re-review b).** Recovery checks the per-email sign-in counter, so
  the older per-email weakness (anyone can use up a named account's 10 attempts) now blocks that account's
  recovery for the same 15 minutes as its sign-in. See the per-email sign-in limit item below.
- **Rate-limit or sample `ADDRESS_LIMIT_REACHED` (re-review c).** While the secret is unset, a shared address
  over its limit logs one line per request. A burst of failures can therefore make many log lines. Log it once
  per address per window, or sample it.

- **Re-encrypt every seed, then remove the fallback (review Low 8).** A one-off script, run with Jonathan's
  approval, that re-encrypts every stored seed under `TOTP_ENCRYPTION_KEY`. After that, the legacy key (derived
  from `AUTH_SECRET`) and any `TOTP_ENCRYPTION_KEY_PREVIOUS` can be removed, and changing `AUTH_SECRET` no longer
  touches seeds.
- **Frontend: trusted client address.** The middleware described in the debug note, plus `CLIENT_IP_HEADER_SECRET`
  on Vercel and Render. Until both are live, per-address limits only log.
- **Frontend: new inputs.** The code field accepts six digits only, so backup codes cannot be used in the
  browser yet. The lost-authenticator form sends only email and password, so it needs a field for the current
  code or a backup code. Until then people recover through the Super Admin request, which works in the UI.
- **Per-email sign-in limit.** It counts every attempt (as before SEC-01), so anyone can use up a named
  account's 10 attempts in 15 minutes. The review asked to keep per-account limits as they are; counting failures
  only, or per email and address, is a candidate for a later package.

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

After the review (18 December 2026, same kind of throwaway cluster, deleted afterwards):

| Check | Result |
|---|---|
| `pytest tests/unit/security/test_signin_hardening.py` | 44 passed (17 new); 45 after the re-review (`test_direct_caller_is_address_limited_once_the_secret_is_set`) |
| The same file against the first PR head (`85931cd`) | 17 failed, 27 passed: each new test fails on the code before the review fixes, one or more per finding |
| `pytest tests/unit/security`, this branch and `features` (`6b9d108`) side by side | 10 failed, 159 passed here (160 after the re-review); 10 failed, 115 passed on `features`; the same 10 names |
| `ruff check` | no new findings (same as `features` on the two modified files; the new files and the test file are clean) |
| `mypy` on the three `security/` files | no issues |

New tests for the review: the challenge-less code check counts nothing, an untrusted shared address is logged
and not blocked, the trusted header is ignored without the exact secret, unusable keys stop startup,
rotation through `_PREVIOUS`, key removal after re-encryption, backup codes and sessions cleared on
replacement and approval, naming an email elsewhere does not block its recovery, wrong passwords at recovery
use the sign-in allowance, coded refusals for bad input and delivery failure, no probing for privileged emails,
the keyed email hint, parallel use of one backup code and of one authenticator code (exactly one succeeds), and
a code used at sign-in refused at recovery.

Measures from the package text:

- password-only recovery refused: `test_password_only_recovery_is_refused`;
- one test per limit: `test_login_limit_per_account`, `test_login_limit_per_trusted_address_counts_failures_only`,
  `test_untrusted_shared_address_over_the_limit_is_logged_not_blocked`, `test_code_check_limit_per_account`,
  `test_code_check_limit_per_trusted_address`, `test_naming_an_email_elsewhere_does_not_block_its_recovery`,
  `test_wrong_passwords_at_recovery_use_the_sign_in_allowance`, `test_recovery_limit_per_trusted_address`;
- an account enrolled before the change still signs in:
  `test_enrolled_account_still_signs_in_with_password_and_authenticator` (seed under the old key, no new
  secret) and `test_account_enrolled_under_old_key_signs_in_and_is_rekeyed` (new secret set).

Not tested: the hosted backend (no deploy), the real client address behind Render and Vercel, and the frontend.
The frontend's lost-authenticator form sends only email and password, and its code field accepts six digits
only, so both new inputs need a frontend change before people can use them in the browser.
