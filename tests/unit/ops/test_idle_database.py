"""An idle API must leave the database alone so Neon can scale it to zero (OPS-01). No database needed."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

import main
from services.queue import inline
from services.routes.workspace import routes as workspace_routes

pytestmark = pytest.mark.runtime_defaults


@pytest.fixture(autouse=True)
def quiet_supervisor(monkeypatch):
    monkeypatch.setenv('QUEUE_BACKEND', 'inline')
    monkeypatch.setenv('INLINE_WORKERS', '2')
    monkeypatch.setenv('QUEUE_SUPERVISOR_INTERVAL_SECONDS', '1')
    monkeypatch.setenv('QUEUE_SUPERVISOR_IDLE_SECONDS', '0')
    monkeypatch.setattr(inline, '_wake_dispatch', lambda: None)
    yield
    inline.stop_supervisor()
    with inline._lock:
        inline._inflight.clear()


def counting_cycle(monkeypatch, *, open_jobs=False, fail=False):
    cycles = []

    def cycle():
        cycles.append(time.monotonic())
        if fail:
            raise RuntimeError('database waking up')
        return 0, 0

    monkeypatch.setattr(inline, 'run_cycle', cycle)
    monkeypatch.setattr(inline, 'has_open_jobs', lambda: open_jobs)
    return cycles


def wait_for(predicate, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


# Health check ------------------------------------------------------------------------------------------------------

def test_the_health_check_never_opens_a_database_connection(monkeypatch):
    monkeypatch.setattr(workspace_routes, 'connect', lambda: pytest.fail('/api/health must not query the database'))
    monkeypatch.setattr(main, 'connect', lambda: pytest.fail('/api/health must not query the database'))
    answer = TestClient(main.app, raise_server_exceptions=False).get('/api/health')
    assert answer.status_code == 200 and answer.json() == {'status': 'ok'}


SECRET = 'ops01-unit-test-secret-0123456789abcdef0123456789'


@pytest.fixture()
def nudges(monkeypatch):
    calls = []
    monkeypatch.setenv('AUTH_SECRET', SECRET)
    monkeypatch.setattr(inline, 'nudge', lambda: calls.append(1))
    return calls


@pytest.mark.parametrize('method,path', [
    ('GET', '/api/health'), ('GET', '/'), ('GET', '/wp-login.php'), ('GET', '/.env'),
    ('GET', '/api/does-not-exist'), ('OPTIONS', '/api/documents'),
    ('GET', '/api/auth/me'),  # no session cookie: 401 before any query
])
def test_health_checks_scanners_and_signed_out_requests_never_wake_the_queue(nudges, method, path):
    TestClient(main.app, raise_server_exceptions=False).request(method, path)
    assert nudges == []


def test_a_forged_session_cookie_does_not_wake_the_queue(nudges):
    client = TestClient(main.app, raise_server_exceptions=False)
    client.cookies.set(main.ACCESS, 'not-a-signed-token')
    assert client.get('/api/auth/me').status_code >= 400
    assert nudges == []


def _request(path, cookie=None, method='GET'):
    from starlette.requests import Request
    headers = [(b'cookie', f'{main.ACCESS}={cookie}'.encode())] if cookie else []
    return Request({'type': 'http', 'method': method, 'path': path, 'headers': headers, 'query_string': b''})


def test_only_a_successful_signed_in_api_request_wakes_the_queue(nudges):
    from starlette.responses import Response

    from security.authentication import create_access_token
    token = create_access_token('11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222')
    main._nudge_queue_after(_request('/api/documents', token), Response(status_code=200))
    assert nudges == [1]
    for request, status in [(_request('/api/documents', token), 404), (_request('/api/documents', token), 401),
                            (_request('/api/documents', token), 500), (_request('/api/documents'), 200),
                            (_request('/api/health', token), 200), (_request('/dashboard', token), 200),
                            (_request('/api/documents', 'forged'), 200)]:
        main._nudge_queue_after(request, Response(status_code=status))
    assert nudges == [1]


# Supervisor --------------------------------------------------------------------------------------------------------

def test_with_no_open_job_the_supervisor_runs_one_cycle_and_waits(monkeypatch):
    cycles = counting_cycle(monkeypatch)
    assert inline.start_supervisor()
    assert wait_for(lambda: inline.status()['idle'])
    time.sleep(2.5)
    assert len(cycles) == 1


def test_an_open_job_keeps_the_supervisor_polling(monkeypatch):
    cycles = counting_cycle(monkeypatch, open_jobs=True)
    assert inline.start_supervisor()
    time.sleep(2.5)
    assert len(cycles) >= 3 and not inline.status()['idle']


def test_a_failing_cycle_keeps_polling_rather_than_going_idle(monkeypatch):
    cycles = counting_cycle(monkeypatch, fail=True)
    assert inline.start_supervisor()
    time.sleep(2.5)
    assert len(cycles) >= 3 and not inline.status()['idle']


def test_a_document_handed_to_a_worker_wakes_the_idle_supervisor(monkeypatch):
    from services.queue import attempts, jobs
    cycles = counting_cycle(monkeypatch)
    release = threading.Event()
    monkeypatch.setattr(jobs, 'process_inline_delivery', lambda d: release.wait(5))
    assert inline.start_supervisor()
    assert wait_for(lambda: inline.status()['idle'])
    inline.submit(attempts.Delivery('doc', 'job', 'tenant', 'token'))
    assert wait_for(lambda: len(cycles) >= 2)
    # While the document runs, its lease is watched every interval.
    assert wait_for(lambda: len(cycles) >= 3) and not inline.status()['idle']
    release.set()


def test_a_request_wakes_an_idle_supervisor_at_most_once_a_minute(monkeypatch):
    cycles = counting_cycle(monkeypatch)
    assert inline.start_supervisor()
    assert wait_for(lambda: inline.status()['idle'])
    inline.nudge()
    time.sleep(0.5)
    assert len(cycles) == 1
    inline._last_cycle -= 61
    inline.nudge()
    assert wait_for(lambda: len(cycles) == 2)


def test_nudge_does_nothing_without_a_supervisor():
    inline.nudge()  # QUEUE_BACKEND=rq or INLINE_SUPERVISOR=false: no thread, no error


def test_the_idle_safety_net_runs_a_cycle_after_its_wait(monkeypatch):
    cycles = counting_cycle(monkeypatch)
    monkeypatch.setattr(inline, 'idle_seconds', lambda: 1)
    assert inline.start_supervisor()
    assert wait_for(lambda: len(cycles) >= 2, seconds=4)


@pytest.mark.parametrize('value,expected', [('0', 0), ('60', 60), ('21600', 21600), ('86400', 86400)])
def test_idle_wait_accepts_zero_or_a_minute_to_a_day(monkeypatch, value, expected):
    monkeypatch.setenv('QUEUE_SUPERVISOR_IDLE_SECONDS', value)
    assert inline.idle_seconds() == expected


def test_idle_wait_defaults_to_six_hours(monkeypatch):
    monkeypatch.delenv('QUEUE_SUPERVISOR_IDLE_SECONDS', raising=False)
    assert inline.idle_seconds() == 21600


@pytest.mark.parametrize('value', ['30', '86401', 'never', '-1'])
def test_idle_wait_rejects_other_values(monkeypatch, value):
    monkeypatch.setenv('QUEUE_SUPERVISOR_IDLE_SECONDS', value)
    with pytest.raises(RuntimeError):
        inline.idle_seconds()


class _RecordingDb:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        return self

    def fetchone(self):
        return {'open': False}


def test_the_open_job_check_counts_only_unfinished_jobs_in_the_queue_scope(monkeypatch):
    import database.connection
    db = _RecordingDb()
    monkeypatch.setattr(database.connection, 'connect', lambda: db)
    tenant = '11111111-1111-4111-8111-111111111111'
    monkeypatch.setenv('QUEUE_TENANT_ID', tenant)
    assert inline.has_open_jobs() is False
    sql, params = db.calls[0]
    assert "j.status IN ('pending','dispatched','processing')" in sql
    assert 'j.tenant_id=%s::uuid' in sql and tenant in params
