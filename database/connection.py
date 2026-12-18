import os
import queue
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

DEFAULT_STATEMENT_TIMEOUT_MS = 60_000
ENCRYPTED_SSLMODES = frozenset({"require", "verify-ca", "verify-full"})
UNENCRYPTED_DATABASE_ERROR = ("In production DATABASE_URL must use an encrypted connection: "
                              "sslmode=require, verify-ca or verify-full.")
APP_ENVIRONMENTS = ("production", "development", "test")


def on_render(environ=None):
    """Render sets RENDER on every service it runs."""
    return bool(((os.environ if environ is None else environ).get("RENDER") or "").strip())


def app_env(environ=None):
    """Which deployment this is: production, development or test (SEC-04), from APP_ENV.

    On Render an unset APP_ENV counts as production. Unset anywhere else gives "", and any other value is returned
    as written (lower-cased); `app_env_problem` says which of these the API refuses to start with."""
    env = os.environ if environ is None else environ
    value = (env.get("APP_ENV") or "").strip().lower()
    if not value and on_render(env):
        return "production"
    return value


def app_env_problem(environ=None):
    """Why the API must not start with this APP_ENV, or None (checked first in main.lifespan)."""
    env = app_env(environ)
    if env not in APP_ENVIRONMENTS:
        return "APP_ENV must be production, development or test (on Render an unset APP_ENV counts as production)."
    if env != "production" and on_render(environ):
        return "on Render APP_ENV must be production (development and test switch off the production checks)."
    return None


def is_production_env(environ=None):
    """Production rules apply on Render whatever APP_ENV says, and elsewhere unless APP_ENV says development or
    test. A misspelt value counts as production (fail closed); only a local run with APP_ENV unset does not, and
    the API refuses to start that way."""
    return on_render(environ) or app_env(environ) not in ("development", "test", "")


def statement_timeout_ms(environ=None):
    """DB_STATEMENT_TIMEOUT_MS: longest a statement may run (default 60 s). 0 switches it off; production refuses
    to start with 0 (main.py). An unreadable value keeps the default."""
    raw = ((os.environ if environ is None else environ).get("DB_STATEMENT_TIMEOUT_MS") or "").strip()
    try:
        return max(0, int(raw)) if raw else DEFAULT_STATEMENT_TIMEOUT_MS
    except ValueError:
        return DEFAULT_STATEMENT_TIMEOUT_MS


def encryption_options(url, environ=None):
    """In production the database connection must be encrypted (SEC-04).

    A URL that names no sslmode gets sslmode=require; one that names a weaker mode (disable, allow, prefer) is
    refused, so a typo cannot send the books in clear text. Outside production nothing changes."""
    env = os.environ if environ is None else environ
    if not is_production_env(env):
        return {}
    named = parse_qs(urlsplit(url).query).get("sslmode", [""])[-1] or env.get("PGSSLMODE", "")
    mode = named.strip().lower()
    if mode in ENCRYPTED_SSLMODES:
        return {}
    if mode:
        raise RuntimeError(UNENCRYPTED_DATABASE_ERROR)
    return {"sslmode": "require"}


class TimedCursor(psycopg.Cursor):
    """Every cursor of `connect()`: starts each transaction with `SET LOCAL statement_timeout` (SEC-04).

    Neon's pooled endpoint (PgBouncer in transaction mode) may run each transaction on a different server
    connection, and a session `SET` stays behind on the one it ran on, where another client inherits it. A
    `SET LOCAL` as the transaction's first statement holds wherever the transaction runs and ends with it; it is
    what Neon's pooling guide recommends. psycopg opens a transaction on the first statement after a commit or
    rollback (status IDLE), so that is where it goes: one extra round trip per transaction.

    `execute`, `executemany`, `stream` and `copy` all go through here. Not covered: an autocommit connection
    (`connect()` never makes one), and a `with db.transaction():` block that is itself the first thing on an idle
    connection (psycopg sends that BEGIN without a cursor; every block in the code today follows a query, so it is a
    savepoint inside a covered transaction). Covering that needs a `psycopg.Connection` subclass opened with its own
    `connect()`, which would bypass `psycopg.connect`, the seam existing connection tests patch; it is a follow-up in
    docs/specs/SEC-04.md. The optional `ALTER ROLE ... SET statement_timeout` in docs/security/debug/SEC-04.md
    covers both on the server."""

    def _start_with_timeout(self):
        conn = self.connection
        if conn.autocommit or conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
            return
        timeout = statement_timeout_ms()
        if timeout:  # an int we parsed, so formatting it into SET (which takes no parameters) is safe
            super().execute(f"SET LOCAL statement_timeout = {int(timeout)}", prepare=False)

    def execute(self, query, params=None, **kwargs):
        self._start_with_timeout()
        return super().execute(query, params, **kwargs)

    def executemany(self, query, params_seq, **kwargs):
        self._start_with_timeout()
        return super().executemany(query, params_seq, **kwargs)

    def stream(self, query, params=None, **kwargs):
        self._start_with_timeout()  # now, not at the first row: the generator sends its query only when iterated
        return super().stream(query, params, **kwargs)

    def copy(self, statement, params=None, **kwargs):
        self._start_with_timeout()
        return super().copy(statement, params, **kwargs)


def _open(url):
    options = {**encryption_options(url), "cursor_factory": TimedCursor}
    try:
        return psycopg.connect(url, row_factory=dict_row, connect_timeout=5, **options)
    except psycopg.errors.ConnectionTimeout:
        # A stall while establishing a connection is transient under OCR load, and
        # no statement has run, so one retry is safe. A second timeout still surfaces.
        return psycopg.connect(url, row_factory=dict_row, connect_timeout=5, **options)


# Optional reuse of idle connections. A new TLS connection to a remote database costs
# about 0.8 s, which every request paid; DB_POOL_SIZE>0 keeps up to that many idle.
# Off by default, so behaviour is unchanged unless a deployment turns it on.
_idle = queue.LifoQueue()
_STALE_SECONDS = 60


class _Pooled:
    """`with connect() as db:` exactly as before: commit on success, roll back on error.
    Only a connection that ends idle and clean is kept; anything else is closed."""

    def __init__(self, url, size):
        self._url, self._size, self._conn = url, size, None

    def __enter__(self):
        while True:
            try:
                conn, idle_since = _idle.get_nowait()
            except queue.Empty:
                self._conn = _open(self._url)
                # Long-lived connections behind a transaction pooler (PgBouncer) must not
                # rely on server-side prepared statements.
                self._conn.prepare_threshold = None
                return self._conn
            if conn.closed:
                continue
            if time.monotonic() - idle_since > _STALE_SECONDS:
                try:
                    conn.execute("SELECT 1")
                    conn.commit()
                except psycopg.Error:
                    conn.close()
                    continue
            self._conn = conn
            return conn

    def __exit__(self, exc_type, exc, tb):
        conn, self._conn = self._conn, None
        try:
            if exc_type is None:
                conn.commit()
            else:
                conn.rollback()
        except psycopg.Error:
            conn.close()
            raise
        finally:
            reusable = (not conn.closed and conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
                        and not conn.autocommit and _idle.qsize() < self._size)
            if reusable:
                _idle.put((conn, time.monotonic()))
            elif not conn.closed:
                conn.close()
        return False


def connect():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Configure DATABASE_URL in the backend .env file.")
    if not url.startswith(("postgresql://", "postgres://")):
        raise RuntimeError("DATABASE_URL must be a full PostgreSQL URL.")
    try:
        size = int(os.environ.get("DB_POOL_SIZE", "0"))
    except ValueError:
        size = 0
    if size > 0:
        return _Pooled(url, min(size, 32))
    return _open(url)
