"""The e-Invoice style (DATA-03): the printable copy of a validated e-Invoice, as a supplier e-mails it.

LHDN's guideline says the visual representation of a validated e-Invoice carries its unique identifier number,
the date and time of validation and a QR code `[132][133]`. This page prints those three, taken from the label
(``myinvois_uuid``, ``myinvois_validation_datetime``, ``myinvois_qr_payload``), plus the e-Invoice type and
version, the supplier's and buyer's numbers, a classification code and tax type per line, and the SST details
of the Service Tax Regulations `[134]`.

What it deliberately does not carry: the LHDN or MyInvois logo, and any real validation link. The QR code points
at ``https://e-invoice.example/sample/<identifier>``; ``.example`` is reserved and resolves nowhere. Every page
says SAMPLE.
"""
from __future__ import annotations

from decimal import Decimal

from ai.synthetic.world.styles import layout
from ai.synthetic.world.styles.common import (
    A4,
    EINVOICE_HOST,
    GREY,
    INK,
    RULE,
    LabelView,
    Rendered,
    Sheet,
    finished,
    stable,
    tax_kind,
    words,
)

NAME = 'einvoice'
FINISHES = ('clean', 'scan', 'photo')
WEIGHTS = (0.6, 0.25, 0.15)
# e-Invoice tax type codes as the MyInvois code list names them; illustrative on a SAMPLE page.
TAX_TYPES = {'sales': '01 Sales Tax', 'service': '02 Service Tax', 'none': '06 Not Applicable'}


def render(label, *, seed: int = 0, finish: str | None = None) -> Rendered:
    view = LabelView(label)
    if view.document_type != 'invoice':
        raise ValueError(f'{view.item_id}: the e-Invoice style draws invoices, not {view.document_type}')
    view.require('invoice_number', 'invoice_date', 'supplier_name', 'supplier_tin', 'customer_name', 'total',
                 'myinvois_uuid', 'myinvois_validation_datetime', 'myinvois_qr_payload')
    payload = str(view.value('myinvois_qr_payload'))
    if not payload.startswith(EINVOICE_HOST):
        raise ValueError(f'{view.item_id}: the QR code must point at the reserved test address {EINVOICE_HOST}')
    rng = stable(NAME, seed, view.item_id)
    drawn = rng.choices(FINISHES, WEIGHTS)[0]  # drawn always, so an explicit finish does not shift the page
    finish = finish or drawn
    languages = ('en', 'ms') if rng.random() < 0.5 else ('en',)
    house = layout.house_for(view.shown('supplier_name'))
    sheet = Sheet(*A4)
    y = layout.letterhead(sheet, view, house, 'e-INVOICE', languages, subtitle='e-Invoice Type: 01 - Invoice   '
                                                                                  'Version: 1.1')
    meta = [(words('invoice_no', *languages[:1]), view.shown('invoice_number')),
            (words('date', *languages[:1]), view.shown('invoice_date'))]
    if view.has('payment_terms'):
        meta.append((words('terms', *languages[:1]), view.shown('payment_terms')))
    if view.has('due_date'):
        meta.append((words('due_date', *languages[:1]), view.shown('due_date')))
    meta.append(('Original e-Invoice Ref.', 'Not applicable'))
    y = layout.parties(sheet, y, view, languages, meta, heading='bill_to')
    y = _lines(sheet, y, view, house)
    y = layout.totals(sheet, y + 4, view, languages, house)
    y = max(y, 560.0)
    _validation(sheet, y, view)
    layout.payment(sheet, y, view, languages)
    layout.footer(sheet, languages, notes=(
        'This document is a visual representation of an e-Invoice. The QR code leads to a reserved test address.',))
    return finished(NAME, sheet, finish, seed)


def _lines(sheet: Sheet, y: float, view: LabelView, house: layout.House) -> float:
    """e-Invoice item lines: classification, description, quantity, unit price, tax type, rate and amount."""
    columns = (('No.', 44, 'left'), ('Class.', 62, 'left'), ('Description', 96, 'left'), ('Qty', 300, 'right'),
               ('Unit Price', 360, 'right'), ('Tax Type', 368, 'left'), ('Tax', 478, 'right'),
               ('Amount (RM)', 551, 'right'))
    band = 16
    if house.banded:
        sheet.box(layout.LEFT, y, layout.RIGHT - layout.LEFT, band, fill=layout.tint(house.accent, 0.82),
                  stroke=None)
    else:
        sheet.line(layout.LEFT, y, layout.RIGHT, y, 0.9, house.accent)
        sheet.line(layout.LEFT, y + band, layout.RIGHT, y + band, 0.9, house.accent)
    for label, x, align in columns:
        sheet.text(x, y + 4, label, 7.8, bold=True, align=align)
    y += band + 6
    for number, row in enumerate(view.rows, 1):
        rate = row.get('line_tax_rate')
        kind = tax_kind(Decimal(rate.normalized_value)) if rate else 'none'
        lines = layout.wrap(str(LabelView.row_value(row, 'description', '')), 190, 8.4)
        sheet.text(44, y, str(number), 8.4)
        sheet.text(62, y, '022', 8.4, ink=GREY)
        for offset, line in enumerate(lines):
            sheet.text(96, y + offset * 11, line, 8.4)
        sheet.text(300, y, row['quantity'].printed_text, 8.4, align='right')
        sheet.text(360, y, row['unit_price'].printed_text, 8.4, align='right')
        sheet.text(368, y, TAX_TYPES[kind], 7.6, ink=GREY)
        sheet.text(478, y, f'{rate.printed_text} {row["line_tax"].printed_text}' if rate else '0.00', 8.4,
                   align='right')
        sheet.text(551, y, row['line_total'].printed_text, 8.4, align='right')
        y += max(len(lines), 1) * 11 + 5
        sheet.line(layout.LEFT, y - 3, layout.RIGHT, y - 3, 0.3, (215, 215, 220))
    return y + 6


def _validation(sheet: Sheet, y: float, view: LabelView):
    """The QR code with the validation time beside it and the identifier on one line under both, as the printed
    copy of a validated e-Invoice shows them, on the right of the page."""
    x = 330.0
    sheet.box(x, y, layout.RIGHT - x, 138, fill=None, stroke=RULE, width=0.6)
    sheet.qr(x + 6, y + 6, 106, str(view.value('myinvois_qr_payload')))
    tx = x + 118
    sheet.text(tx, y + 10, 'Date and Time of Validation', 7.4, ink=GREY)
    sheet.text(tx, y + 20, view.shown('myinvois_validation_datetime'), 8.6, bold=True)
    sheet.text(tx, y + 40, 'Validated e-Invoice copy.', 7.2, ink=GREY)
    sheet.text(tx, y + 50, 'SAMPLE: the QR code leads', 7.2, bold=True, ink=(150, 40, 40))
    sheet.text(tx, y + 59, 'to a reserved test address,', 7.2, ink=(150, 40, 40))
    sheet.text(tx, y + 68, 'not to any tax authority.', 7.2, ink=(150, 40, 40))
    sheet.text(x + 6, y + 116, 'Unique Identifier No.', 7.4, ink=GREY)
    sheet.text(x + 6, y + 125, view.shown('myinvois_uuid'), 8.2, bold=True)
    sheet.text(x + 6, y + 142, 'Scan to view (test address only)', 6.8, ink=INK)
