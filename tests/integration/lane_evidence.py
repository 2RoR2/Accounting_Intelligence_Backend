"""Made-up evidence for tests that switch a lane live (FIXES-17A2 item 8). Not a test file.

``proven()`` is for tests about something else: inside it every lane reads as having passed its evidence check. The rule
itself is tested with stored outcomes in ``test_lane_evidence_postgres.py``. Nothing in the application can skip it.
"""
from __future__ import annotations

from contextlib import contextmanager
from unittest import mock
from uuid import uuid4

from services.agents import evidence, ledger
from services.agents.jobs import outcomes


@contextmanager
def proven():
    enough = evidence.Evidence(kind="live", needed=evidence.MIN_DECIDED, checked=evidence.MIN_DECIDED)
    with mock.patch.object(evidence, "read", lambda *_args, **_kwargs: enough):
        yield


def stored(db, agent, lane, agreed=evidence.MIN_DECIDED, wrong=0, kind="live") -> None:
    """Outcomes of a match or bill lane's shadow proposals, as the nightly job records them."""
    bill = lane.startswith("bill.")
    action, subject = (outcomes.BILLS_ACTION, "document") if bill else (outcomes.BANK_ACTION, "bank_transaction")
    for number in range(agreed + wrong):
        row = ledger.append_action(db, agent, action=action, effect_class="status", tier="tier3",
                                   mode="shadow", subject=(subject, str(uuid4())))
        ledger.append_event(db, ledger.system_actor(agent["tenant_id"]), action_id=row["id"], event_type=outcomes.EVENT,
                            detail={"counted": True, "agreed": number < agreed, "evidence": kind,
                                    "wouldBeAutomatic": True, "lanes": {lane: "tier1"}})
