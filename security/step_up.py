"""A fresh authenticator code before a change of power (RBAC-05, docs/specs/RBAC-05.md).

Switching a lane live, raising a limit and asking for a new admin need more than an open session once
``FRESH_CODE_REQUIRED`` is on: a code from the person's authenticator, checked in the last five minutes. Off by
default. An empty value, ``off``, ``false``, ``no`` or ``0`` is off; any other value is on, so a misspelt one never
switches the rule off without a word.

- ``confirm`` checks the code as sign-in does: against the stored seed, once per time step, and against the same
  allowance of wrong codes for the account, so this is not a second place to guess. The code that signed the person
  in was used there and is refused here.
- ``require`` refuses with ``STEP_UP_REQUIRED`` when the session has no such proof. It is called inside the
  transaction that makes the change, before its first write.

The proof is one row in ``auth_rate_limits``, as a used code is (no schema change). Its key is a digest of the person
and the session, so it is good for that session only. A refreshed access token keeps its session, so the proof stays.
The row holds the time of the check and never the code; neither do the events, the refusals or the log lines.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta

from security import events
from security.authentication import (
    SeedKeyError,
    add_failure,
    claim_totp_step,
    decode_access_token,
    decrypt_totp_secret_for_use,
    digest,
    encrypt_totp_secret,
    recent_failures,
    totp_step,
)
from security.refusals import refuse

log = logging.getLogger("security.step_up")

SETTING = "FRESH_CODE_REQUIRED"
OFF, ON = frozenset({"", "off", "false", "no", "0"}), frozenset({"on", "true", "yes", "1"})
FRESH = timedelta(minutes=5)
CODE_FAILURES = (10, 900)  # MFA_ACCOUNT_FAILURES in services/routes/security/routes.py, on the same counter
PROOF_PREFIX = "step-up:"


def enabled() -> bool:
    value = os.getenv(SETTING, "").strip().lower()
    if value not in OFF | ON:
        log.warning("%s has a value that is neither on nor off, so the rule is on.", SETTING)
    return value not in OFF


def _now(db) -> datetime:
    """The time now, not the time this transaction began: a change can wait for a lock."""
    return db.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def _proof_key(request, user) -> str:
    import main  # main imports the routes, which import this module
    session = decode_access_token(request.cookies.get(main.ACCESS, ""))["jti"]
    return PROOF_PREFIX + digest(f"{user['id']}:{session}")


def require(db, request, user, why: str) -> None:
    """Refuse the change unless this session proved a code in the last five minutes. Call before the first write."""
    if not enabled():
        return
    row = db.execute("SELECT window_start FROM auth_rate_limits WHERE key=%s", (_proof_key(request, user),)).fetchone()
    if row and _now(db) - row["window_start"] < FRESH:
        return
    raise refuse(request, 403, "STEP_UP_REQUIRED",
                 "Enter a code from your authenticator app to make this change.", why=why)


def confirm(db, request, user, code):
    """Check a code and keep the proof. Returns ``(verified until, None)`` or ``(None, the refusal)``.

    The caller raises the refusal after its transaction commits, so the failure is counted and the event is kept."""
    person = db.execute("SELECT * FROM users WHERE id=%s FOR NO KEY UPDATE", (user["id"],)).fetchone()
    guesses = "mfa-account:" + str(user["id"])
    if recent_failures(db, guesses, CODE_FAILURES[1]) >= CODE_FAILURES[0]:
        events.record(None, "MFA_CODE_REJECTED", request, user=person, outcome="refused", reason="account_code_limit",
                      via="step_up")
        return None, refuse(request, 429, "AUTH_TOO_MANY_ATTEMPTS", "Too many attempts. Please wait and try again.",
                            why="account_code_limit", retry_after=CODE_FAILURES[1])
    if not person["totp_enabled"] or not person["totp_secret_enc"]:
        return None, refuse(request, 403, "STEP_UP_NOT_ENROLLED",
                            "Set up an authenticator app on your account first.", why="no_authenticator")
    try:
        seed, needs_rekey = decrypt_totp_secret_for_use(person["totp_secret_enc"])
    except SeedKeyError:
        log.error("totp_seed_unreadable user_id=%s", user["id"])
        return None, refuse(request, 503, "AUTH_SEED_KEY_UNAVAILABLE",
                            "Authenticator codes cannot be checked right now. Please contact support.",
                            why="seed_unreadable")
    code = code.strip() if isinstance(code, str) else ""
    step = totp_step(seed, code) if len(code) == 6 and code.isascii() and code.isdigit() else None
    if step is None or not claim_totp_step(db, user["id"], seed, step):
        reason = "wrong_code" if step is None else "code_already_used"
        add_failure(db, guesses, CODE_FAILURES[1])
        events.record(db, "MFA_CODE_REJECTED", request, user=person, outcome="failed", reason=reason, via="step_up")
        return None, refuse(request, 403, "STEP_UP_CODE_INVALID",
                            "That code is wrong or was already used. Enter the next code your app shows.", why=reason)
    if needs_rekey:
        db.execute("UPDATE users SET totp_secret_enc=%s WHERE id=%s", (encrypt_totp_secret(seed), user["id"]))
        events.record(db, "TOTP_SEED_REKEYED", None, user=person)
    now = _now(db)
    db.execute("DELETE FROM auth_rate_limits WHERE key LIKE %s AND window_start < %s", (PROOF_PREFIX + "%", now - FRESH))
    db.execute("""INSERT INTO auth_rate_limits(key, window_start) VALUES (%s, %s)
        ON CONFLICT (key) DO UPDATE SET window_start=EXCLUDED.window_start""", (_proof_key(request, user), now))
    events.record(db, "STEP_UP_CONFIRMED", request, user=person)
    return now + FRESH, None
