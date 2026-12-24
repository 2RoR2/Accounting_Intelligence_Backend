"""Is this API behind a public address, and are its settings good enough for that? (OPS-05)

The staging stack (deploy/compose.yaml) runs with ``APP_ENV=test``, because production demands object storage and an
encrypted database connection that one machine does not have. ``test`` also allows localhost origins and sends no HSTS,
which is right on a laptop and wrong on the internet. So the stack tells the API where its proxy listens:

    PUBLIC_SITE   the proxy's host name (ACCORDAI_SITE_ADDRESS); localhost on a laptop
    PUBLIC_BIND   the address the proxy listens on (ACCORDAI_BIND); 127.0.0.1 on a laptop

Either one that reaches beyond this machine makes the site public. main.py then applies the browser rules of production,
and refuses to start with weak settings. Neither is set on Render, where production rules apply anyway.
"""
from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from urllib.parse import urlsplit

HOST_NAME = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?")
MIN_SECRET = 32
MIN_DATABASE_PASSWORD = 16


def _value(env: Mapping[str, str], name: str) -> str:
    return (env.get(name) or "").strip()


def _is_local(host: str) -> bool:
    """This machine or a private network. An empty name counts as local, so a missing host is never accepted."""
    host = host.strip().lower().strip("[]").rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return False


def _is_this_machine(host: str) -> bool:
    host = host.strip().lower().strip("[]")
    if host in {"", "localhost"} or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_public(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return not (_is_this_machine(_value(env, "PUBLIC_SITE")) and _is_this_machine(_value(env, "PUBLIC_BIND")))


def _origin_problem(name: str, origin: str) -> str | None:
    try:
        url = urlsplit(origin)
        host, _port = url.hostname or "", url.port
    except ValueError:
        return f"{name} holds something that is not an address"
    if url.scheme != "https" or url.username or url.path not in ("", "/") or url.query or url.fragment or "*" in origin:
        return f"{name} must hold https:// addresses with no path"
    if _is_local(host):
        return f"{name} must not name this machine or a private network"
    return None


def setting_problems(environ: Mapping[str, str] | None = None) -> list[str]:
    """What stops a public start. Names only, never values, so the message is safe in a log. Empty when not public."""
    env = os.environ if environ is None else environ
    if not is_public(env):
        return []
    problems = []
    if not HOST_NAME.fullmatch(_value(env, "PUBLIC_SITE").lower()) or _is_local(_value(env, "PUBLIC_SITE")):
        # http://name or :80 would make Caddy serve without HTTPS.
        problems.append("ACCORDAI_SITE_ADDRESS must be a public host name alone, with no http://, port or IP address")
    if _value(env, "APP_ENV").lower() == "development":
        problems.append("APP_ENV must not be development")
    if _value(env, "COOKIE_SECURE").lower() != "true":
        problems.append("COOKIE_SECURE must be true")

    origins = [part.strip() for part in _value(env, "FRONTEND_ORIGINS").split(",") if part.strip()]
    if not origins:
        problems.append("FRONTEND_ORIGINS must name the website's address")
    found = [_origin_problem("FRONTEND_ORIGINS", origin) for origin in origins]
    if link := _value(env, "FRONTEND_ORIGIN"):
        found.append(_origin_problem("FRONTEND_ORIGIN", link))
    problems += sorted({problem for problem in found if problem})

    secrets = {name: _value(env, name) for name in ("AUTH_SECRET", "TOTP_ENCRYPTION_KEY", "PGPASSWORD")}
    for name, value in secrets.items():
        least = MIN_DATABASE_PASSWORD if name == "PGPASSWORD" else MIN_SECRET
        if len(value) < least:
            problems.append(f"{name} must have at least {least} characters")
    if len(set(secrets.values())) < len(secrets):
        problems.append("AUTH_SECRET, TOTP_ENCRYPTION_KEY and PGPASSWORD must all be different")
    return problems
