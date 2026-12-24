"""MAIL-02: what intake does with one parsed message, in the database (plan 5.15; docs/MAIL_INTAKE.md).

``receive`` reads the facts the checks need for the company the plus-tag names, runs ``checks.check``, records the
message and its attachments, and then:

- a trusted message's attachments are filed through ``receive_upload``, the function the upload route calls, with
  ``source_channel='email'``, the document type detected by reading (``kind=auto``), and as owner the sending user
  when the sender is one of the company's users, the Intake agent otherwise. After filing a document is an upload;
- a held message files nothing. The Intake agent proposes ``intake.release`` for it (a stored proposal, AG-04): an
  accountant or local admin of that company approves it (release) or rejects it, and the runner logs either under
  their name. ``reject`` below also runs ``intake.reject``, which drops the held files at once; a rejection made
  through the agent actions route drops them at the company's next message (``settle``);
- a message whose address names no company keeps no content: only a hash of its id, its size and the sender-check
  result, for the platform admin's count.

The body is stored as shortened plain text for the person who reviews a held message. It is never given to a model
and never written to the agent log; neither are the sender's address, the subject or the file names.

Each company's messages are read under one advisory lock (``pg_advisory_xact_lock``), so the caps and the repeat check
see every earlier message of that company. The company's agent log lock comes before it (``receive``, and an approval
that runs ``release``), so the two never wait for each other.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg import Rollback

from services.intake import checks, enabled
from services.intake.message import ParsedMessage

DEFAULT_ADDRESS = "intake@intake.world.test"   # a reserved test domain (RFC 6761): no real mailbox
COMPANY_TIME = ZoneInfo("Asia/Kuala_Lumpur")    # the day of the daily cap
AGENT_KEY = "intake"
CAP_HOLDS = ("attachment_cap", "daily_cap")
# A message counts as read once its sender passed the sender checks (checks.was_read).
READ_SQL = "(m.outcome IN ('filed', 'refused', 'duplicate') OR (m.outcome = 'held' AND m.reason = ANY(%s)))"


class IntakeOff(RuntimeError):
    """``AGENTS`` or ``MAIL_INTAKE`` is off: nothing is read."""


class IntakeRefusal(Exception):
    """A person's intake request was refused. ``status`` and ``code`` follow the API's refusals."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class Received:
    message_id: str | None          # the inbound_messages row
    decision: checks.Decision
    tenant_id: str | None = None
    proposal_id: str | None = None
    documents: list[str] = field(default_factory=list)
    jobs: list[str] = field(default_factory=list)     # to dispatch after the caller commits


# ------------------------------------------------------------------------------------------------ settings

def intake_address(environ: Mapping[str, str] | None = None) -> str:
    """``MAIL_INTAKE_ADDRESS``: the intake mailbox ``local@domain``; a company's address is ``local+CODE@domain``."""
    env = os.environ if environ is None else environ
    value = str(env.get("MAIL_INTAKE_ADDRESS") or DEFAULT_ADDRESS).strip().lower()
    local, at, domain = value.partition("@")
    if not at or not local or "+" in local or "@" in domain or "." not in domain:
        raise ValueError("MAIL_INTAKE_ADDRESS is one address, local@domain, with no plus-tag.")
    return value


def company_address(code: str, address: str) -> str:
    local, _, domain = address.partition("@")
    return f"{local}+{code}@{domain}"


def new_intake_code() -> str:
    return secrets.token_hex(8)   # 16 lower-case hex characters, like DATA-06's codes


def require_on() -> None:
    if not enabled():
        raise IntakeOff("Email intake is off (AGENTS and MAIL_INTAKE must both be on). Nothing was read.")


# ------------------------------------------------------------------------------------------------ the company

def ensure_address(db, tenant_id) -> dict:
    """The company's intake row, made on first use with a new code and the mode ``staff_only``."""
    db.execute("""INSERT INTO intake_addresses (tenant_id, intake_code) VALUES (%s, %s)
        ON CONFLICT (tenant_id) DO NOTHING""", (tenant_id, new_intake_code()))
    return dict(db.execute("SELECT tenant_id, intake_code, mode FROM intake_addresses WHERE tenant_id=%s",
                           (tenant_id,)).fetchone())


def find_company(db, tag: str | None) -> dict | None:
    if not tag:
        return None
    row = db.execute("""SELECT a.tenant_id, a.intake_code, a.mode FROM intake_addresses a
        JOIN tenants t ON t.id = a.tenant_id WHERE a.intake_code = %s""", (tag,)).fetchone()
    return dict(row) if row else None


def _lock_company(db, tenant_id) -> None:
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"mail_intake:{tenant_id}",))


def sender_user(db, tenant_id, address: str | None) -> dict | None:
    """The company's active user with this email whose role may upload, or None."""
    if not address:
        return None
    row = db.execute("""SELECT * FROM users WHERE tenant_id=%s AND status='active'
        AND role = ANY(%s) AND lower(btrim(email)) = %s ORDER BY created_at, id LIMIT 1""",
                     (tenant_id, sorted(checks.UPLOAD_ROLES), address)).fetchone()
    return dict(row) if row else None


def company_facts(db, row: Mapping, message: ParsedMessage) -> checks.Company:
    """The facts ``checks.check`` reads, limited to what this message could match."""
    tenant_id = row["tenant_id"]
    address = message.from_address
    uploaders = frozenset({address}) if address and sender_user(db, tenant_id, address) else frozenset()
    supplier = address and db.execute("""SELECT 1 FROM vendors WHERE tenant_id=%s AND is_active
        AND email IS NOT NULL AND lower(btrim(email)) = %s LIMIT 1""", (tenant_id, address)).fetchone()
    seen = db.execute(f"""SELECT 1 FROM inbound_messages m WHERE m.tenant_id=%s AND m.message_id=%s
        AND {READ_SQL} LIMIT 1""", (tenant_id, message.message_id, list(CAP_HOLDS))).fetchone()
    hashes = [a.sha256 for a in message.attachments if a.data]
    filed = db.execute("""SELECT DISTINCT file_hash_sha256 FROM documents
        WHERE tenant_id=%s AND file_hash_sha256 = ANY(%s)""", (tenant_id, hashes)).fetchall() if hashes else []
    day = message.received_at.astimezone(COMPANY_TIME).date()
    today = db.execute("""SELECT count(*) AS n FROM inbound_attachments a JOIN inbound_messages m ON m.id = a.message_id
        WHERE a.tenant_id=%s AND a.outcome='filed'
          AND (m.received_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date = %s""", (tenant_id, day)).fetchone()["n"]
    return checks.Company(
        intake_code=row["intake_code"], mode=row["mode"], uploaders=uploaders,
        suppliers=frozenset({address}) if address and supplier else frozenset(),
        seen_message_ids=frozenset({message.message_id}) if seen else frozenset(),
        filed_hashes=frozenset(r["file_hash_sha256"] for r in filed), filed_today=int(today))


def intake_agent(db, tenant_id) -> dict:
    from services.agents.principals import agent_actor

    return agent_actor(db, tenant_id, AGENT_KEY)


def replace_code(db, person: Mapping) -> str:
    """Give the person's company a new intake code (MAIL-03): the old address stops working when the caller commits.
    A message being filed holds the company's lock, so it is filed under the old code first or not at all. The audit
    row names who did it and never holds a code."""
    tenant_id = str(person["tenant_id"])
    _lock_company(db, tenant_id)
    ensure_address(db, tenant_id)
    code = new_intake_code()
    db.execute("UPDATE intake_addresses SET intake_code=%s, updated_at=now(), updated_by=%s WHERE tenant_id=%s",
               (code, person["id"], tenant_id))
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
        VALUES (%s,%s,%s,%s,'intake.code_replaced','intake_address',%s)""",
               (tenant_id, person["id"], person.get("name") or "Workspace user", person["role"], json.dumps({})))
    return code


def retry_failed(db, person: Mapping) -> int:
    """Have the company's messages that failed too often tried once more, on the mailbox's next run (FIXES-18C).

    Each gets one try, not a new set of them: its count goes to one below the limit, and a second request before that
    run finds nothing at the limit. The run handles it as any other message, under the mailbox's claim, so it is still
    filed once at most. Returns how many; the audit row holds that number and nothing of the messages."""
    from services.agents.jobs.mail_intake import MAX_FAILURES

    tenant_id = str(person["tenant_id"])
    count = db.execute("UPDATE mail_deferred SET attempts=%s, updated_at=now() WHERE tenant_id=%s AND attempts >= %s",
                       (MAX_FAILURES - 1, tenant_id, MAX_FAILURES)).rowcount
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
        VALUES (%s,%s,%s,%s,'intake.retry_requested','mail_deferred',%s)""",
               (tenant_id, person["id"], person.get("name") or "Workspace user", person["role"],
                json.dumps({"messages": count})))
    return count


# ------------------------------------------------------------------------------------------------ recording

def _insert_message(db, tenant_id, message: ParsedMessage, decision: checks.Decision, *, source: str,
                    sender: dict | None) -> str:
    if tenant_id is None:   # no company: no content kept, only a hash of the id
        hidden = "sha256:" + hashlib.sha256(message.message_id.encode()).hexdigest()
        return str(db.execute("""INSERT INTO inbound_messages (tenant_id, source, message_id, raw_sha256, size_bytes,
            sender_checks, outcome, reason, received_at) VALUES (NULL, %s, %s, %s, %s, %s, 'not_processed', %s, %s)
            RETURNING id""", (source, hidden, message.raw_sha256, message.size_bytes, message.sender_checks,
                              decision.reason, message.received_at)).fetchone()["id"])
    return str(db.execute("""INSERT INTO inbound_messages (tenant_id, source, message_id, raw_sha256, size_bytes,
        from_address, from_name, subject, body_text, sender_checks, intake_mode, sender_kind, sender_user_id, outcome,
        reason, received_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (tenant_id, source, message.message_id, message.raw_sha256, message.size_bytes, message.from_address,
         message.from_name, message.subject, message.body_text, message.sender_checks, decision.mode,
         decision.sender_kind, sender["id"] if sender else None, decision.outcome, decision.reason,
         message.received_at)).fetchone()["id"])


def _insert_attachment(db, tenant_id, message_row: str, attachment, part: checks.AttachmentDecision, *,
                       document_id=None, keep: bool = False) -> None:
    db.execute("""INSERT INTO inbound_attachments (tenant_id, message_id, position, filename, content_type, size_bytes,
        sha256, outcome, reason, file_check, document_id, content) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
               (tenant_id, message_row, attachment.position, attachment.filename, attachment.content_type,
                attachment.size, attachment.sha256 if attachment.data else None, part.outcome, part.reason,
                part.file_check, document_id, attachment.data if keep else None))


def file_one(db, owner: Mapping, filename: str, content_type: str, data: bytes) -> tuple[str, str | None, dict | None]:
    """File one attachment through the upload function, in the caller's transaction: (outcome, reason, document).
    The upload's own refusals become the attachment's outcome; any other error is raised."""
    from services.routes.documents import routes

    try:
        document = routes.receive_upload(owner, data, filename, content_type, "auto", "accounts_payable",
                                         source_channel="email", db=db)
    except HTTPException as exc:
        if exc.status_code == 409:
            return "duplicate", "same_file", None
        if exc.status_code == 413:
            return "refused", "too_large", None
        if exc.status_code == 422:
            return "refused", "not_a_document", None
        raise
    return "filed", None, document


def _owner(db, tenant_id, sender: dict | None) -> dict:
    return sender if sender else intake_agent(db, tenant_id)


# ------------------------------------------------------------------------------------------------ receiving

def _check_locked(db, named: Mapping, tag: str | None, message: ParsedMessage, limits: checks.Limits, address: str,
                  unread: bool) -> tuple[dict | None, checks.Decision | None]:
    """The company the tag names and the checks' decision, with the company's lock held until the transaction ends.

    A held message is also proposed in the company's agent log, whose lock comes first: an approval holds the log and
    then takes the company's lock (``release``). Whether a message is held is known only once it is checked, so it is
    checked under the company's lock, and when it is held that lock is given back (the savepoint is rolled back), both
    are taken in order and it is checked again. A trusted message never waits for the agents, nor they for its files."""
    from services.agents import ledger

    def look() -> tuple[dict | None, checks.Decision | None]:
        _lock_company(db, named["tenant_id"])
        row = find_company(db, tag)   # again under the lock: a code replaced meanwhile names no company (MAIL-03)
        if row is None:
            return None, None
        settle(db, str(row["tenant_id"]))
        decision = checks.check(message, company_facts(db, row, message), limits, intake_address=address)
        if unread:
            decision = checks.Decision("held", "message_too_large", decision.mode, decision.sender_kind)
        return row, decision

    with db.transaction() as looking:
        row, decision = look()
        if decision is None or decision.outcome != "held":
            return row, decision
        raise Rollback(looking)
    ledger.lock(db, named["tenant_id"])
    return look()


def receive(db, message: ParsedMessage, *, source: str = "folder", limits: checks.Limits | None = None,
            address: str | None = None, unread: bool = False) -> Received:
    """Check one message and record it, in the caller's transaction. The caller commits, then dispatches
    ``Received.jobs`` (``services.queue.attempts.dispatch_scheduled``).

    ``unread`` (MAIL-03): the message is over the size cap and only its headers were fetched, so it has no body and no
    attachments here. It is held (``message_too_large``) for a person, who can only reject it."""
    require_on()
    limits = limits or checks.limits_from_env()
    address = address or intake_address()
    tag = checks.plus_tag(message.recipients, address)
    named = find_company(db, tag)
    row, decision = _check_locked(db, named, tag, message, limits, address, unread) if named else (None, None)
    if row is None or decision is None:
        decision = checks.check(message, None, limits, intake_address=address)
        return Received(_insert_message(db, None, message, decision, source=source, sender=None), decision)
    tenant_id = str(row["tenant_id"])
    sender = sender_user(db, tenant_id, message.from_address) if decision.sender_kind == "staff" else None
    by_position = {a.position: a for a in message.attachments}
    result = Received(None, decision, tenant_id)

    if decision.outcome == "held":
        message_row = _insert_message(db, tenant_id, message, decision, source=source, sender=sender)
        for part in decision.attachments:   # only a file that is a document is kept, until a person decides
            attachment = by_position[part.position]
            _insert_attachment(db, tenant_id, message_row, attachment, part,
                               keep=part.file_check == "document" and bool(attachment.data))
        result.message_id = message_row
        result.proposal_id = _propose_release(db, tenant_id, message_row, decision)
        return result

    finals: list[checks.AttachmentDecision] = []
    filed: dict[int, dict] = {}
    for part in decision.attachments:
        if part.outcome != "filed":
            finals.append(part)
            continue
        attachment = by_position[part.position]
        outcome, reason, document = file_one(db, _owner(db, tenant_id, sender), attachment.filename,
                                             attachment.content_type, attachment.data)
        finals.append(checks.AttachmentDecision(part.position, part.filename, outcome, reason, part.file_check))
        if document:
            filed[part.position] = document
    if decision.attachments:
        outcome, reason = checks.message_outcome(tuple(finals))
        decision = checks.Decision(outcome, reason, decision.mode, decision.sender_kind, tuple(finals))
    message_row = _insert_message(db, tenant_id, message, decision, source=source, sender=sender)
    for part in finals:
        document = filed.get(part.position)
        _insert_attachment(db, tenant_id, message_row, by_position[part.position], part,
                           document_id=document["id"] if document else None)
    result.message_id, result.decision = message_row, decision
    result.documents = [d["id"] for d in filed.values()]
    result.jobs = [d["jobId"] for d in filed.values()]
    return result


# ------------------------------------------------------------------------------------------------ held messages

def _propose_release(db, tenant_id, message_row: str, decision: checks.Decision) -> str:
    from services.agents import runner

    agent = intake_agent(db, tenant_id)
    action = runner.propose(db, agent, "intake.release", {"messageId": message_row},
                            evidence={"reason": decision.reason, "attachments": len(decision.attachments)})
    db.execute("UPDATE inbound_messages SET proposal_id=%s WHERE id=%s AND tenant_id=%s",
               (action["id"], message_row, tenant_id))
    return str(action["id"])


def held_message(db, tenant_id, message_row, *, lock: bool = False) -> dict:
    """A held message of this company that no one has decided yet. Another company's message is not found."""
    row = db.execute("SELECT * FROM inbound_messages WHERE id=%s AND tenant_id=%s" + (" FOR UPDATE" if lock else ""),
                     (str(message_row), tenant_id)).fetchone()
    if not row:
        raise IntakeRefusal(404, "INTAKE_MESSAGE_NOT_FOUND", "Held message not found.")
    if row["outcome"] != "held" or row["decision"] is not None:
        raise IntakeRefusal(409, "INTAKE_MESSAGE_DECIDED", "This message is not waiting for a decision.")
    return dict(row)


def plan_release(db, tenant_id, message_row) -> tuple[dict, str]:
    """What a release would file, and its hash: the runner refuses an approval when the message has changed since
    the proposal. Counts only: no address, subject, body or file name goes into the agent log."""
    row = db.execute("SELECT id, reason, decision FROM inbound_messages WHERE id=%s AND tenant_id=%s",
                     (str(message_row), tenant_id)).fetchone()
    parts = db.execute("""SELECT position, sha256, (content IS NOT NULL) AS kept FROM inbound_attachments
        WHERE message_id=%s AND tenant_id=%s ORDER BY position""", (str(message_row), tenant_id)).fetchall() if row else []
    proposal = {"messageId": str(message_row), "found": bool(row), "reason": row["reason"] if row else None,
                "decided": bool(row and row["decision"]), "attachments": len(parts),
                "toFile": sum(1 for p in parts if p["kept"])}
    state = json.dumps({**proposal, "files": [[p["position"], p["sha256"], p["kept"]] for p in parts]}, sort_keys=True)
    return proposal, hashlib.sha256(state.encode()).hexdigest()


def release(db, actor: Mapping, message_row) -> dict:
    """``intake.release``: file a held message's kept files, as an approved upload. Run by the runner as the person
    who approved the Intake agent's proposal, so the release is logged under their name. Refused while intake is off:
    a held message's files are not read then either."""
    if not enabled():
        raise IntakeRefusal(409, "INTAKE_OFF", "Email intake is off; switch it on to release a held email.")
    tenant_id = str(actor["tenant_id"])
    _lock_company(db, tenant_id)
    row = held_message(db, tenant_id, message_row, lock=True)
    # The sending user owns the files only when the sender checks passed and the sender is a company user (a cap
    # held the message); otherwise the Intake agent does, as for any other sender.
    sender = None
    if row["sender_checks"] == "pass" and row["sender_kind"] == "staff" and row["sender_user_id"]:
        found = db.execute("SELECT * FROM users WHERE id=%s AND tenant_id=%s AND status='active' AND role = ANY(%s)",
                           (row["sender_user_id"], tenant_id, sorted(checks.UPLOAD_ROLES))).fetchone()
        sender = dict(found) if found else None
    owner = _owner(db, tenant_id, sender)
    documents, jobs = [], []
    parts = db.execute("SELECT * FROM inbound_attachments WHERE message_id=%s AND tenant_id=%s ORDER BY position",
                       (row["id"], tenant_id)).fetchall()
    for part in parts:
        document = None
        if part["content"] is None:   # not a document, or not read: what the attachment checks found
            check = part["file_check"] or "not_a_document"
            outcome, reason = ("skipped", "layout_image") if check == "layout_image" else ("refused", check)
        else:
            outcome, reason, document = file_one(db, owner, part["filename"], part["content_type"],
                                                 bytes(part["content"]))
        db.execute("""UPDATE inbound_attachments SET outcome=%s, reason=%s, document_id=%s, content=NULL
            WHERE id=%s AND tenant_id=%s""", (outcome, reason, document["id"] if document else None, part["id"],
                                              tenant_id))
        if document:
            documents.append(document["id"])
            jobs.append(document["jobId"])
    db.execute("""UPDATE inbound_messages SET decision='released', decided_by=%s, decided_at=now()
        WHERE id=%s AND tenant_id=%s""", (actor["id"], row["id"], tenant_id))
    # The documents' processing jobs are committed with the runner's transaction; the queue supervisor starts them.
    return {"messageId": str(row["id"]), "filed": len(documents), "documentIds": documents, "jobIds": jobs}


def reject_held(db, actor: Mapping, message_row) -> dict:
    """``intake.reject``: drop a held message's files and record the rejection. Nothing is filed."""
    tenant_id = str(actor["tenant_id"])
    row = held_message(db, tenant_id, message_row, lock=True)
    db.execute("UPDATE inbound_attachments SET content=NULL WHERE message_id=%s AND tenant_id=%s",
               (row["id"], tenant_id))
    db.execute("""UPDATE inbound_messages SET decision='rejected', decided_by=%s, decided_at=now()
        WHERE id=%s AND tenant_id=%s""", (actor["id"], row["id"], tenant_id))
    return {"messageId": str(row["id"]), "rejected": True}


def reject(db, person: Mapping, message_row, reason: str | None = None) -> dict:
    """A person rejects a held message: the Intake agent's proposal is rejected under their name (the runner checks
    the role, the company and that it is not their own proposal), then ``intake.reject`` drops the held files."""
    from services.agents import runner

    tenant_id = person.get("tenant_id")
    if not tenant_id or person.get("role") not in checks.UPLOAD_ROLES:
        raise IntakeRefusal(403, "INTAKE_ACTION_ROLE", "An accountant or local admin of the company decides.")
    with db.transaction():
        # Not locked here: the proposal's locks come before the message's row, as in an approval (LOCK_ORDER in
        # policy_store). ``reject_held`` locks the row and checks it again.
        row = held_message(db, str(tenant_id), message_row)
        if row["proposal_id"]:
            try:
                runner.decide(db, person, row["proposal_id"], "rejected", reason)
            except runner.RunnerRefusal:
                held_message(db, str(tenant_id), message_row)  # decided meanwhile: say so
                raise
        return act(db, person, "intake.reject", {"messageId": str(row["id"])})


def settle(db, tenant_id) -> int:
    """A held message whose release proposal was rejected (through the agent actions route) is rejected: its files
    are dropped and the person who rejected the proposal is recorded. Returns how many were settled."""
    rows = db.execute("""SELECT m.id, e.actor_id, e.created_at FROM inbound_messages m
        JOIN agent_action_events e ON e.action_id = m.proposal_id AND e.tenant_id = m.tenant_id
         AND e.event_type = 'rejected'
        WHERE m.tenant_id=%s AND m.outcome='held' AND m.decision IS NULL""", (tenant_id,)).fetchall()
    for row in rows:
        db.execute("UPDATE inbound_attachments SET content=NULL WHERE message_id=%s AND tenant_id=%s",
                   (row["id"], tenant_id))
        db.execute("""UPDATE inbound_messages SET decision='rejected', decided_by=%s, decided_at=%s
            WHERE id=%s AND tenant_id=%s""", (row["actor_id"], row["created_at"], row["id"], tenant_id))
    return len(rows)


# ------------------------------------------------------------------------------------------------ a person's own action

def act(db, person: Mapping, name: str, arguments: Mapping, *, fresh_code=None) -> dict:
    """A person's own intake action (``intake.set_mode``, ``intake.reject``), done at once and written to the agent
    log under their name: the action, with the person as its actor, and its ``executed`` event, in one transaction.
    It is not a proposal, so no one else approves it; only the action's roles may take it, in their own company.
    ``fresh_code(why)`` is the route's check of a fresh authenticator code, for ``set_mode``."""
    from pydantic import ValidationError

    from services.agents import ledger
    from services.agents.registry import default_registry

    action = default_registry().action(name)
    if action is None or not name.startswith("intake.") or name == "intake.release":
        raise IntakeRefusal(409, "INTAKE_ACTION_UNKNOWN", "This action is not available.")
    if person.get("role") not in action.roles or not person.get("id") or not person.get("tenant_id"):
        raise IntakeRefusal(403, "INTAKE_ACTION_ROLE", "Your role cannot take this action.")
    try:
        args = action.args.model_validate(dict(arguments))
    except ValidationError:
        raise IntakeRefusal(422, "INTAKE_ACTION_ARGUMENTS", "The action's arguments are not valid.") from None
    stored = ledger.canonical(args.model_dump(mode="json"))
    subject = (action.subject_type, str(action.subject(args))) if action.subject and action.subject_type else None
    from services.agents.runner import RunnerRefusal

    try:
        with db.transaction():   # a refusal leaves nothing behind, the logged action included
            # The mode asks for its code before the first write, so it is changed first and logged after.
            changed = set_mode(db, person, args.mode, fresh_code=fresh_code) if name == "intake.set_mode" else None
            row = ledger.append_action(db, person, action=name, effect_class=action.effect_class, tier="tier3",
                                       subject=subject, arguments=stored, reasons=["taken by a person"])
            result = changed or action.run(db, person, args)
            ledger.append_event(db, person, action_id=row["id"], event_type="executed",
                                detail={"result": ledger.mask_arguments(ledger.canonical(result))})
    except RunnerRefusal as exc:
        raise IntakeRefusal(exc.status, exc.code, exc.message) from None
    return {**result, "actionId": str(row["id"])}


MODE_WORDS = {"staff_only": "staff only", "staff_and_known_suppliers": "staff and known suppliers"}


def set_mode(db, actor: Mapping, mode: str, *, fresh_code=None) -> dict:
    """``intake.set_mode``: the company's intake mode, for the actor's own company.

    Accepting a kind of sender that the mode in force does not needs ``fresh_code(why)``, which refuses without a
    fresh authenticator code. A caller that supplies no check is refused: an approved proposal has none. Narrowing
    never asks. The mode is read under the company's lock, and the other admins are told only of a real change."""
    if mode not in checks.MODES:
        raise IntakeRefusal(422, "INTAKE_MODE_UNKNOWN", "Unknown intake mode.")
    from services.agents import ledger

    tenant_id = str(actor["tenant_id"])
    ledger.lock(db, tenant_id)  # the log's lock before the company's, as in ``receive`` and ``release``
    _lock_company(db, tenant_id)
    row = db.execute("SELECT mode FROM intake_addresses WHERE tenant_id=%s", (tenant_id,)).fetchone()
    before = row["mode"] if row else checks.DEFAULT_MODE
    if checks.widens(before, mode):
        if fresh_code is None:
            raise IntakeRefusal(403, "INTAKE_MODE_CODE_REQUIRED",
                                "Change this in the email intake settings, with a code from your authenticator app.")
        fresh_code("intake_mode_widened")
    ensure_address(db, tenant_id)
    if mode != before:
        db.execute("UPDATE intake_addresses SET mode=%s, updated_at=now(), updated_by=%s WHERE tenant_id=%s",
                   (mode, actor["id"], tenant_id))
        db.execute("""INSERT INTO notifications (tenant_id, user_id, type, title, message, resource)
            SELECT tenant_id, id, 'mail_intake', 'Who may send documents by email has changed', %s, NULL FROM users
            WHERE tenant_id=%s AND role='local_admin' AND status='active' AND id<>%s""",
                   (f"{actor.get('name') or 'An admin'} changed it from {MODE_WORDS[before]} to {MODE_WORDS[mode]}.",
                    tenant_id, actor["id"]))
    return {"mode": mode, "previousMode": before}
