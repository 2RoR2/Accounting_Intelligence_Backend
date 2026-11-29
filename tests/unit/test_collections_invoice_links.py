"""Audit 2026-11-29: the Collections drawer listed open invoices without links. Each item now says its document type,
so the page can open a typed invoice or debit note on its own page."""
from datetime import date
from decimal import Decimal

import main  # noqa: F401  (route modules import main first, as the app does)
from services.collections import positions


def _row(source='typed'):
    return {'itemId': 'd1', 'source': source, 'documentNumber': 'DN-2610-01', 'documentDate': date(2026, 10, 10),
            'dueDate': date(2026, 10, 17), 'outstanding': Decimal('176.00'), 'bucket': '31-60'}


def test_open_item_carries_its_document_type():
    event = {'type': 'debit-note', 'amount': Decimal('176.00')}
    item = positions._invoice(_row(), event, date(2026, 11, 29))
    assert item['documentType'] == 'debit-note' and item['id'] == 'd1' and item['daysOverdue'] == 43


def test_item_without_event_has_no_type():
    item = positions._invoice(_row('opening'), None, date(2026, 11, 29))
    assert item['documentType'] is None and item['total'] == Decimal('176.00')
