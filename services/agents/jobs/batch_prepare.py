"""AG-39: prepare completed Kuala Lumpur days on the dispatcher's daily Controls job."""
from __future__ import annotations

from datetime import timedelta

JOB_TYPE = "batch.prepare"
AGENT = "controls"
EVERY = timedelta(days=1)  # UTC periods start at 08:00 in Kuala Lumpur. AG-17 owns the batch dates.


def _connect():
    from database.connection import connect
    return connect()


def run(job: dict) -> dict:
    from services.agents import batches, dispatcher, policy_store

    if not dispatcher.enabled():
        return {"prepared": 0, "skipped": "agents_off"}
    tenant_id = job["tenant_id"]
    with _connect() as db:
        # A stop or a platform hold may have landed since the claim. Hold both locks, shared, through preparation.
        policy_store.share_stops(db, tenant_id)
        stops = policy_store.stops(db, tenant_id)
        if stops["company"] or AGENT in stops["agents"]:
            return {"prepared": 0, "skipped": "stopped"}
        return {"prepared": len(batches.prepare(db, tenant_id))}
