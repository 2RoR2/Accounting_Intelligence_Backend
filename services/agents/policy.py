"""The policy engine (plan 5.5; AG-05, docs/specs/AG-05.md): which tier an agent's action gets, and through which lane.

``decide(action, facts, policy) -> Decision`` is a pure function. ``action`` is the action as registered (its ``name``
and ``effect_class``). ``facts`` maps each fact's name to its value, plus two inputs: ``amount`` (a decimal string or
number) and ``agent_key`` (the proposing agent). ``policy`` is the snapshot ``policy_store.snapshot`` builds (plain
values: the platform ceilings, the company's settings and lanes, the stops, the batch state, the approval limit and
today's use of each lane). The checks, in order:

0. A missing or malformed snapshot answers tier 3 (deny by default, 5.11).
1. Stops: the company's stop switch, this agent paused, the daily batch missing or overdue.
2. Hard ceilings in code, which no setting reaches: the "never" list (4.1), the effect-class table (5.4), and
   "two people above RM X" (4.8). "The approver differs from the submitter" is the runner's (AG-04).
3. Lanes: each lane registered for the action, in name order. The first that passes gives the tier. While a supplier
   or customer is excluded, every lane also needs ``contact_not_excluded`` (docs/specs/AG-05-settings-gap.md).
4. Otherwise tier 3, with the facts of the nearest lane as "why this needs you".

Every lane is off until a local admin confirms it, and no lane ships with this package, so everything is tier 3.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

TIERS_IN_ORDER = ("tier1", "tier2", "tier3", "never")
RANK = {tier: rank for rank, tier in enumerate(TIERS_IN_ORDER, start=1)}

POLICY_UNAVAILABLE = "stop:policy_unavailable"
PLACEHOLDER_REASON = POLICY_UNAVAILABLE  # AG-04's name: what the runner stores while it passes no policy
STOP_COMPANY = "stop:company"
STOP_AGENT = "stop:agent_paused"
STOP_BATCH_MISSING = "stop:batch_missing"
STOP_BATCH_OVERDUE = "stop:batch_overdue"
CEILING_NEVER_RUN = "ceiling:never_run"
CEILING_NEVER_LIST = "ceiling:never_list"
CEILING_EFFECT_CLASS = "ceiling:effect_class"
CEILING_TWO_PEOPLE = "ceiling:two_people"
NO_LANE = "no_lane"

COMPUTED_FACTS = ("lane_on", "under_limit")  # worked out here from the snapshot; a caller cannot pass them in
# Added by the engine to every lane while a contact is excluded; a lane can neither list it nor leave it out.
CONTACT_FACT = "contact_not_excluded"
INPUTS = ("amount", "agent_key")  # values in ``facts`` that are inputs, not pass-or-fail facts
AGENT_PAUSE_PREFIX = "agent."  # agent_lane_state.lane for one agent's pause: agent.<agent_key>
COMPANY_STOP = "*"  # agent_lane_state.lane for the company's stop switch (5.11)

# 4.1 "Never without a person". Tier ``never`` (the proposal can never be approved, runner rule 5): a person does it
# on their own screen. Paying or releasing a payment is first on the list (a person releases it in the bank), and a
# ``config`` action (master data, chart of accounts, tax codes, policy) is never an agent's (5.4).
NEVER_RUN_NAMESPACES = frozenset({"payment", "payments"})
# The rest of 4.1 may be proposed and approved by a person, never run automatically: tier 3.
NEVER_LIST_NAMESPACES = frozenset({
    "supplier", "suppliers", "vendor", "vendors",  # adding a supplier or changing its bank details
    "einvoice", "e_invoice",  # e-invoice submit, cancel or reject
    "credit_note", "credit_notes", "write_off", "write_offs",
    "period", "periods",  # posting into a closed or locked period, closing or reopening one
    "policy", "chart", "tax", "tax_code", "tax_codes", "approval_rule", "approval_rules",
})
NEVER_LIST_ACTIONS = frozenset({"journal.reverse", "document.approve_and_post"})  # 5.4: never an agent
NEVER_LIST_VERBS = frozenset({"write_off", "credit_note", "reverse", "reversal", "void", "pay", "release_payment"})

# 5.4, as an allowlist: the highest tier per effect class, and for status, ledger and external only the listed actions.
OPEN_CLASSES = {"read": "tier1", "draft": "tier1"}
LISTED = {
    "status": {"document.submit_for_review": "tier1", "document.approve_under_policy": "tier1",
               "bank.confirm_match": "tier1", "close.complete_step": "tier1"},
    "ledger": {"document.post_bill": "tier2", "document.post_receipt": "tier2",
               "bank.post_matched_payment": "tier2", "bank.record_charge": "tier2"},
    "external": {"message.send_reminder": "tier2", "message.request_document": "tier2"},
}

# Company settings the engine reads, by kind. The defaults and bounds are policy_store's.
MONEY_SETTINGS = ("amountLimit", "smallItemsLimit", "dailyCapValue")
COUNT_SETTINGS = ("sampleOneIn", "newLaneSampleOneIn", "newLaneItems", "smallReceiptSampleOneIn", "smallReceiptItems",
                  "dailyCapItems", "messagesPerDay", "reviewLapseDays")
CONTACT_SETTINGS = ("excludedSupplierIds", "excludedCustomerIds")  # contacts whose records always go to a person
PLATFORM_MONEY = ("amountCeiling", "smallItemsCeiling")
# 4.7's platform figures for the caps a company sets, fixed in code (only the three ceilings above are edited).
HARD_DAILY_ITEMS = 50
HARD_DAILY_VALUE = Decimal("20000.00")
HARD_MESSAGES_PER_DAY = 100
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Decision:
    tier: str
    lane: str | None = None
    reasons: tuple[str, ...] = field(default_factory=tuple)
    lane_owner_id: object = None
    policy: Mapping | None = None  # the autonomy_policies row decided under: its id and version

    def __post_init__(self):
        object.__setattr__(self, "reasons", tuple(self.reasons))


def money(value) -> Decimal | None:
    """A positive or zero amount in ringgit and sen, or None for anything else (a float is read through its text)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount < 0 or amount != amount.quantize(CENT):
        return None
    return amount.quantize(CENT)


def money_text(value) -> str | None:
    amount = money(value)
    return None if amount is None else f"{amount:.2f}"


def ceiling(action_name: str, effect_class: str) -> tuple[str, str | None]:
    """The highest tier the hard ceilings allow for an action, and the reason when that is tier 3 or never."""
    parts = action_name.split(".")
    if effect_class == "config" or parts[0] in NEVER_RUN_NAMESPACES:
        return "never", CEILING_NEVER_RUN
    if action_name in NEVER_LIST_ACTIONS or parts[0] in NEVER_LIST_NAMESPACES or parts[-1] in NEVER_LIST_VERBS:
        return "tier3", CEILING_NEVER_LIST
    if effect_class in OPEN_CLASSES:
        return OPEN_CLASSES[effect_class], None
    top = LISTED.get(effect_class, {}).get(action_name)
    if top:
        return top, None
    return "tier3", CEILING_EFFECT_CLASS


def lane_figures(lane, settings: Mapping) -> dict:
    """What a local admin confirms before a lane goes live: its limit, its caps and its sample rates (4.7)."""
    limit = {"amount": settings["amountLimit"], "small_items": settings["smallItemsLimit"]}.get(lane.limit)
    start = ("smallReceiptSampleOneIn", "smallReceiptItems") if lane.start_sample == "small_receipt" else (
        "newLaneSampleOneIn", "newLaneItems")
    return {"limit": money_text(limit) if lane.limit else None, "dailyCapItems": int(settings["dailyCapItems"]),
            "dailyCapValue": money_text(settings["dailyCapValue"]), "sampleOneIn": int(settings["sampleOneIn"]),
            "startSampleOneIn": int(settings[start[0]]), "startItems": int(settings[start[1]])}


def lane_status(lane, snapshot: Mapping) -> tuple[bool, str | None]:
    """``lane_on``: live, confirmed at today's figures, owned by an active local admin, not paused."""
    if lane.name in snapshot["stops"]["lanes"]:
        return False, "paused"
    state = snapshot["lanes"].get(lane.name) or {}
    mode = state.get("mode") or "off"
    if mode != "live":
        return False, "shadow" if mode == "shadow" else "off"
    if not state.get("owner") or not state.get("ownerActive"):
        return False, "owner_left"  # treated as shadow until another local admin confirms it
    if state.get("confirmed") != lane_figures(lane, snapshot["settings"]):
        return False, "unconfirmed"
    return True, None


def switched_off(lane, snapshot: Mapping) -> bool:
    """Neither live nor in shadow for the company. Such a lane can decide nothing, so its facts are not worked out
    (``policy_store.gather_facts``, FIXES-17A2). A paused or unconfirmed lane is not off."""
    return ((snapshot["lanes"].get(lane.name) or {}).get("mode") or "off") not in ("live", "shadow")


def below_two_people(amount: Decimal | None, limit: Decimal | None) -> bool:
    """No "two people above RM X" is set, or the amount is known and below it (4.8)."""
    return limit is None or (amount is not None and amount < limit)


def is_posting(tier, action_name) -> bool:
    """A tier 2 decision that posts a journal: these share the company's daily value cap (AG-26)."""
    return tier == "tier2" and action_name in LISTED["ledger"]


def limit_status(lane, snapshot: Mapping, amount: Decimal | None) -> tuple[bool, str | None]:
    """``under_limit``: amount within the lane's limit, the limit within the platform ceiling, daily caps not reached.

    The items are the lane's own. The value of a posting lane is the company's: what all its posting lanes have used
    today (``*posted``), or the lane's own figure when that is larger."""
    settings, platform = snapshot["settings"], snapshot["platform"]
    usage = snapshot.get("usage") or {}
    use = usage.get(lane.name) or {}
    items, value = int(use.get("items") or 0), money(use.get("value")) or Decimal("0.00")
    if is_posting(lane.tier, lane.action):
        value = max(value, money((usage.get("*posted") or {}).get("value")) or Decimal("0.00"))
    if items >= min(int(settings["dailyCapItems"]), HARD_DAILY_ITEMS):
        return False, "daily_items"
    if lane.action.startswith("message."):
        sent = int((usage.get("*messages") or {}).get("items") or 0)
        if sent >= min(int(settings["messagesPerDay"]), HARD_MESSAGES_PER_DAY):
            return False, "daily_messages"
    if lane.limit is not None:
        if amount is None or amount <= 0:
            return False, "no_amount"
        limit = money(settings["amountLimit" if lane.limit == "amount" else "smallItemsLimit"])
        top = money(platform["amountCeiling" if lane.limit == "amount" else "smallItemsCeiling"])
        if limit is None or top is None or limit > top:
            return False, "lane_limit_over_ceiling"
        if amount > limit:
            return False, "over_lane_limit"
    cap = min(money(settings["dailyCapValue"]) or Decimal("0.00"), HARD_DAILY_VALUE)
    if amount is not None and value + amount > cap:
        return False, "daily_value"
    return True, None


def _checked(policy) -> Mapping | None:
    """The snapshot if it has everything the engine reads, else None (then nothing runs automatically)."""
    if not isinstance(policy, Mapping):
        return None
    try:
        if not policy["id"] or int(policy["version"]) < 1:
            return None
        platform, settings = policy["platform"], policy["settings"]
        if any(money(platform[key]) is None for key in PLATFORM_MONEY) or int(platform["sampleFloorOneIn"]) < 1:
            return None
        if any(money(settings[key]) is None for key in MONEY_SETTINGS) or any(
                int(settings[key]) < 1 for key in COUNT_SETTINGS):
            return None
        if any(not isinstance(chosen, list | tuple) or not all(isinstance(item, str) for item in chosen)
               for chosen in (settings.get(key, ()) for key in CONTACT_SETTINGS)):
            return None
        stops, batch = policy["stops"], policy["batch"]
        if not isinstance(policy["lanes"], Mapping) or not isinstance(policy["usage"], Mapping):
            return None
        if not all(key in stops for key in ("company", "lanes", "agents")):
            return None
        if not all(key in batch for key in ("missing", "overdue")):
            return None
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None
    return policy


def contacts_excluded(settings: Mapping) -> bool:
    """A local admin excluded at least one supplier or customer. With none, nothing about a decision changes."""
    return any(settings.get(key) for key in CONTACT_SETTINGS)


def _definitions(snapshot: Mapping) -> Mapping:
    found = snapshot.get("definitions")
    if found is None:
        from services.agents import (
            lanes,  # the lanes import this module, so not at the top
        )
        found = lanes.registry()
    return found


def _fact_value(facts: Mapping, name: str) -> tuple[bool, str | None]:
    value = facts.get(name)
    if value is True:
        return True, None
    return False, "missing" if value is None else None


def _text(name: str, ok: bool, detail: str | None) -> str:
    return f"{'passed' if ok else 'failed'}:{name}{f':{detail}' if detail and not ok else ''}"


def cover(decision: Decision, lane, action) -> Decision:
    """The decision for a step that ``lane`` covers, from the passed tier 2 ``decision`` for the lane's own action
    (AG-16): tier 1, in the same lane, under the same owner and policy version. Raises ValueError for anything else, so
    a caller can never make a step automatic without the posting it belongs to."""
    if (decision.tier != "tier2" or decision.lane != lane.name or not decision.policy
            or decision.lane_owner_id is None):
        raise ValueError(f"{lane.name}: only its own passed tier 2 decision covers another step.")
    if action.name not in {name for name, _agent in lane.covers} or (
            ceiling(action.name, action.effect_class)[0] != "tier1"):
        raise ValueError(f"{lane.name} does not cover {action.name}.")
    return Decision(tier="tier1", lane=lane.name, reasons=(f"covered_by:{lane.action}",),
                    lane_owner_id=decision.lane_owner_id, policy=decision.policy)


def decide(action, facts: Mapping, policy: Mapping | None) -> Decision:
    """The tier, the lane and the reasons for one action (plan 5.5), from the facts and the policy snapshot."""
    facts = dict(facts or {})
    snapshot = _checked(policy)
    ref = None if snapshot is None else {"id": snapshot["id"], "version": int(snapshot["version"])}
    # First, and with no policy too: everything below answers tier 3, which a person can approve (FIXES-18F1).
    top, why = ceiling(action.name, action.effect_class)
    if top == "never":
        return Decision(tier="never", reasons=(why or CEILING_NEVER_RUN,), policy=ref)
    if snapshot is None:
        return Decision(tier="tier3", lane=None, reasons=(POLICY_UNAVAILABLE,), policy=None)

    stops = []
    if snapshot["stops"]["company"]:
        stops.append(STOP_COMPANY)
    agent_key = facts.get("agent_key")
    if snapshot["stops"]["agents"] and (not agent_key or agent_key in snapshot["stops"]["agents"]):
        # with an agent paused, a proposal that does not say which agent it is from is stopped too
        stops.append(STOP_AGENT)
    if snapshot["batch"]["missing"]:
        stops.append(STOP_BATCH_MISSING)
    if snapshot["batch"]["overdue"]:
        stops.append(STOP_BATCH_OVERDUE)
    if stops:
        return Decision(tier="tier3", reasons=tuple(stops), policy=ref)

    if why:
        return Decision(tier="tier3", reasons=(why,), policy=ref)
    amount = money(facts.get("amount"))
    if not below_two_people(amount, money(snapshot.get("approvalLimit"))):
        return Decision(tier="tier3", reasons=(CEILING_TWO_PEOPLE,), policy=ref)

    candidates = sorted((lane for lane in _definitions(snapshot).values() if lane.action == action.name),
                        key=lambda lane: lane.name)
    if not candidates:
        return Decision(tier="tier3", reasons=(NO_LANE,), policy=ref)
    tried, shadows = [], []
    for lane in candidates:
        checks = [("lane_on", *lane_status(lane, snapshot)), ("under_limit", *limit_status(lane, snapshot, amount))]
        off = switched_off(lane, snapshot)  # it fails lane_on; a fact nobody worked out for it is not reported
        checks += [(name, *_fact_value(facts, name)) for name in lane.facts if not off or name in facts]
        if contacts_excluded(snapshot["settings"]):
            checks.append((CONTACT_FACT, *_fact_value(facts, CONTACT_FACT)))
        if RANK[lane.tier] > RANK[top]:  # refused when lanes register; kept here so a bad lane can never pass
            checks.append(("ceiling", False, "effect_class"))
        failed = [check for check in checks if not check[1]]
        if not failed:
            owner = (snapshot["lanes"].get(lane.name) or {}).get("owner")
            return Decision(tier=lane.tier, lane=lane.name, reasons=tuple(_text(*check) for check in checks),
                            lane_owner_id=owner, policy=ref)
        if len(failed) == 1 and failed[0][0] == "lane_on" and failed[0][2] in ("shadow", "owner_left"):
            shadows.append(f"shadow:{lane.name}")
        tried.append((off, 0 if off else len(failed), lane.name, checks))  # lanes that are off go by name
    _off, _count, nearest, checks = min(tried, key=lambda item: item[:3])  # a lane in use before one that is off
    return Decision(tier="tier3", reasons=(f"lane:{nearest}", *(_text(*check) for check in checks), *shadows),
                    policy=ref)
