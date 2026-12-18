"""The multilingual style (DATA-03): tax invoices printed in Malay, English and Chinese.

A supplier whose name is written in Chinese (DATA-02's company 9 buys from five) prints Chinese headings with
English beside them and a trilingual title; any other supplier prints Malay, or Malay with English, as many
local forms do. Chinese is drawn with Noto Sans SC, which has an open licence `[154]`; the PDF writer in
``paper.py`` has only the standard Latin fonts, so a page with Chinese on it is a raster image (a clean PNG, a
scan or a photo). The SST details of the Service Tax Regulations `[134]` are printed in the page's languages.
"""
from __future__ import annotations

import re

from ai.synthetic.world.styles import layout
from ai.synthetic.world.styles.common import (
    A4,
    LabelView,
    Rendered,
    Sheet,
    finished,
    stable,
    word,
    words,
)

NAME = 'multilingual'
FINISHES = ('clean', 'scan', 'photo')
WEIGHTS = (0.45, 0.35, 0.20)
CJK = re.compile(r'[㐀-鿿]')


def languages_for(view: LabelView, rng) -> tuple[str, ...]:
    """Chinese with English for a supplier named in Chinese; otherwise Malay, alone or with English."""
    if CJK.search(view.shown('supplier_name')):
        return ('zh', 'en', 'ms')
    return ('ms', 'en') if rng.random() < 0.65 else ('ms',)


def render(label, *, seed: int = 0, finish: str | None = None) -> Rendered:
    view = LabelView(label)
    if view.document_type != 'invoice':
        raise ValueError(f'{view.item_id}: the multilingual style draws invoices, not {view.document_type}')
    view.require('invoice_number', 'invoice_date', 'supplier_name', 'customer_name', 'total')
    rng = stable(NAME, seed, view.item_id)
    drawn = rng.choices(FINISHES, WEIGHTS)[0]  # drawn always, so an explicit finish does not shift the page
    finish = finish or drawn
    languages = languages_for(view, rng)
    taxed = view.has('supplier_sst_id') and view.has('tax')
    title_key = 'tax_invoice' if taxed else 'invoice'
    title = '\n'.join(word(title_key, language) for language in languages)
    house = layout.house_for(view.shown('supplier_name'))
    sheet = Sheet(*A4)
    y = layout.letterhead(sheet, view, house, title, languages, title_size=19)
    pair = languages[:2]
    meta = [(words('invoice_no', *pair), view.shown('invoice_number')),
            (words('date', *pair), view.shown('invoice_date'))]
    if view.has('payment_terms'):
        meta.append((words('terms', *pair), view.shown('payment_terms')))
    if view.has('due_date'):
        meta.append((words('due_date', *pair), view.shown('due_date')))
    y = layout.parties(sheet, y, view, pair, meta)
    y = layout.items(sheet, y, view, pair, house)
    y = layout.totals(sheet, y, view, pair, house, discount=taxed, total_key='total' if taxed else 'total_plain')
    y = layout.payment(sheet, y + 4, view, pair)
    sheet.text(layout.LEFT, y + 6, words('thanks', *languages), 8.6, bold=True, ink=house.accent)
    layout.footer(sheet, languages)
    return finished(NAME, sheet, finish, seed)
