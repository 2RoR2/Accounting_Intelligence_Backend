from __future__ import annotations
from main import *
from services.set_aside import record_not_set_aside
from main import _lock_upload_identity, _processing_error, _lock_workspace_document, _require_current_extraction, _authorised_document, _bank_row_values, _bank_transaction_dto, _uuid_or_422, _account_dto, _cost_centre_dto
from services.extraction.persistence.auto_kind import stored_kind_or_auto

def accounting_reports(request: Request):
    """Tenant-scoped accounting report summaries for accountants and local admins."""
    user = require_workspace_user(request, {"local_admin", "accountant"})
    tenant_id = user["tenant_id"]
    with connect() as db:
        # Documents the tidy-up excluded (excluded_at) are left out of every count here.
        totals = db.execute("""SELECT count(*) AS documents,
            coalesce(sum(r.total_amount),0) AS total_amount
            FROM standardised_records r JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id AND d.excluded_at IS NULL
            WHERE r.tenant_id=%s""", (tenant_id,)).fetchone()
        lines = db.execute("""SELECT count(*) AS items, coalesce(sum(amount),0) AS amount
            FROM line_items li JOIN documents d ON d.id=li.document_id
            WHERE d.tenant_id=%s AND d.excluded_at IS NULL""", (tenant_id,)).fetchone()
        reconciled = db.execute("SELECT count(*) AS n FROM document_reconciliations WHERE tenant_id=%s", (tenant_id,)).fetchone()["n"]
        exceptions = db.execute("""SELECT count(*) AS n FROM exceptions e
            JOIN documents d ON d.id=e.document_id AND d.tenant_id=e.tenant_id AND d.excluded_at IS NULL
            WHERE e.tenant_id=%s AND e.status <> 'resolved'""", (tenant_id,)).fetchone()["n"]
        audit = db.execute("SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s", (tenant_id,)).fetchone()["n"]
        documents = db.execute("""SELECT document_code AS reference, kind, status,
            uploaded_at AS date FROM documents WHERE tenant_id=%s AND excluded_at IS NULL ORDER BY uploaded_at DESC LIMIT 100""", (tenant_id,)).fetchall()
    amount = float(totals["total_amount"] or 0)
    item_amount = float(lines["amount"] or 0)
    # Only expose reports backed by data that this workspace currently owns.
    # Ledger posting, banking, currency conversion, and chart-of-accounts
    # reports are intentionally not presented until those capabilities exist.
    cards = [
        {"key": "transactions", "title": "Document Transaction Register", "count": int(lines["items"])},
        {"key": "audit", "title": "Audit Trail", "count": int(audit)},
    ]
    return {"cards": cards, "summary": {"documentCount": int(totals["documents"]), "totalAmount": amount, "lineAmount": item_amount, "openExceptions": int(exceptions)}, "documents": [{"reference": r["reference"], "kind": stored_kind_or_auto(r, "reference").upper(),"status": r["status"].upper(), "date": str(r["date"])} for r in documents]}

def request_backup(data: BackupInput, request: Request):
    user = require_workspace_user(request, {"super_admin"})
    with connect() as db:
        row = db.execute("INSERT INTO backup_runs(requested_by,backup_type) VALUES (%s,%s) RETURNING *", (user["id"], data.backupType)).fetchone()
    return {"id": str(row["id"]), "backupType": row["backup_type"], "status": row["status"]}

def list_backups(request: Request):
    user = require_workspace_user(request, {"super_admin"})
    with connect() as db:
        rows = db.execute("SELECT * FROM backup_runs ORDER BY created_at DESC LIMIT 100").fetchall()
    return [{"id": str(r["id"]), "backupType": r["backup_type"], "status": r["status"], "requestedAt": str(r["created_at"]), "startedAt": str(r["started_at"]) if r["started_at"] else None, "finishedAt": str(r["completed_at"]) if r["completed_at"] else None, "error": r["error_message"]} for r in rows]

def get_backup(backup_id: str, request: Request):
    require_workspace_user(request, {"super_admin"})
    with connect() as db:
        row = db.execute("SELECT * FROM backup_runs WHERE id=%s", (backup_id,)).fetchone()
    if not row: raise HTTPException(404, "Backup run not found.")
    return {"id": str(row["id"]), "backupType": row["backup_type"], "status": row["status"], "requestedAt": str(row["created_at"]), "startedAt": str(row["started_at"]) if row["started_at"] else None, "finishedAt": str(row["completed_at"]) if row["completed_at"] else None, "error": row["error_message"]}

def _record_ids(filters):
    """The records the page's search and filters showed (Codex H2), or None for every current record."""
    ids = (filters or {}).get("recordIds")
    if ids is None:
        return None
    try:
        return [str(uuid.UUID(str(value))) for value in ids][:10000]
    except (TypeError, ValueError):
        raise HTTPException(422, "recordIds must be a list of record ids.")


def _export_rows(db, tenant_id, resource, filters=None):
    """Return (headers, value rows). connect() yields dict rows, so select values by column."""
    if resource == "records":
        headers = ["record_code", "category", "supplier_name", "buyer_name", "invoice_number", "reference_number", "currency", "total_amount", "validation_status"]
        ids = _record_ids(filters)
        only = " AND id = ANY(%s::uuid[])" if ids is not None else ""
        rows = db.execute("SELECT record_code,category,supplier_name,buyer_name,invoice_number,reference_number,currency,total_amount,validation_status "
                          f"FROM standardised_records r WHERE tenant_id=%s AND is_current AND {record_not_set_aside('r')}{only} ORDER BY created_at DESC",
                          (tenant_id, ids) if ids is not None else (tenant_id,)).fetchall()
    elif resource == "documents":
        headers = ["document_code", "kind", "original_filename", "status"]
        rows = db.execute("SELECT document_code,kind,original_filename,status FROM documents WHERE tenant_id=%s AND excluded_at IS NULL ORDER BY uploaded_at DESC", (tenant_id,)).fetchall()
        # A kind=auto upload whose type is not detected yet exports as "auto", not its placeholder kind.
        rows = [{**row, "kind": stored_kind_or_auto(row)} for row in rows]
    else:
        headers = ["type", "severity", "status", "message"]
        rows = db.execute("""SELECT e.type,e.severity,e.status,e.message FROM exceptions e
            JOIN documents d ON d.id=e.document_id AND d.tenant_id=e.tenant_id AND d.excluded_at IS NULL
            WHERE e.tenant_id=%s ORDER BY e.created_at DESC""", (tenant_id,)).fetchall()
    return headers, [[row[header] for header in headers] for row in rows]

def create_export(data: ExportInput, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        _, values = _export_rows(db, user["tenant_id"], data.resource, data.filters)
        row = db.execute("INSERT INTO export_history(tenant_id,requested_by,resource,filters,format,row_count,status,completed_at) VALUES (%s,%s,%s,%s,%s,%s,'completed',now()) RETURNING *", (user["tenant_id"], user["id"], data.resource, Jsonb(data.filters), data.format, len(values))).fetchone()
    return {"id": str(row["id"]), "resource": row["resource"], "format": row["format"], "status": row["status"], "rowCount": row["row_count"], "createdAt": str(row["created_at"])}

def list_exports(request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM export_history WHERE tenant_id=%s ORDER BY created_at DESC", (user["tenant_id"],)).fetchall()
    return [{"id": str(r["id"]), "resource": r["resource"], "format": r["format"], "status": r["status"], "rowCount": r["row_count"], "createdAt": str(r["created_at"])} for r in rows]

def _safe_csv_cell(value):
    # Spreadsheets ignore leading spaces before a formula, so " =cmd" is checked like "=cmd" (SEC-04).
    if not isinstance(value, str):
        return value
    stripped = value.lstrip()
    if value.startswith(("\t", "\r")) or (stripped.startswith(("=", "+", "-", "@"))
                                          and not re.fullmatch(r"-[0-9]+(?:\.[0-9]+)?", stripped)):
        return "'" + value
    return value


def download_export(export_id: str, request: Request):
    # Keep the legacy XLSX route unambiguous if this dynamic route is reached
    # before it in FastAPI's route table.
    if export_id == "xlsx":
        return export_records_xlsx(request)
    user = require_workspace_user(request)
    with connect() as db:
        export = db.execute("SELECT * FROM export_history WHERE id=%s AND tenant_id=%s AND status='completed'", (export_id, user["tenant_id"])).fetchone()
        if not export:
            raise HTTPException(404, "Export not found.")
        headers, values = _export_rows(db, user["tenant_id"], export["resource"], export["filters"])
    import csv
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows([_safe_csv_cell(value) for value in row] for row in values)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="export-{export_id}.csv"'})

def export_records_xlsx(request: Request):
    user = require_workspace_user(request)
    try:
        from openpyxl import Workbook
        with connect() as db:
            rows = db.execute("""SELECT sr.record_code,sr.category,sr.supplier_name,sr.buyer_name,COALESCE(sr.invoice_number,sr.reference_number) AS reference,sr.invoice_date,sr.due_date,sr.currency,sr.total_amount,sr.validation_status
                FROM standardised_records sr
                WHERE sr.tenant_id=%s AND sr.is_current AND """ + record_not_set_aside("sr") + """
                ORDER BY sr.created_at DESC""", (user["tenant_id"],)).fetchall()
            workbook = Workbook(); sheet = workbook.active; sheet.title = "Approved records"
            headers = ["Record ID","Category","Supplier","Customer","Invoice/Reference","Issue date","Due date","Currency","Total","Validation"]
            sheet.append(headers)
            for row in rows: sheet.append(list(row.values()))
            allocations = db.execute("""SELECT sr.record_code,s.settlement_ref,s.settlement_date,a.amount,s.currency,s.direction,a.status
                FROM settlement_allocations a JOIN settlements s ON s.id=a.settlement_id AND s.tenant_id=a.tenant_id
                JOIN standardised_records sr ON sr.id=a.record_id AND sr.tenant_id=a.tenant_id
                WHERE a.tenant_id=%s ORDER BY s.settlement_date,s.settlement_ref""", (user["tenant_id"],)).fetchall()
            allocation_sheet = workbook.create_sheet("Payment allocations")
            allocation_sheet.append(["Record ID","Settlement","Payment date","Allocated amount","Currency","Direction","Status"])
            for row in allocations: allocation_sheet.append(list(row.values()))
            output = io.BytesIO(); workbook.save(output); output.seek(0)
            db.execute("INSERT INTO export_history(tenant_id,requested_by,resource,format,row_count,status,completed_at) VALUES (%s,%s,'records','xlsx',%s,'completed',now())", (user["tenant_id"], user["id"], len(rows)))
    except Exception:
        with connect() as db:
            db.execute("INSERT INTO export_history(tenant_id,requested_by,resource,format,row_count,status) VALUES (%s,%s,'records','xlsx',0,'failed')", (user["tenant_id"], user["id"]))
        raise HTTPException(503, "Excel export failed. Please retry the export.")
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=approved-records.xlsx"})
"""Reporting API route registrations."""

def register(router, handlers):
    router.add_api_route('/api/reports/accounting', accounting_reports, methods=['GET'])
    router.add_api_route('/api/backups', request_backup, methods=['POST'], status_code=201)
    router.add_api_route('/api/backups', list_backups, methods=['GET'])
    router.add_api_route('/api/backups/{backup_id}', get_backup, methods=['GET'])
    router.add_api_route('/api/exports', create_export, methods=['POST'], status_code=201)
    router.add_api_route('/api/exports', list_exports, methods=['GET'])
    router.add_api_route('/api/exports/{export_id}/download', download_export, methods=['GET'])
    router.add_api_route('/api/exports/xlsx', export_records_xlsx, methods=['GET'])
