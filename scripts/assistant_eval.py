"""Offline evaluation of Ask AccordAI on the KNT demo books (docs/ASSISTANT_EVAL.md).

Builds a disposable database next to TEST_DATABASE_URL (loopback only), loads the KNT books, asks every question of
tests/unit/assistant/golden_questions.json through services.assistant.agent.ask as the KNT local admin, and scores:

* correct: the question was handled the expected way (the expected first tool and arguments, the expected guide
  entry or small-talk reply, the expected refusal code, or "not yet" for an unknown question);
* answered: a books, follow-up, guide or small-talk question got a real answer (figures, or a "nothing found" note,
  a guide entry, or a friendly reply), not "not yet" and not a refusal.

Ask v3 topics: general (general guidance; offline the model is down, so the closest guide entry or "not yet" is the
expected fallback and "answered" counts a guide entry), multi (the expected tools ran in order and every books part
has its own section), offtopic (the friendly redirect, no model and no tool).

Offline (the default) no model is called: the provider is a stub that fails, so every answer comes from routing,
the guide, small talk or the deterministic fallback. With --live the configured providers are used (AI_PROVIDERS,
AI_ASSIST_MODEL, ...), with a pause between questions for free-tier rate limits.

    TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres python scripts/assistant_eval.py --write
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
GOLDEN = ROOT / 'tests/unit/assistant/golden_questions.json'
REPORT = ROOT / 'docs/ASSISTANT_EVAL.md'
TODAY = date(2026, 11, 27)  # the golden set's dates are written for this day (the KNT books end on 23 November)


class OfflineProvider:
    """A provider that is always unavailable: every answer must come from the server's own paths."""
    name, model = 'offline', 'none'

    def chat(self, *args, **kwargs):
        from services.extraction.ai.text_llm import TextModelError
        raise TextModelError('AI_OFFLINE_EVAL')


def _database(url: str):
    import psycopg
    from psycopg import sql

    from services.admin.demo_company import _remote_destination
    if _remote_destination(url, os.environ):
        sys.exit('The evaluation needs a disposable loopback PostgreSQL (TEST_DATABASE_URL).')
    name = 'assistant_eval_' + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    return name, urlsplit(url)._replace(path='/' + name).geturl()


def _drop(url: str, name: str) -> None:
    import psycopg
    from psycopg import sql
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(name)))


def _load_knt(target: str, folder: Path):
    import psycopg
    from psycopg.rows import dict_row

    from database.schema_compatibility import apply_migrations
    with psycopg.connect(target, row_factory=dict_row) as db:
        apply_migrations(db, ROOT / 'database/PostgreSQL Database schema.sql', ROOT / 'database/migrations')
    from database.connection import connect
    from services.admin.knt_reset import reset
    from services.admin.knt_seed import find_company, locked_database
    with locked_database() as locked:
        reset(locked, folder / 'pack', 'EvalOnly!2026')
    with connect() as db:
        tenant = find_company(db)
        admin = dict(db.execute("""SELECT id,tenant_id,name,role FROM users WHERE tenant_id=%s AND role='local_admin'
            ORDER BY created_at LIMIT 1""", (tenant['id'],)).fetchone())
        document = db.execute("""SELECT id FROM documents WHERE tenant_id=%s AND excluded_at IS NULL
            ORDER BY (status='exception') DESC, uploaded_at LIMIT 1""", (tenant['id'],)).fetchone()
    return connect, admin, str(document['id']) if document else None


def score(item: dict, result: dict, live: bool = False) -> tuple[bool, bool, str]:
    """(correct, answered, what happened) for one golden question."""
    topic = item['topic']
    first = result['toolsUsed'][0] if result['toolsUsed'] else None
    if topic == 'offtopic':
        from services.assistant.general import OFF_TOPIC_REPLY
        ok = result['kind'] == 'smalltalk' and result['answer'] == OFF_TOPIC_REPLY and not result['toolsUsed']
        return ok, ok, 'off-topic redirect' if ok else result['kind']
    if topic == 'general':
        if result['kind'] == 'general':
            return True, True, 'general guidance' + (f" ({result['model']})" if result['model'] else '')
        offline_ok = not live and result['fallback'] and result['kind'] in {'help', 'unknown'}
        shown = f"fallback: {result['kind']}" + (f" {(result['help'] or {}).get('id')}" if result['help'] else '')
        return offline_ok, result['kind'] == 'help', shown
    if topic == 'multi':
        sections = result.get('sections') or []
        books = [section for section in sections if section['kind'] == 'answer']
        ok = result['toolsUsed'][:len(item['tools'])] == item['tools'] and len(books) == len(item['tools'])
        if live and item.get('general'):
            ok = ok and any(section['kind'] == 'general' for section in sections)
        answered = bool(books) and all(section['text'] for section in books)
        kinds = '+'.join(section['kind'] for section in sections)
        return ok, answered, f"{len(sections)} sections ({kinds})" + (', fallback' if result['fallback'] else '')
    if item.get('refuse'):
        return result['refused'], False, 'refused' if result['refused'] else result['kind']
    if topic == 'unknown':
        ok = result['kind'] == 'unknown' and len(result['closest']) == 3
        return ok, False, 'not yet + closest' if ok else result['kind']
    if topic == 'smalltalk':
        ok = result['kind'] == 'smalltalk' and bool(result['answer'])
        return ok, ok, 'small talk' + (' + topics card' if result['capabilities'] else '')
    if topic == 'help':
        ok = result['kind'] == 'help' and (result['help'] or {}).get('id') == item['help']
        return ok, result['kind'] == 'help', f"guide: {(result['help'] or {}).get('id')}"
    answered = result['kind'] == 'answer' and bool(result['answer']) and not result['refused']
    ok = answered and first == item['tool']
    memory = result.get('memory') or {}
    if ok and memory.get('tool') == item['tool']:
        args = memory.get('args') or {}
        ok = all(str(args.get(key)) == str(value) for key, value in item['args'].items())
    shown = f'{first or "-"}, {len(result["facts"])} facts' + (', fallback' if result['fallback'] else '')
    return ok, answered, shown


def run(live: bool, pause: float) -> dict:
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        sys.exit('Set TEST_DATABASE_URL to a disposable loopback PostgreSQL.')
    name, target = _database(url)
    folder = Path(tempfile.mkdtemp(prefix='assistant-eval-'))
    os.environ.update({'DATABASE_URL': target, 'APP_ENV': 'development', 'S3_BUCKET': '', 'DB_POOL_SIZE': '0',
                       'AUTH_SECRET': 'synthetic-auth-secret-for-assistant-eval', 'AI_ASSIST': 'on',
                       'DOCUMENT_STORAGE_PATH': str(folder / 'objects')})
    try:
        connect, admin, document = _load_knt(target, folder)
        import main  # noqa: F401 - the report modules import main
        from services.assistant.agent import ask
        from services.assistant.config import assistant_providers
        providers = assistant_providers() if live else [OfflineProvider()]
        rows = []
        for item in json.loads(GOLDEN.read_text(encoding='utf-8'))['questions']:
            context = dict(item.get('context') or {})
            if context.get('documentId') and document:
                context['documentId'] = document
            started = time.perf_counter()
            result = ask(admin, item['question'], context, history=item.get('history'), providers=providers,
                         connect_fn=connect, today=TODAY)
            seconds = time.perf_counter() - started
            correct, answered, shown = score(item, result, live)
            rows.append({'id': item['id'], 'topic': item['topic'], 'question': item['question'], 'correct': correct,
                         'answered': answered, 'shown': shown, 'kind': result['kind'],
                         'model': result['model'], 'fallback': result['fallback'], 'seconds': round(seconds, 2)})
            if live and pause:
                time.sleep(pause)
        with connect() as db:
            audits = db.execute("""SELECT details::jsonb->>'modelCalls' AS calls, details::jsonb->>'tokens' AS tokens
                FROM audit_logs WHERE action='AI_ASSIST_ANSWER'""").fetchall()
        return {'rows': rows, 'live': live, 'modelCalls': sum(int(a['calls'] or 0) for a in audits),
                'tokens': sum(int(a['tokens'] or 0) for a in audits), 'audits': len(audits)}
    finally:
        _drop(url, name)


ANSWERABLE = {'books', 'follow-up', 'help', 'smalltalk', 'general', 'multi', 'offtopic'}
V3 = ('V', 'M', 'K', 'U03', 'U04', 'U05', 'U06', 'U07', 'X01', 'X02', 'U01', 'U02')


def markdown(report: dict) -> str:
    rows = report['rows']
    topics = Counter(row['topic'] for row in rows)
    answerable = [row for row in rows if row['topic'] in ANSWERABLE]
    answered = sum(row['answered'] for row in answerable)
    correct = sum(row['correct'] for row in rows)
    mode = 'live model' if report['live'] else 'offline (no model: routing, guide, small talk, fallback)'
    rate = f'{answered}/{len(answerable)} ({answered / len(answerable):.0%})'
    v3 = [row for row in rows if row['id'].startswith(V3)]
    v3_answerable = [row for row in v3 if row['topic'] in ANSWERABLE]
    v3_correct, v3_answered = sum(row['correct'] for row in v3), sum(row['answered'] for row in v3_answerable)
    lines = [
        f'Mode: {mode}; {len(rows)} questions; KNT demo books; today {TODAY.isoformat()}.',
        '',
        '| Measure | Result |', '|---|---|',
        f'| Answer rate (books, follow-ups, guide, small talk, general, multi-part, off topic) | {rate} |',
        f'| Correct handling (all questions) | {correct}/{len(rows)} ({correct / len(rows):.0%}) |',
        f'| Ask v3 questions: correct / answered | {v3_correct}/{len(v3)} / {v3_answered}/{len(v3_answerable)} |',
        f"| Audit rows written | {report['audits']} (one per question) |",
        f"| Model calls / tokens | {report['modelCalls']} / {report['tokens']} |",
        '', '| Topic | Questions | Correct | Answered |', '|---|---|---|---|',
    ]
    for topic in ('books', 'follow-up', 'help', 'smalltalk', 'general', 'multi', 'offtopic', 'refusal', 'unknown'):
        group = [row for row in rows if row['topic'] == topic]
        if group:
            lines.append(f"| {topic} | {topics[topic]} | {sum(r['correct'] for r in group)} | "
                         f"{sum(r['answered'] for r in group) if topic not in {'refusal', 'unknown'} else '-'} |")
    lines += ['', '| Id | Question | Handled as | Correct |', '|---|---|---|---|']
    for row in rows:
        question = row['question'].replace('|', '/')
        lines.append(f"| {row['id']} | {question} | {row['shown']} | {'yes' if row['correct'] else '**no**'} |")
    return '\n'.join(lines) + '\n'


def main_cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--live', action='store_true', help='use the configured model providers')
    parser.add_argument('--pause', type=float, default=8.0, help='seconds between live questions')
    parser.add_argument('--write', action='store_true', help=f'write the results section of {REPORT.name}')
    parser.add_argument('--json', type=Path, help='also save the raw rows as JSON')
    args = parser.parse_args()
    report = run(args.live, args.pause)
    text = markdown(report)
    print(text)
    if args.json:
        args.json.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    if args.write:
        marker = '<!-- eval:results -->'
        body = REPORT.read_text(encoding='utf-8') if REPORT.exists() else f'# Ask AccordAI evaluation\n\n{marker}\n'
        head = body.split(marker)[0]
        REPORT.write_text(f'{head}{marker}\n\n{text}', encoding='utf-8')


if __name__ == '__main__':
    main_cli()
