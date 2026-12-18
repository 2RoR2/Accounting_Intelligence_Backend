"""Shared parts of the document styles (DATA-03): the page model, the wording, and labels from world documents.

A style draws on a ``Sheet``: text, lines, boxes and QR codes in PDF points, y measured from the top, every
colour an RGB tuple. A sheet that uses only the plain sans face and Latin text becomes a one-page PDF with a
real text layer (through ``paper.Canvas``, Helvetica); any sheet becomes a raster image drawn with the fonts
bundled under ``ai/synthetic/fonts`` (Noto Sans SC for Latin and Chinese, Kalam and Patrick Hand for
handwriting, Share Tech Mono for thermal print). Every sheet records the strings it draws, so a test can check
what is printed without reading the picture back.

``label_for_document`` turns a DATA-02 world document into a DATA-01 world label: the field values the page
prints, in the ground-truth format. A style renders a document from such a label and nothing else.

Generation is a developer tool: Pillow and numpy are already backend dependencies, and nothing here is imported
by the application.
"""
from __future__ import annotations

import base64
import hashlib
import io
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
FONTS = ROOT / 'ai' / 'synthetic' / 'fonts'
FACES = {
    ('sans', False): 'noto-sans-sc/NotoSansSC-Regular.ttf',
    ('sans', True): 'noto-sans-sc/NotoSansSC-Bold.ttf',
    ('thermal', False): 'share-tech-mono/ShareTechMono-Regular.ttf',
    ('thermal', True): 'share-tech-mono/ShareTechMono-Regular.ttf',  # bold is drawn with a stroke
    ('kalam', False): 'kalam/Kalam-Regular.ttf',
    ('kalam', True): 'kalam/Kalam-Regular.ttf',
    ('patrick', False): 'patrick-hand/PatrickHand-Regular.ttf',
    ('patrick', True): 'patrick-hand/PatrickHand-Regular.ttf',
}
HANDS = ('kalam', 'patrick')
STROKE_BOLD = {'thermal', 'kalam', 'patrick'}
A4 = (595.0, 842.0)
INK = (24, 24, 28)
GREY = (110, 110, 118)
RULE = (150, 150, 156)
SAMPLE = 'SAMPLE'
SAMPLE_NOTE = 'SAMPLE - synthetic document, not a real transaction'
GENERATOR = 'ai-synthetic-world-styles/1.0'
# The e-Invoice QR code points here: ``.example`` is reserved for documentation by RFC 2606 and RFC 6761,
# so the address can never reach LHDN or anyone else.
EINVOICE_HOST = 'https://e-invoice.example/sample/'

# Printed wording in English, Malay and Chinese (simplified, as Malaysian Chinese businesses print it).
WORDS = {
    'tax_invoice': ('TAX INVOICE', 'INVOIS CUKAI', '税务发票'),
    'invoice': ('INVOICE', 'INVOIS', '发票'),
    'credit_note': ('CREDIT NOTE', 'NOTA KREDIT', '贷项通知单'),
    'receipt': ('RECEIPT', 'RESIT', '收据'),
    'cash_bill': ('CASH BILL', 'BIL TUNAI', '现金单'),
    'invoice_no': ('Invoice No.', 'No. Invois', '发票号码'),
    'credit_note_no': ('Credit Note No.', 'No. Nota Kredit', '贷项单号'),
    'receipt_no': ('Receipt No.', 'No. Resit', '收据号码'),
    'cashier': ('Cashier', 'Juruwang', '收银员'),
    'date': ('Date', 'Tarikh', '日期'),
    'time': ('Time', 'Masa', '时间'),
    'due_date': ('Due Date', 'Tarikh Akhir', '到期日'),
    'terms': ('Terms', 'Terma', '付款条件'),
    'bill_to': ('Bill To', 'Kepada', '买方'),
    'from': ('From', 'Daripada', '卖方'),
    'reg_no': ('Co. Reg. No.', 'No. Pendaftaran', '公司注册号'),
    'tin': ('TIN', 'No. Cukai (TIN)', '税号'),
    'sst_no': ('SST Reg. No.', 'No. Pendaftaran SST', '销售及服务税登记号'),
    'tel': ('Tel', 'Tel', '电话'),
    'no': ('No.', 'Bil.', '编号'),
    'description': ('Description', 'Perihal', '项目'),
    'qty': ('Qty', 'Kuantiti', '数量'),
    'unit_price': ('Unit Price', 'Harga Seunit', '单价'),
    'tax_col': ('Tax', 'Cukai', '税'),
    'amount': ('Amount (RM)', 'Jumlah (RM)', '金额 (RM)'),
    'subtotal': ('Total excl. SST', 'Jumlah tidak termasuk SST', '不含税总额'),
    'discount': ('Discount', 'Diskaun', '折扣'),
    'service_tax': ('Service Tax', 'Cukai Perkhidmatan', '服务税'),
    'sales_tax': ('Sales Tax', 'Cukai Jualan', '销售税'),
    'no_sst': ('SST', 'SST', '销售及服务税'),
    'total': ('Total Payable incl. SST (RM)', 'Jumlah Perlu Dibayar termasuk SST (RM)', '应付总额 (RM)'),
    'total_plain': ('TOTAL (RM)', 'JUMLAH (RM)', '总计 (RM)'),
    'payment': ('Payment details', 'Butiran Bayaran', '付款资料'),
    'bank': ('Bank', 'Bank', '银行'),
    'account_no': ('Account No.', 'No. Akaun', '户口号码'),
    'account_name': ('Account Name', 'Nama Akaun', '户口名称'),
    'reason': ('Reason', 'Sebab', '原因'),
    'original': ('Original Invoice', 'Invois Asal', '原发票'),
    'original_date': ('Original Invoice Date', 'Tarikh Invois Asal', '原发票日期'),
    'remarks': ('Remarks', 'Catatan', '备注'),
    'thanks': ('Thank you for your business', 'Terima kasih atas sokongan anda', '谢谢惠顾'),
    'computer': ('This is a computer-generated document. No signature is required.',
                 'Dokumen ini dijana oleh komputer. Tandatangan tidak diperlukan.', '此文件由电脑生成，无需签名。'),
    'sample': ('SAMPLE', 'CONTOH', '样本'),
    'sample_note': ('Synthetic sample, not a real transaction', 'Contoh sintetik, bukan transaksi sebenar',
                    '样本文件，非真实交易'),
    'page': ('Page 1 of 1', 'Muka surat 1 / 1', '第 1 页，共 1 页'),
}
LANGUAGES = ('en', 'ms', 'zh')


def word(key: str, language: str) -> str:
    """One label in one language (``en``, ``ms`` or ``zh``)."""
    return WORDS[key][LANGUAGES.index(language)]


def words(key: str, *languages: str, joiner: str = ' / ') -> str:
    """A label in several languages, as bilingual forms print it: ``word('date', 'ms', 'en')`` gives
    ``Tarikh / Date``."""
    return joiner.join(dict.fromkeys(word(key, language) for language in languages))


def money(value) -> str:
    return f'{Decimal(value):,.2f}'


def dmy(value: str) -> str:
    """An ISO date as Malaysian documents print it: ``14/06/2026``."""
    return date.fromisoformat(value).strftime('%d/%m/%Y')


def stable(*parts) -> random.Random:
    """A random stream fixed by its parts (SHA-256), so the same label and seed draw the same page."""
    digest = hashlib.sha256(':'.join(map(str, parts)).encode('utf-8')).digest()
    return random.Random(int.from_bytes(digest[:8], 'big'))


# --------------------------------------------------------------------------- fonts
_fonts: dict = {}


def font(face: str, bold: bool, size: float):
    """A bundled font at ``size`` pixels. Raises if the font file is missing, rather than falling back to
    whatever the machine has: the same label must draw the same page everywhere."""
    from PIL import ImageFont

    key = (face, bold, round(size * 4))
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(str(FONTS / FACES[(face, bold)]), size)
    return _fonts[key]


def width_of(value: str, size: float, bold: bool = False, face: str = 'sans') -> float:
    """The advance width of ``value`` in points, from the bundled font's metrics."""
    return font(face, bold, 100).getlength(value) * size / 100


# --------------------------------------------------------------------------- the page model
@dataclass
class Sheet:
    width: float
    height: float
    paper: tuple = (252, 252, 250)
    ops: list = field(default_factory=list)

    def text(self, x, y, value, size=9.0, bold=False, align='left', face='sans', ink=INK, jitter=None):
        """Draw ``value`` with the top of its em box at ``y`` (the baseline is 0.8 em lower). ``jitter`` is a
        seed: each letter then moves a little, as handwriting does."""
        value = str(value)
        width = width_of(value, size, bold, face)
        x = x - width if align == 'right' else x - width / 2 if align == 'center' else x
        self.ops.append(('text', x, y, value, size, bold, face, tuple(ink), jitter))
        return width

    def line(self, x1, y1, x2, y2, width=0.6, ink=INK):
        self.ops.append(('line', x1, y1, x2, y2, width, tuple(ink)))

    def box(self, x, y, w, h, fill=None, stroke=INK, width=0.6):
        self.ops.append(('box', x, y, w, h, None if fill is None else tuple(fill),
                         None if stroke is None else tuple(stroke), width))

    def qr(self, x, y, size, payload):
        """A QR code for ``payload``, ``size`` points wide including a four-module quiet zone."""
        from ai.synthetic.world.styles.qr import encode

        modules = encode(payload)
        step = size / (len(modules) + 8)
        self.box(x, y, size, size, fill=(255, 255, 255), stroke=None)
        for row, cells in enumerate(modules):
            column = 0
            while column < len(cells):
                if cells[column]:
                    end = column
                    while end < len(cells) and cells[end]:
                        end += 1
                    self.box(x + (column + 4) * step, y + (row + 4) * step, (end - column) * step, step,
                             fill=(0, 0, 0), stroke=None)
                    column = end
                else:
                    column += 1
        return modules

    def texts(self) -> list[str]:
        """Every string drawn on the page, in drawing order."""
        return [op[3] for op in self.ops if op[0] == 'text']

    def pdf(self) -> bytes:
        """A one-page colour PDF with a real text layer (Helvetica), written the same zero-dependency way as
        ``paper.Canvas.pdf`` (which draws in grey only). Only for Latin text in the sans face."""
        def rgb(colour):
            return ' '.join(f'{channel / 255:.3f}' for channel in colour)

        def escape(value):
            return value.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')

        stream = []
        for op in self.ops:
            if op[0] == 'text':
                _, x, y, value, size, bold, face, ink, _ = op
                if face != 'sans':
                    raise ValueError(f'A PDF page prints only the sans face, not {face}')
                try:
                    value.encode('cp1252')
                except UnicodeEncodeError as error:
                    raise ValueError('A PDF page prints Latin text only; draw this page as an image') from error
                stream.append(f'{rgb(ink)} rg BT /F{2 if bold else 1} {size:g} Tf '
                              f'{x:.2f} {self.height - y - 0.8 * size:.2f} Td ({escape(value)}) Tj ET')
            elif op[0] == 'line':
                _, x1, y1, x2, y2, width, ink = op
                stream.append(f'{rgb(ink)} RG {width:g} w {x1:.2f} {self.height - y1:.2f} m '
                              f'{x2:.2f} {self.height - y2:.2f} l S')
            else:
                _, x, y, w, h, fill, stroke, width = op
                corner = f'{x:.2f} {self.height - y - h:.2f} {w:.2f} {h:.2f} re'
                if fill is not None:
                    stream.append(f'{rgb(fill)} rg {corner} f')
                if stroke is not None:
                    stream.append(f'{rgb(stroke)} RG {width:g} w {corner} S')
        data = ('\n'.join(stream) + '\n').encode('cp1252')
        objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
                   (f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.width:g} {self.height:g}] '
                    '/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>').encode(),
                   b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
                   b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
                   f'<< /Length {len(data)} >>\nstream\n'.encode() + data + b'\nendstream']
        out, offsets = b'%PDF-1.4\n', []
        for number, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += f'{number} 0 obj\n'.encode() + body + b'\nendobj\n'
        xref = len(out)
        out += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode()
        out += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets)
        return out + f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()

    def image(self, scale: float = 150 / 72):
        """The page as a PIL image, ``scale`` pixels per point (150 dpi by default)."""
        from PIL import Image, ImageDraw

        picture = Image.new('RGB', (round(self.width * scale), round(self.height * scale)), self.paper)
        draw = ImageDraw.Draw(picture)
        for op in self.ops:
            if op[0] == 'text':
                _, x, y, value, size, bold, face, ink, jitter = op
                typeface = font(face, bold and face not in STROKE_BOLD, size * scale)
                stroke = max(1, round(size * scale / 28)) if bold and face in STROKE_BOLD else 0
                baseline = (y + 0.8 * size) * scale
                if jitter is None:
                    draw.text((x * scale, baseline), value, font=typeface, fill=ink, anchor='ls',
                              stroke_width=stroke, stroke_fill=ink)
                    continue
                rng = stable('hand', jitter, value, round(x, 1), round(y, 1))
                cursor = x * scale
                drift = 0.0
                for char in value:
                    drift = max(-0.06, min(0.06, drift + rng.uniform(-0.025, 0.025)))
                    draw.text((cursor, baseline + drift * size * scale), char, font=typeface, fill=ink, anchor='ls',
                              stroke_width=stroke, stroke_fill=ink)
                    cursor += typeface.getlength(char) * rng.uniform(0.96, 1.06)
            elif op[0] == 'line':
                _, x1, y1, x2, y2, width, ink = op
                draw.line((x1 * scale, y1 * scale, x2 * scale, y2 * scale), fill=ink, width=max(1, round(width * scale)))
            else:
                _, x, y, w, h, fill, stroke, width = op
                draw.rectangle((round(x * scale), round(y * scale), round((x + w) * scale) - (0 if stroke else 1),
                                round((y + h) * scale) - (0 if stroke else 1)),
                               fill=fill, outline=stroke, width=max(1, round(width * scale)) if stroke else 0)
        return picture


@dataclass(frozen=True)
class Rendered:
    """A rendered document: the file's bytes and what the page prints."""
    style: str
    finish: str  # clean | scan | photo | faded | skewed
    file_format: str  # pdf | jpg | png
    data: bytes
    width: float
    height: float
    units: str  # pdf_point | pixel
    texts: tuple[str, ...]

    @property
    def suffix(self) -> str:
        return '.' + self.file_format


def png(picture) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, 'PNG', optimize=True)
    return buffer.getvalue()


def finished(style: str, sheet: Sheet, finish: str, seed: int, scale: float = 150 / 72) -> Rendered:
    """Turn a drawn sheet into a file: ``clean`` is a text PDF when the sheet allows it and a PNG otherwise;
    ``scan``, ``photo``, ``faded`` and ``skewed`` are JPEGs made with the effects in ``ai/synthetic/paper.py``."""
    from ai.synthetic import paper

    texts = tuple(sheet.texts())
    if finish == 'clean':
        try:
            data = sheet.pdf()
        except ValueError:
            picture = sheet.image(scale)
            return Rendered(style, finish, 'png', png(picture), picture.width, picture.height, 'pixel', texts)
        return Rendered(style, finish, 'pdf', data, sheet.width, sheet.height, 'pdf_point', texts)
    picture = sheet.image(scale)
    if finish == 'scan':
        picture = paper.scan(picture, seed, angle=stable('scan', seed).uniform(-1.6, 1.6))
    elif finish == 'photo':
        picture = paper.photo(picture, seed)
    elif finish == 'faded':
        picture = paper.photo(paper.fade(picture, seed), seed)
    elif finish == 'skewed':
        picture = paper.skew(picture, seed)
    else:
        raise ValueError(f'Unknown finish {finish!r}')
    data = paper.jpeg(picture, quality=82)
    return Rendered(style, finish, 'jpg', data, picture.width, picture.height, 'pixel', texts)


def sample_mark(sheet: Sheet, x: float, y: float, language: str = 'en', size: float = 13):
    """The SAMPLE stamp every page carries: a framed word in a corner. Malay and Chinese pages add their own
    word for it."""
    label = SAMPLE if language == 'en' else f'{SAMPLE} {word("sample", language)}'
    width = width_of(label, size, True)
    sheet.box(x - width - 10, y, width + 10, size + 8, fill=None, stroke=(170, 40, 40), width=1.4)
    sheet.text(x - 5, y + 4, label, size, bold=True, align='right', ink=(170, 40, 40))


# --------------------------------------------------------------------------- labels
class LabelView:
    """Read access to a DATA-01 world label: field values, printed forms and line rows."""

    def __init__(self, label):
        from ai.evaluation.world_truth import WorldLabel

        self.label = label if isinstance(label, WorldLabel) else WorldLabel.model_validate(label)
        if self.label.item_kind == 'bank_line':
            raise ValueError('A bank line is not a document; DATA-04 writes statements')
        self.fields = {cell.field_key: cell for cell in self.label.fields if cell.label_state == 'PRESENT'}
        rows = self.label.line_items.rows if self.label.line_items else []
        self.rows = [{cell.field_key: cell for cell in row.cells} for row in rows]

    @property
    def item_id(self) -> str:
        return self.label.item_id

    @property
    def document_type(self) -> str:
        return self.label.document_type or ''

    def has(self, key: str) -> bool:
        return key in self.fields

    def value(self, key: str, default=None):
        cell = self.fields.get(key)
        return default if cell is None else cell.normalized_value

    def shown(self, key: str, default: str = '') -> str:
        cell = self.fields.get(key)
        return default if cell is None else (cell.printed_text or str(cell.normalized_value))

    def lines(self, key: str) -> list[str]:
        """A multi-line value (an address) as its printed lines."""
        cell = self.fields.get(key)
        return [] if cell is None else str(cell.normalized_value).split('\n')

    def require(self, *keys: str) -> None:
        missing = [key for key in keys if key not in self.fields]
        if missing:
            raise ValueError(f'{self.item_id}: the label has no {", ".join(missing)}')

    @staticmethod
    def row_value(row: dict, key: str, default=None):
        cell = row.get(key)
        return default if cell is None else cell.normalized_value


def _annotation(reference: str) -> dict:
    return {'source_kind': 'SYNTHETIC_FIXTURE', 'source_reference': reference, 'revision': GENERATOR,
            'verification_state': 'SCHEMA_TEST_ONLY', 'annotator_id': None, 'verifier_id': None,
            'verified_at': None, 'notes': None}


NOT_PRINTED = ''


def gold(key: str, value: str, printed: str | None, reference: str) -> dict:
    """One PRESENT ground-truth label: the normalized value and the text the page prints for it. ``printed``
    defaults to the value itself (an address keeps its printed line breaks); ``NOT_PRINTED`` marks a value the
    page carries only in another form, such as the QR payload."""
    from ai.evaluation.field_dictionary import FIELDS

    printed = value if printed is None else (printed or None)
    return {'field_key': key, 'value_type': FIELDS[key]['value_type'], 'label_state': 'PRESENT', 'value': value,
            'printed_text': printed, 'normalized_value': value,
            'evidence': [{'page': 1, 'source_reference': reference, 'printed_text': printed, 'bbox': None,
                          'coordinate_convention': None, 'coordinate_units': None, 'page_width': None,
                          'page_height': None}],
            'candidates': [], 'annotation': _annotation(reference)}


def _address(text: str) -> str:
    """A DATA-02 postal address (one line, commas) as the lines a letterhead prints."""
    parts = [part.strip() for part in text.split(',')]
    if len(parts) >= 3:
        return '\n'.join([parts[0] + ', ' + parts[1], ', '.join(parts[2:])])
    return '\n'.join(parts)


def tax_rate(code: str) -> Decimal:
    from ai.synthetic.world.profiles import TAX_CODES

    return TAX_CODES[code][1] * 100


def tax_kind(rate: Decimal) -> str:
    """``service`` for the service tax rates (8%, 6%), ``sales`` for the sales tax rates (10%, 5%) [156]."""
    if rate in (Decimal(8), Decimal(6)):
        return 'service'
    if rate in (Decimal(10), Decimal(5)):
        return 'sales'
    if rate == 0:
        return 'none'
    raise ValueError(f'No SST rate of {rate}%')


def einvoice_identity(item_id: str, issued: str) -> dict:
    """The identifier, validation date and time and QR payload an e-Invoice of ``item_id`` prints.

    Fixed by the item id, so a label and its page always agree. The identifier is 26 upper-case letters and
    digits; the QR points at the reserved ``.example`` domain, never at a real validation portal.
    """
    digest = hashlib.sha256(f'einvoice:{item_id}'.encode()).digest()
    uuid = base64.b32encode(digest).decode('ascii')[:26].replace('=', 'Z')
    rng = random.Random(int.from_bytes(digest[8:16], 'big'))
    validated = datetime.fromisoformat(issued) + timedelta(hours=rng.randint(9, 17), minutes=rng.randint(0, 59),
                                                           seconds=rng.randint(0, 59))
    return {'uuid': uuid, 'validated': validated.strftime('%d/%m/%Y %H:%M:%S'), 'qr': EINVOICE_HOST + uuid}


def _route(item_kind: str) -> list[dict]:
    # The lane each kind of item would take when nothing is wrong with it. Labels made here are for rendering
    # and for the reading measure; DATA-04 writes the edge cases and their routes.
    lane = {'supplier_bill': 'bill.prepare', 'receipt': 'receipt.small', 'sales_invoice': 'reminder.friendly'}
    return [{'lane': lane[item_kind], 'passes': True, 'failing_facts': []}]


def label_for_document(doc, books, *, einvoice: bool = False) -> dict:
    """The DATA-01 world label of a DATA-02 world document: the fields its page prints, in the ground-truth
    format, with its line rows. ``einvoice`` adds the identifier, validation time and QR payload.

    Supplier bills and sales invoices are ``invoice`` documents, receipts ``receipt`` documents. A credit note
    needs its original invoice: use ``credit_note_for``."""
    if doc.kind == 'credit_note':
        raise ValueError(f'{doc.item_id}: a credit note label needs its original invoice; use credit_note_for')
    contact = next(c for c in books.contacts if c.slot == doc.contact)
    me = books.identity
    reference = f'ai/synthetic/world/styles#{doc.item_id}'
    fields: list[dict] = []

    def add(key, value, printed=None):
        fields.append(gold(key, value, printed, f'{reference}/{key}'))

    if doc.kind == 'receipt':
        document_type = 'receipt'
        add('merchant_name', contact.name)
        add('merchant_address', _address(contact.postal_address))
        add('receipt_number', doc.number)
        add('transaction_date', doc.issued, dmy(doc.issued))
    else:
        document_type = 'invoice'
        if doc.kind == 'supplier_bill':
            seller = {'name': contact.name, 'address': contact.postal_address, 'ssm': contact.ssm,
                      'tin': contact.tin, 'sst': contact.sst}
            buyer = {'name': me['name'], 'address': me['postal_address'], 'tin': me['tin']}
        else:
            seller = {'name': me['name'], 'address': me['postal_address'], 'ssm': me['ssm'], 'tin': me['tin'],
                      'sst': me['sst'] if doc.tax else None}
            buyer = {'name': contact.name, 'address': contact.postal_address, 'tin': contact.tin}
        add('supplier_name', seller['name'])
        add('supplier_address', _address(seller['address']))
        add('supplier_registration_id', seller['ssm'])
        add('supplier_tin', seller['tin'])
        if seller['sst']:
            add('supplier_sst_id', seller['sst'])
        add('customer_name', buyer['name'])
        add('customer_address', _address(buyer['address']))
        add('customer_tin', buyer['tin'])
        add('invoice_number', doc.number)
        add('invoice_date', doc.issued, dmy(doc.issued))
        if doc.due != doc.issued:
            add('due_date', doc.due, dmy(doc.due))
            add('payment_terms', f'{(date.fromisoformat(doc.due) - date.fromisoformat(doc.issued)).days} days')
        if doc.pay_to is not None:
            add('payment_bank_name', doc.pay_to.bank)
            add('payment_account_number', doc.pay_to.number)
        if einvoice:
            identity = einvoice_identity(doc.item_id, doc.issued)
            add('myinvois_uuid', identity['uuid'])
            add('myinvois_validation_datetime', identity['validated'])
            add('myinvois_qr_payload', identity['qr'], NOT_PRINTED)  # only inside the QR code
    add('currency', 'MYR', 'RM')
    if doc.tax:
        add('subtotal', format(doc.subtotal, 'f'), money(doc.subtotal))
        add('tax', format(doc.tax, 'f'), money(doc.tax))
    add('total', format(doc.total, 'f'), money(doc.total))
    rows = _rows(doc.item_id, doc.lines, reference)
    item_kind = doc.item_kind
    return {'item_id': doc.item_id, 'item_kind': item_kind, 'company': doc.company, 'document_type': document_type,
            'fields': fields, 'line_items': rows, 'repeated_groups': [], 'bank_line': None,
            'supplier': contact.slot if item_kind in ('supplier_bill', 'receipt') else None,
            'customer': contact.slot if item_kind == 'sales_invoice' else None,
            'account': doc.lines[0].account if item_kind in ('supplier_bill', 'receipt') else None,
            'routes': _route(item_kind), 'flags': [], 'matches': [], 'note': f'Rendered from {doc.item_id}'}


def _rows(item_id: str, lines, reference: str) -> dict:
    rows = []
    for order, line in enumerate(lines, 1):
        where = f'{reference}/line/{order}'
        cells = [gold('description', line.description, None, where),
                 gold('quantity', format(line.quantity.normalize(), 'f'), None, where),
                 gold('unit_price', format(line.unit_price, 'f'), money(line.unit_price), where),
                 gold('line_total', format(line.net, 'f'), money(line.net), where)]
        rate = tax_rate(line.tax_code)
        if rate:
            cells.append(gold('line_tax_rate', format(rate.normalize(), 'f'), f'{rate.normalize()}%', where))
            cells.append(gold('line_tax', format(line.tax, 'f'), money(line.tax), where))
        rows.append({'row_id': f'{item_id}-l{order}', 'printed_order': order, 'page': 1, 'row_evidence': None,
                     'cells': cells})
    return {'status': 'LABELLED_ROWS', 'row_coverage': 'COMPLETE',
            'annotation': _annotation(f'ai/synthetic/world/styles#{item_id}/line_items'), 'rows': rows}


CREDIT_REASONS = ('Goods returned: damaged in delivery', 'Overcharged on the original invoice',
                  'Goods returned: wrong item supplied', 'Short delivery against the original invoice',
                  'Price adjustment agreed with the buyer')


def credit_note_for(bill, books, seed: int = 0) -> dict:
    """A labelled credit note that the supplier of world bill ``bill`` issues against it: part of one or two of
    its lines comes back, with the bill's printed tax rate. Its item id is the bill's with ``-cn``.

    Credit notes made here are labelled documents for rendering and the reading measure; they are not entries
    in the DATA-02 books."""
    from ai.synthetic.world.books import Line

    if bill.kind != 'supplier_bill':
        raise ValueError(f'{bill.item_id}: credit notes are drawn against supplier bills')
    rng = stable('credit-note', seed, bill.item_id)
    contact = next(c for c in books.contacts if c.slot == bill.contact)
    lines = []
    for line in rng.sample(list(bill.lines), min(len(bill.lines), rng.randint(1, 2))):
        whole = line.quantity == line.quantity.to_integral_value() and line.quantity > 1
        quantity = Decimal(rng.randint(1, int(line.quantity) - 1)) if whole else line.quantity
        share = Decimal(1) if whole else Decimal(rng.randint(10, 40)) / 100
        price = (line.unit_price * share).quantize(Decimal('0.01'))
        net = (quantity * price).quantize(Decimal('0.01'))
        tax = (net * tax_rate(line.tax_code) / 100).quantize(Decimal('0.01'))
        lines.append(Line(line.description, quantity, price, net, line.tax_code, tax, line.account))
    issued = min(date.fromisoformat(bill.issued) + timedelta(days=rng.randint(3, 20)),
                 date.fromisoformat(bill.due))
    number = f'CN-{bill.number.split("-")[0]}-{rng.randint(100, 999)}'
    reason = rng.choice(CREDIT_REASONS)
    me = books.identity
    item_id = f'{bill.item_id}-cn'
    reference = f'ai/synthetic/world/styles#{item_id}'
    subtotal = sum((line.net for line in lines), Decimal(0))
    tax = sum((line.tax for line in lines), Decimal(0))
    fields = [
        gold('credit_note_number', number, None, f'{reference}/credit_note_number'),
        gold('invoice_date', issued.isoformat(), issued.strftime('%d/%m/%Y'), f'{reference}/invoice_date'),
        gold('original_invoice_number', bill.number, None, f'{reference}/original_invoice_number'),
        gold('note_reason', reason, None, f'{reference}/note_reason'),
        gold('supplier_name', contact.name, None, f'{reference}/supplier_name'),
        gold('supplier_address', _address(contact.postal_address), None, f'{reference}/supplier_address'),
        gold('supplier_registration_id', contact.ssm, None, f'{reference}/supplier_registration_id'),
        gold('supplier_tin', contact.tin, None, f'{reference}/supplier_tin'),
        gold('customer_name', me['name'], None, f'{reference}/customer_name'),
        gold('customer_address', _address(me['postal_address']), None, f'{reference}/customer_address'),
        gold('currency', 'MYR', 'RM', f'{reference}/currency'),
        gold('subtotal', format(subtotal, 'f'), money(subtotal), f'{reference}/subtotal'),
        gold('total', format(subtotal + tax, 'f'), money(subtotal + tax), f'{reference}/total'),
    ]
    if tax:  # an untaxed note prints no tax row, so it has no tax label
        fields.insert(-1, gold('tax', format(tax, 'f'), money(tax), f'{reference}/tax'))
    if contact.sst:
        fields.insert(8, gold('supplier_sst_id', contact.sst, None, f'{reference}/supplier_sst_id'))
    note = f'Credit note against {bill.item_id} dated {bill.issued}'
    return {'item_id': item_id, 'item_kind': 'supplier_bill', 'company': bill.company, 'document_type': 'invoice',
            'fields': fields, 'line_items': _rows(item_id, lines, reference), 'repeated_groups': [],
            'bank_line': None, 'supplier': contact.slot, 'customer': None, 'account': bill.lines[0].account,
            'routes': _route('supplier_bill'), 'flags': [], 'matches': [], 'note': note}


def original_date(label: LabelView) -> str | None:
    """The original invoice's date, kept in a credit note label's note (the field dictionary has no key for
    it): ``Credit note against co3-bill-0012 dated 2026-06-14``."""
    note = label.label.note or ''
    marker = ' dated '
    return note.rsplit(marker, 1)[1] if marker in note else None
