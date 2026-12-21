"""AG-10: the hourly scan that finds bills for the Bills agent's shadow proposals (docs/specs/AG-10.md).

Found by folder (AG-08, ``services/agents/dispatcher.py``): the tick queues this job once an hour for each company with
an active Bills agent user, only while ``AGENTS`` is on. Each run queues one ``bills.shadow`` job per ready bill whose
current revision has no proposal yet (``services/agents/playbooks/bills.py``, ``queue_ready``). It writes only
``agent_jobs`` rows. The playbook holds the logic; this file only gives the dispatcher a clock to call it on.
"""
from __future__ import annotations

from datetime import timedelta

JOB_TYPE = "bills.scan"
AGENT = "bills"
EVERY = timedelta(hours=1)  # the dispatcher's shortest period (AG-08)


def _connect():
    from database.connection import connect
    return connect()


def run(job: dict) -> dict:
    from services.agents.playbooks import bills
    if not bills._enabled():
        return {"queued": 0, "skipped": bills.AGENTS_OFF}
    with _connect() as db:
        return {"queued": bills.queue_ready(db, job["tenant_id"])}
