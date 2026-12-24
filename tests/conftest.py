"""Session-wide safety: automated tests may only use a disposable loopback PostgreSQL.

database.connection loads .env at import time, so a shared database URL there would
otherwise reach integration tests that create schemas. Stop before any test connects.
"""
import os
import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

LOOPBACK_HOSTS = {'127.0.0.1', 'localhost', '::1'}
SHARED_TEMP, KEEP_SECONDS = '.pytest-tmp', 24 * 3600
PASSED = pytest.StashKey[bool]()


def unsafe_test_database(test_url, shared_url=None):
    """Return a reason the URL is unsafe for automated tests, or None when it is safe or unset."""
    if not test_url:
        return None
    try:
        target = urlsplit(test_url)
        host = (target.hostname or '').lower()
    except ValueError:
        return 'TEST_DATABASE_URL is not a valid URL'
    if host not in LOOPBACK_HOSTS:
        return f'TEST_DATABASE_URL host {host or "<none>"} is not a local disposable database'
    if shared_url:
        try:
            shared = urlsplit(shared_url)
            if (shared.hostname or '').lower() == host and shared.port == target.port and shared.path == target.path:
                return 'TEST_DATABASE_URL is the same database as DATABASE_URL'
        except ValueError:
            pass
    return None


def own_temp_folder(basetemp, pid, now):
    """The folder this run keeps its temporary files in: its own, inside pytest.ini's shared ``.pytest-tmp``.

    pytest empties the folder it is given when the first test asks for a temporary path. With one folder for every run,
    a second run in the same checkout deleted the files of the first in the middle of a test (FIXES-18C). A folder
    given on the command line is used as it is. What a failed run left is kept for a day."""
    if basetemp is None or Path(basetemp).name != SHARED_TEMP:
        return basetemp
    shared = Path(basetemp)
    shared.mkdir(exist_ok=True)
    for old in shared.iterdir():
        try:
            if now - old.stat().st_mtime > KEEP_SECONDS:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:  # another run removed it
            continue
    return str(shared / str(pid))


def pytest_sessionfinish(session, exitstatus):
    session.config.stash[PASSED] = exitstatus == 0


def pytest_unconfigure(config):
    folder = config.option.basetemp
    if config.stash.get(PASSED, False) and folder and Path(folder).parent.name == SHARED_TEMP:
        shutil.rmtree(folder, ignore_errors=True)


@pytest.hookimpl(tryfirst=True)  # before pytest reads the option for its temporary folders
def pytest_configure(config):
    from dotenv import dotenv_values
    config.addinivalue_line('markers', 'runtime_defaults: test the shipped defaults '
                            '(in-process queue, lite extraction engine) instead of the legacy ones')
    env_file = dotenv_values(Path(__file__).resolve().parents[1] / '.env')
    test_url = os.environ.get('TEST_DATABASE_URL', env_file.get('TEST_DATABASE_URL'))
    shared_url = os.environ.get('DATABASE_URL', env_file.get('DATABASE_URL'))
    reason = unsafe_test_database(test_url, shared_url)
    if reason:
        pytest.exit(f'Refusing to run tests: {reason}. Point it at a disposable local database '
                    'or set TEST_DATABASE_URL= (empty) to skip PostgreSQL tests.', returncode=4)
    config.option.basetemp = own_temp_folder(config.option.basetemp, os.getpid(), time.time())


@pytest.fixture(autouse=True)
def legacy_runtime_defaults(request, monkeypatch):
    """The existing suites were written against the Redis/RQ transport and the Docling
    parser path, and several clear os.environ entirely. Keep them on those paths by
    changing the built-in defaults; tests marked `runtime_defaults` use the shipped ones.
    An explicit QUEUE_BACKEND or EXTRACTION_ENGINE in a test still wins."""
    if request.node.get_closest_marker('runtime_defaults'):
        return
    import services.extraction.lite as lite
    import services.queue.backend as backend
    monkeypatch.setattr(lite, 'DEFAULT_ENGINE', 'docling')
    monkeypatch.setattr(backend, 'DEFAULT_BACKEND', 'rq')


@pytest.fixture(autouse=True)
def upload_rate_limit_off(monkeypatch):
    """The per-user upload limit (main.rate_limit) writes through main.connect, which route tests
    that patch a module's connect or use a disposable database do not provide. A test of the limit
    itself sets UPLOAD_RATE_LIMIT explicitly; the shipped default (60 per 10 minutes) is unchanged."""
    if 'UPLOAD_RATE_LIMIT' not in os.environ:
        monkeypatch.setenv('UPLOAD_RATE_LIMIT', '0')
