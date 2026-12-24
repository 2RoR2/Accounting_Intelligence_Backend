"""The evidence a lane needs before a local admin may switch it live (FIXES-17A2 item 8; plan 4.4 point 7).

A lane goes live only when people have decided enough of its own shadow proposals in this company (``needed``: 50, or 100
for small receipts) and decided **every one** of them as the lane would have. ``policy_store.set_lane`` asks here under
its locks; ``policy_store.view`` shows the same count, so a local admin sees what is missing.

- **Whose evidence.** The company's own, of its own kind (``levels.evidence_kind``): a real company counts live outcomes
  only, and a demo or UAT company counts its replay outcomes, labelled ``replay`` wherever they are shown.
- **A count starts** when the lane is switched from off to shadow (``evidenceSince`` in the lane's stored entry). Only
  proposals written since then count. Going from live to shadow does not start a new one. An entry stored before this
  rule has no start, so everything the lane ever proposed counts.
- **A disagreement** is an outcome where the person did something else, a posting or match that agreed and was undone
  later, or work the live lane did itself that was undone. One is enough to refuse. Only a new count clears it, and the
  number stays in the lane's entry (``earlierDisagreements``), the log and the shadow report.
- **The readers a count belongs to** (``evidenceReaders``), for a lane that checks ``model_unchanged``: the ones in use
  when the count began. A reader that came into use later has no evidence here, so the lane cannot go live, or be
  confirmed again, until a new count. A reader no longer in use is no reason to refuse. An entry stored before this rule
  uses the readers it names, those it was switched to shadow with.
- **A lane no outcome rule judges** (``jobs.outcomes.LANE_RULES``) cannot go live: nothing can show that it is right.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

MIN_DECIDED = 50
MIN_DECIDED_BY_LANE = {"receipt.small": 100}  # 4.5 condition (a)
READER_FACT = "model_unchanged"
LOCK = "agent_outcomes:"  # jobs.outcomes takes it to record: a disagreement being recorded is waited for, then seen

# Whether what was agreed, or done live, for the proposal ``a`` was undone after it was proposed. ``a.subject_id`` is the
# document, or the bank line; a live match's is the candidate.
_JOURNAL_REVERSED = """EXISTS (SELECT 1 FROM journal_headers j JOIN journal_headers rv ON rv.tenant_id=j.tenant_id
    AND rv.reversed_journal_id=j.id AND rv.created_at>=a.created_at WHERE j.tenant_id=a.tenant_id AND {source})"""
_BILL_UNDONE = _JOURNAL_REVERSED.format(source="j.source_type='document' AND j.source_id::text=a.subject_id")
_LINE = "s.tenant_id=a.tenant_id AND s.source_type='bank_import' AND s.source_id::text=a.subject_id"
_PAYMENT_UNDONE = _JOURNAL_REVERSED.format(
    source=f"j.source_type='settlement' AND j.source_id IN (SELECT s.id FROM settlements s WHERE {_LINE})")
_DECISION_REVERSED = """SELECT 1 FROM reconciliation_candidates c JOIN reconciliation_decisions d ON d.tenant_id=c.tenant_id
    AND d.candidate_id=c.id AND d.decision='reversed' AND d.confirmed_at>=a.created_at
    WHERE c.tenant_id=a.tenant_id AND {pair}"""
_ALLOCATION_REVERSED = """SELECT 1 FROM reconciliation_candidates c JOIN settlements s ON s.tenant_id=c.tenant_id
        AND s.source_type='bank_import' AND s.source_id=c.bank_transaction_id
    JOIN settlement_allocations l ON l.tenant_id=s.tenant_id AND l.settlement_id=s.id AND l.record_id=c.record_id
    JOIN settlement_allocations undo ON undo.tenant_id=l.tenant_id AND undo.reverses_allocation_id=l.id
        AND undo.created_at>=a.created_at
    WHERE c.tenant_id=a.tenant_id AND {pair}"""


def _match_undone(pair: str) -> str:
    return f"(EXISTS ({_DECISION_REVERSED.format(pair=pair)}) OR EXISTS ({_ALLOCATION_REVERSED.format(pair=pair)}))"


_PICKED = "c.bank_transaction_id::text=a.subject_id AND c.record_id::text=a.proposal#>>'{match,recordId}'"
_BANK, _PAYMENT, _BILLS = "bank.confirm_match", "bank.post_matched_payment", "bills.shadow_chain"
UNDONE = {_BILLS: _BILL_UNDONE, _BANK: _match_undone(_PICKED), _PAYMENT: _PAYMENT_UNDONE}
# The Bills agent writes its shadow chain in live mode too, so only the bank actions have rows of their own.
UNDONE_LIVE = {_BANK: _match_undone("c.id::text=a.subject_id"), _PAYMENT: _PAYMENT_UNDONE}


@dataclass(frozen=True)
class Evidence:
    """What one company's people have decided about one lane's proposals since its count began."""
    kind: str
    needed: int
    checked: int = 0
    disagreements: int = 0
    judged: bool = True  # an outcome rule exists for the lane
    new_readers: tuple[str, ...] = ()  # in use now, and not when the count began

    @property
    def missing(self) -> int:
        return max(0, self.needed - self.checked)

    @property
    def problem(self) -> str | None:
        """Why the lane may not go live, or None."""
        if not self.judged:
            return "no_outcome_rule"
        if self.disagreements:
            return "disagreement"
        if self.new_readers:
            return "new_reader"
        return "too_few_checked" if self.missing else None

    @property
    def message(self) -> str | None:
        return {
            None: None,
            "no_outcome_rule": "This lane cannot go live yet: nothing compares its work with what people decide.",
            "disagreement": f"This lane's work was changed or undone by a person in {self.disagreements} of its items. "
                            "Switch it off and then to shadow, with a note of the reason, to start a new count.",
            "new_reader": f"This lane has no evidence for a reader that came into use later ({', '.join(self.new_readers)}). "
                          "Switch it off and then to shadow to start a new count.",
            "too_few_checked": f"People have decided {self.checked} of the {self.needed} items this lane needs before "
                               "it can go live. Leave it in shadow until they have decided the rest.",
        }[self.problem]

    def stored(self) -> dict:
        """What the lane's entry and the audit row keep."""
        return {"kind": self.kind, "checked": self.checked, "needed": self.needed}


def lock(db, tenant_id) -> None:
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{LOCK}{tenant_id}",))


def _disagrees(detail: Mapping, undone: bool) -> bool:
    from services.agents.jobs import outcomes
    if detail.get("counted"):
        return undone or detail.get("agreed") is not True
    return undone and detail.get("notCounted") == outcomes.NOT_A_PERSON  # the agent did it, and it was undone


def checks_readers(lane: str) -> bool:
    from services.agents import lanes
    known = lanes.registry().get(lane)
    return known is not None and READER_FACT in known.facts


def count_readers(state: Mapping) -> list[str] | None:
    """The readers the lane's count belongs to, or None when its entry names none."""
    own = state.get("evidenceReaders")
    return state.get("readers") if own is None else own


def read(db, tenant_id, lane: str, state: Mapping, *, in_use: list[str], unrecorded: bool = False) -> Evidence:
    """The lane's count now. ``state`` is its stored entry; ``in_use``, the company's readers in use now. ``unrecorded``
    also reads what people have decided since the nightly job last ran, so a disagreement of today refuses the switch;
    it writes nothing."""
    from services.agents import levels
    from services.agents.jobs import outcomes
    kind, needed = levels.evidence_kind(db, tenant_id), MIN_DECIDED_BY_LANE.get(lane, MIN_DECIDED)
    action = {rule: name for name, rule in outcomes.RULES_BY_ACTION.items()}.get(outcomes.LANE_RULES.get(lane))
    if action is None:
        return Evidence(kind, needed, judged=False)
    values = {"t": tenant_id, "lane": lane, "action": action, "event": outcomes.EVENT, "kind": kind,
              "since": state.get("evidenceSince")}
    since = "(%(since)s::timestamptz IS NULL OR a.created_at>=%(since)s::timestamptz)"
    found = [(row["detail"], row["undone"]) for row in db.execute(f"""SELECT e.detail, {UNDONE[action]} AS undone
        FROM agent_action_events e JOIN agent_actions a ON a.id=e.action_id AND a.tenant_id=e.tenant_id
        WHERE e.tenant_id=%(t)s AND e.event_type=%(event)s AND a.mode='shadow' AND a.action=%(action)s AND {since}
          AND e.detail->>'evidence'=%(kind)s AND jsonb_exists(e.detail->'lanes', %(lane)s)""", values).fetchall()]
    if unrecorded:
        found += [(detail, False) for row, detail in outcomes.unrecorded(db, tenant_id, since=values["since"])
                  if row["action"] == action and detail["evidence"] == kind and lane in detail["lanes"]]
    checked = sum(1 for detail, _undone in found if detail.get("counted"))
    disagreements = sum(1 for detail, undone in found if _disagrees(detail, undone))
    if action in UNDONE_LIVE:
        disagreements += db.execute(f"""SELECT count(*) AS n FROM agent_actions a
            WHERE a.tenant_id=%(t)s AND a.mode='live' AND a.action=%(action)s AND a.lane=%(lane)s AND {since}
              AND EXISTS (SELECT 1 FROM agent_action_events e WHERE e.tenant_id=a.tenant_id AND e.action_id=a.id
                  AND e.event_type='executed') AND {UNDONE_LIVE[action]}""", values).fetchone()["n"]
    new, readers = (), count_readers(state)
    if checks_readers(lane) and (readers is not None or checked >= needed):  # else no count began: too few is the reason
        new = tuple(sorted(set(in_use) - set(readers or ())))
    return Evidence(kind, needed, checked, disagreements, new_readers=new)


def shown(found: Evidence, state: Mapping) -> dict:
    """The lane's evidence as the settings screen shows it."""
    earlier = int(state.get("earlierDisagreements") or 0)
    since = state.get("evidenceSince")
    disagreed = f"{earlier} earlier disagreement{'' if earlier == 1 else 's'}"
    return {"kind": found.kind, "checked": found.checked, "needed": found.needed, "missing": found.missing,
            "disagreements": found.disagreements, "ready": found.problem is None, "why": found.problem,
            "message": found.message, "since": since, "earlierDisagreements": earlier,
            "restarted": f"Restarted on {str(since)[:10]}, {disagreed}" if earlier else None,
            "restartNote": state.get("restartNote") if earlier else None}
