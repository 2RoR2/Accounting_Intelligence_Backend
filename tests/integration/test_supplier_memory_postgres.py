"""AG-18: supplier memory learns from people only (docs/specs/AG-18.md).

The approvals run through the app's own code: the agent actions of AG-06 for an agent, the routes for a person.
Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL). Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
from types import SimpleNamespace
from uuid import uuid4

import pytest

from security.supplier_memory import learn_from_approval
from services.agents import lanes as lane_registry
from services.agents import policy, policy_store, runner
from services.agents.actions import documents as actions
from services.agents.jobs import outcomes
from tests.integration.lane_evidence import proven
from tests.integration.test_agent_outcomes_postgres import _levels, _propose_bill, _run
from tests.integration.test_document_actions_postgres import (  # noqa: F401  (pytest fixtures)
    agent,
    approved,
    company,
    database,
    ok,
    submitted,
)

pytestmark = pytest.mark.runtime_defaults


def _memory(books):
    with books[0]() as db:
        return [dict(row) for row in db.execute("""SELECT normalized_name,vendor_id,approved_count,source_document_id,
            last_approved_by,last_approved_at FROM ai_supplier_memory WHERE tenant_id=%s""", (books[1],))]


def _person_saves(books, n):
    """A person approves the bill in review and a person saves it to records."""
    document, _ = approved(books, n=n)
    ok(books[4]("POST", f"/api/records/from-document/{document}"), 201)
    return document


def _world(books, monkeypatch):
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(outcomes, "_connect", books[0])
    return SimpleNamespace(connect=books[0], tenant=books[1],
                           agents={key: agent(books, key) for key in ("bills", "controls")})


def _posting_lane(books, monkeypatch):
    """A tier 2 lane for posting bills, live and owned by the local admin. It exists only in this test: an agent posts
    only inside such a lane (AG-42), and no shipped lane is switched on."""
    lane = lane_registry.Lane("bill.memory_test", "document.post_bill", "tier2", description="AG-18 test lane")
    monkeypatch.setattr(lane_registry, "_registry", lane_registry.build([lane], {"document.post_bill": "ledger"}))
    with books[0]() as db, proven():
        figures = policy.lane_figures(lane, policy_store.snapshot(db, books[1])["settings"])
        policy_store.set_lane(db, books[2]["admin"], books[1], lane.name, "live", confirm=figures)


def _agent_posts(world, document):
    with world.connect() as db:
        row = runner.propose(db, world.agents["bills"], "document.post_bill", {"documentId": document})
    with world.connect() as db:
        outcome = runner.execute_as_agent(db, world.agents["bills"], row["id"])
    assert outcome.status == "executed", outcome


def test_ten_agent_approved_bills_leave_memory_and_the_level_unchanged(company, monkeypatch):
    world = _world(company, monkeypatch)
    _posting_lane(company, monkeypatch)
    _person_saves(company, 1)  # memory already holds the supplier, so a count could move
    with world.connect() as db:
        vendor = str(db.execute("SELECT vendor_id FROM ai_supplier_memory WHERE tenant_id=%s",
                                (world.tenant,)).fetchone()["vendor_id"])
    _run(world)
    before, levels_before = _memory(company), _levels(world)

    for n in range(2, 12):
        document, revision = submitted(company, n=n)
        _propose_bill(world, document, vendor=vendor)
        with world.connect() as db:
            actions.run_approve(db, world.agents["controls"],
                                actions.ReviewArgs(documentId=document, expectedContentRevision=revision))
        _agent_posts(world, document)

    _run(world)
    with world.connect() as db:
        posted = db.execute("""SELECT count(*) AS n FROM journal_headers j JOIN users u ON u.id=j.posted_by
            WHERE j.tenant_id=%s AND u.role='agent'""", (world.tenant,)).fetchone()["n"]
    assert posted == 10
    assert _memory(company) == before
    assert _levels(world) == levels_before


def test_a_persons_approval_still_teaches(company):
    _person_saves(company, 1)
    first = _memory(company)
    assert [row["approved_count"] for row in first] == [1]
    assert first[0]["last_approved_by"] == company[2]["admin"]["id"]
    _person_saves(company, 2)
    assert [row["approved_count"] for row in _memory(company)] == [2]


def test_an_agents_approval_a_person_saves_teaches_nothing(company, monkeypatch):
    world = _world(company, monkeypatch)
    document, revision = submitted(company)
    with world.connect() as db:
        actions.run_approve(db, world.agents["controls"],
                            actions.ReviewArgs(documentId=document, expectedContentRevision=revision))
    ok(company[4]("POST", f"/api/records/from-document/{document}"), 201)
    assert _memory(company) == []


def test_an_approver_who_is_not_known_to_be_a_person_teaches_nothing(company, monkeypatch):
    world = _world(company, monkeypatch)
    with world.connect() as db:
        vendor = db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,'Synthetic Sdn Bhd') RETURNING id",
                            (world.tenant,)).fetchone()["id"]
        outsider = db.execute("SELECT id FROM users WHERE tenant_id IS DISTINCT FROM %s LIMIT 1",
                              (world.tenant,)).fetchone()
        unknown = [world.agents["bills"]["id"], uuid4()] + ([outsider["id"]] if outsider else [])
        for approver in unknown:
            assert learn_from_approval(db, tenant_id=world.tenant, observed_name="Synthetic Sdn Bhd",
                                       vendor_id=vendor, document_id=None, approved_by=approver) is None
    assert _memory(company) == []
