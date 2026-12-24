"""FIXES-17A2 item 6: rejecting a held message and approving its release take their locks in one order.

``filing.reject`` took the message's row and then the proposal's locks; an approval takes them the other way round, so
the two could deadlock. Two connections, a disposable loopback PostgreSQL (TEST_DATABASE_URL)."""
# ruff: noqa: F811  (the fixture is imported, and tests take it as a parameter of the same name)
import pytest

from services.agents import runner
from services.intake import filing
from tests.integration.test_bank_agent_races_postgres import _meet
from tests.integration.test_mail_intake_postgres import held, one, world  # noqa: F401  (a pytest fixture)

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
