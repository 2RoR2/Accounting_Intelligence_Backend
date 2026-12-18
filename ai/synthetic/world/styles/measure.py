"""Reading accuracy per document style (DATA-03's measure): 20 world documents in each style, read by the lite
reader, scored against their labels. Reported, not gated.

    python -m ai.synthetic.world.styles.measure                  # all five styles, files in a temp folder
    python -m ai.synthetic.world.styles.measure --styles thermal --count 5 --out runs/styles

Two numbers per style:

- **Field accuracy**: ``scripts/lite_benchmark.py`` on the style's documents, strict exact match per labelled
  field (``ai/evaluation/field_accuracy.py``). With the model off (the default, ``--ai off``) the reader maps
  fields by rule only on a one-page image read by OCR, so a PDF with a text layer scores nothing here; that is
  the reader, not the page. ``--ai text`` uses the provider the environment names, as the accuracy log does.
- **Printed values seen**: the share of labelled values whose printed text appears in what the reader read
  from the page (text layer or OCR), ignoring case and spaces, line by line (``visible``). It needs no model
  and shows what the style itself costs the reader: fading, skew, a photo or handwriting. It is a lower
  bound: a value printed in two pieces with other text between them in reading order (the e-Invoice prints
  its 26-character identifier on two lines beside the payment box) counts as not seen.

Each style gets its own folder with invoices.json, bills.json and receipts.json in the frozen ground-truth
format (``ai/evaluation/dataset_contract.py``), so ``scripts/lite_benchmark.py --manifest <folder>`` can read
any one of them again. The documents come from the full DATA-02 world at one seed; the pick, the render seed and
the finish are fixed by that seed, so two runs read the same files.

The documents per style:

- ``thermal`` and ``handwritten``: world receipts, 20 each, none in both.
- ``einvoice``: world supplier bills with the e-Invoice identifier, validation time and QR code added.
- ``multilingual``: the Chinese and mixed-language supplier bills of co9 first, then other supplier bills,
  which the style prints in Malay and English.
- ``credit_note``: a credit note made against each of 20 world supplier bills (``credit_note_for``); the
  world's own credit notes (co7) name no original invoice, which a credit note must print.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

from ai.evaluation.world_truth import WorldLabel
from ai.synthetic.world.styles import (
    STYLES,
    credit_note_for,
    label_for_document,
    render,
)
from ai.synthetic.world.styles.common import GENERATOR, ROOT, stable

COUNT = 20
SEED = 20261218
KINDS = {'invoice': 'invoices.json', 'bill': 'bills.json', 'receipt': 'receipts.json'}


def _ordered(rng, items):
    items = sorted(items, key=lambda pair: pair[0].item_id)
    rng.shuffle(items)
    return items


def pick(count: int = COUNT, seed: int = SEED) -> dict[str, list[dict]]:
    """``count`` world labels per style, as dicts that validate as ``WorldLabel``."""
    from ai.synthetic.world import build_world

    world = build_world('full', seed)
    documents = [(doc, books) for books in world.companies for doc in books.documents]
    receipts = _ordered(stable('receipts', seed), [p for p in documents if p[0].kind == 'receipt'])
    bills = [p for p in documents if p[0].kind == 'supplier_bill']
    english = _ordered(stable('bills', seed), [p for p in bills if p[0].language == 'en'])
    chinese = _ordered(stable('zh', seed), [p for p in bills if p[0].language in ('zh', 'mixed')])
    taxed = [p for p in english if any(line.tax for line in p[0].lines)]
    plain = [p for p in english if p not in taxed]
    # Half the credit notes against taxed bills (so they print SST), half against bills without tax.
    credit = [p for pair in zip(taxed[count:], plain) for p in pair]
    picked = {
        'thermal': [label_for_document(doc, books) for doc, books in receipts[:count]],
        'handwritten': [label_for_document(doc, books) for doc, books in receipts[count:2 * count]],
        'einvoice': [label_for_document(doc, books, einvoice=True) for doc, books in english[:count]],
        'multilingual': [label_for_document(doc, books)
                         for doc, books in (chinese + english[2 * count:])[:count]],
        'credit_note': [credit_note_for(doc, books, seed) for doc, books in credit[:count]],
    }
    for name, labels in picked.items():
        if len(labels) < count:
            raise ValueError(f'The world has only {len(labels)} documents for the {name} style')
    return picked


def sample(style: str, number: int, label: dict, page, folder: Path, seed: int) -> tuple[str, dict]:
    """Write one rendered page and return (manifest kind, ground-truth sample) for it."""
    world = WorldLabel.model_validate(label)
    kind = world.document_type
    sample_id = f'{style}-{number:02d}'
    relative = f'files/{sample_id}{page.suffix}'
    (folder / relative).parent.mkdir(parents=True, exist_ok=True)
    (folder / relative).write_bytes(page.data)
    if page.units == 'pixel':
        size = {'width': page.width, 'height': page.height, 'units': 'pixel',
                'image_width_px': int(page.width), 'image_height_px': int(page.height)}
    else:
        size = {'width': page.width, 'height': page.height, 'units': 'pdf_point',
                'image_width_px': None, 'image_height_px': None}
    chinese = any('一' <= ch <= '鿿' for text in page.texts for ch in text)
    reference = f'ai/synthetic/world/styles/measure.py#{style}/{world.item_id}'
    annotation = {'source_kind': 'SYNTHETIC_FIXTURE', 'source_reference': reference, 'revision': GENERATOR,
                  'verification_state': 'SCHEMA_TEST_ONLY', 'annotator_id': None, 'verifier_id': None,
                  'verified_at': None, 'notes': None}
    dumped = world.model_dump(mode='json')
    return kind, {
        'sample_id': sample_id, 'document_type': kind, 'classification_annotation': annotation,
        'bill_subtype': None, 'benchmark_split': 'development',
        'source': {'dataset': 'ai-synthetic-world-styles', 'dataset_revision': GENERATOR, 'original_split': style,
                   'original_sample_id': world.item_id, 'origin': 'SYNTHETIC',
                   'languages': ['ms', 'en', 'zh'] if chinese else ['ms', 'en'], 'country': 'MY',
                   'file_format': page.file_format, 'page_count': 1, 'pages': [{'page': 1, **size}],
                   'relative_path': relative, 'private_object_key': None,
                   'sha256': hashlib.sha256(page.data).hexdigest(), 'licence': None, 'licence_reference': None,
                   'annotation_provenance': 'Rendered from a DATA-01 world label; labels are what the page prints.',
                   'related_source_group': f'world:{world.item_id}', 'base_document_group_id': f'world:{world.item_id}',
                   'template_group_id': f'style:{style}', 'quality_variant': f'{style}-{page.finish}'},
        'fields': dumped['fields'], 'line_items': dumped['line_items'], 'repeated_groups': []}


def write_style(style: str, labels: list[dict], folder: Path, seed: int = SEED) -> dict[str, int]:
    """Render and write one style's documents and manifests; returns the count per finish."""
    from ai.evaluation.dataset_contract import validate_collection

    folder.mkdir(parents=True, exist_ok=True)
    samples: dict[str, list[dict]] = {kind: [] for kind in KINDS}
    finishes: Counter = Counter()
    for number, label in enumerate(labels, 1):
        page = render(style, label, seed=seed + number)
        finishes[page.finish] += 1
        kind, entry = sample(style, number, label, page, folder, seed)
        samples[kind].append(entry)
    paths = []
    for kind, name in KINDS.items():
        manifest = {'schema_version': '1.0.0', 'artifact_type': 'frozen_ground_truth',
                    'field_dictionary_version': '1.0.0', 'benchmark_id': f'ai-synthetic-world-styles-{style}',
                    'benchmark_revision': GENERATOR, 'purpose': 'SCHEMA_TEST_ONLY', 'document_type': kind,
                    'samples': samples[kind]}
        path = folder / name
        path.write_text(json.dumps(manifest, indent=1, ensure_ascii=True), encoding='utf-8')
        paths.append(path)
    validate_collection(paths, folder)
    return dict(finishes)


def _squash(text: str) -> str:
    return ''.join(text.split()).casefold()


def visible(printed: str, text: str) -> bool:
    """Whether a printed value is in ``text`` (the page's text squashed by ``_squash``). Each printed line is
    looked for on its own, since the reader may put a right-hand column between two lines of an address; a
    line the page wraps counts when every word of it is there."""
    for line in printed.split('\n'):
        if _squash(line) in text:
            continue
        words = line.split()
        if len(words) > 1 and all(_squash(word) in text for word in words):
            continue
        return False
    return True


def seen(folder: Path) -> tuple[int, int]:
    """(printed values found in what the reader read, labelled values with printed text) over a style folder."""
    from ai.evaluation.dataset_contract import load_manifest
    from services.extraction.lite.pages import load_pages

    found = total = 0
    for name in KINDS.values():
        for entry in load_manifest(folder / name).samples:
            document = load_pages(folder / entry.source.relative_path)
            text = _squash(' '.join(row['text'] for row in document['rows']))
            for label in entry.labels():
                if label.label_state == 'PRESENT' and label.printed_text:
                    total += 1
                    found += visible(label.printed_text, text)
    return found, total


def measure(styles=STYLES, count: int = COUNT, out: Path | None = None, seed: int = SEED,
            ai: str = 'off') -> list[dict]:
    """Write each style's documents under ``out`` and read them with the lite reader."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    import lite_benchmark

    labels = pick(count, seed)
    rows = []
    for style in styles:
        folder = Path(out) / style
        finishes = write_style(style, labels[style], folder, seed)
        kinds = [kind for kind, name in KINDS.items() if json.loads((folder / name).read_text())['samples']]
        args = argparse.Namespace(ai=ai, env_file=None, date_order='DMY', manifest=str(folder), types=kinds,
                                  limit=0, pace=0, token_budget=0, output=str(folder / 'report.json'))
        report = lite_benchmark.run(args)
        overall = report['overall']
        weakest = sorted(((cell['accuracy'] if cell['accuracy'] is not None else 0, key)
                          for key, cell in report['by_field'].items() if cell['eligible'] >= count // 2))[:3]
        found, total = seen(folder)
        rows.append({'style': style, 'documents': len(report['documents']), 'finishes': finishes,
                     'accuracy': overall['accuracy'], 'coverage': overall['coverage'],
                     'correct': overall['correct'], 'eligible': overall['eligible'],
                     'seen': round(found / total, 4) if total else None, 'seen_count': f'{found} / {total}',
                     'ai': ai,
                     'statuses': report['statuses'],
                     'weakest_fields': [f'{key.split(".", 1)[1]} {value}' for value, key in weakest],
                     'report': str(folder / 'report.json')})
    return rows


def table(rows: list[dict]) -> str:
    lines = ['| Style | Documents | Finishes | Printed values seen | Field accuracy (model ' + rows[0]['ai'] + ') '
             '| Correct / eligible | Weakest fields |', '|---|---|---|---|---|---|---|']
    for row in rows:
        finishes = ', '.join(f'{name} {count}' for name, count in sorted(row['finishes'].items()))
        lines.append(f"| {row['style']} | {row['documents']} | {finishes} | {row['seen']} ({row['seen_count']}) "
                     f"| {row['accuracy']} | {row['correct']} / {row['eligible']} | {'; '.join(row['weakest_fields'])} |")
    return '\n'.join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--styles', nargs='+', choices=STYLES, default=list(STYLES))
    parser.add_argument('--count', type=int, default=COUNT, help='documents per style (default 20)')
    parser.add_argument('--seed', type=int, default=SEED)
    parser.add_argument('--out', help='folder for the documents, manifests and reports (default: a temp folder)')
    parser.add_argument('--ai', choices=['off', 'text'], default='off',
                        help="the reader's model mode (default off; text uses the provider the environment names)")
    parser.add_argument('--json', help='also write the rows as JSON here')
    args = parser.parse_args(argv)
    if args.out:
        rows = measure(args.styles, args.count, Path(args.out), args.seed, args.ai)
    else:
        with tempfile.TemporaryDirectory(prefix='styles-measure-') as out:
            rows = measure(args.styles, args.count, Path(out), args.seed, args.ai)
    print()
    print(table(rows))
    if args.json:
        Path(args.json).write_text(json.dumps(rows, indent=2), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
