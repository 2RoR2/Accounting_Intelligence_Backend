"""The bank reconciliation evidence pack: what it reads, and the words and sums its page and workbook share.

`collect` reads everything through the caller's connection, which `pack.snapshot` opens as one read-only transaction.
The figures come from `report_pack.bank_reconciliation`, whose trace says why each line and entry did or did not clear.
Everything below `collect` is a pure function of the snapshot.
"""
from __future__ import annotations

from decimal import Decimal

from services.evidence import PackError, PackRefusal
from services.evidence.marks import Box

KEY = "bank_reconciliation"
VERSION = 1
TITLE = "Bank reconciliation - evidence pack"
ZERO = Decimal("0.00")
# A field read with a lower score than this is highlighted. The reader's scores run from 0 to 1; no score is not low.
LOW_SCORE = Decimal("0.80")

# (report summary key, label), in the order the page and the workbook show them.
SUMMARY = (
    ("statementBalance", "Balance per bank statement"),
    ("bookOnlyTotal", "Add book entries not on the statement"),
    ("adjustedStatementBalance", "Adjusted statement balance"),
    ("bookBalance", "Balance per books"),
    ("statementOnlyTotal", "Add statement lines not in the books"),
    ("adjustedBookBalance", "Adjusted book balance"),
    ("difference", "Difference"),
)
COUNTS = (
    ("statementLines", "Statement lines up to the cut-off"),
    ("clearedLines", "Statement lines in the books"),
    ("clearedByDateAndAmount", "Cleared by same date and amount"),
)
NOT_CHECKED = (
    ("The statement balance is the one a person entered for the reconciliation period; it is not compared with the "
     "closing balance printed on the bank's file."),
    "Lines cleared by the same date and amount are pairings the report makes; no person or document confirmed them.",
    "Opening balance entries and reversed pairs are left out as reconciling items, as the report leaves them out.",
    ("Linked documents are listed with the page and box each figure was read from. Nobody compared them with the "
     "entries for this pack, and a box can be wrong."),
)
REPERFORM = (
    "Re-perform this reconciliation from the pack alone (aim for 10 minutes or less)",
    "1. On the PDF, note the Difference, the two adjusted balances and the exceptions listed first.",
    ("2. Statement lines sheet: filter 'In books' = No and add the Amount column. It must equal 'Add statement lines "
     "not in the books'."),
    "3. Book entries sheet: add the whole Amount column. It must equal 'Balance per books'.",
    ("4. Book entries sheet: filter 'On statement' = No and add Amount. It must equal 'Add book entries not on the "
     "statement'."),
    ("5. Basis sheet: take the period closing balance and add the statement lines dated after the period's end (none "
     "when the period ends on the cut-off). If the period had not closed by the cut-off, take its opening balance and "
     "add the lines from its first day. It must equal 'Balance per bank statement'."),
    ("6. With a calculator: statement balance + book entries not on the statement, and book balance + statement lines "
     "not in the books. Subtract. You should reach the same Difference."),
    "7. Pick three lines marked 'Same date and amount' and confirm the journal named has the same date and amount.",
    "8. Pick three figures on the Sources sheet and find each one inside its box on the Source pages sheet.",
    "9. Write down your start and end time, the difference you reached, and anything you could not find in the pack.",
)
AGENT_KEYS = ("bank", "close")  # the agents whose work a bank reconciliation can rest on
_EXCLUDED = {"opening": "Opening balance entry", "reversed": "Reversed by the cut-off",
             "before-first-line": "Before the first statement line", "zero": "Nets to zero on this account"}


# ------------------------------------------------------------------------------------------------ reading the books

def collect(db, user, as_of, *, bank_account_ref=None, account_id=None, action_id=None):
    """(snapshot, {document id: stored path}). The paths stay out of the snapshot: they are not evidence."""
    from fastapi import HTTPException

    from services.routes.reporting import report_pack

    tenant = user["tenant_id"]
    try:
        report = report_pack.bank_reconciliation(db, tenant, as_of, bank_account_ref, account_id, trace=True)
    except HTTPException as exc:
        raise PackRefusal(exc.status_code, "EVIDENCE_NO_RECONCILIATION", str(exc.detail)) from exc
    trace = report.pop("trace")
    lines, entries = trace["statementLines"], trace["bookEntries"]
    imports = {}
    for line in lines:
        imports.setdefault(line["importId"], line["fileSha256"])
    files = db.execute("""SELECT id::text AS id,row_count,input_format FROM bank_imports
        WHERE tenant_id=%s AND id=ANY(%s::uuid[]) ORDER BY id""", (tenant, list(imports))).fetchall()
    company = db.execute("SELECT name,registration_number FROM tenants WHERE id=%s", (tenant,)).fetchone()
    period = _period(db, tenant, report)
    documents, typed, paths = _documents(db, user, entries)
    snap = {
        "template": KEY, "templateVersion": VERSION, "tenantId": str(tenant),
        "company": {"name": company["name"], "registrationNumber": company["registration_number"]},
        "report": report, "statementLines": lines, "bookEntries": entries,
        "period": period and {"id": str(period["id"]), "startsOn": period["starts_on"], "endsOn": period["ends_on"],
                              "openingBalance": period["opening_balance"], "closingBalance": period["closing_balance"],
                              "status": period["status"]},
        "imports": [{"importId": f["id"], "sha256": imports[f["id"]], "rows": f["row_count"], "format": f["input_format"]}
                    for f in files],
        "agent": _agent(db, tenant, action_id, lines, imports, period) if action_id else None,
        "review": _review(period, report), "documents": documents, "typedDocuments": typed}
    return snap, paths


def _period(db, tenant, report):
    source = report["statementSource"]
    if not source:
        return None
    return db.execute("""SELECT p.*,(p.signed_off_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date AS signed_off_on,
            u.name AS reviewer,u.role AS reviewer_role
        FROM bank_reconciliation_periods p LEFT JOIN users u ON u.id=p.signed_off_by AND u.tenant_id=p.tenant_id
        WHERE p.tenant_id=%s AND p.id=%s""", (tenant, source["periodId"])).fetchone()


def ringgit(amount: Decimal) -> str:
    """RM with two places, or with more when the amount has them: a difference is never rounded to nothing."""
    cents = amount.quantize(Decimal("0.01"))
    return f"RM {cents if cents == amount else amount:,}"


def _review(period, report):
    """A review is a person's sign-off of this same period, only while the books still say what was signed, and only when
    the pack agrees: its difference is known and is exactly nothing."""
    difference = report["summary"]["difference"]
    reason = None
    if period is None:
        reason = "no reconciliation period is recorded"
    elif period["ends_on"] != report["asOf"]:
        reason = "no reconciliation period ends on this date"
    elif period["status"] != "completed" or period["reviewer_role"] not in ("accountant", "local_admin"):
        reason = "nobody has signed off this period"
    elif period["book_balance"] != report["summary"]["bookBalance"]:
        reason = "the books now show a different balance from the one that was signed off"
    elif difference is None:
        reason = "the statement balance is not known"
    elif difference != 0:
        reason = f"the pack shows a difference of {ringgit(difference)}"
    if reason:
        return {"status": "pending", "reviewer": None, "reviewedOn": None, "reason": reason}
    return {"status": "reviewed", "reviewer": period["reviewer"], "reviewedOn": period["signed_off_on"],
            "reason": "signed off this bank period in the app"}


def _agent(db, tenant, action_id, lines, imports, period):
    """The agent's action this pack is for: the company's own, live, carried out, and about this reconciliation."""
    action = db.execute("""SELECT a.id,a.seq,a.action,a.agent_key,a.actor_name,a.subject_type,a.subject_id,
            bool_or(e.event_type='executed') AS done,bool_or(e.event_type='undone') AS undone
        FROM agent_actions a LEFT JOIN agent_action_events e ON e.action_id=a.id AND e.tenant_id=a.tenant_id
        WHERE a.tenant_id=%s AND a.id=%s AND a.mode='live' AND a.agent_key=ANY(%s) GROUP BY a.id""",
                        (tenant, action_id, list(AGENT_KEYS))).fetchone()
    if not action:
        raise PackRefusal(404, "EVIDENCE_ACTION_NOT_FOUND", "No bank or close agent action has that id.")
    if not action["done"] or action["undone"]:
        raise PackRefusal(409, "EVIDENCE_ACTION_NOT_DONE", "That action was not carried out, or it was undone.")
    kind, subject = action["subject_type"], action["subject_id"]
    if kind == "reconciliation_candidate":
        row = db.execute("SELECT bank_transaction_id::text AS id FROM reconciliation_candidates WHERE tenant_id=%s AND id::text=%s",
                         (tenant, subject)).fetchone()
        kind, subject = "bank_transaction", row and row["id"]
    here = {"bank_transaction": {line["id"] for line in lines}, "bank_import": set(imports),
            "bank_reconciliation_period": {str(period["id"])} if period else set()}
    if subject not in here.get(kind, ()):
        raise PackRefusal(409, "EVIDENCE_ACTION_OTHER_WORK", "That action is not about this bank reconciliation.")
    return {"key": action["agent_key"], "name": action["actor_name"], "actionId": str(action["id"]),
            "actionSeq": action["seq"], "action": action["action"]}


def _documents(db, user, entries):
    """The documents behind the entries, what was read from each and where, and the entries typed in the app."""
    tenant, journals = user["tenant_id"], [entry["journalId"] for entry in entries]
    links = db.execute("""
        WITH paid AS (
            SELECT j.id AS journal_id,j.source_id AS settlement_id FROM journal_headers j
                WHERE j.tenant_id=%(tenant)s AND j.id=ANY(%(ids)s::uuid[]) AND j.source_type='settlement'
            UNION
            SELECT h.journal_id,h.settlement_id FROM erp_document_headers h
                WHERE h.tenant_id=%(tenant)s AND h.journal_id=ANY(%(ids)s::uuid[]) AND h.settlement_id IS NOT NULL)
        SELECT p.journal_id::text AS journal_id,r.document_id::text AS document_id,SUM(a.amount) AS amount
            FROM paid p
            JOIN settlement_allocations a ON a.tenant_id=%(tenant)s AND a.settlement_id=p.settlement_id AND a.status='active'
                AND NOT EXISTS (SELECT 1 FROM settlement_allocations undo
                                WHERE undo.tenant_id=a.tenant_id AND undo.reverses_allocation_id=a.id)
            JOIN standardised_records r ON r.tenant_id=a.tenant_id AND r.id=a.record_id
            GROUP BY p.journal_id,r.document_id
        UNION ALL
        SELECT j.id::text,j.source_id::text,NULL FROM journal_headers j
            WHERE j.tenant_id=%(tenant)s AND j.id=ANY(%(ids)s::uuid[]) AND j.source_type IN ('document','adjustment')
                AND j.source_id IS NOT NULL
        ORDER BY 1,2""", {"tenant": tenant, "ids": journals}).fetchall()
    amount_of = {entry["journalId"]: abs(entry["amount"]) for entry in entries}
    used = {}
    for link in links:
        amount = amount_of[link["journal_id"]] if link["amount"] is None else link["amount"]
        used.setdefault(link["document_id"], []).append({"journalId": link["journal_id"], "amount": amount})
    rows = db.execute("""SELECT d.id::text AS id,d.document_code,d.original_filename,d.kind,d.category,d.file_hash_sha256,
            d.storage_path FROM documents d WHERE d.tenant_id=%s AND d.id=ANY(%s::uuid[]) ORDER BY d.document_code,d.id""",
                      (tenant, list(used))).fetchall()
    allowed = visible_documents(db, user, list(used))
    read = {}
    for row in db.execute("""SELECT x.document_id::text AS document_id,f.field_key,f.field_label,f.current_value,f.raw_value,
                f.confidence,f.extraction_state,f.corrected_at IS NOT NULL AS corrected,f.evidence
            FROM raw_extractions x JOIN documents d ON d.id=x.document_id AND d.tenant_id=%s
            JOIN field_predictions f ON f.extraction_id=x.id AND f.document_id=x.document_id
            WHERE x.is_current AND x.document_id=ANY(%s::uuid[]) AND (f.current_value IS NOT NULL OR f.raw_value IS NOT NULL)
            ORDER BY x.document_id,f.field_key""", (tenant, sorted(allowed))):
        read.setdefault(row["document_id"], []).append(_figure(row))
    documents = [{
        "id": d["id"], "code": d["document_code"], "fileName": d["original_filename"] if d["id"] in allowed else None,
        "kind": d["kind"], "category": d["category"], "sha256": d["file_hash_sha256"],
        # A debit note on this side is the company's own claim on its supplier.
        "outside": d["category"] == "accounts_payable" and d["kind"] != "debit_note",
        "visible": d["id"] in allowed, "journals": used[d["id"]], "figures": read.get(d["id"], [])} for d in rows]
    typed = db.execute("""SELECT journal_id::text AS "journalId",document_type AS type,document_number AS number
        FROM erp_document_headers WHERE tenant_id=%s AND journal_id=ANY(%s::uuid[])
        ORDER BY document_number,journal_id""", (tenant, journals)).fetchall()
    return documents, typed, {d["id"]: d["storage_path"] for d in rows if d["id"] in allowed}


def visible_documents(db, user, ids) -> set[str]:
    """The ids of those documents this person may open, by the same rule as the document page."""
    from services.routes.home.lanes import ACCOUNTANT_DOCUMENT_VISIBILITY

    accountant = user["role"] == "accountant"
    rows = db.execute("SELECT d.id::text AS id FROM documents d WHERE d.tenant_id=%s AND d.id=ANY(%s::uuid[])"
                      + (f" AND {ACCOUNTANT_DOCUMENT_VISIBILITY}" if accountant else ""),
                      (user["tenant_id"], ids, *([user["id"]] * 2 if accountant else ()))).fetchall()
    return {row["id"] for row in rows}


def _figure(row):
    """One field as it was read. A stored box that cannot be trusted is left out rather than guessed."""
    figure = {"key": row["field_key"], "label": row["field_label"], "value": row["current_value"],
              "readText": row["raw_value"], "score": row["confidence"], "corrected": row["corrected"],
              "state": row["extraction_state"], "page": None, "box": None, "pageSize": None, "units": None}
    for place in row["evidence"]:
        if not isinstance(place, dict) or not isinstance(place.get("page"), int) or place["page"] < 1:
            continue
        if Box.stored(place.get("bbox"), place.get("page_size")):
            box, size = place["bbox"], place["page_size"]
            figure.update(page=place["page"], box={side: box[side] for side in "ltrb"},
                          pageSize={"width": size["width"], "height": size["height"]}, units=place.get("coordinate_units"))
            break
        figure["page"] = figure["page"] or place["page"]
    return figure


# ------------------------------------------------------------------------------------------------ words and sums

def is_low(figure) -> bool:
    return figure["score"] is not None and figure["score"] < LOW_SCORE


def exceptions(report):
    """Statement lines not in the books, then book entries not on the statement."""
    rows = [("On statement, not in books", r["date"], r["description"] or "", r["reference"] or "", r["amount"],
             r["bankTransactionId"]) for r in report["statementOnly"]]
    return rows + [("In books, not on statement", r["date"], r["description"] or "", r["sourceType"] or "",
                    r["amount"], r["journalId"]) for r in report["bookOnly"]]


def line_words(line):
    """(in the books, how) for a statement line."""
    if line["cleared"] == "linked":
        return "Yes", "Linked journal " + ", ".join(line["journalIds"])
    if line["cleared"] == "same-date-and-amount":
        return "Yes", "Same date and amount: journal " + ", ".join(line["journalIds"])
    return "No", "Not in the books"


def entry_words(entry, row_of):
    """(on the statement, why) for a book entry. `row_of` gives a bank line's row in its statement file."""
    if entry["state"] == "not-on-statement":
        return "No", "Not on the statement"
    if entry["state"] in _EXCLUDED:
        return "Excluded", _EXCLUDED[entry["state"]]
    rows = ", ".join(str(row_of[i]) for i in entry["bankTransactionIds"])
    if entry["state"] == "same-date-and-amount":
        return "Yes", f"Same date and amount: statement row {rows}"
    return "Yes", f"Linked to statement row {rows}" + (" (this journal was reversed by the cut-off)" if entry["reversed"]
                                                       else "")


def statement_source(snap):
    """'period-closing', 'period-opening' or None, and the words for it."""
    period, kind = snap["period"], (snap["report"]["statementSource"] or {}).get("source")
    if period and kind == "period-closing":
        return kind, f"period {period['startsOn']} to {period['endsOn']} closing balance, plus later lines"
    if period and kind == "period-opening":
        return kind, f"period from {period['startsOn']} opening balance, plus its lines"
    return None, "no reconciliation period"


def figures(snap):
    """The report's summary worked out again from the pack's own lines. A pack that disagrees with it is not made."""
    lines, entries, period = snap["statementLines"], snap["bookEntries"], snap["period"]
    kind, _ = statement_source(snap)
    statement = None
    if kind == "period-closing":
        statement = period["closingBalance"] + sum((r["amount"] for r in lines if r["date"] > period["endsOn"]), ZERO)
    elif kind == "period-opening":
        statement = period["openingBalance"] + sum((r["amount"] for r in lines if r["date"] >= period["startsOn"]), ZERO)
    book_only = sum((e["amount"] for e in entries if e["state"] == "not-on-statement"), ZERO)
    statement_only = sum((r["amount"] for r in lines if r["cleared"] == "none"), ZERO)
    book = sum((e["amount"] for e in entries), ZERO)
    adjusted = None if statement is None else statement + book_only
    found = {"statementBalance": statement, "bookOnlyTotal": book_only, "adjustedStatementBalance": adjusted,
             "bookBalance": book, "statementOnlyTotal": statement_only, "adjustedBookBalance": book + statement_only,
             "difference": None if adjusted is None else adjusted - book - statement_only,
             "statementLines": len(lines), "clearedLines": sum(r["cleared"] != "none" for r in lines),
             "clearedByDateAndAmount": sum(r["cleared"] == "same-date-and-amount" for r in lines)}
    wrong = sorted(key for key, value in found.items() if value != snap["report"]["summary"][key])
    if wrong:
        raise PackError("The pack's lines do not add up to the report: " + ", ".join(wrong))
    return found


def prepared_by(snap):
    agent = snap["agent"]
    if agent:
        return f"{agent['name']} (agent log action {agent['actionSeq']}, {agent['action']})"
    return "Code, on a person's request. No agent action"


def review_words(snap):
    review = snap["review"]
    if review["status"] == "reviewed":
        return f"{review['reviewer']}, {review['reviewedOn']} ({review['reason']})"
    return f"Review pending: {review['reason']}"
