"""The inline queue supervisor leaves an idle database alone and still runs every job (OPS-01).

Runs the real supervisor thread, dispatcher, claim fence and lease recovery against the full schema in a
disposable database under the loopback TEST_DATABASE_URL. Only the extraction itself is replaced: it
claims, marks the document read and completes the attempt through the normal fences.
Synthetic data only.
"""
import hashlib
import os
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

from database import connection
from services.queue import attempts, inline, jobs

pytestmark = pytest.mark.runtime_defaults

SCHEMA_FILE = Path(__file__).resolve().parents[2] / 'database' / 'PostgreSQL Database schema.sql'


@pytest.fixture()
def queue_db(monkeypatch):
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires the disposable local TEST_DATABASE_URL')
    parts = urlsplit(url)
    assert parts.hostname in {'127.0.0.1', 'localhost', '::1'}
    name = 'idle_queue_' + uuid4().hex
    with psycopg.connect(url, autocommit=True) as db:
        db.execute('CREATE DATABASE ' + name)
    target = parts._replace(path='/' + name).geturl()
    for key in ('QUEUE_TENANT_ID', 'QUEUE_OWNER_ID', 'QUEUE_MIN_UPLOADED_AT', 'QUEUE_REPLAY_DOCUMENT_IDS'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('DATABASE_URL', target)
    monkeypatch.setenv('DB_POOL_SIZE', '0')
    monkeypatch.setenv('QUEUE_BACKEND', 'inline')
    monkeypatch.setenv('INLINE_WORKERS', '1')
    monkeypatch.setenv('INLINE_SUPERVISOR', 'true')
    monkeypatch.setenv('INLINE_RECOVER_ON_START', 'true')
    monkeypatch.setenv('INLINE_STALE_LEASE_SECONDS', '90')
    monkeypatch.setenv('QUEUE_SUPERVISOR_INTERVAL_SECONDS', '1')
    monkeypatch.setenv('QUEUE_SUPERVISOR_IDLE_SECONDS', '0')

    def connect():
        return psycopg.connect(target, row_factory=dict_row)

    # Count every connection the application opens (DB_POOL_SIZE=0: one per connect()).
    opened = []
    real_open = connection._open
    monkeypatch.setattr(connection, '_open', lambda u: opened.append(time.monotonic()) or real_open(u))
    monkeypatch.setattr(jobs, '_execute_claimed', _fake_extraction)
    try:
        with connect() as db:
            db.execute(SCHEMA_FILE.read_text(encoding='utf-8-sig'))
            tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
                VALUES ('Synthetic Idle Co','IDLE-REG','admin@idle.test') RETURNING id""").fetchone()['id']
            owner = db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
                VALUES (%s,'Idle Accountant','accountant@idle.test','accountant','active') RETURNING id""",
                               (tenant,)).fetchone()['id']
        yield {'connect': connect, 'tenant': str(tenant), 'owner': str(owner), 'opened': opened}
    finally:
        inline.stop_supervisor()
        with psycopg.connect(url, autocommit=True) as db:
            db.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')


def _fake_extraction(document_id, claim):
    """Stands in for OCR and persistence: same claim fence, same completion path."""
    with connection.connect() as db:
        document, _ = attempts.lock_claim(db, claim)
        db.execute("UPDATE documents SET status='extracted',updated_at=clock_timestamp() WHERE id=%s",
                   (document['id'],))
        attempts.complete(db, claim, document)
    return {'status': 'COMPLETED'}


def _document(ctx, status='uploaded'):
    label = uuid4().hex
    with ctx['connect']() as db:
        return str(db.execute("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,
                mime_type,file_size_bytes,file_hash_sha256,status)
            VALUES (%s,%s,%s,'bill','accounts_payable','synthetic/none.pdf','application/pdf',100,%s,%s) RETURNING id""",
                                  (ctx['tenant'], ctx['owner'], label + '.pdf',
                                   hashlib.sha256(label.encode()).hexdigest(), status)).fetchone()['id'])


def _state(ctx, document_id):
    with ctx['connect']() as db:
        doc = db.execute('SELECT status FROM documents WHERE id=%s', (document_id,)).fetchone()['status']
        job_rows = db.execute("""SELECT status,last_error FROM pending_jobs WHERE document_id=%s
            ORDER BY created_at, status""", (document_id,)).fetchall()
    return doc, [(r['status'], r['last_error']) for r in job_rows]


def _wait(predicate, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return False


def _idle():
    return inline.status()['idle']


def _connections_while_idle(ctx, seconds):
    before = len(ctx['opened'])
    time.sleep(seconds)
    return len(ctx['opened']) - before


def test_an_idle_supervisor_opens_no_connection_and_an_upload_is_still_read(queue_db):
    ctx = queue_db
    assert inline.start_supervisor()
    assert _wait(_idle), 'with no open job the supervisor must stop polling'
    # Three polling intervals pass without a single connection.
    assert _connections_while_idle(ctx, 3.5) == 0

    # What the upload route does: schedule in the request transaction, then wake dispatch.
    document = _document(ctx)
    with ctx['connect']() as db:
        job = attempts.schedule_document(db, document, ctx['tenant'])
    attempts.dispatch_scheduled(str(job['id']))

    assert _wait(lambda: _state(ctx, document) == ('extracted', [('succeeded', None)]))
    # The finishing worker thread checks once more for waiting work, then everything settles.
    time.sleep(1.5)
    assert _wait(_idle), 'after the last job the supervisor goes quiet again'
    assert _connections_while_idle(ctx, 3.5) == 0


def test_a_lease_left_by_a_stopped_process_is_recovered_after_a_restart(queue_db):
    """A deploy or crash killed the process mid-document: the lease is still valid for 20 minutes but
    nobody has heartbeated it for 10. The new process must retry it, then go idle."""
    ctx = queue_db
    document = _document(ctx, status='processing')
    with ctx['connect']() as db:
        db.execute("""INSERT INTO pending_jobs(tenant_id,document_id,status,attempt_count,max_attempts,dispatch_count,
                next_attempt_at,dispatch_token,dispatched_at,dispatch_expires_at,claim_token,claimed_at,heartbeat_at,
                processing_expires_at,created_at,updated_at)
            VALUES (%s,%s,'processing',1,3,1,now()-interval '11 minutes',%s,now()-interval '11 minutes',
                now()-interval '6 minutes',%s,now()-interval '10 minutes',now()-interval '10 minutes',
                now()+interval '20 minutes',now()-interval '11 minutes',now()-interval '10 minutes')""",
                   (ctx['tenant'], document, str(uuid4()), str(uuid4())))

    assert inline.start_supervisor()  # the API lifespan after the restart
    assert _wait(lambda: _state(ctx, document) == ('extracted', [('failed', 'LEASE_EXPIRED'), ('succeeded', None)]))
    time.sleep(1.5)
    assert _wait(_idle)
    assert _connections_while_idle(ctx, 2.5) == 0


def test_a_fresh_lease_from_another_live_process_keeps_the_supervisor_watching(queue_db):
    """A lease that is still being heartbeated is never cut, and its open job keeps the supervisor polling
    so it can recover the job if that process stops."""
    ctx = queue_db
    document = _document(ctx, status='processing')
    with ctx['connect']() as db:
        db.execute("""INSERT INTO pending_jobs(tenant_id,document_id,status,attempt_count,dispatch_count,
                dispatch_token,dispatched_at,dispatch_expires_at,claim_token,claimed_at,heartbeat_at,processing_expires_at)
            VALUES (%s,%s,'processing',1,1,%s,now(),now()+interval '5 minutes',%s,now(),now(),
                now()+interval '30 minutes')""", (ctx['tenant'], document, str(uuid4()), str(uuid4())))

    assert inline.start_supervisor()
    time.sleep(2.5)
    assert not _idle()
    assert len(ctx['opened']) >= 6, 'an open job is polled every interval'
    assert _state(ctx, document) == ('processing', [('processing', None)])


def test_a_held_job_is_dispatched_when_it_falls_due(queue_db):
    """A pending job that is not due yet (a re-read hold, a retry back-off) keeps the supervisor polling."""
    ctx = queue_db
    document = _document(ctx, status='queued')
    with ctx['connect']() as db:
        db.execute("""INSERT INTO pending_jobs(tenant_id,document_id,status,next_attempt_at)
            VALUES (%s,%s,'pending',clock_timestamp()+interval '2 seconds')""", (ctx['tenant'], document))

    assert inline.start_supervisor()
    time.sleep(1)
    assert not _idle() and _state(ctx, document)[0] == 'queued'
    assert _wait(lambda: _state(ctx, document) == ('extracted', [('succeeded', None)]))
    assert _wait(_idle)


def test_a_job_another_process_added_is_found_on_the_next_request(queue_db):
    """No wake-up reaches this process when another one writes the job; the next HTTP request does."""
    ctx = queue_db
    assert inline.start_supervisor()
    assert _wait(_idle)
    document = _document(ctx, status='queued')
    with ctx['connect']() as db:
        db.execute("INSERT INTO pending_jobs(tenant_id,document_id,status) VALUES (%s,%s,'pending')",
                   (ctx['tenant'], document))
    time.sleep(1.5)
    assert _state(ctx, document)[0] == 'queued', 'idle means no polling'

    inline.nudge()  # within a minute of the last cycle: no extra cycle
    time.sleep(1.5)
    assert _state(ctx, document)[0] == 'queued'

    inline._last_cycle -= 61
    inline.nudge()
    assert _wait(lambda: _state(ctx, document) == ('extracted', [('succeeded', None)]))
    assert _wait(_idle)


def test_the_supervisor_stops_promptly_while_idle(queue_db):
    assert inline.start_supervisor()
    assert _wait(_idle)
    thread = inline._supervisor
    started = time.monotonic()
    inline.stop_supervisor()
    assert not thread.is_alive() and time.monotonic() - started < 2
