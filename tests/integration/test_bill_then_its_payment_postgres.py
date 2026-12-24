"""FIXES-17A2 item 9: ``bill.known_supplier`` and ``bank.match.unique`` live together, on made-up books.

A known supplier's bill is posted by the first lane; the bank line that pays it is matched by the second. Each stop, cap
and review sample must still hold for both. The lanes are live only inside these tests. Runs against a disposable
loopback PostgreSQL (TEST_DATABASE_URL).
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from services.agents import batches, ledger, policy_store
from services.agents.lanes import bank_match_unique, bill_known_supplier
from services.agents.playbooks import bank as bank_playbook
from services.agents.playbooks import bills
from services.routes.erp import posting
from tests.integration.test_agent_bill_known_supplier_postgres import (  # noqa: F401  (a pytest fixture)
    _go_live,
    _is_posted,
    _journals,
    _status,
    _stop,
    _total,
    trusted,
)
from tests.integration.test_agent_bill_prepare_postgres import (  # noqa: F401  (pytest fixtures)
    _bill,
    _one,
    _propose,
    books,
    company,
    database,
)
from tests.integration.test_bank_shadow_postgres import _import, _line

pytestmark = pytest.mark.runtime_defaults
KNOWN, UNIQUE = bill_known_supplier.NAME, bank_match_unique.NAME


@pytest.fixture
def together(trusted):
    """Both lanes live, an empty statement, and no bill of the supplier left waiting (one would be a rival)."""
    _go_live(trusted, KNOWN, UNIQUE)
    with trusted["connect"]() as db:
        db.execute("UPDATE documents SET excluded_at=now() WHERE tenant_id=%s AND status='extracted'", (trusted["tenant"],))
        trusted["statement"] = _import(db, trusted["tenant"], trusted["admin_user"])
    trusted["row"] = iter(range(1, 100))
    return trusted


def bill_posted(books):
    document, revision = _bill(books)
    _is_posted(books, document, _propose(books, document, revision))
    return document


def payment(books, document):
    """The bank line that pays the bill, on the bill's own date, with the supplier's name and no reference."""
    day = _one(books, "SELECT invoice_date FROM standardised_records WHERE document_id=%s AND is_current",
               document)["invoice_date"]
    with books["connect"]() as db:
        return _line(db, books["tenant"], books["statement"], next(books["row"]), str(_total(books, document)),
                     "IBG SYNTHETIC UTILITY", day=day)


def run(books):
    outcome = bank_playbook.process(books["tenant"], connect=books["connect"])
    return outcome["confirmed"], outcome["proposed"], outcome["failed"]


def matched_to(books, line):
    row = _one(books, """SELECT r.document_id FROM settlements s
        JOIN settlement_allocations a ON a.settlement_id=s.id AND a.tenant_id=s.tenant_id AND a.status='active'
        JOIN standardised_records r ON r.id=a.record_id WHERE s.source_type='bank_import' AND s.source_id=%s""", line)
    return row and str(row["document_id"])


def usage(books):
    with books["connect"]() as db:
        return policy_store.usage(db, books["tenant"])


def reasons(books, line):
    return _one(books, "SELECT reasons FROM agent_actions WHERE subject_id=%s AND mode='shadow'", line)["reasons"]


def test_a_bill_posts_under_one_lane_and_its_payment_matches_under_the_other(together):
    document = bill_posted(together)
    line = payment(together, document)
    assert run(together) == (1, 0, 0)
    assert matched_to(together, line) == document
    assert len(_journals(together, document)) == 1
    # The match posts nothing: the payment's own journal waits for a person or for the payment lane.
    assert _one(together, "SELECT count(*) AS n FROM journal_headers WHERE source_type='settlement' AND tenant_id=%s",
                together["tenant"])["n"] == 0
    total, used = _total(together, document), usage(together)
    assert used[KNOWN] == used[UNIQUE] == {"items": 1, "value": total}
    assert used["*posted"] == {"items": 1, "value": total}  # the match is not counted as a posting
    with together["connect"]() as db:
        assert all(report.ok for report in ledger.verify_company(db, together["tenant"]))


def test_the_daily_review_covers_what_both_lanes_did(together):
    document = bill_posted(together)
    payment(together, document)
    assert run(together) == (1, 0, 0)
    with together["connect"]() as db:
        [batch] = batches.prepare(db, together["tenant"], at=datetime.now(UTC) + timedelta(days=1))
    posted = {entry["lane"] for entry in batch["selection"]}
    assert posted == {KNOWN}  # tier 2 only: a tier 1 match posts nothing and is shown in Activity
    # A bill of a lane this new is always looked at: it is a risk item or drawn, never left out.
    assert [entry["part"] for entry in batch["selection"]] != ["rest"]


@pytest.mark.parametrize("case", ["company", "hold", "owner_left", "batch_missing", "batch_overdue"])
def test_a_stop_of_the_company_holds_for_both(together, monkeypatch, case):
    document = bill_posted(together)
    line = payment(together, document)
    _stop(together, monkeypatch, case)
    assert run(together) == (0, 1, 0) and matched_to(together, line) is None
    waiting, revision = _bill(together)
    assert "posted" not in _propose(together, waiting, revision)
    assert _status(together, waiting) == "extracted" and _journals(together, waiting) == []


@pytest.mark.parametrize("key, bill_posts, line_matches", [
    (("lane", KNOWN), False, True), (("agent", "bills"), False, True), (("agent", "controls"), False, True),
    (("lane", UNIQUE), True, False), (("agent", "bank"), True, False)])
def test_a_stop_of_one_lane_or_agent_leaves_the_other_working(together, key, bill_posts, line_matches):
    document = bill_posted(together)
    line = payment(together, document)
    with together["connect"]() as db:
        policy_store.pause(db, together["admin_user"], together["tenant"], policy_store.stop_key(*key), "test")
    assert run(together) == ((1, 0, 0) if line_matches else (0, 1, 0))
    assert matched_to(together, line) == (document if line_matches else None)
    waiting, revision = _bill(together)
    assert (_propose(together, waiting, revision).get("posted") is True) is bill_posts
    assert len(_journals(together, waiting)) == bill_posts


def test_the_daily_item_cap_is_each_lanes_own(together):
    # A changed cap takes both lanes out of use until a local admin confirms them again, so each change is confirmed.
    first = bill_posted(together)
    line = payment(together, first)
    _go_live(together, KNOWN, UNIQUE, dailyCapItems=1)
    second, revision = _bill(together)
    assert "posted" not in _propose(together, second, revision)  # the bill lane has used its one
    with together["connect"]() as db:  # a waiting bill of the supplier would keep the match with a person
        db.execute("UPDATE documents SET excluded_at=now() WHERE id=%s", (second,))
    assert run(together) == (1, 0, 0) and matched_to(together, line) == first
    _go_live(together, KNOWN, UNIQUE, dailyCapItems=2)
    third = bill_posted(together)
    _go_live(together, KNOWN, UNIQUE, dailyCapItems=1)
    over = payment(together, third)
    assert run(together) == (0, 1, 0) and matched_to(together, over) is None
    assert "failed:under_limit:daily_items" in reasons(together, over)


@pytest.mark.parametrize("short, matches", [("0.00", True), ("0.01", False)])
def test_the_daily_value_cap_holds_for_the_match_to_the_sen(together, short, matches):
    document = bill_posted(together)
    _go_live(together, KNOWN, UNIQUE, dailyCapValue=str(_total(together, document) - Decimal(short)))
    line = payment(together, document)
    assert run(together) == ((1, 0, 0) if matches else (0, 1, 0))
    assert matched_to(together, line) == (document if matches else None)
    assert matches or "failed:under_limit:daily_value" in reasons(together, line)


def test_a_bill_the_agents_posted_and_a_person_reversed_is_not_matched(together):
    document = bill_posted(together)
    line = payment(together, document)
    with together["connect"]() as db:
        posting.reverse_in_transaction(db, together["admin_user"], _journals(together, document)[0]["id"], reason="SAMPLE")
    assert run(together) == (0, 1, 0) and matched_to(together, line) is None


def test_another_bill_of_the_supplier_still_waiting_keeps_the_match_with_a_person(together):
    document = bill_posted(together)
    line = payment(together, document)
    _bill(together)
    assert run(together) == (0, 1, 0) and matched_to(together, line) is None
    assert "failed:bank_no_rival" in reasons(together, line)


def test_the_job_of_each_agent_is_its_own(together):
    """The bills agent never confirms a match and the Bank agent never posts a bill, whichever runs first."""
    document = bill_posted(together)
    payment(together, document)
    run(together)
    with together["connect"]() as db:
        by = {row["action"]: row["agent_key"] for row in db.execute(
            "SELECT DISTINCT action, agent_key FROM agent_actions WHERE tenant_id=%s AND mode='live'",
            (together["tenant"],)).fetchall()}
    assert by["bank.confirm_match"] == "bank" and by["document.post_bill"] == "bills"
    assert bills.AGENT != bank_playbook.AGENT
