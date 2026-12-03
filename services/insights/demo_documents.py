"""Realistic pages for the AI demo cases and the close demo cases (fictional suppliers, KNT as the buyer).

`render_bill(bill)` returns the JPEG stored for a seeded case (services/insights/demo_cases.py and
services/close/demo_cases.py), and scripts/reimage_demo_cases.py uses the same function to replace the images of cases
that are already seeded. Each supplier has its own letterhead and layout, and the cases mix formats as real mail does:
crisp e-mailed bills, photocopier scans and a phone photo of a small contractor's invoice book.

The printed values are the case's values and nothing else: the number, the dates, the bill-to company, the bank
account (Seladah's ...2093 on the old bills and ...4417 on BL-0098) and the totals. The item rows under each bill add up
to the case total and the tax line is printed as 0.00, matching the stored subtotal / tax / total. Tax is typed as the
supplier would print it; nothing here calculates tax. A tiny "Specimen document" line in the footer keeps a printout
from being mistaken for a real invoice. All names, addresses and registration numbers are invented.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ai.synthetic.knt_pack import COMPANY
from ai.synthetic.paper import Canvas, jpeg, photo_of_receipt, scan

SPECIMEN = 'Specimen document · AccordAI demo'
D = Decimal


@dataclass(frozen=True)
class Supplier:
    name: str
    tagline: str
    address: tuple[str, ...]
    phone: str
    registration: str
    tin: str
    terms_days: int
    bank: tuple[str, str] | None  # used when the case itself has no account
    date_format: str = '%d %b %Y'
    monogram: str = ''
    sst: str = ''  # an SST-registered supplier prints its SST number and a "TAX INVOICE"
    notes: tuple[str, ...] = ('This is a computer-generated invoice. No signature is required.',)


SUPPLIERS = {
    'Seladah Utilities Sdn Bhd': Supplier(
        'Seladah Utilities Sdn Bhd', 'Water supply and sewerage services',
        ('Lot 3412, Jalan Seladah Jaya 2, Seladah Commercial Centre', '93250 Kuching, Sarawak'),
        'Tel: 082-366 418   Fax: 082-366 419', 'Co. Reg. No.: 201801029384 (1287654-W)', 'TIN: C2581047320',
        14, None, monogram='SU', notes=(
            'Payment is due within 14 days of the bill date. Please quote the bill number when paying.',
            'Late payment may attract a surcharge and supply may be suspended after a final notice.',
            'This is a computer-generated bill. No signature is required.')),
    'Hup Seng Stationery Sdn Bhd': Supplier(
        'Hup Seng Stationery Sdn Bhd', 'Office stationery, printing consumables and supplies',
        ('Sublot 14, Lorong Stutong Jaya 5, Stutong Commercial Centre', '93350 Kuching, Sarawak'),
        'Tel: 082-457 220   Fax: 082-457 221', 'Co. Reg. No.: 200901017745 (858112-A)', 'TIN: C1873320915',
        30, ('Hong Leong Bank Berhad', '2280 0114 6631'), date_format='%d/%m/%Y', monogram='HS', notes=(
            'Cheques should be crossed and made payable to Hup Seng Stationery Sdn Bhd.',
            'Goods sold are not returnable. Any discrepancy must be reported within 7 days of delivery.',
            'E. & O.E.')),
    'Pakar Aircond Services': Supplier(
        'Pakar Aircond Services', 'Air-conditioner installation, servicing and repair',
        ('No. 6, Lorong Batu Kawa Jaya 2B', '93250 Kuching, Sarawak'),
        'Tel / WhatsApp: 019-886 4102', 'Reg. No.: 202203158841 (SA0214577-M)', 'TIN: IG24518830070',
        7, ('Malayan Banking Berhad', '5112 4508 7731'), date_format='%d/%m/%Y'),
    'Kenyalang Cleaning Services': Supplier(
        'Kenyalang Cleaning Services', 'Commercial cleaning and janitorial services',
        ('Lot 506, Jalan Kenyalang Utama 4, Kenyalang Commercial Park', '93300 Kuching, Sarawak'),
        'Tel: 082-412 776   H/P: 012-859 3302', 'Reg. No.: 201903211876 (SA0187233-T)', 'TIN: IG19077421050',
        30, ('RHB Bank Berhad', '2120 3000 4418 9'), date_format='%d-%m-%Y', monogram='KC', notes=(
            'Services are billed monthly in arrears as per the service contract.',
            'Please notify us in writing within 7 days of any query on this invoice.',
            'This is a computer-generated invoice. No signature is required.')),
}


@dataclass(frozen=True)
class Item:
    text: str
    quantity: Decimal
    unit: str
    price: Decimal

    @property
    def amount(self) -> Decimal:
        return (self.quantity * self.price).quantize(D('0.01'))


@dataclass(frozen=True)
class Case:
    style: str  # clean | scan | photo
    items: tuple[Item, ...]
    extra: dict = field(default_factory=dict)
    tax_label: str = 'Tax'
    tax: Decimal = D('0.00')  # typed exactly as the supplier prints it; never calculated here

    @property
    def subtotal(self) -> Decimal:
        return sum((item.amount for item in self.items), D('0'))


def _water(consumption: int, water: str, previous: int) -> tuple[tuple[Item, ...], dict]:
    return ((Item(f'Water supply, {consumption} m³', D(1), 'month', D(water)),
             Item('Sewerage charge (commercial, flat rate)', D(1), 'month', D('117.00'))),
            {'meter': ('MTR-0418836', previous, previous + consumption), 'account': '30-118842-6'})


def _cleaning(visits: int, consumables: str) -> tuple[Item, ...]:
    return (Item('Daily office cleaning, Mon - Sat', D(visits), 'visit', D('15.00')),
            Item('Washroom consumables refill', D(1), 'lot', D(consumables)))


_PAPER = (Item('A4 copier paper 80gsm', D(30), 'ream', D('13.90')),
          Item('Laser toner cartridge, black', D(3), 'pc', D('289.20')))
CASES = {
    'sel-aug': Case('clean', *_water(88, '338.80', 4512)),
    'sel-sep': Case('scan', *_water(92, '354.10', 4600)),
    'sel-oct': Case('clean', *_water(90, '345.35', 4692)),
    'sel-nov': Case('clean', *_water(90, '345.00', 4782)),
    'hs-1': Case('clean', _PAPER, {'ref': 'PO-KNT-2611-031', 'do': 'DO-HS-26-0884'}),
    'hs-2': Case('scan', _PAPER, {'ref': 'PO-KNT-2611-031', 'do': 'DO-HS-26-0884'}),
    'pk-1': Case('photo', (Item('Chemical wash, 1.5 hp wall-mounted unit', D(4), 'unit', D('95.00')),),
                 {'site': 'KNT office, 1st floor'}),
    'pk-2': Case('photo', (Item('R32 gas top-up incl. leak check, 1.0 hp', D(1), 'unit', D('180.00')),
                           Item('Transport and labour', D(1), 'trip', D('65.50'))), {'site': 'KNT store room'}),
    'ken-aug': Case('scan', _cleaning(26, '65.00'), {'contract': 'KCS/CT/2025/118'}),
    'ken-sep': Case('clean', _cleaning(26, '70.00'), {'contract': 'KCS/CT/2025/118'}),
    'ken-oct': Case('scan', _cleaning(27, '60.00'), {'contract': 'KCS/CT/2025/118'}),
}
MONTHS = {name: number for number, name in enumerate(
    'January February March April May June July August September October November December'.split(), 1)}


def case_for(bill) -> Case:
    """The case's layout data; an unknown bill gets a plain one-line invoice (so a new case still renders)."""
    return CASES.get(bill.key) or Case('clean', (Item(bill.description, D(1), 'lot', bill.total),))


def supplier_for(bill) -> Supplier:
    return SUPPLIERS.get(bill.supplier) or Supplier(
        bill.supplier, '', ('Kuching, Sarawak',), '', '', '', 30, None)


def supplier_from_contact(code: str, **overrides) -> Supplier:
    """A KNT pack contact (ai/synthetic/knt_pack.py CONTACTS) as a letterhead, so the Inbox can match the supplier."""
    from ai.synthetic.knt_pack import CONTACTS, contact_header

    _, name, _, street = CONTACTS[code]
    head = contact_header(code)
    values = dict(name=name, tagline=head.category, address=(street, f'{head.postcode} {head.city}, Sarawak'),
                  phone=f'Tel: {head.phone}', registration=f'Co. Reg. No.: {head.ssm}', tin=f'TIN: {head.tin}',
                  terms_days=head.terms, bank=None, sst=head.sst)
    values.update(overrides)
    return Supplier(**values)


def check(bill, case: Case | None = None) -> list[str]:
    """Why the printed page would not agree with the stored values (empty when it does)."""
    case = case or case_for(bill)
    problems = []
    if case.subtotal + case.tax != bill.total:
        problems.append(f'{bill.key}: items {case.subtotal} + tax {case.tax} != the case total {bill.total}')
    return problems


def amount_in_words(amount: Decimal) -> str:
    ones = ('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen '
            'seventeen eighteen nineteen').split()
    tens = '_ _ twenty thirty forty fifty sixty seventy eighty ninety'.split()

    def below_thousand(n):
        parts = []
        if n >= 100:
            parts.append(ones[n // 100] + ' hundred')
            n %= 100
        if n >= 20:
            parts.append(tens[n // 10] + ('-' + ones[n % 10] if n % 10 else ''))
        elif n or not parts:
            parts.append(ones[n])
        return ' '.join(parts)

    ringgit, sen = int(amount), int((amount - int(amount)) * 100)
    text = below_thousand(ringgit % 1000)
    if ringgit >= 1000:
        text = below_thousand(ringgit // 1000) + ' thousand' + (' ' + text if ringgit % 1000 else '')
    text = f'Ringgit Malaysia {text} and {below_thousand(sen)} sen only' if sen else f'Ringgit Malaysia {text} only'
    return text[0].upper() + text[1:]


def money(value) -> str:
    return f'{D(value):,.2f}'


def _qty(value: Decimal) -> str:
    return f'{value:g}'


def _period(description: str, issued: date) -> str:
    """'Water and sewerage, October' billed in November -> '1 Oct 2026 - 31 Oct 2026'."""
    month = MONTHS.get(description.rsplit(', ', 1)[-1].strip())
    if not month:
        return ''
    year = issued.year if month <= issued.month else issued.year - 1
    first = date(year, month, 1)
    last = (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1))
    return f'{first.day} {first:%b %Y} - {last.day} {last:%b %Y}'


# --------------------------------------------------------------------------- A4 layout (utility bill, invoices)
def _logo(page: Canvas, x: float, y: float, seed: str):
    """A plain geometric logo mark. No letters: OCR would read them into the supplier's name."""
    page.box(x, y, 46, 46, fill=0.22, stroke=None)
    variant = sum(map(ord, seed)) % 3
    if variant == 0:  # three rising bars
        for number in range(3):
            page.box(x + 9 + number * 10, y + 30 - number * 8, 7, 9 + number * 8, fill=1.0, stroke=None)
    elif variant == 1:  # a framed square
        page.box(x + 10, y + 10, 26, 26, fill=None, stroke=1.0, width=3)
        page.box(x + 19, y + 19, 8, 8, fill=1.0, stroke=None)
    else:  # two offset blocks
        page.box(x + 9, y + 9, 17, 17, fill=1.0, stroke=None)
        page.box(x + 20, y + 20, 17, 17, fill=0.6, stroke=None)


def _letterhead(page: Canvas, supplier: Supplier, title: str):
    x = 40
    if supplier.monogram:
        _logo(page, 40, 34, supplier.monogram)
        x = 98
    page.text(x, 34, supplier.name, 15, bold=True)
    page.text(x, 52, supplier.tagline, 8.5, grey=0.35)
    for number, line in enumerate(supplier.address):
        page.text(x, 64 + number * 11, line, 8.5)
    y = 64 + len(supplier.address) * 11
    page.text(x, y, supplier.phone, 8.5)
    sst = f'   SST No.: {supplier.sst}' if supplier.sst else ''
    page.text(x, y + 11, f'{supplier.registration}   {supplier.tin}{sst}', 8.5)
    page.text(555, 36, title, 20, bold=True, align='right')
    page.line(40, 112, 555, 112, 1.4, 0.15)


def _bill_to(page: Canvas, y: float, label='BILL TO'):
    page.text(40, y, label, 8, bold=True, grey=0.35)
    page.text(40, y + 12, COMPANY['name'], 10, bold=True)
    street, _, town = COMPANY['address'].partition(', 93')
    page.text(40, y + 25, street, 9)
    page.text(40, y + 36, '93' + town if town else '', 9)
    page.text(40, y + 47, f'Co. Reg. No.: {COMPANY["ssm"]}   TIN: {COMPANY["tin"]}', 8.5)
    page.text(40, y + 58, 'Attn: Accounts Department', 8.5, grey=0.3)


def _labels(page: Canvas, y: float, labels, bold=()):
    for number, (label, value) in enumerate(labels):
        page.text(350, y + number * 13.5, label, 9, grey=0.35)
        page.text(440, y + number * 13.5, value, 9, bold=label in bold)


def _items(page: Canvas, bill, items, y: float) -> float:
    columns = (('No.', 44, 'left'), ('Description', 66, 'left'), ('Qty', 380, 'right'), ('UOM', 390, 'left'),
               ('Unit price', 482, 'right'), ('Amount (RM)', 551, 'right'))
    page.box(40, y, 515, 18, fill=0.88, stroke=None)
    for label, x, align in columns:
        page.text(x, y + 4.5, label, 8.5, bold=True, align=align)
    y += 24
    if bill.description:  # the case's stored line, as a heading over its item rows
        page.text(44, y, '1', 9)
        page.text(66, y, bill.description, 9, bold=True)
        y += 14
    for number, item in enumerate(items, 1):
        if not bill.description:
            page.text(44, y, str(number), 9)
        page.text(74 if bill.description else 66, y, item.text, 9)
        page.text(380, y, _qty(item.quantity), 9, align='right')
        page.text(390, y, item.unit, 9)
        page.text(482, y, money(item.price), 9, align='right')
        page.text(551, y, money(item.amount), 9, align='right')
        y += 14
    y += 40
    page.line(40, y, 555, y, 0.6, 0.3)
    return y + 8


def _totals(page: Canvas, case: Case, total: Decimal, y: float) -> float:
    rows = (('Subtotal', case.subtotal), (case.tax_label, case.tax), ('Rounding', D('0.00')))
    for number, (label, value) in enumerate(rows):
        page.text(470, y + number * 14, label, 9.5, align='right')
        page.text(551, y + number * 14, money(value), 9.5, align='right')
    page.line(360, y + 44, 555, y + 44, 0.6)
    page.text(470, y + 50, 'TOTAL (RM)', 11, bold=True, align='right')
    page.text(551, y + 50, money(total), 11, bold=True, align='right')
    page.line(360, y + 66, 555, y + 66, 0.6)
    page.line(360, y + 68, 555, y + 68, 0.6)
    page.text(40, y, 'Amount in words:', 8.5, bold=True)
    page.text(40, y + 12, amount_in_words(total), 8.5)
    return y + 84


def _payment(page: Canvas, supplier: Supplier, bank: tuple[str, str] | None, reference: str, y: float,
             note: str = ''):
    if not bank:
        return
    page.box(40, y, 300, 74 + (12 if note else 0), fill=0.96, stroke=0.6)
    page.text(50, y + 8, 'PAYMENT DETAILS', 8, bold=True, grey=0.3)
    rows = [('Bank', bank[0]), ('Account name', supplier.name), ('Account no.', bank[1]), ('Reference', reference)]
    for number, (label, value) in enumerate(rows):
        page.text(50, y + 21 + number * 12, label, 8.5, grey=0.35)
        page.text(120, y + 21 + number * 12, value, 8.5, bold=label == 'Account no.')
    if note:
        page.text(50, y + 71, note, 7.8, bold=True)


def _footer(page: Canvas, supplier: Supplier):
    for number, line in enumerate(supplier.notes):
        page.text(40, 752 + number * 11, line, 7.8, grey=0.3)
    page.line(40, 790, 555, 790, 0.5, 0.6)
    page.text(297.5, 796, f'{supplier.name}  ·  {supplier.registration.split(": ", 1)[-1]}', 7.5,
              align='center', grey=0.4)
    page.text(555, 818, SPECIMEN, 5.5, align='right', grey=0.55)


def _dashed(page: Canvas, y: float, x1=40, x2=555):
    x = x1
    while x < x2:
        page.line(x, y, min(x + 4, x2), y, 0.5, 0.45)
        x += 7


def _counterfoil(page: Canvas, supplier: Supplier, bill, case: Case, due: date):
    """The tear-off payment slip at the foot of a utility bill."""
    _dashed(page, 628)
    page.text(297.5, 632, 'Please detach and return this portion with your payment', 7, align='center', grey=0.4)
    page.text(40, 650, 'PAYMENT SLIP', 9, bold=True)
    page.text(40, 662, supplier.name, 8.5)
    rows = (('Account no.', case.extra['account']), ('Bill no.', bill.number), ('Customer', COMPANY['name']))
    for number, (label, value) in enumerate(rows):
        page.text(40, 680 + number * 12, label, 8, grey=0.35)
        page.text(110, 680 + number * 12, value, 8.5)
    page.box(360, 650, 195, 66, fill=None, stroke=0.4)
    page.text(370, 658, 'Amount due (RM)', 8, grey=0.35)
    page.text(547, 668, money(bill.total), 13, bold=True, align='right')
    page.text(370, 690, 'Pay by', 8, grey=0.35)
    page.text(547, 690, due.strftime(supplier.date_format), 9, bold=True, align='right')
    page.text(370, 703, 'Amount paid', 8, grey=0.35)
    page.line(440, 712, 547, 712, 0.4, 0.4)


def received_stamp(page: Canvas, received: date, x=380, y=556):
    """The buyer's office stamp on a paper copy that was received and then scanned."""
    page.box(x, y, 168, 50, fill=None, stroke=0.35, width=1.4)
    page.box(x + 3, y + 3, 162, 44, fill=None, stroke=0.35, width=0.5)
    page.text(x + 84, y + 8, 'RECEIVED', 12, bold=True, align='center', grey=0.35)
    page.text(x + 84, y + 23, received.strftime('%d %b %Y').upper(), 10, bold=True, align='center', grey=0.35)
    page.text(x + 84, y + 36, 'KETAPANG NIBONG TRADING', 6.5, align='center', grey=0.35)


def utility_bill(bill, supplier: Supplier, case: Case) -> Canvas:
    page = Canvas(595, 842)
    _letterhead(page, supplier, 'BILL')
    page.text(555, 60, 'Invoice / Statement of Charges', 8.5, align='right', grey=0.35)
    _bill_to(page, 124, 'CUSTOMER')
    due = bill.issued + timedelta(days=supplier.terms_days)
    _labels(page, 124, [('Account no.', case.extra['account']), ('Bill no.', bill.number),
                        ('Bill date', bill.issued.strftime(supplier.date_format)),
                        ('Billing period', _period(bill.description, bill.issued)),
                        ('Payment due', due.strftime(supplier.date_format)), ('Page', '1 of 1')],
            bold=('Bill no.', 'Payment due'))
    meter, previous, current = case.extra['meter']
    page.box(40, 206, 515, 34, fill=None, stroke=0.6)
    for number, (label, value) in enumerate((('Meter no.', meter), ('Previous reading', f'{previous:,}'),
                                             ('Current reading', f'{current:,}'),
                                             ('Consumption', f'{current - previous} m³'))):
        page.text(50 + number * 128, 212, label, 8, grey=0.35)
        page.text(50 + number * 128, 224, value, 9.5, bold=True)
    y = _items(page, bill, case.items, 254)
    y = _totals(page, case, bill.total, y)
    page.box(360, y - 6, 195, 30, fill=0.86, stroke=None)
    page.text(370, y + 3, 'AMOUNT DUE', 9.5, bold=True)
    page.text(547, y + 1, f'RM {money(bill.total)}', 13, bold=True, align='right')
    bank = bill.account or supplier.bank
    note = 'Please note our new bank account details above.' if bill.key == 'sel-nov' else ''
    _payment(page, supplier, bank, bill.number, y - 8, note)
    _counterfoil(page, supplier, bill, case, due)
    _footer(page, supplier)
    return page


def invoice(bill, supplier: Supplier, case: Case) -> Canvas:
    page = Canvas(595, 842)
    _letterhead(page, supplier, 'TAX INVOICE' if supplier.sst else 'INVOICE')
    _bill_to(page, 124)
    due = bill.issued + timedelta(days=supplier.terms_days)
    labels = [('Invoice no.', bill.number), ('Invoice date', bill.issued.strftime(supplier.date_format)),
              ('Terms', f'{supplier.terms_days} days'), ('Due date', due.strftime(supplier.date_format))]
    if 'ref' in case.extra:
        labels += [('Your ref.', case.extra['ref']), ('D.O. no.', case.extra['do'])]
    if 'contract' in case.extra:
        labels += [('Contract no.', case.extra['contract']),
                   ('Service period', _period(bill.description, bill.issued + timedelta(days=31)))]
    _labels(page, 124, labels, bold=('Invoice no.', 'Due date'))
    y = _items(page, bill, case.items, 214)
    y = _totals(page, case, bill.total, y)
    _payment(page, supplier, bill.account or supplier.bank, bill.number, y - 8)
    page.line(395, y + 56, 551, y + 56, 0.5)
    page.text(473, y + 60, 'Authorised signature', 7.5, align='center', grey=0.35)
    page.text(473, y + 70, f'For {supplier.name}', 7.5, align='center', grey=0.35)
    _footer(page, supplier)
    return page


# --------------------------------------------------------------------------- A5 invoice-book page (phone photo)
def invoice_book(bill, supplier: Supplier, case: Case) -> Canvas:
    """A small contractor's pre-printed invoice book, filled in and photographed on a phone."""
    page = Canvas(420, 560)
    centre = 210
    page.text(centre, 22, supplier.name.upper(), 15, bold=True, align='center')
    page.text(centre, 41, supplier.registration, 7.5, align='center')
    page.text(centre, 51, supplier.tagline, 7.5, align='center', grey=0.3)
    page.text(centre, 61, ', '.join(supplier.address), 7.5, align='center')
    page.text(centre, 71, f'{supplier.phone}   {supplier.tin}', 7.5, align='center')
    page.line(24, 84, 396, 84, 1.0)
    page.text(24, 92, 'INVOICE', 14, bold=True)
    page.text(396, 92, f'No.  {bill.number}', 11, bold=True, align='right')
    rows = [('M/s', COMPANY['name']), ('Address', COMPANY['address']), ('Site', case.extra.get('site', '')),
            ('Date', bill.issued.strftime(supplier.date_format)), ('Terms', f'{supplier.terms_days} days')]
    for number, (label, value) in enumerate(rows):
        y = 116 + number * 15
        page.text(24, y, label, 8.5, grey=0.3)
        page.text(78, y, value, 8.5 if label != 'M/s' else 9, bold=label == 'M/s')
        page.line(76, y + 11, 396, y + 11, 0.3, 0.6)
    top = 196
    page.box(24, top, 372, 18, fill=0.9, stroke=0.0)
    for label, x, align in (('Qty', 44, 'center'), ('Description', 70, 'left'), ('Unit price', 318, 'right'),
                            ('Amount (RM)', 390, 'right')):
        page.text(x, top + 5, label, 8, bold=True, align=align)
    page.line(64, top, 64, top + 190, 0.5)
    page.line(272, top, 272, top + 190, 0.5)
    page.line(324, top, 324, top + 190, 0.5)
    page.box(24, top, 372, 190, fill=None, stroke=0.0)
    y = top + 26
    page.text(70, y, bill.description, 8.5, bold=True)
    y += 14
    for item in case.items:
        page.text(44, y, _qty(item.quantity), 8.5, align='center')
        page.text(70, y, item.text, 8.5)
        page.text(318, y, money(item.price), 8.5, align='right')
        page.text(390, y, money(item.amount), 8.5, align='right')
        y += 14
    y = top + 196
    page.text(318, y, 'TOTAL RM', 10, bold=True, align='right')
    page.box(324, y - 4, 72, 20, fill=None, stroke=0.0)
    page.text(390, y, money(bill.total), 10, bold=True, align='right')
    page.text(24, y + 26, amount_in_words(bill.total), 7.8)
    bank = bill.account or supplier.bank
    if bank:
        page.text(24, y + 44, f'Payment: {bank[0]}  A/C {bank[1]}  ({supplier.name})', 7.8)
    page.text(24, y + 56, 'Goods / services received in good condition.', 7.5, grey=0.3)
    page.line(24, y + 104, 160, y + 104, 0.5)
    page.line(260, y + 104, 396, y + 104, 0.5)
    page.text(92, y + 108, "Customer's chop & signature", 7, align='center', grey=0.3)
    page.text(328, y + 108, f'For {supplier.name}', 7, align='center', grey=0.3)
    page.text(396, 548, SPECIMEN, 5, align='right', grey=0.55)
    return page


# --------------------------------------------------------------------------- 80 mm thermal receipt (phone photo)
def thermal_receipt(bill, supplier: Supplier, case: Case) -> Canvas:
    """A shop's cash receipt from an 80 mm thermal printer. case.extra: time, cashier, tendered."""
    page = Canvas(227, 400)
    centre, y = 113, 14

    def centred(value, size=8, bold=False, grey=0.0):
        nonlocal y
        page.text(centre, y, value, size, bold=bold, align='center', kind='mono', grey=grey)
        y += size + 2.5

    centred(supplier.name.upper(), 11, True)
    y += 2
    for line in supplier.address:
        centred(line)
    centred(supplier.phone)
    centred(supplier.registration.replace('Co. Reg. No.: ', 'SSM '))
    if supplier.sst:
        centred(f'SST ID {supplier.sst}')
    y += 4
    centred('TAX INVOICE / CASH RECEIPT' if supplier.sst else 'CASH RECEIPT', 9, True)
    y += 2
    for label, value in (('Receipt', bill.number), ('Date', f'{bill.issued:%d/%m/%Y} {case.extra["time"]}'),
                         ('Cashier', case.extra['cashier']), ('Bill to', 'KNT SDN BHD')):
        page.text(10, y, f'{label:<9}{value}', 8.5, kind='mono')
        y += 10
    y += 3
    page.text(10, y, '-' * 38, 8, kind='mono')
    y += 9
    page.text(10, y, 'ITEM', 8, bold=True, kind='mono')
    page.text(217, y, 'AMOUNT', 8, bold=True, align='right', kind='mono')
    y += 11
    for item in case.items:
        page.text(10, y, item.text[:30], 8.5, kind='mono')
        y += 10
        page.text(18, y, f'{_qty(item.quantity)} x {money(item.price)}', 8.5, kind='mono')
        page.text(217, y, money(item.amount), 8.5, align='right', kind='mono')
        y += 12
    page.text(10, y, '-' * 38, 8, kind='mono')
    y += 10
    for label, value, bold in (('SUBTOTAL', case.subtotal, False), (case.tax_label.upper(), case.tax, False),
                               ('TOTAL RM', bill.total, True)):
        page.text(10, y, label, 9, bold=bold, kind='mono')
        page.text(217, y, money(value), 9, bold=bold, align='right', kind='mono')
        y += 11
    y += 2
    tendered = D(case.extra['tendered'])
    for label, value in (('CASH', tendered), ('CHANGE', tendered - bill.total)):
        page.text(10, y, label, 8.5, kind='mono')
        page.text(217, y, money(value), 8.5, align='right', kind='mono')
        y += 10
    y += 6
    centred('THANK YOU, PLEASE COME AGAIN', 7)
    centred('Goods sold are not returnable', 7)
    y += 2
    centred(SPECIMEN, 5.5, grey=0.45)
    page.height = y + 16
    return page


# --------------------------------------------------------------------------- output
LAYOUTS = {'Seladah Utilities Sdn Bhd': utility_bill, 'Pakar Aircond Services': invoice_book}


def page_for(bill, case: Case | None = None, supplier: Supplier | None = None, layout=None) -> Canvas:
    """The drawn page; a caller with its own documents (demo_upload/build_set_d.py) passes case, supplier, layout."""
    supplier, case = supplier or supplier_for(bill), case or case_for(bill)
    page = (layout or LAYOUTS.get(bill.supplier, invoice))(bill, supplier, case)
    if case.style == 'scan':
        received_stamp(page, bill.issued + timedelta(days=2), y=556)
    return page


def render_bill(bill, case: Case | None = None, supplier: Supplier | None = None, layout=None) -> bytes:
    """The JPEG stored for a demo case: a clean e-bill, a scan or a phone photo, as the case says."""
    case = case or case_for(bill)
    page = page_for(bill, case, supplier, layout)
    seed = zlib.crc32(bill.key.encode())
    if case.style == 'photo':
        scale = 4.0 if page.width < 300 else 2.6  # a narrow till slip is photographed closer
        return jpeg(photo_of_receipt(page, seed, scale=scale, angle=-1.4 if seed % 2 else 1.2), quality=80)
    if case.style == 'scan':
        angle = (seed % 9 - 4) / 4 or 0.6  # a skew between -1 and +1 degree
        return jpeg(scan(page.image(2.0), seed, angle=angle), quality=72)
    return jpeg(page.image(2.0, paper=(255, 255, 255)), quality=88)
