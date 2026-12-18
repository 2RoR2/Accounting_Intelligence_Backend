from __future__ import annotations
from main import *
from main import _lock_upload_identity, _processing_error, _lock_workspace_document, _require_current_extraction, _authorised_document, _bank_row_values, _bank_transaction_dto, _uuid_or_422, _account_dto, _cost_centre_dto
from psycopg.errors import UniqueViolation


ProfileText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
# Plan M: the identity printed on every issued document and used to tell sales from purchases (M2).
PROFILE_KEYS = ("tin", "sstNumber", "address", "phone", "email", "bankName", "bankAccountName", "bankAccountNumber",
                "paymentTerms", "documentTerms")


class CompanyProfileInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    registrationNumber: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None
    tin: ProfileText | None = None
    sstNumber: ProfileText | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] | None = None
    phone: ProfileText | None = None
    email: ProfileText | None = None
    bankName: ProfileText | None = None
    bankAccountName: ProfileText | None = None
    bankAccountNumber: ProfileText | None = None
    paymentTerms: ProfileText | None = None
    documentTerms: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


def company_profile(request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        company = db.execute("""SELECT tenant_code,name,registration_number,admin_email,profile
            FROM tenants WHERE id=%s""", (user["tenant_id"],)).fetchone()
        if not company:
            raise HTTPException(404, "Company profile not found.")
        currencies = db.execute("""SELECT DISTINCT currency FROM (
            SELECT 'MYR' AS currency
            UNION ALL SELECT BTRIM(currency) FROM standardised_records WHERE tenant_id=%s AND is_current
            UNION ALL SELECT BTRIM(currency) FROM bank_transactions WHERE tenant_id=%s AND status<>'ignored'
            ) used WHERE currency ~ '^[A-Z]{3}$' ORDER BY currency""",
            (user["tenant_id"], user["tenant_id"])).fetchall()
    profile = company.get("profile") or {}
    return {"companyCode": company["tenant_code"], "name": company["name"],
            "registrationNumber": company["registration_number"], "adminEmail": company["admin_email"],
            "reportingCurrency": "MYR", "observedCurrencies": [row["currency"] for row in currencies],
            **{key: profile.get(key) for key in PROFILE_KEYS}}


def update_company_profile(data: CompanyProfileInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    changes = data.model_dump(exclude_unset=True)
    try:
        with connect() as db:
            company = db.execute("SELECT name,registration_number,profile FROM tenants WHERE id=%s FOR UPDATE",
                                 (user["tenant_id"],)).fetchone()
            if not company:
                raise HTTPException(404, "Company profile not found.")
            changed = []
            if changes.get("name") and company["name"] != data.name:
                db.execute("UPDATE tenants SET name=%s WHERE id=%s", (data.name, user["tenant_id"]))
                changed.append("name")
            if "registrationNumber" in changes and data.registrationNumber and data.registrationNumber != company["registration_number"]:
                db.execute("UPDATE tenants SET registration_number=%s WHERE id=%s", (data.registrationNumber, user["tenant_id"]))
                changed.append("registrationNumber")
            profile = dict(company["profile"] or {})
            for key in PROFILE_KEYS:
                if key in changes and profile.get(key) != (changes[key] or None):
                    profile[key] = changes[key] or None
                    changed.append(key)
            if any(key in PROFILE_KEYS for key in changed):
                from psycopg.types.json import Jsonb
                db.execute("UPDATE tenants SET profile=%s WHERE id=%s", (Jsonb(profile), user["tenant_id"]))
            if changed:
                db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                    VALUES (%s,%s,%s,%s,'company.profile_updated',%s,%s)""",
                    (user["tenant_id"], user["id"], user["name"], user["role"], str(user["tenant_id"]),
                     "Company profile updated: " + ", ".join(changed)))
            name = data.name if changes.get("name") else company["name"]
    except UniqueViolation:
        raise HTTPException(409, "A company with that name or registration number already exists.") from None
    return {"name": name, **{key: profile.get(key) for key in PROFILE_KEYS}}

def workspace_navigation(request: Request):
    """Return the enabled navigation modules persisted for the signed-in role."""
    user = require_workspace_user(request, {"super_admin", "local_admin", "accountant"})
    with connect() as db:
        rows = db.execute("""
            SELECT module_key, section, label, route, icon_key, sort_order
            FROM workspace_modules
            WHERE role=%s AND enabled=TRUE
            ORDER BY sort_order, label
        """, (user["role"],)).fetchall()
    return [{
        "key": str(row["module_key"]),
        "section": row["section"],
        "label": row["label"],
        "route": row["route"],
        "icon": row["icon_key"],
        "order": row["sort_order"],
    } for row in rows]


def create_support_session(data: SupportSessionInput, request: Request):
    """Grant a short-lived, tenant-bound, read-only financial support session."""
    user = require_workspace_user(request, {"super_admin"})
    tenant_id = _uuid_or_422(data.tenantId, "tenant id")
    reason = data.reason.strip()
    if not reason:
        raise HTTPException(422, "A support reason is required.")
    with connect() as db:
        tenant = db.execute("SELECT id,tenant_code,name FROM tenants WHERE id=%s AND status='active'", (tenant_id,)).fetchone()
        if not tenant:
            raise HTTPException(404, "Active company not found.")
        row = db.execute("""INSERT INTO support_sessions
            (admin_id,tenant_id,reason,expires_at,permission)
            VALUES (%s,%s,%s,now()+make_interval(mins => %s),'READ_ONLY')
            RETURNING *""", (user["id"], tenant_id, reason, data.durationMinutes)).fetchone()
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,'SUPPORT_SESSION_GRANTED',%s,%s)""",
                   (tenant_id, user["id"], user["name"], user["role"], str(row["id"]),
                    json.dumps({"reason": reason, "permission": row["permission"],
                                "expiresAt": str(row["expires_at"])})))
    return {"id": str(row["id"]), "tenantId": str(row["tenant_id"]),
            "tenantCode": tenant["tenant_code"], "tenantName": tenant["name"],
            "reason": row["reason"], "permission": row["permission"],
            "grantedAt": str(row["granted_at"]), "expiresAt": str(row["expires_at"]),
            "status": row["status"]}


def revoke_support_session(session_id: str, request: Request):
    user = require_workspace_user(request, {"super_admin"})
    session_id = _uuid_or_422(session_id, "support session id")
    with connect() as db:
        row = db.execute("""UPDATE support_sessions SET status='revoked', revoked_at=now()
            WHERE id=%s AND admin_id=%s AND status='active' RETURNING *""", (session_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Active support session not found.")
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,'SUPPORT_SESSION_REVOKED',%s,%s)""",
                   (row["tenant_id"], user["id"], user["name"], user["role"], str(row["id"]),
                    json.dumps({"permission": row["permission"]})))
    return {"id": str(row["id"]), "status": "REVOKED"}

def list_audit(request: Request):
    user = require_workspace_user(request)
    scope = tenant_scope(user)
    with connect() as db:
        # Optional: entries for named resources only (a document's id, name or record id). Without
        # it the newest 500 tenant entries are returned, which hides an older document's history.
        resources = [value for value in request.query_params.getlist("resource") if value][:5]
        if user["role"] == "accountant":
            # The Audit trail page is a local admin's (25 Nov admin audit). An accountant reads only their own
            # actions and the history of documents they own or are assigned (and those documents' records), so
            # the document page and their activity panel keep working without seeing user management or others' work.
            rows = db.execute("""SELECT a.* FROM audit_logs a
                WHERE a.tenant_id=%(tenant)s AND (cardinality(%(resources)s::text[])=0 OR a.resource = ANY(%(resources)s::text[]))
                  AND (a.user_id=%(me)s OR a.resource IN (
                        SELECT d.id::text FROM documents d WHERE d.tenant_id=%(tenant)s AND (d.owner_id=%(me)s OR d.assigned_to=%(me)s)
                        UNION SELECT d.original_filename FROM documents d WHERE d.tenant_id=%(tenant)s AND (d.owner_id=%(me)s OR d.assigned_to=%(me)s)
                        UNION SELECT r.id::text FROM standardised_records r JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id
                              WHERE r.tenant_id=%(tenant)s AND (d.owner_id=%(me)s OR d.assigned_to=%(me)s)))
                ORDER BY a.created_at DESC LIMIT 500""",
                {"tenant": user["tenant_id"], "me": user["id"], "resources": resources}).fetchall()
        elif resources:
            rows = db.execute("SELECT * FROM audit_logs WHERE (%s::uuid IS NULL OR tenant_id=%s::uuid) AND resource = ANY(%s) ORDER BY created_at DESC LIMIT 500",
                              (scope, scope, resources)).fetchall()
        else:
            rows = db.execute("SELECT * FROM audit_logs WHERE (%s::uuid IS NULL OR tenant_id=%s::uuid) ORDER BY created_at DESC LIMIT 500", (scope, scope)).fetchall()
    return [{"id": str(r["id"]), "tenantId": str(r["tenant_id"]) if r["tenant_id"] else None, "user": r["user_name"], "role": r["role"].upper(), "action": r["action"], "resource": r["resource"], "details": r["details"], "timestamp": str(r["created_at"])} for r in rows]


def list_ai_audit(request: Request):
    """Return safe AI-call metadata only; never expose prompts or extracted text."""
    user = require_workspace_user(request, {"super_admin", "local_admin"})
    scope = tenant_scope(user)
    with connect() as db:
        rows = db.execute("""
            SELECT re.id, re.created_at, d.document_code,
                   re.raw_json->'provenance'->'ai' AS ai
            FROM raw_extractions re
            JOIN documents d ON d.id=re.document_id
            WHERE (%s::uuid IS NULL OR d.tenant_id=%s::uuid)
              AND re.raw_json ? 'provenance'
              AND re.raw_json->'provenance' ? 'ai'
            ORDER BY re.created_at DESC LIMIT 500
        """, (scope, scope)).fetchall()
    output = []
    for row in rows:
        ai = row["ai"] if isinstance(row["ai"], dict) else {}
        error = ai.get("error")
        security = ai.get("security") if isinstance(ai.get("security"), dict) else {}
        if error:
            outcome = str(error)
        elif ai.get("mode") == "off":
            outcome = "disabled"
        elif ai.get("output_schema_validated"):
            outcome = "completed"
        else:
            outcome = "review_required"
        output.append({
            "id": str(row["id"]),
            "timestamp": str(row["created_at"]),
            "documentCode": row["document_code"],
            "provider": ai.get("provider"),
            "model": ai.get("model"),
            "seconds": ai.get("seconds"),
            "promptTokens": ai.get("prompt_tokens"),
            "completionTokens": ai.get("completion_tokens"),
            "outcome": outcome,
            "imageSent": bool(ai.get("image_sent")),
            "promptSha256": ai.get("prompt_sha256"),
            "maskedIdentifiers": ai.get("masked_identifiers") or {},
            "schemaValid": bool(ai.get("output_schema_validated")),
            "injectionDetected": bool(security.get("prompt_injection_detected")),
        })
    return output

def get_workspace_settings(request: Request):
    user = require_workspace_user(request)
    tenant_id = None if user["role"] == "super_admin" else user["tenant_id"]
    with connect() as db:
        row = db.execute("""SELECT timezone, notifications, session_timeout_minutes,
            default_document_view, email_assignment_notifications,
            processing_status_notifications, upload_max_size_mb, allow_camera_uploads
            FROM workspace_settings WHERE tenant_id IS NOT DISTINCT FROM %s""", (tenant_id,)).fetchone()
    row = row or {"timezone": "Asia/Kuala_Lumpur", "notifications": "enabled", "session_timeout_minutes": 480,
                  "default_document_view": "all", "email_assignment_notifications": True,
                  "processing_status_notifications": True, "upload_max_size_mb": 20,
                  "allow_camera_uploads": False}
    # Same names as SettingsInput (what PUT accepts and the settings form reads), so a saved value shows after reload.
    return {"timezone": row["timezone"], "notifications": row["notifications"],
            "sessionTimeoutMinutes": row["session_timeout_minutes"], "defaultDocumentView": row["default_document_view"],
            "emailAssignmentNotifications": row["email_assignment_notifications"],
            "processingStatusNotifications": row["processing_status_notifications"],
            "uploadMaxSizeMb": row["upload_max_size_mb"], "allowCameraUploads": row["allow_camera_uploads"]}

def save_workspace_settings(data: SettingsInput, request: Request):
    user = require_workspace_user(request, {"super_admin", "local_admin", "accountant"})
    tenant_id = None if user["role"] == "super_admin" else user["tenant_id"]
    with connect() as db:
        db.execute("""INSERT INTO workspace_settings(tenant_id, timezone, notifications,
            session_timeout_minutes, default_document_view, email_assignment_notifications,
            processing_status_notifications, upload_max_size_mb, allow_camera_uploads)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT ((COALESCE(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)))
            DO UPDATE SET timezone=EXCLUDED.timezone, notifications=EXCLUDED.notifications,
              session_timeout_minutes=EXCLUDED.session_timeout_minutes,
              default_document_view=EXCLUDED.default_document_view,
              email_assignment_notifications=EXCLUDED.email_assignment_notifications,
              processing_status_notifications=EXCLUDED.processing_status_notifications,
              upload_max_size_mb=EXCLUDED.upload_max_size_mb,
              allow_camera_uploads=EXCLUDED.allow_camera_uploads, updated_at=now()""",
            (tenant_id, data.timezone, data.notifications, data.sessionTimeoutMinutes,
             data.defaultDocumentView, data.emailAssignmentNotifications,
             data.processingStatusNotifications, data.uploadMaxSizeMb, data.allowCameraUploads))
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,'SETTINGS_UPDATED','workspace','Workspace preferences saved.')""",
            (tenant_id, user["id"], user["name"], user["role"]))
    return data.model_dump()

def health():
    """Liveness only. Render calls this every few seconds; a database query here kept the
    Neon compute awake around the clock (it never reached its 5-minute idle suspend).
    Start-up already checks the schema before the service is marked live."""
    return {"status": "ok"}

def list_suppliers(request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM vendors WHERE tenant_id=%s ORDER BY vendor_name", (user["tenant_id"],)).fetchall()
    return [{"id": str(r["id"]), "name": r["vendor_name"], "registrationNumber": r["registration_number"], "address": r["address"]} for r in rows]

def _create_contact_guard(db, user, table, column, name, action):
    """One entry per name for a tenant, ignoring case and punctuation. Who added it goes on the audit log."""
    from validation.matching.vendor_matching import normalize_vendor_name
    if not normalize_vendor_name(name):
        raise HTTPException(422, "A contact needs a name.")
    existing = db.execute(f"SELECT {column} AS name FROM {table} WHERE tenant_id=%s", (user["tenant_id"],)).fetchall()
    same = next((r["name"] for r in existing if normalize_vendor_name(r["name"]) == normalize_vendor_name(name)), None)
    if same:
        raise HTTPException(409, f'This contact already exists as "{same}".')
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
        VALUES (%s,%s,%s,%s,%s,%s,%s)""", (user["tenant_id"], user["id"], user.get("name", "Workspace user"), user["role"], action, table, name.strip()))


def create_supplier(data: NamedInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        _create_contact_guard(db, user, 'vendors', 'vendor_name', data.name, 'contact.supplier_created')
        row = db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,%s) RETURNING *", (user["tenant_id"], data.name.strip())).fetchone()
    return {"id": str(row["id"]), "name": row["vendor_name"]}

def list_supplier_memory(request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        rows = db.execute("""SELECT m.id,m.observed_name,m.vendor_id,v.vendor_name,m.approved_count,
                m.status,m.source_document_id,m.last_approved_at
            FROM ai_supplier_memory m JOIN vendors v ON v.id=m.vendor_id AND v.tenant_id=m.tenant_id
            WHERE m.tenant_id=%s ORDER BY m.last_approved_at DESC""", (user['tenant_id'],)).fetchall()
    return [{"id": str(r['id']), "observedName": r['observed_name'], "vendorId": str(r['vendor_id']),
             "vendorName": r['vendor_name'], "approvedCount": r['approved_count'], "status": r['status'],
             "sourceDocumentId": str(r['source_document_id']) if r['source_document_id'] else None,
             "lastApprovedAt": str(r['last_approved_at'])} for r in rows]

def revoke_supplier_memory(memory_id: str, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        row = db.execute("""UPDATE ai_supplier_memory SET status='revoked'
            WHERE id=%s AND tenant_id=%s RETURNING id""", (memory_id, user['tenant_id'])).fetchone()
        if not row:
            raise HTTPException(404, "Supplier memory rule not found.")
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,'ai.supplier_memory_revoked',%s,'Supplier memory rule revoked.')""",
            (user['tenant_id'], user['id'], user.get('name', 'Workspace user'), user['role'], str(memory_id)))
    return {"id": str(row['id']), "status": "revoked"}

def list_document_tags(request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM document_tags WHERE tenant_id=%s ORDER BY name", (user["tenant_id"],)).fetchall()
    return [{"id": str(r["id"]), "name": r["name"], "color": r["color"]} for r in rows]

def create_document_tag(data: NamedInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        row = db.execute("INSERT INTO document_tags(tenant_id,name,color) VALUES (%s,%s,%s) RETURNING *", (user["tenant_id"], data.name, data.color)).fetchone()
    return {"id": str(row["id"]), "name": row["name"], "color": row["color"]}

def delete_document_tag(tag_id: str, request: Request):
    user = require_workspace_user(request, {"local_admin", "accountant"})
    with connect() as db:
        row = db.execute("DELETE FROM document_tags WHERE id=%s AND tenant_id=%s RETURNING id", (tag_id, user["tenant_id"])).fetchone()
    if not row:
        raise HTTPException(404, "Document tag not found.")
    return {"deleted": True, "id": str(row["id"])}

def list_saved_filters(request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM saved_filters WHERE tenant_id=%s AND (created_by=%s OR is_shared) ORDER BY name", (user["tenant_id"], user["id"])).fetchall()
    return [{"id": str(r["id"]), "name": r["name"], "resource": r["resource"], "definition": r["definition"], "isShared": r["is_shared"]} for r in rows]

def create_saved_filter(data: FilterInput, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        row = db.execute("INSERT INTO saved_filters(tenant_id,created_by,name,resource,definition,is_shared) VALUES (%s,%s,%s,%s,%s,%s) RETURNING *", (user["tenant_id"], user["id"], data.name, data.resource, data.definition, data.isShared)).fetchone()
    return {"id": str(row["id"]), "name": row["name"], "resource": row["resource"], "definition": row["definition"], "isShared": row["is_shared"]}

def delete_saved_filter(filter_id: str, request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        row = db.execute("DELETE FROM saved_filters WHERE id=%s AND tenant_id=%s AND created_by=%s RETURNING id", (filter_id, user["tenant_id"], user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Saved filter not found.")
    return {"deleted": True, "id": str(row["id"])}

def decide_supplier_match(match_id: str, data: SupplierMatchInput, request: Request):
    user = require_workspace_user(request, {"accountant", "local_admin"})
    with connect() as db:
        row = db.execute("""UPDATE supplier_matches SET decision=%s, vendor_id=%s, decided_by=%s, decided_at=now()
            WHERE id=%s AND tenant_id=%s RETURNING *""", (data.decision, data.vendorId, user["id"], match_id, user["tenant_id"])).fetchone()
    if not row: raise HTTPException(404, "Supplier match not found.")
    return {"id": str(row["id"]), "decision": row["decision"], "vendorId": str(row["vendor_id"]) if row["vendor_id"] else None}

def decide_customer_match(match_id: str, data: CustomerMatchInput, request: Request):
    user = require_workspace_user(request, {"accountant", "local_admin"})
    with connect() as db:
        row = db.execute("""UPDATE customer_matches SET decision=%s, customer_id=%s, decided_by=%s, decided_at=now()
            WHERE id=%s AND tenant_id=%s RETURNING *""", (data.decision, data.customerId, user["id"], match_id, user["tenant_id"])).fetchone()
    if not row: raise HTTPException(404, "Customer match not found.")
    return {"id": str(row["id"]), "decision": row["decision"], "customerId": str(row["customer_id"]) if row["customer_id"] else None}

def decide_record_amendment(amendment_id: str, data: AmendmentDecisionInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        row = db.execute("""UPDATE record_amendments SET status=%s,approved_by=%s,approved_at=now()
            WHERE id=%s AND tenant_id=%s RETURNING *""", (data.decision, user["id"], amendment_id, user["tenant_id"])).fetchone()
    if not row: raise HTTPException(404, "Amendment request not found.")
    return {"id": str(row["id"]), "status": row["status"], "approvedBy": str(row["approved_by"])}

def create_customer(data: PartyInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        _create_contact_guard(db, user, 'customers', 'customer_name', data.name, 'contact.customer_created')
        row = db.execute("INSERT INTO customers(tenant_id,customer_name,registration_number,address) VALUES (%s,%s,%s,%s) RETURNING *", (user["tenant_id"], data.name, data.registrationNumber, data.address)).fetchone()
    return {"id": str(row["id"]), "name": row["customer_name"], "registrationNumber": row["registration_number"], "address": row["address"]}

def list_customers(request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM customers WHERE tenant_id=%s ORDER BY customer_name", (user["tenant_id"],)).fetchall()
    return [{"id": str(r["id"]), "name": r["customer_name"], "registrationNumber": r["registration_number"], "address": r["address"]} for r in rows]

def create_custom_field(data: CustomFieldInput, request: Request):
    user = require_workspace_user(request, {"local_admin"})
    with connect() as db:
        row = db.execute("INSERT INTO custom_fields(tenant_id,field_key,label,field_type,options,required) VALUES (%s,%s,%s,%s,%s,%s) RETURNING *", (user["tenant_id"], data.fieldKey, data.label, data.fieldType, data.options, data.required)).fetchone()
    return {"id": str(row["id"]), "fieldKey": row["field_key"], "label": row["label"], "fieldType": row["field_type"], "options": row["options"], "required": row["required"]}

def list_custom_fields(request: Request):
    user = require_workspace_user(request)
    with connect() as db:
        rows = db.execute("SELECT * FROM custom_fields WHERE tenant_id=%s ORDER BY label", (user["tenant_id"],)).fetchall()
    return [{"id": str(r["id"]), "fieldKey": r["field_key"], "label": r["label"], "fieldType": r["field_type"], "options": r["options"], "required": r["required"]} for r in rows]
"""Workspace API route registrations."""

def register(router, handlers):
    router.add_api_route('/api/workspace/navigation', workspace_navigation, methods=['GET'])
    router.add_api_route('/api/support-sessions', create_support_session, methods=['POST'], status_code=201)
    router.add_api_route('/api/support-sessions/{session_id}', revoke_support_session, methods=['DELETE'])
    router.add_api_route('/api/audit', list_audit, methods=['GET'])
    router.add_api_route('/api/ai-audit', list_ai_audit, methods=['GET'])
    router.add_api_route('/api/settings', get_workspace_settings, methods=['GET'])
    router.add_api_route('/api/settings', save_workspace_settings, methods=['PUT'])
    router.add_api_route('/api/settings/company-profile', company_profile, methods=['GET'])
    router.add_api_route('/api/settings/company-profile', update_company_profile, methods=['PATCH'])
    router.add_api_route('/api/health', health, methods=['GET'])
    router.add_api_route('/api/suppliers', list_suppliers, methods=['GET'])
    router.add_api_route('/api/suppliers', create_supplier, methods=['POST'], status_code=201)
    router.add_api_route('/api/supplier-memory', list_supplier_memory, methods=['GET'])
    router.add_api_route('/api/supplier-memory/{memory_id}', revoke_supplier_memory, methods=['DELETE'])
    router.add_api_route('/api/document-tags', list_document_tags, methods=['GET'])
    router.add_api_route('/api/document-tags', create_document_tag, methods=['POST'], status_code=201)
    router.add_api_route('/api/document-tags/{tag_id}', delete_document_tag, methods=['DELETE'])
    router.add_api_route('/api/saved-filters', list_saved_filters, methods=['GET'])
    router.add_api_route('/api/saved-filters', create_saved_filter, methods=['POST'], status_code=201)
    router.add_api_route('/api/saved-filters/{filter_id}', delete_saved_filter, methods=['DELETE'])
    router.add_api_route('/api/supplier-matches/{match_id}', decide_supplier_match, methods=['PATCH'])
    router.add_api_route('/api/customer-matches/{match_id}', decide_customer_match, methods=['PATCH'])
    router.add_api_route('/api/record-amendments/{amendment_id}/decision', decide_record_amendment, methods=['POST'])
    router.add_api_route('/api/customers', create_customer, methods=['POST'], status_code=201)
    router.add_api_route('/api/customers', list_customers, methods=['GET'])
    router.add_api_route('/api/custom-fields', create_custom_field, methods=['POST'], status_code=201)
    router.add_api_route('/api/custom-fields', list_custom_fields, methods=['GET'])
