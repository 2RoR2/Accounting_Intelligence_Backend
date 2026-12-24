"""AG-05: the policy engine as a pure function (docs/specs/AG-05.md, plan 5.5).

The Measure's table: one case per fact, per ceiling and per stop, each asserting the tier, the lane and the reasons.
The snapshot is built here, so no database is needed; the lanes are test lanes, since AG-05 ships none.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from services.agents import lanes as lane_registry
from services.agents import policy, policy_store
from services.agents.lanes import Lane, LaneError, build

OWNER = "11111111-1111-4111-8111-111111111111"
CLASSES = {"document.post_bill": "ledger", "bank.record_charge": "ledger", "document.submit_for_review": "status",
           "message.send_reminder": "external"}
LANES = build([
    Lane("bill.known_supplier", "document.post_bill", "tier2",
         facts=("supplier_known", "fields_verified", "no_flags", "period_open"), limit="amount"),
    Lane("bank.charge", "bank.record_charge", "tier2", facts=("period_open",), limit="small_items"),
    Lane("bill.prepare", "document.submit_for_review", "tier1", facts=("fields_verified",)),
    Lane("reminder.friendly", "message.send_reminder", "tier2", facts=("template_approved",)),
], CLASSES)
BILL = SimpleNamespace(name="document.post_bill", effect_class="ledger")
CHARGE = SimpleNamespace(name="bank.record_charge", effect_class="ledger")
SUBMIT = SimpleNamespace(name="document.submit_for_review", effect_class="status")
REMIND = SimpleNamespace(name="message.send_reminder", effect_class="external")
GOOD = {"supplier_known": True, "fields_verified": True, "no_flags": True, "period_open": True,
        "template_approved": True, "amount": "250.00", "agent_key": "bills"}
BILL_FACTS = ("supplier_known", "fields_verified", "no_flags", "period_open")
REF = {"id": "policy-row", "version": 3}


def _live(name, settings=None):
    return {"mode": "live", "owner": OWNER, "ownerActive": True,
            "confirmed": policy.lane_figures(LANES[name], settings or policy_store.DEFAULT_SETTINGS)}


def snap(*, settings=None, lanes=None, stops=None, batch=None, platform=None, approval=None, usage=None):
    settings = {**policy_store.DEFAULT_SETTINGS, **(settings or {})}
    lane_state = {name: _live(name) for name in LANES}
    lane_state.update(lanes or {})
    return {"id": "policy-row", "version": 3,
            "platform": {"amountCeiling": Decimal("5000.00"), "smallItemsCeiling": Decimal("300.00"),
                         "sampleFloorOneIn": 10, **(platform or {})},
            "settings": settings, "lanes": lane_state, "definitions": LANES,
            "stops": {"company": False, "lanes": frozenset(), "agents": frozenset(), **(stops or {})},
            "batch": {"missing": False, "overdue": False, **(batch or {})},
            "approvalLimit": approval, "usage": usage or {}}


def facts(**changes):
    out = {**GOOD, **changes}
    return {key: value for key, value in out.items() if value is not ...}


def passed(*names):
    return tuple(f"passed:{name}" for name in names)


def nearest(lane, failed: dict, all_facts=("lane_on", "under_limit", *BILL_FACTS)):
    return (f"lane:{lane}",) + tuple(f"failed:{name}{':' + failed[name] if failed[name] else ''}" if name in failed
                                     else f"passed:{name}" for name in all_facts)


BILL_PASS = passed("lane_on", "under_limit", *BILL_FACTS)

CASES = [
    # --- the lane passes
    ("passes", BILL, facts(), snap(), "tier2", "bill.known_supplier", BILL_PASS),
    ("tier1 lane", SUBMIT, facts(), snap(), "tier1", "bill.prepare", passed("lane_on", "under_limit",
                                                                              "fields_verified")),
    ("small items lane", CHARGE, facts(amount="99.00"), snap(), "tier2", "bank.charge",
     passed("lane_on", "under_limit", "period_open")),
    # --- one case per fact: lane_on
    ("lane_on off", BILL, facts(), snap(lanes={"bill.known_supplier": {"mode": "off"}}), "tier3", None,
     nearest("bill.known_supplier", {"lane_on": "off"})),
    ("lane_on shadow", BILL, facts(), snap(lanes={"bill.known_supplier": {"mode": "shadow"}}), "tier3", None,
     nearest("bill.known_supplier", {"lane_on": "shadow"}) + ("shadow:bill.known_supplier",)),
    ("lane_on unconfirmed", BILL, facts(), snap(settings={"amountLimit": Decimal("800.00")}), "tier3", None,
     nearest("bill.known_supplier", {"lane_on": "unconfirmed"})),
    ("lane_on owner left", BILL, facts(),
     snap(lanes={"bill.known_supplier": {**_live("bill.known_supplier"), "ownerActive": False}}), "tier3", None,
     nearest("bill.known_supplier", {"lane_on": "owner_left"}) + ("shadow:bill.known_supplier",)),
    ("lane_on paused", BILL, facts(), snap(stops={"lanes": frozenset({"bill.known_supplier"})}), "tier3", None,
     nearest("bill.known_supplier", {"lane_on": "paused"})),
    ("lane_on cannot be passed in", BILL, facts(lane_on=True, under_limit=True),
     snap(lanes={"bill.known_supplier": {"mode": "off"}}), "tier3", None,
     nearest("bill.known_supplier", {"lane_on": "off"})),
    # --- under_limit
    ("under_limit over the lane limit", BILL, facts(amount="1000.01"), snap(), "tier3", None,
     nearest("bill.known_supplier", {"under_limit": "over_lane_limit"})),
    ("under_limit at the lane limit", BILL, facts(amount="1000.00"), snap(), "tier2", "bill.known_supplier",
     BILL_PASS),
    ("under_limit no amount", BILL, facts(amount=...), snap(), "tier3", None,
     nearest("bill.known_supplier", {"under_limit": "no_amount"})),
    ("under_limit limit over a lowered ceiling", BILL, facts(), snap(platform={"amountCeiling": Decimal("900.00")}),
     "tier3", None, nearest("bill.known_supplier", {"under_limit": "lane_limit_over_ceiling"})),
    ("under_limit daily items", BILL, facts(), snap(usage={"bill.known_supplier": {"items": 20, "value": "0"}}),
     "tier3", None, nearest("bill.known_supplier", {"under_limit": "daily_items"})),
    ("under_limit daily value", BILL, facts(),
     snap(usage={"bill.known_supplier": {"items": 3, "value": "4900.00"}}), "tier3", None,
     nearest("bill.known_supplier", {"under_limit": "daily_value"})),
    # AG-26: one value total for every posting lane; items and tier 1 lanes keep the lane's own figure
    ("under_limit the company's posting total", BILL, facts(),
     snap(usage={"*posted": {"items": 3, "value": "4750.01"}}), "tier3", None,
     nearest("bill.known_supplier", {"under_limit": "daily_value"})),
    ("under_limit the posting total just fits", BILL, facts(),
     snap(usage={"*posted": {"items": 30, "value": "4750.00"}}), "tier2", "bill.known_supplier", BILL_PASS),
    ("under_limit a posting total below the lane's own", BILL, facts(),
     snap(usage={"*posted": {"items": 0, "value": "0.00"}, "bill.known_supplier": {"items": 3, "value": "4900.00"}}),
     "tier3", None, nearest("bill.known_supplier", {"under_limit": "daily_value"})),
    ("under_limit the posting total is not a tier 1 lane's", SUBMIT, facts(),
     snap(usage={"*posted": {"items": 3, "value": "5000.00"}}), "tier1", "bill.prepare",
     passed("lane_on", "under_limit", "fields_verified")),
    ("under_limit small items", CHARGE, facts(amount="100.01"), snap(), "tier3", None,
     nearest("bank.charge", {"under_limit": "over_lane_limit"}, ("lane_on", "under_limit", "period_open"))),
    ("under_limit messages a day", REMIND, facts(amount=...), snap(usage={"*messages": {"items": 20}}), "tier3",
     None, nearest("reminder.friendly", {"under_limit": "daily_messages"},
                   ("lane_on", "under_limit", "template_approved"))),
    # --- the lane's own facts: missing, false, or anything but True
    ("supplier_known false", BILL, facts(supplier_known=False), snap(), "tier3", None,
     nearest("bill.known_supplier", {"supplier_known": None})),
    ("fields_verified missing", BILL, facts(fields_verified=...), snap(), "tier3", None,
     nearest("bill.known_supplier", {"fields_verified": "missing"})),
    ("no_flags not exactly True", BILL, facts(no_flags="yes"), snap(), "tier3", None,
     nearest("bill.known_supplier", {"no_flags": None})),
    ("period_open false", BILL, facts(period_open=False), snap(), "tier3", None,
     nearest("bill.known_supplier", {"period_open": None})),
    # --- one case per ceiling
    ("never: a config action", SimpleNamespace(name="chart.add_account", effect_class="config"), facts(), snap(),
     "never", None, ("ceiling:never_run",)),
    ("never: releasing a payment", SimpleNamespace(name="payment.release", effect_class="ledger"), facts(), snap(),
     "never", None, ("ceiling:never_run",)),
    ("never list: changing supplier bank details",
     SimpleNamespace(name="supplier.change_bank_details", effect_class="status"), facts(), snap(), "tier3", None,
     ("ceiling:never_list",)),
    ("never list: reversing a journal", SimpleNamespace(name="journal.reverse", effect_class="ledger"), facts(),
     snap(), "tier3", None, ("ceiling:never_list",)),
    ("never list: approve and post", SimpleNamespace(name="document.approve_and_post", effect_class="ledger"),
     facts(), snap(), "tier3", None, ("ceiling:never_list",)),
    ("never list: e-invoice submit", SimpleNamespace(name="einvoice.submit", effect_class="external"), facts(),
     snap(), "tier3", None, ("ceiling:never_list",)),
    ("effect class: an unlisted status action", SimpleNamespace(name="document.return_to_draft",
                                                                effect_class="status"), facts(), snap(), "tier3",
     None, ("ceiling:effect_class",)),
    ("effect class: an unlisted message", SimpleNamespace(name="message.send_statement", effect_class="external"),
     facts(), snap(), "tier3", None, ("ceiling:effect_class",)),
    ("two people: above RM X", BILL, facts(amount="250.00"), snap(approval=Decimal("200.00")), "tier3", None,
     ("ceiling:two_people",)),
    ("two people: at RM X", BILL, facts(amount="200.00"), snap(approval=Decimal("200.00")), "tier3", None,
     ("ceiling:two_people",)),
    ("two people: no amount", BILL, facts(amount=...), snap(approval=Decimal("200.00")), "tier3", None,
     ("ceiling:two_people",)),
    ("two people: below RM X", BILL, facts(amount="150.00"), snap(approval=Decimal("200.00")), "tier2",
     "bill.known_supplier", BILL_PASS),
    # --- one case per stop
    ("stop: company switch", BILL, facts(), snap(stops={"company": True}), "tier3", None, ("stop:company",)),
    ("stop: this agent paused", BILL, facts(), snap(stops={"agents": frozenset({"bills"})}), "tier3", None,
     ("stop:agent_paused",)),
    ("stop: another agent paused", BILL, facts(), snap(stops={"agents": frozenset({"bank"})}), "tier2",
     "bill.known_supplier", BILL_PASS),
    ("stop: an agent paused and no agent named", BILL, facts(agent_key=...),
     snap(stops={"agents": frozenset({"bank"})}), "tier3", None, ("stop:agent_paused",)),
    ("stop: no agent paused and no agent named", BILL, facts(agent_key=...), snap(), "tier2",
     "bill.known_supplier", BILL_PASS),
    ("stop: batch missing", BILL, facts(), snap(batch={"missing": True}), "tier3", None, ("stop:batch_missing",)),
    ("stop: batch overdue", BILL, facts(), snap(batch={"overdue": True}), "tier3", None, ("stop:batch_overdue",)),
    ("stop: batch overdue stops tier 1 too", SUBMIT, facts(), snap(batch={"overdue": True}), "tier3", None,
     ("stop:batch_overdue",)),
    ("stop: before the never list", SimpleNamespace(name="journal.reverse", effect_class="ledger"), facts(),
     snap(stops={"company": True}), "tier3", None, ("stop:company",)),
    *[(f"never comes before: {why}", SimpleNamespace(name=name, effect_class=kind), facts(), given, "never", None,
       ("ceiling:never_run",))
      for name, kind in (("intake.set_mode", "config"), ("payment.release", "ledger"))
      for why, given in ((f"company stop, {name}", snap(stops={"company": True})),
                         (f"agent paused, {name}", snap(stops={"agents": frozenset({"bills"})})),
                         (f"batch missing, {name}", snap(batch={"missing": True})),
                         (f"batch overdue, {name}", snap(batch={"overdue": True})))],
    # --- no lane
    ("no lane for the action", SimpleNamespace(name="document.draft_note", effect_class="draft"), facts(), snap(),
     "tier3", None, ("no_lane",)),
]


@pytest.mark.parametrize("label,action,given,policy_snapshot,tier,lane,reasons", CASES, ids=[c[0] for c in CASES])
def test_decide(label, action, given, policy_snapshot, tier, lane, reasons):
    decision = policy.decide(action, given, policy_snapshot)
    assert (decision.tier, decision.lane, decision.reasons) == (tier, lane, reasons), label
    assert decision.policy == REF
    assert decision.lane_owner_id == (OWNER if lane else None)


@pytest.mark.parametrize("bad", [None, {}, {"id": "x", "version": 1},
                                 {**snap(), "platform": {"amountCeiling": "not money"}},
                                 {**snap(), "stops": {"company": False}},
                                 {**snap(), "settings": {**policy_store.DEFAULT_SETTINGS, "dailyCapItems": 0}}])
def test_a_missing_or_broken_policy_runs_nothing(bad):
    for action, tier, reason in ((BILL, "tier3", policy.POLICY_UNAVAILABLE),
                                 (SimpleNamespace(name="chart.add_account", effect_class="config"), "never",
                                  policy.CEILING_NEVER_RUN)):
        decision = policy.decide(action, facts(), bad)
        assert (decision.tier, decision.lane, decision.reasons, decision.policy) == (tier, None, (reason,), None)


def test_the_nearest_lane_is_the_one_with_fewest_failures():
    extra = build([*LANES.values(), Lane("bill.recurring", "document.post_bill", "tier2", facts=("recurring",),
                                         limit="amount")], CLASSES)
    policy_snapshot = {**snap(lanes={"bill.known_supplier": {"mode": "off"}}), "definitions": extra}
    policy_snapshot["lanes"]["bill.recurring"] = {
        "mode": "live", "owner": OWNER, "ownerActive": True,
        "confirmed": policy.lane_figures(extra["bill.recurring"], policy_store.DEFAULT_SETTINGS)}
    decision = policy.decide(BILL, facts(supplier_known=False), policy_snapshot)
    assert decision.tier == "tier3"
    assert decision.reasons[0] == "lane:bill.recurring"  # one fact short, against two for bill.known_supplier
    assert decision.reasons[1:] == ("passed:lane_on", "passed:under_limit", "failed:recurring:missing")


def test_a_tie_goes_to_name_order():
    extra = build([*LANES.values(), Lane("bill.recurring", "document.post_bill", "tier2", facts=("recurring",),
                                         limit="amount")], CLASSES)
    policy_snapshot = {**snap(lanes={"bill.known_supplier": {"mode": "off"}}), "definitions": extra}
    policy_snapshot["lanes"]["bill.recurring"] = {"mode": "off"}
    decision = policy.decide(BILL, facts(supplier_known=False), policy_snapshot)
    assert decision.reasons[0] == "lane:bill.known_supplier"  # two failures each


def test_every_lane_is_off_by_default_so_everything_is_tier_3():
    defaults = snap(lanes={name: {"mode": "off"} for name in LANES})
    for action in (BILL, CHARGE, SUBMIT, REMIND):
        assert policy.decide(action, facts(), defaults).tier == "tier3"
    # AG-05 shipped no lane file; AG-15, AG-28, AG-25, AG-26, AG-16 and AG-34 added these. A registered lane is still off until a
    # local admin confirms it, so with no company settings (an empty ``lanes``) its action stays at tier 3.
    shipped = lane_registry.registry()
    assert set(shipped) == {"bank.match.reference", "bank.match.unique", "bank.payment", "bill.known_supplier",
                            "bill.prepare", "close.step_proven"}
    no_settings = {**snap(lanes={}), "definitions": shipped}
    bank_match = SimpleNamespace(name="bank.confirm_match", effect_class="status")
    decision = policy.decide(bank_match, facts(bank_reference_match=True), no_settings)
    assert (decision.tier, decision.lane) == ("tier3", None)
    assert "failed:lane_on:off" in decision.reasons


@pytest.mark.parametrize("make", [
    lambda: Lane("bill.approve", "document.submit_for_review", "tier2"),  # status reaches tier 1 only
    lambda: Lane("journal.undo", "journal.reverse", "tier1"),  # the never list
    lambda: Lane("payment.release", "payment.release", "tier1"),  # never run
    lambda: Lane("chart.tidy", "chart.add_account", "tier1"),  # config
    lambda: Lane("message.chase", "message.send_statement", "tier2"),  # an unlisted message
])
def test_a_lane_the_ceilings_refuse_cannot_be_registered(make):
    classes = {**CLASSES, "journal.reverse": "ledger", "payment.release": "ledger", "chart.add_account": "config",
               "message.send_statement": "external"}
    with pytest.raises(LaneError):
        build([make()], classes)


@pytest.mark.parametrize("kwargs", [
    {"name": "agent.bills", "action": "document.post_bill", "tier": "tier2"},  # reserved for agent pauses
    {"name": "bill.x", "action": "document.post_bill", "tier": "tier3"},
    {"name": "bill.x", "action": "document.post_bill", "tier": "tier2", "facts": ("lane_on",)},
    {"name": "bill.x", "action": "document.post_bill", "tier": "tier2", "facts": ("amount",)},
    {"name": "bill.x", "action": "document.post_bill", "tier": "tier2", "limit": "huge"},
    {"name": "Bill", "action": "document.post_bill", "tier": "tier2"},
])
def test_a_malformed_lane_is_refused(kwargs):
    with pytest.raises(LaneError):
        Lane(**kwargs)


def test_a_lane_registered_twice_is_refused():
    lane = Lane("bill.x", "document.post_bill", "tier2", limit="amount")
    with pytest.raises(LaneError):
        build([lane, lane], CLASSES)


def test_lane_figures_follow_the_settings():
    figures = policy.lane_figures(LANES["bill.known_supplier"], policy_store.DEFAULT_SETTINGS)
    assert figures == {"limit": "1000.00", "dailyCapItems": 20, "dailyCapValue": "5000.00", "sampleOneIn": 10,
                       "startSampleOneIn": 5, "startItems": 50}
    receipt = Lane("receipt.small", "document.post_receipt", "tier2", limit="small_items",
                   start_sample="small_receipt")
    assert policy.lane_figures(receipt, policy_store.DEFAULT_SETTINGS)["limit"] == "100.00"
    assert policy.lane_figures(receipt, policy_store.DEFAULT_SETTINGS)["startSampleOneIn"] == 3


def test_the_demo_defaults_are_those_of_4_7():
    d = policy_store.DEFAULT_SETTINGS
    assert (d["amountLimit"], d["smallItemsLimit"], d["sampleOneIn"], d["dailyCapItems"], d["dailyCapValue"],
            d["messagesPerDay"], d["reviewLapseDays"]) == (Decimal("1000.00"), Decimal("100.00"), 10, 20,
                                                           Decimal("5000.00"), 20, 2)
    assert (d["newLaneSampleOneIn"], d["newLaneItems"], d["smallReceiptSampleOneIn"], d["smallReceiptItems"]) == (
        5, 50, 3, 100)
    assert len(d["excludedReceiptTypes"]) == 5


@pytest.mark.parametrize("day,today,count", [
    (date(2026, 12, 18), date(2026, 12, 18), 0),  # Friday, same day
    (date(2026, 12, 18), date(2026, 12, 20), 0),  # Friday to Sunday
    (date(2026, 12, 18), date(2026, 12, 21), 1),  # Friday to Monday
    (date(2026, 12, 18), date(2026, 12, 22), 2),  # Friday to Tuesday: a 2-day lapse is reached
    (date(2026, 12, 21), date(2026, 12, 25), 4),  # a public holiday still counts as a working day
])
def test_working_days(day, today, count):
    assert policy_store.working_days_after(day, today) == count


@pytest.mark.parametrize("value,expected", [("12.5", Decimal("12.50")), (12, Decimal("12.00")), ("1.005", None),
                                            ("-1", None), ("abc", None), (True, None), (None, None),
                                            ("NaN", None), ("Infinity", None)])
def test_money(value, expected):
    assert policy.money(value) == expected
