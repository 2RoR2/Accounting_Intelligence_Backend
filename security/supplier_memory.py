"""Tenant-scoped supplier memory learned only from human-approved corrections (AG-18, docs/specs/AG-18.md)."""
from __future__ import annotations

from validation.matching.vendor_matching import normalize_vendor_name

PEOPLE = ("local_admin", "accountant")  # the roles that are a person approving; anything else teaches nothing


def lookup(db, tenant_id, observed_name):
    normalized = normalize_vendor_name(observed_name or "")
    if not normalized:
        return None
    return db.execute("""SELECT m.id,m.vendor_id,m.observed_name,m.approved_count,v.vendor_name
        FROM ai_supplier_memory m JOIN vendors v ON v.id=m.vendor_id AND v.tenant_id=m.tenant_id
        WHERE m.tenant_id=%s AND m.normalized_name=%s AND m.status='active' AND v.is_active
        LIMIT 1""", (tenant_id, normalized)).fetchone()


def _approved_by_people(db, tenant_id, document_id, approved_by):
    """True only when the person saving and the review approver behind the document are both people of this company.

    An identity that cannot be looked up is not known to be a person, so the answer is False."""
    approvers = [approved_by]
    review = db.execute("""SELECT reviewed_by FROM review_decisions
        WHERE document_id=%s AND tenant_id=%s AND decision='approved'
        ORDER BY reviewed_at DESC, id DESC LIMIT 1""", (document_id, tenant_id)).fetchone()
    if review:
        approvers.append(review["reviewed_by"])
    for user_id in approvers:
        user = db.execute("SELECT role FROM users WHERE id=%s AND tenant_id=%s", (user_id, tenant_id)).fetchone()
        if not user or user["role"] not in PEOPLE:
            return False
    return True


def learn_from_approval(db, *, tenant_id, observed_name, vendor_id, document_id, approved_by):
    """Persist a memory only when the caller has already verified the document and a person approved it."""
    normalized = normalize_vendor_name(observed_name or "")
    if not normalized or not vendor_id or not approved_by:
        return None
    vendor = db.execute("SELECT id FROM vendors WHERE id=%s AND tenant_id=%s AND is_active", (vendor_id, tenant_id)).fetchone()
    if not vendor or not _approved_by_people(db, tenant_id, document_id, approved_by):
        return None
    return db.execute("""INSERT INTO ai_supplier_memory
        (tenant_id,observed_name,normalized_name,vendor_id,source_document_id,last_approved_by)
        VALUES (%s,%s,%s,%s,%s,%s)
        ON CONFLICT (tenant_id,normalized_name) DO UPDATE SET
            observed_name=EXCLUDED.observed_name,
            vendor_id=EXCLUDED.vendor_id,
            approved_count=ai_supplier_memory.approved_count+1,
            status='active',
            source_document_id=EXCLUDED.source_document_id,
            last_approved_by=EXCLUDED.last_approved_by,
            last_approved_at=now()
        RETURNING *""", (tenant_id, observed_name.strip(), normalized, vendor_id, document_id, approved_by)).fetchone()
