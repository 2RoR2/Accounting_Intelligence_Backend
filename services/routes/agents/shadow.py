"""The shadow report (plan 4.4 points 7 and 15, 5.9; AG-12, docs/specs/AG-12.md).

GET /api/agents/shadow/report    agreement, would-be-automatic errors and coverage    (local admin, accountant)

Read only, from the outcome events the nightly job recorded (``services/agents/jobs/outcomes.py``) and the stored
supplier levels. Every number is per company, from the caller's own company (``tenant_scope``). A Super Admin is
refused, with or without a support session, as on the other ``/api/agents`` routes. Every refusal has a reason code and
the request ID.

**Live and replay are never mixed.** The report has one section for each kind of evidence (4.4 point 15). The gate a
lane must clear before a local admin may switch it on (4.4 point 7: at least 95% agreement over at least 50 decided
items, 100 for small receipts, and no would-be-automatic item the person decided differently) is worked out from the
live section only; the replay section carries no gate.

The numbers, for counted outcomes only (a person's decision made after the proposal):
- ``decided``: outcomes; ``agreed``: those where the person did what the agent proposed;
- ``agreementRate``: agreed / decided (4 decimal places, ``null`` with nothing decided);
- ``wouldBeAutomatic``: outcomes where a lane would have acted (it gave tier 1 or 2, or only its shadow mode kept the
  action with a person);
- ``wouldBeAutomaticErrors``: of those, the ones where the person decided differently;
- ``coverage``: wouldBeAutomatic / decided, the share of the work a lane would have taken.

For one lane, ``decided`` is the proposals that lane would have run (each of them would-be-automatic) and ``coverage``
is their share of every decided proposal of the same agent.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_UP, Decimal

from fastapi import Request

from main import connect, require_workspace_user, tenant_scope
from security.refusals import refuse

READ_ROLES = frozenset({"local_admin", "accountant"})
# The payments of the Bank agent are their own entry: they are not part of the match lanes' coverage (AG-26).
AGENTS = (("bills", "bills.shadow_chain"), ("bank", "bank.confirm_match"),
          ("bank_payments", "bank.post_matched_payment"))
LIVE, REPLAY = "live", "replay"
MIN_AGREEMENT = Decimal("0.95")
MIN_DECIDED = 50
MIN_DECIDED_BY_LANE = {"receipt.small": 100}  # 4.5 condition (a)
MAX_AUTOMATIC_ERRORS = 0
PLACES = Decimal("0.0001")
NOTICE = ("Replay evidence comes from seeded demo data with known answers; it is shown apart and never counts towards "
          "a lane's gate. Live evidence comes from this company's own people.")


def _caller(request: Request) -> dict:
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if user["role"] == "super_admin" or tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED", "The shadow report is open to the company's own users only.",
                     why="no_company_for_this_user")
    if user["role"] not in READ_ROLES:
        raise refuse(request, 403, "AGENT_SHADOW_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


# ------------------------------------------------------------------------------------------------ numbers

def rate(part: int, whole: int) -> str | None:
    if not whole:
        return None
    return str((Decimal(part) / Decimal(whole)).quantize(PLACES, rounding=ROUND_HALF_UP))


def _tally(details: Iterable[Mapping], *, whole: int | None = None) -> dict:
    items = list(details)
    decided = len(items)
    agreed = sum(1 for item in items if item.get("agreed") is True)
    automatic = [item for item in items if item.get("wouldBeAutomatic")]
    errors = sum(1 for item in automatic if item.get("agreed") is not True)
    base = decided if whole is None else whole
    return {"decided": decided, "agreed": agreed, "agreementRate": rate(agreed, decided),
            "wouldBeAutomatic": len(automatic), "wouldBeAutomaticErrors": errors,
            "coverage": rate(len(automatic), base)}


def meets_threshold(lane: str, numbers: Mapping) -> bool:
    least = MIN_DECIDED_BY_LANE.get(lane, MIN_DECIDED)
    return (numbers["decided"] >= least and numbers["agreementRate"] is not None
            and Decimal(numbers["agreementRate"]) >= MIN_AGREEMENT
            and numbers["wouldBeAutomaticErrors"] <= MAX_AUTOMATIC_ERRORS)


def section(outcomes: Iterable[Mapping], evidence: str, supplier_names: Mapping[str, str],
            known_lanes: Mapping[str, str]) -> dict:
    """One kind of evidence. ``outcomes`` are {"agent": one of ``AGENTS``, "detail": event detail}; only counted ones
    of this ``evidence`` are read. ``known_lanes`` (lane -> agent) are listed even with nothing decided."""
    mine = [item for item in outcomes
            if item["detail"].get("counted") and item["detail"].get("evidence") == evidence]
    gating = evidence == LIVE
    agents = []
    decided_by_agent = {}
    for agent, _action in AGENTS:
        details = [item["detail"] for item in mine if item["agent"] == agent]
        decided_by_agent[agent] = len(details)
        agents.append({"agent": agent, **_tally(details)})
    lane_agent = dict(known_lanes)
    for item in mine:
        for lane in (item["detail"].get("lanes") or {}):
            lane_agent.setdefault(lane, item["agent"])
    lanes = []
    for lane in sorted(lane_agent):
        agent = lane_agent[lane]
        details = [item["detail"] for item in mine
                   if item["agent"] == agent and lane in (item["detail"].get("lanes") or {})]
        numbers = _tally(details, whole=decided_by_agent.get(agent, 0))
        entry = {"lane": lane, "agent": agent, **numbers}
        if gating:
            entry["meetsThreshold"] = meets_threshold(lane, numbers)
        lanes.append(entry)
    by_supplier: dict[str, list[Mapping]] = {}
    for item in mine:
        vendor = item["detail"].get("vendorId")
        if vendor:
            by_supplier.setdefault(str(vendor), []).append(item["detail"])
    suppliers = [{"supplierId": vendor, "supplierName": supplier_names.get(vendor), **_tally(details)}
                 for vendor, details in sorted(by_supplier.items(),
                                               key=lambda pair: ((supplier_names.get(pair[0]) or ""), pair[0]))]
    return {"evidence": evidence, "gating": gating, "agents": agents, "lanes": lanes, "suppliers": suppliers}


# ------------------------------------------------------------------------------------------------ reads

def _outcomes(db, tenant_id) -> list[dict]:
    agent_of = {action: agent for agent, action in AGENTS}
    rows = db.execute("""SELECT a.action, e.detail FROM agent_action_events e
        JOIN agent_actions a ON a.id=e.action_id AND a.tenant_id=e.tenant_id
        WHERE e.tenant_id=%s AND e.event_type='outcome_recorded' AND a.mode='shadow' AND a.action = ANY(%s)
        ORDER BY e.seq""", (tenant_id, list(agent_of))).fetchall()
    return [{"agent": agent_of[row["action"]], "detail": row["detail"] or {}} for row in rows]


def _pending(db, tenant_id) -> dict:
    counts = {agent: 0 for agent, _action in AGENTS}
    agent_of = {action: agent for agent, action in AGENTS}
    for row in db.execute("""SELECT a.action, count(*) AS n FROM agent_actions a
            WHERE a.tenant_id=%s AND a.mode='shadow' AND a.action = ANY(%s)
              AND NOT EXISTS (SELECT 1 FROM agent_action_events e WHERE e.tenant_id=a.tenant_id AND e.action_id=a.id
                  AND e.event_type='outcome_recorded')
            GROUP BY a.action""", (tenant_id, list(agent_of))).fetchall():
        counts[agent_of[row["action"]]] = row["n"]
    return counts


def _not_counted(outcomes: Iterable[Mapping]) -> dict:
    found: dict[str, int] = {}
    for item in outcomes:
        if not item["detail"].get("counted"):
            key = item["detail"].get("notCounted") or "unknown"
            found[key] = found.get(key, 0) + 1
    return found


def report(db, tenant_id) -> dict:
    from services.agents import levels
    from services.agents.jobs import outcomes as rules
    outcomes = _outcomes(db, tenant_id)
    names = {str(row["id"]): row["vendor_name"] for row in db.execute(
        "SELECT id, vendor_name FROM vendors WHERE tenant_id=%s", (tenant_id,)).fetchall()}
    agent_of = {rules.RULES_BY_ACTION[action]: agent for agent, action in AGENTS}
    known = {lane: agent_of[rule] for lane, rule in rules.LANE_RULES.items()}
    return {
        "companyEvidence": levels.evidence_kind(db, tenant_id),
        "threshold": {"agreement": str(MIN_AGREEMENT), "minDecided": MIN_DECIDED,
                      "minDecidedByLane": dict(MIN_DECIDED_BY_LANE), "maxWouldBeAutomaticErrors": MAX_AUTOMATIC_ERRORS},
        "live": section(outcomes, LIVE, names, known),
        "replay": section(outcomes, REPLAY, names, known),
        "pending": _pending(db, tenant_id),
        "notCounted": _not_counted(outcomes),
        "levels": levels.listing(db, tenant_id),
        "notice": NOTICE,
    }


def get_shadow_report(request: Request):
    person = _caller(request)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return report(db, person["tenant_id"])


def register(router, handlers):
    router.add_api_route("/api/agents/shadow/report", get_shadow_report, methods=["GET"])
