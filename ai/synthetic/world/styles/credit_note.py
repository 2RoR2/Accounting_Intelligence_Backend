"""The credit-note style (DATA-03): a supplier's credit note against one of its invoices.

It prints what the Service Tax Regulations ask of a credit note `[134]`: the words "credit note" prominently,
its serial number and date, the supplier's name, address and numbers, the buyer's name and address, the reason,
a description with the quantity and amount of each item, the total before tax, the tax rate and amount, and
the number and date of the original invoice. The original invoice's date comes from the label's note, because
the field dictionary has no key for it (``credit_note_for`` writes it there).
"""
from __future__ import annotations

from ai.synthetic.world.styles import layout
from ai.synthetic.world.styles.common import (
    A4,
    GREY,
    RULE,
    LabelView,
    Rendered,
    Sheet,
    dmy,
    finished,
    original_date,
    stable,
    words,
)

NAME = 'credit_note'
FINISHES = ('clean', 'scan', 'photo')
WEIGHTS = (0.55, 0.35, 0.10)


def render(label, *, seed: int = 0, finish: str | None = None) -> Rendered:
    view = LabelView(label)
    if view.document_type != 'invoice':
        raise ValueError(f'{view.item_id}: a credit note is an invoice-type document')
    view.require('credit_note_number', 'invoice_date', 'original_invoice_number', 'note_reason', 'supplier_name',
                 'customer_name', 'total')
    rng = stable(NAME, seed, view.item_id)
    drawn = rng.choices(FINISHES, WEIGHTS)[0]  # drawn always, so an explicit finish does not shift the page
    finish = finish or drawn
    languages = rng.choice((('en', 'ms'), ('ms', 'en'), ('en',)))
    house = layout.house_for(view.shown('supplier_name'))
    sheet = Sheet(*A4)
    title = words('credit_note', *languages, joiner='\n')
    y = layout.letterhead(sheet, view, house, title, languages, title_size=21)
    original = original_date(view)
    meta = [(words('credit_note_no', *languages[:1]), view.shown('credit_note_number')),
            (words('date', *languages[:1]), view.shown('invoice_date')),
            (words('original', *languages[:1]), view.shown('original_invoice_number'))]
    if original:
        meta.append((words('original_date', *languages[:1]), dmy(original)))
    y = layout.parties(sheet, y, view, languages, meta, heading='bill_to')
    sheet.box(layout.LEFT, y - 4, layout.RIGHT - layout.LEFT, 24, fill=(250, 246, 240), stroke=RULE, width=0.5)
    sheet.text(layout.LEFT + 8, y + 3, words('reason', *languages[:2]) + ':', 8.6, bold=True, ink=GREY)
    sheet.text(layout.LEFT + 90, y + 3, view.shown('note_reason'), 9, bold=True)
    y += 32
    y = layout.items(sheet, y, view, languages, house)
    y = layout.totals(sheet, y, view, languages, house, discount=False, total_key='total_plain')
    sheet.text(layout.LEFT, y + 8, 'The amount above is credited to your account against the original invoice.',
               8.2, ink=GREY)
    sheet.line(380, y + 70, layout.RIGHT, y + 70, 0.5, RULE)
    sheet.text(380, y + 74, 'Authorised signature', 7.6, ink=GREY)
    layout.footer(sheet, languages, notes=(
        'Please adjust your records. Queries within 7 days of this credit note.',))
    return finished(NAME, sheet, finish, seed)
