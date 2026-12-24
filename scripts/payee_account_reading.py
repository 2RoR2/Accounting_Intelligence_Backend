"""How often the reader finds the bank account a supplier bill prints (FIXES-18E, docs/specs/FIXES-18E.md).

    python scripts/payee_account_reading.py --generated ai/synthetic/output/holdout   # how many of a set print one
    python scripts/payee_account_reading.py --generated ai/synthetic/output/holdout --read   # and take a wrong number?
    python scripts/payee_account_reading.py --companies co6 co7 --per-company 10      # read world bills, no model

A world bill is drawn in its own style with its scan finish, read by the lite pipeline without a model, and then looked
up exactly as Fraud Shield does: the saved field, else the OCR rows. The truth is the world's own label (``pay_to``).
Prints counts and file names, never an account. Needs no database.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIELD = 'payment_account_number'
SUPPLIER_LABELS = ('supplier_name', 'provider_name', 'merchant_name')


def field_value(node) -> str | None:
    """The value the public result gives the payee account's field, wherever it lists its fields."""
    if isinstance(node, dict):
        if node.get('field_key') == FIELD:
            return node.get('current_value') or node.get('normalized_value') or node.get('value') or node.get('raw_value')
        found = node.get(FIELD)
        if isinstance(found, dict):
            return found.get('normalized_value') or found.get('value') or found.get('raw_value')
        if isinstance(found, str):
            return found
        node = list(node.values())
    if isinstance(node, list):
        return next((value for item in node if (value := field_value(item))), None)
    return None


def look_up(path: Path, scratch: str, supplier: str | None) -> tuple[str, str, list[str]]:
    """Read one file without a model. The account Fraud Shield would use ('' for none), where from, and the rows read.
    ``supplier`` comes from the label: in use, the text model or a person gives it, and no bill is approved without."""
    from services.extraction.lite.pipeline import execute_lite_extraction
    from services.insights import fraud

    os.environ['AI_EXTRACTION'] = 'off'
    result = execute_lite_extraction(path.stem, path, project_root=scratch)
    rows = fraud.ocr_rows(result.get('service_run_id'), Path(scratch))
    public = result.get('public_result_path')
    field = fraud.digits_only(field_value(json.loads(Path(public).read_text(encoding='utf-8'))) if public else None)
    return field or fraud.digits_only(fraud.find_payment_account(rows, supplier)), 'field' if field else 'ocr', rows


# How a utility bill may print the customer's own account under a word for a bank. Added to the rows that were read,
# because no document of the set has such a block.
OWN_ACCOUNT = (
    ['Payment details', 'Biller code 5454', 'Account Name', 'Our Company Sdn Bhd', 'Account No.', '220011223344'],
    ['Pay at Maybank or CIMB', 'Tariff B', 'Account Name: Our Company Sdn Bhd', 'Account No. 220011223344'],
    ['Bayar di Maybank2u', 'Jumlah', 'Nama Akaun', 'Our Company Sdn Bhd', 'No. Akaun', '220011223344'],
)


def generated(folder: Path, read: bool) -> None:
    from services.insights.fraud import find_payment_account

    samples = []
    for name in ('invoices.json', 'bills.json', 'receipts.json'):
        found = json.loads((folder / name).read_text(encoding='utf-8'))['samples']
        samples += found
        print(f'{name}: {len(found)} documents, {sum(FIELD in json.dumps(item) for item in found)} label a payee account')
    if not read:
        return
    taken, own = [], 0
    with tempfile.TemporaryDirectory(prefix='payee-account-') as scratch:
        for item in samples:
            supplier = next((label['value'] for label in item['fields'] if label['field_key'] in SUPPLIER_LABELS), None)
            number, _how, rows = look_up(folder / item['source']['relative_path'], scratch, supplier)
            if number:
                taken.append(item['sample_id'])
            own += sum(bool(find_payment_account(rows + block, supplier)) for block in OWN_ACCOUNT)
    print(f'{len(samples)} files read, a number taken as a payee account on {len(taken)}: {taken}')
    print(f"with a block for the customer's own account added, {own} of {len(samples) * len(OWN_ACCOUNT)} taken")


def world(companies: list[str], per_company: int) -> None:
    from services.admin.world_seed import build, rendered_file
    from services.insights import fraud

    _world, _cases, chosen = build('full', codes=companies)
    total, started = Counter(), time.monotonic()
    with tempfile.TemporaryDirectory(prefix='payee-account-') as scratch:
        for books in chosen:
            suppliers = {contact.slot: contact.name for contact in books.contacts}
            bills = [doc for doc in books.documents if doc.kind == 'supplier_bill' and doc.pay_to]
            step = max(1, len(bills) // per_company)
            for number, doc in enumerate(bills[::step][:per_company]):
                extension, data = rendered_file(doc, books, seed=number)
                path = Path(scratch) / f'{doc.item_id}.{extension}'
                path.write_bytes(data)
                read, how, rows = look_up(path, scratch, suppliers[doc.contact])
                truth = fraud.digits_only(doc.pay_to.number)
                outcome = 'none found' if not read else f'right, from {how}' if read == truth else f'WRONG, from {how}'
                total[outcome] += 1
                if not outcome.startswith('right'):
                    print(f'{doc.item_id}.{extension}: {outcome} ({len(rows)} rows read)')
    print(f'{" ".join(companies)}: {sum(total.values())} bills that print an account: {dict(total)} '
          f'in {time.monotonic() - started:.0f} s')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--generated', type=Path)
    parser.add_argument('--read', action='store_true', help='also read the files of --generated')
    parser.add_argument('--companies', nargs='+', default=[])
    parser.add_argument('--per-company', type=int, default=10)
    args = parser.parse_args()
    if args.generated:
        generated(args.generated, args.read)
    if args.companies:
        world(args.companies, args.per_company)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
