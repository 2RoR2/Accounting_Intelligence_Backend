from __future__ import annotations
from main import *
from main import _lock_upload_identity, _processing_error, _lock_workspace_document, _require_current_extraction, _authorised_document, _bank_row_values, _bank_transaction_dto, _uuid_or_422, _account_dto, _cost_centre_dto
import logging
from typing import Annotated
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, StringConstraints
from security import events
from security.authentication import (
    SeedKeyError,
    add_failure,
    check_seed_key_config,
    claim_totp_step,
    decrypt_totp_secret_for_use,
    looks_like_backup_code,
    recent_failures,
    revoke_user_sessions,
    totp_step,
)
from security.events import client_address_info
from security.refusals import refuse

signin_log = logging.getLogger("security.signin")

# SEC-01 limits: (maximum, window in seconds), all kept in auth_rate_limits. The per-account sign-in limit is
# the existing one and counts every attempt. The others count failures only, so a success never uses up anyone's
# allowance.
#
# Per-address limits block when the address can be held to account (_limit_address):
# - the frontend's server named it with the shared secret (a trusted X-Client-IP), or
# - CLIENT_IP_HEADER_SECRET is set but the request carries no valid trusted header: it did not come through the
#   frontend (for example straight to *.onrender.com), so its Render-appended address is limited and blocked.
# With CLIENT_IP_HEADER_SECRET unset (today), the address is usually a Vercel egress address shared by many
# users, so over the limit the request is logged (ADDRESS_LIMIT_REACHED) and allowed; the per-account limits
# still apply.
#
# Recovery: its own failures are counted per email and address, so naming someone's email from elsewhere cannot
# block their recovery. A wrong password at recovery also counts against that email's sign-in limit, and a
# wrong authenticator or backup code against the account's code-check limit, so recovery is never a cheaper
# place to guess a password or a code than sign-in.
LOGIN_ACCOUNT_LIMIT = (10, 900)
LOGIN_ADDRESS_FAILURES = (50, 900)
MFA_ACCOUNT_FAILURES = (10, 900)
MFA_ADDRESS_FAILURES = (50, 900)
RECOVERY_ACCOUNT_FAILURES = (5, 3600)
RECOVERY_ADDRESS_FAILURES = (20, 3600)
RESET_CODE_SECONDS = 10 * 60  # matches "10 minutes" in services/notifications/mailer.py (decision B1)

INVALID_CREDENTIALS = "Invalid email or password, or account is not active."
INVALID_CODE = "Authentication code is invalid or expired. Sign in again."
TOO_MANY = "Too many attempts. Please wait and try again."


class MfaCodeInput(BaseModel):
    # A six-digit code, or a backup code such as ABCD1234-EF567890 (SEC-01).
    code: Annotated[str, StringConstraints(strip_whitespace=True,
                                           pattern=r"^(\d{6}|[0-9A-Fa-f]{8}-?[0-9A-Fa-f]{8})$")]


def _too_many(request, action, *, scope, user=None, email=None, seconds=900):
    events.record(None, action, request, user=user, email=email, outcome="refused", reason=scope)
    return refuse(request, 429, "AUTH_TOO_MANY_ATTEMPTS", TOO_MANY, why=scope, retry_after=seconds)


def _account_limit(request, key, limit, action, *, user=None, email=None):
    """The existing attempt-counting limiter (main.rate_limit), answered through the refusal helper."""
    try:
        rate_limit(key, *limit)
    except HTTPException as exc:
        if exc.status_code != 429:
            raise
        raise _too_many(request, action, scope="account_limit", user=user, email=email, seconds=limit[1]) from None


def _over(db, key, limit) -> bool:
    # Read now, counted later in the same request, so parallel failures can pass the limit by at most the
    # number of requests in flight at once (documented in docs/security/debug/SEC-01.md).
    return recent_failures(db, key, limit[1]) >= limit[0]


def _limit_address(request) -> tuple[str, bool]:
    """(address, enforce): the address the per-address limits count, and whether they block on it."""
    address, trusted = client_address_info(request)
    return address, trusted or events.client_ip_header_configured()


def _address_over(request, db, key, limit, enforce, action, *, user=None, email=None) -> bool:
    """True when an enforced address is over its limit. Otherwise over the limit is logged and let through."""
    if not _over(db, key, limit):
        return False
    if enforce:
        return True
    events.record(None, "ADDRESS_LIMIT_REACHED", request, user=user, email=email, outcome="allowed",
                  reason=action, enforced="no", limit=key.split(":", 1)[0])
    return False


class AuthRoute(APIRoute):
    """Sign-in and recovery routes answer bad input and an unreadable seed through the refusal helper, so
    these refusals also carry a reason code and the request ID (plan 4.10)."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def guarded(request):
            try:
                return await handler(request)
            except RequestValidationError as exc:
                fields = sorted({str(error.get("loc", ("", "body"))[-1]) for error in exc.errors()})
                raise refuse(request, 422, "AUTH_INPUT_INVALID",
                             "Some details are missing or in the wrong format: " + ", ".join(fields) + ".",
                             why="invalid_input:" + ",".join(fields)) from None
            except SeedKeyError:
                signin_log.error("Stored authenticator seed cannot be decrypted; check TOTP_ENCRYPTION_KEY, "
                                 "TOTP_ENCRYPTION_KEY_PREVIOUS and AUTH_SECRET (docs/security/debug/SEC-01.md).")
                raise refuse(request, 503, "AUTH_SEED_KEY_UNAVAILABLE",
                             "Authenticator sign-in is unavailable right now. Contact your administrator.",
                             why="seed_key_cannot_decrypt") from None

        return guarded


def _use_backup_code(db, user_id, code) -> bool:
    if not looks_like_backup_code(code):
        return False
    row = db.execute("""UPDATE mfa_backup_codes SET used_at=now()
        WHERE user_id=%s AND code_hash=%s AND used_at IS NULL RETURNING id""",
        (user_id, backup_code_hash(code))).fetchone()
    return row is not None


def _clear_old_second_factor(db, user_id) -> dict:
    """After an authenticator is replaced or a recovery is approved: drop unused backup codes and every
    session, so nothing issued under the old authenticator outlives it."""
    codes = db.execute("DELETE FROM mfa_backup_codes WHERE user_id=%s AND used_at IS NULL", (user_id,)).rowcount
    sessions = db.execute("SELECT count(*) AS n FROM web_sessions WHERE user_id=%s", (user_id,)).fetchone()["n"]
    revoke_user_sessions(db, user_id)
    return {"backup_codes_removed": codes, "sessions_revoked": sessions}


def _check_stored_totp(db, user, code):
    """Check a code against the account's current authenticator, once per time step.
    Returns (ok, reason). A seed still under the legacy key is re-encrypted on success."""
    if not user.get("totp_secret_enc") or not code.isdigit():
        return False, "wrong_code"
    seed, needs_rekey = decrypt_totp_secret_for_use(user["totp_secret_enc"])
    step = totp_step(seed, code)
    if step is None:
        return False, "wrong_code"
    if not claim_totp_step(db, user["id"], seed, step):
        return False, "code_already_used"
    if needs_rekey:
        db.execute("UPDATE users SET totp_secret_enc=%s WHERE id=%s", (encrypt_totp_secret(seed), user["id"]))
        events.record(db, "TOTP_SEED_REKEYED", None, user=user)
    return True, None

def update_profile(data: ProfileInput, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        db.execute("UPDATE users SET name=%s, avatar=%s WHERE id=%s", (data.name.strip(), data.avatar or None, user["id"]))
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,'PROFILE_UPDATED',%s,'Profile updated.')""",
            (user["tenant_id"], user["id"], data.name.strip(), user["role"], user["email"]))
        updated = db.execute("SELECT * FROM users WHERE id=%s", (user["id"],)).fetchone()
    return api_user(updated)

def login(data: Credentials, request: Request, response: Response):
    secret()
    _account_limit(request, "login:" + data.email, LOGIN_ACCOUNT_LIMIT, "SIGNIN_FAILED", email=data.email)
    address, enforce = _limit_address(request)
    address_key = "login-address:" + address
    with connect() as db:
        if _address_over(request, db, address_key, LOGIN_ADDRESS_FAILURES, enforce, "SIGNIN_FAILED", email=data.email):
            raise _too_many(request, "SIGNIN_FAILED", scope="address_limit", email=data.email)
        user = user_by_email(db, data.email)
        encoded = (user or {}).get("password_hash") or DUMMY_PASSWORD
        valid = verify_password(data.password, encoded)
        if not valid or not active(user):
            reason = ("unknown_account" if not user else "agent_account" if user["role"] == "agent"
                      else "wrong_password" if not valid else "account_not_active")
            add_failure(db, address_key, LOGIN_ADDRESS_FAILURES[1])
            events.record(db, "SIGNIN_FAILED", request, user=user, email=data.email, outcome="failed", reason=reason)
            # One code for every case, so the answer does not reveal which accounts exist.
            refusal = refuse(request, 401, "AUTH_INVALID_CREDENTIALS", INVALID_CREDENTIALS, why=reason)
        else:
            refusal = None
            if needs_rehash(encoded):
                db.execute("UPDATE users SET password_hash=%s WHERE id=%s",
                           (hash_password(data.password), user["id"]))
            db.execute("DELETE FROM web_sessions WHERE token_hash=%s OR expires_at<=now()",
                       (digest(request.cookies.get(REFRESH, "")),))
            db.execute("UPDATE users SET last_login_at=now() WHERE id=%s", (user["id"],))
            user["last_login_at"] = utcnow()
            if user["role"] in PRIVILEGED_ROLES:
                db.execute("DELETE FROM auth_challenges WHERE user_id=%s OR expires_at<=now()", (user["id"],))
                challenge = secrets.token_urlsafe(32)
                pending_secret = None
                setup = not user["totp_enabled"] or not user["totp_secret_enc"]
                if setup:
                    pending_secret = encrypt_totp_secret(new_totp_secret())
                db.execute("INSERT INTO auth_challenges(challenge_hash,user_id,pending_totp_secret_enc,expires_at) VALUES (%s,%s,%s,%s)",
                           (digest(challenge), user["id"], pending_secret, utcnow() + timedelta(seconds=60)))
            elif user["role"] == "accountant":
                db.execute("DELETE FROM auth_challenges WHERE user_id=%s OR expires_at<=now()", (user["id"],))
                challenge = secrets.token_urlsafe(32)
                code = f"{secrets.randbelow(1000000):06d}"
                db.execute("INSERT INTO auth_challenges(challenge_hash,user_id,email_code_hash,method,expires_at) VALUES (%s,%s,%s,'email',%s)",
                           (digest(challenge), user["id"], otp_hash(jwt_secret(), data.email, code), utcnow() + timedelta(seconds=60)))
                try:
                    send_login_code(data.email, code)
                except Exception as exc:
                    log.error("Login OTP delivery failed: %s: %s", type(exc).__name__, str(exc)[:300])
                    raise refuse(request, 503, "AUTH_CODE_DELIVERY_FAILED",
                                 "Unable to send sign-in code. Please try again later.",
                                 why="delivery_" + type(exc).__name__) from None
            else:
                db.execute("DELETE FROM auth_challenges WHERE challenge_hash=%s",
                           (digest(request.cookies.get(MFA, "")),))
                session_id, refresh_token, expires_at = issue_session(db, user)
            second_factor = user["role"] in PRIVILEGED_ROLES or user["role"] == "accountant"
            events.record(db, "SIGNIN_PASSWORD_ACCEPTED" if second_factor else "SIGNIN_SUCCEEDED", request,
                          user=user, method="password", next_step="second_factor" if second_factor else None)
    # Raised after the commit, so the failure counter and the event are kept.
    if refusal is not None:
        raise refusal
    if user["role"] in PRIVILEGED_ROLES:
        clear_auth_cookies(response)
        response.set_cookie(MFA, challenge, max_age=60, httponly=True,
                            secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
                            samesite=auth_cookie_samesite(), path="/api/auth")
        result = {"mfaRequired": True, "enrollmentRequired": setup}
        if setup:
            totp_secret = decrypt_totp_secret(pending_secret)
            label = quote(user["email"], safe="")
            result["totpSecret"] = totp_secret
            result["otpauthUrl"] = (
                f"otpauth://totp/Accounting%20Intelligence:{label}?secret={totp_secret}"
                f"&issuer=Accounting%20Intelligence&algorithm=SHA1&digits=6&period=30"
            )
        return result
    if user["role"] == "accountant":
        clear_auth_cookies(response)
        response.set_cookie(MFA, challenge, max_age=60, httponly=True, secure=os.getenv("COOKIE_SECURE", "false").lower() == "true", samesite=auth_cookie_samesite(), path="/api/auth")
        return {"mfaRequired": True, "enrollmentRequired": False, "mfaMethod": "email"}
    set_user_session_cookies(response, user, session_id, refresh_token, expires_at)
    response.delete_cookie(MFA, path="/api/auth")
    return public_user(user)

def me(request: Request):
    with connect() as db:
        return public_user(session_user(db, request))

def generate_backup_codes(request: Request):
    user = require_workspace_user(request, roles=PRIVILEGED_ROLES)
    codes = [f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}" for _ in range(10)]
    with connect() as db:
        db.execute("DELETE FROM mfa_backup_codes WHERE user_id=%s", (user["id"],))
        for code in codes:
            db.execute("INSERT INTO mfa_backup_codes(user_id,code_hash) VALUES (%s,%s)", (user["id"], backup_code_hash(code)))
        events.record(db, "BACKUP_CODES_GENERATED", request, user=user, count=len(codes))
    return {"codes": codes, "generatedAt": utcnow().isoformat()}

def recover_lost_authenticator(data: dict, request: Request, response: Response):
    """Re-enrol a privileged account's authenticator (SEC-01).

    A password alone is never enough. The account must also give a code from its current authenticator
    (``code``) or an unused backup code (``backupCode``). Without either, the person asks for a Super Admin's
    approval (POST /api/auth/mfa-recovery-requests/lost-authenticator). Approval clears the old authenticator,
    and an account with no authenticator enrols at sign-in as it always has, so that path needs no extra
    factor here either.
    """
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    code = str(data.get("code") or "").strip()[:32]
    backup = str(data.get("backupCode") or "").strip()[:32]
    if not email or not password:
        raise refuse(request, 400, "RECOVERY_INPUT_REQUIRED", "Email and password are required.",
                     why="missing_email_or_password")
    secret()
    address, enforce = _limit_address(request)
    address_key = "recovery-address:" + address
    account_key = f"recovery-account:{email}|{address}"
    login_key = "login:" + email
    refusal = None
    with connect() as db:
        if _address_over(request, db, address_key, RECOVERY_ADDRESS_FAILURES, enforce, "RECOVERY_REFUSED", email=email):
            raise _too_many(request, "RECOVERY_REFUSED", scope="address_limit", email=email,
                            seconds=RECOVERY_ADDRESS_FAILURES[1])
        if _over(db, account_key, RECOVERY_ACCOUNT_FAILURES):
            raise _too_many(request, "RECOVERY_REFUSED", scope="account_address_limit", email=email,
                            seconds=RECOVERY_ACCOUNT_FAILURES[1])
        if _over(db, login_key, LOGIN_ACCOUNT_LIMIT):
            raise _too_many(request, "RECOVERY_REFUSED", scope="signin_limit", email=email,
                            seconds=LOGIN_ACCOUNT_LIMIT[1])
        user = user_by_email(db, email)
        valid = verify_password(password, (user or {}).get("password_hash") or DUMMY_PASSWORD)
        if not user or not valid or not active(user) or user["role"] not in PRIVILEGED_ROLES:
            reason = ("unknown_account" if not user else "wrong_password" if not valid
                      else "account_not_active" if not active(user) else "not_privileged")
            add_failure(db, address_key, RECOVERY_ADDRESS_FAILURES[1])
            add_failure(db, account_key, RECOVERY_ACCOUNT_FAILURES[1])
            add_failure(db, login_key, LOGIN_ACCOUNT_LIMIT[1])
            events.record(db, "RECOVERY_FAILED", request, user=user, email=email, outcome="failed", reason=reason)
            refusal = refuse(request, 401, "AUTH_INVALID_CREDENTIALS", INVALID_CREDENTIALS, why=reason)
        else:
            code_key = "mfa-account:" + str(user["id"])
            if (code or backup) and _over(db, code_key, MFA_ACCOUNT_FAILURES):
                raise _too_many(request, "RECOVERY_REFUSED", scope="code_limit", user=user,
                                seconds=MFA_ACCOUNT_FAILURES[1])
            factor, reason = None, None
            if not (user["totp_enabled"] and user["totp_secret_enc"]):
                factor = "no_authenticator_enrolled"
            elif code:
                ok, reason = _check_stored_totp(db, user, code)
                factor = "current_code" if ok else None
            elif backup:
                factor = "backup_code" if _use_backup_code(db, user["id"], backup) else None
                reason = None if factor else "backup_code_invalid"
            if factor:
                db.execute("DELETE FROM auth_challenges WHERE user_id=%s", (user["id"],))
                challenge = secrets.token_urlsafe(32)
                pending = encrypt_totp_secret(new_totp_secret())
                db.execute("INSERT INTO auth_challenges(challenge_hash,user_id,pending_totp_secret_enc,expires_at) VALUES (%s,%s,%s,%s)", (digest(challenge), user["id"], pending, utcnow() + timedelta(seconds=60)))
                events.record(db, "RECOVERY_STARTED", request, user=user, factor=factor)
            elif not code and not backup:
                events.record(db, "RECOVERY_REFUSED", request, user=user, outcome="refused", reason="password_only")
                refusal = refuse(request, 403, "RECOVERY_SECOND_FACTOR_REQUIRED",
                                 "Enter a code from your current authenticator or an unused backup code. If you have "
                                 "neither, sign in and request recovery so a Super Admin can approve it.",
                                 why="password_only")
            else:
                add_failure(db, address_key, RECOVERY_ADDRESS_FAILURES[1])
                add_failure(db, account_key, RECOVERY_ACCOUNT_FAILURES[1])
                add_failure(db, code_key, MFA_ACCOUNT_FAILURES[1])
                events.record(db, "RECOVERY_REFUSED", request, user=user, outcome="failed", reason=reason)
                refusal = refuse(request, 400, "RECOVERY_FACTOR_INVALID",
                                 "The authenticator code or backup code is invalid or was already used.", why=reason)
    if refusal is not None:
        raise refusal
    response.set_cookie(MFA, challenge, max_age=60, httponly=True, secure=os.getenv("COOKIE_SECURE", "false").lower() == "true", samesite=auth_cookie_samesite(), path="/api/auth")
    totp_secret = decrypt_totp_secret(pending)
    label = quote(email, safe="")
    return {"mfaRequired": True, "enrollmentRequired": True, "totpSecret": totp_secret, "otpauthUrl": f"otpauth://totp/Accounting%20Intelligence:{label}?secret={totp_secret}&issuer=Accounting%20Intelligence&algorithm=SHA1&digits=6&period=30"}

def list_auth_sessions(request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT session_id,expires_at FROM web_sessions WHERE user_id=%s AND expires_at>now() ORDER BY expires_at DESC", (user["id"],)).fetchall()
    return [{"id": str(row["session_id"]), "expiresAt": str(row["expires_at"]), "current": False} for row in rows]

def resend_mfa(request: Request, response: Response):
    """Issue a fresh email MFA code for the current login challenge."""
    challenge = request.cookies.get(MFA, "")
    if not challenge:
        raise HTTPException(400, "Your sign-in challenge has expired. Sign in again.")
    rate_limit("resend-mfa:" + digest(challenge), 3, 60)
    with connect() as db:
        row = db.execute("""SELECT c.user_id, c.method, u.email
            FROM auth_challenges c JOIN users u ON u.id=c.user_id
            WHERE c.challenge_hash=%s AND c.method='email' AND c.expires_at>now()
            FOR UPDATE OF c""", (digest(challenge),)).fetchone()
        if not row:
            raise HTTPException(400, "Your sign-in challenge has expired. Sign in again.")
        code = f"{secrets.randbelow(1000000):06d}"
        new_challenge = secrets.token_urlsafe(32)
        db.execute("DELETE FROM auth_challenges WHERE user_id=%s", (row["user_id"],))
        db.execute("""INSERT INTO auth_challenges
            (challenge_hash,user_id,email_code_hash,method,expires_at)
            VALUES (%s,%s,%s,'email',%s)""",
            (digest(new_challenge), row["user_id"],
             otp_hash(jwt_secret(), row["email"], code),
             utcnow() + timedelta(seconds=60)))
        try:
            send_login_code(row["email"], code)
        except Exception as exc:
            log.error("MFA resend delivery failed: %s: %s", type(exc).__name__, str(exc)[:300])
            raise refuse(request, 503, "AUTH_CODE_DELIVERY_FAILED",
                         "Unable to send a new sign-in code. Please try again.",
                         why="delivery_" + type(exc).__name__) from None
    response.set_cookie(MFA, new_challenge, max_age=60, httponly=True,
                        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
                        samesite=auth_cookie_samesite(), path="/api/auth")
    return {"message": "A new sign-in code has been sent.", "expiresIn": 60}

def verify_mfa(data: MfaCodeInput, request: Request, response: Response):
    """Second sign-in step. Accepts the emailed code, a code from the authenticator (once per time step), a
    code from a new authenticator being enrolled, or an unused backup code (once each). Backup codes are not
    accepted while a new authenticator is being enrolled: that step must prove the new one works."""
    challenge = request.cookies.get(MFA, "")
    code = data.code
    address, enforce = _limit_address(request)
    address_key = "mfa-address:" + address
    method = None
    user = None
    refusal = None
    session_id = refresh_token = expires_at = None
    with connect() as db:
        row = db.execute("""SELECT c.*, u.*, t.tenant_code, t.status AS tenant_status
            FROM auth_challenges c JOIN users u ON u.id=c.user_id
            LEFT JOIN tenants t ON t.id=u.tenant_id
            WHERE c.challenge_hash=%s AND c.expires_at>now() AND c.attempts<5
            FOR UPDATE OF c,u""", (digest(challenge),)).fetchone()
        if not row:
            # Refused before anything is counted: without a live challenge there is no account to protect, and
            # counting these would let anyone fill a shared address's allowance without even a password.
            raise refuse(request, 400, "MFA_CHALLENGE_EXPIRED", "Your sign-in challenge has expired. Sign in again.",
                         why="no_live_challenge")
        account_key = "mfa-account:" + str(row["id"])
        if _address_over(request, db, address_key, MFA_ADDRESS_FAILURES, enforce, "MFA_CODE_REJECTED", user=row):
            raise _too_many(request, "MFA_CODE_REJECTED", scope="address_limit", user=row)
        if _over(db, account_key, MFA_ACCOUNT_FAILURES):
            raise _too_many(request, "MFA_CODE_REJECTED", scope="account_limit", user=row)
        reason = "account_not_active" if not active(row) else None
        if reason is None:
            db.execute("UPDATE auth_challenges SET attempts=attempts+1 WHERE challenge_hash=%s",
                       (digest(challenge),))
            pending = row["pending_totp_secret_enc"]
            if (row.get("method") == "email" and row.get("email_code_hash") and code.isdigit()
                    and hmac.compare_digest(row["email_code_hash"], otp_hash(jwt_secret(), row["email"], code))):
                method = "email_code"
            elif pending:
                seed = decrypt_totp_secret(pending)
                step = totp_step(seed, code) if code.isdigit() else None
                if step is not None and claim_totp_step(db, row["id"], seed, step):
                    method = "new_authenticator"
                else:
                    reason = "code_already_used" if step is not None else "wrong_code"
            elif row["totp_secret_enc"] and code.isdigit():
                ok, reason = _check_stored_totp(db, row, code)
                method = "authenticator" if ok else None
            elif looks_like_backup_code(code):
                if _use_backup_code(db, row["id"], code):
                    method = "backup_code"
                else:
                    reason = "backup_code_invalid"
            else:
                reason = "wrong_code"
        if method:
            user = row
            if method == "new_authenticator":
                replaced = bool(row["totp_enabled"] and row["totp_secret_enc"])
                db.execute("UPDATE users SET totp_secret_enc=%s,totp_enabled=true WHERE id=%s",
                           (row["pending_totp_secret_enc"], row["id"]))
                cleared = {}
                if replaced:
                    # The old authenticator is gone, so are the backup codes and sessions that went with it.
                    cleared = _clear_old_second_factor(db, row["id"])
                events.record(db, "AUTHENTICATOR_ENROLLED", request, user=row,
                              reason="replaced_after_recovery" if replaced else "first_enrolment", **cleared)
            if method == "backup_code":
                remaining = db.execute("SELECT count(*) AS n FROM mfa_backup_codes WHERE user_id=%s AND used_at IS NULL",
                                       (row["id"],)).fetchone()["n"]
                events.record(db, "BACKUP_CODE_USED", request, user=row, remaining=remaining)
            db.execute("DELETE FROM auth_challenges WHERE challenge_hash=%s", (digest(challenge),))
            session_id, refresh_token, expires_at = issue_session(db, user)
            events.record(db, "SIGNIN_SUCCEEDED", request, user=row, method=method)
        else:
            add_failure(db, address_key, MFA_ADDRESS_FAILURES[1])
            add_failure(db, account_key, MFA_ACCOUNT_FAILURES[1])
            events.record(db, "MFA_CODE_REJECTED", request, user=row, outcome="failed", reason=reason)
            refusal = refuse(request, 400, "MFA_CODE_INVALID", INVALID_CODE, why=reason)
    # Raised after the commit, so the attempt, the failure counters and the event are kept.
    if refusal is not None:
        raise refusal
    set_user_session_cookies(response, user, session_id, refresh_token, expires_at)
    response.delete_cookie(MFA, path="/api/auth")
    return public_user(user)

def refresh_session(request: Request, response: Response):
    token = request.cookies.get(REFRESH, "")
    replacement = secrets.token_urlsafe(48)
    with connect() as db:
        row = db.execute("""SELECT s.session_id,s.expires_at,u.*,t.tenant_code,t.status AS tenant_status
            FROM web_sessions s JOIN users u ON u.id=s.user_id
            LEFT JOIN tenants t ON t.id=u.tenant_id
            WHERE s.token_hash=%s AND s.expires_at>now()
            FOR UPDATE OF s,u""", (digest(token),)).fetchone()
        if not active(row):
            raise HTTPException(401, "Sign in with an active company account.")
        db.execute("UPDATE web_sessions SET token_hash=%s WHERE session_id=%s",
                   (digest(replacement), row["session_id"]))
        session_id = str(row["session_id"])
        expires_at = row["expires_at"]
    set_user_session_cookies(response, row, session_id, replacement, expires_at)
    return {"success": True}

def logout(request: Request, response: Response):
    with connect() as db:
        db.execute("DELETE FROM web_sessions WHERE token_hash=%s",
                   (digest(request.cookies.get(REFRESH, "")),))
    clear_auth_cookies(response)
    response.delete_cookie(RESET, path="/api/auth")
    return {"success": True}

def authorize_workspace(path: str, request: Request):
    segments = path.split("/")
    if len(segments) not in (2, 3) or not all(segments):
        raise HTTPException(403, "This workspace route is not available.")
    area, page = segments[:2]
    allowed_role = WORKSPACE_PERMISSIONS.get(area)
    if not allowed_role or page not in allowed_role[1]:
        raise HTTPException(403, "This workspace route is not available.")
    if len(segments) == 3 and page not in DETAIL_PAGES and not (page == 'evaluation' and segments[2] == 'effort-study'):
        raise HTTPException(403, "This workspace route is not available.")
    with connect() as db:
        user = session_user(db, request)
    if user["role"] != allowed_role[0]:
        raise HTTPException(403, "Your account role cannot access this workspace route.")
    return {"allowed": True}

def forgot_password(data: EmailInput, response: Response):
    signing_secret = secret()
    rate_limit("reset-minute:" + data.email, 1, 60)
    rate_limit("reset-window:" + data.email, 5, 900)
    response.delete_cookie(RESET, path="/api/auth")
    with connect() as db:
        user = user_by_email(db, data.email)
        if not active(user):
            # Do not reveal whether an email belongs to an active account.
            return {"message": "If this email belongs to an active account, a reset code has been sent."}
        code = f"{secrets.randbelow(1000000):06d}"
        db.execute("""INSERT INTO password_challenges(email,user_id,code_hash,expires_at)
            VALUES (%s,%s,%s,%s) ON CONFLICT(email) DO UPDATE SET
            code_hash=excluded.code_hash, expires_at=excluded.expires_at, sent_at=now(),
            attempts=0, grant_hash=NULL, grant_expires_at=NULL""",
            (data.email, user["id"], otp_hash(signing_secret, data.email, code), utcnow() + timedelta(seconds=RESET_CODE_SECONDS)))
        try:
            send_reset_code(data.email, code)
        except Exception as exc:
            log.error("Reset email delivery failed: %s", type(exc).__name__)
            raise HTTPException(503, "Unable to send email. Please try again later or contact support.")
    return {"message": "If this email belongs to an active account, a reset code has been sent."}

def verify_reset_code(data: VerifyInput, response: Response):
    signing_secret = secret()
    rate_limit("verify:" + data.email, 10, 900)
    valid = False
    with connect() as db:
        row = db.execute("SELECT * FROM password_challenges WHERE email=%s FOR UPDATE", (data.email,)).fetchone()
        if row and row["expires_at"] > utcnow() and row["attempts"] < 5 and not row["grant_hash"]:
            db.execute("UPDATE password_challenges SET attempts=attempts+1 WHERE email=%s", (data.email,))
            valid = hmac.compare_digest(row["code_hash"], otp_hash(signing_secret, data.email, data.code))
            if valid:
                token = secrets.token_urlsafe(32)
                db.execute("UPDATE password_challenges SET grant_hash=%s,grant_expires_at=%s WHERE email=%s",
                           (digest(token), utcnow() + timedelta(seconds=60), data.email))
    # Raise after committing so wrong-code attempts cannot be rolled back.
    if not valid:
        raise HTTPException(400, "Code is invalid, expired or already used. Request a new code.")
    response.set_cookie(RESET, token, max_age=60, httponly=True,
                        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
                        samesite=auth_cookie_samesite(), path="/api/auth")
    return {"success": True}

def reset_status(request: Request):
    with connect() as db:
        row = db.execute("SELECT 1 FROM password_challenges WHERE grant_hash=%s AND grant_expires_at>now()",
                         (digest(request.cookies.get(RESET, "")),)).fetchone()
    if not row:
        raise HTTPException(401, "Verify your email code before resetting your password.")
    return {"valid": True}

def reset_password(data: NewPassword, request: Request, response: Response):
    data.validate_password()
    with connect() as db:
        row = db.execute("""SELECT * FROM password_challenges WHERE grant_hash=%s
            AND grant_expires_at>now() FOR UPDATE""", (digest(request.cookies.get(RESET, "")),)).fetchone()
        if not row or not active(user_by_email(db, row["email"])):
            raise HTTPException(400, "Reset authorization is invalid or expired. Request a new code.")
        db.execute("UPDATE users SET password_hash=%s,must_change_password=false WHERE id=%s",
                   (hash_password(data.password), row["user_id"]))
        revoke_user_sessions(db, row["user_id"])
        db.execute("DELETE FROM password_challenges WHERE email=%s", (row["email"],))
    response.delete_cookie(RESET, path="/api/auth")
    clear_auth_cookies(response)
    return {"success": True}

def change_password(data: NewPassword, request: Request):
    data.validate_password()
    with connect() as db:
        user = session_user(db, request)
        # This endpoint is only for the existing forced-first-login screen.
        if not user["must_change_password"]:
            raise HTTPException(403, "Use the email reset flow to change your password.")
        db.execute("UPDATE users SET password_hash=%s,must_change_password=false WHERE id=%s",
                   (hash_password(data.password), user["id"]))
        claims = decode_access_token(request.cookies.get(ACCESS, ""))
        revoke_user_sessions(db, user["id"], keep_session_id=claims["jti"])
        db.execute("DELETE FROM password_challenges WHERE user_id=%s", (user["id"],))
        user["must_change_password"] = False
    return public_user(user)

def request_mfa_recovery(data: dict, request: Request):
    reason = str(data.get("reason", "")).strip()[:500]
    if not reason:
        raise refuse(request, 400, "RECOVERY_REASON_REQUIRED", "A recovery reason is required.", why="no_reason")
    email = str(data.get("email", "")).strip().lower()
    with connect() as db:
        requester = session_user(db, request)
        # Permission first, so a signed-in user cannot learn which emails belong to privileged accounts.
        if requester["role"] != "super_admin" and email != str(requester["email"]).strip().lower():
            raise refuse(request, 403, "RECOVERY_NOT_ALLOWED",
                         "Only the affected user or a Super Admin can request MFA recovery.", why="not_owner_or_super_admin")
        target = user_by_email(db, email)
        if not target or target["role"] not in PRIVILEGED_ROLES:
            raise refuse(request, 404, "RECOVERY_TARGET_NOT_FOUND", "Privileged account not found.", why="no_privileged_target")
        row = db.execute("""INSERT INTO mfa_recovery_requests(requester_id,target_user_id,reason)
            VALUES (%s,%s,%s) ON CONFLICT (target_user_id,status) DO UPDATE SET reason=EXCLUDED.reason,created_at=now()
            RETURNING id,status,created_at""", (requester["id"], target["id"], reason)).fetchone()
        events.record(db, "RECOVERY_REQUESTED", request, user=target, requested_by=requester["id"],
                      recovery_request=row["id"], via="signed_in")
    return {"id": str(row["id"]), "status": row["status"], "createdAt": str(row["created_at"])}

def request_lost_authenticator_recovery(data: dict, request: Request):
    """Create a pending recovery request from the password-verified MFA challenge.

    This does not reset MFA or grant access. A Super Admin must still approve it.
    """
    reason = str(data.get("reason", "")).strip()[:500]
    if not reason:
        raise refuse(request, 400, "RECOVERY_REASON_REQUIRED", "A recovery reason is required.", why="no_reason")
    challenge = request.cookies.get(MFA, "")
    expired = "Your sign-in challenge has expired. Sign in again."
    if not challenge:
        raise refuse(request, 401, "RECOVERY_CHALLENGE_EXPIRED", expired, why="no_challenge_cookie")
    with connect() as db:
        row = db.execute("""SELECT c.user_id,u.id,u.email,u.role,u.name,u.tenant_id
            FROM auth_challenges c JOIN users u ON u.id=c.user_id
            WHERE c.challenge_hash=%s AND c.expires_at>now() AND c.attempts<5""", (digest(challenge),)).fetchone()
        if not row or row["role"] not in PRIVILEGED_ROLES:
            raise refuse(request, 401, "RECOVERY_CHALLENGE_EXPIRED", expired, why="no_live_privileged_challenge")
        recovery = db.execute("""INSERT INTO mfa_recovery_requests(requester_id,target_user_id,reason)
            VALUES (%s,%s,%s) ON CONFLICT (target_user_id,status) DO UPDATE SET reason=EXCLUDED.reason,created_at=now()
            RETURNING id,status,created_at""", (row["user_id"], row["user_id"], reason)).fetchone()
        events.record(db, "RECOVERY_REQUESTED", request, user=row, recovery_request=recovery["id"], via="sign_in_challenge")
    return {"id": str(recovery["id"]), "status": recovery["status"], "createdAt": str(recovery["created_at"])}

def list_mfa_recovery_requests(request: Request):
    with connect() as db:
        admin = session_user(db, request)
        if admin["role"] != "super_admin":
            raise refuse(request, 403, "RECOVERY_SUPER_ADMIN_REQUIRED", "Super Admin approval required.", why="list_not_super_admin")
        rows = db.execute("""SELECT r.*,u.email AS target_email,u.name AS target_name
            FROM mfa_recovery_requests r JOIN users u ON u.id=r.target_user_id
            ORDER BY r.created_at DESC""").fetchall()
    return [{**dict(row), "id": str(row["id"]), "requester_id": str(row["requester_id"]), "target_user_id": str(row["target_user_id"])} for row in rows]

def approve_mfa_recovery(request_id: str, request: Request):
    with connect() as db:
        admin = session_user(db, request)
        if admin["role"] != "super_admin":
            raise refuse(request, 403, "RECOVERY_SUPER_ADMIN_REQUIRED", "Super Admin approval required.", why="approve_not_super_admin")
        row = db.execute("SELECT * FROM mfa_recovery_requests WHERE id=%s AND status='pending' FOR UPDATE", (request_id,)).fetchone()
        if not row:
            raise refuse(request, 404, "RECOVERY_REQUEST_NOT_FOUND", "Pending recovery request not found.", why="no_pending_request")
        db.execute("UPDATE users SET totp_enabled=false,totp_secret_enc=NULL WHERE id=%s", (row["target_user_id"],))
        cleared = _clear_old_second_factor(db, row["target_user_id"])
        db.execute("UPDATE mfa_recovery_requests SET status='approved',reviewed_at=now(),reviewed_by=%s WHERE id=%s", (admin["id"], request_id))
        target = db.execute("SELECT id,email,name,role,tenant_id FROM users WHERE id=%s", (row["target_user_id"],)).fetchone()
        events.record(db, "RECOVERY_APPROVED", request, user=target, approved_by=admin["id"], recovery_request=request_id,
                      **cleared)
    return {"success": True}

def activate(data: ActivationInput):
    data.validate_password()
    with connect() as db:
        row = db.execute("""SELECT * FROM auth_tokens WHERE token_hash=%s AND purpose='activation'
            AND used_at IS NULL AND expires_at>now() FOR UPDATE""", (digest(data.token),)).fetchone()
        if not row:
            raise HTTPException(400, "Invitation is invalid or expired. Contact your administrator.")
        user = db.execute("SELECT email FROM users WHERE id=%s FOR UPDATE", (row["user_id"],)).fetchone()
        user = user_by_email(db, user["email"].lower())
        if user["status"] != "invited" or user["tenant_status"] != "active":
            raise HTTPException(400, "Invitation or company is not active.")
        # The invitee just chose this password, so no forced change on first sign-in.
        db.execute("UPDATE users SET password_hash=%s,status='active',must_change_password=false WHERE id=%s",
                   (hash_password(data.password), user["id"]))
        db.execute("UPDATE auth_tokens SET used_at=now() WHERE user_id=%s AND purpose='activation' AND used_at IS NULL", (user["id"],))
    return {"success": True}
"""Security API route registrations."""

SEC01_ROUTES = {
    "/api/auth/login", "/api/auth/resend-mfa", "/api/auth/verify-mfa", "/api/auth/backup-codes",
    "/api/auth/recover-authenticator", "/api/auth/mfa-recovery-requests",
    "/api/auth/mfa-recovery-requests/lost-authenticator", "/api/admin/mfa-recovery-requests",
    "/api/admin/mfa-recovery-requests/{request_id}/approve",
}


class _SecurityRouter:
    """Registers the sign-in and recovery routes with AuthRoute; every other route as before."""

    def __init__(self, router):
        self.router = router

    def add_api_route(self, path, endpoint, **kwargs):
        if path in SEC01_ROUTES:
            kwargs.setdefault("route_class_override", AuthRoute)
        return self.router.add_api_route(path, endpoint, **kwargs)


def register(router, handlers):
    # An unusable TOTP_ENCRYPTION_KEY(_PREVIOUS) or CLIENT_IP_HEADER_SECRET stops the app here, at startup.
    check_seed_key_config()
    events.check_config()
    router = _SecurityRouter(router)
    router.add_api_route('/api/auth/profile', update_profile, methods=['PATCH'])
    router.add_api_route('/api/auth/login', login, methods=['POST'])
    router.add_api_route('/api/auth/me', me, methods=['GET'])
    router.add_api_route('/api/auth/sessions', list_auth_sessions, methods=['GET'])
    router.add_api_route('/api/auth/resend-mfa', resend_mfa, methods=['POST'])
    router.add_api_route('/api/auth/verify-mfa', verify_mfa, methods=['POST'])
    router.add_api_route('/api/auth/backup-codes', generate_backup_codes, methods=['POST'])
    router.add_api_route('/api/auth/recover-authenticator', recover_lost_authenticator, methods=['POST'])
    router.add_api_route('/api/auth/refresh', refresh_session, methods=['POST'])
    router.add_api_route('/api/auth/logout', logout, methods=['POST'])
    router.add_api_route('/api/auth/authorize', authorize_workspace, methods=['GET'])
    router.add_api_route('/api/auth/forgot-password', forgot_password, methods=['POST'])
    router.add_api_route('/api/auth/verify-reset-code', verify_reset_code, methods=['POST'])
    router.add_api_route('/api/auth/reset-status', reset_status, methods=['GET'])
    router.add_api_route('/api/auth/reset-password', reset_password, methods=['POST'])
    router.add_api_route('/api/auth/change-password', change_password, methods=['POST'])
    router.add_api_route('/api/auth/mfa-recovery-requests', request_mfa_recovery, methods=['POST'])
    router.add_api_route('/api/auth/mfa-recovery-requests/lost-authenticator', request_lost_authenticator_recovery, methods=['POST'])
    router.add_api_route('/api/admin/mfa-recovery-requests', list_mfa_recovery_requests, methods=['GET'])
    router.add_api_route('/api/admin/mfa-recovery-requests/{request_id}/approve', approve_mfa_recovery, methods=['POST'])
    router.add_api_route('/api/auth/activate', activate, methods=['POST'])
