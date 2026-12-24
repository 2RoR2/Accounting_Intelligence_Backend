"""SEC-06: the bank-detail change hold (docs/specs/SEC-06.md).

A bill whose printed payee account differs from the one on that supplier's earlier approved bills is not approved on
the document alone. The finding is Fraud Shield's own check, ``fraud.detect_bank_change``, read unchanged; this module
decides what follows from it:

- ``require_clear`` runs inside every approval, under the document's lock. It refuses with a reason code and the
  request ID. Only a call-back recorded for this document and this account, whose newest result is ``confirmed``,
  lifts the hold, and only for a person: an agent never approves or posts such a bill, whatever the call-back or the
  company's switch says.
- ``record_call_back`` takes the number as a row of ``supplier_phone_log`` that was on file before the document
  arrived. No caller can hand in a number as text.
- ``set_hold`` is the company's switch. No row means the hold is on. A bill approved while it is off leaves an audit row.

FIXES-18E: a bill whose account could not be compared is "not known", never "same". A person reads a plain line and may
approve; ``require_clear`` returns what was read, and the approval stores it (``store_reading``).

The account is stored as a one-way key and its last four digits. No model is used, and ``AI_ASSIST`` is not read.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from services.agents.config import AGENT_ROLE
from services.controls import payee_accounts
from services.controls.payee_accounts import account_key as _account_key
from services.insights import fraud

HELD = "PAYEE_ACCOUNT_HELD"
NOT_CHECKED = "PAYEE_CHECK_UNAVAILABLE"
CODES = frozenset({HELD, NOT_CHECKED})

CONFIRMED = "confirmed"
RESULTS = (CONFIRMED, "not_confirmed", "no_answer")
RECORD_ROLES = frozenset({"accountant", "local_admin"})
SWITCH_ROLES = frozenset({"local_admin"})
MIN_PHONE_DIGITS = 6

# audit_logs actions; the resource is the document's id (the switch: the company's id).
CALLED, LIFTED, NOT_HELD = "payee_call_back.recorded", "payee_hold.lifted", "payee_hold.approved_while_off"
SWITCHED_ON, SWITCHED_OFF = "payee_hold.switched_on", "payee_hold.switched_off"

HELD_MESSAGE = ("The bank account on this bill (ending {last4}) is not the one on this supplier's approved bills. "
                "Call the supplier on a number that was already on file, and record the call before approving.")
NOT_CHECKED_MESSAGE = "The bank account on this bill could not be compared with the supplier's earlier bills."


class PayeeRefusal(Exception):
    def __init__(self, status: int, code: str, message: str, *, why: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.why = status, code, message, why


class NotChecked(Exception):
    """Fraud Shield did not include the document (beyond its cap), so nothing is known about its account."""


@dataclass(frozen=True)
class Finding:
    """A changed account on one document. ``account_key`` ties a call-back to this company, supplier and account."""
    flag: dict
    supplier: str
    account_key: str
    account_last4: str


# ------------------------------------------------------------------------------------------------ the check

def _context(db, tenant_id) -> fraud.Context:
    # Read as a local admin reads it: every document of the company that is not set aside.
    return fraud.load_documents(db, {"tenant_id": tenant_id, "role": "local_admin", "id": None})


def _finding(tenant_id, doc: fraud.Doc, ctx: fraud.Context) -> Finding | None:
    flags = fraud.detect_bank_change(doc, ctx)
    if not flags:
        return None
    digits = fraud.digits_only(ctx.account(doc))
    return Finding(flags[0], doc.counterparty or "", _account_key(tenant_id, doc.party_key, digits), digits[-4:])


def _included(db, tenant_id, document_id) -> tuple[fraud.Doc, fraud.Context]:
    """The document among its company's. Raises ``NotChecked`` when Fraud Shield did not include it."""
    ctx = _context(db, tenant_id)
    doc = ctx.by_id.get(str(document_id))
    if doc is None:
        raise NotChecked(str(document_id))
    return doc, ctx


def find_change(db, tenant_id, document_id) -> Finding | None:
    """The changed account on this document, or None. Raises ``NotChecked`` when the check could not include it."""
    return _finding(tenant_id, *_included(db, tenant_id, document_id))


def compare(db, tenant_id, document_id) -> fraud.Comparison:
    """Same, changed or not known (FIXES-18E). Raises ``NotChecked`` when the check could not include the document."""
    return fraud.compare_account(*_included(db, tenant_id, document_id))


def _latest(db, tenant_id, document_id, account_key: str) -> Mapping | None:
    return db.execute("""SELECT * FROM payee_call_backs WHERE tenant_id=%s AND document_id=%s AND account_key=%s
        ORDER BY seq DESC LIMIT 1""", (tenant_id, str(document_id), account_key)).fetchone()


def _refuse(code: str, message: str, why: str):
    import main  # late: main imports the registry of every route
    from security.refusals import refuse
    return refuse(main.current_request(), 409, code, message, why=why)


def require_clear(db, actor: Mapping, document: Mapping) -> payee_accounts.Reading | None:
    """Refuse the approval of a bill with a changed account. The caller holds the document's row lock, as recording a
    call-back does, so the two never overlap. Returns the account that was read, for ``store_reading``; None for a
    document that is not a supplier's."""
    if document["category"] != "accounts_payable":
        return None
    tenant_id = actor["tenant_id"]
    # One payee check at a time per company, held until the approval commits. Without it, two first bills of one
    # supplier with different accounts, approved at the same moment, would each see no earlier bill.
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{payee_accounts.LOCK}{tenant_id}",))
    finding, code, read = None, NOT_CHECKED, payee_accounts.Reading("")
    try:
        doc, ctx = _included(db, tenant_id, document["id"])
        read = fraud.reading(doc, ctx)
        finding = _finding(tenant_id, doc, ctx)
        if finding is None:
            return read
        code = HELD
    except NotChecked:
        pass
    detail = {"code": code, "accountLast4": finding.account_last4 if finding else None}
    if actor.get("role") != AGENT_ROLE:
        if not hold_state(db, tenant_id)["enabled"]:
            _audit(db, actor, NOT_HELD, document["id"], detail)
            return read
        call = _latest(db, tenant_id, document["id"], finding.account_key) if finding else None
        if call and call["result"] == CONFIRMED:
            _audit(db, actor, LIFTED, document["id"], {**detail, "callBackId": str(call["id"])})
            return read
    message = HELD_MESSAGE.format(last4=finding.account_last4) if finding else NOT_CHECKED_MESSAGE
    raise _refuse(code, message, why=f"payee_check document={document['id']} actor_role={actor.get('role')}")


def store_reading(db, actor: Mapping, document: Mapping, read: payee_accounts.Reading | None) -> None:
    """Store what ``require_clear`` read, in the approval's transaction: both are saved or neither."""
    if read is not None:
        payee_accounts.store(db, actor, document["id"], document["content_revision"], read)


# ------------------------------------------------------------------------------------------------ the call-back

def received_at(db, tenant_id, document_id) -> datetime:
    """When the document first reached the company: the earliest upload of the same file, or the email that carried
    it. An email held for days, or a file uploaded again, does not make a newer number count as one on file."""
    return db.execute("""SELECT LEAST(
            (SELECT min(o.uploaded_at) FROM documents o WHERE o.tenant_id=d.tenant_id
                AND (o.id=d.id OR o.file_hash_sha256=d.file_hash_sha256)),
            (SELECT min(m.received_at) FROM inbound_attachments a
                JOIN inbound_messages m ON m.id=a.message_id AND m.tenant_id=a.tenant_id
                WHERE a.tenant_id=d.tenant_id AND (a.document_id=d.id OR a.sha256=d.file_hash_sha256))) AS at
        FROM documents d WHERE d.id=%s AND d.tenant_id=%s""", (str(document_id), tenant_id)).fetchone()["at"]


def numbers_on_file(db, tenant_id, supplier: str, before: datetime) -> list[dict]:
    """The supplier's phone numbers as they stood just before ``before``: the newest logged number of the supplier and
    of each of its contacts. The supplier is found as saving a bill to records finds it."""
    from services.review.account_suggestions import match_supplier
    vendor = match_supplier(db, tenant_id, supplier)
    if not vendor:
        return []
    rows = db.execute("""SELECT DISTINCT ON (source_id) id, source, contact_name, phone, valid_from
        FROM supplier_phone_log WHERE tenant_id=%s AND vendor_id=%s AND valid_from < %s
        ORDER BY source_id, seq DESC""", (tenant_id, vendor["id"], before)).fetchall()
    return [dict(row) for row in rows if len(fraud.digits_only(row["phone"])) >= MIN_PHONE_DIGITS]


def record_call_back(db, person: Mapping, document: Mapping, *, number_id, called_at: datetime, answered_by: str | None,
                     result: str, content_revision: int, account_last4: str, request: str | None = None) -> dict:
    """Record one call. ``document`` is the locked row. The caller states the revision and the account's last four
    digits they asked about, so a call about one account is never stored against another."""
    tenant_id = person["tenant_id"]
    if person.get("role") not in RECORD_ROLES:
        raise PayeeRefusal(403, "AGENT_POLICY_ROLE", "Only the company's own people record a call-back.", why="record_role")
    try:
        finding = find_change(db, tenant_id, document["id"])
    except NotChecked:
        raise PayeeRefusal(409, NOT_CHECKED, NOT_CHECKED_MESSAGE, why="beyond_cap") from None
    if finding is None or document["status"] in fraud.APPROVED_STATUSES:
        raise PayeeRefusal(409, "PAYEE_NOT_HELD", "This document is not held for a bank account change.",
                           why=f"status:{document['status']}")
    if content_revision != document["content_revision"] or account_last4 != finding.account_last4:
        raise PayeeRefusal(409, "PAYEE_DOCUMENT_CHANGED",
                           "The document changed. Refresh it and check the account before recording the call.",
                           why="revision_or_account")
    arrived = received_at(db, tenant_id, document["id"])
    if not any(str(row["id"]) == str(number_id) for row in numbers_on_file(db, tenant_id, finding.supplier, arrived)):
        raise PayeeRefusal(422, "PAYEE_NUMBER_NOT_ON_FILE",
                           "Choose a number that was on file for this supplier before the document arrived.",
                           why="number_not_listed")
    now = db.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    if not arrived < called_at <= now:
        raise PayeeRefusal(422, "PAYEE_CALL_TIME", "The call must be after the document arrived and not in the future.",
                           why="called_at")
    answered_by = (answered_by or "").strip() or None
    if (result == "no_answer") != (answered_by is None):
        raise PayeeRefusal(422, "PAYEE_ANSWERED_BY", "Say who answered, or record that nobody did.", why="answered_by")
    row = db.execute("""INSERT INTO payee_call_backs(tenant_id,document_id,content_revision,account_key,account_last4,
            supplier_name,document_received_at,called_by,number_id,number_used,called_at,answered_by,result)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'',%s,%s,%s) RETURNING *""",
                     (tenant_id, document["id"], content_revision, finding.account_key, finding.account_last4,
                      finding.supplier, arrived, person["id"], str(number_id), called_at, answered_by, result)).fetchone()
    _audit(db, person, CALLED, document["id"], {"callBackId": str(row["id"]), "result": result,
                                                "accountLast4": finding.account_last4, "requestId": request or "-"})
    return call_back_json({**row, "caller_name": person.get("name")})


def call_back_json(row: Mapping) -> dict:
    return {"id": str(row["id"]), "documentId": str(row["document_id"]), "contentRevision": row["content_revision"],
            "accountLast4": row["account_last4"], "supplier": row["supplier_name"], "calledBy": str(row["called_by"]),
            "calledByName": row.get("caller_name"), "numberUsed": row["number_used"],
            "calledAt": row["called_at"].isoformat(), "answeredBy": row["answered_by"], "result": row["result"],
            "recordedAt": row["created_at"].isoformat()}


def document_state(db, tenant_id, document: Mapping) -> dict:
    """What a person needs before calling: the finding, the numbers they may call and the calls made so far."""
    finding, included, answer, notice = None, True, payee_accounts.NOT_KNOWN, None
    try:
        doc, ctx = _included(db, tenant_id, document["id"])
        finding = _finding(tenant_id, doc, ctx)
        answer, notice = fraud.compare_account(doc, ctx).answer, fraud.account_notice(doc, ctx)
    except NotChecked:
        included = False
    calls = db.execute("""SELECT c.*, u.name AS caller_name FROM payee_call_backs c
        JOIN users u ON u.id=c.called_by AND u.tenant_id=c.tenant_id
        WHERE c.tenant_id=%s AND c.document_id=%s ORDER BY c.seq DESC""", (tenant_id, document["id"])).fetchall()
    enabled = hold_state(db, tenant_id)["enabled"]
    latest = _latest(db, tenant_id, document["id"], finding.account_key) if finding else None
    lifted = bool(latest and latest["result"] == CONFIRMED)
    open_ = document["status"] not in fraud.APPROVED_STATUSES
    numbers = (numbers_on_file(db, tenant_id, finding.supplier, received_at(db, tenant_id, document["id"]))
               if finding and open_ else [])
    return {"documentId": str(document["id"]), "contentRevision": document["content_revision"], "accountCheck": answer,
            "checked": answer != payee_accounts.NOT_KNOWN, "notice": notice,
            "accountChanged": finding is not None, "accountLast4": finding.account_last4 if finding else None,
            "flag": finding.flag if finding else None, "holdEnabled": enabled,
            "held": open_ and enabled and not lifted and (finding is not None or not included),
            "numbers": [{"id": str(row["id"]), "name": row["contact_name"], "phone": row["phone"],
                         "onFileSince": row["valid_from"].isoformat()} for row in numbers],
            "callBacks": [call_back_json(row) for row in calls]}


# ------------------------------------------------------------------------------------------------ the switch

def hold_state(db, tenant_id) -> dict:
    row = db.execute("""SELECT s.enabled, s.reason, s.created_at, u.name FROM payee_hold_switches s
        JOIN users u ON u.id=s.actor_id AND u.tenant_id=s.tenant_id
        WHERE s.tenant_id=%s ORDER BY s.seq DESC LIMIT 1""", (tenant_id,)).fetchone()
    if row is None:
        return {"enabled": True, "reason": None, "changedBy": None, "changedAt": None}
    return {"enabled": row["enabled"], "reason": row["reason"], "changedBy": row["name"],
            "changedAt": row["created_at"].isoformat()}


def set_hold(db, person: Mapping, enabled: bool, reason: str, request: str | None = None) -> dict:
    tenant_id, reason = person["tenant_id"], (reason or "").strip()
    if person.get("role") not in SWITCH_ROLES:
        raise PayeeRefusal(403, "AGENT_POLICY_ROLE", "Only a local administrator switches the hold.", why="switch_role")
    if not reason:
        raise PayeeRefusal(422, "PAYEE_INVALID", "Give a reason.", why="reason_missing")
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{payee_accounts.LOCK}{tenant_id}",))
    if hold_state(db, tenant_id)["enabled"] == enabled:
        raise PayeeRefusal(409, "PAYEE_HOLD_UNCHANGED", f"The hold is already {'on' if enabled else 'off'}.",
                           why="no_change")
    db.execute("INSERT INTO payee_hold_switches(tenant_id,enabled,reason,actor_id) VALUES (%s,%s,%s,%s)",
               (tenant_id, enabled, reason, person["id"]))
    _audit(db, person, SWITCHED_ON if enabled else SWITCHED_OFF, tenant_id,
           {"reason": reason, "requestId": request or "-"})
    return hold_state(db, tenant_id)


# ------------------------------------------------------------------------------------------------ the call-back rate

def report(db, tenant_id, days: int) -> dict:
    """How often the call was made, over the bills received in the last ``days`` days. A bill counts when it is not
    approved yet and its account is flagged, when it has a call-back, or when it was approved while the hold was off.
    The flag alone is not read for an approved bill: it compares with every approved bill, later ones included, so
    approving a new account would make the supplier's older bills look changed."""
    recent = {str(row["id"]): row["status"] for row in db.execute(
        """SELECT id, status FROM documents WHERE tenant_id=%s AND category='accounts_payable'
           AND uploaded_at >= now() - make_interval(days => %s)""", (tenant_id, days)).fetchall()}
    ctx = _context(db, tenant_id)
    flagged = {doc.id for doc in ctx.docs if doc.id in recent and not doc.approved and fraud.detect_bank_change(doc, ctx)}
    results = {str(row["document_id"]): row["result"] for row in db.execute(
        """SELECT DISTINCT ON (document_id) document_id, result FROM payee_call_backs WHERE tenant_id=%s
           ORDER BY document_id, seq DESC""", (tenant_id,)).fetchall() if str(row["document_id"]) in recent}
    off = {row["resource"] for row in db.execute(
        "SELECT resource FROM audit_logs WHERE tenant_id=%s AND action=%s AND details::jsonb->>'code'=%s",
        (tenant_id, NOT_HELD, HELD)).fetchall()} & recent.keys()
    changed = flagged | results.keys() | off
    return {"days": days, "changedAccountBills": len(changed), "calledBack": len(results),
            "callBackRate": round(len(results) / len(changed), 4) if changed else None,
            "latestResults": {name: sum(value == name for value in results.values()) for name in RESULTS},
            "approvedWithoutConfirmedCall": sum(recent[item] in fraud.APPROVED_STATUSES
                                                and results.get(item) != CONFIRMED for item in changed),
            "hold": hold_state(db, tenant_id)}


def _audit(db, user: Mapping, action: str, resource, details: Mapping) -> None:
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
        VALUES (%s,%s,%s,%s,%s,%s,%s)""", (user["tenant_id"], user["id"], user.get("name") or "Workspace user",
                                         user["role"], action, str(resource), json.dumps(details, sort_keys=True)))


def is_uuid(value) -> bool:
    try:
        return bool(uuid.UUID(str(value)))
    except ValueError:
        return False
