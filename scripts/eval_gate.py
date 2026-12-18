"""Regression gate for the two evaluation sets (EVAL-01, docs/specs/EVAL-01.md).

Runs both sets with no model and compares them with evaluation/baselines.json:

* Ask: tests/unit/assistant/golden_questions.json through scripts/assistant_eval.py offline (its provider is a
  stub that fails every call), on a disposable database next to TEST_DATABASE_URL (loopback only);
* the reader: the labelled public set in ai/manifests through scripts/lite_benchmark.py with --ai off.

Exit 1 when fewer questions are handled correctly, when a question the baseline handled correctly is now
wrong, or when fewer fields are read correctly overall or for a document type. A better result passes; a
person records it with --write, so a new baseline is always a visible line in a pull request. The runs with a
model stay manual (assistant_eval.py --live, lite_benchmark.py --ai text).

    python scripts/eval_gate.py                     # both sets against the baselines
    python scripts/eval_gate.py --only ask          # one set (ask or reader)
    python scripts/eval_gate.py --self-check        # also show that a set with one answer changed fails
    python scripts/eval_gate.py --write             # record the results as the new baselines
    python scripts/eval_gate.py --golden FILE       # score another copy of the Ask set
    python scripts/eval_gate.py --manifest DIR      # score another copy of the reader's set (files beside it)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
BASELINES = ROOT / 'evaluation' / 'baselines.json'
READER_SET = 'ai/manifests'
TYPES = ('invoice', 'bill', 'receipt')
# One expected answer changed, to a value of the same type that the reading cannot also match.
CHANGE = {'text': lambda v: f'{v} (changed)', 'decimal': lambda v: str(Decimal(v) + 1),
          'currency': lambda v: 'SGD' if v != 'SGD' else 'USD',
          'date': lambda v: (date.fromisoformat(v) + timedelta(days=1)).isoformat()}


def _relative(path: Path) -> str:
    path = path.resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


# Ask ----------------------------------------------------------------------------------------------------------

def run_ask(golden: Path) -> tuple[dict, list]:
    """Score the Ask set offline. Returns the summary and the (question, answer) pairs it scored."""
    import assistant_eval

    assistant_eval.GOLDEN = golden
    scored, score = [], assistant_eval.score

    def keep(item: dict, result: dict, live: bool = False) -> tuple[bool, bool, str]:
        scored.append((item, result))
        return score(item, result, live)

    assistant_eval.score = keep
    try:
        report = assistant_eval.run(live=False, pause=0)
    finally:
        assistant_eval.score = score
    if report['modelCalls']:
        sys.exit(f"EVAL_GATE_MODEL_CALLED: the offline Ask run made {report['modelCalls']} model calls")
    return ask_summary(report['rows'], golden), scored


def ask_summary(rows: list[dict], golden: Path) -> dict:
    from assistant_eval import ANSWERABLE

    answerable = [row for row in rows if row['topic'] in ANSWERABLE]
    return {'set': _relative(golden), 'questions': len(rows), 'correct': sum(row['correct'] for row in rows),
            'answerable': len(answerable), 'answered': sum(row['answered'] for row in answerable),
            'not_correct': sorted(row['id'] for row in rows if not row['correct'])}


def ask_self_check(golden: Path, scored: list, summary: dict, baseline: dict) -> list[str]:
    """Change one expected answer in a copy of the Ask set and re-score that question: the gate must refuse it."""
    from assistant_eval import score

    data = json.loads(golden.read_text(encoding='utf-8'))
    tools = sorted({item['tool'] for item in data['questions'] if item.get('tool')})
    for item, result in scored:
        if item.get('tool') and score(item, result, False)[0]:
            break
    else:
        return ['no correctly handled question with an expected tool to change']
    other = next(tool for tool in tools if tool != item['tool'])
    changed = next(question for question in data['questions'] if question['id'] == item['id'])
    changed['tool'] = other
    with tempfile.TemporaryDirectory(prefix='eval-gate-') as folder:
        copy = Path(folder) / golden.name
        copy.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        mutated = next(q for q in json.loads(copy.read_text(encoding='utf-8'))['questions'] if q['id'] == item['id'])
    lost = not score(mutated, result, False)[0]
    copy_summary = {**summary, 'correct': summary['correct'] - lost,
                    'not_correct': sorted(set(summary['not_correct']) | ({item['id']} if lost else set()))}
    problems = compare_ask(baseline, copy_summary)
    print(f"self-check, Ask: a copy with {item['id']} expecting {other} instead of {item['tool']} -> "
          + ('refused: ' + '; '.join(problems) if problems else 'NOT refused'))
    return [] if problems else [f"the Ask copy with {item['id']} changed was not refused"]


def compare_ask(baseline: dict | None, now: dict) -> list[str]:
    if baseline is None:
        return ['no Ask baseline: run with --write']
    if now['questions'] != baseline['questions']:
        return [(f"the Ask set has {now['questions']} questions, the baseline {baseline['questions']}: "
                'record a new baseline with --write')]
    problems = []
    if now['correct'] < baseline['correct']:
        problems.append(f"correct handling {now['correct']}/{now['questions']}, baseline {baseline['correct']}")
    newly_wrong = sorted(set(now['not_correct']) - set(baseline['not_correct']))
    if newly_wrong:
        problems.append('now handled wrongly: ' + ', '.join(newly_wrong))
    return problems


# Reader -------------------------------------------------------------------------------------------------------

def run_reader(manifest: Path | None) -> tuple[dict, list]:
    """Read the labelled set with the model off. Returns the summary and the (sample, prediction, result) scored."""
    import lite_benchmark

    from ai.evaluation import field_accuracy

    scored, evaluate = [], field_accuracy.evaluate_document_fields

    def keep(sample, prediction):
        result = evaluate(sample, prediction)
        scored.append((sample, prediction, result))
        return result

    field_accuracy.evaluate_document_fields = keep
    try:
        with tempfile.TemporaryDirectory(prefix='eval-gate-') as folder:
            args = argparse.Namespace(ai='off', env_file=None, date_order='DMY',
                                      manifest=str(manifest) if manifest else None, types=list(TYPES), limit=0,
                                      pace=0, token_budget=0, output=str(Path(folder) / 'reader.json'))
            report = lite_benchmark.run(args)
    finally:
        field_accuracy.evaluate_document_fields = evaluate
    if report['models'] or report['tokens_total']:
        sys.exit('EVAL_GATE_MODEL_CALLED: the reader run used a model')
    return reader_summary(report, manifest), scored


def reader_summary(report: dict, manifest: Path | None) -> dict:
    overall = report['overall']
    return {'set': _relative(manifest) if manifest else READER_SET, 'ai': 'off',
            'documents': len(report['documents']), 'eligible': overall['eligible'], 'correct': overall['correct'],
            'by_type': {kind: {'documents': cell['documents'], 'eligible': cell['eligible'],
                               'correct': cell['correct']} for kind, cell in report['by_type'].items()}}


def reader_self_check(manifest: Path | None, scored: list, summary: dict, baseline: dict) -> list[str]:
    """Change one labelled value in a copy of the reader's set and re-score that document against the same
    reading: the gate must refuse it."""
    from lite_benchmark import MANIFESTS

    from ai.evaluation.dataset_contract import load_manifest
    from ai.evaluation.field_accuracy import evaluate_document_fields

    for sample, prediction, result in scored:
        right = {o.field_key for o in result.field_outcomes if o.outcome == 'CORRECT'}
        labels = [label for label in sample.fields if label.field_key in right and label.value_type in CHANGE]
        if prediction is not None and labels:
            break
    else:
        return ['no correctly read field to change']
    key, kind = labels[0].field_key, sample.document_type
    folder = manifest or ROOT / 'ai' / 'manifests'
    data = json.loads((folder / MANIFESTS[kind]).read_text(encoding='utf-8'))
    raw = next(s for s in data['samples'] if s['sample_id'] == sample.sample_id)
    label = next(f for f in raw['fields'] if f['field_key'] == key)
    before = label['normalized_value']
    label['value'] = label['normalized_value'] = CHANGE[label['value_type']](before)
    with tempfile.TemporaryDirectory(prefix='eval-gate-') as scratch:
        copy = Path(scratch) / MANIFESTS[kind]
        copy.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        changed = next(s for s in load_manifest(copy).samples if s.sample_id == sample.sample_id)
    after = evaluate_document_fields(changed, prediction)
    lost = result.denominators.correct - after.denominators.correct
    cell = summary['by_type'][kind]
    copy_summary = {**summary, 'correct': summary['correct'] - lost,
                    'by_type': {**summary['by_type'], kind: {**cell, 'correct': cell['correct'] - lost}}}
    problems = compare_reader(baseline, copy_summary)
    print(f"self-check, reader: a copy with {sample.sample_id} {key} {before!r} -> {label['value']!r} -> "
          + ('refused: ' + '; '.join(problems) if problems else 'NOT refused'))
    return [] if problems else [f'the reader copy with {sample.sample_id} {key} changed was not refused']


def compare_reader(baseline: dict | None, now: dict) -> list[str]:
    if baseline is None:
        return ['no reader baseline: run with --write']
    if (now['documents'], now['eligible']) != (baseline['documents'], baseline['eligible']):
        return [(f"the reader's set has {now['documents']} documents and {now['eligible']} labelled fields, the "
                f"baseline {baseline['documents']} and {baseline['eligible']}: record a new baseline with --write")]
    problems = []
    if now['correct'] < baseline['correct']:
        problems.append(f"fields read correctly {now['correct']}/{now['eligible']}, baseline {baseline['correct']}")
    for kind, cell in now['by_type'].items():
        before = baseline['by_type'].get(kind)
        if before and cell['correct'] < before['correct']:
            problems.append(f"{kind}: {cell['correct']}/{cell['eligible']}, baseline {before['correct']}")
    return problems


# The gate -----------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--only', choices=('ask', 'reader'), help='check one set')
    parser.add_argument('--golden', type=Path, help='the Ask set to score (default: the golden questions)')
    parser.add_argument('--manifest', type=Path, help="a folder with a copy of the reader's set and its files")
    parser.add_argument('--baselines', type=Path, default=BASELINES)
    parser.add_argument('--self-check', action='store_true',
                        help='also score a copy of each set with one expected answer changed; it must fail')
    parser.add_argument('--write', action='store_true', help='record the results as the new baselines')
    args = parser.parse_args(argv)
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'  # never read a .env: no keys, no shared database
    os.environ['AI_EXTRACTION'] = 'off'

    baselines = json.loads(args.baselines.read_text(encoding='utf-8')) if args.baselines.exists() else {}
    results, problems = {}, []
    if args.only in (None, 'ask'):
        import assistant_eval

        golden = (args.golden or assistant_eval.GOLDEN).resolve()
        results['ask'], scored = run_ask(golden)
        problems += [f'Ask: {p}' for p in compare_ask(baselines.get('ask'), results['ask'])]
        if args.self_check and baselines.get('ask'):
            problems += [f'self-check: {p}' for p in ask_self_check(golden, scored, results['ask'], baselines['ask'])]
    if args.only in (None, 'reader'):
        results['reader'], scored = run_reader(args.manifest.resolve() if args.manifest else None)
        problems += [f'Reader: {p}' for p in compare_reader(baselines.get('reader'), results['reader'])]
        if args.self_check and baselines.get('reader'):
            problems += [f'self-check: {p}' for p in reader_self_check(args.manifest, scored, results['reader'],
                                                                       baselines['reader'])]

    print('\nResults (the format of evaluation/baselines.json):')
    print(json.dumps(results, indent=1))
    if args.write:
        args.baselines.parent.mkdir(parents=True, exist_ok=True)
        args.baselines.write_text(json.dumps({**baselines, **results}, indent=1) + '\n', encoding='utf-8')
        print(f'Recorded {", ".join(results)} in {_relative(args.baselines)}.')
        return 0
    for name, now in results.items():
        before = baselines.get(name) or {}
        if before and now['correct'] > before['correct'] and now.get('questions', now.get('eligible')) == \
                before.get('questions', before.get('eligible')):
            print(f"{name}: better than the baseline ({now['correct']} > {before['correct']}); "
                  'record it with --write in the pull request that made it better.')
    if problems:
        print('\nEVAL_GATE_FAILED')
        for problem in problems:
            print(f'  {problem}')
        return 1
    print('\nEVAL_GATE_PASSED: no set is worse than its baseline.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
