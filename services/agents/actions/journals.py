"""The journal actions (plan 5.4; AG-17, docs/specs/AG-17.md): ``journal.reverse``, the reversal request a flag in
the daily batch makes.

The Controls agent proposes it when a reviewer flags an item that posted a journal (``services/agents/batches.py``).
It is on the never list (``policy.NEVER_LIST_ACTIONS``), so it is always tier 3: no lane can run it. Only a local
admin may approve it (the role rule of ``POST /api/ledger/journals/{journal_id}/reverse``), and the runner then runs
the existing reversal, ``reverse_in_transaction``, as that admin: a new journal; the original stays. A closed period
refuses it, as it refuses a reversal by hand.

After the reversal the flagged action gets an ``undone`` event, and the lane is paused if it now has two reversals in
30 days (``batches.pause_after_reversals``).
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from services.agents.registry import Action


class ReverseArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    journalId: UUID
    flaggedActionId: UUID
    reason: str = Field(min_length=1, max_length=500)


def run_reverse(db, actor: Mapping, args: Any):
    from services.agents import batches, ledger
    from services.routes.erp import posting
    if actor.get("role") != "local_admin":  # the runner checks the action's roles first; kept for any other caller
        raise HTTPException(403, "Only a local administrator reverses a journal.")
    flagged = db.execute("SELECT id, lane FROM agent_actions WHERE id=%s AND tenant_id=%s",
                         (str(args.flaggedActionId), actor["tenant_id"])).fetchone()
    if not flagged:
        raise HTTPException(409, "The flagged item was not found.")
    reversal = posting.reverse_in_transaction(db, actor, str(args.journalId), reason=args.reason.strip())
    ledger.append_event(db, actor, action_id=flagged["id"], event_type="undone", reason=args.reason.strip()[:2000],
                        detail={"journalId": str(args.journalId), "reversalJournalId": str(reversal)})
    paused = batches.pause_after_reversals(db, actor["tenant_id"], lane=flagged["lane"]) if flagged["lane"] else []
    return {"journalId": str(args.journalId), "reversalJournalId": str(reversal),
            "flaggedActionId": str(args.flaggedActionId), "lanePaused": bool(paused)}


def _journal(args) -> str:
    return str(args.journalId)


ACTIONS = (
    Action(name="journal.reverse", effect_class="ledger", run=run_reverse, args=ReverseArgs,
           roles=frozenset({"local_admin"}), subject_type="journal", subject=_journal,
           description="Reverse a journal an agent posted, which a reviewer flagged in the daily batch. A new journal "
                       "undoes it; the original stays.",
           undo="None: the reversal is itself the correction. Post the entry again by hand if it was right."),
)
