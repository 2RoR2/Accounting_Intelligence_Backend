"""AG-32: the workload report. Do people do less? (plan 7.1; docs/specs/AG-32.md). No model runs here.

Per item type and per lane, with every denominator: human steps per item, the touchless rate (finished with no human
step) and the one-touch rate (at most one). ``build`` works it out from the records as they are now; the route calls
it on each request, and the daily job stores one snapshot per company and company day.

Items and steps are counted as AG-02 counts them (``scripts/agents/opportunity_report.py``), with these differences,
each explained in the spec:

- rows one request wrote for one person and item are one decision (approve-and-post writes three);
- the agent log's approvals and rejections by people count too, once;
- the batch review is not a step: the plan measures what happens before it;
- the rates are over finished items only.

Every query filters by the company.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo

JOB_TYPE = "workload.report"
AGENT = "controls"
EVERY = timedelta(days=1)  # UTC periods start at 08:00 in Kuala Lumpur
VERSION = "ag32/1"

HUMAN_ROLES = ("local_admin", "accountant", "super_admin")
NOT_DECISIONS = ("review.session", "SUPPORT_VIEW_ACCESSED")  # a timer and a page view
LOG_DECISIONS = ("approved", "rejected", "executed", "flagged", "undone")
SAME_REQUEST = timedelta(seconds=60)  # an agent-log row carries the app's clock, an audit row the transaction's
DOCUMENT_KINDS = ("bill", "invoice", "receipt", "credit_note", "debit_note")
SAVED_IS_FINAL = ("debit_note",)  # no posting path (services/routes/erp/documents.py)
SAVED = ("standardised", "completed")
TYPED_FINAL = ("ready", "sent", "accepted", "expired")
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
DEFINITIONS = {
    "item": "A scanned document that is not set aside, a typed sales or purchase document, a bank line of a "
            "confirmed import, or a confirmed statement import.",
    "step": "A field or line correction by a person, or one decision: everything one request recorded for one person "
            "and one item in the audit log or the agent log. The batch review is not a step. A step nothing wrote to "
            "a log is not counted.",
    "completed": "A bill, invoice, receipt or credit note with a posted journal; a debit note saved to records; a "
                 "typed document made ready or sent; a bank line matched with no payment waiting, or ignored; a "
                 "confirmed import.",
    "touchless": "Completed items with no step, over completed items.",
    "oneTouch": "Completed items with at most one step, over completed items.",
    "lane": "The lane of the last live action an agent ran on the item and nobody undid.",
}


# ------------------------------------------------------------------------------------------------ pure figures

def decisions(audit_times, log_times) -> int:
    """One person's decisions on one item. ``audit_times`` are transaction times: equal means one request. A time of
    the agent log counts only when no counted decision is within ``SAME_REQUEST`` of it."""
    counted = sorted(set(audit_times))
    for at in sorted(log_times):
        if all(abs(at - other) > SAME_REQUEST for other in counted):
            counted.append(at)
    return len(counted)


def _share(count: int, of: int) -> dict:
    return {"count": count, "of": of, "share": round(count / of, 4) if of else None}


def figures(items) -> dict:
    done = [item["steps"] for item in items if item["completed"]]
    every = [item["steps"] for item in items]
    return {
        "items": len(items), "completed": len(done), "unfinished": len(items) - len(done),
        "stepsPerItem": {"steps": sum(done), "items": len(done),
                         "mean": round(sum(done) / len(done), 2) if done else None,
                         "median": float(median(done)) if done else None},
        "touchless": _share(sum(1 for steps in done if steps == 0), len(done)),
        "oneTouch": _share(sum(1 for steps in done if steps <= 1), len(done)),
        # AG-02's own figure, over every item, so a before-and-after comparison is like with like.
        "allItems": {"steps": sum(every), "items": len(every),
                     "mean": round(sum(every) / len(every), 2) if every else None},
    }


def _grouped(items, key) -> list[tuple[str, list]]:
    groups: defaultdict[str, list] = defaultdict(list)
    for item in items:
        if item[key]:
            groups[item[key]].append(item)
    return sorted(groups.items())


def summarise(items) -> dict:
    lanes = [{"lane": name, **figures(rows)} for name, rows in _grouped(items, "lane")]
    return {
        "agentWork": "present" if lanes else "none",
        "overall": figures(items),
        "types": [{"type": name, **figures(rows)} for name, rows in _grouped(items, "type")],
        "lanes": lanes,
        "noLane": figures([item for item in items if not item["lane"]]),
        "reviewedInBatch": sum(1 for item in items if item["reviewed"]),
    }


def company_day(at: datetime, zone: str) -> date:
    return at.astimezone(ZoneInfo(zone)).date()


# ------------------------------------------------------------------------------------------------ reading

def _zone(db, tenant_id) -> str:
    row = db.execute("SELECT timezone FROM workspace_settings WHERE tenant_id=%s LIMIT 1", (tenant_id,)).fetchone()
    return (row or {}).get("timezone") or "Asia/Kuala_Lumpur"


def _new(kind: str, completed: bool) -> dict:
    return {"type": kind, "completed": bool(completed), "steps": 0, "lane": None, "reviewed": False}


def _items(db, tenant_id) -> tuple[dict, dict]:
    """Every item by (table, id), and the other names an audit row may use for one."""
    items: dict[tuple[str, str], dict] = {}
    names: dict[str, tuple[str, str]] = {}
    for row in db.execute("""SELECT d.id, d.kind, d.status, EXISTS (SELECT 1 FROM journal_headers j
                WHERE j.tenant_id=d.tenant_id AND j.source_type IN ('document','adjustment') AND j.source_id=d.id
                  AND j.status='posted') AS posted
            FROM documents d WHERE d.tenant_id=%s AND d.excluded_at IS NULL AND d.kind = ANY(%s)""",
                          (tenant_id, list(DOCUMENT_KINDS))).fetchall():
        done = row["status"] in SAVED if row["kind"] in SAVED_IS_FINAL else row["posted"]
        items[("document", str(row["id"]))] = _new(f"scanned {row['kind']}", done)
    for key in list(items):
        names[key[1]] = key
    for row in db.execute("SELECT id, record_code, document_id FROM standardised_records WHERE tenant_id=%s",
                          (tenant_id,)).fetchall():
        key = ("document", str(row["document_id"]))
        if key in items:
            names.setdefault(str(row["id"]), key)
            names.setdefault(row["record_code"], key)
    for row in db.execute("SELECT id, document_type, status FROM erp_document_headers WHERE tenant_id=%s",
                          (tenant_id,)).fetchall():
        key = ("typed", str(row["id"]))
        items[key] = _new(f"typed {row['document_type']}", row["status"] in TYPED_FINAL)
        names[key[1]] = key
    # A matched line whose payment journal is still to be posted is not finished.
    for row in db.execute("""SELECT t.id, t.import_id, t.status, EXISTS (SELECT 1 FROM settlements s
                WHERE s.tenant_id=t.tenant_id AND s.source_type='bank_import' AND s.source_id=t.id
                  AND s.status='recorded' AND NOT EXISTS (SELECT 1 FROM journal_headers j
                      WHERE j.tenant_id=s.tenant_id AND j.source_type='settlement' AND j.source_id=s.id
                        AND j.status='posted')) AS unpaid
            FROM bank_transactions t JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
            WHERE t.tenant_id=%s AND i.status='confirmed'""", (tenant_id,)).fetchall():
        done = row["status"] == "ignored" or (row["status"] == "matched" and not row["unpaid"])
        key = ("line", str(row["id"]))
        items[key] = _new("bank line", done)
        names[key[1]] = key
        imported = ("import", str(row["import_id"]))
        items.setdefault(imported, _new("bank statement import", True))
        names[imported[1]] = imported
    return items, names


def _named_item(items, names, resource, details):
    """The item an audit row is about: its resource, else the first bank line its details name (as AG-02 does)."""
    key = names.get(resource or "")
    if key is not None:
        return key
    for value in UUID_RE.findall(details or ""):
        if ("line", value) in items:
            return ("line", value)
    return None


def _subjects(db, tenant_id, items) -> dict:
    """What an agent action's (subject_type, subject_id) stands for."""
    found = {("document", key[1]): key for key in items if key[0] == "document"}
    found.update({("bank_transaction", key[1]): key for key in items if key[0] == "line"})
    for row in db.execute("SELECT id, bank_transaction_id FROM reconciliation_candidates WHERE tenant_id=%s",
                          (tenant_id,)).fetchall():
        key = ("line", str(row["bank_transaction_id"]))
        if key in items:
            found[("reconciliation_candidate", str(row["id"]))] = key
    for row in db.execute("""SELECT j.id, j.source_type, j.source_id, s.source_id AS line_id FROM journal_headers j
            LEFT JOIN settlements s ON j.source_type='settlement' AND s.id=j.source_id AND s.tenant_id=j.tenant_id
                 AND s.source_type='bank_import'
            WHERE j.tenant_id=%s AND j.source_type IN ('document','adjustment','settlement')""",
                          (tenant_id,)).fetchall():
        key = (("line", str(row["line_id"])) if row["source_type"] == "settlement"
               else ("document", str(row["source_id"])))
        if key in items:
            found[("journal", str(row["id"]))] = key
    return found


def _corrections(db, tenant_id, items) -> None:
    for row in db.execute("""SELECT p.document_id FROM field_corrections c
            JOIN field_predictions p ON p.id=c.field_prediction_id
            JOIN documents d ON d.id=p.document_id AND d.tenant_id=%s
            JOIN users u ON u.id=c.corrected_by AND u.role = ANY(%s)
            UNION ALL
            SELECT c.document_id FROM line_item_corrections c
            JOIN documents d ON d.id=c.document_id AND d.tenant_id=%s
            JOIN users u ON u.id=c.corrected_by AND u.role = ANY(%s)""",
                          (tenant_id, list(HUMAN_ROLES), tenant_id, list(HUMAN_ROLES))).fetchall():
        item = items.get(("document", str(row["document_id"])))
        if item:
            item["steps"] += 1


def collect_items(db, tenant_id) -> list[dict]:
    """Every item of the company with its human steps, whether it is finished and the lane that ran it."""
    items, names = _items(db, tenant_id)
    _corrections(db, tenant_id, items)

    made: defaultdict[tuple, tuple[list, list]] = defaultdict(lambda: ([], []))  # (item, person) -> audit, log
    # Only rows that can name an item (``_named_item``): sign-ins and settings stay in the database.
    for row in db.execute("""SELECT user_id, user_name, resource, details, created_at FROM audit_logs
            WHERE tenant_id=%s AND role = ANY(%s) AND NOT (action = ANY(%s))
              AND (resource = ANY(%s) OR (%s AND details ~ %s))""",
                          (tenant_id, list(HUMAN_ROLES), list(NOT_DECISIONS), list(names),
                           any(kind == "line" for kind, _ in items), UUID_RE.pattern)).fetchall():
        key = _named_item(items, names, row["resource"], row["details"])
        if key is not None:
            made[(key, str(row["user_id"] or row["user_name"]))][0].append(row["created_at"])

    subjects = _subjects(db, tenant_id, items)
    lanes: dict[str, tuple] = {}  # action -> (item, lane), live actions an agent ran
    undone: set[str] = set()
    for row in db.execute("""SELECT e.event_type, e.actor_id, e.actor_role, e.created_at, e.detail ? 'batchId' AS batch,
                a.id AS action_id, a.lane, a.mode, a.subject_type, a.subject_id
            FROM agent_action_events e JOIN agent_actions a ON a.id=e.action_id AND a.tenant_id=e.tenant_id
            WHERE e.tenant_id=%s ORDER BY e.seq""", (tenant_id,)).fetchall():
        key = subjects.get((row["subject_type"], row["subject_id"]))
        action, kind = str(row["action_id"]), row["event_type"]
        if kind == "undone":
            undone.add(action)
        if key is None:
            continue
        if row["actor_role"] == "agent":
            if kind == "executed" and row["mode"] == "live" and row["lane"]:
                lanes[action] = (key, row["lane"])
        elif row["actor_role"] in HUMAN_ROLES:
            if kind == "reviewed" or (kind == "flagged" and row["batch"]):
                items[key]["reviewed"] = True
            elif kind in LOG_DECISIONS:
                made[(key, str(row["actor_id"]))][1].append(row["created_at"])

    for (key, _person), (audit_times, log_times) in made.items():
        items[key]["steps"] += decisions(audit_times, log_times)
    for action, (key, lane) in lanes.items():  # in the order they ran, so the last one stands
        if action not in undone:
            items[key]["lane"] = lane
    return list(items.values())


def build(db, tenant_id, at: datetime | None = None) -> dict:
    zone = _zone(db, tenant_id)
    at = at or datetime.now(UTC)
    return {"version": VERSION, "timezone": zone, "asOf": company_day(at, zone).isoformat(),
            "computedAt": at.isoformat(), **summarise(collect_items(db, tenant_id)), "definitions": DEFINITIONS}


def save(db, tenant_id, report: dict) -> None:
    """One snapshot per company and company day; a retry or a second run that day replaces it."""
    db.execute("""INSERT INTO agent_workload_reports(tenant_id, report_date, method_version, report, computed_at)
        VALUES (%s,%s,%s,%s::jsonb,%s)
        ON CONFLICT (tenant_id, report_date) DO UPDATE SET method_version=EXCLUDED.method_version,
            report=EXCLUDED.report, computed_at=EXCLUDED.computed_at""",
               (tenant_id, report["asOf"], report["version"], json.dumps(report), report["computedAt"]))


# ------------------------------------------------------------------------------------------------ the job

def _connect():
    from database.connection import connect
    return connect()


def run(job: dict) -> dict:
    from services.agents import dispatcher, policy_store

    if not dispatcher.enabled():
        return {"saved": False, "skipped": "agents_off"}
    tenant_id = job["tenant_id"]
    with _connect() as db:
        # A stop or a platform hold may have landed since the claim. Hold both locks, shared, until the report is in.
        policy_store.share_stops(db, tenant_id)
        stops = policy_store.stops(db, tenant_id)
        if stops["company"] or AGENT in stops["agents"]:
            return {"saved": False, "skipped": "stopped"}
        # A second transaction: a snapshot taken by the lock statement would predate a stop it had to wait for.
        with _connect() as reader:
            reader.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")  # every figure from one moment
            report = build(reader, tenant_id)
            save(reader, tenant_id, report)
    return {"saved": True, "asOf": report["asOf"], "items": report["overall"]["items"]}
