"""The thermal style (DATA-03): an 80 mm till receipt from a shop, a petrol station or a hawker's cash register.

Printed in a monospace face (Share Tech Mono, open licence) on off-white thermal paper, with the shop's name,
address and SST number when it charges SST, the receipt number, the date and time, the items, the total
before tax, the tax rate and amount, the total, the cash tendered and the change. Receipts are rarely kept
flat: the finishes are a phone photo, a faded slip photographed later, a skewed slip, or the clean image.
"""
from __future__ import annotations

from decimal import Decimal

from ai.synthetic.world.styles.common import (
    SAMPLE,
    SAMPLE_NOTE,
    LabelView,
    Rendered,
    Sheet,
    finished,
    money,
    stable,
    tax_kind,
    width_of,
    word,
)
from ai.synthetic.world.styles.layout import tax_lines, wrap

NAME = 'thermal'
FINISHES = ('photo', 'faded', 'skewed', 'clean')
WEIGHTS = (0.4, 0.3, 0.2, 0.1)
WIDTH = 226.0  # 80 mm paper
MARGIN = 12.0
SIZE = 8.4
INK = (40, 38, 46)


def render(label, *, seed: int = 0, finish: str | None = None) -> Rendered:
    view = LabelView(label)
    if view.document_type != 'receipt':
        raise ValueError(f'{view.item_id}: the thermal style draws receipts, not {view.document_type}')
    view.require('merchant_name', 'receipt_number', 'transaction_date', 'total')
    rng = stable(NAME, seed, view.item_id)
    drawn = rng.choices(FINISHES, WEIGHTS)[0]  # drawn always, so an explicit finish does not shift the page
    finish = finish or drawn
    language = 'ms' if rng.random() < 0.4 else 'en'
    sheet = Sheet(WIDTH, 2000.0, paper=(250, 249, 244))
    right = WIDTH - MARGIN
    centre = WIDTH / 2
    y = 10.0

    def text(x, value, size=SIZE, bold=False, align='left'):
        sheet.text(x, y, value, size, bold=bold, align=align, face='thermal', ink=INK)

    def rule(char='-'):
        nonlocal y
        count = int((right - MARGIN) / width_of(char, SIZE, face='thermal'))
        text(MARGIN, char * count)
        y += 11

    def pair(left, value, size=SIZE, bold=False):
        nonlocal y
        text(MARGIN, left, size, bold)
        text(right, value, size, bold, align='right')
        y += size + 3.5

    sheet.box(centre - 34, y, 68, 15, fill=INK, stroke=None)
    sheet.text(centre, y + 3, SAMPLE, 9.5, bold=True, align='center', face='thermal', ink=(250, 249, 244))
    y += 22
    for line in wrap(view.shown('merchant_name').upper(), right - MARGIN, 10, True, 'thermal'):
        text(centre, line, 10, True, 'center')
        y += 13
    for line in view.lines('merchant_address'):
        for part in wrap(line, right - MARGIN, 7.6, face='thermal'):
            text(centre, part, 7.6, align='center')
            y += 10
    phone = stable('phone', view.shown('merchant_name'))
    text(centre, f'Tel: 0{phone.choice("3456789")}-{phone.randint(2000, 9999)} {phone.randint(1000, 9999)}', 7.6,
         align='center')
    y += 10
    taxes = tax_lines(view)
    if taxes:
        sst = stable('sst', view.shown('merchant_name'))
        text(centre, f'SST ID: {"W" if tax_kind(taxes[0][0]) == "service" else "B"}10-'
                     f'{sst.randint(1000, 9999)}-{sst.randint(10000000, 99999999)}', 7.6, align='center')
        y += 10
    y += 4
    rule('=')
    text(centre, word('cash_bill', language) if rng.random() < 0.5 else word('receipt', language), 9.5, True,
         'center')
    y += 14
    hour, minute = rng.randint(7, 21), rng.randint(0, 59)
    text(MARGIN, f'{word("receipt_no", language)}: {view.shown("receipt_number")}')
    y += SIZE + 3.5
    pair(f'{word("date", language)}: {view.shown("transaction_date")}', f'{hour:02d}:{minute:02d}')
    pair(f'{word("cashier", language)}: C{rng.randint(1, 9):02d}', f'POS {rng.randint(1, 4)}')
    rule()
    for row in view.rows:
        description = str(LabelView.row_value(row, 'description', ''))
        for line in wrap(description, right - MARGIN, SIZE, face='thermal'):
            text(MARGIN, line)
            y += SIZE + 2.5
        rate = row.get('line_tax_rate')
        mark = ' S' if rate else ''
        pair(f'  {row["quantity"].printed_text} x {row["unit_price"].printed_text}', row['line_total'].printed_text + mark)
    rule()
    if view.has('subtotal'):
        pair('SUBTOTAL' if language == 'en' else 'JUMLAH KECIL', view.shown('subtotal'))
        for rate, amount in taxes:
            pair(f'{"SERVICE TAX" if tax_kind(rate) == "service" else "SALES TAX"} {rate.normalize()}%', money(amount))
    pair(word('total_plain', language), view.shown('total'), 10, True)
    total = Decimal(str(view.value('total')))
    tendered = _tendered(total, rng)
    pair('CASH' if language == 'en' else 'TUNAI', money(tendered))
    pair('CHANGE' if language == 'en' else 'BAKI', money(tendered - total))
    rule()
    if taxes:
        text(MARGIN, 'S = item with SST', 7.2)
        y += 10
    for line in wrap(word('thanks', language), right - MARGIN, 8, face='thermal'):
        text(centre, line, 8, align='center')
        y += 11
    text(centre, 'Goods sold are not returnable.' if language == 'en' else 'Barang yang dijual tidak boleh dipulangkan.',
         6.8, align='center')
    y += 14
    for line in wrap(SAMPLE_NOTE, right - MARGIN, 7, face='thermal'):
        text(centre, line, 7, True, 'center')
        y += 10
    y += 6
    sheet.text(centre, y, f'** {SAMPLE} **', 9, bold=True, align='center', face='thermal', ink=INK)
    sheet.height = y + 26
    return finished(NAME, sheet, finish, seed, scale=3.0)


def _tendered(total: Decimal, rng) -> Decimal:
    """What the customer handed over: the next RM 10 or RM 50 note above the total, or the exact amount."""
    if rng.random() < 0.25:
        return total
    step = Decimal(10) if total < 50 else Decimal(50)
    return (total // step + 1) * step
