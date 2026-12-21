"""AG-17: the daily batch's rules without a database (docs/specs/AG-17.md): the sample rate and its platform floor,
the recorded draw, each risk rule, and the reversal request's roles."""
from __future__ import annotations

import math
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from services.agents import batches, policy, policy_store
from services.agents.facts import batches as facts
from services.agents.lanes import Lane
from services.agents.registry import default_registry

SETTINGS = dict(policy_store.DEFAULT_SETTINGS)
BILLS = Lane("bill.known_supplier", "document.post_bill", "tier2", limit="amount")
RECEIPTS = Lane("receipt.small", "document.post_receipt", "tier2", limit="small_items", start_sample="small_receipt")
AT = datetime(2026, 10, 12, 4, tzinfo=UTC)


def item(n=1, *, action="document.post_bill", lane="bill.known_supplier", amount="100.00", party="name:ace supplies",
         party_position=6, lane_position=60, channel="upload", accounts=("a1",), earlier_accounts=("a1",),
         earlier_amounts=(), bank_line=None):
    return facts.Item(action_id=f"00000000-0000-0000-0000-{n:012d}", seq=n, action=action, lane=lane,
                      subject_type="document", subject_id=f"d{n}", executed_at=AT, day=AT.date(),
                      amount=None if amount is None else Decimal(amount), accounts=tuple(accounts),
                      source_channel=channel, party=party, party_position=party_position,
                      lane_position=lane_position, earlier_accounts=set(earlier_accounts),
                      earlier_amounts=[Decimal(a) for a in earlier_amounts], bank_transaction_id=bank_line)


def ctx(lane=BILLS, *, limit="1000.00", start=50, full_review=False, matches=()):
    return facts.RuleContext(lane=lane, limit=None if limit is None else Decimal(limit), start_items=start,
                             full_review=full_review, new_matches=frozenset(matches))


# ------------------------------------------------------------------------------------------------ the sample rate

@pytest.mark.parametrize(("lane", "new", "settings", "floor", "expected"), [
    (BILLS, False, {}, 10, 10),  # settled: 1 in 10
    (BILLS, True, {}, 10, 5),  # the first 50 items: 1 in 5
    (RECEIPTS, True, {}, 10, 3),  # small receipts start at 1 in 3
    (BILLS, False, {"sampleOneIn": 50}, 10, 10),  # a company figure above the floor is held at the floor
    (BILLS, True, {"newLaneSampleOneIn": 40}, 10, 10),
    (BILLS, False, {}, 4, 4),  # a stricter platform floor wins over the company's 1 in 10
    (None, False, {}, 10, 10),  # an unregistered lane still gets a rate
])
def test_the_sample_rate_comes_from_the_lane_and_never_goes_below_the_platform_floor(lane, new, settings, floor,
                                                                                     expected):
    rate = batches.sample_one_in(lane, {**SETTINGS, **settings}, {"sampleFloorOneIn": floor}, new=new)
    assert rate == expected and rate <= floor


@pytest.mark.parametrize("count", [1, 4, 9, 10, 11, 37, 100])
@pytest.mark.parametrize("one_in", [3, 5, 10])
def test_the_draw_takes_at_least_one_in_k_and_the_same_seed_draws_the_same_items(count, one_in):
    pool = [item(n) for n in range(1, count + 1)]
    first = batches.draw(pool, one_in, "seed-a", "bill.known_supplier:settled:10")
    again = batches.draw(pool, one_in, "seed-a", "bill.known_supplier:settled:10")
    assert len(first) == math.ceil(count / one_in) >= count / one_in
    assert [i.action_id for i in first] == [i.action_id for i in again]
    assert batches.draw([], one_in, "seed-a", "x") == []


def test_another_seed_usually_draws_other_items():
    pool = [item(n) for n in range(1, 101)]
    draws = {tuple(i.action_id for i in batches.draw(pool, 10, f"seed-{n}", "k")) for n in range(5)}
    assert len(draws) > 1


# ------------------------------------------------------------------------------------------------ the risk rules

def test_an_ordinary_settled_item_goes_to_the_random_draw():
    assert facts.risk_rules(item(), ctx()) == []


@pytest.mark.parametrize(("position", "picked"), [(1, True), (50, True), (51, False), (200, False)])
def test_an_email_item_is_picked_while_the_lane_is_in_its_first_50_live_items(position, picked):
    rules = facts.risk_rules(item(channel="email", lane_position=position), ctx())
    assert (facts.EMAIL_WHILE_NEW in rules) is picked
    assert facts.EMAIL_WHILE_NEW not in facts.risk_rules(item(channel="upload", lane_position=position), ctx())
    assert facts.EMAIL_WHILE_NEW not in facts.risk_rules(item(channel="camera", lane_position=position), ctx())


def test_a_small_receipt_lane_counts_its_own_start():
    assert facts.EMAIL_WHILE_NEW in facts.risk_rules(item(channel="email", lane_position=90), ctx(RECEIPTS, start=100))


@pytest.mark.parametrize(("position", "picked"), [(1, True), (5, True), (6, False)])
def test_the_first_5_items_of_a_party_in_a_lane_are_picked(position, picked):
    assert (facts.FIRST_OF_PARTY in facts.risk_rules(item(party_position=position), ctx())) is picked


def test_an_item_whose_party_cannot_be_read_is_picked():
    assert facts.risk_rules(item(party=None), ctx()) == [facts.PARTY_UNKNOWN]


@pytest.mark.parametrize(("amount", "picked"), [("800.00", False), ("800.01", True), ("999.99", True), (None, True)])
def test_an_amount_in_the_top_fifth_of_the_lane_limit_is_picked(amount, picked):
    assert (facts.TOP_FIFTH in facts.risk_rules(item(amount=amount), ctx())) is picked
    assert facts.TOP_FIFTH not in facts.risk_rules(item(amount=amount), ctx(limit=None))  # a lane with no limit


def test_a_new_account_for_the_supplier_is_picked():
    assert facts.NEW_ACCOUNT in facts.risk_rules(item(accounts=("a2",), earlier_accounts=("a1",)), ctx())


@pytest.mark.parametrize(("amount", "picked"), [("100.00", False), ("201.00", True), ("49.00", True), ("60.00", False)])
def test_an_amount_far_from_the_suppliers_usual_is_picked(amount, picked):
    rules = facts.risk_rules(item(amount=amount, earlier_amounts=("90.00", "100.00", "110.00")), ctx())
    assert (facts.AMOUNT_FAR in rules) is picked
    assert facts.AMOUNT_FAR not in facts.risk_rules(item(amount=amount, earlier_amounts=("100.00", "100.00")), ctx())


def test_a_payment_after_a_match_from_a_new_lane_and_every_message_are_picked():
    payment = item(action="bank.post_matched_payment", lane="bank.matched_payment", bank_line="b1")
    assert facts.PAYMENT_AFTER_NEW_MATCH in facts.risk_rules(payment, ctx(matches={"b1"}))
    assert facts.PAYMENT_AFTER_NEW_MATCH not in facts.risk_rules(payment, ctx(matches={"b2"}))
    message = item(action="message.send_reminder", lane="message.reminder", amount=None)
    assert facts.MESSAGE_SENT in facts.risk_rules(message, ctx(limit=None))


def test_full_review_and_an_unregistered_lane_pick_every_item():
    assert facts.risk_rules(item(), ctx(full_review=True)) == [facts.FULL_REVIEW]
    assert facts.risk_rules(item(), ctx(lane=None, limit=None)) == [facts.LANE_UNKNOWN]


def test_the_batch_registers_no_lane_fact():
    assert facts.FACTS == {}


# ------------------------------------------------------------------------------------------------ the reversal

def test_the_reversal_request_is_tier_3_and_only_a_local_admin_approves_it():
    action = default_registry().action("journal.reverse")
    assert action is not None and action.roles == frozenset({"local_admin"}) and action.effect_class == "ledger"
    assert "journal.reverse" in policy.NEVER_LIST_ACTIONS
    assert policy.decide(action, {}, None).tier == "tier3"
    args = action.args.model_validate({"journalId": "00000000-0000-0000-0000-000000000001",
                                       "flaggedActionId": "00000000-0000-0000-0000-000000000002", "reason": "wrong"})
    assert action.subject(args) == "00000000-0000-0000-0000-000000000001"
    with pytest.raises(ValueError):
        action.args.model_validate({"journalId": "x", "flaggedActionId": "y", "reason": "", "tenant_id": "t"})


def test_a_flag_puts_the_lane_on_full_review_for_20_items_and_two_reversals_pause_it():
    assert batches.FULL_REVIEW_ITEMS == 20 and batches.REVERSALS_TO_PAUSE == 2
    assert batches.REVERSAL_WINDOW.days == 30


@pytest.mark.parametrize(("role", "allowed"), [("accountant", True), ("local_admin", True), ("agent", False),
                                               ("super_admin", False), ("viewer", False)])
def test_only_an_accountant_or_a_local_admin_reviews(role, allowed):
    person = {"id": "u1", "role": role}
    if allowed:
        batches._person(person)
    else:
        with pytest.raises(batches.BatchRefusal) as refused:
            batches._person(person)
        assert refused.value.code == "AGENT_BATCH_ROLE"


def test_working_days_set_the_lapse():
    assert policy_store.working_days_after(date(2026, 10, 9), date(2026, 10, 13)) == 2  # Friday to Tuesday
