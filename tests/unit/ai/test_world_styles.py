"""DATA-03: the document styles. Each style draws a page from a DATA-01 world label; every page says SAMPLE; the
e-Invoice carries an identifier, a validation time and a QR code to a reserved test address; Malay and Chinese
print with real glyphs; the SST particulars are printed; the fonts are openly licensed; nothing new is needed
at run time."""
from __future__ import annotations

import ast
import io
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from ai.evaluation.world_truth import WorldLabel
from ai.synthetic import paper
from ai.synthetic.world import company_books
from ai.synthetic.world.styles import (
    EINVOICE_HOST,
    STYLES,
    common,
    credit_note_for,
    label_for_document,
    measure,
    qr,
    render,
    style,
)
from ai.synthetic.world.styles.common import FONTS, SAMPLE, SAMPLE_NOTE, font

ROOT = Path(__file__).resolve().parents[3]
STYLE_DIR = ROOT / 'ai' / 'synthetic' / 'world' / 'styles'
CJK = re.compile(r'[㐀-鿿]')


@pytest.fixture(scope='module')
def labels():
    return measure.pick(count=3)


@pytest.fixture(scope='module')
def chinese_bill():
    books = company_books('co9')
    bill = next(d for d in books.documents if d.kind == 'supplier_bill' and d.language == 'zh')
    return label_for_document(bill, books)


def taxed_bill():
    for code in ('co2', 'co3', 'co4', 'co8'):
        books = company_books(code)
        for doc in books.documents:
            if doc.kind == 'supplier_bill' and any(line.tax for line in doc.lines):
                return doc, books
    raise AssertionError('no taxed supplier bill in the world')


def drawn(name, label, seed=1):
    """The sheet a style draws, captured before it becomes a file."""
    module = style(name)
    captured = {}

    def keep(style_name, sheet, finish, seed, scale=150 / 72):
        captured['sheet'] = sheet
        return common.finished(style_name, sheet, 'clean', seed, scale)

    original = module.finished
    module.finished = keep
    try:
        module.render(label, seed=seed, finish=None)
    finally:
        module.finished = original
    return captured['sheet']


def glyph(typeface, character: str) -> bytes:
    from PIL import Image, ImageDraw

    picture = Image.new('L', (80, 80))
    ImageDraw.Draw(picture).text((10, 10), character, font=typeface, fill=255)
    return picture.tobytes()


def page_image(page):
    from PIL import Image

    if page.file_format == 'pdf':
        import pypdfium2 as pdfium

        document = pdfium.PdfDocument(page.data)
        return document[0].render(scale=3).to_pil().convert('RGB')
    return Image.open(io.BytesIO(page.data)).convert('RGB')


def decode_qr(picture):
    cv2 = pytest.importorskip('cv2')
    import numpy

    text, _, _ = cv2.QRCodeDetector().detectAndDecode(numpy.array(picture)[:, :, ::-1])
    return text


# Every style renders from a label --------------------------------------------------------------------------

@pytest.mark.parametrize('name', STYLES)
def test_every_style_renders_each_finish_from_a_world_label(labels, name):
    label = labels[name][0]
    WorldLabel.model_validate(label)
    magic = {'pdf': b'%PDF', 'jpg': b'\xff\xd8\xff', 'png': b'\x89PNG'}
    for finish in style(name).FINISHES:
        page = render(name, label, seed=4, finish=finish)
        assert page.style == name and page.finish == finish
        assert page.data.startswith(magic[page.file_format])
        assert page.width > 0 and page.height > 0


@pytest.mark.parametrize('name', STYLES)
def test_the_same_label_and_seed_give_the_same_bytes(labels, name):
    label = labels[name][1]
    first = render(name, label, seed=9)
    assert render(name, label, seed=9).data == first.data
    assert render(name, label, seed=9, finish=first.finish).data == first.data


def test_a_style_refuses_a_finish_it_does_not_have(labels):
    with pytest.raises(ValueError, match='no .faded. finish'):
        render('einvoice', labels['einvoice'][0], finish='faded')
    with pytest.raises(ValueError, match='Unknown style'):
        style('fax')


def test_a_world_credit_note_without_an_original_invoice_is_refused():
    books = company_books('co7')
    note = next(d for d in books.documents if d.kind == 'credit_note')
    with pytest.raises(ValueError):
        label_for_document(note, books)


# Every page says SAMPLE ------------------------------------------------------------------------------------

@pytest.mark.parametrize('name', STYLES)
def test_every_page_says_sample(labels, name):
    for label in labels[name]:
        texts = render(name, label, seed=2).texts
        assert any(SAMPLE in text for text in texts)
        assert any(SAMPLE_NOTE in text for text in texts)


def test_the_sample_mark_is_in_the_pdf_text_layer(labels):
    page = render('einvoice', labels['einvoice'][0], finish='clean')
    assert page.file_format == 'pdf'
    assert b'(SAMPLE)' in page.data


# The e-Invoice ---------------------------------------------------------------------------------------------

def test_the_einvoice_prints_its_identifier_validation_time_and_a_qr_code_to_a_test_address(labels):
    label = labels['einvoice'][0]
    fields = {cell['field_key']: cell for cell in label['fields']}
    uuid = fields['myinvois_uuid']['normalized_value']
    payload = fields['myinvois_qr_payload']['normalized_value']
    assert payload == EINVOICE_HOST + uuid
    assert EINVOICE_HOST.startswith('https://e-invoice.example/')  # .example is reserved (RFC 2606)
    for finish in ('clean', 'scan', 'photo'):
        page = render('einvoice', label, seed=1, finish=finish)
        text = ''.join(page.texts).replace(' ', '')
        assert uuid in text
        assert fields['myinvois_validation_datetime']['printed_text'].replace(' ', '') in text
        assert decode_qr(page_image(page)) == payload, finish


def test_the_einvoice_has_no_tax_authority_name_or_logo(labels):
    for label in labels['einvoice']:
        text = ' '.join(render('einvoice', label, finish='clean').texts).lower()
        assert 'lhdn' not in text and 'hasil' not in text and 'myinvois' not in text


def test_the_einvoice_needs_the_einvoice_fields():
    books = company_books('co2')
    bill = next(d for d in books.documents if d.kind == 'supplier_bill')
    with pytest.raises(ValueError, match='myinvois_uuid'):
        render('einvoice', label_for_document(bill, books))


# Malay and Chinese -----------------------------------------------------------------------------------------

def test_a_chinese_bill_prints_chinese_malay_and_english(chinese_bill):
    joined = ' '.join(render('multilingual', chinese_bill, seed=1, finish='clean').texts)
    assert CJK.search(joined)
    assert 'INVOIS' in joined and 'INVOICE' in joined


@pytest.mark.parametrize('name', STYLES)
def test_every_character_a_style_prints_has_a_glyph_in_its_font(labels, chinese_bill, name):
    pages = [*labels[name], chinese_bill] if name == 'multilingual' else labels[name]
    blanks: dict = {}
    missing = set()
    for number, label in enumerate(pages):
        for op in drawn(name, label, seed=number).ops:
            if op[0] != 'text':
                continue
            _, _, _, value, _, bold, face, _, _ = op
            typeface = font(face, bold, 40)
            if (face, bold) not in blanks:
                blanks[face, bold] = glyph(typeface, '')  # unmapped: the .notdef glyph
            for character in set(value) - set(' 　'):
                if glyph(typeface, character) == blanks[face, bold]:
                    missing.add((face, character))
    assert not missing, f'no glyph for {sorted(missing)}; rebuild the font (ai/synthetic/fonts/README.md)'


# The SST particulars (Service Tax Regulations 2018, reg. 10) -----------------------------------------------

@pytest.mark.parametrize('name', ['einvoice', 'multilingual'])
def test_a_taxed_invoice_prints_the_sst_particulars(name):
    doc, books = taxed_bill()
    label = label_for_document(doc, books, einvoice=name == 'einvoice')
    fields = {cell['field_key']: cell for cell in label['fields']}
    page = render(name, label, seed=1, finish='clean')
    text = ' '.join(page.texts)
    for key in ('invoice_number', 'invoice_date', 'supplier_name', 'supplier_sst_id', 'subtotal', 'tax', 'total'):
        assert fields[key]['printed_text'] in text, key  # (a)-(c), (f), (g)
    for line in doc.lines:
        assert line.description in text  # (d)
    rate = Decimal(str(common.tax_rate(doc.lines[0].tax_code)))
    assert f'{rate.normalize()}%' in text  # (f) the rate, shown separately
    assert 'Total excl. SST' in text or 'Jumlah tidak termasuk SST' in text
    assert 'incl. SST' in text or 'termasuk SST' in text  # (g)
    assert 'Discount' in text or 'Diskaun' in text  # (e)


def test_a_credit_note_prints_its_particulars():
    doc, books = taxed_bill()
    label = credit_note_for(doc, books, seed=3)
    fields = {cell['field_key']: cell for cell in label['fields']}
    text = ' '.join(render('credit_note', label, seed=1, finish='clean').texts)
    assert 'CREDIT NOTE' in text or 'NOTA KREDIT' in text  # (i)
    for key in ('credit_note_number', 'invoice_date', 'supplier_name', 'supplier_sst_id', 'customer_name',
                'note_reason', 'original_invoice_number', 'subtotal', 'tax', 'total'):
        assert fields[key]['printed_text'] in text, key
    assert fields['original_invoice_number']['normalized_value'] == doc.number
    assert common.dmy(doc.issued) in text  # (xi) the original invoice's date


# Fonts and dependencies ------------------------------------------------------------------------------------

def test_every_bundled_font_has_its_open_licence_beside_it():
    folders = {path.parent for path in FONTS.rglob('*.ttf')}
    assert len(folders) == 4
    for folder in folders:
        licence = (folder / 'OFL.txt').read_text(encoding='utf-8')
        assert 'SIL OPEN FONT LICENSE Version 1.1' in licence
    for face in common.FACES.values():
        assert (FONTS / face).is_file()


def test_the_styles_need_no_new_package():
    allowed = {'PIL', 'numpy', 'pydantic', 'ai', 'services', 'lite_benchmark'}  # services: the reader the measure uses
    stdlib = set(sys.stdlib_module_names) | {'__future__'}
    for path in [*STYLE_DIR.glob('*.py'), ROOT / 'ai' / 'synthetic' / 'paper.py']:
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split('.')[0]
                assert top in stdlib or top in allowed, f'{path.name} imports {name}'


# The QR encoder and the paper effects ----------------------------------------------------------------------

@pytest.mark.parametrize('length', [10, 20, 30, 50, 70, 100])
def test_the_qr_encoder_writes_codes_a_reader_decodes(length):
    from PIL import Image

    payload = (EINVOICE_HOST + 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567' * 4)[:length]
    modules = qr.encode(payload)
    size = len(modules)
    assert size in (21, 25, 29, 33, 37, 41)
    picture = Image.new('RGB', ((size + 8) * 8, (size + 8) * 8), 'white')
    pixels = picture.load()
    for row, line in enumerate(modules):
        for column, dark in enumerate(line):
            if dark:
                for dy in range(8):
                    for dx in range(8):
                        pixels[(column + 4) * 8 + dx, (row + 4) * 8 + dy] = (0, 0, 0)
    assert decode_qr(picture) == payload


def test_the_qr_encoder_refuses_a_payload_that_does_not_fit():
    with pytest.raises(ValueError):
        qr.encode('x' * 200)


@pytest.mark.parametrize('effect', [paper.fade, paper.skew, paper.photo])
def test_the_paper_effects_are_deterministic(effect):
    from PIL import Image, ImageDraw

    picture = Image.new('RGB', (300, 400), (255, 255, 255))
    ImageDraw.Draw(picture).rectangle((40, 60, 260, 90), fill=(20, 20, 20))
    before = picture.tobytes()
    first = effect(picture, 7)
    assert first.mode == 'RGB'
    assert effect(picture, 7).tobytes() == first.tobytes()
    assert effect(picture, 8).tobytes() != first.tobytes()
    assert picture.tobytes() == before  # the input is not changed


# The measure -----------------------------------------------------------------------------------------------

def test_the_measure_looks_for_a_printed_value_line_by_line():
    page = measure._squash('No. 38, Jalan Contoh 2  Invoice No.: KM-1  90000 Sandakan, Sabah  Resak Grocery '
                           'e-INVOICE  Enterprise')
    assert measure.visible('No. 38, Jalan Contoh 2\n90000 Sandakan, Sabah', page)
    assert measure.visible('Resak Grocery Enterprise', page)  # wrapped by the page
    assert not measure.visible('No. 39, Jalan Contoh 2', page)
    assert not measure.visible('KM-2', page)


def test_the_measure_picks_distinct_documents_and_writes_valid_manifests(tmp_path):
    picked = measure.pick(count=20)
    assert {name: len(items) for name, items in picked.items()} == {name: 20 for name in STYLES}
    receipts = [label['item_id'] for name in ('thermal', 'handwritten') for label in picked[name]]
    assert len(set(receipts)) == 40
    assert any(CJK.search(cell['printed_text'] or '') for label in picked['multilingual']
               for cell in label['fields'])
    finishes = measure.write_style('credit_note', picked['credit_note'][:2], tmp_path)
    assert sum(finishes.values()) == 2
    assert (tmp_path / 'invoices.json').is_file() and len(list((tmp_path / 'files').iterdir())) == 2
