"""SEC-05: the hourly security alert run and the daily digest for one company (docs/specs/SEC-05.md).

Found by folder (AG-08, ``services/agents/dispatcher.py``): the tick queues this job once an hour for each company
with an active Controls agent, and only while ``AGENTS`` is on. With ``AGENTS`` off nothing is queued, and ``run``
also returns before reading anything, so no alert is sent; the events are still in the audit log and its screen.

Each run, in one transaction under one lock shared by every company:

1. the rules (``services/alerts/rules.py``) give the alerts of the last 48 hours; each one already raised is dropped.
   "Raised" is an ``audit_logs`` row ``security_alert.raised`` whose resource is the alert's key: per company for the
   company's local admins, and with no company for the platform admin of a platform-wide alert;
2. one ``security_alert.raised`` row per new alert, one ``security_alert.mailed`` row per mail to be sent within the
   caps below, and one ``security_alert.held`` row per mail a cap held back, which the next digest reports;
3. at the first run of a company day (Asia/Kuala_Lumpur), the previous day's security events are counted for the
   digest, which is recorded as ``security_digest.sent`` and mailed to the local admins when anything happened.

The mail goes out after the commit, one message per recipient with every new alert of that run, through the
application's mailer (MAIL-01: ``EMAIL_PROVIDER=capture`` sends nothing; reserved test domains are refused). A failed
mail writes ``security_alert.mail_failed`` and is not retried, so no alert reaches anyone twice.

Caps (plan 6.2: Brevo's 300 messages a day also carry sign-in codes and invitations): at most
``COMPANY_ALERT_MAILS_PER_DAY`` alert mails for one company's events, to its admins and the platform admin together,
and at most ``PLATFORM_MAILS_PER_DAY`` alert and digest mails across the platform, per company day.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from html import escape

from services.alerts import rules

log = logging.getLogger(__name__)

JOB_TYPE = "security.digest"
AGENT = "controls"
EVERY = timedelta(hours=1)

COMPANY_ALERT_MAILS_PER_DAY = 10
PLATFORM_MAILS_PER_DAY = 40

RAISED = "security_alert.raised"
MAILED = "security_alert.mailed"
HELD = "security_alert.held"
MAIL_FAILED = "security_alert.mail_failed"
DIGEST = "security_digest.sent"
ALERT_MAIL, DIGEST_MAIL = "mail:alert", "mail:digest"
LOCK = "security_alerts"


@dataclass
class Mail:
    to: str
    name: str
    role: str
    kind: str  # ALERT_MAIL or DIGEST_MAIL
    subject: str
    text: str
    html: str
    keys: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------------------------------ helpers

def _day_start(moment: datetime) -> datetime:
    local = moment.astimezone(rules.ZONE)
    return datetime.combine(local.date(), time(0), rules.ZONE)


def _clock(moment: datetime) -> str:
    return moment.astimezone(rules.ZONE).strftime("%Y-%m-%d %H:%M")


def _audit(db, actor: Mapping, tenant_id, action: str, resource: str, details: Mapping, now: datetime) -> None:
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details,created_at)
                  VALUES (%s,%s,%s,'agent',%s,%s,%s,%s)""",
               (tenant_id, actor["id"], actor["name"], action, resource,
                json.dumps(details, sort_keys=True, default=str), now))


def _mask(email: str) -> str:
    from services.notifications.mailer import mask_recipient
    return mask_recipient(email)


def _connect():
    from database.connection import connect
    return connect()


def _send(recipient: str, subject: str, text: str, html: str) -> None:
    """MAIL-01's guarded sender: the reserved-domain refusal, capture and the allowlist run before any provider."""
    from services.notifications import mailer
    mailer._deliver(recipient, subject, text, html)


def _raised_keys(db, tenant_id, keys: list[str]) -> set[str]:
    if not keys:
        return set()
    rows = db.execute("""SELECT resource FROM audit_logs
        WHERE action = %s AND tenant_id IS NOT DISTINCT FROM %s AND resource = ANY(%s)""",
                      (RAISED, tenant_id, keys)).fetchall()
    return {row["resource"] for row in rows}


def _people(db, tenant_id) -> tuple[list[dict], list[dict]]:
    admins = db.execute("""SELECT id, name, email FROM users
        WHERE tenant_id = %s AND role = 'local_admin' AND status = 'active' ORDER BY email""", (tenant_id,)).fetchall()
    platform = db.execute("""SELECT id, name, email FROM users
        WHERE tenant_id IS NULL AND role = 'super_admin' AND status = 'active' ORDER BY email""").fetchall()
    return [dict(row) for row in admins], [dict(row) for row in platform]


def _mails_used(db, tenant_id, since: datetime) -> tuple[int, int]:
    company = db.execute("""SELECT count(*) AS n FROM audit_logs
        WHERE tenant_id = %s AND action = %s AND resource = %s AND created_at >= %s""",
                         (tenant_id, MAILED, ALERT_MAIL, since)).fetchone()["n"]
    platform = db.execute("SELECT count(*) AS n FROM audit_logs WHERE action = %s AND created_at >= %s",
                          (MAILED, since)).fetchone()["n"]
    return int(company), int(platform)


# ------------------------------------------------------------------------------------------------ the messages

def alert_mail(person: Mapping, role: str, company: str, alerts: list[rules.Alert]) -> Mail:
    count = len(alerts)
    noun = "alert" if count == 1 else "alerts"
    lines = [f"- {a.title}: {a.summary} ({_clock(a.at)}). Find it by {a.ref}." for a in alerts]
    text = (f"Hello {person['name']},\n\nAccordAI raised {count} security {noun} for {company} "
            f"(Malaysia time):\n\n" + "\n".join(lines) + "\n\n"
            "Each line names the request ID or the log row, so the event can be found in the audit log. "
            f"At most {COMPANY_ALERT_MAILS_PER_DAY} alert mails go out for one company a day; the rest are listed "
            "in the next daily digest.\n")
    items = "".join(f"<li><strong>{escape(a.title)}</strong>: {escape(a.summary)} ({escape(_clock(a.at))}). "
                    f"Find it by {escape(a.ref)}.</li>" for a in alerts)
    html = (f"<html><body style='font-family:Arial,sans-serif;color:#172033'><h2>AccordAI security {noun}</h2>"
            f"<p>Hello {escape(str(person['name']))},</p><p>{count} security {noun} for "
            f"<strong>{escape(company)}</strong> (Malaysia time):</p><ul>{items}</ul>"
            "<p style='color:#667085;font-size:13px'>Each line names the request ID or the log row, so the event "
            "can be found in the audit log.</p></body></html>")
    return Mail(person["email"], person["name"], role, ALERT_MAIL,
                f"AccordAI security {noun}: {count} at {company}", text, html, [a.key for a in alerts])


def digest_mail(person: Mapping, company: str, day: str, summary: Mapping) -> Mail:
    counts = summary["counts"]
    head = [f"Alerts raised: {summary['alerts']}",
            f"Alert mails held back by the daily cap: {summary['held']}",
            f"Alert mails that could not be sent: {summary['failed']}"]
    kinds = [f"- {kind}: {number}" for kind, number in counts.items()] or ["- none"]
    text = (f"Hello {person['name']},\n\nSecurity digest for {company}, {day} (Malaysia time).\n\n"
            + "\n".join(head) + "\n\nEvents by kind:\n" + "\n".join(kinds) + "\n\n"
            "Kinds and counts only; each event is in the audit log.\n")
    html = (f"<html><body style='font-family:Arial,sans-serif;color:#172033'><h2>AccordAI security digest</h2>"
            f"<p>Hello {escape(str(person['name']))},</p><p>{escape(company)}, {escape(day)} (Malaysia time).</p>"
            "<ul>" + "".join(f"<li>{escape(line)}</li>" for line in head) + "</ul><p>Events by kind:</p><ul>"
            + "".join(f"<li>{escape(kind)}: {number}</li>" for kind, number in counts.items())
            + "</ul><p style='color:#667085;font-size:13px'>Kinds and counts only; each event is in the audit "
            "log.</p></body></html>")
    return Mail(person["email"], person["name"], "local_admin", DIGEST_MAIL,
                f"AccordAI security digest: {company}, {day}", text, html)


# ------------------------------------------------------------------------------------------------ one run

def _plan_alerts(db, actor, tenant_id, company, now, used) -> tuple[list[Mail], list[Mail], dict]:
    alerts = rules.collect(db, tenant_id, now)
    done = _raised_keys(db, tenant_id, [a.key for a in alerts])
    fresh = [a for a in alerts if a.key not in done]
    platform_done = _raised_keys(db, None, [a.key for a in alerts if a.platform_wide])
    for_platform = [a for a in fresh if not a.platform_wide] + \
        [a for a in alerts if a.platform_wide and a.key not in platform_done]
    admins, platform_admins = _people(db, tenant_id)
    candidates = [alert_mail(p, "local_admin", company, fresh) for p in admins if fresh]
    candidates += [alert_mail(p, "super_admin", company, for_platform) for p in platform_admins if for_platform]
    mails, held_mails = [], []
    for mail in candidates:
        if used["company"] < COMPANY_ALERT_MAILS_PER_DAY and used["platform"] < PLATFORM_MAILS_PER_DAY:
            used["company"] += 1
            used["platform"] += 1
            mails.append(mail)
        else:
            held_mails.append(mail)
    held = {role: sum(1 for m in held_mails if m.role == role) for role in ("local_admin", "super_admin")}
    sent = {role: sum(1 for m in mails if m.role == role) for role in held}
    for alert in fresh:
        _audit(db, actor, tenant_id, RAISED, alert.key,
               {"rule": alert.rule, "ref": alert.ref, "at": alert.at, "mails": sent["local_admin"],
                "held": held["local_admin"] + (0 if alert.platform_wide else held["super_admin"])}, now)
    for alert in for_platform:
        if alert.platform_wide:
            _audit(db, actor, None, RAISED, alert.key,
                   {"rule": alert.rule, "ref": alert.ref, "at": alert.at, "company": tenant_id,
                    "mails": sent["super_admin"], "held": held["super_admin"]}, now)
    if held_mails:
        log.warning("SECURITY_ALERT_CAP_REACHED tenant=%s held=%d", tenant_id, len(held_mails))
    return mails, held_mails, {"alerts": len(fresh), "platform_alerts": sum(a.platform_wide for a in for_platform),
                               "held": len(held_mails)}


def _plan_digest(db, actor, tenant_id, company, now, used) -> tuple[list[Mail], list[Mail]]:
    today = _day_start(now)
    start = _day_start(today - timedelta(hours=12))
    day = start.date().isoformat()
    resource = f"security_digest:{day}"
    if db.execute("SELECT 1 FROM audit_logs WHERE tenant_id = %s AND action = %s AND resource = %s",
                  (tenant_id, DIGEST, resource)).fetchone():
        return [], []

    def count(action, resource=None):
        return int(db.execute("""SELECT count(*) AS n FROM audit_logs WHERE tenant_id = %s AND action = %s
            AND (%s::text IS NULL OR resource = %s) AND created_at >= %s AND created_at < %s""",
                              (tenant_id, action, resource, resource, start, today)).fetchone()["n"])

    summary = {"counts": rules.digest_counts(db, tenant_id, start, today), "alerts": count(RAISED),
               "held": count(HELD, ALERT_MAIL), "failed": count(MAIL_FAILED, ALERT_MAIL)}
    mails, held = [], []
    if summary["counts"] or summary["alerts"] or summary["held"] or summary["failed"]:
        for person in _people(db, tenant_id)[0]:
            mail = digest_mail(person, company, day, summary)
            if used["platform"] < PLATFORM_MAILS_PER_DAY:
                used["platform"] += 1
                mails.append(mail)
            else:
                held.append(mail)
    _audit(db, actor, tenant_id, DIGEST, resource,
           {**summary, "day": day, "mails": len(mails), "held_mails": len(held)}, now)
    if held:
        log.warning("SECURITY_DIGEST_CAP_REACHED tenant=%s held=%d", tenant_id, len(held))
    return mails, held


def _deliver_all(mails: list[Mail], send: Callable) -> list[tuple[Mail, str]]:
    failures = []
    for mail in mails:
        try:
            send(mail.to, mail.subject, mail.text, mail.html)
        except Exception as error:  # noqa: BLE001 - one bad address must not stop the others or repeat them
            code = getattr(error, "code", None)
            failures.append((mail, code if isinstance(code, str) else type(error).__name__))
    return failures


def process(tenant_id, *, now: datetime | None = None, connect: Callable | None = None,
            send: Callable | None = None) -> dict:
    """One company's run: record and plan in one transaction, then send. Returns what it did."""
    connect, send, now = connect or _connect, send or _send, now or datetime.now(UTC)
    with connect() as db:
        with db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK,))
            actor = db.execute("""SELECT id, name FROM users WHERE tenant_id = %s AND role = 'agent'
                AND agent_key = %s AND status = 'active'""", (tenant_id, AGENT)).fetchone()
            tenant = db.execute("SELECT name FROM tenants WHERE id = %s AND status = 'active'",
                                (tenant_id,)).fetchone()
            if not actor or not tenant:
                return {"alerts": 0, "mails": 0, "held": 0, "failed": 0, "digest": 0, "skipped": "no_company_agent"}
            company_used, platform_used = _mails_used(db, tenant_id, _day_start(now))
            used = {"company": company_used, "platform": platform_used}
            mails, held, result = _plan_alerts(db, actor, tenant_id, tenant["name"], now, used)
            digests, held_digests = _plan_digest(db, actor, tenant_id, tenant["name"], now, used)
            for action, batch in ((MAILED, mails + digests), (HELD, held + held_digests)):
                for mail in batch:
                    _audit(db, actor, tenant_id, action, mail.kind,
                           {"to": _mask(mail.to), "role": mail.role, "alerts": mail.keys}, now)
        failures = _deliver_all(mails + digests, send)
        if failures:
            with db.transaction():
                for mail, code in failures:
                    _audit(db, actor, tenant_id, MAIL_FAILED, mail.kind,
                           {"to": _mask(mail.to), "role": mail.role, "code": code, "alerts": mail.keys}, now)
    for mail, code in failures:
        log.warning("SECURITY_ALERT_MAIL_FAILED tenant=%s kind=%s to=%s code=%s", tenant_id, mail.kind,
                    _mask(mail.to), code)
    outcome = {**result, "mails": len(mails), "digest": len(digests), "held": len(held) + len(held_digests),
               "failed": len(failures)}
    log.info("SECURITY_ALERTS tenant=%s alerts=%d mails=%d digest=%d held=%d failed=%d", tenant_id,
             outcome["alerts"], outcome["mails"], outcome["digest"], outcome["held"], outcome["failed"])
    return outcome


def run(job: dict) -> dict:
    """The dispatcher's entry point. With ``AGENTS`` off it sends nothing and reads nothing."""
    from services.agents import dispatcher
    if not dispatcher.enabled():
        log.info("SECURITY_ALERTS_OFF tenant=%s", job.get("tenant_id"))
        return {"alerts": 0, "mails": 0, "held": 0, "failed": 0, "digest": 0, "skipped": "agents_off"}
    return process(job["tenant_id"])
