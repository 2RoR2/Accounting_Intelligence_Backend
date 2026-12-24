"""SEC-04: fail closed and expose less. One test (or a small group) per "Done when" item.

Synthetic values only. The PostgreSQL tests use TEST_DATABASE_URL (a disposable local database) and skip
without it; the session-timeout one also skips when that database has no schema loaded.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import logging
import os
import re
import subprocess
import sys
import types
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

import main
from database import connection
from database.schema_compatibility import apply_migrations
from security import upload_guard
from security.upload_guard import UploadSecurityError
from services.routes.reporting.routes import _safe_csv_cell

ROOT = Path(__file__).resolve().parents[3]
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
HEX_ID = re.compile(r"^[0-9a-f]{32}$")
SAFE_PRODUCTION = {"APP_ENV": "production",
                   "DATABASE_URL": "postgresql://app:synthetic-pass@db.example.test/books?sslmode=require"}


def client():
    return TestClient(main.app, raise_server_exceptions=False)


# 1. /docs, /redoc and /openapi.json are off in production (review: on only with APP_ENV=development) --------------

@pytest.mark.parametrize("settings,expected", [
    ({"APP_ENV": "production"}, "[404, 404, 404]"),
    ({"APP_ENV": "test"}, "[404, 404, 404]"),
    ({}, "[404, 404, 404]"),  # unset: the API would refuse to start, and the pages are off regardless
    ({"RENDER": "true"}, "[404, 404, 404]"),  # Render with APP_ENV unset counts as production
    ({"RENDER": "true", "APP_ENV": "development"}, "[404, 404, 404]"),  # never on Render (and refused at start)
    ({"APP_ENV": "development"}, "[200, 200, 200]"),
])
def test_api_docs_are_on_only_in_development(settings, expected):
    # A fresh interpreter, because the app reads APP_ENV when it is built. No lifespan runs, so no database.
    script = ("from fastapi.testclient import TestClient; import main; c = TestClient(main.app); "
              "print([c.get(p).status_code for p in ('/docs', '/redoc', '/openapi.json')])")
    env = {key: value for key, value in os.environ.items() if key not in ("APP_ENV", "RENDER")}
    env.update({**settings, "PYTHON_DOTENV_DISABLED": "1"})
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True, check=False,
                          timeout=180)
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip().splitlines()[-1] == expected


# 1b. APP_ENV is one shared rule, and a missing or misspelt value cannot pass as "not production" -------------------

@pytest.mark.parametrize("settings,env,production", [
    ({"APP_ENV": "production"}, "production", True),
    ({"APP_ENV": " Production "}, "production", True),
    ({"APP_ENV": "development"}, "development", False),
    ({"APP_ENV": "test"}, "test", False),
    ({"RENDER": "true"}, "production", True),
    ({"RENDER": "true", "APP_ENV": "development"}, "development", True),  # Render is production whatever it says
    ({"RENDER": "true", "APP_ENV": "test"}, "test", True),
    ({"APP_ENV": "prod"}, "prod", True),  # misspelt: production rules, and refused at start
    ({}, "", False),  # unset off Render: refused at start
])
def test_app_env_is_one_shared_rule(settings, env, production):
    assert connection.app_env(settings) == env
    assert connection.is_production_env(settings) is production


@pytest.mark.parametrize("settings,refused", [
    ({"APP_ENV": "production"}, None), ({"APP_ENV": "development"}, None), ({"APP_ENV": "test"}, None),
    ({"RENDER": "true"}, None), ({"RENDER": "true", "APP_ENV": "production"}, None),
    ({}, "APP_ENV must be"), ({"APP_ENV": "prod"}, "APP_ENV must be"),
    ({"RENDER": "true", "APP_ENV": "development"}, "on Render APP_ENV must be production"),
    ({"RENDER": "true", "APP_ENV": "test"}, "on Render APP_ENV must be production"),
])
def test_app_env_problem(settings, refused):
    problem = connection.app_env_problem(settings)
    assert problem is None if refused is None else problem.startswith(refused)


@pytest.mark.parametrize("settings", [{}, {"APP_ENV": "prod"}, {"APP_ENV": "staging"},
                                      {"RENDER": "true", "APP_ENV": "development"},
                                      {"RENDER": "true", "APP_ENV": "test"}])
def test_start_is_refused_without_a_known_app_env(monkeypatch, settings):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)

    async def start():
        async with main.lifespan(main.app):
            pass
    with pytest.raises(RuntimeError, match="^Refusing to start: .*APP_ENV must be"):
        asyncio.run(start())


def test_production_rules_follow_the_shared_app_env(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("RENDER", "true")
    assert main.is_production()
    assert connection.encryption_options("postgresql://h/db") == {"sslmode": "require"}
    monkeypatch.setenv("APP_ENV", "development")  # a dashboard value on Render switches nothing off
    assert main.is_production() and connection.encryption_options("postgresql://h/db") == {"sslmode": "require"}
    monkeypatch.delenv("RENDER")  # a laptop
    assert not main.is_production() and connection.encryption_options("postgresql://h/db") == {}


# 2. A scanner error refuses the upload when scanning is on -----------------------------------------------------

def _fake_clamd(monkeypatch, *, error=None, status="OK"):
    class Scanner:
        def __init__(self, _socket):
            if error:
                raise error

        def instream(self, _stream):
            return {"stream": (status, None)}
    monkeypatch.setitem(sys.modules, "clamd", types.SimpleNamespace(ClamdUnixSocket=Scanner))


@pytest.mark.parametrize("mode", ["clamd", "required"])
def test_scanner_error_refuses_the_upload_when_scanning_is_on(monkeypatch, mode):
    monkeypatch.setenv("UPLOAD_MALWARE_SCAN", mode)
    _fake_clamd(monkeypatch, error=ConnectionRefusedError("no daemon"))
    with pytest.raises(UploadSecurityError) as raised:
        upload_guard.scan_for_malware(b"%PDF-1.7\n")
    assert raised.value.code == "UPLOAD_MALWARE_SCANNER_UNAVAILABLE"

    _fake_clamd(monkeypatch, status="ERROR")
    with pytest.raises(UploadSecurityError) as raised:
        upload_guard.scan_for_malware(b"%PDF-1.7\n")
    assert raised.value.code == "UPLOAD_MALWARE_SCAN_FAILED"


def test_scanner_error_is_a_coded_503_with_a_request_id(monkeypatch, caplog):
    monkeypatch.setenv("UPLOAD_MALWARE_SCAN", "clamd")
    _fake_clamd(monkeypatch, error=ConnectionRefusedError("no daemon"))
    with caplog.at_level(logging.WARNING, logger="security.refusals"), pytest.raises(main.HTTPException) as raised:
        main.validate_uploaded_bytes("invoice.pdf", b"%PDF-1.7\n")
    detail = raised.value.detail
    assert raised.value.status_code == 503 and detail["code"] == "UPLOAD_MALWARE_SCANNER_UNAVAILABLE"
    assert HEX_ID.match(detail["requestId"]) and raised.value.headers["X-Request-ID"] == detail["requestId"]
    assert f"request_id={detail['requestId']}" in caplog.text


def _erp_upload(monkeypatch):
    from starlette.requests import Request

    from services.routes.erp import attachments
    monkeypatch.setattr(attachments, "erp_user", lambda _request: {"id": "u-1", "tenant_id": "t-1"})
    monkeypatch.setattr(attachments, "connect", lambda: contextlib.nullcontext(None))
    monkeypatch.setattr(attachments, "_document", lambda *_args: {"id": "d-1"})
    monkeypatch.setattr(attachments, "sniff_media_type", lambda _head: "application/pdf")
    monkeypatch.setattr(attachments, "is_complete", lambda _data, _type: True)

    class Upload:
        filename = "receipt.pdf"

        async def read(self, _size):
            return b"%PDF-1.7\n%%EOF\n"
    request = Request({"type": "http", "method": "POST", "path": "/api/erp/attachments", "headers": [],
                       "state": {"request_id": "e" * 32}})
    with pytest.raises(main.HTTPException) as raised:
        asyncio.run(attachments.add_file("bill", "d-1", request, Upload()))
    return raised.value


def test_erp_attachment_scanner_error_is_a_coded_refusal(monkeypatch):
    monkeypatch.setenv("UPLOAD_MALWARE_SCAN", "clamd")
    _fake_clamd(monkeypatch, error=ConnectionRefusedError("no daemon"))
    refused = _erp_upload(monkeypatch)
    assert refused.status_code == 503
    assert refused.detail["code"] == "UPLOAD_MALWARE_SCANNER_UNAVAILABLE" and refused.detail["requestId"] == "e" * 32
    assert refused.headers["X-Request-ID"] == "e" * 32

    _fake_clamd(monkeypatch, status="FOUND")
    refused = _erp_upload(monkeypatch)
    assert refused.status_code == 422 and refused.detail["code"] == "UPLOAD_MALWARE_DETECTED"
    # The frontend shows `detail.message` for an object detail (src/lib/api/client.ts, readError), so the person
    # reads the same sentence as before SEC-04.
    assert refused.detail["message"] == "The attached file failed the malware scan."
    assert refused.detail["requestId"] == "e" * 32


@pytest.mark.parametrize("value,refused", [("", False), ("off", False), ("clamd", False), ("required", False),
                                           ("clamav", True), ("on", True)])
def test_an_unknown_scan_mode_is_refused_in_production(value, refused):
    problems = main.production_setting_problems({**SAFE_PRODUCTION, "UPLOAD_MALWARE_SCAN": value})
    assert problems == (["UPLOAD_MALWARE_SCAN must be off, clamd or required"] if refused else [])


def test_scanning_off_and_a_clean_scan_still_accept(monkeypatch):
    monkeypatch.setenv("UPLOAD_MALWARE_SCAN", "off")
    assert upload_guard.scan_for_malware(b"x") == "disabled"
    monkeypatch.setenv("UPLOAD_MALWARE_SCAN", "clamd")
    _fake_clamd(monkeypatch, status="OK")
    assert upload_guard.scan_for_malware(b"x") == "clamd"


# 3. In production a cap of 0 or a switched-off injection guard refuses to start ----------------------------------

@pytest.mark.parametrize("name", main.PRODUCTION_CAPS)
def test_a_cap_of_zero_is_refused_in_production(name):
    assert main.production_setting_problems(SAFE_PRODUCTION) == []
    assert main.production_setting_problems({**SAFE_PRODUCTION, name: "0"}) == [f"{name} must be above 0"]
    assert main.production_setting_problems({**SAFE_PRODUCTION, name: "-5"}) == [f"{name} must be above 0"]
    assert main.production_setting_problems({**SAFE_PRODUCTION, name: "lots"}) == [f"{name} must be a whole number"]
    assert main.production_setting_problems({**SAFE_PRODUCTION, name: "40"}) == []


@pytest.mark.parametrize("value", ["off", "OFF", "0", "false", "no"])
def test_injection_guard_off_is_refused_in_production(value):
    assert main.production_setting_problems({**SAFE_PRODUCTION, "AI_INJECTION_GUARD": value}) == [
        "AI_INJECTION_GUARD must not be off"]
    assert main.production_setting_problems({**SAFE_PRODUCTION, "AI_INJECTION_GUARD": "on"}) == []


def test_production_start_is_refused_and_the_message_holds_no_values(monkeypatch):
    for name, value in {**SAFE_PRODUCTION, "AI_DAILY_LIMIT": "0", "AI_INJECTION_GUARD": "off",
                        "DATABASE_URL": "postgresql://app:synthetic-pass@db.example.test/books?sslmode=disable"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(main.object_store, "enabled", lambda: True)

    async def start():
        async with main.lifespan(main.app):
            pass
    with pytest.raises(RuntimeError) as raised:
        asyncio.run(start())
    message = str(raised.value)
    assert "AI_DAILY_LIMIT must be above 0" in message and "AI_INJECTION_GUARD must not be off" in message
    assert "encrypted connection" in message and "synthetic-pass" not in message


# 4. In production the database connection must be encrypted ------------------------------------------------------

def test_production_database_connection_must_be_encrypted():
    prod = {"APP_ENV": "production"}
    assert connection.encryption_options("postgresql://h/db", prod) == {"sslmode": "require"}
    for mode in ("require", "verify-ca", "verify-full"):
        assert connection.encryption_options(f"postgresql://h/db?sslmode={mode}", prod) == {}
    for mode in ("disable", "allow", "prefer"):
        with pytest.raises(RuntimeError, match="encrypted connection"):
            connection.encryption_options(f"postgresql://h/db?sslmode={mode}", prod)
    with pytest.raises(RuntimeError):
        connection.encryption_options("postgresql://h/db", {**prod, "PGSSLMODE": "disable"})
    assert connection.encryption_options("postgresql://h/db?sslmode=disable", {"APP_ENV": "development"}) == {}


def test_production_connect_refuses_an_unencrypted_url_before_connecting(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app@127.0.0.1:1/books?sslmode=disable")
    monkeypatch.setattr(connection.TimedConnection, "connect", lambda *a, **k: pytest.fail("must not connect"))
    with pytest.raises(RuntimeError, match="encrypted connection"):
        connection.connect()


def test_production_connect_asks_for_encryption_when_the_url_names_none(monkeypatch):
    seen = {}
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app@db.example.test/books")
    monkeypatch.setattr(connection.TimedConnection, "connect", lambda url, **kwargs: seen.update(kwargs) or "connected")
    assert connection.connect() == "connected" and seen["sslmode"] == "require"
    assert seen["cursor_factory"] is connection.TimedCursor  # every transaction starts with the timeout


# 5. A statement timeout and a request-size cap exist ----------------------------------------------------------

def test_statement_timeout_setting():
    assert connection.statement_timeout_ms({}) == 60_000
    assert connection.statement_timeout_ms({"DB_STATEMENT_TIMEOUT_MS": "1500"}) == 1500
    assert connection.statement_timeout_ms({"DB_STATEMENT_TIMEOUT_MS": "0"}) == 0
    assert connection.statement_timeout_ms({"DB_STATEMENT_TIMEOUT_MS": "soon"}) == 60_000


@pytest.fixture
def local_database(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set (a disposable local PostgreSQL)")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DB_POOL_SIZE", "0")
    monkeypatch.delenv("DB_STATEMENT_TIMEOUT_MS", raising=False)
    return url


def _timeout(db):
    return db.execute("SHOW statement_timeout").fetchone()["statement_timeout"]


def test_statement_timeout_holds_in_every_fresh_transaction(local_database):
    with connection.connect() as db:
        assert _timeout(db) == "1min"
        db.commit()
        # A fresh transaction is set again at its start, as one a pooler sends to another server connection must be.
        assert _timeout(db) == "1min"
        with db.transaction():  # a savepoint inside it keeps the setting
            assert _timeout(db) == "1min"
        db.rollback()
        # SET LOCAL comes first, and SET TRANSACTION may still follow it.
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        assert _timeout(db) == "1min"
        db.commit()
        # Nothing is left on the session, so a pooled server connection carries nothing to another client.
        db.autocommit = True
        assert _timeout(db) == "0"


def test_stream_and_copy_also_start_their_transaction_with_the_timeout(local_database):
    with connection.connect() as db:
        rows = list(db.cursor().stream("SELECT current_setting('statement_timeout') AS t"))
        assert rows == [{"t": "1min"}]
        db.commit()
        with db.cursor().copy("COPY (SELECT current_setting('statement_timeout')) TO STDOUT") as copy:
            assert b"".join(bytes(block) for block in copy) == b"1min\n"
        db.commit()
        db.autocommit = True
        assert _timeout(db) == "0"  # and, as with execute, nothing is left on the session


def test_a_transaction_block_on_an_idle_connection_starts_with_the_timeout(local_database):
    with connection.connect() as db:
        with db.transaction():  # the first thing on the connection: psycopg sends this BEGIN without a cursor
            assert _timeout(db) == "1min"
        with db.transaction(), db.transaction():  # again after its commit, with a savepoint inside
            assert _timeout(db) == "1min"
        with db.transaction("named"):  # BEGIN and a savepoint at once
            assert _timeout(db) == "1min"
        with db.transaction(force_rollback=True):
            assert _timeout(db) == "1min"
        with pytest.raises(ZeroDivisionError), db.transaction():
            raise ZeroDivisionError
        with db.transaction():  # and after a rollback; SET TRANSACTION may still come first
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            assert _timeout(db) == "1min"
        db.autocommit = True
        with db.transaction():
            assert _timeout(db) == "1min"
        assert _timeout(db) == "0"  # nothing is left on the session


def test_a_transaction_block_keeps_a_timeout_set_by_the_transaction_around_it(local_database):
    with connection.connect() as db:
        db.execute("SET LOCAL statement_timeout = 0")  # as a migration does
        with db.transaction():
            assert _timeout(db) == "0"


def test_a_transaction_block_still_commits_and_rolls_back(local_database):
    with connection.connect() as db:
        db.execute("CREATE TEMP TABLE sec04_block (n int)")
        db.commit()
        with db.transaction():
            db.execute("INSERT INTO sec04_block VALUES (1)")
        with db.transaction() as block:
            db.execute("INSERT INTO sec04_block VALUES (2)")
            raise psycopg.Rollback(block)
        assert db.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
        db.rollback()  # the first block was committed on its own
        assert [r["n"] for r in db.execute("SELECT n FROM sec04_block")] == [1]


def test_a_named_cursor_starts_its_transaction_with_the_timeout(local_database):
    with connection.connect() as db:
        with db.cursor(name="sec04") as cursor:
            cursor.execute("SELECT current_setting('statement_timeout') AS t")
            assert cursor.fetchall() == [{"t": "1min"}]


def test_the_timeout_can_be_switched_off(local_database, monkeypatch):
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "0")
    with connection.connect() as db, db.transaction():
        assert _timeout(db) == "0"


def test_statement_timeout_cancels_a_slow_statement_in_a_transaction_block(local_database, monkeypatch):
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "200")
    with connection.connect() as db:
        with pytest.raises(psycopg.errors.QueryCanceled), db.transaction():
            db.execute("SELECT pg_sleep(2)")


def test_statement_timeout_cancels_a_slow_statement_in_a_later_transaction(local_database, monkeypatch):
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "200")
    with connection.connect() as db:
        db.execute("SELECT 1")
        db.commit()
        with pytest.raises(psycopg.errors.QueryCanceled):
            db.execute("SELECT pg_sleep(2)")


def test_migrations_run_without_the_statement_timeout():
    seen = []

    class Recorder:
        def execute(self, sql, params=()):
            seen.append(sql)
            raise StopIteration  # enough: only the first statement matters here
    with pytest.raises(StopIteration):
        apply_migrations(Recorder(), Path("schema.sql"), Path("migrations"))
    assert seen == ["SET LOCAL statement_timeout = 0"]


def test_a_slow_migration_outlasts_the_statement_timeout_postgres(local_database, monkeypatch, tmp_path):
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "200")
    (tmp_path / "29991231_sec04_slow.sql").write_text("SELECT pg_sleep(0.5);", encoding="utf-8")
    with connection.connect() as db:
        if not db.execute("SELECT to_regclass('public.tenants') AS t").fetchone()["t"]:
            pytest.skip("the disposable database has no schema loaded")
        db.commit()
        try:
            assert apply_migrations(db, Path("unused.sql"), tmp_path) == ["29991231_sec04_slow.sql"]
        finally:
            db.rollback()  # leave the disposable database as it was


def test_a_declared_body_over_the_cap_is_refused_before_the_handler(monkeypatch):
    monkeypatch.setenv("MAX_REQUEST_BYTES", "100")
    answer = client().post("/api/auth/login", headers=HEADERS, content=b"x" * 101)
    detail = answer.json()["detail"]
    assert answer.status_code == 413 and detail["code"] == "REQUEST_TOO_LARGE"
    assert detail["requestId"] == answer.headers["X-Request-ID"]
    assert detail["message"] == "The request is larger than 100 bytes."


def test_the_size_cap_message_uses_kilobytes_below_a_megabyte():
    assert main._size_words(100) == "100 bytes"
    assert main._size_words(64 * 1024) == "64 KB"
    assert main._size_words(25 * 1024 * 1024) == "25 MB"


def test_a_streamed_body_over_the_cap_is_refused(monkeypatch):
    monkeypatch.setenv("MAX_REQUEST_BYTES", "100")
    chunks = (b'{"email": "a@example.test", "password": "' + b"p" * 60 + b'"}' for _ in range(2))
    answer = client().post("/api/auth/login", headers={**HEADERS, "Content-Type": "application/json"},
                           content=chunks)
    assert answer.status_code == 413 and answer.json()["detail"]["code"] == "REQUEST_TOO_LARGE"


def test_default_request_cap_allows_a_twenty_megabyte_upload(monkeypatch):
    monkeypatch.delenv("MAX_REQUEST_BYTES", raising=False)
    assert main.max_request_bytes() == 25 * 1024 * 1024
    monkeypatch.setenv("MAX_REQUEST_BYTES", "0")
    assert main.max_request_bytes() == 0


# 6. The CSV check strips leading spaces -------------------------------------------------------------------------

def test_csv_formula_check_strips_leading_spaces():
    for risky in (" =HYPERLINK(\"http://example.test\")", "  +1+1", " @SUM(A1)", "\t=1", " -1+cmd"):
        assert _safe_csv_cell(risky) == "'" + risky
    for plain in ("Office chairs", " -125.50", "-125.50", 42, None):
        assert _safe_csv_cell(plain) == plain


# 7. main.py no longer sends raw exception text ---------------------------------------------------------------

def test_signing_secret_error_text_is_not_sent(monkeypatch):
    def broken():
        raise RuntimeError("AUTH_SECRET synthetic-internal-detail")
    monkeypatch.setattr(main, "jwt_secret", broken)
    with pytest.raises(main.HTTPException) as raised:
        main.secret()
    assert raised.value.status_code == 503 and "synthetic-internal-detail" not in str(raised.value.detail)


ANSWER_BUILDERS = {"HTTPException", "JSONResponse", "PlainTextResponse", "HTMLResponse", "Response", "refuse"}
# Fields our own exceptions carry on purpose: a reason code, or an HTTPException passed on unchanged.
SAFE_EXCEPTION_FIELDS = {"code", "detail", "status_code", "headers"}


def _answers_built_from_exception_text(tree):
    """Every answer (an HTTPException, a response or a refusal) made inside an `except ... as name:` block whose
    arguments use that name, however they are written: str(exc), f"{exc}", exc.args, a dict, several lines.
    `why=` is left out (refuse() writes it to the log, never to the answer), and so are SAFE_EXCEPTION_FIELDS."""
    found = []
    for handler in ast.walk(tree):
        if not isinstance(handler, ast.ExceptHandler) or not handler.name:
            continue
        for node in ast.walk(handler):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            if name not in ANSWER_BUILDERS:
                continue
            parts = [*node.args, *(keyword.value for keyword in node.keywords if keyword.arg != "why")]
            inner = [child for part in parts for child in ast.walk(part)]
            safe = {id(child.value) for child in inner if isinstance(child, ast.Attribute)
                    and child.attr in SAFE_EXCEPTION_FIELDS and isinstance(child.value, ast.Name)}
            if any(isinstance(child, ast.Name) and child.id == handler.name and id(child) not in safe
                   for child in inner):
                found.append(node.lineno)
    return found


def test_main_builds_no_answer_from_exception_text():
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    assert _answers_built_from_exception_text(tree) == []


def test_the_exception_text_check_catches_every_spelling():
    leaky = '''
try:
    pass
except ValueError as exc:
    raise HTTPException(500, str(exc))
except KeyError as error:
    return JSONResponse({"detail": f"failed: {error}"},
                        status_code=500)
except OSError as problem:
    raise HTTPException(503, detail={"message": problem.args[0]})
except TypeError as exc:
    raise refuse(request, 503, "CODE", "Words.", why=type(exc).__name__)
except UploadSecurityError as exc:
    raise refuse(request, 503, exc.code, "Words.")
except HTTPException as exc:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
'''
    assert _answers_built_from_exception_text(ast.parse(leaky)) == [5, 7, 10]


# 8. Every request gets an ID: header, log lines, the two general error answers ------------------------------------

def test_every_answer_carries_a_fresh_request_id():
    first, second = client().get("/api/health"), client().get("/api/health")
    assert HEX_ID.match(first.headers["X-Request-ID"]) and HEX_ID.match(second.headers["X-Request-ID"])
    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]


def test_a_client_cannot_choose_its_request_id():
    answer = client().get("/api/health", headers={"X-Request-ID": "chosen-by-client"})
    assert HEX_ID.match(answer.headers["X-Request-ID"])


def test_origin_refusal_is_coded_with_the_request_id_and_logged_with_it(caplog):
    with caplog.at_level(logging.WARNING, logger="security.refusals"):
        answer = client().post("/api/auth/login", json={}, headers={"Origin": "https://attacker.example.test"})
    rid = answer.headers["X-Request-ID"]
    assert answer.status_code == 403
    assert answer.json() == {"detail": {"code": "ORIGIN_NOT_ALLOWED", "message": "Request origin is not allowed.",
                                        "requestId": rid}}
    lines = [record for record in caplog.records if record.name == "security.refusals"]
    assert lines and all(record.request_id == rid for record in lines)
    assert f"request_id={rid}" in lines[-1].getMessage()


def test_unexpected_error_answer_holds_the_request_id(monkeypatch, caplog):
    def broken_database():
        raise ValueError("synthetic connection detail")
    monkeypatch.setattr(main, "connect", broken_database)
    with caplog.at_level(logging.ERROR, logger="main"):
        answer = client().get("/api/documents", headers=HEADERS)
    rid = answer.headers["X-Request-ID"]
    assert answer.status_code == 503 and HEX_ID.match(rid)
    assert answer.json() == {"detail": {"code": "UNEXPECTED_ERROR", "requestId": rid,  # OBS-01: a code, the ID
                                        "message": answer.json()["detail"]["message"]}}
    assert "account service" not in answer.text.lower()
    assert "synthetic connection detail" not in answer.text
    failures = [record for record in caplog.records if record.getMessage().startswith("API failure")]
    assert failures and f"request_id={rid}" in failures[-1].getMessage()
    assert failures[-1].request_id == rid  # the log prefix too, though RequestGuard has already finished


def test_log_lines_inside_a_request_carry_its_id(caplog):
    seen = {}

    async def inner(scope, receive, send):
        logging.getLogger("sec04.probe").warning("inside the request")
        seen["state"] = scope["state"]["request_id"]
        seen["helper"] = main.current_request_id()
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    with caplog.at_level(logging.WARNING, logger="sec04.probe"):
        answer = TestClient(main.RequestGuard(inner)).get("/anything")
    rid = answer.headers["X-Request-ID"]
    assert seen == {"state": rid, "helper": rid}
    assert [record.request_id for record in caplog.records if record.name == "sec04.probe"] == [rid]
    # Outside a request the field is a dash, so the log format never fails.
    assert main.current_request_id() == "-"
    assert logging.getLogger("sec04.probe").makeRecord("sec04.probe", logging.INFO, __file__, 1, "x", None,
                                                       None).request_id == "-"


# 8b. A support-session read of a protected path is audited, not a 503 (SPK-05: `json` was never imported) ---------

class SupportDatabase:
    def __init__(self):
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, params=()):
        self.statements.append((" ".join(sql.split()), params))
        return types.SimpleNamespace(fetchone=lambda: None, fetchall=list)


def test_a_support_session_read_is_audited_and_not_a_503(monkeypatch):
    database = SupportDatabase()
    support = {"id": "5e55105e-0000-4000-8000-000000000001", "tenant_id": "t-1", "permission": "read_only"}
    monkeypatch.setattr(main, "connect", lambda: database)
    monkeypatch.setattr(main, "session_user", lambda _db, _request: {"id": "a-1", "name": "Support Admin",
                                                                      "role": "super_admin", "tenant_id": None})
    monkeypatch.setattr(main, "_support_session_for_request", lambda _db, _request, _user_id: support)
    answer = client().get("/api/reports/__sec04_probe__/a/b/c", headers={"X-Support-Session": support["id"]})
    assert answer.status_code != 503, answer.text
    audits = [params for sql, params in database.statements if sql.startswith("INSERT INTO audit_logs")]
    assert len(audits) == 1 and audits[0][4] == "/api/reports/__sec04_probe__/a/b/c"
    assert json.loads(audits[0][5]) == {"method": "GET", "supportSessionId": support["id"], "permission": "read_only"}


# 9. The saved session-timeout setting is applied when a session is issued -------------------------------------

class FakeDatabase:
    def __init__(self, minutes):
        self.minutes, self.inserted = minutes, None

    def execute(self, sql, params=()):
        if "workspace_settings" in sql:
            row = None if self.minutes is None else {"session_timeout_minutes": self.minutes}
            return types.SimpleNamespace(fetchone=lambda: row)
        self.inserted = params
        return types.SimpleNamespace(fetchone=lambda: None)


@pytest.mark.parametrize("minutes,expected", [(30, 30 * 60), (15, 15 * 60), (480, 8 * 3600), (None, 8 * 3600)])
def test_session_timeout_setting_is_applied_when_a_session_is_issued(minutes, expected):
    db = FakeDatabase(minutes)
    before = datetime.now(UTC)
    _session, _refresh, expires_at = main.issue_session(db, {"id": "u-1", "tenant_id": "t-1"})
    seconds = (expires_at - before).total_seconds()
    assert expected - 5 <= seconds <= expected + 5
    assert db.inserted[3] == expires_at


def test_session_timeout_is_read_from_the_saved_setting_postgres(local_database):
    with connection.connect() as db:
        if not db.execute("SELECT to_regclass('public.workspace_settings') AS t").fetchone()["t"]:
            pytest.skip("the disposable database has no schema loaded")
        tenant = db.execute("""INSERT INTO tenants(tenant_code,name,registration_number,admin_email)
            VALUES ('SEC04T','SEC-04 Test Sdn Bhd','SEC04-REG','admin@example.test') RETURNING id""").fetchone()["id"]
        db.execute("""INSERT INTO workspace_settings(tenant_id,session_timeout_minutes) VALUES (%s,30)""", (tenant,))
        try:
            assert main.session_seconds(db, {"tenant_id": tenant}) == 30 * 60
        finally:
            db.rollback()  # leave the disposable database as it was
