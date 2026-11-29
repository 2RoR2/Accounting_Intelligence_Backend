"""Set D: the documents uploaded live in the final demo (Wed 2 Dec 2026). Fictional KNT received documents.

Run from the backend repository root:

    python demo_upload/build_set_d.py              # writes demo_upload/Set_D_final/
    python demo_upload/build_set_d.py --check      # only verifies that every document adds up

Drawn with the same layouts as the seeded AI and close demo cases (services/insights/demo_documents.py): a letterhead,
bill-to block, item table, subtotal / tax / total, payment details and terms, and a tiny "Specimen document" footer.
Numbers are new: nothing here repeats a seeded number or a Set A/B/C number. Tax is typed exactly as the supplier
prints it; the system never calculates tax.

  D1  clean PDF, Sejingkat Packaging       8 posted bills, so the review page suggests 5050 with an Apply button
  D2  scanned bill, Kenyalang Cleaning      November's bill: the one the close assistant reports as not received
  D3  receipt photo, Rengas Stationers      a phone photo of a thermal till receipt
  D4  spare clean PDF, Pauh Builders Supply 3 posted bills; 5000 Purchases is already its default (shown as applied)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.insights.demo_cases import Bill  # noqa: E402
from services.insights.demo_documents import (  # noqa: E402
    SUPPLIERS, Case, Item, Supplier, check, invoice, page_for, render_bill, supplier_from_contact, thermal_receipt)

OUT = Path(__file__).resolve().parent / 'Set_D_final'
PAUH = supplier_from_contact('PAU', bank=('AmBank (M) Berhad', '888 1022 4471 6'), monogram='PB', notes=(
    'Goods sold are not returnable or exchangeable. Shortages must be reported upon delivery.',
    'Interest of 1.5% per month may be charged on overdue accounts.',
    'This is a computer-generated invoice. No signature is required.'))
RENGAS = supplier_from_contact('REN')
SEJINGKAT = Supplier(
    'Sejingkat Packaging Supplies Sdn Bhd', 'Carton boxes, wrapping and industrial packaging',
    ('Lot 1188, Jalan Sejingkat Industri 3, Sejingkat Industrial Park', '93050 Kuching, Sarawak'),
    'Tel: 082-433 905   Fax: 082-433 906', 'Co. Reg. No.: 201501036612 (1162870-K)', 'TIN: C2290481157', 30,
    ('CIMB Bank Berhad', '8007 3316 2205'), date_format='%d/%m/%Y', monogram='SP', notes=(
        'Goods remain the property of the seller until fully paid.',
        'Please check the goods upon delivery; claims are not accepted after 3 days.',
        'This is a computer-generated invoice. No signature is required.'))

# key, file name, bill (key, supplier, number, date, total, description), supplier, case, layout, output
DOCS = (
    ('D1', 'D1_invoice_Sejingkat_SPK-1126.pdf',
     Bill('set-d-4', SEJINGKAT.name, 'SPK-1126', date(2026, 11, 26), D('1102.00'), ''), SEJINGKAT,
     Case('clean', (Item('Carton box, double wall, 40 x 30 x 30 cm', D(200), 'pc', D('3.85')),
                    Item('OPP packing tape 48 mm x 100 m', D(36), 'roll', D('4.20')),
                    Item('Stretch film 500 mm', D(8), 'roll', D('22.60'))),
          {'ref': 'PO-KNT-2611-047', 'do': 'DO-SP-26-3310'}), invoice, 'pdf'),
    ('D2', 'D2_scanned_bill_Kenyalang_KCS-1124.jpg',
     Bill('set-d-2', 'Kenyalang Cleaning Services', 'KCS-1124', date(2026, 11, 24), D('445.00'),
          'Office cleaning, November'), SUPPLIERS['Kenyalang Cleaning Services'],
     Case('scan', (Item('Daily office cleaning, Mon - Sat', D(25), 'visit', D('15.00')),
                   Item('Washroom consumables refill', D(1), 'lot', D('70.00'))), {'contract': 'KCS/CT/2025/118'}),
     invoice, 'jpg'),
    ('D3', 'D3_receipt_photo_Rengas_RS-089214.jpg',
     Bill('set-d-3', RENGAS.name, 'RS-089214', date(2026, 11, 28), D('53.35'), ''), RENGAS,
     Case('photo', (Item('Envelope DL white (box 50)', D(2), '', D('9.90')),
                    Item('Stapler No.10 with staples', D(1), '', D('12.50')),
                    Item('Sticky notes 3x3 (pack 12)', D(1), '', D('16.20'))),
          {'time': '14:07', 'cashier': 'Mei Ling', 'tendered': '60.00'}, 'SST 10%', D('4.85')), thermal_receipt, 'jpg'),
    ('D4', 'D4_spare_invoice_Pauh_PI-2611-07.pdf',
     Bill('set-d-1', PAUH.name, 'PI-2611-07', date(2026, 11, 27), D('1479.50'), ''), PAUH,
     Case('clean', (Item('Portland cement 50 kg (OPC)', D(40), 'bag', D('21.50')),
                    Item('Concrete hollow block 6 in', D(300), 'pc', D('1.35')),
                    Item('Delivery to site, Kuching', D(1), 'trip', D('80.00'))),
          {'ref': 'PO-KNT-2611-044', 'do': 'DO-PBS-26-1187'}, 'SST 10%', D('134.50')), invoice, 'pdf'),
)
# Every number already used by the seeded KNT books, the AI / close / senior review cases and Sets A-C.
TAKEN = {'PI-2609-01', 'PI-2610-01', 'PI-2611-01', 'PI-2611-02', 'PI-2611-03', 'PI-2611-04', 'KCS-0824', 'KCS-0924',
         'KCS-1023', 'RS-088412', 'RS-088597', 'RS-088701', 'SPK-0908', 'SPK-0922', 'SPK-1006', 'SPK-1020',
         'SPK-1103', 'SPK-1110', 'SPK-1117', 'SPK-1119', 'BL-0071', 'BL-0079', 'BL-0090', 'BL-0098', 'HS-1001',
         'HS1001', 'PAS-2611-07', 'PAS-2611-15', 'SCC-2611-0412', 'KT-BL-2611-3358', 'KT-BL-2611-3420',
         'MTP-2611-0733', 'TPS-2611-58821', 'SMS-2611-1120', 'SNH-2611-0291'}


def problems() -> list[str]:
    found = []
    for key, _, bill, _, case, _, _ in DOCS:
        found += check(bill, case)
        if bill.number in TAKEN:
            found.append(f'{key}: {bill.number} is already used')
        if not date(2026, 11, 1) <= bill.issued <= date(2026, 11, 30):
            found.append(f'{key}: dated outside November 2026 (the open period)')
    return found


def expected() -> dict:
    values = {}
    for _, name, bill, supplier, case, _, _ in DOCS:
        due = None if case.style == 'photo' else bill.issued + timedelta(days=supplier.terms_days)
        values[name] = {
            'supplier': supplier.name, 'buyer': 'Ketapang Nibong Trading Sdn. Bhd.', 'number': bill.number,
            'date': bill.issued.isoformat(), 'due': due.isoformat() if due else None, 'currency': 'MYR',
            'subtotal': f'{case.subtotal:.2f}', 'tax': f'{case.tax:.2f}', 'tax_label': case.tax_label,
            'total': f'{bill.total:.2f}', 'format': {'clean': 'PDF with a text layer', 'scan': 'scanned JPEG',
                                                     'photo': 'phone photo JPEG'}[case.style],
            'lines': [{'description': item.text, 'quantity': f'{item.quantity:g}', 'unit_price': f'{item.price:.2f}',
                       'amount': f'{item.amount:.2f}'} for item in case.items]}
    values['D1_invoice_Sejingkat_SPK-1126.pdf']['expect'] = (
        'Suggested account (status suggested, high confidence): 5050 Packaging Materials, used on 7 of the last 8 '
        'posted Sejingkat bills (SPK-1119 went to 6150). Apply sets it as the supplier default.')
    values['D2_scanned_bill_Kenyalang_KCS-1124.jpg']['expect'] = (
        "November's regular Kenyalang bill. Upload it after showing the close assistant: the 'regular bill not "
        "received' item for Kenyalang Cleaning Services then has its document.")
    values['D3_receipt_photo_Rengas_RS-089214.jpg']['expect'] = 'A cash receipt (already paid); no due date.'
    values['D4_spare_invoice_Pauh_PI-2611-07.pdf']['expect'] = (
        "Spare. Account 5000 Purchases (status applied, high confidence): used on 3 of the last 3 posted Pauh bills "
        "and already the supplier's default.")
    return values


def build(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for _, name, bill, supplier, case, layout, kind in DOCS:
        path = out / name
        if kind == 'pdf':
            path.write_bytes(page_for(bill, case, supplier, layout).pdf())
        else:
            path.write_bytes(render_bill(bill, case, supplier, layout))
        written.append(path)
    (out / 'expected_values_D.json').write_text(json.dumps(expected(), indent=2) + '\n', encoding='utf-8')
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Build Set D, the final-demo upload documents.')
    parser.add_argument('out', nargs='?', type=Path, default=OUT, help='output folder (default: Set_D_final)')
    parser.add_argument('--check', action='store_true', help='only verify the documents add up')
    args = parser.parse_args(argv)
    for key, _, bill, supplier, case, _, _ in DOCS:
        print(f'{key}  {supplier.name:38} {bill.number:11} {bill.issued}  subtotal {case.subtotal:>9}  '
              f'{case.tax_label} {case.tax:>7}  total {bill.total:>9}')
    found = problems()
    if found:
        print('PROBLEMS:', '; '.join(found))
        return 1
    if not args.check:
        print('written:', ', '.join(path.name for path in build(args.out)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
