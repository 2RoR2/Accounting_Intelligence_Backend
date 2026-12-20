"""AG-06: what the document actions declare (no database). Their behaviour is in
tests/integration/test_document_actions_postgres.py."""
from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from services.agents.actions import documents
from services.agents.registry import discover
from services.agents.runner import RunnerRefusal

EXPECTED = {  # name -> (effect class, roles: the matching route's rule, has a plan)
    "document.submit_for_review": ("status", {"accountant"}, False),
    "document.approve_under_policy": ("status", {"local_admin"}, False),
    "document.post_bill": ("ledger", {"local_admin"}, True),
    "document.approve_and_post": ("ledger", {"local_admin"}, True),
}


def test_the_four_actions_are_discovered_with_their_class_roles_plan_and_undo():
    found = {name: action for name, action in discover().actions.items() if name.startswith("document.")}
    assert set(found) == set(EXPECTED)
    for name, (effect, roles, planned) in EXPECTED.items():
        action = found[name]
        assert (action.effect_class, set(action.roles), action.plan is not None) == (effect, roles, planned)
        assert action.undo and action.subject_type == "document"


def test_arguments_are_strict():
    document = uuid.uuid4()
    assert documents.ReviewArgs(documentId=document, expectedContentRevision=1).documentId == document
    for bad in ({"documentId": "not-a-uuid", "expectedContentRevision": 1},
                {"documentId": str(document), "expectedContentRevision": 0},
                {"documentId": str(document), "expectedContentRevision": 1, "tenantId": str(uuid.uuid4())}):
        with pytest.raises(ValidationError):
            documents.ReviewArgs.model_validate(bad)
    with pytest.raises(ValidationError):
        documents.PostBillArgs.model_validate({"documentId": str(document), "journalDate": "2026-08-01"})


def test_approve_and_post_refuses_an_agent_before_it_reads_anything():
    agent = {"id": uuid.uuid4(), "tenant_id": uuid.uuid4(), "role": "agent"}
    args = documents.ApproveAndPostArgs(documentId=uuid.uuid4(), expectedContentRevision=1)
    for call in (documents.plan_approve_and_post, documents.run_approve_and_post):
        with pytest.raises(RunnerRefusal) as refused:
            call(None, agent, args)  # no database: the refusal comes first
        assert refused.value.code == "AGENT_ACTION_NEVER_AN_AGENT" and refused.value.status == 403
    accountant = {**agent, "role": "accountant"}
    with pytest.raises(RunnerRefusal) as refused:
        documents.run_approve_and_post(None, accountant, args)
    assert refused.value.code == "AGENT_ACTION_ROLE"
