"""Security events for sign-in and authenticator recovery (SEC-01).

Each event is written twice: as a row in ``audit_logs`` and as one server log line that carries the request
ID. The row is written on the caller's database connection, inside a savepoint, so it commits with the
request's own work and a failed audit insert can never break or roll back a sign-in. Callers that refuse a
request write the event, let their transaction commit, and raise afterwards.

Privacy: the row never holds a password, a code, a secret or a token. For an address that matches no account,
the typed email is not stored; only a 12-character keyed hash of it is (HMAC-SHA256 under a key derived from
AUTH_SECRET), so repeated attempts on one email can be grouped without keeping it, and the hint cannot be
matched against a list of known emails without the secret.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import os

from security.refusals import request_id

log = logging.getLogger("security.events")

AUDIT_ROLES = frozenset({"super_admin", "local_admin", "accountant"})
FORWARDED_FOR = "x-forwarded-for"
# The frontend's server (the Vercel rewrite) may name the browser's address in CLIENT_IP_HEADER. The backend
# believes it only when CLIENT_IP_SECRET_HEADER carries the shared secret in CLIENT_IP_SECRET_ENV, compared in
# constant time. Without the variable, or with a wrong or missing secret, the header is ignored.
CLIENT_IP_HEADER = "x-client-ip"
CLIENT_IP_SECRET_HEADER = "x-client-ip-secret"
CLIENT_IP_SECRET_ENV = "CLIENT_IP_HEADER_SECRET"


def _valid_address(value: str) -> str | None:
    value = (value or "").strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def _client_ip_secret() -> str | None:
    value = os.getenv(CLIENT_IP_SECRET_ENV, "").strip()
    if not value:
        return None
    if len(value) < 32 or value.startswith("replace-"):
        raise RuntimeError(f"{CLIENT_IP_SECRET_ENV} is set but shorter than 32 characters or a placeholder. Set a "
                           "random value of at least 32 characters, or remove the variable.")
    return value


def check_config() -> None:
    """Called while the app starts: an unusable CLIENT_IP_HEADER_SECRET stops it."""
    _client_ip_secret()


def client_ip_header_configured() -> bool:
    """True once CLIENT_IP_HEADER_SECRET is set, so browser traffic is expected to carry a trusted address and a
    request without one did not come through the frontend."""
    try:
        return _client_ip_secret() is not None
    except RuntimeError:
        return False


def _trusted_header_address(headers) -> str | None:
    try:
        expected = _client_ip_secret()
    except RuntimeError:
        return None
    if not expected:
        return None
    supplied = headers.get(CLIENT_IP_SECRET_HEADER, "") or ""
    if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        return None
    return _valid_address(headers.get(CLIENT_IP_HEADER, ""))


def client_address_info(request) -> tuple[str, bool]:
    """The address the limits and events use for this request, and whether it can be trusted to be one person's.

    1. When the frontend's server sends ``X-Client-IP`` with the matching ``X-Client-IP-Secret``, that address is
       used and is trusted: per-address limits block when it is over them.
    2. Otherwise the address comes from ``X-Forwarded-For``. Behind Render, uvicorn is not started with
       ``--forwarded-allow-ips``, so ``request.client.host`` is Render's proxy. Render keeps whatever
       ``X-Forwarded-For`` the caller sent and appends the address that connected to it, so only entries counted
       from the right were added by a proxy; the left end can be typed by anyone. The address is the entry
       ``CLIENT_ADDRESS_PROXY_HOPS`` places from the right (default 1). 0 ignores the header, and must be used
       when nothing sits in front of uvicorn (docker-compose, local runs), or a caller could pick its own
       address. When the header is missing or too short, the socket address is used.

    The browser reaches the API through the frontend's Vercel rewrite, so the address in case 2 is a Vercel
    egress address that many users share. It is therefore never trusted: over a per-address limit, the request
    is logged, not refused (see routes ``_address_over`` and docs/security/debug/SEC-01.md).
    """
    headers = getattr(request, "headers", None) or {}
    trusted = _trusted_header_address(headers)
    if trusted:
        return trusted, True
    try:
        hops = max(0, int(os.getenv("CLIENT_ADDRESS_PROXY_HOPS", "1")))
    except ValueError:
        hops = 1
    forwarded = headers.get(FORWARDED_FOR, "") if hops else ""
    if forwarded:
        entries = [part.strip() for part in forwarded.split(",") if part.strip()]
        if len(entries) >= hops:
            address = _valid_address(entries[-hops])
            if address:
                return address, False
    client = getattr(request, "client", None)
    return _valid_address(getattr(client, "host", "") or "") or "unknown", False


def client_address(request) -> str:
    return client_address_info(request)[0]


def email_hint(email: str | None) -> str:
    key = hashlib.sha256(os.getenv("AUTH_SECRET", "").encode() + b":email-hint").digest()
    return hmac.new(key, (email or "").strip().lower().encode(), hashlib.sha256).hexdigest()[:12]


def record(db, action: str, request=None, *, user=None, email: str | None = None,
           outcome: str = "ok", reason: str | None = None, **extra) -> None:
    """Write one security event. Never raises: a failed write is logged and the request goes on."""
    rid = request_id(request) if request is not None else "-"
    address = client_address(request) if request is not None else "-"
    known = bool(user and user.get("id"))
    fields = {"outcome": outcome, "reason": reason, "address": address, "request_id": rid, **extra}
    if not known:
        fields["email_hint"] = email_hint(email)
    details = " ".join(f"{key}={value}" for key, value in fields.items() if value not in (None, ""))
    log.info("security_event action=%s user_id=%s %s", action, user.get("id") if known else "-", details)
    if db is None:
        return
    role = user.get("role") if known else None
    values = (
        user.get("tenant_id") if known else None,
        user.get("id") if known else None,
        (user.get("name") or user.get("email") or "Unknown") if known else "Unknown account",
        role if role in AUDIT_ROLES else "system",
        action,
        (user.get("email") or "account") if known else "unknown account",
        details[:1000],
    )
    statement = """INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
        VALUES (%s,%s,%s,%s,%s,%s,%s)"""
    try:
        savepoint = getattr(db, "transaction", None)
        if savepoint is None:
            db.execute(statement, values)
        else:
            with savepoint():
                db.execute(statement, values)
    except Exception as exc:  # noqa: BLE001 - an audit failure must not lock anyone out
        log.error("security_event_write_failed action=%s request_id=%s error=%s", action, rid, type(exc).__name__)
