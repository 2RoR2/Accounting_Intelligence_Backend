"""MAIL-03: read the intake mailbox (plan 5.15; docs/MAIL_INTAKE.md, docs/specs/MAIL-03.md). No model runs here.

The dispatcher queues this job once per company and hour, but one mailbox serves every company. So the first job to
get the mailbox's claim reads it for all of them, and the others find it read and end at once.

Each message goes through MAIL-02's checks and filing (``services.intake.filing.receive``). Filing it and moving the
mailbox's place past it are one transaction, held only by the worker that still has the claim: after a crash a message
is handled once or not at all, never twice. No transaction is open while the mailbox is read.

- A company that is stopped, or whose Intake agent is paused, or that is under a platform hold: its message is not
  handled. Its number is kept in ``mail_deferred`` and it is read once the stop is lifted.
- One message that fails is passed over and tried again on later runs, ``MAX_FAILURES`` times, so it never blocks
  the others.
- A message over the size cap: only its headers are read, and it is held for a person.
- The mailbox cannot be reached: the job fails with a reason code and is tried again (``RETRY`` apart at least).
- Documents come first. The run ends when a document starts to be read, and the documents it filed are started
  only once the mailbox is closed.
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from collections import Counter
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any

JOB_TYPE = "mail.intake"
AGENT = "intake"
EVERY = timedelta(hours=1)

CLAIM_LASTS = timedelta(minutes=15)   # renewed at each message
RETRY = timedelta(seconds=50)         # under the dispatcher's first back-off, so the failed job itself tries again
MAX_MESSAGES = 200                    # for one run; the next run goes on from there
MAX_SECONDS = 600
MAX_FAILURES = 5

log = logging.getLogger(__name__)


class Interrupted(RuntimeError):
    """The run ends early and the job is tried again. ``code`` goes on the job's row."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Claim:
    mailbox: str
    token: str


def _connect():
    from database.connection import connect
    return connect()


def _documents_running() -> bool:
    from services.agents import dispatcher
    return dispatcher.documents_running()


def READY() -> bool:
    """The schedule queues nothing until intake is on and set up: ``run`` would only say so on an empty row."""
    from services.intake import enabled, imap_source
    from services.queue.scope import queue_tenant_id

    if not enabled() or queue_tenant_id():
        return False
    try:
        return imap_source.settings() is not None
    except imap_source.MailboxError:
        return True  # a wrong address is a fault to show on the job's row


def run(job: dict) -> dict:
    from services.agents.dispatcher import period_start
    from services.intake import enabled, imap_source
    from services.queue.scope import queue_tenant_id

    if not enabled():
        return {"status": "off"}
    account = imap_source.settings()
    if account is None:
        return {"status": "not_set_up"}
    if queue_tenant_id():   # an API bound to one company must not take the other companies' mail
        return {"status": "one_company_only"}
    return poll(account, since=period_start(EVERY, datetime.now(UTC)))


# ------------------------------------------------------------------------------------------------ the claim

def _claim(db, mailbox: str, since: datetime) -> Claim | None:
    """The right to read the mailbox, or None: it was read in this period, it is being read, or it just failed."""
    db.execute("INSERT INTO mail_checkpoints (mailbox) VALUES (%s) ON CONFLICT DO NOTHING", (mailbox,))
    row = db.execute("""UPDATE mail_checkpoints SET claim_token = %s, claimed_at = clock_timestamp()
        WHERE mailbox = %s AND (claimed_at IS NULL OR claimed_at < clock_timestamp() - %s)
          AND (completed_at IS NULL OR completed_at < %s)
          AND (failed_at IS NULL OR failed_at < clock_timestamp() - %s)
        RETURNING claim_token""", (str(uuid.uuid4()), mailbox, CLAIM_LASTS, since, RETRY)).fetchone()
    return Claim(mailbox, str(row["claim_token"])) if row else None


def _keep(db, claim: Claim) -> dict:
    """Renew the claim and lock its row until the transaction ends. A worker that lost it writes nothing."""
    row = db.execute("""UPDATE mail_checkpoints SET claimed_at = clock_timestamp()
        WHERE mailbox = %s AND claim_token = %s RETURNING *""", (claim.mailbox, claim.token)).fetchone()
    if row is None:
        raise Interrupted("MAIL_INTAKE_CLAIM_LOST")
    return row


def _release(db, claim: Claim, *, completed: bool = False, error: str | None = None) -> None:
    db.execute("""UPDATE mail_checkpoints SET claim_token = NULL, claimed_at = NULL, last_error_code = %(error)s,
            completed_at = CASE WHEN %(completed)s THEN clock_timestamp() ELSE completed_at END,
            failed_at = CASE WHEN %(error)s::text IS NULL THEN NULL ELSE clock_timestamp() END
        WHERE mailbox = %(mailbox)s AND claim_token = %(token)s""",
               {"error": error, "completed": completed, "mailbox": claim.mailbox, "token": claim.token})


def _start(db, claim: Claim, uid_validity: int) -> tuple[int, list[int]]:
    """The last message handled, and the passed-over messages to try now."""
    row = _keep(db, claim)
    if row["uid_validity"] != uid_validity:
        # The service numbered its messages anew, so every stored number is void. Read from the start: a message
        # already recorded is recognised (``_recorded``) and passed.
        db.execute("DELETE FROM mail_deferred WHERE mailbox = %s", (claim.mailbox,))
        db.execute("UPDATE mail_checkpoints SET uid_validity = %s, last_uid = 0 WHERE mailbox = %s",
                   (uid_validity, claim.mailbox))
        return 0, []
    rows = db.execute("""SELECT uid, tenant_id, reason FROM mail_deferred
        WHERE mailbox = %s AND attempts < %s ORDER BY uid""", (claim.mailbox, MAX_FAILURES)).fetchall()
    stopped = {tenant: _stopped(db, tenant) for tenant in {r["tenant_id"] for r in rows if r["tenant_id"]}}
    return row["last_uid"], [r["uid"] for r in rows if not stopped.get(r["tenant_id"])]


def _stopped(db, tenant_id) -> bool:
    from services.agents import policy_store

    stops = policy_store.stops(db, tenant_id)
    return stops["company"] or AGENT in stops["agents"]


def _pass(db, claim: Claim, uid: int) -> None:
    db.execute("DELETE FROM mail_deferred WHERE mailbox = %s AND uid = %s", (claim.mailbox, uid))
    _advance(db, claim, uid)


def _defer(db, claim: Claim, uid: int, reason: str, tenant_id=None) -> None:
    db.execute("""INSERT INTO mail_deferred (mailbox, uid, tenant_id, reason, attempts) VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (mailbox, uid) DO UPDATE SET reason = EXCLUDED.reason, updated_at = now(),
            tenant_id = COALESCE(EXCLUDED.tenant_id, mail_deferred.tenant_id),
            attempts = mail_deferred.attempts + EXCLUDED.attempts""",
               (claim.mailbox, uid, tenant_id, reason, 1 if reason == "failed" else 0))
    _advance(db, claim, uid)


def _advance(db, claim: Claim, uid: int) -> None:
    db.execute("UPDATE mail_checkpoints SET last_uid = GREATEST(last_uid, %s) WHERE mailbox = %s", (uid, claim.mailbox))


# ------------------------------------------------------------------------------------------------ one run

def poll(account, since: datetime, connect=_connect) -> dict:
    """Read the mailbox once, if no one has in this period. Returns counts only."""
    from services.intake import imap_source

    mailbox = hashlib.sha256(account.address.encode()).hexdigest()
    with connect() as db:
        claim = _claim(db, mailbox, since)
    if claim is None:
        return {"status": "not_due"}
    counts: Counter = Counter()
    jobs: list[str] = []
    try:
        with imap_source.open_mailbox(account) as box:
            complete = _read(box, claim, account.address, connect, counts, jobs)
        with connect() as db:
            _release(db, claim, completed=complete)
    except imap_source.MailboxError as error:
        log.warning("The intake mailbox could not be read: %s", error.code)
        with connect() as db:
            _release(db, claim, error=error.code)
        raise
    except BaseException:
        with connect() as db:
            _release(db, claim)
        raise
    finally:
        if jobs:   # committed already, so the queue supervisor starts them if this does not
            _start_documents(jobs[0])
    return {"status": "read" if complete else "more", **counts}


def _start_documents(job_id: str) -> None:
    from services.queue import attempts

    try:
        attempts.dispatch_scheduled(job_id)   # starts every job that is due, not only this one
    except Exception:  # noqa: BLE001
        log.warning("Emailed documents wait for the queue supervisor")


def _read(box, claim: Claim, address: str, connect, counts: Counter, jobs: list[str]) -> bool:
    from services.intake.imap_source import MailboxError

    with connect() as db:
        last, again = _start(db, claim, box.uid_validity)
    began = monotonic()
    for number, uid in enumerate([*again, *box.new_uids(last)]):
        if number >= MAX_MESSAGES or monotonic() - began > MAX_SECONDS:
            return False
        if _documents_running():
            raise Interrupted("MAIL_INTAKE_WAITS_FOR_DOCUMENTS")
        owner: dict = {}   # the company, once it is known, for a message that then fails
        try:
            counts[_one(box, claim, uid, address, connect, jobs, owner)] += 1
        except (MailboxError, Interrupted):
            raise
        except Exception as error:  # noqa: BLE001 -- one message never blocks the others
            log.warning("An email could not be handled (%s); it is tried again later", type(error).__name__)
            with connect() as db:   # when the database is what failed, this raises and the place does not move
                _keep(db, claim)
                _defer(db, claim, uid, "failed", owner.get("tenant_id"))
            counts["failed"] += 1
    return True


def _one(box, claim: Claim, uid: int, address: str, connect, jobs: list[str], owner: dict) -> str:
    """Handle one message and move past it. Returns its outcome."""
    from services.agents import policy_store
    from services.intake import checks, filing, imap_source
    from services.intake.message import parse

    envelope = box.envelope(uid)
    if envelope is None:
        with connect() as db:
            _keep(db, claim)
            _pass(db, claim, uid)
        return "gone"
    limits = checks.limits_from_env()
    head = parse(envelope.headers + b"\r\n", sender_checks="none", received_at=envelope.received_at)
    trusted: dict[str, Any] = {"sender_checks": imap_source.sender_checks(envelope.headers, head.from_address),
                               "recipients": imap_source.recipients(envelope.headers, address, head.recipients)}
    # The headers alone: no body, no attachments, and no hash of a message that was not read.
    unread: dict[str, Any] = {"attachments": (), "body_text": "", "size_bytes": envelope.size, "raw_sha256": None}
    message = replace(head, **unread, **trusted)
    tag = checks.plus_tag(message.recipients, address)
    with connect() as db:
        company = filing.find_company(db, tag)
        owner.update(company or {})
        wanted = company is not None and not _stopped(db, company["tenant_id"])
    too_big, whole = envelope.size > limits.message_bytes, False
    if wanted and not too_big:
        raw = box.body(uid, limits.message_bytes)
        too_big = raw is not None and len(raw) > limits.message_bytes
        if raw and not too_big:
            message = replace(parse(raw, sender_checks="none", received_at=envelope.received_at), **trusted)
            whole = True
        del raw

    with connect() as db:
        _keep(db, claim)
        company = filing.find_company(db, tag)
        if company is not None:
            policy_store.share_stops(db, company["tenant_id"])   # a stop from here on waits for this message
            if _stopped(db, company["tenant_id"]) or not (whole or too_big):
                _defer(db, claim, uid, "stopped", company["tenant_id"])
                return "waiting"
        if _recorded(db, company, message):
            _pass(db, claim, uid)
            return "known"
        received = filing.receive(db, message, source="mailbox", limits=limits, address=address, unread=too_big)
        _pass(db, claim, uid)
    jobs.extend(received.jobs)
    return received.decision.outcome


def _recorded(db, company, message) -> bool:
    """This very delivery is recorded already: the same id, size and receive time. (The same message sent again is
    received at another time, and MAIL-02 records it as a duplicate.)"""
    found = (message.message_id, message.size_bytes, message.received_at)
    if company is not None:
        return db.execute("""SELECT 1 FROM inbound_messages WHERE source = 'mailbox' AND tenant_id = %s
            AND message_id = %s AND size_bytes = %s AND received_at = %s LIMIT 1""",
                          (company["tenant_id"], *found)).fetchone() is not None
    hidden = "sha256:" + hashlib.sha256(message.message_id.encode()).hexdigest()   # as filing stores it
    return db.execute("""SELECT 1 FROM inbound_messages WHERE source = 'mailbox' AND tenant_id IS NULL
        AND message_id = %s AND size_bytes = %s AND received_at = %s LIMIT 1""",
                      (hidden, *found[1:])).fetchone() is not None
