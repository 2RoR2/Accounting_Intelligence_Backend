"""AG-03: the agent log's canonical form and masking (services/agents/ledger.py). No database."""
import hashlib
import json
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest

from services.agents import ledger
from services.agents.config import agent_email, is_agent_email

COMPANY = UUID("00000000-0000-4000-8000-000000000001")


def test_values_have_one_canonical_form():
    kl = timezone(timedelta(hours=8))
    assert ledger.canonical(datetime(2026, 12, 19, 8, 0, 0, 5, tzinfo=kl)) == "2026-12-19T00:00:00.000005Z"
    assert ledger.canonical(Decimal("12.30")) == "12.30"
    assert ledger.canonical(2.0) == 2 and ledger.canonical(2.5) == 2.5
    assert ledger.canonical(date(2026, 1, 2)) == "2026-01-02"
    assert ledger.canonical({"a": (COMPANY, [Decimal(1)])}) == {"a": [str(COMPANY), ["1"]]}
    for bad in (float("nan"), float("inf"), Decimal("NaN"), datetime(2026, 1, 1), {1: "x"}, object()):
        with pytest.raises(ledger.LedgerError):
            ledger.canonical(bad)


def test_the_hash_follows_the_documented_recipe():
    row = {"id": COMPANY, "tenant_id": COMPANY, "seq": 1, "prev_hash": ledger.GENESIS_HASH,
           "action_id": COMPANY, "event_type": "approved", "actor_role": "system", "actor_name": "Sÿstem",
           "detail": {"b": 1, "a": "x"}, "created_at": datetime(2026, 12, 19, tzinfo=UTC), "ignored": "not hashed"}
    expected = {"table": "agent_action_events", "row": {
        "id": str(COMPANY), "tenant_id": str(COMPANY), "seq": 1, "prev_hash": "0" * 64, "action_id": str(COMPANY),
        "event_type": "approved", "actor_id": None, "actor_role": "system", "actor_name": "Sÿstem", "reason": None,
        "detail": {"a": "x", "b": 1}, "created_at": "2026-12-19T00:00:00.000000Z"}}
    text = json.dumps(expected, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert ledger.row_hash("agent_action_events", row) == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert ledger.row_hash("agent_action_events", {**row, "detail": {"a": "x", "b": 2}}) != \
        ledger.row_hash("agent_action_events", row)


def test_personal_data_is_masked_at_any_depth():
    masked = ledger.mask_arguments({"supplier_email": "a@example.test", "amount": "5.00",
                                    "payee": {"Bank-Account": "123", "name": "Kept"},
                                    "lines": [{"phoneNumber": "1"}, {"qty": 2}], "IC_number": "900101"})
    assert masked == {"supplier_email": "[masked]", "amount": "5.00",
                      "payee": {"Bank-Account": "[masked]", "name": "Kept"},
                      "lines": [{"phoneNumber": "[masked]"}, {"qty": 2}], "IC_number": "[masked]"}


def test_agent_addresses_cannot_be_delivered():
    address = agent_email(COMPANY, "bills")
    assert address == "agent-bills-00000000000040008000000000000001@agents.accordai.invalid"
    assert is_agent_email(address.upper()) and not is_agent_email("bills@example.test")
    with pytest.raises(ValueError):
        agent_email(COMPANY, "payments")
