"""Data-entry reduction (success criterion SC2) measured from a lite benchmark report.

    python scripts/data_entry_reduction.py <runs/lite-benchmark-...json> --manifest ai/synthetic/output/holdout
                                           [--output reduction.json]

Counts how much typing AccordAI removes on a labelled set, over the same labelled PRESENT
fields the strict accuracy score uses (ai/evaluation/field_accuracy.py):

  field level      manual   = every labelled field (a person types all of them without AccordAI)
                   assisted = fields AccordAI left missing or got wrong (the person still types those)
                   reduction = 1 - assisted / manual
  character level  the same, each field weighted by the length of its labelled value as printed
                   on the document (`printed_text`; the stored value when nothing is printed)

A document whose extraction failed counts as fully typed by hand. A labelled document that is
not in the report counts the same way and is reported as missing.

This measures fields and characters a person no longer has to type. It is not a timed study of
people at work, and it does not count the time spent checking the filled values.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = {'invoice': 'invoices.json', 'bill': 'bills.json', 'receipt': 'receipts.json'}


def labelled_fields(manifest_dir: Path) -> dict[str, dict]:
    """{file stem: {'type', 'fields': {field_key: printed text}}} for the fields strict accuracy scores."""
    sys.path.insert(0, str(ROOT))
    from ai.evaluation.dataset_contract import load_manifest
    from ai.evaluation.field_accuracy import evaluate_document_fields

    documents = {}
    for kind, name in MANIFESTS.items():
        path = Path(manifest_dir) / name
        if not path.exists():
            continue
        for sample in load_manifest(path).samples:
            # With no prediction, exactly the eligible PRESENT fields come back as MISSING.
            scored = {o.field_key for o in evaluate_document_fields(sample, None).field_outcomes if o.outcome == 'MISSING'}
            text = {label.field_key: label.printed_text if label.printed_text is not None else str(label.value)
                    for label in sample.fields if label.field_key in scored}
            documents[Path(sample.source.relative_path).stem] = {'type': kind, 'fields': text}
    return documents


def typing_workload(report: dict, labelled: dict[str, dict]) -> list[dict]:
    """One entry per labelled document: its fields and the ones a person must still type.

    Raises ValueError when the report and the labels disagree, so a stale or mismatched
    report cannot produce a number.
    """
    rows = {row['file']: row for row in report.get('documents', [])}
    workload = []
    for name, document in labelled.items():
        fields = document['fields']
        row = rows.get(name)
        if row is None:
            wrong, in_report = set(fields), False
        else:
            in_report = True
            if row.get('eligible') != len(fields):
                raise ValueError(f'{name}: report scores {row.get("eligible")} fields, labels have {len(fields)}')
            if 'errors' in row:
                wrong = {error['field'] for error in row['errors']}
                if len(wrong) != row['incorrect'] + row['missing'] or not wrong <= set(fields):
                    raise ValueError(f'{name}: error list does not match the incorrect and missing counts')
            elif row.get('correct') == 0:  # extraction failed: nothing was filled
                wrong = set(fields)
            else:
                raise ValueError(f'{name}: report has correct fields but no error list')
        workload.append({'file': name, 'type': document['type'], 'fields': fields, 'wrong': wrong,
                         'in_report': in_report})
    return workload


def _ratio(saved, manual):
    return round(saved / manual, 4) if manual else None


def _tally(entries) -> dict:
    fields_manual = fields_assisted = chars_manual = chars_assisted = 0
    for entry in entries:
        for key, text in entry['fields'].items():
            fields_manual += 1
            chars_manual += len(text)
            if key in entry['wrong']:
                fields_assisted += 1
                chars_assisted += len(text)
    return {
        'documents': len(entries),
        'fields_to_type_manually': fields_manual, 'fields_to_type_with_AccordAI': fields_assisted,
        'field_reduction': _ratio(fields_manual - fields_assisted, fields_manual),
        'characters_to_type_manually': chars_manual, 'characters_to_type_with_AccordAI': chars_assisted,
        'character_reduction': _ratio(chars_manual - chars_assisted, chars_manual),
    }


def reduction(workload: list[dict]) -> dict:
    by_type = defaultdict(list)
    for entry in workload:
        by_type[entry['type']].append(entry)
    return {'overall': _tally(workload), 'by_type': {kind: _tally(items) for kind, items in by_type.items()},
            'documents_not_in_report': sorted(e['file'] for e in workload if not e['in_report'])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('report')
    parser.add_argument('--manifest', required=True, help='labelled set the report was run on')
    parser.add_argument('--output', help='write the result as JSON here as well')
    args = parser.parse_args(argv)
    report = json.loads(Path(args.report).read_text(encoding='utf-8'))
    result = {'report': Path(args.report).name, 'created_at': report.get('created_at'),
              'definition': 'fields and characters a person no longer has to type; not a timed human study',
              **reduction(typing_workload(report, labelled_fields(Path(args.manifest))))}
    text = json.dumps(result, indent=2)
    if args.output:
        Path(args.output).write_text(text + '\n', encoding='utf-8')
    print(text)
    return result


if __name__ == '__main__':
    main()
