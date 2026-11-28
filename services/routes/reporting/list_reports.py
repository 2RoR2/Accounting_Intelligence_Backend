"""List-style reports: ageing summary and detail, document summaries, payment summaries and orders by customer.

One shape for all of them, so the frontend has one list component: `columns`, `sections` (each with rows and its own
totals; a flat list has one unlabelled section), grand `totals`, a `basis` footnote that says which records are counted
(posted, approved or recorded only), and `checks` where a figure ties to another report. The server adds every total;
the browser only shows them.

Sources are the records AccordAI already keeps: typed documents (`erp_document_headers`), approved scanned documents
(`standardised_records`), bank-matched payments (`settlements`) and the existing ageing (`financial._ageing`).
Recorded tax is shown as printed on each document; it is never calculated. Exports reuse the report pack's writers.
"""
from __future__ import annotations

from fastapi import HTTPException, Request

from services.routes.home.lanes import APPROVED_RECORD, OPEN_ITEM_KINDS
from services.routes.reporting import business_summary, financial
from services.routes.reporting.financial import ZERO, Sheet
from services.routes.reporting.report_pack import _check, _respond
from services.set_aside import record_not_set_aside

CURRENCY = "MYR"
BUCKET_LABELS = {"current": "Current", "1-30": "1-30 days", "31-60": "31-60 days", "61-90": "61-90 days",
                 "90+": "Over 90 days"}


def col(key, label, kind="text"):
    return {"key": key, "label": label, "kind": kind}


def _money_keys(columns):
    return [c["key"] for c in columns if c["kind"] == "money"]


def _section(label, rows, columns):
    return {"label": label, "count": len(rows), "rows": rows,
            "totals": {key: sum((r.get(key) or ZERO for r in rows), ZERO) for key in _money_keys(columns)}}


def _report(key, title, group, basis, columns, sections, period, *, party=None):
    totals = {k: sum((s["totals"][k] for s in sections), ZERO) for k in _money_keys(columns)}
    return {"report": key, "title": title, "group": group, "currency": CURRENCY, **period, "columns": columns,
            "sections": sections, "totals": totals, "count": sum(s["count"] for s in sections),
            "partyLabel": party, "basis": basis, "note": basis, "checks": []}


def _like(contact):
    """An ILIKE pattern for "name contains", with the user's % and _ taken literally."""
    if not contact:
        return None
    return "%" + contact.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


def _by_total(grouped):
    return sorted(grouped.items(), key=lambda kv: (-sum((i["total"] or ZERO for i in kv[1]), ZERO), kv[0].lower()))


# ---------------------------------------------------------------- ageing summary and detail

AGEING = {
    "aged-receivables-summary": ("receivables", "summary", "Aged receivables summary", "Customer"),
    "aged-receivables-detail": ("receivables", "detail", "Aged receivables detail", "Customer"),
    "aged-payables-summary": ("payables", "summary", "Aged payables summary", "Supplier"),
    "aged-payables-detail": ("payables", "detail", "Aged payables detail", "Supplier"),
}
AGEING_BASIS = ("Open items at the date: typed {docs} that are ready (posted), approved scanned {docs}, and opening "
                "balances, less payments allocated by the date. Days are counted from the due date (the document date "
                "when there is none).")
SOURCES = {"typed": "Typed", "scanned": "Scanned", "opening": "Opening balance"}


def ageing(db, tenant, key, as_of, contact=None):
    report_type, view, title, party = AGEING[key]
    data = financial._ageing(db, tenant, as_of, report_type, ids=True)
    needle = (contact or "").lower()
    rows = [r for r in data["rows"] if needle in (r["contactName"] or "").lower()]
    buckets = [col(b, BUCKET_LABELS[b], "money") for b in financial.BUCKETS]
    if view == "summary":
        columns = [col("contact", party), *buckets, col("total", "Total", "money"), col("items", "Items", "number")]
        by_contact = {}
        for r in rows:
            name = r["contactName"] or "(no name)"
            line = by_contact.setdefault(name, {"contact": name, **dict.fromkeys(financial.BUCKETS, ZERO),
                                                "total": ZERO, "items": 0})
            line[r["bucket"]] += r["outstanding"]
            line["total"] += r["outstanding"]
            line["items"] += 1
        lines = sorted(by_contact.values(), key=lambda line: (-line["total"], line["contact"].lower()))
        sections = [_section(None, lines, columns)]
    else:
        columns = [col("documentDate", "Date", "date"), col("documentNumber", "Number"), col("dueDate", "Due date", "date"),
                   col("daysOverdue", "Days overdue", "number"), col("source", "Source"), *buckets,
                   col("total", "Total", "money")]
        grouped = {}
        for r in rows:
            item = {"id": r.get("itemId"), "documentDate": r["documentDate"], "documentNumber": r["documentNumber"],
                    "dueDate": r["dueDate"], "daysOverdue": max(0, (as_of - (r["dueDate"] or r["documentDate"])).days),
                    "source": SOURCES[r["source"]], **dict.fromkeys(financial.BUCKETS, None), "total": r["outstanding"]}
            item[r["bucket"]] = r["outstanding"]
            grouped.setdefault(r["contactName"] or "(no name)", []).append(item)
        sections = [_section(name, items, columns) for name, items in _by_total(grouped)]
    docs = "invoices and debit notes" if report_type == "receivables" else "bills and debit notes"
    report = _report(key, title, "ageing", AGEING_BASIS.format(docs=docs), columns, sections,
                     {"asOf": as_of, "contact": contact}, party=party)
    total = report["totals"]["total"]
    report["checks"] = [_check("buckets-add-up", "The ageing buckets add up to the total",
                               total, sum((report["totals"][b] for b in financial.BUCKETS), ZERO))]
    if not needle:
        balances = {row["account_id"]: row["debit"] - row["credit"]
                    for row in financial._account_balances(db, tenant, as_of)}
        control = business_summary._control_balance(db, tenant, balances, report_type)
        report["checks"].append(_check(
            "ties-to-control-account", f"Open items equal the {report_type} control account in the books "
            "(a difference is payments not yet allocated to an item)", control, total))
    return report


# ---------------------------------------------------------------- document summaries

DOCUMENTS = {
    # key: (typed type, scanned category, scanned kinds, title, party, sales side, show outstanding)
    "invoice-summary": ("invoice", "accounts_receivable", OPEN_ITEM_KINDS["accounts_receivable"], "Invoice summary",
                        "Customer", True, True),
    "sales-credit-note-summary": ("credit-note", "accounts_receivable", ("credit_note",), "Sales credit note summary",
                                  "Customer", True, False),
    "bill-summary": ("bill", "accounts_payable", OPEN_ITEM_KINDS["accounts_payable"], "Bill summary", "Supplier",
                     False, True),
    "purchase-credit-note-summary": ("purchase-credit-note", "accounts_payable", ("credit_note",),
                                     "Purchase credit note summary", "Supplier", False, False),
}


def documents(db, tenant, key, start, end, contact=None):
    doc_type, category, kinds, title, party, sales, outstanding = DOCUMENTS[key]
    like = _like(contact)
    typed = db.execute("""SELECT h.id,h.document_date,h.document_number,h.contact_name,h.due_date,h.reference_no,
            h.subtotal,h.tax_amount,h.total_amount
        FROM erp_document_headers h
        WHERE h.tenant_id=%(tenant)s AND h.document_type=%(type)s AND h.status='ready' AND h.currency='MYR'
            AND h.document_date BETWEEN %(start)s AND %(end)s
            AND (%(like)s::text IS NULL OR h.contact_name ILIKE %(like)s)""",
                       {"tenant": tenant, "type": doc_type, "start": start, "end": end, "like": like}).fetchall()
    party_column = "r.buyer_name" if sales else "r.supplier_name"
    record_date = "COALESCE(r.invoice_date,(d.uploaded_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date)"
    scanned = db.execute(f"""SELECT r.id AS record_id,{record_date} AS document_date,
            COALESCE(NULLIF(BTRIM(r.invoice_number),''),NULLIF(BTRIM(r.reference_number),''),d.document_code) AS document_number,
            {party_column} AS contact_name,r.due_date,r.reference_number AS reference_no,
            r.subtotal,r.tax_amount,r.total_amount
        FROM standardised_records r
        JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id AND d.excluded_at IS NULL
        WHERE r.tenant_id=%(tenant)s AND {APPROVED_RECORD} AND {record_not_set_aside('r')}
            AND r.category=%(category)s AND d.kind=ANY(%(kinds)s) AND r.currency='MYR'
            AND {record_date} BETWEEN %(start)s AND %(end)s
            AND (%(like)s::text IS NULL OR {party_column} ILIKE %(like)s)""",
                         {"tenant": tenant, "category": category, "kinds": list(kinds), "start": start, "end": end,
                          "like": like}).fetchall()
    # A scanned copy of a typed document is counted once (as the ageing and posting do).
    scanned = financial._without_typed_copies(db, tenant, scanned)
    open_amounts = {}
    if outstanding:
        for item in financial._ageing(db, tenant, end, "receivables" if sales else "payables", ids=True)["rows"]:
            if item.get("itemId"):
                open_amounts[item["itemId"]] = item["outstanding"]
    columns = [col("documentDate", "Date", "date"), col("documentNumber", "Number"), col("contact", party),
               col("reference", "Reference"), col("source", "Source")]
    if outstanding:
        columns.append(col("dueDate", "Due date", "date"))
    columns += [col("subtotal", "Subtotal", "money"), col("tax", "Tax (recorded)", "money"), col("total", "Total", "money")]
    if outstanding:
        columns.append(col("outstanding", f"Outstanding at {end}", "money"))
    rows = []
    for source, items in (("Typed", typed), ("Scanned", scanned)):
        for r in items:
            item_id = str(r["id"] if source == "Typed" else r["record_id"])
            tax, total = r["tax_amount"] or ZERO, r["total_amount"] or ZERO
            row = {"id": item_id, "documentDate": r["document_date"], "documentNumber": r["document_number"],
                   "contact": r["contact_name"] or "(no name)", "reference": r["reference_no"], "source": source,
                   "dueDate": r["due_date"], "subtotal": total - tax, "tax": tax, "total": total}
            if outstanding:
                row["outstanding"] = open_amounts.get(item_id, ZERO)
            rows.append(row)
    rows.sort(key=lambda r: (r["documentDate"], r["documentNumber"] or ""))
    noun = title.replace(" summary", "").lower()
    basis = (f"Typed {noun}s that are ready (posted) and approved scanned {noun}s dated in the period; drafts, voided "
             "documents and set-aside uploads are left out. Tax is as recorded on each document; subtotal is the total "
             "less that tax.")
    if outstanding:
        basis += " Outstanding is the open amount in the ageing at the end date."
    return _report(key, title, "sales" if sales else "purchases", basis, columns, [_section(None, rows, columns)],
                   {"fromDate": start, "toDate": end, "contact": contact}, party=party)


# ---------------------------------------------------------------- payment summaries

PAYMENTS = {
    "sales-payment-summary": ("payment", "money_in", "Sales payment summary", "Customer", True),
    "purchase-payment-summary": ("purchase-payment", "money_out", "Purchase payment summary", "Supplier", False),
}


def payments(db, tenant, key, start, end, contact=None):
    doc_type, direction, title, party, sales = PAYMENTS[key]
    like = _like(contact)
    typed = db.execute("""SELECT h.id,h.document_date,h.document_number,h.contact_name,h.total_amount,
            COALESCE((SELECT SUM(a.amount) FROM erp_document_allocations a WHERE a.tenant_id=h.tenant_id
                AND a.source_document_id=h.id AND a.reversed_at IS NULL),0) AS allocated,
            (SELECT string_agg(t.document_number,', ' ORDER BY t.document_number) FROM erp_document_allocations a
                JOIN erp_document_headers t ON t.id=a.target_document_id AND t.tenant_id=a.tenant_id
                WHERE a.tenant_id=h.tenant_id AND a.source_document_id=h.id AND a.reversed_at IS NULL) AS applied_to
        FROM erp_document_headers h
        WHERE h.tenant_id=%(tenant)s AND h.document_type=%(type)s AND h.status='ready' AND h.currency='MYR'
            AND h.document_date BETWEEN %(start)s AND %(end)s
            AND (%(like)s::text IS NULL OR h.contact_name ILIKE %(like)s)""",
                       {"tenant": tenant, "type": doc_type, "start": start, "end": end, "like": like}).fetchall()
    party_column = "r.buyer_name" if sales else "r.supplier_name"
    active = """a.tenant_id=s.tenant_id AND a.settlement_id=s.id AND a.status='active' AND NOT EXISTS (
        SELECT 1 FROM settlement_allocations undo WHERE undo.tenant_id=a.tenant_id AND undo.reverses_allocation_id=a.id)"""
    # Payments matched from a bank line to scanned documents: a settlement with a posted journal and no typed document.
    matched = db.execute(f"""SELECT s.id,s.settlement_date AS document_date,s.settlement_ref AS document_number,
            s.amount AS total_amount,
            COALESCE((SELECT SUM(a.amount) FROM settlement_allocations a WHERE {active}),0) AS allocated,
            (SELECT string_agg(DISTINCT {party_column},', ') FROM settlement_allocations a
                JOIN standardised_records r ON r.id=a.record_id AND r.tenant_id=a.tenant_id WHERE {active}) AS contact_name,
            (SELECT string_agg(DISTINCT COALESCE(NULLIF(BTRIM(r.invoice_number),''),r.reference_number),', ')
                FROM settlement_allocations a JOIN standardised_records r ON r.id=a.record_id AND r.tenant_id=a.tenant_id
                WHERE {active}) AS applied_to
        FROM settlements s
        WHERE s.tenant_id=%(tenant)s AND s.direction=%(direction)s AND s.status='recorded' AND s.currency='MYR'
            AND s.settlement_date BETWEEN %(start)s AND %(end)s
            AND NOT EXISTS (SELECT 1 FROM erp_document_headers h WHERE h.tenant_id=s.tenant_id AND h.settlement_id=s.id)
            AND EXISTS (SELECT 1 FROM journal_headers j WHERE j.tenant_id=s.tenant_id AND j.source_type='settlement'
                AND j.source_id=s.id AND j.status='posted')""",
                         {"tenant": tenant, "direction": direction, "start": start, "end": end}).fetchall()
    if contact:
        matched = [m for m in matched if contact.lower() in (m["contact_name"] or "").lower()]
    columns = [col("documentDate", "Date", "date"), col("documentNumber", "Number"), col("contact", party),
               col("source", "Source"), col("appliedTo", "Applied to"), col("amount", "Amount", "money"),
               col("allocated", "Allocated", "money"), col("unallocated", "Not yet allocated", "money")]
    rows = []
    for source, items in (("Typed payment", typed), ("Bank match", matched)):
        for r in items:
            amount, allocated = r["total_amount"] or ZERO, r["allocated"] or ZERO
            rows.append({"id": str(r["id"]), "documentDate": r["document_date"], "documentNumber": r["document_number"],
                         "contact": r["contact_name"] or "(no name)", "source": source,
                         "appliedTo": r["applied_to"], "amount": amount, "allocated": allocated,
                         "unallocated": amount - allocated})
    rows.sort(key=lambda r: (r["documentDate"], r["documentNumber"] or ""))
    noun = "received from customers" if sales else "made to suppliers"
    basis = (f"Payments {noun} in the period: typed payments that are ready (posted), and bank lines matched to scanned "
             "documents whose payment is posted. Allocated is what has been applied to invoices or bills.")
    return _report(key, title, "sales" if sales else "purchases", basis, columns, [_section(None, rows, columns)],
                   {"fromDate": start, "toDate": end, "contact": contact}, party=party)


# ---------------------------------------------------------------- orders by customer

ORDERS = {
    "sales-orders-by-customer": ("sales-order", "Sales orders by customer", "Sales orders"),
    "delivery-orders-by-customer": ("delivery-order", "Delivery orders by customer", "Delivery orders"),
}


def orders(db, tenant, key, start, end, contact=None):
    doc_type, title, noun = ORDERS[key]
    rows = db.execute("""SELECT h.id,h.document_date,h.document_number,h.contact_name,h.reference_no,h.status,
            h.tax_amount,h.total_amount
        FROM erp_document_headers h
        WHERE h.tenant_id=%(tenant)s AND h.document_type=%(type)s AND h.status NOT IN ('void','draft')
            AND h.currency='MYR' AND h.document_date BETWEEN %(start)s AND %(end)s
            AND (%(like)s::text IS NULL OR h.contact_name ILIKE %(like)s)
        ORDER BY h.document_date,h.document_number""",
                      {"tenant": tenant, "type": doc_type, "start": start, "end": end, "like": _like(contact)}).fetchall()
    columns = [col("documentDate", "Date", "date"), col("documentNumber", "Number"), col("reference", "Reference"),
               col("status", "Status"), col("subtotal", "Subtotal", "money"), col("tax", "Tax (recorded)", "money"),
               col("total", "Total", "money")]
    grouped = {}
    for r in rows:
        tax, total = r["tax_amount"] or ZERO, r["total_amount"] or ZERO
        grouped.setdefault(r["contact_name"] or "(no name)", []).append({
            "id": str(r["id"]), "documentDate": r["document_date"], "documentNumber": r["document_number"],
            "reference": r["reference_no"], "status": r["status"].replace("_", " ").capitalize(),
            "subtotal": total - tax, "tax": tax, "total": total})
    sections = [_section(name, items, columns) for name, items in _by_total(grouped)]
    basis = (f"{noun} dated in the period that are not drafts or voided. Orders are records, not postings: they do not "
             "change the books until invoiced.")
    return _report(key, title, "sales", basis, columns, sections, {"fromDate": start, "toDate": end, "contact": contact},
                   party="Customer")


# ---------------------------------------------------------------- exports and routes

LIST_REPORTS = {**dict.fromkeys(AGEING, "ageing"), **dict.fromkeys(DOCUMENTS, "documents"),
                **dict.fromkeys(PAYMENTS, "payments"), **dict.fromkeys(ORDERS, "orders")}
LOADERS = {"ageing": ageing, "documents": documents, "payments": payments, "orders": orders}


def list_report(db, tenant, key, *args):
    return LOADERS[LIST_REPORTS[key]](db, tenant, key, *args)


def _list_sheet(report):
    """The list as one sheet: grouped lists repeat the group in the first column and add its subtotal row."""
    columns = report["columns"]
    keys = [c["key"] for c in columns]
    money = set(_money_keys(columns))
    grouped = any(s["label"] for s in report["sections"])

    def total_row(label, totals):
        return tuple(label if i == 0 else totals.get(k) if k in money else None for i, k in enumerate(keys))

    rows = []
    for section in report["sections"]:
        prefix = (section["label"],) if grouped else ()
        rows += [prefix + tuple(r.get(k) for k in keys) for r in section["rows"]]
        if grouped:
            rows.append(prefix + total_row(f"Total {section['label']}", section["totals"]))
    rows.append((("",) if grouped else ()) + total_row("Total", report["totals"]))
    headers = ((report["partyLabel"] or "Group",) if grouped else ()) + tuple(c["label"] for c in columns)
    dates = f"As of {report['asOf']}" if "asOf" in report else f"{report['fromDate']} to {report['toDate']}"
    if report.get("contact"):
        dates += f" | {report['partyLabel']} contains '{report['contact']}'"
    return Sheet(report["title"][:31], dates, headers, rows, report["basis"])


def list_report_route(report: str, request: Request, fromDate: str | None = None, toDate: str | None = None,
                      asOf: str | None = None, contact: str | None = None, format: str | None = None):
    if report not in LIST_REPORTS:
        raise HTTPException(404, "Report not found.")
    contact = (contact or "").strip()[:80] or None
    if LIST_REPORTS[report] == "ageing":
        args = (financial._report_date(asOf, "asOf"), contact)
    else:
        args = (*financial._date_range(fromDate, toDate), contact)
    return _respond(request, format, list_report, _list_sheet, report, *args)


def register(router):
    router.add_api_route("/api/reports/lists/{report}", list_report_route, methods=["GET"])
