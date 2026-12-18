"""The handwritten style (DATA-03): a page from a small trader's pre-printed cash-bill book, filled in by hand.

The book is printed in one colour with the trader's name, address and a red serial number; the date, the items,
the amounts and the total are written in blue ballpoint (Kalam or Patrick Hand, both with an open licence; one
"writer" per document, with each letter moved a little). A signature scribble closes it. These come as phone
photos, scans or skewed snapshots, which is what makes them the hardest style to read.
"""
from __future__ import annotations

from itertools import pairwise

from ai.synthetic.world.styles.common import (
    HANDS,
    SAMPLE,
    SAMPLE_NOTE,
    LabelView,
    Rendered,
    Sheet,
    finished,
    stable,
    width_of,
    words,
)
from ai.synthetic.world.styles.layout import wrap

NAME = 'handwritten'
FINISHES = ('photo', 'scan', 'skewed', 'clean')
WEIGHTS = (0.5, 0.25, 0.2, 0.05)
WIDTH, HEIGHT = 420.0, 560.0  # an A5 book page, a little trimmed
BOOK_INKS = ((150, 40, 50), (30, 70, 140), (40, 100, 70))
PEN = (22, 46, 150)


def render(label, *, seed: int = 0, finish: str | None = None) -> Rendered:
    view = LabelView(label)
    if view.document_type != 'receipt':
        raise ValueError(f'{view.item_id}: the handwritten style draws receipts, not {view.document_type}')
    view.require('merchant_name', 'receipt_number', 'transaction_date', 'total')
    rng = stable(NAME, seed, view.item_id)
    drawn = rng.choices(FINISHES, WEIGHTS)[0]  # drawn always, so an explicit finish does not shift the page
    finish = finish or drawn
    book = stable('book', view.shown('merchant_name'))  # one book per trader: same print colour and wording
    print_ink = book.choice(BOOK_INKS)
    languages = ('ms', 'en') if book.random() < 0.7 else ('en',)
    hand = rng.choice(HANDS)
    sheet = Sheet(WIDTH, HEIGHT, paper=(250, 248, 240))
    left, right = 24.0, WIDTH - 24

    def printed(x, y, value, size=8.0, bold=False, align='left'):
        sheet.text(x, y, value, size, bold=bold, align=align, ink=print_ink)

    def written(x, y, value, size=13.0, align='left'):
        sheet.text(x, y - size * 0.35, value, size, align=align, face=hand, ink=PEN, jitter=f'{seed}:{view.item_id}')

    # The pre-printed book.
    name_lines = wrap(view.shown('merchant_name'), right - left - 70, 13, True)
    y = 22.0
    for line in name_lines:
        printed(left, y, line, 13, True)
        y += 16
    for line in view.lines('merchant_address'):
        printed(left, y, line, 7.6)
        y += 10
    phone = stable('phone', view.shown('merchant_name'))
    printed(left, y, f'Tel: 01{phone.randint(0, 9)}-{phone.randint(100, 999)} {phone.randint(1000, 9999)}', 7.6)
    sheet.box(right - 62, 20, 62, 18, fill=None, stroke=(170, 40, 40), width=1.2)
    sheet.text(right - 31, 24, SAMPLE, 9.5, bold=True, align='center', ink=(170, 40, 40))
    y = max(y + 16, 88.0)
    printed(WIDTH / 2, y, words('cash_bill', *languages), 11, True, 'center')
    y += 20
    printed(left, y, f'{words("no", *languages[:1])}', 8.5, True)
    sheet.text(left + 26, y - 1, view.shown('receipt_number'), 11, bold=True, ink=(190, 30, 30))  # red serial
    printed(250, y, f'{words("date", *languages)}:', 8.5)
    sheet.line(250 + width_of(f'{words("date", *languages)}:', 8.5) + 4, y + 10, right, y + 10, 0.5, print_ink)
    written(250 + width_of(f'{words("date", *languages)}:', 8.5) + 10, y + 1, view.shown('transaction_date'))
    y += 22
    printed(left, y, 'M/s:', 8.5)
    sheet.line(left + 26, y + 10, right, y + 10, 0.5, print_ink)
    written(left + 34, y + 1, 'Cash' if rng.random() < 0.6 else 'Tunai')
    y += 24
    columns = (left, left + 36, right - 128, right - 62, right)
    sheet.box(left, y, right - left, 18, fill=None, stroke=print_ink, width=0.8)
    headings = (words('qty', *languages[:1]), words('description', *languages[:1]), words('unit_price', *languages[:1]),
                'RM')
    for number, heading in enumerate(headings):
        printed((columns[number] + columns[number + 1]) / 2, y + 5, heading, 7.6, True, 'center')
    table_top = y
    y += 18
    rows = max(8, len(view.rows) + 2)
    row_height = 22.0
    for number in range(rows):
        sheet.line(left, y + (number + 1) * row_height, right, y + (number + 1) * row_height, 0.4, print_ink)
    bottom = y + rows * row_height
    for x in columns:
        sheet.line(x, table_top, x, bottom, 0.8, print_ink)
    for number, row in enumerate(view.rows):
        base = y + number * row_height + 7
        written((columns[0] + columns[1]) / 2, base, row['quantity'].printed_text, align='center')
        description = str(LabelView.row_value(row, 'description', ''))
        written(columns[1] + 6, base, wrap(description, columns[2] - columns[1] - 10, 13, face=hand)[0], 12)
        written(columns[3] - 6, base, row['unit_price'].printed_text, 12, align='right')
        written(columns[4] - 6, base, row['line_total'].printed_text, align='right')
    y = bottom + 10
    printed(columns[3] - 8, y + 2, 'JUMLAH / TOTAL RM' if 'ms' in languages else 'TOTAL RM', 8.5, True, 'right')
    sheet.box(columns[3], y - 4, columns[4] - columns[3], 22, fill=None, stroke=print_ink, width=0.9)
    written(columns[4] - 6, y + 3, view.shown('total'), 14, align='right')
    y += 34
    if view.has('tax'):
        printed(left, y, f'SST: {view.shown("tax")}', 7.6)
    printed(left, y + 12, 'Barang yang dijual tidak boleh dipulangkan. / Goods sold are not returnable.'
            if 'ms' in languages else 'Goods sold are not returnable.', 7)
    sheet.line(right - 120, y + 30, right, y + 30, 0.5, print_ink)
    printed(right - 60, y + 34, 'Diterima oleh / Received by' if 'ms' in languages else 'Received by', 7, align='center')
    _signature(sheet, right - 110, y + 14, rng)
    printed(WIDTH / 2, HEIGHT - 18, SAMPLE_NOTE, 7, True, 'center')
    return finished(NAME, sheet, finish, seed, scale=2.6)


def _signature(sheet: Sheet, x: float, y: float, rng):
    """A ballpoint scribble: a few joined strokes."""
    points = [(x, y + 10)]
    for _ in range(7):
        px, _ = points[-1]
        points.append((px + rng.uniform(8, 16), y + rng.uniform(0, 16)))
    for (x1, y1), (x2, y2) in pairwise(points):
        sheet.line(x1, y1, x2, y2, 1.0, PEN)
