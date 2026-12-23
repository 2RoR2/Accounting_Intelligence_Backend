"""MAIL-02: the email intake actions of plan 5.15 (docs/MAIL_INTAKE.md, docs/specs/MAIL-02.md).

- ``intake.release`` (draft): file a held message's attachments, as an approved upload. The Intake agent proposes it
  when it holds a message; an accountant or local admin of that company approves it, and the runner runs it as that
  person, so the release is logged under their name. Rejecting the proposal files nothing.
- ``intake.reject`` (status): drop a held message's files. A person takes it at once with the rejection
  (``services.intake.filing.reject``); it is logged under their name.
- ``intake.set_mode`` (config): the company's intake mode, ``staff_only`` (the default) or
  ``staff_and_known_suppliers``. Local admin only; a local admin takes it at once (``filing.act``) and each change is an
  action in the agent log. An agent never proposes a config action (the runner refuses it).

An agent never runs any of them: each one refuses an agent actor, whatever a policy says.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from services.agents.config import AGENT_ROLE
from services.agents.registry import Action
from services.agents.runner import RunnerRefusal


class MessageArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messageId: UUID


class ModeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["staff_only", "staff_and_known_suppliers"]


def _filing():
    # Late: filing imports the upload route, which imports main.
    from services.intake import filing

    return filing


def _person(actor: Mapping) -> None:
    if actor.get("role") == AGENT_ROLE:
        raise RunnerRefusal(403, "INTAKE_AGENT_NEVER", "A person decides what happens to a held email.",
                            why="intake_by_agent")


def _call(run, *args):
    filing = _filing()
    try:
        return run(*args)
    except filing.IntakeRefusal as exc:
        raise RunnerRefusal(exc.status, exc.code, exc.message, why=exc.code.lower()) from None


def _release(db, actor: Mapping, args):
    _person(actor)
    return _call(_filing().release, db, actor, args.messageId)


def _plan_release(db, actor: Mapping, args):
    plan, digest = _filing().plan_release(db, str(actor["tenant_id"]), args.messageId)
    if plan["reason"] == "message_too_large" and actor.get("role") != AGENT_ROLE:
        # Refused here, before the action runs, so the proposal stays open and the person can still reject it (MAIL-03).
        raise RunnerRefusal(409, "INTAKE_MESSAGE_TOO_LARGE",
                            "This email is over the size limit and was not read. Reject it, and ask the sender for a "
                            "smaller one.", why="intake_message_too_large")
    return plan, digest


def _reject(db, actor: Mapping, args):
    _person(actor)
    return _call(_filing().reject_held, db, actor, args.messageId)


def _set_mode(db, actor: Mapping, args):
    _person(actor)
    if actor.get("role") != "local_admin":
        raise RunnerRefusal(403, "INTAKE_MODE_LOCAL_ADMIN", "Only a local admin changes the intake mode.",
                            why=f"role:{actor.get('role')}")
    return _call(_filing().set_mode, db, actor, args.mode)


def _message(args):
    return args.messageId


ACTIONS = (
    Action("intake.release", "draft", _release, MessageArgs, frozenset({"local_admin", "accountant"}),
           "File a held email's attachments in the company's inbox, as an upload.",
           subject_type="inbound_message", subject=_message, plan=_plan_release,
           undo="Each filed document is an upload: set it aside or delete it in review."),
    Action("intake.reject", "status", _reject, MessageArgs, frozenset({"local_admin", "accountant"}),
           "Reject a held email: its files are dropped and nothing is filed.",
           subject_type="inbound_message", subject=_message,
           undo="None: ask the sender to send it again."),
    Action("intake.set_mode", "config", _set_mode, ModeArgs, frozenset({"local_admin"}),
           "Set who may send documents by email: staff only, or staff and known suppliers.",
           undo="Set the mode back."),
)
