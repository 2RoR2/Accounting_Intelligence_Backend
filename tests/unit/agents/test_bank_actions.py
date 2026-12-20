"""AG-07: how the three bank actions are registered (no database).

The runs, plans and journals are tested against PostgreSQL in tests/integration/test_bank_actions_postgres.py.
"""
from pathlib import Path

import pytest
from pydantic import ValidationError

from services.agents import registry
from services.agents.actions import bank

ID = "00000000-0000-0000-0000-000000000001"


def test_the_folder_discovers_the_three_bank_actions():
    found = registry.discover()
    assert {name for name in found.actions if name.startswith("bank.")} == {
        "bank.confirm_match", "bank.post_matched_payment", "bank.record_charge"}


@pytest.mark.parametrize("name, effect, roles", [
    ("bank.confirm_match", "status", {"local_admin", "accountant"}),
    ("bank.post_matched_payment", "ledger", {"local_admin"}),
    ("bank.record_charge", "ledger", {"local_admin", "accountant"}),
])
def test_class_roles_plan_subject_and_undo(name, effect, roles):
    action = registry.discover().action(name)
    assert action.effect_class == effect and set(action.roles) == roles
    assert action.plan is not None and action.undo and action.description
    assert action.subject_type in {"reconciliation_candidate", "bank_transaction"}


@pytest.mark.parametrize("model, arguments", [
    (bank.ConfirmMatchArgs, {"candidateId": ID, "expectedRevision": 1, "postPayment": True}),
    (bank.ConfirmMatchArgs, {"candidateId": ID, "expectedRevision": 0}),
    (bank.PostMatchedPaymentArgs, {"bankTransactionId": ID, "tenantId": ID}),
    (bank.RecordChargeArgs, {"bankTransactionId": ID, "ledgerAccountId": ID, "bankAccountId": ID}),
    (bank.RecordChargeArgs, {"bankTransactionId": "not-an-id", "ledgerAccountId": ID}),
])
def test_arguments_are_strict(model, arguments):
    with pytest.raises(ValidationError):
        model.model_validate(arguments)


def test_confirm_never_posts_and_the_plan_hash_is_stable():
    assert "postPayment" not in bank.ConfirmMatchArgs.model_fields
    proposal = {"found": True, "amount": "1.00", "nested": {"b": 2, "a": 1}}
    assert bank._hash(proposal) == bank._hash({"nested": {"a": 1, "b": 2}, "amount": "1.00", "found": True})
    assert bank._hash(proposal) != bank._hash({**proposal, "amount": "1.01"})


def test_discovering_the_actions_does_not_load_the_application():
    """The module imports the routes (and main) only inside the functions that run or plan an action."""
    top_level = Path(bank.__file__).read_text(encoding="utf-8").split("\ndef ", 1)[0]
    assert "import main" not in top_level and "services.routes" not in top_level
