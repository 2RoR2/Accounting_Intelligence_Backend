"""What happens to an error nobody handled (OBS-01, docs/specs/OBS-01.md).

``main.unexpected_error`` calls ``report`` and answers with ``response_body``. ``report`` is the one place an
unhandled error goes: today it writes one log line at ERROR with the trace and the request ID (the log line also
carries the company, user and route, from ``logging_config``). No error tracker is connected yet (decided on
17 December: the choice waits for a staging host), so a tracker is added in ``report`` alone, with the request ID
and without request bodies.

The answer carries a code and the request ID, the same shape as a security refusal (``{"detail": {"code",
"message", "requestId"}}``), so the person who saw it can quote the ID and it can be found in the log. It says
nothing about the cause: no exception text, connection string or database detail reaches the browser.
"""
from __future__ import annotations

import logging
from typing import Any

CODE = "UNEXPECTED_ERROR"
MESSAGE = "Something went wrong on our side and the request was not completed. Quote this reference if you contact support."
STATUS = 503  # unchanged from before OBS-01, so the frontend's handling of a failed request stays the same

log = logging.getLogger("main")  # the logger the handler always used; existing log searches keep working


def report(exc: BaseException, *, request_id: str, route: str) -> None:
    """Record an unhandled error: one log line with its trace and request ID. The single place a tracker joins."""
    log.error("API failure at %s: %s request_id=%s", route, type(exc).__name__, request_id,
              exc_info=(type(exc), exc, exc.__traceback__))


def response_body(request_id: str) -> dict[str, Any]:
    return {"detail": {"code": CODE, "message": MESSAGE, "requestId": request_id}}
