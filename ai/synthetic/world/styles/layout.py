"""A4 page parts shared by the e-Invoice, multilingual and credit-note styles (DATA-03).

Each supplier gets a fixed "house" from its name: an accent colour, a geometric logo mark (no letters, so OCR
cannot read it into the name, and never anyone's real logo), and whether its item table has a filled band or
ruled lines. The same supplier therefore looks the same on every document, and different suppliers differ.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from ai.synthetic.world.styles.common import (
    GREY,
    INK,
    RULE,
    SAMPLE_NOTE,
    LabelView,
    Sheet,
    money,
    sample_mark,
    stable,
    tax_kind,
    width_of,
    word,
    words,
)

ACCENTS = ((28, 64, 120), (20, 105, 88), (128, 38, 40), (64, 64, 70), (150, 88, 18), (76, 52, 122))
LEFT, RIGHT = 40.0, 555.0


@dataclass(frozen=True)
class House:
    accent: tuple
    logo: int
    banded: bool


def house_for(name: str) -> House:
    rng = stable('house', name)
    return House(rng.choice(ACCENTS), rng.randrange(4), rng.random() < 0.6)


def tint(colour: tuple, amount: float) -> tuple:
    """``colour`` mixed with white: 0 is the colour, 1 is white."""
    return tuple(round(c + (255 - c) * amount) for c in colour)


def wrap(value: str, width: float, size: float, bold: bool = False, face: str = 'sans') -> list[str]:
    """Break ``value`` into lines no wider than ``width`` points, at spaces, or between characters for a word
    (or a run of Chinese) that does not fit on its own."""
    lines, current = [], ''
    for token in value.split(' '):
        candidate = f'{current} {token}'.strip()
        if width_of(candidate, size, bold, face) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = ''
        for char in token:
            if width_of(current + char, size, bold, face) > width and current:
                lines.append(current)
                current = ''
            current += char
    if current:
        lines.append(current)
    return lines or ['']


def logo(sheet: Sheet, x: float, y: float, house: House, size: float = 44):
    """A plain geometric mark in the house colour."""
    accent = house.accent
    sheet.box(x, y, size, size, fill=accent, stroke=None)
    unit = size / 44
    if house.logo == 0:  # three rising bars
        for n in range(3):
            sheet.box(x + (9 + n * 10) * unit, y + (29 - n * 8) * unit, 7 * unit, (9 + n * 8) * unit,
                      fill=(255, 255, 255), stroke=None)
    elif house.logo == 1:  # a framed square
        sheet.box(x + 10 * unit, y + 10 * unit, 24 * unit, 24 * unit, fill=None, stroke=(255, 255, 255), width=2.5)
        sheet.box(x + 18 * unit, y + 18 * unit, 8 * unit, 8 * unit, fill=(255, 255, 255), stroke=None)
    elif house.logo == 2:  # two offset blocks
        sheet.box(x + 8 * unit, y + 8 * unit, 17 * unit, 17 * unit, fill=(255, 255, 255), stroke=None)
        sheet.box(x + 19 * unit, y + 19 * unit, 17 * unit, 17 * unit, fill=tint(accent, 0.5), stroke=None)
    else:  # a stepped diagonal
        for n in range(4):
            sheet.box(x + (6 + n * 8) * unit, y + (6 + n * 8) * unit, 10 * unit, 10 * unit, fill=(255, 255, 255),
                      stroke=None)


def letterhead(sheet: Sheet, view: LabelView, house: House, title: str, languages: tuple[str, ...],
               title_size: float = 20, subtitle: str = '') -> float:
    """The supplier's name, address and numbers on the left, the document title on the right. Returns the
    y below the rule that closes the letterhead."""
    logo(sheet, LEFT, 34, house)
    x = LEFT + 56
    name_lines = wrap(view.shown('supplier_name'), 290, 13.5, True)
    y = 32
    for line in name_lines:
        sheet.text(x, y, line, 13.5, bold=True, ink=house.accent)
        y += 16
    for line in view.lines('supplier_address'):
        sheet.text(x, y, line, 8.5)
        y += 11
    ids = [f'{words("reg_no", *languages[:2])}: {view.shown("supplier_registration_id")}']
    if view.has('supplier_tin'):
        ids.append(f'{word("tin", "en")}: {view.shown("supplier_tin")}')
    sheet.text(x, y, '   '.join(ids), 8)
    y += 11
    if view.has('supplier_sst_id'):
        sheet.text(x, y, f'{words("sst_no", *languages[:2])}: {view.shown("supplier_sst_id")}', 8, bold=True)
        y += 11
    rng = stable('phone', view.shown('supplier_name'))
    sheet.text(x, y, f'{word("tel", "en")}: 0{rng.choice("3456789")}-{rng.randint(2000, 9999)} {rng.randint(1000, 9999)}',
               8, ink=GREY)
    y += 11
    ty = 30.0
    for number, line in enumerate(title.split('\n')):
        size = title_size if number == 0 else title_size * 0.62
        sheet.text(RIGHT, ty, line, size, bold=True, align='right', ink=house.accent if number == 0 else INK)
        ty += size + 3
    if subtitle:
        sheet.text(RIGHT, ty + 1, subtitle, 8, align='right', ink=GREY)
        ty += 12
    sample_mark(sheet, RIGHT, max(ty + 4, 76), languages[0])
    y = max(y + 6, ty + 34, 120)
    sheet.line(LEFT, y, RIGHT, y, 1.2, house.accent)
    return y + 12


def parties(sheet: Sheet, y: float, view: LabelView, languages: tuple[str, ...], meta: list[tuple[str, str]],
            heading: str = 'bill_to') -> float:
    """The buyer on the left; the document's numbers and dates on the right."""
    sheet.text(LEFT, y, words(heading, *languages).upper(), 7.5, bold=True, ink=GREY)
    top = y
    y += 12
    for line in wrap(view.shown('customer_name'), 270, 10, True):
        sheet.text(LEFT, y, line, 10, bold=True)
        y += 13
    for line in view.lines('customer_address'):
        sheet.text(LEFT, y, line, 8.8)
        y += 11
    if view.has('customer_tin'):
        sheet.text(LEFT, y, f'{word("tin", "en")}: {view.shown("customer_tin")}', 8.5)
        y += 11
    label_x = 352.0
    value_x = max(label_x + 10 + max(width_of(label + ':', 8.6) for label, _ in meta), 455.0)
    my = top
    for label, value in meta:
        sheet.text(label_x, my, label + ':', 8.6, ink=GREY)
        lines = wrap(value, RIGHT - value_x, 8.6, True)
        for number, line in enumerate(lines):
            sheet.text(value_x, my + number * 11, line, 8.6, bold=True)
        my += 11 * len(lines) + 2.5
    return max(y, my) + 14


def items(sheet: Sheet, y: float, view: LabelView, languages: tuple[str, ...], house: House,
          tax_column: bool = True) -> float:
    """The item table: number, description, quantity, unit price, the tax rate and amount when the label has
    them, and the line amount before tax."""
    size = 8.6
    columns = [('no', LEFT + 4, 'left'), ('description', LEFT + 26, 'left'), ('qty', 345, 'right'),
               ('unit_price', 415, 'right')]
    has_tax = tax_column and any(row.get('line_tax_rate') for row in view.rows)
    if has_tax:
        columns.append(('tax_col', 478, 'right'))
    columns.append(('amount', RIGHT - 4, 'right'))
    heading_lines = max(len(languages) - 1, 0) + 1 if len(languages) > 1 else 1
    band = 9 + heading_lines * 10
    if house.banded:
        sheet.box(LEFT, y, RIGHT - LEFT, band, fill=tint(house.accent, 0.82), stroke=None)
    else:
        sheet.line(LEFT, y, RIGHT, y, 0.9, house.accent)
        sheet.line(LEFT, y + band, RIGHT, y + band, 0.9, house.accent)
    for key, x, align in columns:
        for number, language in enumerate(languages[:2]):
            sheet.text(x, y + 4 + number * 10, word(key, language), 7.6 if number else 8, bold=number == 0,
                       align=align, ink=INK if number == 0 else GREY)
    y += band + 6
    description_width = 345 - (LEFT + 26) - 50
    for number, row in enumerate(view.rows, 1):
        description = str(LabelView.row_value(row, 'description', ''))
        lines = wrap(description, description_width, size)
        sheet.text(LEFT + 4, y, str(number), size)
        for offset, line in enumerate(lines):
            sheet.text(LEFT + 26, y + offset * 11, line, size)
        sheet.text(345, y, row['quantity'].printed_text, size, align='right')
        sheet.text(415, y, row['unit_price'].printed_text, size, align='right')
        if has_tax:
            rate = row.get('line_tax_rate')
            sheet.text(478, y, f'{rate.printed_text} {row["line_tax"].printed_text}' if rate else '-', size,
                       align='right')
        sheet.text(RIGHT - 4, y, row['line_total'].printed_text, size, align='right')
        y += max(len(lines), 1) * 11 + 5
        sheet.line(LEFT, y - 3, RIGHT, y - 3, 0.3, (215, 215, 220))
    return y + 8


def tax_lines(view: LabelView) -> list[tuple[Decimal, Decimal]]:
    """(rate, tax) per printed rate, from the line rows; they add up to the label's tax."""
    grouped: dict[Decimal, Decimal] = defaultdict(Decimal)
    for row in view.rows:
        if row.get('line_tax_rate'):
            grouped[Decimal(row['line_tax_rate'].normalized_value)] += Decimal(row['line_tax'].normalized_value)
    return sorted(grouped.items())


def totals(sheet: Sheet, y: float, view: LabelView, languages: tuple[str, ...], house: House,
           discount: bool = True, total_key: str = 'total') -> float:
    """The totals as the Service Tax Regulations want them [134]: the amount before tax, any discount, each tax
    rate with its amount shown separately, and the total payable including tax."""
    rows: list[tuple[str, str, bool]] = []
    taxes = tax_lines(view)
    before = view.shown('subtotal') if view.has('subtotal') else view.shown('total')
    rows.append((words('subtotal', *languages[:2]), before, False))
    if discount:
        rows.append((words('discount', *languages[:2]), money(0), False))
    for rate, amount in taxes:
        kind = tax_kind(rate)
        rows.append((f'{words(kind + "_tax", *languages[:2])} {rate.normalize()}%', money(amount), False))
    rows.append((words(total_key, *languages[:2]), view.shown('total'), True))
    label_x, value_x = 455.0, RIGHT - 4
    for label, value, strong in rows:
        lines = wrap(label, 230, 9.5 if strong else 8.8, strong)
        if strong:
            start = min(300.0, label_x - max(width_of(line, 9.5, True) for line in lines) - 10)
            sheet.box(start, y - 4, RIGHT - start, 12 * len(lines) + 8, fill=tint(house.accent, 0.88), stroke=None)
        for number, line in enumerate(lines):
            sheet.text(label_x, y + number * 12, line, 9.5 if strong else 8.8, bold=strong, align='right')
        sheet.text(value_x, y, value, 10 if strong else 8.8, bold=strong, align='right')
        y += 12 * len(lines) + (8 if strong else 3)
    return y + 6


def payment(sheet: Sheet, y: float, view: LabelView, languages: tuple[str, ...]) -> float:
    if not view.has('payment_bank_name'):
        return y
    sheet.box(LEFT, y, 280, 58, fill=(247, 247, 245), stroke=RULE, width=0.6)
    sheet.text(LEFT + 8, y + 7, words('payment', *languages[:2]).upper(), 7.5, bold=True, ink=GREY)
    rows = [(words('bank', *languages[:1]), view.shown('payment_bank_name')),
            (words('account_name', *languages[:1]), view.shown('supplier_name')),
            (words('account_no', *languages[:1]), view.shown('payment_account_number'))]
    for number, (label, value) in enumerate(rows):
        sheet.text(LEFT + 8, y + 20 + number * 11.5, label, 8, ink=GREY)
        sheet.text(LEFT + 90, y + 20 + number * 11.5, wrap(value, 180, 8, number == 2)[0], 8, bold=number == 2)
    return y + 66


def footer(sheet: Sheet, languages: tuple[str, ...], notes: tuple[str, ...] = ()):
    y = 762
    for note in notes:
        sheet.text(LEFT, y, note, 7.4, ink=GREY)
        y += 10
    sheet.text(LEFT, y, words('computer', languages[0]), 7.4, ink=GREY)
    sheet.line(LEFT, 796, RIGHT, 796, 0.5, RULE)
    sheet.text(LEFT, 802, SAMPLE_NOTE, 7.4, bold=True, ink=(150, 40, 40))
    if languages[0] != 'en':
        sheet.text(LEFT, 812, word('sample_note', languages[0]), 7.2, ink=(150, 40, 40))
    sheet.text(RIGHT, 802, word('page', languages[0]), 7.4, align='right', ink=GREY)
