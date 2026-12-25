"""The bank account of each approved bill (FIXES-18E, docs/specs/FIXES-18E.md).

An approval stores one row (``payee_accounts``): the account's one-way key and last four digits, and how it was read.
Fraud Shield compares a new bill with these rows, so the comparison no longer needs the OCR files of earlier bills, which
a restart of the hosted server may lose. The full number is never stored.

Which row counts: the newest of a document, and only while the document is approved and not set aside. A bill whose
posting was reversed keeps its row, but it never makes a later bill "same" and never excuses a different account.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from validation.matching.vendor_matching import normalize_vendor_name

FIELD, OCR, PERSON, NONE = "field", "ocr", "person", "none"  # how the account was read
SAME, CHANGED, NOT_KNOWN = "same", "changed", "not_known"    # what a comparison answers
LAST = 4

LOCK = "payee_check:"  # + the company: held by an approval from its check until it commits


@dataclass(frozen=True)
class Reading:
    """The account printed on one document. ``digits`` is the full number: compared here, never stored or logged."""
    supplier: str  # supplier_key
    digits: str | None = None
    source: str = NONE
    other_name: bool = False  # the page gives the account in a name that is not the supplier's


@dataclass(frozen=True)
class OnFile:
    """The account of one approved bill. ``stored``: at its approval or by the fill-in, not only readable today.
    ``reversed``: its posting was reversed. Only a stored one that stands can make a later bill's account "same"."""
    document_id: str
    key: str
    last4: str
    when: date
    stored: bool = True
    reversed: bool = False


def supplier_key(name: str | None) -> str:
    return normalize_vendor_name(name or "")


def account_key(tenant_id, party_key: str, digits: str, *, other_name: bool = False) -> str:
    """The one-way key. An account in another name has a key of its own, so a stored one is known again but never
    makes a later bill "same" (docs/specs/FIXES-18E2.md)."""
    kind = "payee-other-name" if other_name else "payee"
    return hashlib.sha256(f"{kind}:v1:{tenant_id}:{party_key}:{digits}".encode()).hexdigest()


def store(db, user: Mapping | None, document_id, content_revision: int, reading: Reading, *, tenant_id=None) -> None:
    """One row, in the caller's transaction. ``user`` approved the document; None for a fill-in, with ``tenant_id``."""
    tenant_id = user["tenant_id"] if user else tenant_id
    digits = reading.digits if reading.source != NONE and len(reading.digits or "") >= LAST else None
    db.execute("""INSERT INTO payee_accounts(tenant_id,document_id,content_revision,supplier_key,account_key,
            account_last4,source,recorded_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
               (tenant_id, str(document_id), content_revision, reading.supplier,
                account_key(tenant_id, reading.supplier, digits, other_name=reading.other_name) if digits else None,
                digits[-LAST:] if digits else None, reading.source if digits else NONE, user["id"] if user else None))


def reversed_bills(db, tenant_id) -> frozenset[str]:
    """The company's documents that were posted and whose every posting was reversed."""
    return frozenset(str(row["source_id"]) for row in db.execute("""
        SELECT j.source_id FROM journal_headers j
        LEFT JOIN journal_headers b ON b.tenant_id=j.tenant_id AND b.reversed_journal_id=j.id
        WHERE j.tenant_id=%s AND j.source_type='document' AND j.source_id IS NOT NULL
        GROUP BY j.source_id HAVING bool_and(b.id IS NOT NULL)""", (tenant_id,)).fetchall())


def load(db, tenant_id, reversed_ids: frozenset[str] = frozenset()) -> dict[str, list[OnFile]]:
    """The accounts on file for one company, by supplier key. ``reversed_ids``: its ``reversed_bills``."""
    found: dict[str, list[OnFile]] = {}
    for row in db.execute("""
            SELECT a.document_id, a.supplier_key, a.account_key, a.account_last4,
                COALESCE(r.invoice_date, d.uploaded_at::date) AS on_date
            FROM (SELECT DISTINCT ON (document_id) * FROM payee_accounts WHERE tenant_id=%(tenant)s
                ORDER BY document_id, seq DESC) a
            JOIN documents d ON d.id=a.document_id AND d.tenant_id=a.tenant_id AND d.excluded_at IS NULL
                AND d.category='accounts_payable'
            LEFT JOIN LATERAL (SELECT s.id, s.invoice_date FROM standardised_records s WHERE s.document_id=d.id
                AND s.tenant_id=d.tenant_id AND s.is_current LIMIT 1) r ON TRUE
            WHERE a.account_key IS NOT NULL AND (d.status IN ('validated','standardised','completed')
                OR r.id IS NOT NULL)""", {"tenant": tenant_id}).fetchall():
        found.setdefault(row["supplier_key"], []).append(OnFile(
            str(row["document_id"]), row["account_key"], row["account_last4"], row["on_date"],
            reversed=str(row["document_id"]) in reversed_ids))
    return found
