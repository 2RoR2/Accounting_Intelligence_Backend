"""Document styles for the synthetic world (DATA-03): pages that look like the paperwork a Malaysian SME receives.

    from ai.synthetic.world import company_books
    from ai.synthetic.world.styles import label_for_document, render

    books = company_books('co9')
    bill = next(d for d in books.documents if d.language == 'zh')
    page = render('multilingual', label_for_document(bill, books), seed=1)   # Rendered: bytes, format, texts
    page = render('einvoice', label_for_document(bill, books, einvoice=True), finish='clean')

Five styles, each drawn from a DATA-01 world label and nothing else:

| Style | Draws | Finishes |
|---|---|---|
| ``thermal`` | a till receipt on 80 mm thermal paper | photo, faded, skewed, clean |
| ``handwritten`` | a cash-bill book page written in ballpoint | photo, scan, skewed, clean |
| ``einvoice`` | the printed copy of a validated e-Invoice, with its QR code | clean, scan, photo |
| ``multilingual`` | a tax invoice in Malay, English and Chinese | clean, scan, photo |
| ``credit_note`` | a supplier's credit note against an invoice | clean, scan, photo |

Every page says SAMPLE. ``python -m ai.synthetic.world.styles.measure`` reads 20 documents of each style with
the lite reader and reports the accuracy per style.
"""
from __future__ import annotations

from importlib import import_module

from ai.synthetic.world.styles.common import (
    EINVOICE_HOST,
    LabelView,
    Rendered,
    credit_note_for,
    einvoice_identity,
    label_for_document,
)

STYLES = ('thermal', 'handwritten', 'einvoice', 'multilingual', 'credit_note')


def style(name: str):
    """The module of one style (it has ``NAME``, ``FINISHES`` and ``render``)."""
    if name not in STYLES:
        raise ValueError(f'Unknown style {name!r}; the styles are {", ".join(STYLES)}')
    return import_module(f'ai.synthetic.world.styles.{name}')


def render(name: str, label, *, seed: int = 0, finish: str | None = None) -> Rendered:
    """Render the document a world label describes in one style. ``finish`` picks clean, scan, photo, faded or
    skewed where the style has it; otherwise the seed picks one. The same label, seed and finish give the same
    bytes."""
    module = style(name)
    if finish is not None and finish not in module.FINISHES:
        raise ValueError(f'The {name} style has no {finish!r} finish; it has {", ".join(module.FINISHES)}')
    return module.render(label, seed=seed, finish=finish)


__all__ = ['EINVOICE_HOST', 'STYLES', 'LabelView', 'Rendered', 'credit_note_for', 'einvoice_identity',
           'label_for_document', 'render', 'style']
