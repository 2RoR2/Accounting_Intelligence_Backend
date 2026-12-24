"""Codex H2: a PDF bank statement whose first page has selectable text and whose later page is a scan.

Every page without a text layer must be read by OCR; before the fix the scanned page was skipped silently
because the document as a whole had some text. Inputs are invented (ai/synthetic); OCR is a stand-in.
"""
from __future__ import annotations

import io
import sys

from ai.synthetic.generate import Generator
from services.bank import statement_parser

SCANNED_LINE = "15/09/2026 SCANNED PAGE TRANSFER 250.00"


def _mixed_pdf() -> bytes:
    import pypdfium2 as pdfium
    from PIL import Image
    generator = Generator('tuning')
    generator.style = 'en'
    text_pdf = generator.bill()[0].pdf()
    buffer = io.BytesIO()
    Image.new('RGB', (400, 200), 'white').save(buffer, 'PDF', resolution=100)
    sources = [pdfium.PdfDocument(text_pdf), pdfium.PdfDocument(buffer.getvalue())]
    mixed = pdfium.PdfDocument.new()
    try:
        for source in sources:
            mixed.import_pages(source)
        out = io.BytesIO()
        mixed.save(out)
        return out.getvalue()
    finally:
        for source in sources:
            source.close()
        mixed.close()


class _FakeOCR:
    """Stands in for the OCR child of one statement."""
    calls = opened = closed = 0

    def __enter__(self):
        _FakeOCR.opened += 1
        return self

    def __exit__(self, *_exc):
        _FakeOCR.closed += 1

    def read(self, image, settings, timeout):
        _FakeOCR.calls += 1
        assert image.mode == 'RGB' and timeout > 0
        assert all(name.endswith('_op_num_threads') for name in settings())  # Otherwise RapidOCR's own defaults.
        return [[[0, 0], [100, 0], [100, 10], [0, 10]]], [SCANNED_LINE], [0.9], 0.0


def test_scanned_page_after_a_text_page_is_read_by_ocr(monkeypatch):
    _FakeOCR.calls = _FakeOCR.opened = _FakeOCR.closed = 0
    monkeypatch.setattr(statement_parser, 'OcrSession', _FakeOCR)
    monkeypatch.setitem(sys.modules, 'rapidocr', None)  # Loading the engine in this process is an error.
    text = statement_parser._pdf_text(_mixed_pdf())
    assert SCANNED_LINE in text
    assert _FakeOCR.calls == 1  # only the page without a text layer goes to OCR
    assert _FakeOCR.opened == _FakeOCR.closed == 1
    assert text.index(SCANNED_LINE) > 0  # the text page comes first, in page order


def test_a_scan_is_read_once_for_the_columns_and_the_preview(monkeypatch):
    """The statement screen sends the file twice (column names, then preview): one OCR run is enough."""
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', (401, 201), 'white').save(buffer, 'PDF', resolution=100)
    _FakeOCR.calls = _FakeOCR.opened = _FakeOCR.closed = 0
    monkeypatch.setattr(statement_parser, 'OcrSession', _FakeOCR)
    monkeypatch.setitem(sys.modules, 'rapidocr', None)

    monkeypatch.setattr(sys.modules[__name__], 'SCANNED_LINE', '15/09/2026 SCANNED PAGE TRANSFER 250.00 0.00')

    found = statement_parser.inspect_statement(buffer.getvalue(), 'scan.pdf')
    mapping = {'posted_date': 'Date', 'description': 'Description', 'debit': 'Debit', 'credit': 'Credit'}
    rows, _version = statement_parser.parse_bank_statement(buffer.getvalue(), 'scan.pdf', mapping, 'dmy', 'tenant', 'account')

    assert found['headers'] == ['Date', 'Description', 'Debit', 'Credit', 'Currency']
    assert len(rows) == 1 and _FakeOCR.opened == 1
