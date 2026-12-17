"""Security events for sign-in and authenticator recovery (SEC-01).

Each event is written twice: as a row in ``audit_logs`` and as one server log line that carries the request
ID. The row is written on the caller's database connection, inside a savepoint, so it commits with the
request's own work and a failed audit insert can never break or roll back a sign-in. Callers that refuse a
request write the event, let their transaction commit, and raise afterwards.

Privacy: the row never holds a password, a code, a secret or a token. For an address that matches no account,
the typed email is not stored; only the first 12 characters of its SHA-256 digest are, so repeated attempts
on one address can be grouped without keeping it.
"""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import os

from security.refusals import request_id

log = logging.getLogger("security.events")

AUDIT_ROLES = frozenset({"super_admin", "local_admin", "accountant"})
FORWARDED_FOR = "x-forwarded-for"


def _valid_address(value: str) -> str | None:
    value = (value or "").strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def client_address(request) -> str:
    """The address the limits and events use for this request.

    Behind Render, the connection uvicorn sees comes from Render's proxy, and uvicorn is not started with
    ``--forwarded-allow-ips``, so ``request.client.host`` is the proxy. Render's proxy keeps whatever
    ``X-Forwarded-For`` the caller sent and appends the address that connected to it, so only entries
    counted from the right were added by a proxy; the left end can be typed by anyone. The address is the
    entry ``CLIENT_ADDRESS_PROXY_HOPS`` places from the right (default 1: the one Render appended). 0
    ignores the header. When the header is missing or too short, the socket address is used.

    The browser reaches the API through the frontend's Vercel rewrite, so the address Render appends is a
    Vercel egress address, which many users share. The per-address limits are counted on failures only and
    set high for that reason (see docs/security/debug/SEC-01.md).
    """
    try:
        hops = max(0, int(os.getenv("CLIENT_ADDRESS_PROXY_HOPS", "1")))
    except ValueError:
        hops = 1
    headers = getattr(request, "headers", None) or {}
    forwarded = headers.get(FORWARDED_FOR, "") if hops else ""
    if forwarded:
        entries = [part.strip() for part in forwarded.split(",") if part.strip()]
        if len(entries) >= hops:
            address = _valid_address(entries[-hops])
            if address:
                return address
    client = getattr(request, "client", None)
    return _valid_address(getattr(client, "host", "") or "") or "unknown"


def email_hint(email: str | None) -> str:
    return hashlib.sha256((email or "").strip().lower().encode()).hexdigest()[:12]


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
