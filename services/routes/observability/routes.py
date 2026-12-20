"""The readiness route, for an uptime check (OBS-01, docs/specs/OBS-01.md).

GET /api/ready   is the API up and can it reach its database   (anyone; no sign-in, nothing about the company)

``/api/health`` stays a liveness check that never touches the database (OPS-01): Render calls it every few seconds.
``/api/ready`` does check the database, but only when doing so cannot keep a suspended Neon compute awake. Neon
suspends a compute after 5 minutes without queries, and any query, a ``SELECT 1`` included, restarts that clock. So
the route queries only:

- when a signed-in request succeeded in the last ``AWAKE_SECONDS`` (OPS-01's rule for real use, recorded by
  ``main._nudge_queue_after`` through ``database_in_use``): the database is awake anyway, and the check moves its
  suspension by at most that long; or
- when the last check failed, until one succeeds, so an outage stays visible after the users have gone.

Otherwise it answers from the last check without a query (``"database": "idle"``). Checks are at most one every
``RECHECK_SECONDS``, however often the route is called, and the route's own query never counts as real use, so
an uptime check alone never wakes or keeps awake the database.

200 ``{"status": "ready", "database": "ok" | "idle", "checkedSecondsAgo": n | null}``;
503 ``{"status": "not_ready", "database": "unreachable", "code": "DATABASE_UNREACHABLE", "requestId": …}``.
No error text is returned; the failure is logged with the request ID.
"""
from __future__ import annotations

import logging
import threading
import time

from fastapi.responses import JSONResponse
from starlette.requests import Request

from database import connection

AWAKE_SECONDS = 60
RECHECK_SECONDS = 30
CODE = "DATABASE_UNREACHABLE"

log = logging.getLogger(__name__)
_lock = threading.Lock()
_state: dict[str, float | bool | None] = {"used": None, "checked": None, "ok": None}


def database_in_use(now: float | None = None) -> None:
    """A signed-in request has just used the database (called by main after OPS-01's real-use rule)."""
    _state["used"] = time.monotonic() if now is None else now


def reset() -> None:
    """Forget every check and use (tests)."""
    _state.update(used=None, checked=None, ok=None)


def _check_database() -> bool:
    try:
        with connection.connect() as db:
            db.execute("SELECT 1").fetchone()
        return True
    except Exception as error:  # noqa: BLE001 - any failure means not ready; the cause goes to the log only
        log.warning("Readiness: the database could not be reached (%s)", type(error).__name__)
        return False


def should_check(now: float) -> bool:
    """Whether a readiness call at ``now`` may query the database (see the module text)."""
    used, checked, ok = _state["used"], _state["checked"], _state["ok"]
    if checked is not None and now - float(checked) < RECHECK_SECONDS:
        return False
    awake = used is not None and now - float(used) <= AWAKE_SECONDS
    return awake or ok is False


def readiness(request: Request):
    now = time.monotonic()
    with _lock:
        if should_check(now):
            _state["ok"], _state["checked"] = _check_database(), now
        ok, checked = _state["ok"], _state["checked"]
    ago = None if checked is None else round(now - float(checked))
    if ok is False:
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse({"status": "not_ready", "database": "unreachable", "code": CODE, "requestId": request_id},
                            status_code=503)
    fresh = checked is not None and now - float(checked) <= AWAKE_SECONDS
    return {"status": "ready", "database": "ok" if fresh else "idle", "checkedSecondsAgo": ago}


def register(router) -> None:
    router.add_api_route("/api/ready", readiness, methods=["GET"])
