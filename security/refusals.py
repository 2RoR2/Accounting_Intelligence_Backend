"""One shape for every security refusal: a reason code and a request ID (plan 4.10).

A refusal answers ``{"detail": {"code": ..., "message": ..., "requestId": ...}}`` with the same ID in the
``X-Request-ID`` header and on the server's log line, beside the code. The message is plain words and never
holds a secret, a database detail or a hint about which accounts exist. The log line may carry an internal
reason (``why``) that the client never sees, so a refusal can be explained from the log by its ID.

SEC-04 adds a middleware that gives every request an ID on ``request.state.request_id``. Until it is merged,
the helper makes the ID itself and keeps it there, so one request keeps one ID however many times it is read.
"""
from __future__ import annotations

import logging
import uuid

from fastapi import HTTPException

log = logging.getLogger("security.refusals")

REQUEST_ID_HEADER = "X-Request-ID"


def request_id(request=None) -> str:
    """The ID of this request: the middleware's when present, otherwise a new one kept on the request."""
    state = getattr(request, "state", None)
    existing = getattr(state, "request_id", None) if state is not None else None
    if existing:
        return str(existing)
    value = uuid.uuid4().hex
    if state is not None:
        try:
            state.request_id = value
        except AttributeError:
            pass
    return value


def refuse(request, status: int, code: str, message: str, *, why: str | None = None,
           retry_after: int | None = None) -> HTTPException:
    """Log the refusal and return the exception to raise: ``raise refuse(request, 401, "CODE", "Words.")``."""
    rid = request_id(request)
    url = getattr(request, "url", None)
    log.warning("security_refusal code=%s status=%s request_id=%s method=%s path=%s why=%s",
                code, status, rid, getattr(request, "method", "-"), getattr(url, "path", "-"), why or "-")
    headers = {REQUEST_ID_HEADER: rid}
    if retry_after:
        headers["Retry-After"] = str(int(retry_after))
    return HTTPException(status, {"code": code, "message": message, "requestId": rid}, headers=headers)
