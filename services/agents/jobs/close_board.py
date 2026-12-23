"""AG-34: the Close agent keeps the close board up to date (docs/specs/AG-34.md).

The daily run covers every open accounting period of the company, one transaction each. The same job type is queued for
one step when the step before it turns done (``board.enqueue_next``); that run lets the agent tick only the step it
names. It never signs a person's step, closes a period or writes to the ledger, and calls no model.
"""
from __future__ import annotations

from datetime import timedelta

from services.close import board

JOB_TYPE = board.JOB_TYPE
AGENT = board.AGENT
EVERY = timedelta(days=1)  # UTC periods start at 08:00 in Kuala Lumpur


def _connect():
    from database.connection import connect
    return connect()


def run(job: dict) -> dict:
    from services.agents import dispatcher, policy_store

    if not dispatcher.enabled():
        return {"boards": [], "skipped": "agents_off"}
    tenant_id, payload = job["tenant_id"], job.get("payload") or {}
    if payload.get("periodId"):
        periods = [payload["periodId"]]
    else:
        with _connect() as db:
            periods = [period.id for period in board.open_periods(db, tenant_id)]
    boards: list[dict] = []
    for period_id in periods:
        with _connect() as db:
            # A stop or a platform hold may have landed since the claim, or since the last period.
            policy_store.share_stops(db, tenant_id)
            stops = policy_store.stops(db, tenant_id)
            if stops["company"] or AGENT in stops["agents"]:
                return {"boards": boards, "skipped": "stopped"}
            boards.append(board.refresh(db, tenant_id, period_id, only=payload.get("stepKey")))
    return {"boards": boards}
