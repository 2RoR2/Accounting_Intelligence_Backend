"""Senior review endpoints (services/anomalies). Contract: docs/api/senior-review.md.

    GET  /api/review/anomalies?period=2026-11          findings for a period (default: the current one)
    POST /api/review/anomalies/{id}/decision           {"decision": "looks_fine"|"needs_follow_up", "note"?, "period"?}

Behind AI_ASSIST (default off): with it off both answer 404 AI_ASSIST_OFF, as the other AI features do. The GET runs in
a READ ONLY transaction. The POST writes one audit_logs row and nothing else. Local admins and accountants only.
"""
from __future__ import annotations

from typing import Literal

from fastapi import Depends, Query
from pydantic import BaseModel, Field

from main import *
from services.anomalies import review
from services.routes.insights.routes import _read_only, _user, require_ai_assist


class DecisionInput(BaseModel):
    decision: Literal['looks_fine', 'needs_follow_up']
    note: str | None = Field(default=None, max_length=500)
    period: str | None = Field(default=None, max_length=7)


def _raise(error: review.ReviewError):
    raise HTTPException(error.status, str(error)) from None


def get_anomalies(request: Request, period: str | None = Query(None, max_length=7)):
    user = _user(request)
    with connect() as db:
        _read_only(db)
        try:
            return review.findings(db, user, period or None)
        except review.ReviewError as error:
            _raise(error)


def decide_anomaly(finding_id: str, data: DecisionInput, request: Request):
    user = _user(request)
    with connect() as db:
        try:
            return review.decide(db, user, finding_id, data.decision, data.note, data.period or None)
        except review.ReviewError as error:
            _raise(error)


def register(router, handlers):
    flag = [Depends(require_ai_assist)]
    router.add_api_route('/api/review/anomalies', get_anomalies, methods=['GET'], dependencies=flag)
    router.add_api_route('/api/review/anomalies/{finding_id}/decision', decide_anomaly, methods=['POST'],
                         dependencies=flag)
