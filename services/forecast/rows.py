"""The ledger reads behind the forecast. Set-based, one company, inside the caller's read-only snapshot.

The open items are those of the ageing report (``services/routes/reporting/financial._ageing``) as of today, which is
what today's projection adds up; ``tests/integration/test_forecast_postgres.py`` compares the two. They are read here
because the ageing looks up typed copies of scanned documents one record at a time, and does not return who the party
is or when an item was settled.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from validation.matching.vendor_matching import normalize_vendor_name

IN, OUT = "in", "out"
REPORTS = {IN: "receivables", OUT: "payables"}
# The only typed document that is money for each direction. A credit note settles an item without cash.
CASH_DOCUMENT = {IN: "payment", OUT: "purchase-payment"}
CASH_DIRECTION = {IN: "money_in", OUT: "money_out"}


@dataclass(frozen=True)
class LedgerItem:
    id: str
    source: str  # typed | scanned | opening
    direction: str  # in: a customer owes it; out: we owe it
    party: str | None
    party_key: str | None
    number: str | None
    document_date: date
    due_on: date | None
    outstanding: Decimal
    last_cash_on: date | None  # the local day the last cash allocation still standing was recorded


def _items_sql() -> str:
    from services.routes.home.lanes import APPROVED_RECORD
    from services.routes.reporting.financial import (
        OPENING_JOURNAL,
        POSTED_JOURNALS,
        POSTED_LINES,
    )

    return f"""WITH control_account AS (
            SELECT COALESCE(
                (SELECT account_id FROM erp_posting_accounts WHERE tenant_id=%(tenant)s AND purpose=%(purpose)s),
                (SELECT id FROM ledger_accounts WHERE tenant_id=%(tenant)s AND code=%(code)s
                    AND account_type=%(account_type)s)
            ) AS id
        ), typed_paid AS (
            SELECT a.target_document_id AS id,SUM(a.amount) AS paid,
                MAX((a.created_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date)
                    FILTER (WHERE s.document_type=%(cash_document)s) AS last_cash_on
            FROM erp_document_allocations a
            JOIN erp_document_headers s ON s.id=a.source_document_id AND s.tenant_id=a.tenant_id
            WHERE a.tenant_id=%(tenant)s AND s.document_date<=%(today)s
                AND (a.reversed_at IS NULL OR (a.reversed_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date>%(today)s)
            GROUP BY a.target_document_id
        ), undone AS (
            SELECT DISTINCT x.reverses_allocation_id AS id FROM settlement_allocations x
            WHERE x.tenant_id=%(tenant)s AND x.reverses_allocation_id IS NOT NULL
                AND (COALESCE(x.reversed_at,x.created_at) AT TIME ZONE 'Asia/Kuala_Lumpur')::date<=%(today)s
        ), not_cash AS (
            SELECT DISTINCT e.settlement_id AS id FROM erp_document_headers e
            WHERE e.tenant_id=%(tenant)s AND e.settlement_id IS NOT NULL AND e.document_type<>%(cash_document)s
        ), scanned_paid AS (
            SELECT a.record_id AS id,SUM(a.amount) AS paid,
                MAX((a.created_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date)
                    FILTER (WHERE s.status='recorded' AND s.direction=%(cash_direction)s AND n.id IS NULL) AS last_cash_on
            FROM settlement_allocations a
            JOIN settlements s ON s.id=a.settlement_id AND s.tenant_id=a.tenant_id
            LEFT JOIN undone u ON u.id=a.id
            LEFT JOIN not_cash n ON n.id=s.id
            WHERE a.tenant_id=%(tenant)s AND a.status='active' AND s.settlement_date<=%(today)s AND u.id IS NULL
            GROUP BY a.record_id
        ), items AS (
            SELECT 'typed' AS source,h.id,COALESCE(h.vendor_id,h.customer_id) AS party_id,h.contact_name AS party,
                h.document_number AS number,h.document_date,h.due_date,
                h.total_amount-COALESCE(p.paid,0) AS outstanding,p.last_cash_on
            FROM erp_document_headers h LEFT JOIN typed_paid p ON p.id=h.id
            WHERE h.tenant_id=%(tenant)s AND h.document_type=ANY(%(types)s) AND h.currency='MYR' AND h.status='ready'
            UNION ALL
            SELECT 'scanned',r.id,CASE WHEN r.category='accounts_payable' THEN r.vendor_id END,
                CASE WHEN r.category='accounts_payable' THEN r.supplier_name ELSE r.buyer_name END,
                COALESCE(NULLIF(BTRIM(r.invoice_number),''),NULLIF(BTRIM(r.reference_number),''),d.document_code),
                COALESCE(r.invoice_date,(d.uploaded_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date),r.due_date,
                COALESCE(r.amount_due,r.total_amount)-COALESCE(p.paid,0),p.last_cash_on
            FROM standardised_records r
            JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id AND d.excluded_at IS NULL
            LEFT JOIN scanned_paid p ON p.id=r.id
            WHERE r.tenant_id=%(tenant)s AND {APPROVED_RECORD} AND r.category=%(category)s
                AND d.kind=ANY(%(kinds)s) AND r.currency='MYR'
            UNION ALL
            -- The opening import keeps its contact label in the journal line description. It has no due date.
            SELECT 'opening',l.id,NULL::uuid,
                COALESCE(NULLIF(BTRIM(substring(l.description FROM ', contact ([^,]+)')),''),
                    'Opening balance (not itemised)'),
                'Opening balance',j.journal_date,NULL,
                CASE WHEN %(purpose)s='receivable' THEN l.debit-l.credit ELSE l.credit-l.debit END,NULL::date
            {POSTED_LINES}
            WHERE {POSTED_JOURNALS} AND {OPENING_JOURNAL} AND j.reversed_journal_id IS NULL
                AND a.account_type=%(account_type)s
                AND (l.account_id=(SELECT id FROM control_account)
                    OR (l.source_field LIKE 'opening_item:%%' AND l.description LIKE %(item_description)s))
                AND NOT EXISTS (SELECT 1 FROM journal_headers undo
                    WHERE undo.tenant_id=j.tenant_id AND undo.reversed_journal_id=j.id
                        AND undo.status='posted' AND undo.journal_date<=%(today)s)
        )
        SELECT * FROM items WHERE document_date<=%(today)s
            AND (outstanding>0 OR (source<>'opening' AND due_date IS NOT NULL AND last_cash_on IS NOT NULL))
        ORDER BY COALESCE(due_date,document_date),document_date,number,source,id"""


# The same number rule as services/routes/erp/posting.typed_copy_of_scanned, for every record at once.
COPIES_SQL = r"""WITH scanned AS (
        SELECT r.id,r.category,r.vendor_id,r.supplier_name,r.buyer_name,
            lower(btrim(COALESCE(NULLIF(r.invoice_number,''),r.reference_number,''),E' \t\n\r\f\v')) AS number
        FROM standardised_records r JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id
        WHERE r.tenant_id=%(tenant)s AND r.is_current AND r.validation_status='passed' AND d.kind IN ('invoice','bill')
    )
    SELECT s.id,s.vendor_id,s.supplier_name AS party,h.vendor_id AS typed_vendor_id,h.contact_name
    FROM scanned s JOIN erp_document_headers h ON h.tenant_id=%(tenant)s AND h.document_type='bill'
        AND h.status='ready' AND lower(btrim(h.reference_no))=s.number
    WHERE s.category='accounts_payable' AND s.number<>''
    UNION ALL
    SELECT s.id,NULL::uuid,s.buyer_name,NULL::uuid,h.contact_name
    FROM scanned s JOIN erp_document_headers h ON h.tenant_id=%(tenant)s AND h.document_type='invoice'
        AND h.status='ready' AND lower(btrim(h.document_number))=s.number
    WHERE s.category='accounts_receivable' AND s.number<>''"""


def _typed_copies(db, tenant) -> set:
    """Scanned invoices and bills that a ready typed one already records, so one obligation is counted once."""
    copies = set()
    for row in db.execute(COPIES_SQL, {"tenant": tenant}).fetchall():
        name = normalize_vendor_name(row["party"] or "")
        if ((row["vendor_id"] and row["vendor_id"] == row["typed_vendor_id"])
                or (name and name == normalize_vendor_name(row["contact_name"] or ""))):
            copies.add(row["id"])
    return copies


def _with_party_keys(rows: list[dict]) -> list[str | None]:
    """One key per customer or supplier. A row with only a name (a scanned invoice) joins the contact of that name when
    exactly one contact in the books carries it."""
    ids_by_name: dict[str, set] = defaultdict(set)
    names = [normalize_vendor_name(row["party"] or "") for row in rows]
    for row, name in zip(rows, names):
        if row["party_id"] and name:
            ids_by_name[name].add(row["party_id"])
    keys: list[str | None] = []
    for row, name in zip(rows, names):
        party_id = row["party_id"]
        if not party_id and len(ids_by_name.get(name, ())) == 1:
            party_id = next(iter(ids_by_name[name]))
        keys.append(f"contact:{party_id}" if party_id else f"name:{name}" if name else None)
    return keys


def load_items(db, tenant, today: date) -> list[LedgerItem]:
    """Every open item, and every settled item with a due date and a cash allocation, in two reads and one for copies."""
    from services.routes.erp.posting import DEFAULT_CODES, PURPOSE_TYPES
    from services.routes.home.lanes import OPEN_ITEM_KINDS
    from services.routes.reporting.financial import AGEING_TYPES

    query = _items_sql()
    copies = _typed_copies(db, tenant)
    items = []
    for direction, report in REPORTS.items():
        types, category, purpose = AGEING_TYPES[report]
        rows = [row for row in db.execute(query, {
            "tenant": tenant, "today": today, "types": list(types), "category": category, "purpose": purpose,
            "code": DEFAULT_CODES[purpose], "account_type": PURPOSE_TYPES[purpose],
            "item_description": f"Opening {purpose} %", "kinds": list(OPEN_ITEM_KINDS[category]),
            "cash_document": CASH_DOCUMENT[direction], "cash_direction": CASH_DIRECTION[direction]}).fetchall()
            if row["source"] != "scanned" or row["id"] not in copies]
        for row, key in zip(rows, _with_party_keys(rows)):
            items.append(LedgerItem(f"{row['source']}:{row['id']}", row["source"], direction, row["party"],
                                    None if key is None else f"{direction}:{key}", row["number"], row["document_date"],
                                    row["due_date"], row["outstanding"], row["last_cash_on"]))
    return items


def open_items(items: Iterable[LedgerItem]) -> list[LedgerItem]:
    return [item for item in items if item.outstanding > 0]


def settled_history(items: Iterable[LedgerItem], direction: str) -> list[tuple[str | None, int]]:
    """``(party, days late)`` for each fully settled item: its last standing cash allocation less its due date."""
    return [(item.party_key, (item.last_cash_on - item.due_on).days) for item in items
            if item.direction == direction and item.outstanding <= 0
            and item.last_cash_on is not None and item.due_on is not None]


def supplier_keys(items: Iterable[LedgerItem]) -> dict[str, str]:
    """Normalised supplier name -> party key, where one supplier carries the name, so a regular bill joins its supplier."""
    found: dict[str, set[str]] = defaultdict(set)
    for item in items:
        name = normalize_vendor_name(item.party or "")
        if item.direction == OUT and name and item.party_key:
            found[name].add(item.party_key)
    return {name: next(iter(keys)) for name, keys in found.items() if len(keys) == 1}


def opening_balance(db, tenant, today: date) -> dict:
    """The bank and cash balance today, from the same accounts and balances as today's projection."""
    from services.routes.reporting import business_summary, financial

    balances = {row["account_id"]: row["debit"] - row["credit"]
                for row in financial._account_balances(db, tenant, today)}
    return business_summary._bank_balances(today, balances, business_summary._cash_accounts(db, tenant))


def supplier_bills(db, user) -> list:
    """Every supplier bill received, reviewed or not, as the close assistant reads them (bulk reads only)."""
    from services.close import missing
    from services.insights import fraud

    return missing._supplier_bills(db, user["tenant_id"], fraud.load_documents(db, user))
