"""Log lines as JSON, with the request they belong to, and with secrets masked (OBS-01, docs/specs/OBS-01.md).

``configure(current_scope)`` is called once by ``main.py`` at start-up. ``current_scope`` returns the ASGI scope of
the request being served (or None), which RequestGuard (SEC-04) keeps in a context variable. From it every log
record gets:

- ``request_id``: the ID RequestGuard gave the request, ``-`` outside a request;
- ``company`` and ``user``: what ``bind_identity`` recorded once the session was read (``-`` when nobody has
  signed in, or before that point);
- ``route``: the method and the route's template (``GET /api/documents/{document_id}``), never the query string.

When the process has no log handler yet (uvicorn configures only its own loggers), one handler is put on the root
logger that writes one JSON object per line to standard error, and uvicorn's own loggers are sent to it, so that
access lines are JSON too. ``LOG_LEVEL`` (``DEBUG``, ``INFO``, ``WARNING``, ``ERROR``, ``CRITICAL``) sets the level;
any other value falls back to ``INFO`` with a warning. Under pytest, which installs its own handlers first, only the
record fields are added and the handlers are left alone, as before.

``MaskingFilter`` sits on that handler. It rewrites the message and the trace of each record before it is written:
labelled secrets (``password=``, ``"token": "…"``, ``code=123456``, ``Authorization: Bearer …``), credentials in a
database URL, signed tokens (JWTs) and provider keys are replaced by ``[masked]``; labelled document text
(``raw_text=``, ``ocr_text=``…) by ``[document text]``; and a message longer than ``MAX_MESSAGE`` is cut, because a
long message is most likely document text.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from collections.abc import Callable, Mapping, MutableMapping
from datetime import UTC, datetime
from typing import Any

NONE = "-"
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
DEFAULT_LEVEL = "INFO"
MAX_MESSAGE = 2000          # characters of a message; a longer one is cut (document text is the usual reason)
MAX_TRACE = 12000           # characters of a trace
MASK = "[masked]"
DOCUMENT_TEXT = "[document text]"
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")
IDENTITY_KEY = "log_identity"  # where bind_identity keeps the company and user in the request's state

# A label that marks a secret: passwords, tokens, keys, codes, cookies. Matched as a whole word or a word part
# joined by _ or - (access_token, api-key, mfa_code), case ignored.
_SECRET_LABEL = (r"(?:[A-Za-z0-9]+[_-])*(?:password|passwd|pwd|passphrase|secret|token|api[_-]?key|apikey|key|"
                 r"authorization|cookie|session[_-]?id|code|otp|totp|pin|dsn|credentials?|signature)")
# Labels that look like a secret's but name something that is not one; their values are kept.
NOT_SECRET = frozenset({"field_key", "agent_key", "action_key", "lane_key", "period_code", "tenant_code", "tax_code",
                        "default_tax_code", "record_code", "account_code", "contact_code", "currency_code",
                        "status_code", "error_code", "reason_code"})
# A reason code (ORIGIN_NOT_ALLOWED, FS-BANK-CHANGE, SR-003) is kept after ``code=``; digits or a mixed-case token
# (a one-time code, a recovery code, an OAuth code) are masked.
REASON_CODE = re.compile(r"^[A-Z]{2,}(?:[_-][A-Z0-9]+)*$")
_TEXT_LABEL = r"(?:[A-Za-z0-9]+[_-])*(?:raw[_-]?text|ocr[_-]?text|document[_-]?text|page[_-]?text|full[_-]?text|markdown)"

_PATTERNS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    # Authorization: Bearer <token>, Basic <token>
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), lambda m: f"{m[1]} {MASK}"),
    # postgresql://user:password@host
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^\s:/@]+):[^\s@/]+@"), lambda m: f"{m[1]}:{MASK}@"),
    # JSON or dict style: "password": "value" / 'code': 123456
    (re.compile(r"""(?i)(["']""" + _SECRET_LABEL + r"""["']\s*:\s*)(?:"[^"]*"|'[^']*'|[^\s,}\]]+)"""),
     lambda m: f"{m[1]}\"{MASK}\""),
    (re.compile(r"""(?i)(["']""" + _TEXT_LABEL + r"""["']\s*:\s*)(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')"""),
     lambda m: f"{m[1]}\"{DOCUMENT_TEXT}\""),
    # key=value or key: value in text, query strings and headers
    (re.compile(r"(?i)(?<![A-Za-z0-9])(" + _SECRET_LABEL + r")(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s&,;)}\]]+)"),
     lambda m: _labelled(m[1], m[2], m[3])),
    (re.compile(r"(?i)(?<![A-Za-z0-9])(" + _TEXT_LABEL + r")(\s*[=:]\s*)(?:\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|.*)"),
     lambda m: f"{m[1]}{m[2]}{DOCUMENT_TEXT}"),
    # a signed token (JWT) anywhere
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"), lambda _m: MASK),
    # provider keys with a known prefix: Groq, OpenAI-style, Anthropic, GitHub, Slack, AWS access keys, Google keys
    (re.compile(r"\b(?:gsk_|sk-(?:ant-)?|ghp_|gho_|github_pat_|xox[abp]-)[A-Za-z0-9_-]{12,}"), lambda _m: MASK),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), lambda _m: MASK),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{30,}"), lambda _m: MASK),
)


def _labelled(label: str, separator: str, value: str) -> str:
    name = label.lower().replace("-", "_")
    if name in NOT_SECRET or (name.endswith("code") and REASON_CODE.match(value.strip("\"'"))):
        return f"{label}{separator}{value}"
    return f"{label}{separator}{MASK}"


def mask(text: str, limit: int | None = MAX_MESSAGE) -> str:
    """``text`` with labelled secrets, credentials, tokens, keys and labelled document text replaced, then cut to
    ``limit`` characters (None: not cut)."""
    for pattern, replace in _PATTERNS:
        text = pattern.sub(replace, text)
    if limit is not None and len(text) > limit:
        text = f"{text[:limit]} [cut: {len(text) - limit} more characters]"
    return text


class MaskingFilter(logging.Filter):
    """Masks each record's message and trace in place, before any handler after it formats the record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a broken format string must not lose the line
            message = f"{record.msg!r} {record.args!r}"
        record.msg, record.args = mask(message), None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = mask(record.exc_text, MAX_TRACE)
        record.exc_info = None  # the masked text above is what is written
        if record.stack_info:
            record.stack_info = mask(record.stack_info, MAX_TRACE)
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line: time, level, logger, message, requestId, company, user, route, and trace."""

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "requestId": getattr(record, "request_id", NONE),
            "company": getattr(record, "company", NONE),
            "user": getattr(record, "user", NONE),
            "route": getattr(record, "route", NONE),
        }
        trace = record.exc_text or (self.formatException(record.exc_info) if record.exc_info else None)
        if trace:
            line["trace"] = trace
        if record.stack_info:
            line["stack"] = record.stack_info
        return json.dumps(line, ensure_ascii=False, default=str)


def level(environ: Mapping[str, str] | None = None) -> tuple[str, bool]:
    """The level ``LOG_LEVEL`` names, and whether it was understood (``INFO`` when unset or not a level name)."""
    value = (os.environ if environ is None else environ).get("LOG_LEVEL", "").strip().upper()
    if not value:
        return DEFAULT_LEVEL, True
    if value == "WARN":
        return "WARNING", True
    return (value, True) if value in LEVELS else (DEFAULT_LEVEL, False)


def bind_identity(state: Any, user: Mapping[str, Any] | None) -> None:
    """Record the signed-in user and their company on the request's state, for the log lines that follow.

    ``state`` is ``request.state`` (or the scope's state dict). Called when the session is read, and again when a
    support session binds a Super Admin to a company, so the company is the one the request acts for."""
    if user is None or state is None:
        return
    identity = {"user": str(user.get("id") or NONE), "company": str(user.get("tenant_id") or NONE)}
    if isinstance(state, MutableMapping):
        state[IDENTITY_KEY] = identity
    else:
        setattr(state, IDENTITY_KEY, identity)


def _route(scope: Mapping[str, Any]) -> str:
    method = scope.get("method") or ""
    route = scope.get("route")
    path = getattr(route, "path", None) or scope.get("path") or ""
    return f"{method} {path}".strip() or NONE


def request_fields(scope: Mapping[str, Any] | None) -> dict[str, str]:
    """The request ID, company, user and route of a request's scope (``-`` for each one not known)."""
    if not scope:
        return {"request_id": NONE, "company": NONE, "user": NONE, "route": NONE}
    state = scope.get("state") or {}
    identity = state.get(IDENTITY_KEY) or {}
    return {"request_id": str(state.get("request_id") or NONE), "company": identity.get("company", NONE),
            "user": identity.get("user", NONE), "route": _route(scope)}


_installed: dict[str, Any] = {}


def configure(current_scope: Callable[[], Mapping[str, Any] | None], environ: Mapping[str, str] | None = None,
              stream: Any = None) -> logging.Handler | None:
    """Add the request fields to every log record; when the process has no handler yet, write JSON lines.

    Returns the handler it installed, or None when handlers were already in place (tests). Safe to call again:
    the record factory is wrapped once, and the handler is added once."""
    if "factory" not in _installed:
        make_record = logging.getLogRecordFactory()

        def record_with_request(*args: Any, **kwargs: Any) -> logging.LogRecord:
            record = make_record(*args, **kwargs)
            # The first getter that knows a request wins: main may be imported twice (as some tests do), each copy
            # with its own context variable.
            scope = next((found for getter in _installed["scopes"] if (found := getter()) is not None), None)
            for name, value in request_fields(scope).items():
                if value != NONE or not hasattr(record, name):  # never overwrite a known value with "-"
                    setattr(record, name, value)
            return record

        logging.setLogRecordFactory(record_with_request)
        _installed["factory"], _installed["scopes"] = record_with_request, []
    if current_scope not in _installed["scopes"]:
        _installed["scopes"].append(current_scope)
    name, understood = level(environ)
    root = logging.getLogger()
    if root.handlers:
        return None
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.addFilter(MaskingFilter())
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(name)
    for logger_name in UVICORN_LOGGERS:  # uvicorn's own text handlers give way to the JSON one
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    if not understood:
        logging.getLogger(__name__).warning("LOG_LEVEL is not one of %s; using %s", ", ".join(LEVELS), DEFAULT_LEVEL)
    return handler
