from __future__ import annotations
import json
import logging
from contextlib import contextmanager
from typing import Literal

from pydantic import BaseModel, Field
from main import *
from services.controls.payee_check import CODES as PAYEE_CODES, require_clear, store_reading
from services.set_aside import record_not_set_aside, refuse_set_aside

review_logger = logging.getLogger(__name__)

def _notify_tenant_users(db, tenant_id, actor_id, title, message, resource, roles=('local_admin', 'accountant')):
    users = db.execute("SELECT id FROM users WHERE tenant_id=%s AND role=ANY(%s::text[]) AND role<>'agent' AND id<>%s", (tenant_id, list(roles), actor_id)).fetchall()
    for recipient in users:
        db.execute("INSERT INTO notifications(tenant_id,user_id,type,title,message,resource) VALUES (%s,%s,%s,%s,%s,%s)", (tenant_id, recipient['id'], 'document_workflow', title, message, resource))


def _document_action(db, user, document_id, action, details):
    db.execute('INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details) VALUES (%s,%s,%s,%s,%s,%s,%s)',
               (user['tenant_id'], user['id'], user.get('name', 'Workspace user'), user['role'], action, str(document_id), json.dumps(details)))

def _raw_scalar(value):
    """Unwrap the list/object shape used by XML-to-JSON extraction payloads."""
    while isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        for key in ('_', 'value', 'text'):
            if value.get(key) is not None:
                return value[key]
    return value


def _find_raw_nodes(value, key):
    if isinstance(value, dict):
        for name, child in value.items():
            if name.casefold() == key.casefold():
                yield child
            yield from _find_raw_nodes(child, key)
    elif isinstance(value, list):
        for child in value:
            yield from _find_raw_nodes(child, key)


def _ubl_line_items(raw_json):
    """Recover real line items when an older extraction saved no line_items rows."""
    if isinstance(raw_json, str):
        try:
            raw_json = json.loads(raw_json)
        except Exception:
            return []
    if not isinstance(raw_json, dict):
        return []
    line_groups = list(_find_raw_nodes(raw_json, 'InvoiceLine'))
    lines = []
    for group in line_groups:
        if isinstance(group, list):
            lines.extend(group)
        elif isinstance(group, dict):
            lines.append(group)
    output = []
    for number, line in enumerate(lines, 1):
        if not isinstance(line, dict):
            continue
        item = _raw_scalar(line.get('Item')) or {}
        price = _raw_scalar(line.get('Price')) or {}
        quantity = _raw_scalar(line.get('InvoicedQuantity'))
        amount = _raw_scalar(line.get('LineExtensionAmount'))
        description = _raw_scalar(item.get('Description')) if isinstance(item, dict) else None
        identifier = _raw_scalar(line.get('ID'))
        unit_price = _raw_scalar(price.get('PriceAmount')) if isinstance(price, dict) else None
        output.append({
            'id': str(identifier or number),
            'description': str(description) if description is not None else None,
            'quantity': str(quantity) if quantity is not None else None,
            'unit_price': str(unit_price) if unit_price is not None else None,
            'amount': str(amount) if amount is not None else None,
        })
    return output


_PLACEHOLDER_VALUES = {"invoice", "invoice number", "reference", "receipt", "bill", "n/a", "na", "none", "null", "unknown", "-"}


def _display_part(value, limit):
    """One line of printable text from an extracted value, or '' when it says nothing."""
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in str(value or "")).split())
    if not text or text.casefold() in _PLACEHOLDER_VALUES:
        return ""
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _display_filename(original_filename, detected_identifier=None, party=None):
    """A name a person recognises: "<party> <document number>", e.g. "Syarikat Maju INV-1023".

    party is the supplier (or the customer on a sales document). With only a document number
    the number alone is used, keeping the upload's extension as before. Without a number the
    original filename stays, so "images (2).png" is replaced only once reading found what it is.
    Callers keep the original filename in the DTO as well.
    """
    original = Path(str(original_filename or "document")).name
    identifier = _display_part(detected_identifier, 60)
    if not identifier:
        return original
    name = _display_part(party, 60)
    if name and identifier.casefold() not in name.casefold():
        return f"{name} {identifier}"
    safe = safe_component(identifier, "document")
    suffix = Path(original).suffix.lower()
    return f"{safe}{suffix}" if suffix else safe


from main import _lock_upload_identity, _processing_error, _lock_workspace_document, _require_current_extraction, _authorised_document, _bank_row_values, _bank_transaction_dto, _uuid_or_422, _account_dto, _cost_centre_dto
from validation.matching.vendor_matching import find_vendor_match
from database.object_storage.object_store import local_storage_root, document_key, safe_component
from validation.documents.document_validation import validation_outcome
from validation.documents.references import accepted_reviews, REVIEW_ACTION
from services.extraction.contracts.accounting_contract import (
    effective_value, json_safe, money_problem, readable_value, stored_currency,
)
from services.extraction.persistence.auto_kind import read_kind, stored_kind_or_auto
from services.extraction.persistence.kind_choice import CHOOSABLE_KINDS, CHOOSABLE_STATUSES, choose_kind, chosen_classification
from services.extraction.contracts.currency_review import build_currency_review, decision_details
from starlette.background import BackgroundTask

# Every key the extractor persists must be correctable, under the key it is stored as.
CORRECTABLE_MONEY_FIELDS = frozenset({
    'subtotal', 'tax', 'discount', 'total', 'tax_amount', 'total_amount',
    'tendered_amount', 'change_given', 'amount_paid', 'outstanding_amount',
    'document_allowances', 'document_charges', 'prepaid_amount', 'rounding_amount',
    'total_excluding_tax', 'total_including_tax', 'amount_due',
    'allowances', 'charges', 'prepaid', 'rounding', 'payment_amount',
    'previous_balance', 'arrears', 'adjustment_total', 'credit_total', 'late_fee',
})
CORRECTABLE_FIELDS = CORRECTABLE_MONEY_FIELDS | frozenset({
    'supplier', 'seller', 'merchant', 'customer', 'buyer', 'invoice', 'reference', 'receipt',
    'date', 'due', 'currency',
    'supplier_name', 'buyer_name', 'invoice_number', 'reference_number',
    'supplier_address', 'customer_address', 'supplier_tax_id', 'customer_tax_id',
    'merchant_address', 'provider_address',
    'invoice_date', 'due_date',
    'account_number', 'billing_period', 'transaction_time', 'payment_method',
    'payment_terms', 'received_date', 'expense_category', 'payment_reference',
    'purchase_order_number', 'goods_receipt_reference',
    'bill_reference', 'receipt_number',
    # The printed bill number: the reader's key for bills, and the empty field a type choice adds.
    'bill_number',
})

def _identifier_order() -> str:
    """SQL rank of identifier keys for the outer document `d`: its own number key first (see IDENTIFIER_KEYS)."""
    from services.extraction.persistence.persistence import IDENTIFIER_KEYS
    fallback = ("invoice", "invoice_number", "reference", "reference_number", "bill_number", "bill_reference",
                "receipt", "receipt_number")
    array = lambda keys: "ARRAY[" + ",".join(f"'{key}'" for key in keys) + "]"
    whens = " ".join(f"WHEN '{kind}' THEN {array(keys)}" for kind, keys in IDENTIFIER_KEYS.items())
    return f"array_position(CASE d.kind {whens} ELSE {array(fallback)} END, field_key::text)"


IDENTIFIER_ORDER = _identifier_order()


# Fields a reviewer may add when the reader did not store them (bug a, 24 Nov demo): the empty row is created with
# the correction, under its canonical key, so terms, a due date or a PO number can always be typed in.
ADDABLE_FIELDS = frozenset({
    'due', 'payment_terms', 'purchase_order_number', 'received_date', 'reference', 'invoice', 'bill_number',
    'receipt_number', 'payment_reference', 'subtotal', 'tax', 'discount', 'total', 'date', 'currency',
    'supplier', 'customer',
}) & CORRECTABLE_FIELDS


def _add_missing_field(db, document_id, field_key, user):
    """Create the empty field row for the current extraction, unless the field (or an alias of it) is stored.

    Returns True when a row was added. Refuses (409) when another stored key already means the same thing, so a
    document never holds two values for one field (validation would treat that as a conflict).
    """
    from services.extraction.contracts.accounting_contract import FIELD_KEYS, VERSION
    stored = db.execute("""SELECT fp.field_key FROM field_predictions fp JOIN raw_extractions re
        ON re.id=fp.extraction_id AND re.is_current=true WHERE fp.document_id=%s""", (document_id,)).fetchall()
    keys = {row['field_key'] for row in stored}
    if field_key in keys:
        return False
    canonical = FIELD_KEYS.get(field_key, field_key)
    alias = next((key for key in keys if FIELD_KEYS.get(key, key) == canonical), None)
    if alias:
        raise HTTPException(409, f"This document already stores this field as '{alias}'. Correct that field instead.")
    if field_key not in ADDABLE_FIELDS:
        raise HTTPException(404, "Extraction field not found.")
    extraction = db.execute("SELECT id FROM raw_extractions WHERE document_id=%s AND is_current=true", (document_id,)).fetchone()
    if not extraction:
        raise HTTPException(409, "The document has no current reading. Read it again first.")
    db.execute("""INSERT INTO field_predictions (extraction_id, document_id, field_key, field_label, extraction_state,
               resolution, extraction_method, schema_version)
           VALUES (%s,%s,%s,%s,'missing','unresolved_missing','MANUAL_CORRECTION',%s)
           ON CONFLICT (extraction_id, field_key) DO NOTHING""",
               (extraction['id'], document_id, field_key, field_key.replace('_', ' ').title(), VERSION))
    return True


def list_documents(
    request: Request,
    q: str | None = None,
    status: str | None = None,
    date: str | None = None,
    amount: float | None = None,
    business: str | None = None,
    lane: str | None = None,
):
    user = require_workspace_user(request)
    scope = tenant_scope(user)
    from services.routes.home.lanes import DOCUMENT_LANES
    if lane is not None and lane not in DOCUMENT_LANES:
        raise HTTPException(422, "Unknown document list: " + ", ".join(sorted(DOCUMENT_LANES)) + " are supported.")
    clauses = ["(%s::uuid IS NULL OR d.tenant_id=%s::uuid)", "d.excluded_at IS NULL"]  # Plan M B1: excluded own-sales captures
    params: list[object] = [scope, scope]
    if user["role"] == "accountant":
        clauses.append("(d.owner_id=%s OR d.assigned_to=%s OR EXISTS (SELECT 1 FROM benchmark_demo_documents bd JOIN benchmark_demo_tenants bt ON bt.tenant_id=bd.tenant_id AND bt.enabled=true WHERE bd.tenant_id=d.tenant_id AND bd.document_id=d.id))")
        params.extend([user["id"], user["id"]])
    if q:
        pattern = f"%{q.strip()}%"
        clauses.append("""(
            lower(d.original_filename) LIKE lower(%s)
            OR lower(d.document_code) LIKE lower(%s)
            OR d.id::text LIKE lower(%s)
            OR lower(coalesce(sr.supplier_name, '')) LIKE lower(%s)
            OR lower(coalesce(sr.buyer_name, '')) LIKE lower(%s)
            OR lower(coalesce(sr.invoice_number, '')) LIKE lower(%s)
            OR EXISTS (
                SELECT 1 FROM field_predictions fp
                WHERE fp.document_id=d.id
                  AND lower(coalesce(fp.current_value, fp.normalized_value, fp.raw_value, '')) LIKE lower(%s)
            )
        )""")
        params.extend([pattern] * 7)
    if business:
        pattern = f"%{business.strip()}%"
        clauses.append("""(
            lower(coalesce(sr.supplier_name, '')) LIKE lower(%s)
            OR lower(coalesce(sr.buyer_name, '')) LIKE lower(%s)
            OR EXISTS (
                SELECT 1 FROM field_predictions fp
                WHERE fp.document_id=d.id
                  AND fp.field_key IN ('supplier', 'supplier_name', 'customer', 'buyer', 'buyer_name')
                  AND lower(coalesce(fp.current_value, fp.normalized_value, fp.raw_value, '')) LIKE lower(%s)
            )
        )""")
        params.extend([pattern] * 3)
    if status:
        clauses.append("d.status=%s")
        params.append(status.lower())
    if lane:
        # Same predicate as the Today tile that links here (services/routes/home/lanes.py).
        clauses.append(DOCUMENT_LANES[lane])
    if date:
        clauses.append("d.uploaded_at::date=%s")
        params.append(date)
    if amount is not None:
        clauses.append("""(
            sr.total_amount=%s
            OR EXISTS (
                SELECT 1 FROM field_predictions fp
                WHERE fp.document_id=d.id AND fp.field_key IN ('total', 'total_amount')
                  AND coalesce(fp.current_value, fp.normalized_value, fp.raw_value, '') ~ '^[^0-9-]*-?[0-9][0-9, .]*$'
                  AND NULLIF(regexp_replace(coalesce(fp.current_value, fp.normalized_value, fp.raw_value, ''), '[^0-9.-]', '', 'g'), '')::numeric=%s
            )
        )""")
        params.extend([amount, amount])
    with connect() as db:
        rows = db.execute(f"""
            SELECT d.*, sr.total_amount, total_field.value AS read_total_value,
                   -- The same predicate as the "ready" lane (services/routes/home/lanes.py), so the badge and the count agree.
                   ({DOCUMENT_LANES['ready']}) AS ready_to_submit,
                   -- Before a record exists, the party is the extraction's current value. A contact's related documents depend on this.
                   COALESCE(sr.supplier_name, supplier_field.value) AS supplier_name,
                   COALESCE(sr.buyer_name, customer_field.value) AS buyer_name,
                   COALESCE(sr.due_date::text, due_field.current_value, due_field.normalized_value, due_field.raw_value) AS due_date_value,
                   COALESCE(sr.invoice_number, sr.reference_number, identifier_field.value) AS detected_identifier,
                   COALESCE(sr.invoice_date::text, date_field.value) AS document_date_value
            FROM documents d
            LEFT JOIN LATERAL (
                SELECT total_amount, supplier_name, buyer_name, due_date, invoice_number, reference_number, invoice_date
                FROM standardised_records
                WHERE document_id=d.id
                ORDER BY revision_number DESC
                LIMIT 1
            ) sr ON true
            LEFT JOIN LATERAL (
                -- What the AI read (or a reviewer corrected) on the current extraction, for a document with no saved record yet.
                SELECT COALESCE(fp.current_value, fp.normalized_value, fp.raw_value) AS value
                FROM field_predictions fp
                JOIN raw_extractions re ON re.id=fp.extraction_id AND re.is_current=true
                WHERE fp.document_id=d.id AND fp.field_key::text IN ('total', 'total_amount', 'amount_due')
                  AND NULLIF(btrim(COALESCE(fp.current_value, fp.normalized_value, fp.raw_value)), '') IS NOT NULL
                ORDER BY array_position(ARRAY['total', 'total_amount', 'amount_due'], fp.field_key::text), fp.created_at DESC
                LIMIT 1
            ) total_field ON true
            LEFT JOIN LATERAL (
                SELECT current_value, normalized_value, raw_value
                FROM field_predictions
                WHERE document_id=d.id AND field_key IN ('due', 'due_date')
                ORDER BY created_at DESC
                LIMIT 1
            ) due_field ON true
            LEFT JOIN LATERAL (
                SELECT COALESCE(current_value, normalized_value) AS value FROM field_predictions
                WHERE document_id=d.id AND field_key='supplier' ORDER BY created_at DESC LIMIT 1
            ) supplier_field ON true
            LEFT JOIN LATERAL (
                SELECT COALESCE(current_value, normalized_value) AS value FROM field_predictions
                WHERE document_id=d.id AND field_key='customer' ORDER BY created_at DESC LIMIT 1
            ) customer_field ON true
            LEFT JOIN LATERAL (
                SELECT COALESCE(current_value, normalized_value) AS value FROM field_predictions
                WHERE document_id=d.id AND field_key='date' ORDER BY created_at DESC LIMIT 1
            ) date_field ON true
            LEFT JOIN LATERAL (
                SELECT COALESCE(current_value, normalized_value, raw_value) AS value
                FROM field_predictions
                WHERE document_id=d.id
                  AND field_key IN ('invoice', 'invoice_number', 'reference', 'reference_number', 'bill_number', 'bill_reference', 'receipt', 'receipt_number')
                  AND NULLIF(btrim(COALESCE(current_value, normalized_value, raw_value)), '') IS NOT NULL
                -- An empty identifier row must not hide the printed number; the document's own number key wins.
                ORDER BY {IDENTIFIER_ORDER}, created_at DESC
                LIMIT 1
            ) identifier_field ON true
            WHERE {' AND '.join(clauses)}
            ORDER BY d.uploaded_at DESC
        """, params).fetchall()
        names = _ReadableNames(db, user)
    return [{"id": str(r["id"]), "code": r["document_code"], **names.of(r), "name": _display_filename(r["original_filename"], r["detected_identifier"], r["buyer_name"] if r["category"] == "accounts_receivable" else r["supplier_name"]), "originalFilename": r["original_filename"], "tenantId": str(r["tenant_id"]), "ownerId": str(r["owner_id"]), "assignedTo": str(r["assigned_to"]) if r["assigned_to"] else None, **read_kind(r), "category": r["category"].upper(), "status": r["status"].upper(), "mimeType": r["mime_type"], "fileSize": r["file_size_bytes"], "contentRevision": r["content_revision"], "seconds": float(r["processing_seconds"]) if r["processing_seconds"] is not None else 0, **list_total(r), "readyToSubmit": bool(r.get("ready_to_submit")), "supplier": r["supplier_name"], "customer": r["buyer_name"], "dueDate": r["due_date_value"], "createdAt": str(r["uploaded_at"]), "updatedAt": str(r["updated_at"])} for r in rows]

def list_total(row) -> dict:
    """The total a document list shows and where it came from.

    The saved record's total once there is one ("record", approved). Until then the total the AI read from the
    document (current extraction: total, total_amount or amount_due), marked "read" so the page can show it as
    not yet approved. A value that is not a clean amount is left out rather than guessed.
    """
    if row["total_amount"] is not None:
        return {"totalAmount": float(row["total_amount"]), "totalSource": "record"}
    from services.extraction.lite.structure import parse_amount
    read = parse_amount(row.get("read_total_value"))
    if read is not None:
        return {"totalAmount": float(read), "totalSource": "read"}
    return {"totalAmount": None, "totalSource": None}


class _ReadableNames:
    """Plan M4/M2 for document lists: the rule name from the record and whether the company is the seller."""

    def __init__(self, db, user):
        from services import naming
        from services.company_identity import company_identity
        self.naming = naming
        self.book = naming.CodeBook(db, user["tenant_id"]) if user.get("tenant_id") else None
        self.identity = company_identity(db, user["tenant_id"]) if user.get("tenant_id") else None

    def of(self, r) -> dict:
        from services.company_identity import direction, direction_warning
        if not self.book:
            return {"displayName": r.get("original_filename")}
        category = r.get("category")
        party = r.get("supplier_name") if category == "accounts_payable" else r.get("buyer_name")
        code = self.book.code("supplier" if category == "accounts_payable" else "customer", party)
        known = bool(r.get("detected_identifier") or (r.get("document_date_value") and party))
        name = self.naming.display_name(r.get("document_date_value"), code,
                                        self.naming.type_code(kind=r.get("kind"), category=category), r.get("detected_identifier"),
                                        self.naming.extension_of(r.get("original_filename"), ".bin")) if known else r.get("original_filename")
        way = direction(self.identity, seller_name=r.get("supplier_name"), buyer_name=r.get("buyer_name"))
        return {"displayName": name, "direction": way, "directionWarning": direction_warning(way)}


def get_document_detail(document_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        readable = _readable_detail(db, document_id, user)
        visibility = " AND (owner_id=%s OR assigned_to=%s OR EXISTS (SELECT 1 FROM benchmark_demo_documents bd JOIN benchmark_demo_tenants bt ON bt.tenant_id=bd.tenant_id AND bt.enabled=true WHERE bd.tenant_id=documents.tenant_id AND bd.document_id=documents.id))" if user["role"] == "accountant" else ""
        params = [document_id, tenant_scope(user), tenant_scope(user)]
        if user["role"] == "accountant":
            params.extend([user["id"], user["id"]])
        # The access check stays the last and only query that decides visibility.
        r = db.execute(f"SELECT * FROM documents WHERE id=%s AND (%s::uuid IS NULL OR tenant_id=%s::uuid){visibility}", params).fetchone()
    if not r:
        raise HTTPException(404, "Document not found.")
    return {"id": str(r["id"]), "code": r["document_code"], "displayName": r["original_filename"], **readable, "name": r["original_filename"], "tenantId": str(r["tenant_id"]), "ownerId": str(r["owner_id"]), "assignedTo": str(r["assigned_to"]) if r["assigned_to"] else None, **read_kind(r), "category": r["category"].upper(), "status": r["status"].upper(), "mimeType": r["mime_type"], "fileSize": r["file_size_bytes"], "contentRevision": r["content_revision"], "createdAt": str(r["uploaded_at"]), "updatedAt": str(r["updated_at"]),
            "excludedAt": str(r["excluded_at"]) if r.get("excluded_at") else None, "excludedReason": r.get("excluded_reason")}


def _readable_detail(db, document_id, user) -> dict:
    """Plan M4/M2 fields for one document of the user's company: display name and direction. Display-only: on any
    lookup problem the caller keeps the stored file name."""
    try:
        named = db.execute("""SELECT d.*,
                    COALESCE(sr.supplier_name,(SELECT COALESCE(current_value,normalized_value) FROM field_predictions
                        WHERE document_id=d.id AND field_key='supplier' ORDER BY created_at DESC LIMIT 1)) AS supplier_name,
                    COALESCE(sr.buyer_name,(SELECT COALESCE(current_value,normalized_value) FROM field_predictions
                        WHERE document_id=d.id AND field_key='customer' ORDER BY created_at DESC LIMIT 1)) AS buyer_name,
                    COALESCE(sr.invoice_number,sr.reference_number,(SELECT COALESCE(current_value,normalized_value,raw_value)
                        FROM field_predictions WHERE document_id=d.id AND field_key IN ('invoice','invoice_number','reference',
                        'reference_number','bill_number','bill_reference','receipt','receipt_number')
                        AND NULLIF(btrim(COALESCE(current_value,normalized_value,raw_value)),'') IS NOT NULL
                        ORDER BY """ + IDENTIFIER_ORDER + """, created_at DESC LIMIT 1))
                        AS detected_identifier,
                    COALESCE(sr.invoice_date::text,(SELECT COALESCE(current_value,normalized_value) FROM field_predictions
                        WHERE document_id=d.id AND field_key='date' ORDER BY created_at DESC LIMIT 1)) AS document_date_value
                FROM documents d LEFT JOIN LATERAL (SELECT * FROM standardised_records WHERE document_id=d.id
                    ORDER BY revision_number DESC LIMIT 1) sr ON true
                WHERE d.id=%s AND (%s::uuid IS NULL OR d.tenant_id=%s::uuid)""",
                           (document_id, tenant_scope(user), tenant_scope(user))).fetchone()
        if not named or not named.get("tenant_id"):
            return {}
        return _ReadableNames(db, {"tenant_id": named["tenant_id"]}).of(named)
    except Exception:  # noqa: BLE001 - a display name must never break the detail page
        import logging
        logging.getLogger(__name__).warning("Could not build the display name for document %s", document_id, exc_info=True)
        return {}

def get_document_file(document_id: str, request: Request):
    """Return an authorised private source file for preview/download."""
    user = require_workspace_user(request, {"super_admin", "local_admin", "accountant"})
    with connect() as db:
        visibility = " AND (owner_id=%s OR assigned_to=%s OR EXISTS (SELECT 1 FROM benchmark_demo_documents bd JOIN benchmark_demo_tenants bt ON bt.tenant_id=bd.tenant_id AND bt.enabled=true WHERE bd.tenant_id=documents.tenant_id AND bd.document_id=documents.id))" if user["role"] == "accountant" else ""
        params = [document_id, tenant_scope(user), tenant_scope(user)]
        if user["role"] == "accountant":
            params.extend([user["id"], user["id"]])
        row = db.execute(f"SELECT storage_path, original_filename FROM documents WHERE id=%s AND (%s::uuid IS NULL OR tenant_id=%s::uuid){visibility}", params).fetchone()
    if not row:
        raise HTTPException(404, "Document not found.")
    temporary = None
    if str(row["storage_path"]).startswith("s3://"):
        from database.object_storage.object_store import download
        temporary = download(str(row["storage_path"]))
        path = temporary
    else:
        path = Path(row["storage_path"]).resolve()
        if local_storage_root() not in path.parents:
            raise HTTPException(404, "The original document is unavailable.")
    if not path.is_file():
        raise HTTPException(404, "The original document is unavailable.")
    with path.open("rb") as stored_file:
        signature = stored_file.read(16)
    if signature.startswith(b"%PDF-"):
        media_type = "application/pdf"
    elif signature.startswith(b"\x89PNG\r\n\x1a\n"):
        media_type = "image/png"
    elif signature.startswith(b"\xff\xd8\xff"):
        media_type = "image/jpeg"
    elif signature.startswith(b"RIFF") and signature[8:16] in (b"WEBPVP8 ", b"WEBPVP8L", b"WEBPVP8X"):
        media_type = "image/webp"
    else:
        media_type = "application/octet-stream"
    cleanup = BackgroundTask(temporary.unlink, missing_ok=True) if temporary else None
    headers = {"X-Content-Type-Options": "nosniff"}
    if media_type != "application/pdf":
        # Browsers' built-in PDF viewers refuse sandboxed documents; PDFs run no page script on this origin.
        headers["Content-Security-Policy"] = "sandbox"
    return FileResponse(
        path, media_type=media_type, filename=row["original_filename"],
        content_disposition_type="attachment" if media_type == "application/octet-stream" else "inline",
        headers=headers,
        background=cleanup,
    )

def update_document_status(document_id: str, status: str, request: Request):
    require_workspace_user(request, {"super_admin", "local_admin", "accountant"})
    raise HTTPException(405, "Direct document status changes are not permitted. Use the dedicated workflow action.")

def retry_document_processing(document_id: str, request: Request):
    from services.queue import attempts
    user = require_workspace_user(request, {'local_admin','accountant'})
    scheduled = None
    try:
        with connect() as db:
            _lock_workspace_document(db,document_id,user)
            db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)",
                       (str(user['id']),'Explicit extraction retry'))
            scheduled = attempts.reserve_dispatch(db,document_id,str(user['tenant_id']),retry=True,defer=True)
            db.execute('''INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                VALUES (%s,%s,%s,%s,'extraction.retry_requested',%s,%s)''',
                (user['tenant_id'],user['id'],user.get('name','Workspace user'),user['role'],
                 str(document_id),str(scheduled['id'])))
        # No SQL lock or uncommitted outbox reservation crosses the Redis call.
        queued = attempts.dispatch_scheduled(str(scheduled['id']))
        if queued['jobStatus']=='FAILED':
            raise attempts.AttemptRejected('DISPATCH_UNCONFIRMED')
    except attempts.AttemptRejected as exc:
        _processing_error(exc,document_id,str(scheduled['id']) if scheduled else None)
    return {'id':str(document_id),**queued}

class ExcludeInput(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


# A wrong upload can be set aside before it is approved: a duplicate, a document of another company, the company's
# own sales copy, an unreadable photo (audit 24 Nov: the app had no way to do this; delete only works before reading).
EXCLUDABLE_STATUSES = frozenset({'uploaded', 'failed', 'extracted', 'corrected', 'exception'})


def exclude_document(document_id: str, data: ExcludeInput, request: Request):
    """Leave the document out of every list, count and report, with a reason (kept, audited and reversible)."""
    user = require_workspace_user(request, {'local_admin', 'accountant'})
    document_id = str(_uuid_or_422(document_id, 'document id'))
    ownership = " AND (owner_id=%s OR assigned_to=%s)" if user['role'] == 'accountant' else ""
    with connect() as db:
        document = db.execute(f"SELECT * FROM documents WHERE id=%s AND tenant_id=%s{ownership} FOR UPDATE",
                              [document_id, user['tenant_id'], *([user['id'], user['id']] if ownership else [])]).fetchone()
        if not document:
            raise HTTPException(404, 'Document not found.')
        if document['excluded_at']:
            return {'documentId': document_id, 'excluded': True, 'reason': document['excluded_reason'], 'idempotent': True}
        if document['status'] not in EXCLUDABLE_STATUSES:
            raise HTTPException(409, 'Only a document that is not submitted, approved or being read can be set aside. '
                                     'Return or reject it first.')
        if db.execute('SELECT 1 FROM standardised_records WHERE document_id=%s LIMIT 1', (document_id,)).fetchone():
            raise HTTPException(409, 'This document is saved to records. Request an amendment instead.')
        db.execute("UPDATE documents SET excluded_at=now(), excluded_reason=%s, updated_at=now() WHERE id=%s AND tenant_id=%s",
                   (data.reason.strip(), document_id, user['tenant_id']))
        _document_action(db, user, document_id, 'document.excluded', {'reason': data.reason.strip(), 'status': document['status']})
    return {'documentId': document_id, 'excluded': True, 'reason': data.reason.strip(), 'idempotent': False}


def restore_document(document_id: str, request: Request):
    """Bring a set-aside document back into the lists (local admin)."""
    user = require_workspace_user(request, {'local_admin'})
    document_id = str(_uuid_or_422(document_id, 'document id'))
    with connect() as db:
        row = db.execute("""SELECT id,excluded_at,excluded_reason FROM documents
            WHERE id=%s AND tenant_id=%s AND excluded_at IS NOT NULL FOR UPDATE""", (document_id, user['tenant_id'])).fetchone()
        if not row:
            raise HTTPException(404, 'No set-aside document with this id.')
        db.execute("UPDATE documents SET excluded_at=NULL, excluded_reason=NULL, updated_at=now() WHERE id=%s AND tenant_id=%s",
                   (document_id, user['tenant_id']))
        # The audit keeps what was undone: the reason and when it had been set aside.
        _document_action(db, user, document_id, 'document.restored',
                         {'previousReason': row['excluded_reason'], 'setAsideAt': str(row['excluded_at'])})
    return {'documentId': document_id, 'excluded': False}


def list_excluded_documents(request: Request):
    """Documents set aside, newest first, so a mistake can be found and restored."""
    user = require_workspace_user(request, {'local_admin', 'accountant'})
    ownership = " AND (d.owner_id=%s OR d.assigned_to=%s)" if user['role'] == 'accountant' else ""
    with connect() as db:
        # Who set it aside comes from the audit row the exclude wrote (the documents row keeps only reason and time).
        rows = db.execute(f"""SELECT d.id,d.document_code,d.original_filename,d.kind,d.status,d.excluded_at,d.excluded_reason,
                who.user_name AS excluded_by
            FROM documents d
            LEFT JOIN LATERAL (SELECT a.user_name FROM audit_logs a
                WHERE a.tenant_id=d.tenant_id AND a.resource=d.id::text AND a.action='document.excluded'
                ORDER BY a.created_at DESC LIMIT 1) who ON true
            WHERE d.tenant_id=%s AND d.excluded_at IS NOT NULL{ownership}
            ORDER BY d.excluded_at DESC LIMIT 200""",
                          [user['tenant_id'], *([user['id'], user['id']] if ownership else [])]).fetchall()
    return [{'id': str(r['id']), 'code': r['document_code'], 'name': r['original_filename'], 'kind': r['kind'],
             'status': r['status'].upper(), 'excludedAt': str(r['excluded_at']), 'reason': r['excluded_reason'],
             'excludedBy': r['excluded_by']} for r in rows]


def delete_document(document_id: str, request: Request):
    user = require_workspace_user(request, {'local_admin'})
    source = None
    with connect() as db:
        document = db.execute("SELECT * FROM documents WHERE id=%s AND tenant_id=%s FOR UPDATE", (document_id, user['tenant_id'])).fetchone()
        if not document:
            raise HTTPException(404, 'Document not found.')
        if document['status'] in {'validated','standardised','completed','in_review','corrected'}:
            raise HTTPException(409, 'Reviewed or standardised documents cannot be deleted.')
        if db.execute('SELECT 1 FROM raw_extractions WHERE document_id=%s LIMIT 1', (document_id,)).fetchone():
            raise HTTPException(409, 'Documents with extraction history cannot be deleted.')
        source = document.get('storage_path')
        db.execute("DELETE FROM pending_jobs WHERE document_id=%s", (document_id,))
        db.execute("DELETE FROM documents WHERE id=%s AND tenant_id=%s", (document_id, user['tenant_id']))
    if source:
        try:
            if str(source).startswith('s3://'):
                from database.object_storage.object_store import delete
                delete(str(source))
            else:
                Path(str(source)).unlink(missing_ok=True)
        except Exception:
            # Database deletion is complete; report cleanup failure without
            # exposing storage credentials or paths.
            raise HTTPException(503, 'Document deleted, but source cleanup failed.')
    return {'deleted': True, 'id': str(document_id)}

def list_records(request: Request, category: str | None = None, due: str | None = None, posting: str | None = None,
                 asOf: date | None = None):
    user = require_workspace_user(request, {"super_admin", "local_admin", "accountant"})
    scope = tenant_scope(user)
    # Optional Today-page filters (services/routes/home/lanes.py): unpaid items due in a window, or approved records not yet posted.
    from services.routes.home.lanes import DUE_WINDOWS, OPEN_ITEM_KINDS, company_today, due_window, open_item_base, records_to_post
    if due is not None and (due not in DUE_WINDOWS or (category or "").lower() not in OPEN_ITEM_KINDS):
        raise HTTPException(422, "A due-date list needs due=" + " or ".join(sorted(DUE_WINDOWS)) + " and category=ACCOUNTS_PAYABLE or ACCOUNTS_RECEIVABLE.")
    if posting is not None and posting != "to-post":
        raise HTTPException(422, "posting=to-post is the only supported posting list.")
    with connect() as db:
        if due or posting:
            clauses, params = ["(%s::uuid IS NULL OR r.tenant_id=%s::uuid)"], [scope, scope]
            if due:
                base, base_params = open_item_base(category.lower())
                window, window_params = due_window(due, asOf or company_today(db, user["tenant_id"]))
                clauses += [base, window]
                params += base_params + window_params
            if posting:
                clauses.append(records_to_post())
            rows = db.execute(f"""SELECT r.* FROM standardised_records r
                JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id AND d.excluded_at IS NULL
                WHERE {' AND '.join(clauses)} ORDER BY r.created_at DESC""", params).fetchall()
        else:
            rows = db.execute(f"""SELECT r.* FROM standardised_records r WHERE (%s::uuid IS NULL OR r.tenant_id=%s::uuid)
                AND {record_not_set_aside('r')} ORDER BY r.created_at DESC""", (scope, scope)).fetchall()
        output = []
        for r in rows:
            fields = db.execute("""SELECT fp.* FROM field_predictions fp
                JOIN raw_extractions re ON re.id=fp.extraction_id AND re.is_current=true
                WHERE fp.document_id=%s ORDER BY fp.field_key""", (r["document_id"],)).fetchall()
            items = db.execute("""SELECT li.* FROM line_items li
                JOIN raw_extractions re ON re.id=li.extraction_id AND re.is_current=true
                WHERE li.document_id=%s ORDER BY li.line_number""", (r["document_id"],)).fetchall()
            raw_extraction = db.execute("SELECT raw_json FROM raw_extractions WHERE document_id=%s AND is_current=true", (r["document_id"],)).fetchone()
            snapshot = r["snapshot"] or {}
            if isinstance(snapshot, str):
                try:
                    snapshot = json.loads(snapshot)
                except Exception:
                    snapshot = {}
            snapshot_items = snapshot.get("lineItems") or snapshot.get("line_items") or [] if isinstance(snapshot, dict) else []
            line_item_rows = [line_dto(item) for item in items] if items else (snapshot_items or _ubl_line_items(raw_extraction['raw_json'] if raw_extraction else {}))
            output.append({"id": str(r["id"]), "code": r["record_code"], "documentId": str(r["document_id"]), "tenantId": str(r["tenant_id"]), "category": r["category"].upper(), "validation": r["validation_status"].upper(), "status": "COMPLETED", "snapshot": snapshot,
                "supplier": r["supplier_name"], "customer": r["buyer_name"], "invoiceNumber": r["invoice_number"], "referenceNumber": r["reference_number"], "invoiceDate": str(r["invoice_date"]) if r["invoice_date"] else None, "dueDate": str(r["due_date"]) if r["due_date"] else None, "totalAmount": decimal_text(r["total_amount"]), "currency": r["currency"],
                # Keep the approved record columns in the list response. They are
                # the authoritative standardised values even when an older
                # extraction snapshot contains placeholders.
                "supplier": r["supplier_name"], "customer": r["buyer_name"],
                "invoiceNumber": r["invoice_number"], "referenceNumber": r["reference_number"],
                "invoiceDate": str(r["invoice_date"]) if r["invoice_date"] else None,
                "dueDate": str(r["due_date"]) if r["due_date"] else None,
                "totalAmount": decimal_text(r["total_amount"]), "currency": r["currency"],
                "extraction": {"documentId": str(r["document_id"]), "contentRevision": snapshot.get("contentRevision") if isinstance(snapshot, dict) else None,
                    "fields": [prediction_dto(field) for field in fields], "lineItems": line_item_rows, "raw": snapshot.get("extraction", {}) if isinstance(snapshot, dict) else {}}, "createdAt": str(r["created_at"])})
    return output

def record_metadata(request: Request, tenant_id: str | None = None):
    require_workspace_user(request, {"super_admin"})
    with connect() as db:
        rows = db.execute("SELECT * FROM standardised_records WHERE (%s::uuid IS NULL OR tenant_id=%s::uuid) ORDER BY created_at DESC", (tenant_id, tenant_id)).fetchall()
    return [{"id": str(r["id"]), "documentId": str(r["document_id"]), "tenantId": str(r["tenant_id"]), "createdAt": str(r["created_at"]), "category": r["category"].upper(), "validation": r["validation_status"].upper(), "status": "COMPLETED"} for r in rows]

def get_record(record_id: str, request: Request):
    user = require_workspace_user(request, {"super_admin", "local_admin", "accountant"})
    scope = tenant_scope(user)
    with connect() as db:
        row = db.execute("SELECT * FROM standardised_records WHERE (record_code=%s OR id::text=%s) AND (%s::uuid IS NULL OR tenant_id=%s::uuid)", (record_id, record_id, scope, scope)).fetchone()
    if not row:
        raise HTTPException(404, "Standardised record not found.")
    with connect() as db:
        fields = db.execute("""SELECT fp.* FROM field_predictions fp
            JOIN raw_extractions re ON re.id=fp.extraction_id AND re.is_current=true
            WHERE fp.document_id=%s ORDER BY fp.field_key""", (row["document_id"],)).fetchall()
        items = db.execute("""SELECT li.* FROM line_items li
            JOIN raw_extractions re ON re.id=li.extraction_id AND re.is_current=true
            WHERE li.document_id=%s ORDER BY li.line_number""", (row["document_id"],)).fetchall()
        raw_extraction = db.execute("SELECT raw_json FROM raw_extractions WHERE document_id=%s AND is_current=true", (row["document_id"],)).fetchone()
    snapshot = row["snapshot"] or {}
    if isinstance(snapshot, str):
        try:
            snapshot = json.loads(snapshot)
        except Exception:
            snapshot = {}
    snapshot_items = snapshot.get("lineItems") or snapshot.get("line_items") or [] if isinstance(snapshot, dict) else []
    line_item_rows = [line_dto(item) for item in items] if items else (snapshot_items or _ubl_line_items(raw_extraction["raw_json"] if raw_extraction else {}))
    return {"id": str(row["id"]), "code": row["record_code"], "documentId": str(row["document_id"]), "tenantId": str(row["tenant_id"]), "revision": row["revision_number"], "category": row["category"].upper(), "supplier": row["supplier_name"], "customer": row["buyer_name"], "invoiceNumber": row["invoice_number"], "referenceNumber": row["reference_number"], "invoiceDate": str(row["invoice_date"]) if row["invoice_date"] else None, "dueDate": str(row["due_date"]) if row["due_date"] else None, "totalAmount": decimal_text(row["total_amount"]), "validation": row["validation_status"].upper(), "snapshot": row["snapshot"], "extraction": {"documentId": str(row["document_id"]), "fields": [prediction_dto(field) for field in fields], "lineItems": line_item_rows, "raw": snapshot.get("extraction", {}) if isinstance(snapshot, dict) else {}}, "createdAt": str(row["created_at"])}

def get_record_amendments(record_id: str, request: Request):
    user = require_workspace_user(request, {"super_admin", "local_admin", "accountant"})
    scope = tenant_scope(user)
    with connect() as db:
        rows = db.execute("""SELECT a.* FROM record_amendments a
            JOIN standardised_records r ON r.id=a.original_record_id
            WHERE (a.original_record_id=%s OR r.record_code=%s) AND (%s::uuid IS NULL OR a.tenant_id=%s::uuid)
            ORDER BY a.created_at DESC""", (record_id, record_id, scope, scope)).fetchall()
    return [{"id": str(r["id"]), "recordId": str(r["original_record_id"]), "replacementRecordId": str(r["replacement_record_id"]) if r["replacement_record_id"] else None, "status": r["status"].upper(), "reason": r["reason"], "createdAt": str(r["created_at"]), "approvedAt": str(r["approved_at"]) if r["approved_at"] else None} for r in rows]

def support_view(record_id: str, data: CompanyReviewInput, request: Request):
    user = require_workspace_user(request, {"super_admin"})
    if not getattr(request.state, "support_session_id", None):
        raise HTTPException(403, {"code": "SUPPORT_SESSION_REQUIRED",
                                  "message": "Open a tenant-bound support session before viewing financial records."})
    with connect() as db:
        row = db.execute("""SELECT * FROM standardised_records
            WHERE id=%s AND tenant_id=%s""", (record_id, user["tenant_id"])).fetchone()
        if not row:
            raise HTTPException(404, "Record not found.")
        db.execute("INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details) VALUES (%s,%s,%s,%s,'SUPPORT_VIEW_ACCESSED',%s,%s)", (row["tenant_id"], user["id"], user["name"], user["role"], row["record_code"], json.dumps({"supportSessionId": str(request.state.support_session_id)})))
    return {"id": str(row["id"]), "documentId": str(row["document_id"]), "tenantId": str(row["tenant_id"]), "snapshot": row["snapshot"], "status": "COMPLETED"}

async def upload_document(request: Request, file: UploadFile = File(...), kind: str = "invoice", category: str = "accounts_payable"):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    try:
        upload_limit = int(os.getenv('UPLOAD_RATE_LIMIT', '60'))
    except ValueError:
        raise HTTPException(503, 'Upload rate limiting is misconfigured.') from None
    if upload_limit > 0:
        rate_limit(f"upload:{user['id']}", upload_limit, 600,
                   message='Upload limit reached. Try again in a few minutes.',
                   code='UPLOAD_RATE_LIMITED')
    _check_upload_kind(kind, category)  # before anything is read, as before
    data = await file.read(UPLOAD_LIMIT + 1)
    if len(data) > UPLOAD_LIMIT:  # before the file's name is read, as before
        raise HTTPException(413, UPLOAD_TOO_LARGE)
    return receive_upload(user, data, file.filename, file.content_type, kind, category)


UPLOAD_LIMIT = 20 * 1024 * 1024
UPLOAD_TOO_LARGE = "This file exceeds the 20 MB limit. Choose a smaller file."
SOURCE_CHANNELS = ("upload", "camera", "email")


def _check_upload_kind(kind, category):
    from services.extraction.persistence.auto_kind import AUTO_KIND
    if kind not in {"invoice", "bill", "receipt", "credit_note", "debit_note", AUTO_KIND} or category not in {"accounts_payable", "accounts_receivable"}:
        raise HTTPException(422, "Invalid document kind or category.")


@contextmanager
def _upload_transaction(db):
    if db is None:
        with connect() as own:
            yield own
    else:
        with db.transaction():
            yield db


def receive_upload(actor, data: bytes, filename: str | None, content_type: str | None, kind: str = "invoice",
                   category: str = "accounts_payable", *, source_channel: str = "upload", db=None):
    """File one document as ``actor``: the body of the upload route (MAIL-02 moved it here unchanged). The route
    checks the role and the rate limit and reads the file; email intake (services/intake/filing.py) calls this with
    the sending user or the Intake agent and ``source_channel='email'``.

    With ``db`` the document is written in the caller's transaction (in a savepoint) and processing is not started:
    the caller starts it after it commits, with ``attempts.dispatch_scheduled(jobId)``."""
    if source_channel not in SOURCE_CHANNELS:
        raise ValueError(f"Unknown source channel: {source_channel}")
    from services.extraction.persistence.auto_kind import AUTO_KIND, PLACEHOLDER_KIND, pending_document_code
    _check_upload_kind(kind, category)
    # kind=auto: the type is detected during reading. Until then the row keeps an
    # allowed placeholder kind and a neutral DOC_ code, which marks it as not yet typed.
    auto_kind = kind == AUTO_KIND
    stored_kind = PLACEHOLDER_KIND if auto_kind else kind
    if len(data) > UPLOAD_LIMIT:
        raise HTTPException(413, UPLOAD_TOO_LARGE)
    validate_uploaded_bytes(filename or "document", data)
    tenant_id = actor["tenant_id"]
    if not tenant_id:
        raise HTTPException(422, "A tenant workspace is required.")
    file_hash = hashlib.sha256(data).hexdigest()
    # Never allow a client filename to create directories or escape private storage.
    original_filename = Path(filename or "document").name
    upload_id = uuid.uuid4()
    object_key = document_key(tenant_id, actor["id"], actor.get("name"), upload_id, original_filename)
    from database.object_storage.object_store import enabled as object_storage_enabled
    use_object_storage = object_storage_enabled()
    if is_production() and not use_object_storage:
        raise HTTPException(503, PRODUCTION_STORAGE_ERROR)
    storage_path = None
    storage_uri = None
    if use_object_storage:
        from database.object_storage.object_store import put_bytes
        storage_uri = put_bytes(object_key, data, content_type or "application/octet-stream")
        storage_value = storage_uri
    else:
        storage_dir = local_storage_root()
        storage_dir.mkdir(parents=True, exist_ok=True)
        storage_path = (storage_dir / Path(object_key)).resolve()
        if not storage_path.is_relative_to(storage_dir.resolve()):
            raise HTTPException(422, "Invalid storage destination.")
        storage_path.parent.mkdir(parents=True, exist_ok=True)
        storage_path.write_bytes(data)
        storage_value = str(storage_path)
    from services.queue import attempts
    try:
        with _upload_transaction(db) as conn:
            _lock_upload_identity(conn,tenant_id,file_hash)
            duplicate = conn.execute("SELECT id,document_code,original_filename FROM documents WHERE tenant_id=%s AND file_hash_sha256=%s ORDER BY uploaded_at,id LIMIT 1", (tenant_id, file_hash)).fetchone()
            if duplicate:
                raise HTTPException(409, {"message": "This document is already uploaded.", "existingDocumentId": str(duplicate["id"]), "existingDocumentCode": duplicate["document_code"], "existingFilename": duplicate["original_filename"]})
            # An empty document_code lets the trigger assign KIND_100001; auto uploads pass DOC_ instead.
            row = conn.execute("""INSERT INTO documents(id,tenant_id,owner_id,original_filename,kind,category,storage_path,mime_type,file_size_bytes,file_hash_sha256,status,source_channel,document_code)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'queued',%s,%s) RETURNING *""",
                (upload_id, tenant_id, actor["id"], original_filename, stored_kind, category, storage_value, content_type or "application/octet-stream", len(data), file_hash,
                 source_channel, pending_document_code(upload_id) if auto_kind else '')).fetchone()
            # Upload and durable scheduling commit together. Dispatch only when
            # worker capacity is available; waiting is not active extraction.
            job = attempts.schedule_document(conn,str(row['id']),str(tenant_id))
    except Exception:
        if storage_path is not None:
            storage_path.unlink(missing_ok=True)
        if storage_uri:
            try:
                from database.object_storage.object_store import delete
                delete(storage_uri)
            except Exception:
                pass
        raise
    if db is not None:  # the caller's transaction: it starts processing after it commits
        queued = {"jobId": str(job["id"])}
    else:
        try:
            queued = attempts.dispatch_scheduled(str(job['id']))
        except attempts.AttemptRejected as exc:
            # The document and durable job remain stored. Include their IDs so the
            # caller can refresh/retry; do not encourage a duplicate upload.
            _processing_error(exc,row['id'],job['id'])
    return {"id":str(row["id"]),"code":row["document_code"],"name":row["original_filename"],
            "tenantId":str(row["tenant_id"]),"ownerId":str(row["owner_id"]),
            "kind":kind.upper(),"category":category.upper(),"kindDetected":not auto_kind,**queued}

def standardise_document(document_id: str, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        return _standardise_document(db, user, document_id)


def _standardise_document(db, user, document_id):
    """Save an approved document to records, in the caller's transaction. The route checks the role; an agent action
    (AG-06, services/agents/actions/documents.py) calls this with its actor."""
    doc = db.execute("SELECT * FROM documents WHERE id=%s AND tenant_id=%s AND status='validated' FOR UPDATE", (document_id, user["tenant_id"])).fetchone()
    if not doc:
        raise HTTPException(422, "The document must be validated before standardising.")
    refuse_set_aside(doc)
    approved = db.execute("""SELECT 1 FROM review_decisions
        WHERE document_id=%s AND tenant_id=%s AND decision='approved'
          AND approved_content_revision=(SELECT content_revision FROM documents WHERE id=%s AND tenant_id=%s)
        LIMIT 1""", (document_id, user["tenant_id"], document_id, user["tenant_id"])).fetchone()
    if not approved:
        raise HTTPException(422, "A local administrator must approve the document before standardising.")
    current_validation = db.execute("""SELECT
        count(*) FILTER (WHERE status='failed' OR prevents_approval) AS failures,
        count(*) FILTER (WHERE status='not_checked' AND requires_review) AS unresolved_reviews,
        count(*) AS total
        FROM validation_results
        WHERE document_id=%s AND tenant_id=%s AND content_revision=(SELECT content_revision FROM documents WHERE id=%s AND tenant_id=%s)""",
        (document_id, user["tenant_id"], document_id, user["tenant_id"])).fetchone()
    if not current_validation or not current_validation["total"]:
        raise HTTPException(422, "The current document revision has not been validated.")
    if current_validation["failures"] or current_validation["unresolved_reviews"]:
        raise HTTPException(422, "The current document revision has failed or unresolved validation rules.")
    existing = db.execute("SELECT id FROM standardised_records WHERE document_id=%s", (document_id,)).fetchone()
    if existing:
        raise HTTPException(409, "This document already has a standardised record.")
    extraction = db.execute("SELECT * FROM raw_extractions WHERE document_id=%s AND is_current=true ORDER BY run_number DESC LIMIT 1", (document_id,)).fetchone()
    if not extraction:
        raise HTTPException(422, "The document has no current extraction.")
    fields = db.execute("SELECT * FROM field_predictions WHERE document_id=%s AND extraction_id=%s", (document_id, extraction['id'])).fetchall()
    items = db.execute("SELECT * FROM line_items WHERE document_id=%s AND extraction_id=%s ORDER BY line_number", (document_id, extraction['id'])).fetchall()
    try:
        values = record_values(fields)
        kind_decision = chosen_classification(db, doc, extraction)
        snapshot = approved_snapshot(doc, extraction, fields, items, classification=kind_decision)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    snapshot['validationReviews'] = json_safe(list(accepted_reviews(db, doc).values()))
    if kind_decision:
        snapshot['documentTypeDecision'] = json_safe(kind_decision)
    if doc['kind'] == 'bill' and values.get('reference') is None:
        values['reference'] = values.get('bill_number') or values.get('bill_reference') or values.get('account_number')
    elif doc['kind'] == 'receipt' and values.get('reference') is None:
        values['reference'] = values.get('receipt_number') or values.get('receipt_reference')
    elif doc['kind'] == 'invoice' and values.get('reference') is None:
        values['reference'] = values.get('invoice_reference')
    if (extraction.get('raw_json') or {}).get('mode') == 'module2_public_result':
        coverage = evaluate_document(doc, extraction, fields, items, db)
        if coverage['errors']:
            raise HTTPException(422, {'message': 'Document validation requires correction.', 'errors': coverage['errors']})
        if not coverage['coverage_complete']:
            raise HTTPException(422, 'Type-specific validation is NOT_CHECKED; standardisation is unavailable.')
    if doc['kind'] == 'invoice':
        validation = evaluate_invoice(doc, extraction, fields, items, db)
        if validation['errors']:
            raise HTTPException(422, {'message': 'Invoice validation requires correction.', 'errors': validation['errors']})
    required_by_kind = {
        # AP buyer_name is nullable and absent from the M2 supplier-invoice
        # contract. AR retains the existing explicit customer requirement.
        "invoice": ["invoice", "supplier", "date", "currency", "total"]
                   + (["customer"] if doc['category'] == 'accounts_receivable' else []),
        "bill": ["supplier", "reference", "date", "currency", "total"],
        "receipt": ["supplier", "date", "currency", "total"],
        "credit_note": ["supplier", "reference", "date", "currency", "total"],
        "debit_note": ["supplier", "reference", "date", "currency", "total"],
    }
    rules = db.execute("""SELECT require_supplier, require_invoice_number_for_invoice,
        require_reference_for_bill, require_receipt_identifier
        FROM validation_rules WHERE tenant_id=%s""", (user["tenant_id"],)).fetchone()
    if rules:
        if not rules["require_supplier"]:
            required_by_kind["invoice"] = [k for k in required_by_kind["invoice"] if k != "supplier"]
            required_by_kind["bill"] = [k for k in required_by_kind["bill"] if k != "supplier"]
        if not rules["require_invoice_number_for_invoice"]:
            required_by_kind["invoice"].remove("invoice")
        if not rules["require_reference_for_bill"]:
            required_by_kind["bill"].remove("reference")
        if rules["require_receipt_identifier"]:
            required_by_kind["receipt"].append("reference")
    missing = [key for key in required_by_kind[doc["kind"]] if values.get(key) is None]
    if missing:
        raise HTTPException(422, f"Missing required {doc['kind'].replace('_', ' ')} fields: {', '.join(missing)}.")
    blocking = db.execute("SELECT 1 FROM exceptions WHERE document_id=%s AND tenant_id=%s AND status <> 'resolved' AND severity IN ('high','blocking') LIMIT 1", (document_id, user["tenant_id"])).fetchone()
    if blocking:
        raise HTTPException(422, "Blocking exceptions must be resolved before standardising this document.")
    vendor_id, vendor_confidence = None, None
    if values.get('supplier'):
        from security.supplier_memory import lookup as lookup_supplier_memory
        vendors = db.execute("SELECT id,vendor_name FROM vendors WHERE tenant_id=%s ORDER BY id",
                             (user["tenant_id"],)).fetchall()
        remembered = lookup_supplier_memory(db, user['tenant_id'], values['supplier'])
        matched_vendor = ({'status': 'ACCEPT', 'vendor_id': remembered['vendor_id'],
                           'confidence': 1.0} if remembered else
                          (find_vendor_match(values['supplier'], vendors) if vendors else None))
        if matched_vendor and matched_vendor['status'] == 'ACCEPT':
            vendor_id, vendor_confidence = matched_vendor['vendor_id'], matched_vendor['confidence']
    row = db.execute("""INSERT INTO standardised_records(document_id,tenant_id,category,vendor_id,vendor_match_confidence,supplier_name,invoice_number,reference_number,buyer_name,invoice_date,due_date,currency,total_amount,subtotal,tax_amount,discount,validation_status,snapshot,created_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::date,%s::date,%s,%s::numeric,%s::numeric,%s::numeric,%s::numeric,'passed',%s,%s) RETURNING *""",
        (document_id, user["tenant_id"], doc["category"], vendor_id, vendor_confidence,
         values.get('supplier'), values.get('invoice'), values.get('reference'),
         values.get("customer"), values.get("date"), values.get("due"), values.get("currency"),
         values.get("total"), values.get('subtotal'), values.get('tax'), values.get('discount'), Jsonb(snapshot), user["id"])).fetchone()
    db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)", (str(user['id']), 'Approved revision standardised'))
    db.execute("UPDATE documents SET status='completed', updated_at=now() WHERE id=%s", (document_id,))
    _document_action(db, user, document_id, 'document.standardised', {'record_id': str(row['id']), 'content_revision': doc['content_revision']})
    # Only a corrected supplier value that has just passed the human
    # standardisation gate can update supplier memory. Raw AI predictions
    # are never written as learning data.
    supplier_field = next((field for field in fields if field['field_key'] == 'supplier'), None)
    if supplier_field and supplier_field.get('corrected_by') and vendor_id:
        from security.supplier_memory import learn_from_approval
        memory = learn_from_approval(db, tenant_id=user['tenant_id'], observed_name=values.get('supplier'),
                                     vendor_id=vendor_id, document_id=document_id, approved_by=user['id'])
        if memory:
            _document_action(db, user, document_id, 'ai.supplier_memory_learned',
                             {'memory_id': str(memory['id']), 'vendor_id': str(vendor_id),
                              'approved_count': memory['approved_count'], 'source': 'human_correction'})
    return {"id": str(row["id"]), "documentId": str(row["document_id"]), "tenantId": str(row["tenant_id"]), "category": row["category"].upper(), "validation": row["validation_status"].upper(), "status": "COMPLETED", "createdAt": str(row["created_at"])}

def get_document_extraction(document_id: str, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        ownership = ' AND (owner_id=%s OR assigned_to=%s)' if user['role'] == 'accountant' else ''
        params = [document_id, user['tenant_id']] + ([user['id'], user['id']] if ownership else [])
        doc = db.execute('SELECT id,tenant_id,kind,content_revision FROM documents WHERE id=%s AND tenant_id=%s' + ownership, params).fetchone()
        if not doc:
            raise HTTPException(404, "Document not found.")
        extraction = db.execute("SELECT * FROM raw_extractions WHERE document_id=%s AND is_current=true ORDER BY run_number DESC LIMIT 1", (document_id,)).fetchone()
        kind_decision = chosen_classification(db, doc, extraction)
        fields = db.execute("SELECT * FROM field_predictions WHERE document_id=%s AND extraction_id=%s ORDER BY field_key", (document_id, extraction["id"] if extraction else None)).fetchall() if extraction else []
        items = db.execute("SELECT * FROM line_items WHERE document_id=%s AND extraction_id=%s ORDER BY line_number", (document_id, extraction["id"] if extraction else None)).fetchall() if extraction else []
        line_corrections = db.execute("""SELECT line_item_id,field_key,old_value,new_value,corrected_by,corrected_at
            FROM line_item_corrections WHERE document_id=%s ORDER BY corrected_at DESC""", (document_id,)).fetchall()
        currency_review = _currency_review(db, user['tenant_id'], document_id, fields)
        names = _user_names(db, user['tenant_id'], [row.get('corrected_by') for row in [*fields, *line_corrections]])
    currency = stored_currency(fields)
    field_rows = [prediction_dto(row, currency) for row in fields]
    for row in field_rows:
        # Who corrected it, by name: "Invoice number: typed by Jonathan, 25 Nov" (25 Nov review findings).
        row['correctedByName'] = names.get(row['correctedBy']) if row.get('correctedBy') else None
    return {
        "documentId": document_id,
        "contentRevision": doc['content_revision'],
        "classification": ((extraction['raw_json'].get('document_type') or
            ({'value': extraction['raw_json']['predicted_document_type'], 'status': 'classified',
              'reason': 'STRUCTURED_SOURCE_TYPE_CODE', 'evidence': []}
             if extraction['raw_json'].get('predicted_document_type') in {'credit_note','debit_note'} else {})) if extraction else {}),
        # A person's type choice for this extraction; "classification" stays what reading found.
        "kindDecision": json_safe(kind_decision) if kind_decision else None,
        "raw": extraction["raw_json"] if extraction else {},
        "warnings": extraction_guidance(extraction["raw_json"] if extraction else {}, items),
        "fields": field_rows,
        "lineItems": [line_dto(row, corrections=line_corrections) for row in items],
        "lineCorrections": [{**{key: str(value) if value is not None else None for key, value in row.items()},
                             'corrected_by_name': names.get(str(row['corrected_by'])) if row.get('corrected_by') else None}
                            for row in line_corrections],
        "currencyReview": currency_review,
    }

def _user_names(db, tenant_id, ids) -> dict:
    """User id -> name for the people who corrected fields, within this company only."""
    wanted = sorted({str(value) for value in ids if value is not None})
    if not wanted:
        return {}
    rows = db.execute('SELECT id,name FROM users WHERE tenant_id=%s AND id::text = ANY(%s)', (tenant_id, wanted)).fetchall()
    return {str(row['id']): row['name'] for row in rows}

def get_document_reviews(document_id: str, request: Request):
    user = _authorised_document(request, document_id)
    with connect() as db:
        submissions = db.execute("SELECT * FROM review_submissions WHERE document_id=%s AND tenant_id=%s ORDER BY created_at DESC", (document_id, user["tenant_id"])).fetchall()
        decisions = db.execute("SELECT * FROM review_decisions WHERE document_id=%s AND tenant_id=%s ORDER BY reviewed_at DESC", (document_id, user["tenant_id"])).fetchall()
    return {"submissions": [{"id": str(r["id"]), "submittedBy": str(r["submitted_by"]), "decision": r["decision"].upper(), "note": r["note"] or "", "createdAt": str(r["created_at"])} for r in submissions], "decisions": [{"id": str(r["id"]), "reviewedBy": str(r["reviewed_by"]), "decision": r["decision"].upper(), "note": r["note"] or "", "approvedRevision": r["approved_content_revision"], "createdAt": str(r["reviewed_at"])} for r in decisions]}

def get_document_validation(document_id: str, request: Request):
    user = _authorised_document(request, document_id)
    with connect() as db:
        doc, extraction, fields, items = load_current(db, document_id, user)
        validation = evaluate_document(doc, extraction, fields, items, db)
        stored_results = db.execute("""SELECT rule_id,rule_source,rule_version,document_type,status,severity,
            field_key,actual_value,expected_value,difference,prevents_approval,requires_review,message,created_at
            FROM validation_results WHERE document_id=%s AND tenant_id=%s AND content_revision=%s
            ORDER BY created_at, rule_id""", (document_id, user["tenant_id"], doc["content_revision"])).fetchall()
        exceptions = db.execute("SELECT id,type,severity,status,message,note,created_at,resolved_at FROM exceptions WHERE document_id=%s AND tenant_id=%s ORDER BY created_at", (document_id, user["tenant_id"])).fetchall()
    from validation.documents.document_validation import CAUSE_LABELS, exception_cause, read_status
    results = [{**e, 'cause': exception_cause(e['rule_id'], e['field_key'], e['message']) if e['status'] == 'failed' else None,
                'causeLabel': CAUSE_LABELS.get(exception_cause(e['rule_id'], e['field_key'], e['message'])) if e['status'] == 'failed' else None,
                'rule': e['rule_id'], 'ruleSource': e['rule_source'], 'ruleVersion': e['rule_version'],
                'documentType': e['document_type'], 'result': read_status(e), 'checkStatus': read_status(e),
                'field': e['field_key'], 'actualValue': e['actual_value'], 'expectedValue': e['expected_value'],
                'difference': e['difference'], 'preventsApproval': e['prevents_approval'],
                'requiresReview': e['requires_review'], 'message': e['message'], 'createdAt': str(e['created_at']),
                # A duplicate found names the other document; the review page links to it.
                **({'duplicate_of': e['expected_value']} if e['rule_id'] == 'EX-007' and e['status'] == 'failed' and e['expected_value'] else {})}
              for e in stored_results]
    if not results:
        results = [{**e, 'rule': e['code'], 'result': 'FAIL' if e.get('severity', 'high') == 'high' else 'WARNING',
                    'checkStatus': 'CHECKED'} for e in validation['errors']]
        results.extend(validation['checks'])
    external = [r for r in exceptions if not r['type'].startswith('VALIDATION:') and r['status'] != 'resolved']
    results.extend({'id': str(r['id']), 'rule': r['type'], 'result': 'FAIL' if r['severity'] == 'high' else 'WARNING', 'message': r['message']} for r in external)
    validation_status, blocking = validation_outcome(results, validation['errors'], external, validation['coverage_complete'])
    return {'documentId': document_id, 'contentRevision': doc['content_revision'], 'status': doc['status'].upper(),
            'validationStatus': validation_status, 'reviewRequired': True,
            'coverageComplete': validation['coverage_complete'],
            'validationPassed': validation.get('validation_passed', not validation['errors']),
            'notApplicable': sum(r['result'] == 'NOT_APPLICABLE' for r in results),
            'accountingApprovalPerformed': False, 'passed': int(not validation['errors'] and validation['coverage_complete']),
            'warnings': sum(r['result'] in {'WARNING', 'NOT_CHECKED'} for r in results), 'failed': sum(r['result'] in {'FAIL', 'FAILED'} for r in results),
            'blocking': blocking, 'results': results, 'vendorMatch': validation.get('vendor_match')}

def get_processing_history(document_id: str, request: Request):
    user = _authorised_document(request, document_id)
    with connect() as db:
        jobs = db.execute("SELECT id,status,attempt_count,max_attempts,last_error,created_at,finished_at FROM pending_jobs WHERE document_id=%s AND tenant_id=%s ORDER BY created_at DESC", (document_id, user["tenant_id"])).fetchall()
        history = db.execute("SELECT old_status,new_status,changed_by,reason,created_at FROM document_status_history WHERE document_id=%s AND tenant_id=%s ORDER BY created_at DESC", (document_id, user["tenant_id"])).fetchall()
    return {"jobs": [{"id": str(r["id"]), "status": r["status"].upper(), "attempts": r["attempt_count"], "maxAttempts": r["max_attempts"], "error": r["last_error"], "createdAt": str(r["created_at"]), "finishedAt": str(r["finished_at"]) if r["finished_at"] else None} for r in jobs], "statusHistory": [{"from": r["old_status"], "to": r["new_status"], "changedBy": str(r["changed_by"]) if r["changed_by"] else None, "reason": r["reason"], "createdAt": str(r["created_at"])} for r in history]}

CURRENCY_DECISION = 'currency.decision'


def _currency_review(db, tenant_id, document_id, fields):
    """Advice for the reviewer. Only a supplier already in this tenant's contacts counts as verified."""
    from validation.matching.vendor_matching import normalize_vendor_name
    if not any(row['field_key'] == 'currency' for row in fields):
        return None
    supplier = next((row for row in fields if row['field_key'] == 'supplier'), None)
    name = effective_value(supplier) if supplier else None
    wanted = normalize_vendor_name(name) if name else None
    supplier_record = None
    if wanted:
        vendors = db.execute("SELECT vendor_name,address FROM vendors WHERE tenant_id=%s", (tenant_id,)).fetchall()
        vendor = next((v for v in vendors if normalize_vendor_name(v['vendor_name']) == wanted), None)
        if vendor:
            approved = db.execute("""SELECT supplier_name,currency FROM standardised_records
                WHERE tenant_id=%s AND is_current AND document_id<>%s""", (tenant_id, document_id)).fetchall()
            counts = {}
            for record in approved:
                if record['supplier_name'] and normalize_vendor_name(record['supplier_name']) == wanted:
                    counts[record['currency']] = counts.get(record['currency'], 0) + 1
            supplier_record = {'name': vendor['vendor_name'], 'address': vendor['address'],
                               'records': [{'currency': code, 'count': count} for code, count in sorted(counts.items())]}
    review = build_currency_review(fields, supplier_record=supplier_record)
    row = db.execute("""SELECT details,created_at,user_name FROM audit_logs WHERE tenant_id=%s AND resource=%s AND action=%s
        ORDER BY created_at DESC LIMIT 1""", (tenant_id, str(document_id), CURRENCY_DECISION)).fetchone()
    if row:
        details = json.loads(row['details'])
        review['decision'] = {**details, 'by': row['user_name'], 'at': row['created_at'].isoformat()}
    return review


def _refuse_unstorable_amount(db, document_id, field_key, value):
    """422 for an amount the books cannot hold exactly in the document's currency, and for a new currency that could
    not hold an amount already saved. An amount that is already bad does not block the currency: it stays marked."""
    stored = db.execute("""SELECT fp.* FROM field_predictions fp JOIN raw_extractions re ON re.id=fp.extraction_id
        AND re.is_current=true WHERE fp.document_id=%s ORDER BY fp.field_key""", (document_id,)).fetchall()
    before = stored_currency(stored)
    if field_key != 'currency':
        problem = money_problem(value, before)
        if problem:
            raise HTTPException(422, problem)
        return
    for row in stored:
        if row['field_key'] in CORRECTABLE_MONEY_FIELDS:
            amount, already = readable_value(row, before)
            problem = None if already or amount is None else money_problem(amount, value)
            if problem:
                raise HTTPException(422, f"{row['field_label']} is {amount}, which {value} cannot hold. {problem} "
                                         "Correct that amount first, then change the currency.")


def correct_extracted_field(document_id: str, field_key: str, data: FieldCorrectionInput, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    # Accept existing API and M2 keys as stored; key translation belongs to the
    # extraction adapter. Never allow arbitrary prediction metadata to be edited.
    if field_key not in CORRECTABLE_FIELDS:
        raise HTTPException(422, "Unsupported extraction field.")
    if field_key in CORRECTABLE_MONEY_FIELDS:
        if not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', data.value):
            raise HTTPException(422, "Amounts must be finite decimal strings without currency prefixes.")
    elif field_key in {'date', 'due', 'invoice_date', 'due_date'}:
        try:
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', data.value):
                raise ValueError
            date.fromisoformat(data.value)
        except ValueError:
            raise HTTPException(422, "Dates must be valid YYYY-MM-DD values.")
    elif field_key == 'currency' and data.value not in CURRENCY_MINOR_UNITS:
        raise HTTPException(422, "Currency must be an assigned supported ISO 4217 code.")
    elif field_key == 'transaction_time':
        try:
            field_value('transaction_time', data.value)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    ownership = " AND (d.owner_id=%s OR d.assigned_to=%s)" if user['role'] == 'accountant' else ""
    owner_params = [user['id'], user['id']] if ownership else []
    with connect() as db:
        document = db.execute(f"""SELECT d.id,d.content_revision,d.status,d.excluded_at FROM documents d
            WHERE d.id=%s AND d.tenant_id=%s{ownership} FOR UPDATE""",
            [document_id, user['tenant_id'], *owner_params]).fetchone()
        if not document:
            raise HTTPException(404, "Document not found.")
        refuse_set_aside(document)
        if document['content_revision'] != data.expectedContentRevision:
            raise HTTPException(409, "The document changed. Refresh it before correcting this field.")
        if document['status'] in {'completed', 'standardised'}:
            raise HTTPException(409, "Standardised documents require an amendment.")
        if field_key == 'currency' or field_key in CORRECTABLE_MONEY_FIELDS:
            _refuse_unstorable_amount(db, document_id, field_key, data.value)
        decision = None
        if field_key == 'currency':
            # Saved in this transaction, so the value cannot change without its audit row.
            stored = db.execute("""SELECT fp.* FROM field_predictions fp JOIN raw_extractions re ON re.id=fp.extraction_id AND re.is_current=true
                WHERE fp.document_id=%s""", (document_id,)).fetchall()
            current = next((item for item in stored if item['field_key'] == 'currency'), None)
            decision = decision_details(_currency_review(db, user['tenant_id'], document_id, stored), data.value, current.get('current_value') if current else None)
        db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)",
                   (str(user['id']), 'Extracted field corrected'))
        added = _add_missing_field(db, document_id, field_key, user)
        # Repeat tenant, visibility and revision guards in the write itself.
        # Preserve resolution/raw/provenance; the existing trigger appends history.
        row = db.execute(f"""UPDATE field_predictions AS fp
            SET current_value=%s, corrected_by=%s, corrected_at=now()
            FROM documents d JOIN raw_extractions re ON re.document_id=d.id AND re.is_current=true
            WHERE fp.document_id=d.id AND fp.extraction_id=re.id
              AND d.id=%s AND d.tenant_id=%s AND d.content_revision=%s
              AND d.status NOT IN ('completed','standardised'){ownership}
              AND fp.field_key=%s RETURNING fp.*""",
            [data.value, user['id'], document_id, user['tenant_id'], data.expectedContentRevision,
             *owner_params, field_key]).fetchone()
        if not row:
            raise HTTPException(404, "Extraction field not found.")
        revision = db.execute(f"""UPDATE documents AS d
            SET content_revision=content_revision+1,status='corrected',updated_at=now()
            WHERE d.id=%s AND d.tenant_id=%s AND d.content_revision=%s{ownership}
            RETURNING content_revision""",
            [document_id, user['tenant_id'], data.expectedContentRevision, *owner_params]).fetchone()
        if not revision:
            raise HTTPException(409, "The document changed. Refresh it before correcting this field.")
        if decision:
            db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                VALUES (%s,%s,%s,%s,%s,%s,%s)""", (user['tenant_id'], user['id'], user.get('name', 'Workspace user'), user['role'],
                CURRENCY_DECISION, str(document_id), json.dumps(decision, default=str)))
        _notify_tenant_users(db, user['tenant_id'], user['id'], 'Document field corrected',
                             f"{document.get('document_code', 'A document')} was corrected and needs review.", f"documents/{document_id}")
    return {"key": row["field_key"], "value": row["current_value"], "correctedBy": str(row["corrected_by"]),
            "contentRevision": revision['content_revision'], "added": added}

AI_ASSIST_ACTION = 'ai_assist.result'
AI_ASSIST_DECISION = 'ai_assist.decision'
AI_ASSIST_LIMIT_PER_10_MIN = 6


def _assist_document(db, document_id, user):
    ownership = " AND (d.owner_id=%s OR d.assigned_to=%s)" if user['role'] == 'accountant' else ""
    params = [document_id, user['tenant_id'], *([user['id'], user['id']] if ownership else [])]
    document = db.execute(f"SELECT d.id,d.status,d.kind,d.content_revision,d.tenant_id FROM documents d WHERE d.id=%s AND d.tenant_id=%s{ownership}", params).fetchone()
    if not document:
        raise HTTPException(404, "Document not found.")
    return document


def request_ai_assist(document_id: str, data: AIAssistInput, request: Request):
    """Local-model second pass. Advice only: applying a value uses the normal correction route."""
    from services.extraction.ai.ai_assist import AssistUnavailable, run_ai_assist
    from services.extraction.ai.qwen_provider import qwen_mode
    from services.queue.jobs import BACKEND_ROOT, resolve_document_from_database
    user = require_workspace_user(request, {"local_admin", "accountant"})
    if qwen_mode() not in {'manual', 'both'}:
        raise HTTPException(409, "AI Assist is turned off on this installation. Continue reviewing manually.")
    with connect() as db:
        document = _assist_document(db, document_id, user)
        if document['status'] in {'completed', 'standardised', 'queued', 'processing'}:
            raise HTTPException(409, "AI Assist is available only while a document is in review.")
        recent = db.execute("""SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s AND resource=%s AND action=%s
            AND created_at > now() - interval '10 minutes'""", (user['tenant_id'], str(document_id), AI_ASSIST_ACTION)).fetchone()['n']
        if recent >= AI_ASSIST_LIMIT_PER_10_MIN:
            raise HTTPException(429, "AI Assist was used several times on this document just now. Try again in a few minutes.")
        extraction = db.execute("SELECT service_run_id FROM raw_extractions WHERE document_id=%s AND is_current=true", (document_id,)).fetchone()
        if not extraction or not extraction['service_run_id']:
            raise HTTPException(409, "This document has no current extraction to examine.")
        saved = db.execute("""SELECT fp.field_key,fp.current_value FROM field_predictions fp JOIN raw_extractions re ON re.id=fp.extraction_id
            WHERE fp.document_id=%s AND re.is_current=true AND fp.corrected_at IS NOT NULL""", (document_id,)).fetchall()
    corrected = {row['field_key']: row['current_value'] for row in saved}
    # Advice is computed with no database transaction held open during inference.
    try:
        source = resolve_document_from_database(document_id)
        if not source or not Path(source).is_file():
            raise AssistUnavailable('SOURCE_UNAVAILABLE', 'The original file is not available on this machine.')
        result = run_ai_assist(extraction['service_run_id'], source, data.fields, root=BACKEND_ROOT, current_values=_corrected_by_source_key(corrected))
    except AssistUnavailable as unavailable:
        result = {'version': 'ai-assist/1', 'status': unavailable.code, 'fields': [], 'message': unavailable.message}
    stored = {**result, 'content_revision': document['content_revision'], 'requested_fields': data.fields or []}
    with connect() as db:
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""", (user['tenant_id'], user['id'], user.get('name', 'Workspace user'), user['role'],
            AI_ASSIST_ACTION, str(document_id), json.dumps(stored, default=str)))
    return stored


def _corrected_by_source_key(corrected):
    from services.extraction.classification.route_extraction import RECOVERY_FIELDS
    from services.extraction.contracts.accounting_contract import FIELD_KEYS
    return {name: corrected[FIELD_KEYS.get(name, name)] for names in RECOVERY_FIELDS.values() for name in names
            if FIELD_KEYS.get(name, name) in corrected}


def get_ai_assist(document_id: str, request: Request):
    from services.extraction.ai.qwen_provider import qwen_mode
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        kind = _assist_document(db, document_id, user)['kind']
        row = db.execute("""SELECT details,created_at,user_name FROM audit_logs WHERE tenant_id=%s AND resource=%s AND action=%s
            ORDER BY created_at DESC LIMIT 1""", (user['tenant_id'], str(document_id), AI_ASSIST_ACTION)).fetchone()
        decisions = db.execute("""SELECT details,created_at,user_name FROM audit_logs WHERE tenant_id=%s AND resource=%s AND action=%s
            ORDER BY created_at""", (user['tenant_id'], str(document_id), AI_ASSIST_DECISION)).fetchall()
    from services.extraction.classification.route_extraction import RECOVERY_FIELDS
    from services.extraction.contracts.accounting_contract import FIELD_KEYS
    return {'available': qwen_mode() in {'manual', 'both'},
            'supportedFields': [{'field': name, 'storedKey': FIELD_KEYS.get(name, name)} for name in RECOVERY_FIELDS.get(kind, ())],
            'latest': (_assist_result(row, FIELD_KEYS) if row else None),
            'decisions': [{**json.loads(item['details']), 'by': item['user_name'], 'at': item['created_at'].isoformat()} for item in decisions]}


def _assist_result(row, field_keys):
    """Audit rows are permanent, so a result stored by an older version must still read."""
    result = json.loads(row['details'])
    for item in result.get('fields') or []:
        item.setdefault('stored_key', field_keys.get(item.get('field'), item.get('field')))
    return {**result, 'requestedBy': row['user_name'], 'requestedAt': row['created_at'].isoformat()}


def decide_ai_assist(document_id: str, data: AIAssistDecisionInput, request: Request):
    """Record the reviewer's decision for audit. A value changes only through the correction route."""
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        _assist_document(db, document_id, user)
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""", (user['tenant_id'], user['id'], user.get('name', 'Workspace user'), user['role'],
            AI_ASSIST_DECISION, str(document_id), json.dumps({'field': data.field, 'decision': data.decision, 'attempt_id': data.attemptId})))
    return {'recorded': True}


class LineItemInput(BaseModel):
    description: str = Field(min_length=1, max_length=2000)
    quantity: str | None = Field(default=None, max_length=40)
    unitPrice: str | None = Field(default=None, max_length=40)
    amount: str = Field(min_length=1, max_length=40)
    sourcePage: int = Field(strict=True, ge=1)
    sourceNote: str = Field(min_length=10, max_length=2000)
    expectedContentRevision: int = Field(strict=True, ge=1)


def add_line_item(document_id: str, data: LineItemInput, request: Request):
    """Human transcription of a missing printed row, with revision and audit guards."""
    user = require_workspace_user(request, {'local_admin', 'accountant'})
    description, note = data.description.strip(), data.sourceNote.strip()
    if not description or len(note) < 10:
        raise HTTPException(422, 'Enter the printed description and explain its source.')
    values = {'description': description}
    try:
        for key, raw, scale in [('quantity', data.quantity, 3), ('unit_price', data.unitPrice, 4), ('amount', data.amount, 2)]:
            if raw is None:
                values[key] = None
            elif not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', raw):
                raise ValueError('Use a plain decimal string; leave unprinted optional cells empty.')
            else:
                values[key] = decimal_text(raw, precision=14, scale=scale)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with connect() as db:
        document = _lock_workspace_document(db, document_id, user)
        if document['status'] not in {'extracted', 'corrected', 'exception'}:
            raise HTTPException(409, 'Missing rows can only be added before submission.')
        if document['content_revision'] != data.expectedContentRevision:
            raise HTTPException(409, 'The document changed. Refresh before adding a row.')
        if data.sourcePage > (document.get('page_count') or 1):
            raise HTTPException(422, 'The source page is outside this document.')
        extraction = _require_current_extraction(db, document_id)
        evidence = {key: [{'page': data.sourcePage, 'text': str(value), 'method': 'HUMAN',
                          'source_note': note, 'reviewed_by': str(user['id'])}]
                    for key, value in values.items() if value is not None}
        row = db.execute("""INSERT INTO line_items(document_id,extraction_id,line_number,description,quantity,unit_price,amount,field_states,evidence,candidates)
            SELECT %s,%s,COALESCE(MAX(line_number),0)+1,%s,%s,%s,%s,%s::jsonb,%s::jsonb,'{}'::jsonb
            FROM line_items WHERE document_id=%s AND extraction_id=%s RETURNING *""",
            (document_id, extraction['id'], description, values['quantity'], values['unit_price'], values['amount'],
             json.dumps({key: 'resolved' if value is not None else 'missing' for key, value in values.items()}),
             json.dumps(evidence), document_id, extraction['id'])).fetchone()
        for key, value in values.items():
            if value is not None:
                db.execute('INSERT INTO line_item_corrections(line_item_id,document_id,field_key,old_value,new_value,corrected_by) VALUES (%s,%s,%s,NULL,%s,%s)',
                           (row['id'], document_id, key, value, user['id']))
        db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)",
                   (str(user['id']), 'Missing printed line item transcribed'))
        revision = db.execute("UPDATE documents SET content_revision=content_revision+1,status='corrected',updated_at=now() WHERE id=%s RETURNING content_revision", (document_id,)).fetchone()
        db.execute('INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                   (user['tenant_id'], user['id'], user.get('name', 'Workspace user'), user['role'], 'document.line_item_added', document_id,
                    json.dumps({'line_item_id': str(row['id']), 'source_page': data.sourcePage, 'source_note': note,
                                'content_revision': revision['content_revision'], 'values': values})))
        validation = validate_document(db, document_id, user)
    return {'id': str(row['id']), 'contentRevision': revision['content_revision'], 'validation': validation}


def correct_line_item(document_id: str, line_item_id: str, field_key: str, data: LineItemCorrectionInput, request: Request):
    user = require_workspace_user(request, {'local_admin', 'accountant'})
    if field_key not in {'description', 'quantity', 'unit_price', 'amount'}:
        raise HTTPException(422, 'Unsupported line-item field.')
    value = data.value
    if field_key != 'description':
        try:
            if not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', value):
                raise ValueError('Use a plain decimal string.')
            value = decimal_text(value, precision=14, scale={'quantity': 3, 'unit_price': 4, 'amount': 2}[field_key])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    with connect() as db:
        document = _lock_workspace_document(db, document_id, user)
        if document['content_revision'] != data.expectedContentRevision:
            raise HTTPException(409, 'The document changed. Refresh before correcting this line.')
        item = db.execute("""SELECT li.* FROM line_items li JOIN raw_extractions re
            ON re.id=li.extraction_id AND re.document_id=li.document_id AND re.is_current=true
            WHERE li.id=%s AND li.document_id=%s FOR UPDATE""", (line_item_id, document_id)).fetchone()
        if not item:
            raise HTTPException(404, 'Current extraction line item not found.')
        old_value = item[field_key]
        visibility = ' AND (d.owner_id=%s OR d.assigned_to=%s)' if user['role'] == 'accountant' else ''
        owners = [user['id'], user['id']] if visibility else []
        changed = db.execute(f"""UPDATE line_items AS li SET {field_key}=%s
            FROM documents d JOIN raw_extractions re ON re.document_id=d.id AND re.is_current=true
            WHERE li.document_id=d.id AND li.extraction_id=re.id AND li.id=%s
              AND d.id=%s AND d.tenant_id=%s AND d.content_revision=%s
              AND d.status NOT IN ('completed','standardised'){visibility} RETURNING li.*""",
            [value, line_item_id, document_id, user['tenant_id'], data.expectedContentRevision, *owners]).fetchone()
        if not changed:
            raise HTTPException(409, 'The document changed while correcting this line.')
        db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)",
                   (str(user['id']), 'Extracted line item corrected'))
        revision = db.execute(f"""UPDATE documents AS d SET content_revision=content_revision+1,status='corrected',updated_at=now()
            WHERE d.id=%s AND d.tenant_id=%s AND d.content_revision=%s{visibility} RETURNING content_revision""",
            [document_id, user['tenant_id'], data.expectedContentRevision, *owners]).fetchone()
        if not revision:
            raise HTTPException(409, 'The document changed while correcting this line.')
        db.execute("""INSERT INTO line_item_corrections(line_item_id,document_id,field_key,old_value,new_value,corrected_by)
            VALUES (%s,%s,%s,%s,%s,%s)""", (line_item_id, document_id, field_key,
                str(old_value) if old_value is not None else None, value, user['id']))
        _notify_tenant_users(db, user['tenant_id'], user['id'], 'Line item corrected',
                             f"{document.get('document_code', 'A document')} has a corrected line item and needs review.", f"documents/{document_id}")
    return {'lineItemId': line_item_id, 'fieldKey': field_key, 'value': value,
            'correctedBy': str(user['id']), 'contentRevision': revision['content_revision']}

def request_record_amendment(record_id: str, data: RecordAmendmentInput, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        row = db.execute("""INSERT INTO record_amendments(original_record_id,document_id,tenant_id,requested_by,reason)
            SELECT id,document_id,tenant_id,%s,%s FROM standardised_records
            WHERE id=%s AND tenant_id=%s RETURNING *""", (user["id"], data.reason.strip(), record_id, user["tenant_id"])).fetchone()
    if not row:
        raise HTTPException(404, "Standardised record not found.")
    return {"id": str(row["id"]), "recordId": record_id, "status": row["status"], "createdAt": str(row["created_at"])}

class ValidationReviewInput(BaseModel):
    rule: str = Field(max_length=32)
    note: str = Field(max_length=4000)
    expectedContentRevision: int = Field(ge=1)


def accept_validation_review(document_id: str, data: ValidationReviewInput, request: Request):
    """An accountant settles a finding that only a person can settle, with a reason on the audit log.

    It applies to this exact revision. A later correction starts a new revision, so the finding returns.
    Local-admin approval is still required afterwards, and nothing here approves or standardises.
    """
    from validation.documents.document_validation import REVIEWABLE_RULES, evaluate_document, load_current
    user = require_workspace_user(request, {"local_admin", "accountant"})
    note = data.note.strip()
    if data.rule not in REVIEWABLE_RULES:
        raise HTTPException(422, "This finding cannot be settled by review.")
    if len(note) < 10:
        raise HTTPException(422, "Say why this is acceptable, in at least 10 characters.")
    with connect() as db:
        document = _lock_workspace_document(db, document_id, user)
        if document['status'] not in {'extracted', 'corrected', 'exception'}:
            raise HTTPException(409, "Only a document that has not been submitted can be reviewed here.")
        if data.expectedContentRevision != document['content_revision']:
            raise HTTPException(409, "The document changed. Refresh it before reviewing this finding.")
        doc, extraction, fields, items = load_current(db, document_id, user)
        live = evaluate_document(doc, extraction, fields, items, db)
        error = next((e for e in live['errors'] if e.get('code') == data.rule), None)
        open_check = next((c for c in live['checks'] if c.get('rule') == data.rule and c.get('checkStatus') == 'NOT_CHECKED' and c.get('required', True)), None)
        if not error and not open_check:
            raise HTTPException(409, "There is no open finding for this rule at this revision.")
        anomaly = (error or {}).get('transaction_anomaly') or {}
        details = {'rule': data.rule, 'note': note, 'content_revision': document['content_revision'],
                   **({key: anomaly.get(key) for key in ('amount', 'currency', 'upper_bound', 'baseline_median', 'baseline_count')} if anomaly else {})}
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""", (user['tenant_id'], user['id'], user.get('name', 'Workspace user'), user['role'],
            REVIEW_ACTION, str(document_id), json.dumps(details, default=str)))
        return validate_document(db, document_id, user)


def revalidate_document(document_id: str, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        return validate_document(db, document_id, user)


class KindChoiceInput(BaseModel):
    kind: str = Field(min_length=1, max_length=32)
    expectedContentRevision: int = Field(strict=True, ge=1)


def choose_document_kind(document_id: str, data: KindChoiceInput, request: Request):
    """A person chooses the document type when reading could not settle it, then the checks run again.

    Allowed until the document is submitted. The choice is audited and counts as the classification
    for the current extraction only (kind_choice); approval by a local admin is still required.
    """
    user = require_workspace_user(request, {"local_admin", "accountant"})
    kind = data.kind.strip().lower()
    if kind not in CHOOSABLE_KINDS:
        raise HTTPException(422, "Choose invoice, bill, receipt, credit note or debit note.")
    with connect() as db:
        document = _lock_workspace_document(db, document_id, user)
        if document['status'] not in CHOOSABLE_STATUSES:
            raise HTTPException(409, "This document has been submitted or approved, so its type cannot be changed here.")
        if data.expectedContentRevision != document['content_revision']:
            raise HTTPException(409, "The document changed. Refresh it before choosing its type.")
        extraction = db.execute('SELECT * FROM raw_extractions WHERE document_id=%s AND is_current=true', (document_id,)).fetchone()
        if not extraction:
            raise HTTPException(422, "The document has not been read yet. Wait for reading to finish, or read it again.")
        try:
            chosen = choose_kind(db, document, extraction, kind, user)
        except LookupError as exc:
            raise HTTPException(409, "The document changed. Refresh it before choosing its type.") from exc
        validation = validate_document(db, document_id, user)
    return {"documentId": document_id, "kind": kind.upper(), "code": chosen['document_code'], "kindDetected": True,
            "previousKind": str(chosen['previous_kind']).upper(), "contentRevision": chosen['content_revision'],
            "fieldsAdded": chosen['fields_added'], "validation": validation}

def save_document_draft(document_id: str, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        row = db.execute("""UPDATE documents SET updated_at=now()
            WHERE id=%s AND tenant_id=%s AND status NOT IN ('completed','standardised')
            RETURNING id,status,updated_at""", (document_id, user["tenant_id"])).fetchone()
    if not row: raise HTTPException(404, "Document cannot be saved as a draft.")
    return {"documentId": str(row["id"]), "status": row["status"].upper(), "savedAt": str(row["updated_at"])}

def approval_blockers(result, external=()) -> str:
    """Name what blocks submission or approval, in plain words, so the screen can say why (bug b, 24 Nov demo)."""
    parts = []
    for error in result.get('errors') or []:
        where = f" ({error.get('field')})" if error.get('field') else ""
        parts.append(f"{error.get('code')}{where}: {error.get('message') or 'needs fixing'}")
    if not result.get('coverage_complete'):
        open_checks = [c.get('rule') for c in result.get('checks') or []
                       if c.get('required', True) and c.get('checkStatus') not in {'CHECKED', 'NOT_APPLICABLE'}]
        parts.append("Checks not run yet: " + (", ".join(str(rule) for rule in open_checks[:5]) or "type-specific checks") + ".")
    for row in external or []:
        parts.append(f"Open exception {row.get('type')}: {row.get('message') or 'resolve it on the Exceptions page'}")
    return "Blocking: " + "; ".join(parts[:6]) if parts else ""


def _require_approvable_document(db, document, user):
    from validation.documents.document_validation import evaluate_document, load_current
    _, extraction, fields, items = load_current(db, str(document['id']), user)
    result = evaluate_document(document, extraction, fields, items, db)
    external = db.execute("SELECT id,type,message FROM exceptions WHERE document_id=%s AND tenant_id=%s AND type NOT LIKE 'VALIDATION:%%' AND status<>'resolved' LIMIT 3",
                          (document['id'], document['tenant_id'])).fetchall()
    if result['errors'] or not result.get('coverage_complete') or external:
        raise HTTPException(422, 'Resolve the current validation findings and revalidate before submission or approval. '
                            + approval_blockers(result, external))
    stored = db.execute("""SELECT count(*) AS total, count(*) FILTER (WHERE status='failed' OR prevents_approval OR (status='not_checked' AND requires_review)) AS failures
        FROM validation_results WHERE document_id=%s AND tenant_id=%s AND content_revision=%s""",
        (document['id'], document['tenant_id'], document['content_revision'])).fetchone()
    if not stored or not stored['total'] or stored['failures']:
        raise HTTPException(422, 'Save and revalidate the current revision before submission or approval.')


def _lock_review_document(db, document_id, user):
    """_lock_workspace_document for the review steps, also when the actor is the company's agent (AG-06).

    A person gets _lock_workspace_document unchanged. That function admits only an accountant or a local admin, so an
    agent is checked the way a local admin is: a document of its own company, locked, not set aside and not yet
    standardised. An accountant's owner-or-assignee filter would hide every document from an agent, which owns none.
    HTTP callers are never agents (require_workspace_user admits only the route's roles)."""
    from services.agents.config import AGENT_ROLE
    if user.get('role') != AGENT_ROLE:
        return _lock_workspace_document(db, document_id, user)
    if not user.get('tenant_id') or not user.get('id'):
        raise HTTPException(403, 'This document action requires a company accountant or administrator.')
    return _lock_workspace_document(db, document_id, {**user, 'role': 'local_admin'})


def submit_document_review(document_id: str, data: ReviewInput, request: Request):
    user = require_workspace_user(request, {"accountant"})
    with connect() as db:
        return _submit_document_review(db, user, document_id, data)


def _submit_document_review(db, user, document_id, data):
    document = _lock_review_document(db, document_id, user)
    _require_current_extraction(db, document_id)
    if document['status'] not in {'extracted','corrected','exception'}:
        raise HTTPException(409, 'Only extracted documents can be submitted for review.')
    if data.expectedContentRevision is not None and data.expectedContentRevision != document["content_revision"]:
        raise HTTPException(409, "The document changed. Refresh it before submitting for approval.")
    if data.decision != "submitted":
        raise HTTPException(422, "Accountants submit documents for approval; only local administrators can decide them.")
    _require_approvable_document(db, document, user)
    db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)", (str(user['id']), 'Submitted for independent approval'))
    db.execute("INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,note,content_revision) VALUES (%s,%s,%s,%s,%s,(SELECT content_revision FROM documents WHERE id=%s))", (document_id, user["tenant_id"], user["id"], data.decision, data.note, document_id))
    _notify_tenant_users(db, user['tenant_id'], user['id'], 'Document submitted for approval',
                         f"{document.get('document_code', 'A document')} is ready for approval.", f"documents/{document_id}", roles=('local_admin',))
    next_status = "in_review"
    db.execute("UPDATE documents SET status=%s,updated_at=now() WHERE id=%s", (next_status, document_id))
    _document_action(db, user, document_id, 'document.submitted', {'content_revision': document['content_revision'], 'note': data.note})
    return {"documentId": document_id, "decision": data.decision, "status": next_status.upper()}


def decide_document_review(document_id: str, data: ReviewDecisionInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        return _decide_document_review(db, user, document_id, data)


class _SameReviewer(HTTPException):
    """Preserve the single endpoint's error while letting bulk give a specific reason."""

    def __init__(self):
        super().__init__(422, "The document has not been submitted for approval.")


_NOTIFICATION_KINDS = {'bill': 'Bill', 'invoice': 'Invoice', 'receipt': 'Receipt', 'credit_note': 'Credit note',
                       'debit_note': 'Debit note'}


def notification_label(kind: str | None, category: str | None, number: str | None, code: str | None) -> str:
    """'Bill HS1001' (audit 29 Nov #20): a person's name for a document, by kind and its own number. A supplier's
    invoice is a bill; without a number the internal code is used, so the label is never empty."""
    noun = 'Bill' if kind == 'invoice' and category == 'accounts_payable' else _NOTIFICATION_KINDS.get(kind or '', 'Document')
    return f"{noun} {(number or '').strip() or code or ''}".strip()


def review_notification(db, tenant_id, document_id, code: str | None, decision: str) -> tuple[str, str]:
    """Title and message for the person who submitted the document, once the admin decides.

    Only a document in review can be decided, so its record does not exist yet: the side comes from the document
    (chosen at upload) and the number from the reviewed fields, read the way the record will be (record_values applies
    the accountant's corrections). All of it runs in a savepoint: the wording must never stop a decision, so any failure
    falls back to "Document <code>".
    """
    from services.extraction.contracts.accounting_contract import record_values
    kind = category = number = None
    db.execute('SAVEPOINT review_notification')
    try:
        row = db.execute('SELECT kind,category FROM documents WHERE id=%s AND tenant_id=%s',
                         (document_id, tenant_id)).fetchone() or {}
        kind, category = row.get('kind'), row.get('category')
        fields = db.execute("""SELECT p.* FROM field_predictions p JOIN raw_extractions x ON x.id=p.extraction_id
            WHERE p.document_id=%s AND x.document_id=%s AND x.is_current""", (document_id, document_id)).fetchall()
        values = record_values(fields)
        # The same fallbacks the record uses for bills and receipts (not the account number: that is the payer's).
        number = str(next((values.get(key) for key in ('invoice', 'reference', 'bill_number', 'bill_reference',
                                                         'receipt_number', 'receipt_reference') if values.get(key)),
                          '')).strip() or None
        db.execute('RELEASE SAVEPOINT review_notification')
    except Exception:
        db.execute('ROLLBACK TO SAVEPOINT review_notification')
    label = notification_label(kind, category, number, code)
    suffix = f' ({code})' if code and code not in label else ''
    if decision == 'approved':
        return f'{label} approved', f'{label}{suffix} was approved.'
    return f'{label} sent back to fix', f'{label}{suffix} was sent back to you to fix. Open it to see the review note.'


def _decide_document_review(db, user, document_id, data):
    document = _lock_review_document(db, document_id, user)
    _require_current_extraction(db, document_id)
    if document["status"] != "in_review":
        raise HTTPException(409, "Only documents currently in review can be approved or returned.")
    if data.expectedContentRevision is not None and data.expectedContentRevision != document["content_revision"]:
        raise HTTPException(409, "The document changed. Refresh it before deciding this review.")
    submission = db.execute("""SELECT id,submitted_by FROM review_submissions
        WHERE document_id=%s AND tenant_id=%s AND decision='submitted' AND content_revision=%s
        ORDER BY created_at DESC, id DESC LIMIT 1""", (document_id, user["tenant_id"], document["content_revision"])).fetchone()
    if not submission:
        raise HTTPException(422, "The document has not been submitted for approval.")
    if submission["submitted_by"] == user["id"]:
        raise _SameReviewer()
    account = None
    if data.decision == 'approved':
        _require_approvable_document(db, document, user)
        account = require_clear(db, user, document)  # SEC-06: a changed bank account waits for a call-back, on every path here
    db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)", (str(user['id']), 'Independent review: ' + data.decision))
    db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,note,approved_content_revision)
        SELECT %s,%s,%s,%s,%s,%s,content_revision FROM documents WHERE id=%s AND tenant_id=%s""", (submission["id"], document_id, user["tenant_id"], user["id"], data.decision, data.note, document_id, user["tenant_id"]))
    store_reading(db, user, document, account)  # FIXES-18E: the account later bills are compared with
    next_status = "validated" if data.decision == "approved" else "exception"
    db.execute("UPDATE documents SET status=%s,updated_at=now() WHERE id=%s", (next_status, document_id))
    _document_action(db, user, document_id, 'document.' + data.decision, {'content_revision': document['content_revision'], 'submission_id': str(submission['id']), 'note': data.note})
    title, message = review_notification(db, user['tenant_id'], document_id, document.get('document_code'), data.decision)
    db.execute("INSERT INTO notifications(tenant_id,user_id,type,title,message,resource) VALUES (%s,%s,%s,%s,%s,%s)", (user['tenant_id'], submission['submitted_by'], 'document_workflow', title, message, f"documents/{document_id}"))
    return {"documentId": document_id, "decision": data.decision, "reviewedBy": str(user["id"]), "status": next_status.upper()}


class ReviewBulkItem(BaseModel):
    documentId: str
    expectedContentRevision: int


class BulkReviewInput(BaseModel):
    items: list[ReviewBulkItem] = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=4000)


class BulkDecisionInput(BulkReviewInput):
    decision: Literal["approved"]


def _bulk_review(user, data, action, review_type, decision):
    results = []
    for item in data.items:
        result = {"documentId": item.documentId}
        try:
            document_id = str(_uuid_or_422(item.documentId, "document id"))
            if item.expectedContentRevision < 1:
                raise HTTPException(422, "The expected document revision must be at least 1.")
            review = review_type(decision=decision, note=data.note, expectedContentRevision=item.expectedContentRevision)
            with connect() as db:
                response = action(db, user, document_id, review)
            result.update(ok=True, status=response["status"])
        except _SameReviewer:
            result.update(ok=False, reason="Someone else must review this document because you submitted it for approval.")
        except HTTPException as error:
            detail = error.detail
            if isinstance(detail, dict) and detail.get("code") in PAYEE_CODES:  # the reason stays text for the screen
                result.update(ok=False, reason=detail["message"], code=detail["code"], requestId=detail["requestId"])
            else:
                result.update(ok=False, reason=detail)
        except Exception:
            review_logger.exception("Bulk %s failed for document %s", decision, item.documentId)
            result.update(ok=False, reason="The document review could not be saved. Check the document and review note.")
        results.append(result)
    return {"results": results}


def bulk_submit_document_review(data: BulkReviewInput, request: Request):
    user = require_workspace_user(request, {"accountant"})
    return _bulk_review(user, data, _submit_document_review, ReviewInput, "submitted")


def bulk_decide_document_review(data: BulkDecisionInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    return _bulk_review(user, data, _decide_document_review, ReviewDecisionInput, data.decision)


def get_suggested_fixes(document_id: str, request: Request):
    from .suggested_fixes import suggested_fixes

    user = require_workspace_user(request, {"accountant", "local_admin"})
    document_id = _uuid_or_422(document_id, "document id")
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return suggested_fixes(db, user, document_id)


def list_document_comments(document_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT c.*,u.name AS author_name FROM document_comments c JOIN users u ON u.id=c.author_id WHERE c.document_id=%s AND c.tenant_id=%s ORDER BY c.created_at", (document_id, user["tenant_id"])).fetchall()
    return [{"id": str(r["id"]), "comment": r["comment"], "author": r["author_name"], "pageNumber": r["page_number"], "fieldKey": r["field_key"], "resolved": bool(r["resolved_at"]), "createdAt": str(r["created_at"])} for r in rows]

def add_document_comment(document_id: str, data: CommentInput, request: Request):
    user = require_workspace_user(request, {"accountant", "local_admin"})
    with connect() as db:
        row = db.execute("INSERT INTO document_comments(document_id,tenant_id,author_id,comment,page_number,field_key) SELECT id,tenant_id,%s,%s,%s,%s FROM documents WHERE id=%s AND tenant_id=%s RETURNING *", (user["id"], data.comment, data.pageNumber, data.fieldKey, document_id, user["tenant_id"])).fetchone()
    if not row: raise HTTPException(404, "Document not found.")
    return {"id": str(row["id"]), "comment": row["comment"], "createdAt": str(row["created_at"])}

def list_document_reconciliations(document_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("""SELECT r.*, s.document_code AS source_code, d.document_code AS related_code
            FROM document_reconciliations r
            JOIN documents s ON s.id=r.source_document_id
            JOIN documents d ON d.id=r.related_document_id
            WHERE r.tenant_id=%s AND (r.source_document_id=%s OR r.related_document_id=%s)
            ORDER BY r.created_at DESC""", (user["tenant_id"], document_id, document_id)).fetchall()
    return [{"id": str(r["id"]), "sourceDocumentId": str(r["source_document_id"]), "sourceCode": r["source_code"], "relatedDocumentId": str(r["related_document_id"]), "relatedCode": r["related_code"], "relationType": r["relation_type"], "amount": float(r["amount"]) if r["amount"] is not None else None, "note": r["note"], "createdAt": str(r["created_at"])} for r in rows]

def reconcile_document(document_id: str, data: ReconciliationInput, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        source = db.execute("SELECT id,kind FROM documents WHERE id=%s AND tenant_id=%s", (document_id, user["tenant_id"])).fetchone()
        related = db.execute("SELECT id,kind FROM documents WHERE id=%s AND tenant_id=%s", (data.relatedDocumentId, user["tenant_id"])).fetchone()
        if not source or not related:
            raise HTTPException(404, "Both documents must belong to this workspace.")
        if data.relationType == "credit_for" and related["kind"] != "credit_note":
            raise HTTPException(422, "credit_for must point to a credit note.")
        if data.relationType == "debit_for" and related["kind"] != "debit_note":
            raise HTTPException(422, "debit_for must point to a debit note.")
        row = db.execute("""INSERT INTO document_reconciliations(tenant_id,source_document_id,related_document_id,relation_type,amount,note,created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""", (user["tenant_id"], document_id, data.relatedDocumentId, data.relationType, data.amount, data.note, user["id"])).fetchone()
    return {"id": str(row["id"]), "sourceDocumentId": document_id, "relatedDocumentId": data.relatedDocumentId, "relationType": row["relation_type"], "amount": row["amount"], "note": row["note"]}

def tag_document(document_id: str, tag_id: str, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        row = db.execute("""INSERT INTO document_tag_links(document_id,tag_id,created_by)
            SELECT d.id,t.id,%s FROM documents d JOIN document_tags t ON t.tenant_id=d.tenant_id
            WHERE d.id=%s AND d.tenant_id=%s AND t.id=%s RETURNING document_id,tag_id""", (user["id"], document_id, user["tenant_id"], tag_id)).fetchone()
    if not row: raise HTTPException(404, "Document or tag not found.")
    return {"documentId": str(row["document_id"]), "tagId": str(row["tag_id"])}

def document_status_history(document_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM document_status_history WHERE document_id=%s AND tenant_id=%s ORDER BY created_at", (document_id, user["tenant_id"])).fetchall()
    return [{"id": str(r["id"]), "oldStatus": r["old_status"], "newStatus": r["new_status"], "reason": r["reason"], "createdAt": str(r["created_at"])} for r in rows]

KEEP = object()  # "not supplied": an existing workload row keeps its priority / due date


def _assign_documents(db, user, document_ids, assignee_id, *, priority=KEEP, due_at=KEEP, bulk=False):
    """Give documents to one team member, or take them back when assignee_id is None.

    documents.assigned_to is what every accountant visibility rule reads (Documents list,
    Today, review, corrections), so it moves together with the workload row in the caller's
    transaction. The previous assignee loses access unless they own the document. One audit
    row per document; the new assignee, and a replaced one, get a notification.
    Validates the assignee and every document before the first write.
    priority / due_at left as KEEP keep a reassigned document's scheduling (a new row gets
    'normal' and no due date); due_at=None clears the due date.
    """
    keep_priority, keep_due = priority is KEEP, due_at is KEEP
    priority = "normal" if keep_priority else priority
    due_at = None if keep_due else due_at
    tenant_id = user["tenant_id"]
    if assignee_id is not None:
        target = db.execute("SELECT id FROM users WHERE id=%s AND tenant_id=%s AND status='active'",
                            (assignee_id, tenant_id)).fetchone()
        if not target:
            raise HTTPException(422, "Invalid team member.")
        assignee_id = str(target["id"])  # canonical form, so "same person" compares correctly
    documents = []
    for document_id in document_ids:
        document = db.execute("SELECT id,document_code,assigned_to FROM documents WHERE id=%s AND tenant_id=%s FOR UPDATE",
                              (document_id, tenant_id)).fetchone()
        if not document:
            raise HTTPException(404, "Document not found.")
        documents.append(document)
    results = []
    for document in documents:
        document_id = str(document["id"])
        previous = str(document["assigned_to"]) if document["assigned_to"] else None
        if assignee_id is None:
            db.execute("DELETE FROM workload_assignments WHERE document_id=%s AND tenant_id=%s", (document_id, tenant_id))
            workload = None
        else:
            workload = db.execute("""INSERT INTO workload_assignments(tenant_id,document_id,assigned_to,assigned_by,priority,due_at)
                VALUES (%s,%s,%s,%s,%s,%s)
                ON CONFLICT (document_id) DO UPDATE SET assigned_to=EXCLUDED.assigned_to,assigned_by=EXCLUDED.assigned_by,
                    priority=CASE WHEN %s THEN workload_assignments.priority ELSE EXCLUDED.priority END,
                    due_at=CASE WHEN %s THEN workload_assignments.due_at ELSE EXCLUDED.due_at END,
                    completed_at=NULL RETURNING *""",
                (tenant_id, document_id, assignee_id, user["id"], priority, due_at, keep_priority, keep_due)).fetchone()
        db.execute("UPDATE documents SET assigned_to=%s WHERE id=%s AND tenant_id=%s", (assignee_id, document_id, tenant_id))
        _document_action(db, user, document_id, "document.assigned" if assignee_id else "document.unassigned",
                         {"from": previous, "to": assignee_id, "priority": workload["priority"] if workload else None,
                          "bulk": bulk})
        code = document["document_code"] or "A document"
        if assignee_id and assignee_id != previous:
            db.execute("INSERT INTO notifications(tenant_id,user_id,type,title,message,resource) VALUES (%s,%s,%s,%s,%s,%s)",
                       (tenant_id, assignee_id, "document_assigned", "Document assigned to you",
                        f"{code} is now in your documents.", document_id))
        if previous and previous != assignee_id:
            db.execute("INSERT INTO notifications(tenant_id,user_id,type,title,message,resource) VALUES (%s,%s,%s,%s,%s,%s)",
                       (tenant_id, previous, "document_assigned", "Document reassigned",
                        f"{code} is no longer assigned to you.", document_id))
        results.append({"documentId": document_id, "previousAssignee": previous, "workload": workload})
    return results


def assign_workload(document_id: str, data: WorkloadInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        # Only fields the request sent change an existing assignment's scheduling.
        sent = data.model_fields_set
        result = _assign_documents(db, user, [document_id], data.userId,
                                   priority=data.priority if "priority" in sent else KEEP,
                                   due_at=data.dueAt if "dueAt" in sent else KEEP)[0]
    row = result["workload"]
    return {"id": str(row["id"]), "documentId": str(row["document_id"]), "assignedTo": str(row["assigned_to"]),
            "previousAssignedTo": result["previousAssignee"], "priority": row["priority"], "dueAt": str(row["due_at"] or "")}


def unassign_workload(document_id: str, request: Request):
    """Take a document back from its assignee; its owner keeps it."""
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        result = _assign_documents(db, user, [document_id], None)[0]
    return {"documentId": result["documentId"], "assignedTo": None, "previousAssignedTo": result["previousAssignee"]}

def list_supplier_matches(document_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM supplier_matches WHERE document_id=%s AND tenant_id=%s ORDER BY confidence DESC NULLS LAST", (document_id, user["tenant_id"])).fetchall()
    return [{"id": str(r["id"]), "candidateName": r["candidate_name"], "vendorId": str(r["vendor_id"]) if r["vendor_id"] else None, "confidence": float(r["confidence"]) if r["confidence"] is not None else None, "decision": r["decision"]} for r in rows]

def list_customer_matches(document_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM customer_matches WHERE document_id=%s AND tenant_id=%s ORDER BY confidence DESC NULLS LAST", (document_id, user["tenant_id"])).fetchall()
    return [{"id": str(r["id"]), "candidateName": r["candidate_name"], "customerId": str(r["customer_id"]) if r["customer_id"] else None, "confidence": float(r["confidence"]) if r["confidence"] is not None else None, "decision": r["decision"]} for r in rows]

def create_document_version(document_id: str, data: VersionInput, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        source = db.execute("SELECT storage_path,file_hash_sha256,file_size_bytes FROM documents WHERE id=%s AND tenant_id=%s", (document_id, user["tenant_id"])).fetchone()
        if not source: raise HTTPException(404, "Document not found.")
        supplied = Path(data.storagePath).resolve()
        if local_storage_root() not in supplied.parents or not supplied.is_file():
            raise HTTPException(422, "The version file must be an existing private stored file.")
        actual_hash = hashlib.sha256(supplied.read_bytes()).hexdigest()
        if actual_hash.lower() != data.fileHashSha256.lower() or supplied.stat().st_size != data.fileSizeBytes:
            raise HTTPException(422, "Version metadata does not match the stored file.")
        row = db.execute("""INSERT INTO document_versions(document_id,tenant_id,version_number,storage_path,file_hash_sha256,file_size_bytes,created_by)
            SELECT id,tenant_id,COALESCE((SELECT max(version_number)+1 FROM document_versions WHERE document_id=%s),1),%s,%s,%s,%s
            FROM documents WHERE id=%s AND tenant_id=%s RETURNING *""", (document_id, data.storagePath, data.fileHashSha256, data.fileSizeBytes, user["id"], document_id, user["tenant_id"])).fetchone()
    if not row: raise HTTPException(404, "Document not found.")
    return {"id": str(row["id"]), "documentId": document_id, "versionNumber": row["version_number"], "storagePath": row["storage_path"], "createdAt": str(row["created_at"])}

def list_document_versions(document_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM document_versions WHERE document_id=%s AND tenant_id=%s ORDER BY version_number DESC", (document_id, user["tenant_id"])).fetchall()
    return [{"id": str(r["id"]), "versionNumber": r["version_number"], "storagePath": r["storage_path"], "fileHashSha256": r["file_hash_sha256"], "createdAt": str(r["created_at"])} for r in rows]

def download_document_version(document_id: str, version_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        row = db.execute("SELECT storage_path FROM document_versions WHERE id=%s AND document_id=%s AND tenant_id=%s", (version_id, document_id, user["tenant_id"])).fetchone()
    if not row:
        raise HTTPException(404, "Document version not found.")
    temporary = None
    if str(row["storage_path"]).startswith("s3://"):
        from database.object_storage.object_store import download
        temporary = download(str(row["storage_path"]))
        path = temporary
    else:
        path = Path(row["storage_path"]).resolve()
        if local_storage_root() not in path.parents or not path.is_file():
            raise HTTPException(404, "Version file is unavailable.")
    if not path.is_file():
        raise HTTPException(404, "Version file is unavailable.")
    cleanup = BackgroundTask(temporary.unlink, missing_ok=True) if temporary else None
    return FileResponse(path, filename=path.name, background=cleanup)

def document_kind_workflow(document_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        doc = db.execute("SELECT id,kind,document_code,status,updated_at FROM documents WHERE id=%s AND tenant_id=%s", (document_id, user["tenant_id"])).fetchone()
        if not doc: raise HTTPException(404, "Document not found.")
        fields = db.execute("""SELECT field_key,current_value,normalized_value FROM field_predictions
            WHERE document_id=%s ORDER BY created_at DESC""", (document_id,)).fetchall()
        values = {}
        for row in fields:
            values.setdefault(row["field_key"], row["current_value"] or row["normalized_value"])
        duplicates = db.execute("""SELECT d.id,d.document_code,d.original_filename,d.kind FROM documents d
            JOIN field_predictions f ON f.document_id=d.id
            WHERE d.tenant_id=%s AND d.id<>%s AND f.field_key='invoice' AND f.current_value=%s
            LIMIT 10""", (user["tenant_id"], document_id, values.get("invoice"))).fetchall() if values.get("invoice") else []
        links = db.execute("""SELECT r.id,r.relation_type,r.amount,d.document_code,d.kind
            FROM document_reconciliations r JOIN documents d ON d.id=r.related_document_id
            WHERE r.tenant_id=%s AND r.source_document_id=%s""", (user["tenant_id"], document_id)).fetchall()
    due = values.get("due") or values.get("due_date")
    return {**read_kind(doc), "fields": values, "overdue": bool(due and str(due) < datetime.now(timezone.utc).date().isoformat()), "duplicates": [{"id": str(r["id"]), "code": r["document_code"], "name": r["original_filename"], "kind": stored_kind_or_auto(r)} for r in duplicates], "relatedNotes": [{"id": str(r["id"]), "relationType": r["relation_type"], "amount": r["amount"], "code": r["document_code"], "kind": stored_kind_or_auto(r)} for r in links]}

def bulk_document_action(data: BulkActionInput, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    if data.action == "assign" and user["role"] != "local_admin":
        # Same rule as the single-document assignment: only a local admin hands out work.
        raise HTTPException(403, "Only a local admin can assign documents.")
    ids = list(dict.fromkeys(data.documentIds))
    with connect() as db:
        count = db.execute("SELECT count(*) AS n FROM documents WHERE tenant_id=%s AND id=ANY(%s::uuid[])", (user["tenant_id"], ids)).fetchone()["n"]
        if count != len(ids): raise HTTPException(404, "One or more documents are outside this workspace.")
        if data.action == "assign":
            if not data.userId: raise HTTPException(422, "userId is required.")
            _assign_documents(db, user, ids, data.userId, bulk=True)
        elif data.action == "tag":
            if not data.tagId: raise HTTPException(422, "tagId is required.")
            for document_id in ids:
                db.execute("INSERT INTO document_tag_links(document_id,tag_id,created_by) SELECT %s,id,%s FROM document_tags WHERE id=%s AND tenant_id=%s ON CONFLICT DO NOTHING", (document_id, user["id"], data.tagId, user["tenant_id"]))
    return {"updated": len(ids), "action": data.action}
"""Documents API route registrations."""

def register(router, handlers):
    from services.routes.idempotency import idempotent  # Idempotency-Key retries (review writes)
    router.add_api_route('/api/documents', list_documents, methods=['GET'])
    router.add_api_route('/api/documents/excluded', list_excluded_documents, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}', get_document_detail, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/file', get_document_file, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/status', update_document_status, methods=['PATCH'])
    router.add_api_route('/api/documents/{document_id}/retry', retry_document_processing, methods=['POST'])
    router.add_api_route('/api/documents/{document_id}', delete_document, methods=['DELETE'])
    router.add_api_route('/api/documents/{document_id}/exclude', idempotent(exclude_document), methods=['POST'])
    router.add_api_route('/api/documents/{document_id}/restore', restore_document, methods=['POST'])
    router.add_api_route('/api/records', list_records, methods=['GET'])
    router.add_api_route('/api/records/metadata', record_metadata, methods=['GET'])
    router.add_api_route('/api/records/{record_id}', get_record, methods=['GET'])
    router.add_api_route('/api/records/{record_id}/amendments', get_record_amendments, methods=['GET'])
    router.add_api_route('/api/records/{record_id}/support-view', support_view, methods=['POST'])
    router.add_api_route('/api/documents', upload_document, methods=['POST'], status_code=201)
    router.add_api_route('/api/records/from-document/{document_id}', idempotent(standardise_document), methods=['POST'], status_code=201)
    router.add_api_route('/api/documents/{document_id}/extraction', get_document_extraction, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/reviews', get_document_reviews, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/validation', get_document_validation, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/processing-history', get_processing_history, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/ai-assist', get_ai_assist, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/ai-assist', request_ai_assist, methods=['POST'])
    router.add_api_route('/api/documents/{document_id}/ai-assist/decision', decide_ai_assist, methods=['POST'])
    router.add_api_route('/api/documents/{document_id}/extraction/{field_key}', correct_extracted_field, methods=['PATCH'])
    router.add_api_route('/api/documents/{document_id}/line-items/{line_item_id}/{field_key}', correct_line_item, methods=['PATCH'])
    router.add_api_route('/api/documents/{document_id}/line-items', add_line_item, methods=['POST'], status_code=201)
    router.add_api_route('/api/records/{record_id}/amendments', request_record_amendment, methods=['POST'], status_code=201)
    router.add_api_route('/api/documents/{document_id}/revalidate', revalidate_document, methods=['POST'])
    router.add_api_route('/api/documents/{document_id}/kind', choose_document_kind, methods=['PATCH'])
    router.add_api_route('/api/documents/{document_id}/validation-review', accept_validation_review, methods=['POST'])
    router.add_api_route('/api/documents/{document_id}/draft', save_document_draft, methods=['POST'])
    router.add_api_route('/api/documents/review/bulk-submit', idempotent(bulk_submit_document_review), methods=['POST'])
    router.add_api_route('/api/documents/review/bulk-decision', idempotent(bulk_decide_document_review), methods=['POST'])
    router.add_api_route('/api/documents/{document_id}/suggested-fixes', get_suggested_fixes, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/review', idempotent(submit_document_review), methods=['POST'])
    router.add_api_route('/api/documents/{document_id}/review/decision', idempotent(decide_document_review), methods=['POST'])
    router.add_api_route('/api/documents/{document_id}/comments', list_document_comments, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/comments', add_document_comment, methods=['POST'], status_code=201)
    router.add_api_route('/api/documents/{document_id}/reconciliations', list_document_reconciliations, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/reconciliations', reconcile_document, methods=['POST'], status_code=201)
    router.add_api_route('/api/documents/{document_id}/tags/{tag_id}', tag_document, methods=['POST'], status_code=201)
    router.add_api_route('/api/documents/{document_id}/status-history', document_status_history, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/workload', assign_workload, methods=['POST'], status_code=201)
    router.add_api_route('/api/documents/{document_id}/workload', unassign_workload, methods=['DELETE'])
    router.add_api_route('/api/documents/{document_id}/supplier-matches', list_supplier_matches, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/customer-matches', list_customer_matches, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/versions', create_document_version, methods=['POST'], status_code=201)
    router.add_api_route('/api/documents/{document_id}/versions', list_document_versions, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/versions/{version_id}/file', download_document_version, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/kind-workflow', document_kind_workflow, methods=['GET'])
    router.add_api_route('/api/documents/bulk-action', bulk_document_action, methods=['POST'])
