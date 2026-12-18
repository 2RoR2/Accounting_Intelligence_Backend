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
    if (env.get("APP_ENV") or "").strip().lower() != "production":
        return {}
    named = parse_qs(urlsplit(url).query).get("sslmode", [""])[-1] or env.get("PGSSLMODE", "")
    mode = named.strip().lower()
    if mode in ENCRYPTED_SSLMODES:
        return {}
    if mode:
        raise RuntimeError(UNENCRYPTED_DATABASE_ERROR)
    return {"sslmode": "require"}


def _apply_statement_timeout(conn):
    """A session setting, made before the caller's first transaction so `SET TRANSACTION ...` still works.

    A session SET, not a startup parameter: PgBouncer (Neon's pooled endpoint) refuses startup parameters it does
    not track. Through a transaction pooler the setting stays on the server connection; every client of this
    app sets the same value, so that is harmless (see docs/security/debug/SEC-04.md)."""
    timeout = statement_timeout_ms()
    if not timeout or not isinstance(conn, psycopg.Connection):
        return conn
    try:
        conn.autocommit = True
        conn.execute("SELECT set_config('statement_timeout', %s, false)", (f"{timeout}ms",))
        conn.autocommit = False
    except BaseException:
        conn.close()
        raise
    return conn


def _open(url):
    options = encryption_options(url)
    try:
        conn = psycopg.connect(url, row_factory=dict_row, connect_timeout=5, **options)
    except psycopg.errors.ConnectionTimeout:
        # A stall while establishing a connection is transient under OCR load, and
        # no statement has run, so one retry is safe. A second timeout still surfaces.
        conn = psycopg.connect(url, row_factory=dict_row, connect_timeout=5, **options)
    return _apply_statement_timeout(conn)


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
