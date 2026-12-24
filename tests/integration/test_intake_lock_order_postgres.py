"""FIXES-17A2 item 6: rejecting a held message and approving its release take their locks in one order.

``filing.reject`` took the message's row and then the proposal's locks; an approval takes them the other way round, so
the two could deadlock. FIXES-18C item 3: so could receiving a message that is held (the company's mail lock, then the
agent log) and approving a release (the agent log, then the company's mail lock).
Two connections, a disposable loopback PostgreSQL (TEST_DATABASE_URL)."""
# ruff: noqa: F811  (the fixture is imported, and tests take it as a parameter of the same name)
import pytest

from services.agents import ledger, runner
from services.intake import filing
from services.intake.message import parse
from tests.integration.test_bank_agent_races_postgres import _meet
from tests.integration.test_mail_intake_postgres import (  # noqa: F401  (world is a pytest fixture)
    WHEN,
    documents_of,
    eml,
    held,
    one,
    world,
)

pytestmark = pytest.mark.runtime_defaults


def test_a_rejection_that_meets_an_approval_does_not_deadlock(world):
    received = held(world)
    people = world["a"]["people"]
    approved, rejected = _meet(
        world["connect"],
        lambda db: runner.decide(db, people["accountant"], received.proposal_id, "approved").status,
        lambda db: filing.reject(db, people["admin"], received.message_id, "not ours"),
        "SELECT id FROM inbound_messages")  # the approval holds the action and the log, and goes on to the message
    assert approved == {"result": "executed"}, approved
    refused = rejected.get("error")
    assert isinstance(refused, filing.IntakeRefusal) and refused.code == "INTAKE_MESSAGE_DECIDED", rejected
    message = one(world, "SELECT decision FROM inbound_messages WHERE id=%s", received.message_id)
    assert message["decision"] == "released"


def test_an_approval_that_meets_a_rejection_does_not_deadlock(world):
    received = held(world)
    people = world["a"]["people"]
    rejected, approved = _meet(
        world["connect"],
        lambda db: filing.reject(db, people["admin"], received.message_id, "not ours")["rejected"],
        lambda db: runner.decide(db, people["accountant"], received.proposal_id, "approved").status,
        "UPDATE inbound_attachments")
    assert rejected == {"result": True}, rejected
    assert isinstance(approved.get("error"), runner.RunnerRefusal), approved
    assert approved["error"].code == "AGENT_ACTION_ALREADY_DECIDED"
    message = one(world, "SELECT decision FROM inbound_messages WHERE id=%s", received.message_id)
    assert message["decision"] == "rejected"


def test_a_second_rejection_is_told_the_message_is_decided(world):
    received = held(world)
    admin = world["a"]["people"]["admin"]
    with world["connect"]() as db:
        filing.reject(db, admin, received.message_id)
        with pytest.raises(filing.IntakeRefusal) as refused:
            filing.reject(db, admin, received.message_id)
    assert (refused.value.status, refused.value.code) == (409, "INTAKE_MESSAGE_DECIDED")


# ------------------------------------------------------------------------------------------------ receiving (FIXES-18C)

def _receive(raw):
    return lambda db: filing.receive(db, parse(raw, sender_checks="pass", received_at=WHEN))


def _approve(world, received):
    return lambda db: runner.decide(db, world["a"]["people"]["accountant"], received.proposal_id, "approved").status


def _both_worked(world, arrived, approved, received):
    assert approved == {"result": "executed"}, approved
    new = arrived.get("result")
    assert new is not None and new.decision.outcome == "held" and new.proposal_id, arrived
    assert one(world, "SELECT decision FROM inbound_messages WHERE id=%s", received.message_id)["decision"] == "released"
    message = one(world, "SELECT outcome, decision, proposal_id::text FROM inbound_messages WHERE id=%s", new.message_id)
    assert message == {"outcome": "held", "decision": None, "proposal_id": new.proposal_id}


def test_a_held_message_that_arrives_during_an_approval_does_not_deadlock(world):
    received = held(world)
    approved, arrived = _meet(world["connect"], _approve(world, received),
                              _receive(eml("someone@elsewhere.test", world["a"]["to"])),
                              "SELECT id FROM inbound_messages")  # the approval holds the log, and goes on to the mail lock
    _both_worked(world, arrived, approved, received)


def test_an_approval_during_the_arrival_of_a_held_message_does_not_deadlock(world):
    received = held(world)
    arrived, approved = _meet(world["connect"], _receive(eml("someone@elsewhere.test", world["a"]["to"])),
                              _approve(world, received), "INSERT INTO inbound_messages")
    _both_worked(world, arrived, approved, received)


def test_a_trusted_message_is_filed_while_an_agent_holds_the_log(world):
    """Only a held message is written to the agent log, so filing a trusted one waits for no agent."""
    raw = eml(world["a"]["people"]["accountant"]["email"], world["a"]["to"])
    with world["connect"]() as agent, world["connect"]() as db:
        ledger.lock(agent, world["a"]["id"])
        db.execute("SET LOCAL lock_timeout = '3s'")
        received = _receive(raw)(db)
        db.commit()
    assert received.decision.outcome == "filed" and len(documents_of(world, received.message_id)) == 1
