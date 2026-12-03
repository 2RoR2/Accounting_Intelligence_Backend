"""scripts/reimage_demo_cases.py on the real schema (disposable loopback PostgreSQL, local document store).

KNT is seeded with the AI demo cases and the close demo cases. Three cases are then put back to an old plain image (the
state a database seeded before the realistic layouts is in). The dry run must list exactly those three and write
nothing; --apply must replace their files and change only file_size_bytes and file_hash_sha256 on their rows, leaving
every other column, the read values, line items, records and audit rows as they were; Fraud Shield must give the same
answers; a second run must find nothing to do. Skipped without TEST_DATABASE_URL.
"""
import hashlib
import io
import os
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from database.schema_compatibility import apply_migrations
from services.admin.demo_company import _remote_destination
from services.admin.knt_reset import reset
from services.admin.knt_seed import locked_database
from services.insights import demo_reimage
from services.insights.demo_documents import render_bill
from tests.integration.test_fraud_inbox_postgres import _client, _get, _sessions

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
OLD = ('AIDEMO-sel-nov-BL-0098.jpg', 'AIDEMO-hs-2-HS1001.jpg', 'CLOSEDEMO-ken-oct-KCS-1023.jpg')


@pytest.fixture(scope='module')
def books(tmp_path_factory):
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires a disposable loopback TEST_DATABASE_URL')
    if _remote_destination(url, os.environ):
        pytest.fail('These tests require a disposable loopback PostgreSQL database')
    tmp = tmp_path_factory.mktemp('demo-reimage')
    name = 'test_reimage_' + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path='/' + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {'DATABASE_URL': target, 'APP_ENV': 'development', 'S3_BUCKET': '', 'DB_POOL_SIZE': '0',
                       'AUTH_SECRET': 'synthetic-auth-secret-for-reimage-tests', 'AI_ASSIST': 'on',
                       'DOCUMENT_STORAGE_PATH': str(tmp / 'objects'), 'AI_EXTRACTION': 'off'}.items():
        patch.setenv(key, value)
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / 'database/PostgreSQL Database schema.sql', ROOT / 'database/migrations')
        with locked_database() as connect:
            reset(connect, tmp / 'pack', 'FixtureDemo!2026')
        from services.close import demo_cases as close_cases
        from services.insights import demo_cases as ai_cases
        ai_cases.seed(connect, apply=True, out=lambda _line: None)
        close_cases.seed(connect, apply=True, out=lambda _line: None)
        yield {'connect': connect, **_sessions(connect)}
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


def _plain_jpeg(text: str) -> bytes:
    """Stands in for the old plain-text page."""
    from PIL import Image, ImageDraw

    image = Image.new('RGB', (1000, 1300), 'white')
    ImageDraw.Draw(image).text((80, 80), text, fill='black')
    buffer = io.BytesIO()
    image.save(buffer, 'JPEG', quality=85)
    return buffer.getvalue()


def _make_old(connect, filename):
    with connect() as db:
        row = db.execute('SELECT id,storage_path FROM documents WHERE original_filename=%s', (filename,)).fetchone()
        data = _plain_jpeg(filename)
        Path(row['storage_path']).write_bytes(data)
        db.execute('UPDATE documents SET file_size_bytes=%s, file_hash_sha256=%s WHERE id=%s',
                   (len(data), hashlib.sha256(data).hexdigest(), row['id']))
    return Path(row['storage_path']), data


def _snapshot(connect):
    """Everything about the demo case documents except file bytes, keyed by file name."""
    with connect() as db:
        documents = {row['original_filename']: dict(row) for row in db.execute(
            """SELECT * FROM documents WHERE original_filename LIKE 'AIDEMO-%' OR original_filename LIKE 'CLOSEDEMO-%'""")}
        ids = [row['id'] for row in documents.values()]
        fields = db.execute("""SELECT document_id,field_key,raw_value,normalized_value,current_value FROM field_predictions
            WHERE document_id=ANY(%s) ORDER BY document_id,field_key""", (ids,)).fetchall()
        lines = db.execute("""SELECT document_id,line_number,description,quantity,unit_price,amount FROM line_items
            WHERE document_id=ANY(%s) ORDER BY document_id,line_number""", (ids,)).fetchall()
        records = db.execute("""SELECT document_id,supplier_name,invoice_number,invoice_date,total_amount,revision_number
            FROM standardised_records WHERE document_id=ANY(%s) ORDER BY document_id,revision_number""", (ids,)).fetchall()
        audit = db.execute('SELECT count(*) AS n FROM audit_logs').fetchone()['n']
    return documents, fields, lines, records, audit


def _file(row) -> bytes:
    return Path(row['storage_path']).read_bytes()


def test_reimage_replaces_only_the_old_files_and_their_two_fields(books):
    connect = books['connect']
    with closing(_client()) as client:
        fraud_before = _get(client, books['admin'], '/api/insights/fraud/summary')
    lines = []
    fresh = demo_reimage.run(connect, out=lines.append)
    assert len(fresh) == 11 and {item.status for item in fresh} == {'up to date'}  # seeded with the new layouts

    for filename in OLD:  # put three cases back to the old plain image
        _make_old(connect, filename)
    before = _snapshot(connect)
    old_files = {name: _file(row) for name, row in before[0].items()}

    lines.clear()
    planned = demo_reimage.run(connect, out=lines.append)  # dry run
    assert sorted(item.filename for item in planned if item.status == 'replace') == sorted(OLD)
    assert lines[0] == '11 demo case documents checked; 3 to replace.'
    assert lines[-1].startswith('Dry run: nothing written.')
    assert _snapshot(connect) == before
    assert {name: _file(row) for name, row in before[0].items()} == old_files

    done = demo_reimage.run(connect, apply_changes=True, out=lines.append)
    assert sorted(item.filename for item in done if item.status == 'replaced') == sorted(OLD)
    after = _snapshot(connect)
    assert after[1:] == before[1:]  # read values, line items, records and audit rows untouched
    bills = dict(demo_reimage.cases())
    for name, row in after[0].items():
        old = before[0][name]
        changed = {column for column in row if row[column] != old[column]}
        if name in OLD:
            data = render_bill(bills[name])
            assert changed == {'file_size_bytes', 'file_hash_sha256'}
            assert _file(row) == data
            assert row['file_size_bytes'] == len(data) and row['file_hash_sha256'] == hashlib.sha256(data).hexdigest()
        else:
            assert changed == set() and _file(row) == old_files[name]

    with closing(_client()) as client:
        assert _get(client, books['admin'], '/api/insights/fraud/summary') == fraud_before
    again = demo_reimage.run(connect, apply_changes=True, out=lambda _line: None)
    assert {item.status for item in again} == {'up to date'}


def test_a_file_that_cannot_be_written_leaves_the_row_unchanged(books):
    connect = books['connect']
    path, data = _make_old(connect, 'AIDEMO-pk-1-PAS-2611-07.jpg')
    before = _snapshot(connect)

    def broken(_path, _data):
        raise OSError('disk full')

    with pytest.raises(OSError):
        demo_reimage.run(connect, apply_changes=True, out=lambda _line: None, write=broken)
    assert _snapshot(connect) == before
    assert path.read_bytes() == data
    demo_reimage.run(connect, apply_changes=True, out=lambda _line: None)
    assert {item.status for item in demo_reimage.run(connect, out=lambda _line: None)} == {'up to date'}
