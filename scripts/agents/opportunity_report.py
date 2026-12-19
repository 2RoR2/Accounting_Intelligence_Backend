"""AG-02: workload baseline and lane ceilings. A read-only report (docs/specs/AG-02.md).

    python scripts/agents/opportunity_report.py                      # every company, Markdown to stdout
    python scripts/agents/opportunity_report.py --company KNT --json out.json --out out.md
    python scripts/agents/opportunity_report.py --no-database        # only the bank rules on known answers

Two parts:

1. Per company, from the database in DATABASE_URL: human steps per item by item type (from audit_logs and the
   correction tables, as the workload screen counts them), the share of bills, receipts and bank lines each lane
   could take, the share under each default limit of plan 4.7, the daily caps, fully verified documents and the
   overdue invoices in the first reminder stage. The session is read-only (default_transaction_read_only) and the
   one transaction it runs is READ ONLY and rolled back, so PostgreSQL refuses any write. A database that is not
   on this machine is refused unless --allow-remote is given: a run against a shared database needs Jonathan's
   approval (plan, AG-02).
2. The reference rule and the wider rule (plan 4.5 row 2, 5.5) scored against known answers: the three company
   packs, the KNT fixture and the DATA-04 world in memory. This part opens no connection.

Every figure carries its count and its denominator. Nothing here writes, posts, matches or sends.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

VERSION = "ag02/1"

# Plan 4.7: demo defaults and platform ceilings. Defaults to change, which is why this report exists.
AMOUNT_LIMIT, AMOUNT_CEILING = Decimal(1000), Decimal(5000)
SMALL_LIMIT, SMALL_CEILING = Decimal(100), Decimal(300)
DAILY_ITEM_CAP = 20
DAILY_VALUE_CAP = Decimal(5000)
# Plan 5.5 lane facts, with their starting values.
KNOWN_SUPPLIER_APPROVALS = 3
RECURRING_MONTHS = 3
RECURRING_BAND = Decimal("0.10")
MATCH_DAYS = 7
FRIENDLY_DAYS = (1, 14)  # services/collections/config.py: friendly 1-14, firm 15-44, final 45+
REMINDER_MIN_DAYS = 3

HUMAN_ROLES = ("local_admin", "accountant", "super_admin")
BILL_KINDS = ("bill", "invoice")
DOCUMENT_KINDS = ("bill", "invoice", "receipt", "credit_note", "debit_note")
# A bank line "looks like" a charge or interest when one of these is a whole word of its description.
CHARGE_WORDS = ("charge", "charges", "chg", "chrg", "fee", "fees", "commission", "comm", "stamp", "duty", "sst")
INTEREST_WORDS = ("interest", "int", "hibah", "profit")
# Readiness reasons that mean a required field is not verified against the page (the fields_verified fact).
NOT_VERIFIED = {"extraction_not_succeeded", "validation_not_run", "validation_failed", "open_exception",
                "field_missing", "field_needs_check"}
PACKS = ("trading", "services", "fnb")
# Company-pack document kinds (ai/synthetic/company_pack.py) as the lanes see them; notes and sales are neither.
PACK_KINDS = {"supplier_invoice": "bill", "utility_bill": "bill", "receipt": "receipt"}
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class RefusedError(RuntimeError):
    """The report will not run against this database; the message says why."""


# --------------------------------------------------------------------------------------------- small helpers

def figure(count: int, of: int) -> dict:
    """A count with its denominator and share. A zero denominator has no share."""
    return {"count": count, "of": of, "share": round(count / of, 4) if of else None}


def show(value: dict) -> str:
    share = "n/a" if value["share"] is None else f"{value['share'] * 100:.1f}%"
    return f"{value['count']} / {value['of']} ({share})"


def to_decimal(value) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    text = re.sub(r"[^0-9.\-]", "", str(value))
    try:
        return Decimal(text) if text not in {"", "-", ".", "-."} else None
    except InvalidOperation:
        return None


def to_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def remote_reason(url: str, environ=None) -> str | None:
    """Why the database libpq would actually connect to is not this machine, or None. The seed commands' own guard
    (services.admin.demo_company._remote_destination): it reads the parsed parameters, so a `host`, `hostaddr` or
    `service` in the query string, and PGHOST / PGHOSTADDR / PGSERVICE, are checked too. No host at all is refused.
    As in knt_seed.require_local, the URL's own host must also be this machine, even when the query overrides it."""
    from urllib.parse import urlsplit

    from services.admin.demo_company import _is_loopback, _remote_destination

    try:
        written = urlsplit(url).hostname
    except ValueError:
        return "DATABASE_URL is not a valid connection URL."
    if written and not _is_loopback(written):
        return f"DATABASE_URL points at {written}."
    return _remote_destination(url, os.environ if environ is None else environ)


def is_loopback_url(url: str, environ=None) -> bool:
    return remote_reason(url, environ) is None


def words(text: str | None) -> set[str]:
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def charge_kind(description: str | None) -> str | None:
    """'charge', 'interest' or None from the description's whole words. Interest wins when both appear."""
    found = words(description)
    if found & set(INTEREST_WORDS):
        return "interest"
    if found & set(CHARGE_WORDS):
        return "charge"
    return None


def names_agree(party: str | None, text: str | None) -> bool:
    """The payee name agrees as score_candidate's `Similar` label decides a close name
    (services/insights/inbox.py): a shared name word outside NAME_NOISE, or a close whole name."""
    from services.insights.inbox import NAME_NOISE
    from validation.matching.vendor_matching import normalize_vendor_name

    if not party or not text:
        return False

    def tokens(value):
        return {word for word in re.findall(r"[a-z]{3,}", value.lower()) if word not in NAME_NOISE}

    if tokens(party) & tokens(text):
        return True
    return SequenceMatcher(None, normalize_vendor_name(party), normalize_vendor_name(text)).ratio() >= 0.6


def supplier_key(name: str | None) -> str | None:
    from validation.matching.vendor_matching import normalize_vendor_name

    key = normalize_vendor_name(name or "")
    return key or None


def steps_summary(steps_by_item: dict, actions: Counter | None = None) -> dict:
    """Items, items with a step, total, mean and median steps per item, and steps by action."""
    counts = list(steps_by_item.values())
    total = sum(counts)
    return {"items": len(counts), "with_steps": figure(sum(1 for c in counts if c), len(counts)),
            "steps": total, "mean": round(total / len(counts), 2) if counts else None,
            "median": float(median(counts)) if counts else None,
            "by_action": dict(sorted((actions or Counter()).items(), key=lambda kv: (-kv[1], kv[0])))}


# --------------------------------------------------------------------------------------------- lane figures

def expected_direction(category: str | None) -> str | None:
    return {"accounts_payable": "money_out", "accounts_receivable": "money_in"}.get(category or "")


def wider_rule(records: list[dict], lines: list[dict], *, taken_records=(), taken_lines=(), days=MATCH_DAYS) -> dict:
    """bank.match.unique (plan 4.5 row 2, 5.5) on what the reference rule left.

    records: record_id, total_amount, currency, category, party, dates (the document and due date)
    lines: transaction_id, amount (unsigned), currency, direction, posted_date, text (description and reference)
    A line is confirmed for a record when the amount, currency and direction agree; the record is the only open
    record and the line the only open line with that amount and direction; the line is within `days` of one of
    the record's dates; and the payee name agrees. Returns {transaction_id: {record_id}}.
    """
    def key_of(amount, currency, direction):
        value = to_decimal(amount)
        return (value, (currency or "").strip().upper(), direction) if value is not None and direction else None

    taken_records, taken_lines = set(taken_records), set(taken_lines)
    open_records = [(r, key_of(r["total_amount"], r.get("currency"), expected_direction(r.get("category"))))
                    for r in records if r["record_id"] not in taken_records]
    open_lines = [(t, key_of(t["amount"], t.get("currency"), t.get("direction")))
                  for t in lines if t["transaction_id"] not in taken_lines]
    record_keys = Counter(key for _, key in open_records if key)
    lines_by_key = defaultdict(list)
    for line, key in open_lines:
        if key:
            lines_by_key[key].append(line)
    proposals: dict[Any, set] = {}
    for record, key in open_records:
        if not key or record_keys[key] != 1 or len(lines_by_key[key]) != 1:
            continue
        line = lines_by_key[key][0]
        posted = to_date(line.get("posted_date"))
        anchors = [d for d in (to_date(value) for value in record.get("dates") or ()) if d]
        if not posted or not any(abs((posted - anchor).days) <= days for anchor in anchors):
            continue
        if not names_agree(record.get("party"), line.get("text")):
            continue
        proposals[line["transaction_id"]] = {record["record_id"]}
    return proposals


def reference_rule(records: list[dict], lines: list[dict]) -> dict:
    """Today's matcher, run as services.admin.demo_company.matcher_baseline runs it."""
    from validation.matching.bank_reconciliation import find_bank_match_candidates

    transactions = [{"transaction_id": t["transaction_id"], "amount": t["amount"], "currency": t.get("currency"),
                     "reference": t.get("reference") or None, "direction": t.get("direction")} for t in lines]
    proposals: dict[Any, set] = {}
    for record in records:
        found = find_bank_match_candidates({key: record.get(key) for key in
                                            ("record_id", "total_amount", "currency", "reference_number", "category")},
                                           transactions)
        if found["status"] == "MATCHED":
            proposals.setdefault(found["matched_bank_transaction_id"], set()).add(record["record_id"])
    return proposals


def score(truth: dict, lines: list[dict], proposals: dict) -> dict:
    """Score proposals against the known answer of every line, as demo_company.score_proposals does: a line is
    correct when every proposed id is in its answer, complete when equal, wrong when any proposed id is not in its
    answer (a line with no document included), missed when it has an answer and nothing was proposed."""
    result: Counter[str] = Counter()
    for line in lines:
        gold, proposed = set(truth.get(line["transaction_id"]) or ()), proposals.get(line["transaction_id"], set())
        result["bank_lines"] += 1
        result["lines_with_documents"] += bool(gold)
        if not proposed:
            result["missed"] += bool(gold)
        elif proposed <= gold:
            result["correct"] += 1
            result["complete"] += proposed == gold
        else:
            result["wrong"] += 1
    result["confirmed"] = result["correct"] + result["wrong"]
    keys = ("bank_lines", "lines_with_documents", "confirmed", "correct", "complete", "wrong", "missed")
    return {key: result[key] for key in keys}


def both_rules(records: list[dict], lines: list[dict], truth: dict) -> dict:
    reference = reference_rule(records, lines)
    taken_records = {rid for ids in reference.values() for rid in ids}
    wider = wider_rule(records, lines, taken_records=taken_records, taken_lines=set(reference))
    return {"reference": score(truth, lines, reference), "wider": score(truth, lines, wider),
            "both": score(truth, lines, {**reference, **wider})}


def known_supplier_flags(bills: list[dict], approvals: list[dict], needed=KNOWN_SUPPLIER_APPROVALS) -> dict:
    """{bill id: True} when its supplier had `needed` or more distinct bills approved by a person before the bill
    was uploaded. bills: id, supplier, uploaded_at. approvals: document_id, supplier, approved_at."""
    first_approval: dict[tuple, Any] = {}
    for row in approvals:
        if row["supplier"] is None:
            continue
        key = (row["supplier"], row["document_id"])
        if key not in first_approval or row["approved_at"] < first_approval[key]:
            first_approval[key] = row["approved_at"]
    by_supplier = defaultdict(list)
    for (supplier, document_id), moment in first_approval.items():
        by_supplier[supplier].append((moment, document_id))
    flags = {}
    for bill in bills:
        earlier = [doc for moment, doc in by_supplier.get(bill["supplier"], ())
                   if moment < bill["uploaded_at"] and doc != bill["id"]]
        flags[bill["id"]] = bill["supplier"] is not None and len(earlier) >= needed
    return flags


def _month_index(day: date) -> int:
    return day.year * 12 + day.month - 1


def recurring_flags(bills: list[dict], months=RECURRING_MONTHS, band=RECURRING_BAND) -> dict:
    """{bill id: True} for a regular monthly bill inside its band (bill.recurring): the supplier has a bill dated in
    each of the `months` calendar months before this bill's month, and this amount is within `band` of the median
    of those bills. bills: id, supplier, day, amount."""
    by_supplier = defaultdict(list)
    for bill in bills:
        if bill["supplier"] and bill["day"] and bill["amount"] is not None:
            by_supplier[bill["supplier"]].append(bill)
    flags = {}
    for bill in bills:
        flags[bill["id"]] = False
        if not (bill["supplier"] and bill["day"] and bill["amount"] is not None):
            continue
        month = _month_index(bill["day"])
        wanted = set(range(month - months, month))
        earlier = [b for b in by_supplier[bill["supplier"]] if _month_index(b["day"]) in wanted]
        if {_month_index(b["day"]) for b in earlier} != wanted:
            continue
        middle = Decimal(str(median([b["amount"] for b in earlier])))
        flags[bill["id"]] = middle > 0 and abs(bill["amount"] - middle) <= middle * band
    return flags


def daily_load(items: list[dict], cap=DAILY_ITEM_CAP) -> dict:
    """items: day, amount. The busiest day, and the days over the per-lane item cap."""
    counts: Counter[date] = Counter()
    values: defaultdict[date, Decimal] = defaultdict(Decimal)
    for item in items:
        if item["day"] is None:
            continue
        counts[item["day"]] += 1
        values[item["day"]] += item["amount"] or Decimal(0)
    days = {day: (counts[day], values[day]) for day in counts}
    if not days:
        return {"items": len(items), "days": 0, "busiest_day": None, "busiest_count": 0, "busiest_value": "0.00",
                "days_over_item_cap": 0}
    busiest = max(days, key=lambda d: (days[d][0], days[d][1]))
    return {"items": len(items), "days": len(days), "busiest_day": busiest.isoformat(),
            "busiest_count": days[busiest][0], "busiest_value": f"{days[busiest][1]:.2f}",
            "days_over_item_cap": sum(1 for count, _ in days.values() if count > cap)}


def value_cap_days(items: list[dict], cap=DAILY_VALUE_CAP) -> dict:
    totals: defaultdict[date, Decimal] = defaultdict(Decimal)
    for item in items:
        if item["day"] is not None:
            totals[item["day"]] += item["amount"] or Decimal(0)
    top = max(totals.values(), default=Decimal(0))
    return {"days": len(totals), "days_over_value_cap": sum(1 for value in totals.values() if value > cap),
            "highest_day_value": f"{top:.2f}"}


def under(amounts: list[Decimal], limit: Decimal) -> dict:
    return figure(sum(1 for value in amounts if value <= limit), len(amounts))


# --------------------------------------------------------------------------------------------- database part

def open_read_only(url: str, *, allow_remote=False):
    """A connection whose session and transaction are both read-only. Refuses a non-local database by default."""
    import psycopg
    from psycopg.rows import dict_row

    if not url:
        raise RefusedError("DATABASE_URL is not set.")
    reason = remote_reason(url)
    if reason and not allow_remote:
        raise RefusedError(f"{reason} A run against a database that is not on this machine needs Jonathan's "
                           "approval (plan, AG-02); pass --allow-remote only with it.")
    conn = psycopg.connect(url, row_factory=dict_row, autocommit=False,
                           options="-c default_transaction_read_only=on -c statement_timeout=300000")
    conn.read_only = True
    row = conn.execute("SHOW transaction_read_only").fetchone()
    if not row or row["transaction_read_only"] != "on":
        conn.close()
        raise RefusedError("The connection did not open read-only.")
    # A query takes the transaction's snapshot; after it PostgreSQL refuses SET TRANSACTION READ WRITE, so the
    # report's one transaction stays read-only whatever runs later (SHOW alone takes no snapshot).
    conn.execute("SELECT 1")
    return conn


def companies(db, selectors=()):
    rows = db.execute("""SELECT t.id, t.tenant_code, t.name FROM tenants t
        WHERE EXISTS (SELECT 1 FROM documents d WHERE d.tenant_id=t.id)
           OR EXISTS (SELECT 1 FROM erp_document_headers h WHERE h.tenant_id=t.id)
           OR EXISTS (SELECT 1 FROM bank_transactions b WHERE b.tenant_id=t.id)
        ORDER BY t.name""").fetchall()
    if not selectors:
        return rows
    wanted = [s.lower() for s in selectors]
    return [r for r in rows if any(s in {str(r["id"]).lower(), (r["tenant_code"] or "").lower()}
                                   or s in (r["name"] or "").lower() for s in wanted)]


def as_of_date(db, tenant) -> date:
    row = db.execute("""SELECT GREATEST(
            (SELECT max(posted_date) FROM bank_transactions WHERE tenant_id=%(t)s),
            (SELECT max(journal_date) FROM journal_headers WHERE tenant_id=%(t)s),
            (SELECT max(document_date) FROM erp_document_headers WHERE tenant_id=%(t)s),
            (SELECT max(invoice_date) FROM standardised_records WHERE tenant_id=%(t)s)) AS day""",
                     {"t": tenant}).fetchone()
    return row["day"] or date.today()


def _documents(db, tenant):
    return db.execute("""SELECT d.id, d.tenant_id, d.kind, d.category, d.status, d.uploaded_at, d.document_code,
            r.id AS record_id, r.record_code, r.total_amount, r.invoice_date, r.supplier_name, r.buyer_name
        FROM documents d
        LEFT JOIN LATERAL (SELECT * FROM standardised_records s WHERE s.document_id=d.id AND s.tenant_id=d.tenant_id
                           ORDER BY s.revision_number DESC LIMIT 1) r ON TRUE
        WHERE d.tenant_id=%s AND d.excluded_at IS NULL ORDER BY d.uploaded_at, d.id""", (tenant,)).fetchall()


def _bank_lines(db, tenant):
    return db.execute("""SELECT t.id, t.import_id, t.posted_date, t.description, t.reference, t.direction,
            t.signed_amount_decimal AS signed, t.currency, t.status
        FROM bank_transactions t JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
        WHERE t.tenant_id=%s AND i.status='confirmed' ORDER BY t.posted_date, t.source_row""", (tenant,)).fetchall()


def _workload():
    """services/routes/reporting/workload.py, loaded the way the app loads it (main first: it imports the routes)."""
    import main  # noqa: F401
    from services.routes.reporting import workload

    return workload


def human_steps(db, tenant, documents, workload_docs, headers, lines):
    """Steps per item by item type. Documents: the workload screen's touches plus every other audited action by a
    person on the document or its record. Typed documents and bank lines: audited actions by a person on them."""
    workload = _workload()

    counted_by_collect = {workload.TYPE_CHOICE, workload.LINE_ADDED, workload.REVIEW_SESSION, *workload.DECISIONS}
    doc_of = {}
    for d in documents:
        doc_of[str(d["id"])] = str(d["id"])
    for row in db.execute("SELECT id, record_code, document_id FROM standardised_records WHERE tenant_id=%s",
                          (tenant,)).fetchall():
        doc_of.setdefault(str(row["id"]), str(row["document_id"]))
        doc_of.setdefault(row["record_code"], str(row["document_id"]))
    header_type = {str(h["id"]): h["document_type"] for h in headers}
    line_ids = {str(t["id"]) for t in lines}
    import_ids = {str(t["import_id"]) for t in lines}

    kind_of = {str(d["id"]): d["kind"] for d in documents}
    doc_steps = {key: 0 for key in kind_of}
    doc_actions = defaultdict(Counter)
    for doc in workload_docs:
        key = doc["id"]
        if key not in doc_steps:
            continue
        doc_steps[key] += doc["touches"]
        for name in ("fieldEdits", "lineItemChanges", "typeChoices"):
            doc_actions[kind_of[key]][name] += doc[name]
        for label, count in doc["decisionsByType"].items():
            doc_actions[kind_of[key]][label] += count
    header_steps = {key: 0 for key in header_type}
    header_actions = defaultdict(Counter)
    line_steps = {key: 0 for key in line_ids}
    line_actions = Counter()
    import_steps = {key: 0 for key in import_ids}
    import_actions = Counter()
    for row in db.execute("""SELECT resource, action, details FROM audit_logs
            WHERE tenant_id=%s AND role = ANY(%s)""", (tenant, list(HUMAN_ROLES))).fetchall():
        resource, action = row["resource"] or "", row["action"]
        if resource in doc_of:
            if resource == doc_of[resource] and action in counted_by_collect:
                continue  # already a touch in workload.collect
            key = doc_of[resource]
            if key in doc_steps:
                doc_steps[key] += 1
                doc_actions[kind_of[key]][action] += 1
        elif resource in header_type:
            header_steps[resource] += 1
            header_actions[header_type[resource]][action] += 1
        elif resource in line_ids:
            line_steps[resource] += 1
            line_actions[action] += 1
        elif resource in import_ids:
            import_steps[resource] += 1
            import_actions[action] += 1
        else:
            named = [value for value in UUID_RE.findall(row["details"] or "") if value in line_ids]
            if named:  # e.g. ledger.supplier_payment_posted names the line in details.transactionId
                line_steps[named[0]] += 1
                line_actions[action] += 1
    result = {}
    for kind in DOCUMENT_KINDS:
        items = {key: count for key, count in doc_steps.items() if kind_of[key] == kind}
        if items:
            result[f"scanned {kind}"] = steps_summary(items, doc_actions[kind])
    for kind in sorted(set(header_type.values())):
        items = {key: count for key, count in header_steps.items() if header_type[key] == kind}
        result[f"typed {kind}"] = steps_summary(items, header_actions[kind])
    if line_steps:
        result["bank line"] = steps_summary(line_steps, line_actions)
        result["bank statement import"] = steps_summary(import_steps, import_actions)
    return result


def company_report(db, tenant_row, as_of=None) -> dict:
    from services.review import readiness

    workload = _workload()
    tenant = tenant_row["id"]
    documents = _documents(db, tenant)
    lines = _bank_lines(db, tenant)
    headers = db.execute("""SELECT id, document_type, status, total_amount, document_date FROM erp_document_headers
        WHERE tenant_id=%s""", (tenant,)).fetchall()
    _zone, workload_docs = workload.collect(db, tenant)
    edited = {d["id"] for d in workload_docs if d["fieldEdits"] or d["lineItemChanges"] or d["typeChoices"]}
    reasons, fields, _policy = readiness.assess_documents(db, tenant, [dict(d) for d in documents])

    # Amount, date and supplier per document: the newest saved record, else the current reading.
    facts = {}
    for d in documents:
        key = str(d["id"])
        summary = readiness.summary_values(d, fields.get(key, []))
        amount = to_decimal(d["total_amount"]) if d["total_amount"] is not None else to_decimal(summary["total"])
        name = d["supplier_name"] if d["category"] == "accounts_payable" else d["buyer_name"]
        facts[key] = {"id": key, "kind": d["kind"], "category": d["category"], "uploaded_at": d["uploaded_at"],
                      "amount": amount, "supplier": supplier_key(name or summary["supplier"]),
                      "day": to_date(d["invoice_date"]) or to_date(summary["date"]) or to_date(d["uploaded_at"])}

    report = {"company": tenant_row["name"], "code": tenant_row["tenant_code"], "as_of": None,
              "steps_per_item": human_steps(db, tenant, documents, workload_docs, headers, lines)}

    # Supplier bills.
    bills = [facts[str(d["id"])] for d in documents
             if d["category"] == "accounts_payable" and d["kind"] in BILL_KINDS]
    bill_ids = {b["id"] for b in bills}
    approvals = [{"document_id": r["resource"], "approved_at": r["created_at"],
                  "supplier": facts[r["resource"]]["supplier"]}
                 for r in db.execute("""SELECT resource, created_at FROM audit_logs WHERE tenant_id=%s
                     AND action='document.approved' AND role = ANY(%s)""", (tenant, list(HUMAN_ROLES))).fetchall()
                 if r["resource"] in bill_ids]
    known = known_supplier_flags(bills, approvals)
    recurring = recurring_flags(bills)
    priced = [b for b in bills if b["amount"] is not None]
    amounts = [b["amount"] for b in priced]
    report["bills"] = {
        "bills": len(bills), "no_amount_yet": len(bills) - len(priced),
        "known_supplier": figure(sum(known.values()), len(bills)),
        "known_supplier_under_amount_limit": figure(
            sum(1 for b in priced if known[b["id"]] and b["amount"] <= AMOUNT_LIMIT), len(priced)),
        "recurring_in_band": figure(sum(recurring.values()), len(bills)),
        "recurring_in_band_under_amount_limit": figure(
            sum(1 for b in priced if recurring[b["id"]] and b["amount"] <= AMOUNT_LIMIT), len(priced)),
        "under_amount_limit": under(amounts, AMOUNT_LIMIT), "under_amount_ceiling": under(amounts, AMOUNT_CEILING)}

    receipts = [facts[str(d["id"])] for d in documents if d["kind"] == "receipt"]
    receipt_amounts = [r["amount"] for r in receipts if r["amount"] is not None]
    report["receipts"] = {"receipts": len(receipts), "no_amount_yet": len(receipts) - len(receipt_amounts),
                          "under_small_limit": under(receipt_amounts, SMALL_LIMIT),
                          "under_small_ceiling": under(receipt_amounts, SMALL_CEILING)}

    # Bank lines.
    kinds = {str(t["id"]): charge_kind(t["description"]) for t in lines}
    right_way = [t for t in lines if (kinds[str(t["id"])] == "charge" and t["direction"] == "money_out")
                 or (kinds[str(t["id"])] == "interest" and t["direction"] == "money_in")]
    small_charges = [t for t in right_way if abs(t["signed"]) <= SMALL_LIMIT]
    out = [abs(t["signed"]) for t in lines if t["direction"] == "money_out"]
    report["bank_lines"] = {
        "lines": len(lines),
        "looks_like_charge_or_interest": figure(sum(1 for k in kinds.values() if k), len(lines)),
        "charge_or_interest_right_direction": figure(len(right_way), len(lines)),
        "charge_or_interest_under_small_limit": figure(len(small_charges), len(lines)),
        "payments_money_out": len(out),
        "payments_under_amount_limit": under(out, AMOUNT_LIMIT),
        "payments_under_amount_ceiling": under(out, AMOUNT_CEILING)}

    # Fully verified documents (the fields_verified fact).
    with_extraction = [key for key in facts if not any(r["code"] == "extraction_not_succeeded" for r in reasons[key])]
    verified = [key for key in with_extraction
                if key not in edited and not {r["code"] for r in reasons[key]} & NOT_VERIFIED]
    report["fully_verified"] = {"documents": len(facts), "without_current_extraction": len(facts) - len(with_extraction),
                                "fully_verified": figure(len(verified), len(with_extraction))}

    # Daily caps, on the items each posting lane could take under its limit.
    lane_items = {
        "receipt.small": [r for r in receipts if r["amount"] is not None and r["amount"] <= SMALL_LIMIT],
        "bill.known_supplier": [b for b in priced if known[b["id"]] and b["amount"] <= AMOUNT_LIMIT],
        "bill.recurring": [b for b in priced if recurring[b["id"]] and b["amount"] <= AMOUNT_LIMIT],
        "bank.charge": [{"id": str(t["id"]), "day": t["posted_date"], "amount": abs(t["signed"])} for t in small_charges],
    }
    union = {item["id"]: item for items in lane_items.values() for item in items}
    report["daily_caps"] = {"per_lane": {lane: daily_load(items) for lane, items in lane_items.items()},
                            "posting_lanes_together": value_cap_days(list(union.values()))}

    # Overdue invoices in the first reminder stage.
    as_of = as_of or as_of_date(db, tenant)
    report["as_of"] = as_of.isoformat()
    report["reminders"] = first_stage_invoices(db, tenant, as_of)
    return report


def first_stage_invoices(db, tenant, as_of: date) -> dict:
    from services.collections import positions as collections

    invoices = [invoice for pos in collections.positions(db, tenant, as_of) for invoice in pos["invoices"]]
    overdue = [i for i in invoices if i["overdue"]]
    friendly = [i for i in overdue if FRIENDLY_DAYS[0] <= i["daysOverdue"] <= FRIENDLY_DAYS[1]]
    return {"open_invoices": len(invoices), "overdue_invoices": len(overdue),
            "first_stage": figure(len(friendly), len(overdue)),
            "first_stage_3_days_or_more": figure(sum(1 for i in friendly if i["daysOverdue"] >= REMINDER_MIN_DAYS),
                                                 len(overdue))}


def database_report(url, selectors=(), as_of=None, allow_remote=False) -> dict:
    conn = open_read_only(url, allow_remote=allow_remote)
    try:
        # psycopg opens the report's one transaction as BEGIN READ ONLY (conn.read_only); check it, then report.
        if conn.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] != "on":
            raise RefusedError("The report's transaction is not read-only.")
        return {"read_only": True,
                "companies": [company_report(conn, row, as_of) for row in companies(conn, selectors)]}
    finally:
        conn.rollback()
        conn.close()


# --------------------------------------------------------------------------------------------- known answers

def pack_case(folder) -> tuple[list[dict], list[dict], dict]:
    """Records, lines and answers for one company pack, built as demo_company.matcher_baseline builds them, with the
    names and dates the wider rule needs."""
    from ai.synthetic.company_pack import read_bank_file
    from services.admin.demo_company import bank_file_month, read_csv

    folder = Path(folder)
    pack = json.loads((folder / "pack.json").read_text(encoding="utf-8"))
    months = pack["period"]["months"]
    names = {row["contact_id"]: row["name"] for row in read_csv(folder / "contacts.csv")}
    records = []
    for doc in read_csv(folder / "documents.csv"):
        if doc["month"] in months:
            records.append({"record_id": doc["document_id"], "total_amount": doc["total"], "currency": "MYR",
                            "reference_number": doc["document_number"], "party": doc["counterparty_name"],
                            "dates": (doc["document_date"], doc["due_date"]), "kind": PACK_KINDS.get(doc["kind"]),
                            "category": "accounts_receivable" if doc["direction"] == "sales" else "accounts_payable"})
    for item in read_csv(folder / "opening_balances.csv"):
        if item["row_type"] in {"receivable", "payable"}:
            records.append({"record_id": item["item_id"], "total_amount": item["debit"] or item["credit"],
                            "currency": "MYR", "reference_number": item["document_number"],
                            "party": names.get(item["contact_id"]), "dates": (item["document_date"], item["due_date"]),
                            "category": "accounts_receivable" if item["row_type"] == "receivable" else "accounts_payable"})
    lines = []
    for month in months:
        name = f"bank_{month}.csv"
        for number, row in enumerate(read_bank_file(folder / name, pack["bank"]["layout"]), 1):
            lines.append({"transaction_id": (name, number), "amount": abs(row["amount"]), "currency": "MYR",
                          "reference": row["reference"] or None, "posted_date": row["posted_date"],
                          "text": f"{row['reference'] or ''} {row['description'] or ''}",
                          "description": row["description"],
                          "direction": "money_in" if row["amount"] > 0 else "money_out"})
    truth = {(row["bank_file"], int(row["source_row"])): {i for i in row["document_ids"].split(";") if i}
             for row in read_csv(folder / "expected_matches.csv") if bank_file_month(row["bank_file"]) in months}
    return records, lines, truth


def knt_case() -> tuple[list[dict], list[dict], dict]:
    """The KNT fixture's original books (ai/synthetic/knt_pack.py): every bank line names its documents."""
    from ai.synthetic.knt_pack import CONTACTS, original_books

    sales, purchases, bank = original_books()
    records = []
    for doc, sold in [(d, True) for d in sales] + [(d, False) for d in purchases]:
        # Money comes in for a sale or a supplier's credit note, and goes out for a purchase or a refund to a customer.
        money_in = sold != (doc.kind in {"credit-note", "credit_note"})
        records.append({"record_id": doc.number, "total_amount": doc.total, "currency": "MYR",
                        "reference_number": doc.number, "party": CONTACTS[doc.contact][1],
                        "dates": (doc.issued, doc.due),
                        "kind": None if sold else {"invoice": "bill", "bill": "bill", "receipt": "receipt"}.get(doc.kind),
                        "category": "accounts_receivable" if money_in else "accounts_payable"})
    lines, truth = [], {}
    for line in bank:
        lines.append({"transaction_id": line.reference, "amount": abs(line.amount), "currency": "MYR",
                      "reference": line.reference, "posted_date": line.posted,
                      "text": f"{line.reference} {line.description}", "description": line.description,
                      "direction": "money_in" if line.amount > 0 else "money_out"})
        if line.kind in {"refund", "debit"}:
            truth[line.reference] = {line.reference}  # the note itself, printed as the reference
        else:
            truth[line.reference] = {number for number, _amount in line.targets}
    return records, lines, truth


def world_case(size="uat") -> dict:
    """The DATA-04 world, in memory: {company: (records, lines, truth)}, built as cases.matcher_report builds it."""
    from ai.synthetic.world.books import build_world, month_days
    from ai.synthetic.world.cases import build_cases

    book = build_cases(build_world(size))
    last = month_days(len(book.world.months) - 1)[1].isoformat()
    result = {}
    for code, c in book.companies.items():
        records = [{"record_id": d.item_id, "total_amount": str(d.total), "currency": "MYR",
                    "reference_number": d.number, "party": c.contact(d.contact).name, "dates": (d.issued, d.due),
                    "kind": {"supplier_bill": "bill", "receipt": "receipt"}.get(d.kind),
                    "category": "accounts_receivable" if d.kind == "sales_invoice" else "accounts_payable"}
                   for d in c.all_documents() if d.kind != "credit_note" and d.issued <= last]
        lines = [line for s in book.statements[code] for line in s.lines]
        rows = [{"transaction_id": line.item_id, "amount": abs(line.amount), "currency": "MYR",
                 "reference": line.reference, "posted_date": line.posted_date,
                 "text": f"{line.reference or ''} {line.description or ''}", "description": line.description,
                 "direction": "money_in" if line.amount > 0 else "money_out"} for line in lines]
        result[code] = (records, rows, {line.item_id: set(line.matches) for line in lines})
    return result


def merge_daily(loads: list[dict]) -> dict:
    """Combine per-company daily loads: the busiest day of any one company, and the days over the cap summed. The
    caps are per company, so days are never added up across companies."""
    if not loads:
        return daily_load([])
    busiest = max(loads, key=lambda load: (load["busiest_count"], Decimal(load["busiest_value"])))
    return {"items": sum(load["items"] for load in loads), "days": sum(load["days"] for load in loads),
            "busiest_day": busiest["busiest_day"], "busiest_count": busiest["busiest_count"],
            "busiest_value": busiest["busiest_value"],
            "days_over_item_cap": sum(load["days_over_item_cap"] for load in loads)}


def printed_limits(records: list[dict], lines: list[dict]) -> dict:
    """The 4.7 limit shares on the printed totals of a known-answer data set, where the database has no amount
    (an upload the reader could not price). Bills and receipts are the records tagged with that kind; payments are
    the money-out lines; the daily caps use each item's own date. Records and lines carry `company` when the set
    holds several companies: suppliers and days are then kept apart per company."""
    def item(record):
        key = supplier_key(record.get("party"))
        return {"id": record["record_id"], "amount": to_decimal(record["total_amount"]),
                "day": to_date((record.get("dates") or (None,))[0]),
                "supplier": (record.get("company"), key) if key else None, "company": record.get("company")}

    bills = [item(r) for r in records if r.get("kind") == "bill"]
    receipts = [item(r) for r in records if r.get("kind") == "receipt"]
    recurring = recurring_flags(bills)
    kinds = [(t, charge_kind(t.get("description"))) for t in lines]
    right_way = [t for t, kind in kinds if (kind, t["direction"]) in {("charge", "money_out"), ("interest", "money_in")}]
    small_charges = [{"id": str(t["transaction_id"]), "day": to_date(t["posted_date"]), "amount": t["amount"],
                      "company": t.get("company")} for t in right_way if t["amount"] <= SMALL_LIMIT]
    out = [t["amount"] for t in lines if t["direction"] == "money_out"]
    small_receipts = [r for r in receipts if r["amount"] <= SMALL_LIMIT]

    def per_company(items):
        groups = defaultdict(list)
        for entry in items:
            groups[entry["company"]].append(entry)
        return merge_daily([daily_load(group) for group in groups.values()])

    return {
        "bills": len(bills), "receipts": len(receipts), "lines": len(lines),
        "bills_under_amount_limit": under([b["amount"] for b in bills], AMOUNT_LIMIT),
        "bills_under_amount_ceiling": under([b["amount"] for b in bills], AMOUNT_CEILING),
        "recurring_in_band": figure(sum(recurring.values()), len(bills)),
        "recurring_in_band_under_amount_limit": figure(
            sum(1 for b in bills if recurring[b["id"]] and b["amount"] <= AMOUNT_LIMIT), len(bills)),
        "receipts_under_small_limit": under([r["amount"] for r in receipts], SMALL_LIMIT),
        "receipts_under_small_ceiling": under([r["amount"] for r in receipts], SMALL_CEILING),
        "looks_like_charge_or_interest": figure(sum(1 for _, kind in kinds if kind), len(lines)),
        "charge_or_interest_right_direction": figure(len(right_way), len(lines)),
        "charge_or_interest_under_small_limit": figure(len(small_charges), len(lines)),
        "payments_under_amount_limit": under(out, AMOUNT_LIMIT),
        "payments_under_amount_ceiling": under(out, AMOUNT_CEILING),
        "daily": {"receipt.small": per_company(small_receipts), "bank.charge": per_company(small_charges),
                  "bills under the amount limit": per_company([b for b in bills if b["amount"] <= AMOUNT_LIMIT])},
    }


def total(scores: list[dict]) -> dict:
    out: Counter[str] = Counter()
    for item in scores:
        out.update(item)
    return dict(out)


def known_answers(packs=PACKS, pack_root=None, knt=True, worlds=("uat", "full")) -> dict:
    from services.admin.demo_company import PACK_ROOT, pack_folder

    result: dict[str, Any] = {"packs": {}, "knt": None, "worlds": {}, "printed_limits": {}}
    for key in packs:
        records, lines, truth = pack_case(pack_folder(key, pack_root or PACK_ROOT))
        result["packs"][key] = both_rules(records, lines, truth)
        result["printed_limits"][f"pack {key}"] = printed_limits(records, lines)
    if packs:
        result["packs_total"] = {rule: total([v[rule] for v in result["packs"].values()])
                                 for rule in ("reference", "wider", "both")}
    if knt:
        case = knt_case()
        result["knt"] = both_rules(*case)
        result["printed_limits"]["KNT fixture"] = printed_limits(case[0], case[1])
    for size in worlds:
        cases = world_case(size)
        found = {code: both_rules(*case) for code, case in cases.items()}
        result["worlds"][size] = {"companies": found, "total": {rule: total([v[rule] for v in found.values()])
                                                                for rule in ("reference", "wider", "both")}}
        result["printed_limits"][f"world {size} ({len(cases)} companies)"] = printed_limits(
            [{**r, "company": code} for code, case in cases.items() for r in case[0]],
            [{**t, "company": code} for code, case in cases.items() for t in case[1]])
    return result


# --------------------------------------------------------------------------------------------- printing

def _rule_rows(name, rules):
    rows = []
    for rule in ("reference", "wider", "both"):
        s = rules[rule]
        rows.append(f"| {name} | {rule} | {s['confirmed']} | {s['correct']} | {s['wrong']} | {s['complete']} | "
                    f"{s['missed']} | {s['lines_with_documents']} | {s['bank_lines']} |")
    return rows


def markdown(report: dict) -> str:
    out = [f"# AG-02 opportunity report ({report['version']})", "",
           (f"Limits (plan 4.7): amount RM {AMOUNT_LIMIT} (ceiling RM {AMOUNT_CEILING}); small items RM {SMALL_LIMIT} "
           f"(ceiling RM {SMALL_CEILING}); daily cap {DAILY_ITEM_CAP} items per lane, RM {DAILY_VALUE_CAP} per company."),
           "Each figure is count / denominator (share)."]
    database = report.get("database")
    for company in (database or {}).get("companies", []):
        out += ["", f"## {company['company']} ({company['code']}), as of {company['as_of']}", "",
                "### Human steps per item today", "",
                "| Item type | Items | Items with a step | Steps | Mean | Median | Steps by action |",
                "|---|---|---|---|---|---|---|"]
        for kind, s in company["steps_per_item"].items():
            actions = ", ".join(f"{k} {v}" for k, v in s["by_action"].items() if v) or "none"
            out.append(f"| {kind} | {s['items']} | {show(s['with_steps'])} | {s['steps']} | {s['mean']} | "
                       f"{s['median']} | {actions} |")
        b, r, k = company["bills"], company["receipts"], company["bank_lines"]
        f, m = company["fully_verified"], company["reminders"]
        out += ["", "### Lane ceilings and limits", "", "| Figure | Value |", "|---|---|",
                f"| Bills from a supplier with 3 or more earlier approvals | {show(b['known_supplier'])} |",
                (f"| ... and at or under RM {AMOUNT_LIMIT} (of bills with an amount) | "
                f"{show(b['known_supplier_under_amount_limit'])} |"),
                f"| Regular monthly bills inside the 10% band | {show(b['recurring_in_band'])} |",
                (f"| ... and at or under RM {AMOUNT_LIMIT} (of bills with an amount) | "
                f"{show(b['recurring_in_band_under_amount_limit'])} |"),
                f"| Bills at or under RM {AMOUNT_LIMIT} | {show(b['under_amount_limit'])} |",
                f"| Bills at or under RM {AMOUNT_CEILING} | {show(b['under_amount_ceiling'])} |",
                f"| Bills with no amount yet (left out of amount shares) | {b['no_amount_yet']} of {b['bills']} |",
                f"| Receipts at or under RM {SMALL_LIMIT} | {show(r['under_small_limit'])} |",
                f"| Receipts at or under RM {SMALL_CEILING} | {show(r['under_small_ceiling'])} |",
                f"| Receipts with no amount yet | {r['no_amount_yet']} of {r['receipts']} |",
                f"| Bank lines that look like a charge or interest | {show(k['looks_like_charge_or_interest'])} |",
                f"| ... with the right direction | {show(k['charge_or_interest_right_direction'])} |",
                f"| ... and at or under RM {SMALL_LIMIT} | {show(k['charge_or_interest_under_small_limit'])} |",
                f"| Payments (money-out lines) at or under RM {AMOUNT_LIMIT} | {show(k['payments_under_amount_limit'])} |",
                f"| Payments at or under RM {AMOUNT_CEILING} | {show(k['payments_under_amount_ceiling'])} |",
                f"| Documents with every required field verified, nobody edited | {show(f['fully_verified'])} |",
                (f"| Documents without a current extraction (left out) | {f['without_current_extraction']} of "
                f"{f['documents']} |"),
                f"| Overdue invoices in the first reminder stage (1-14 days) | {show(m['first_stage'])} |",
                f"| ... at least 3 days overdue | {show(m['first_stage_3_days_or_more'])} |",
                f"| Open invoices / overdue invoices | {m['open_invoices']} / {m['overdue_invoices']} |",
                "", "### Daily caps", "",
                ("| Lane | Items under its limit | Days with items | Busiest day | Items that day | Value that day | "
                f"Days over {DAILY_ITEM_CAP} |"), "|---|---|---|---|---|---|---|"]
        for lane, s in company["daily_caps"]["per_lane"].items():
            out.append(f"| {lane} | {s['items']} | {s['days']} | {s['busiest_day'] or '-'} | {s['busiest_count']} | "
                       f"{s['busiest_value']} | {s['days_over_item_cap']} |")
        v = company["daily_caps"]["posting_lanes_together"]
        out.append(f"\nPosting lanes together: {v['days']} days with items, highest day RM {v['highest_day_value']}, "
                   f"{v['days_over_value_cap']} days over RM {DAILY_VALUE_CAP}.")
    answers = report.get("known_answers")
    if answers:
        out += ["", "## Bank rules against known answers", "",
                "| Company | Rule | Confirmed | Correct | Wrong | Complete | Missed | Lines with documents | Lines |",
                "|---|---|---|---|---|---|---|---|---|"]
        for key, rules in answers["packs"].items():
            out += _rule_rows(f"pack {key}", rules)
        if answers.get("packs_total"):
            out += _rule_rows("**three packs**", answers["packs_total"])
        if answers.get("knt"):
            out += _rule_rows("KNT fixture", answers["knt"])
        for size, found in answers["worlds"].items():
            for code, rules in found["companies"].items():
                out += _rule_rows(f"world {size} {code}", rules)
            out += _rule_rows(f"**world {size}**", found["total"])
        out += printed_limits_markdown(answers.get("printed_limits") or {})
    return "\n".join(out) + "\n"


PRINTED_ROWS = (
    ("bills_under_amount_limit", f"Bills at or under RM {AMOUNT_LIMIT}"),
    ("bills_under_amount_ceiling", f"Bills at or under RM {AMOUNT_CEILING}"),
    ("recurring_in_band", "Regular monthly bills inside the 10% band"),
    ("recurring_in_band_under_amount_limit", f"... and at or under RM {AMOUNT_LIMIT}"),
    ("receipts_under_small_limit", f"Receipts at or under RM {SMALL_LIMIT}"),
    ("receipts_under_small_ceiling", f"Receipts at or under RM {SMALL_CEILING}"),
    ("looks_like_charge_or_interest", "Bank lines that look like a charge or interest"),
    ("charge_or_interest_right_direction", "... with the right direction"),
    ("charge_or_interest_under_small_limit", f"... and at or under RM {SMALL_LIMIT}"),
    ("payments_under_amount_limit", f"Payments (money-out lines) at or under RM {AMOUNT_LIMIT}"),
    ("payments_under_amount_ceiling", f"Payments at or under RM {AMOUNT_CEILING}"),
)


def printed_limits_markdown(limits: dict) -> list[str]:
    if not limits:
        return []
    names = list(limits)
    out = ["", "## Limits on the printed totals of the known-answer data", "",
           "| Figure | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for key, label in PRINTED_ROWS:
        out.append(f"| {label} | " + " | ".join(show(limits[n][key]) for n in names) + " |")
    out.append("| Busiest day: small receipts / small charges / bills under the limit | " + " | ".join(
        " / ".join(str(limits[n]["daily"][lane]["busiest_count"]) for lane in
                   ("receipt.small", "bank.charge", "bills under the amount limit")) for n in names) + " |")
    out.append(f"| Days over {DAILY_ITEM_CAP} items (same three) | " + " | ".join(
        " / ".join(str(limits[n]["daily"][lane]["days_over_item_cap"]) for lane in
                   ("receipt.small", "bank.charge", "bills under the amount limit")) for n in names) + " |")
    return out


def default(value):
    if isinstance(value, (Decimal, date, datetime)):
        return str(value)
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(type(value))


def build_parser():
    parser = argparse.ArgumentParser(description="AG-02 workload baseline and lane ceilings (read-only).")
    parser.add_argument("--database-url", default=None, help="defaults to DATABASE_URL")
    parser.add_argument("--company", action="append", default=[], help="company id, code or part of its name")
    parser.add_argument("--as-of", type=date.fromisoformat, help="date for the reminder stage (default: per company, "
                                                                 "the latest date in its books)")
    parser.add_argument("--allow-remote", action="store_true",
                        help="allow a database that is not on this machine (needs Jonathan's approval)")
    parser.add_argument("--no-database", action="store_true", help="skip the database part")
    parser.add_argument("--no-known-answers", action="store_true", help="skip the bank rules on known answers")
    parser.add_argument("--world", default="uat,full",
                        help="DATA-04 world sizes for the bank rules, comma-separated, or 'none'")
    parser.add_argument("--pack-root", default=None, help="folder holding <pack>/pack.json")
    parser.add_argument("--json", help="also write the report as JSON to this file")
    parser.add_argument("--out", help="write the Markdown here instead of printing it")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    report: dict[str, Any] = {"version": VERSION}
    if not args.no_database:
        if args.database_url is None:
            from database import connection  # noqa: F401  loads the checkout's .env, as the app does
        url = args.database_url or os.environ.get("DATABASE_URL", "")
        try:
            report["database"] = database_report(url, args.company, args.as_of, args.allow_remote)
        except RefusedError as error:
            print(f"Refused: {error}", file=sys.stderr)
            return 2
    if not args.no_known_answers:
        worlds = () if args.world == "none" else tuple(w.strip() for w in args.world.split(",") if w.strip())
        report["known_answers"] = known_answers(pack_root=args.pack_root, worlds=worlds)
    text = markdown(report)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, default=default) + "\n", encoding="utf-8")
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
