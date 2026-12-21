"""What the daily batch knows about each automatic item, and the risk rules that pick items (plan 5.10; AG-17,
docs/specs/AG-17.md).

An **item** is one tier 2 action an agent ran live (an ``executed`` event on a ``tier2``, ``live`` row of
``agent_actions``). ``history(db, tenant_id, until)`` reads every item of the company up to a moment, in the order
they ran, with what the rules need: the lane, the journal the action posted (``detail.result.journalId``) with its
date, amount and debit accounts, the document behind it and the channel it came in by (``documents.source_channel``),
and the party (the supplier of a document, or the description of a bank line).

``risk_rules(item, context)`` gives the codes of the rules that pick an item (5.10, part 1):

- ``full_review``: the lane is on full review after a flag (its next 20 items);
- ``lane_unknown``: the lane is not registered any more, so its limit and sample are unknown;
- ``first_of_party``: one of the first 5 items of that supplier, merchant or description in the lane;
- ``top_fifth_of_limit``: the amount is in the top fifth of the lane's limit (or the lane has a limit and the amount
  is unknown);
- ``new_account``: a debit account this party's automatic items never used before;
- ``amount_far_from_usual``: at least 3 earlier amounts for this party, and this one is more than twice or less
  than half their median (a proposal, to be tuned on replay data);
- ``payment_after_new_match``: a payment journal that follows a match an agent confirmed in a lane still in its
  first live items;
- ``message_sent``: every message;
- ``email_while_new``: while the lane is in its first live items, every item whose document arrived by email (5.15).

This module registers no lane fact (``FACTS`` is empty): the batch runs after the action, so nothing here can let an
action through. Every query filters by the company. An item whose party cannot be read is picked, never skipped.
"""
from __future__ import annotations

import re
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from services.agents import policy

FULL_REVIEW = "full_review"
LANE_UNKNOWN = "lane_unknown"
FIRST_OF_PARTY = "first_of_party"
PARTY_UNKNOWN = "party_unknown"
TOP_FIFTH = "top_fifth_of_limit"
NEW_ACCOUNT = "new_account"
AMOUNT_FAR = "amount_far_from_usual"
PAYMENT_AFTER_NEW_MATCH = "payment_after_new_match"
MESSAGE_SENT = "message_sent"
EMAIL_WHILE_NEW = "email_while_new"
RULES = (FULL_REVIEW, LANE_UNKNOWN, FIRST_OF_PARTY, PARTY_UNKNOWN, TOP_FIFTH, NEW_ACCOUNT, AMOUNT_FAR,
         PAYMENT_AFTER_NEW_MATCH, MESSAGE_SENT, EMAIL_WHILE_NEW)

FIRST_PARTY_ITEMS = 5  # 5.10: the first 5 items of a supplier, merchant or description in a lane
TOP_SHARE = Decimal("0.80")  # the top fifth of the lane's limit
USUAL_MIN_HISTORY = 3  # proposals: at least 3 earlier amounts, and a factor of 2 either side of their median
USUAL_FACTOR = Decimal(2)
UUID_TEXT = r"^[0-9a-fA-F-]{36}$"
ZONE = "Asia/Kuala_Lumpur"  # the company day, as policy_store.ZONE

FACTS: Mapping = {}  # no lane fact: see the module docstring


@dataclass
class Item:
    action_id: str
    seq: int
    action: str
    lane: str | None
    subject_type: str | None
    subject_id: str | None
    executed_at: datetime
    day: date
    journal_id: str | None = None
    journal_date: date | None = None
    amount: Decimal | None = None
    accounts: tuple[str, ...] = ()
    document_id: str | None = None
    source_channel: str | None = None
    party: str | None = None
    bank_transaction_id: str | None = None
    lane_position: int = 0  # 1 for the lane's first live item
    party_position: int = 0  # 1 for the party's first item in the lane
    earlier_amounts: list = field(default_factory=list)  # this party's earlier amounts, every lane
    earlier_accounts: set = field(default_factory=set)  # this party's earlier debit accounts, every lane

    def json(self) -> dict:
        return {"actionId": self.action_id, "seq": self.seq, "action": self.action, "lane": self.lane,
                "subject": {"type": self.subject_type, "id": self.subject_id} if self.subject_type else None,
                "executedAt": self.executed_at.isoformat(), "journalId": self.journal_id,
                "journalDate": self.journal_date.isoformat() if self.journal_date else None,
                "amount": policy.money_text(self.amount), "documentId": self.document_id,
                "sourceChannel": self.source_channel, "lanePosition": self.lane_position}


def _party_name(text: str | None) -> str | None:
    words = re.sub(r"[^a-z ]", " ", (text or "").lower()).split()
    return " ".join(words) or None


def history(db, tenant_id, until: datetime) -> list[Item]:
    """Every live tier 2 item the company's agents ran up to ``until``, in the order they ran."""
    rows = db.execute(f"""
        SELECT a.id, a.seq, a.action, a.lane, a.subject_type, a.subject_id, e.created_at AS executed_at,
               (e.created_at AT TIME ZONE %(zone)s)::date AS day,
               CASE WHEN e.detail->'result'->>'journalId' ~ '{UUID_TEXT}'
                    THEN (e.detail->'result'->>'journalId')::uuid END AS journal_id
        FROM agent_action_events e
        JOIN agent_actions a ON a.id = e.action_id AND a.tenant_id = e.tenant_id
        WHERE e.tenant_id = %(tenant)s AND e.event_type = 'executed' AND a.tier = 'tier2' AND a.mode = 'live'
          AND e.created_at <= %(until)s
        ORDER BY e.seq""", {"zone": ZONE, "tenant": tenant_id, "until": until}).fetchall()
    items = [Item(action_id=str(row["id"]), seq=row["seq"], action=row["action"], lane=row["lane"],
                  subject_type=row["subject_type"], subject_id=row["subject_id"], executed_at=row["executed_at"],
                  day=row["day"], journal_id=str(row["journal_id"]) if row["journal_id"] else None) for row in rows]
    _journals(db, tenant_id, items)
    _documents(db, tenant_id, items)
    _bank_lines(db, tenant_id, items)
    _positions(items)
    return items


def _journals(db, tenant_id, items: Sequence[Item]) -> None:
    ids = sorted({item.journal_id for item in items if item.journal_id})
    if not ids:
        return
    rows = db.execute("""SELECT j.id, j.journal_date, j.source_type, j.source_id,
            COALESCE(sum(l.debit), 0) AS amount,
            COALESCE(array_agg(l.account_id::text ORDER BY l.line_number) FILTER (WHERE l.debit > 0), '{}') AS accounts
        FROM journal_headers j LEFT JOIN journal_lines l ON l.journal_id = j.id AND l.tenant_id = j.tenant_id
        WHERE j.tenant_id = %s AND j.id = ANY(%s::uuid[])
        GROUP BY j.id""", (tenant_id, ids)).fetchall()
    found = {str(row["id"]): row for row in rows}
    for item in items:
        row = found.get(item.journal_id or "")
        if row is None:
            continue
        item.journal_date, item.amount = row["journal_date"], policy.money(row["amount"])
        item.accounts = tuple(row["accounts"] or ())
        if row["source_type"] == "document" and row["source_id"] and item.document_id is None:
            item.document_id = str(row["source_id"])


def _documents(db, tenant_id, items: Sequence[Item]) -> None:
    for item in items:
        if item.subject_type == "document" and item.subject_id:
            item.document_id = item.subject_id
    ids = sorted({item.document_id for item in items
                  if item.document_id and re.fullmatch(UUID_TEXT, item.document_id)})
    if not ids:
        return
    rows = db.execute("""SELECT d.id, d.source_channel, r.vendor_id, r.supplier_name
        FROM documents d
        LEFT JOIN standardised_records r ON r.document_id = d.id AND r.tenant_id = d.tenant_id AND r.is_current
        WHERE d.tenant_id = %s AND d.id = ANY(%s::uuid[])""", (tenant_id, ids)).fetchall()
    found = {str(row["id"]): row for row in rows}
    for item in items:
        row = found.get(item.document_id or "")
        if row is None:
            continue
        item.source_channel = row["source_channel"]
        if row["vendor_id"]:
            item.party = f"supplier:{row['vendor_id']}"
        elif _party_name(row["supplier_name"]):
            item.party = f"name:{_party_name(row['supplier_name'])}"


def _bank_lines(db, tenant_id, items: Sequence[Item]) -> None:
    ids = sorted({item.subject_id for item in items if item.subject_type == "bank_transaction"
                  and item.subject_id and re.fullmatch(UUID_TEXT, item.subject_id)})
    if not ids:
        return
    rows = db.execute("SELECT id, description FROM bank_transactions WHERE tenant_id=%s AND id = ANY(%s::uuid[])",
                      (tenant_id, ids)).fetchall()
    found = {str(row["id"]): row["description"] for row in rows}
    for item in items:
        if item.subject_type == "bank_transaction":
            item.bank_transaction_id = item.subject_id
            name = _party_name(found.get(item.subject_id or ""))
            if name and item.party is None:
                item.party = f"bank:{name}"


def _positions(items: Sequence[Item]) -> None:
    by_lane: dict[str, int] = {}
    by_party_lane: dict[tuple[str, str], int] = {}
    amounts: dict[str, list] = {}
    accounts: dict[str, set] = {}
    for item in items:
        lane = item.lane or ""
        by_lane[lane] = by_lane.get(lane, 0) + 1
        item.lane_position = by_lane[lane]
        if item.party:
            key = (lane, item.party)
            by_party_lane[key] = by_party_lane.get(key, 0) + 1
            item.party_position = by_party_lane[key]
            item.earlier_amounts = list(amounts.get(item.party, []))
            item.earlier_accounts = set(accounts.get(item.party, set()))
            if item.amount is not None:
                amounts.setdefault(item.party, []).append(item.amount)
            accounts.setdefault(item.party, set()).update(item.accounts)


def new_lane_matches(db, tenant_id, start_items: Mapping[str, int], default_items: int) -> set[str]:
    """Bank lines whose match an agent confirmed live in a lane that was still in its first live items (5.10: every
    payment journal that follows such a match is picked). ``start_items`` maps a lane to its count of first items."""
    rows = db.execute("""SELECT a.lane, c.bank_transaction_id
        FROM agent_action_events e
        JOIN agent_actions a ON a.id = e.action_id AND a.tenant_id = e.tenant_id
        JOIN reconciliation_candidates c ON c.tenant_id = a.tenant_id AND c.id::text = a.subject_id
        WHERE e.tenant_id = %s AND e.event_type = 'executed' AND a.mode = 'live' AND a.action = 'bank.confirm_match'
          AND a.lane IS NOT NULL AND a.subject_type = 'reconciliation_candidate'
        ORDER BY e.seq""", (tenant_id,)).fetchall()
    seen: dict[str, int] = {}
    found: set[str] = set()
    for row in rows:
        seen[row["lane"]] = seen.get(row["lane"], 0) + 1
        if seen[row["lane"]] <= start_items.get(row["lane"], default_items):
            found.add(str(row["bank_transaction_id"]))
    return found


@dataclass(frozen=True)
class RuleContext:
    lane: object  # the registered Lane, or None when the lane is no longer registered
    limit: Decimal | None  # the lane's limit at today's figures, or None for a lane with no limit
    start_items: int  # how many live items count as the lane's first
    full_review: bool  # the lane is on full review and this item ran after the flag
    new_matches: frozenset = frozenset()  # bank lines matched by an agent in a lane still new


def risk_rules(item: Item, ctx: RuleContext) -> list[str]:
    """The codes of the rules that pick this item, in the order of ``RULES``. Empty: it goes to the random draw."""
    found = []
    new_lane = item.lane_position <= ctx.start_items
    if ctx.full_review:
        found.append(FULL_REVIEW)
    if ctx.lane is None:
        found.append(LANE_UNKNOWN)
    if item.party is None:
        found.append(PARTY_UNKNOWN)
    elif item.party_position <= FIRST_PARTY_ITEMS:
        found.append(FIRST_OF_PARTY)
    if ctx.limit is not None and (item.amount is None or item.amount > ctx.limit * TOP_SHARE):
        found.append(TOP_FIFTH)
    if item.party is not None and any(account not in item.earlier_accounts for account in item.accounts) \
            and item.party_position > 1:
        found.append(NEW_ACCOUNT)
    if item.amount is not None and len(item.earlier_amounts) >= USUAL_MIN_HISTORY:
        usual = Decimal(statistics.median(item.earlier_amounts))
        if usual > 0 and (item.amount > usual * USUAL_FACTOR or item.amount * USUAL_FACTOR < usual):
            found.append(AMOUNT_FAR)
    if item.action == "bank.post_matched_payment" and item.bank_transaction_id in ctx.new_matches:
        found.append(PAYMENT_AFTER_NEW_MATCH)
    if item.action.startswith("message."):
        found.append(MESSAGE_SENT)
    if new_lane and item.source_channel == "email":
        found.append(EMAIL_WHILE_NEW)
    return [rule for rule in RULES if rule in found]
