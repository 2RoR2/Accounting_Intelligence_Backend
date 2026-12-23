"""``close.complete_step`` (AG-34, docs/specs/AG-34.md): mark a coded close step done, with its evidence pack.

A status change: it touches the board only. ``board.complete`` reads the check and the pack again under the period's
lock and refuses a step a person signs, a step a person reopened, a failing check, a missing or outdated pack, a period
that is closed or has not ended. There is no action for signing a person's step or for closing a period.
"""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from services.agents.registry import Action
from services.close import board


class CompleteStepArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stepId: UUID
    expectedRevision: int = Field(ge=0)


def _run(db, actor, args):
    return board.complete(db, actor, args.stepId, args.expectedRevision)


def _step_id(args):
    return args.stepId


ACTIONS = (
    Action(name=board.ACTION, effect_class="status", run=_run, args=CompleteStepArgs,
           roles=frozenset({"local_admin", "accountant"}),
           description="Mark a close step done: its check passes and a current evidence pack proves it.",
           subject_type=board.SUBJECT, subject=_step_id,
           undo="Reopen the step on the close board, with a reason."),
)
