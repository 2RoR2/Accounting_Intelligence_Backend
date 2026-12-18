"""SEC-04: fail closed and expose less. One test (or a small group) per "Done when" item.

Synthetic values only. The PostgreSQL tests use TEST_DATABASE_URL (a disposable local database) and skip
without it; the session-timeout one also skips when that database has no schema loaded.
"""
from __future__ import annotations

import asyncio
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


# 1. /docs, /redoc and /openapi.json are off in production --------------------------------------------------------

def test_api_docs_are_off_in_production():
    # A fresh interpreter, because the app reads APP_ENV when it is built. No lifespan runs, so no database.
    script = ("from fastapi.testclient import TestClient; import main; c = TestClient(main.app); "
              "print([c.get(p).status_code for p in ('/docs', '/redoc', '/openapi.json')])")
    env = {**os.environ, "APP_ENV": "production", "PYTHON_DOTENV_DISABLED": "1"}
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True, check=False,
                          timeout=180)
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip().splitlines()[-1] == "[404, 404, 404]"


def test_api_docs_stay_on_outside_production():
    assert not main.is_production()
    assert client().get("/openapi.json").status_code == 200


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
    monkeypatch.setattr(connection.psycopg, "connect", lambda *a, **k: pytest.fail("must not connect"))
    with pytest.raises(RuntimeError, match="encrypted connection"):
        connection.connect()


def test_production_connect_asks_for_encryption_when_the_url_names_none(monkeypatch):
    seen = {}
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app@db.example.test/books")
    monkeypatch.setattr(connection.psycopg, "connect", lambda url, **kwargs: seen.update(kwargs) or "connected")
    assert connection.connect() == "connected" and seen["sslmode"] == "require"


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


def test_statement_timeout_applies_to_every_connection(local_database, monkeypatch):
    with connection.connect() as db:
        assert db.execute("SHOW statement_timeout").fetchone()["statement_timeout"] == "1min"
        # The setting is made before the caller's first transaction, so SET TRANSACTION still works.
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "200")
    with pytest.raises(psycopg.errors.QueryCanceled), connection.connect() as db:
        db.execute("SELECT pg_sleep(2)")


def test_a_declared_body_over_the_cap_is_refused_before_the_handler(monkeypatch):
    monkeypatch.setenv("MAX_REQUEST_BYTES", "100")
    answer = client().post("/api/auth/login", headers=HEADERS, content=b"x" * 101)
    detail = answer.json()["detail"]
    assert answer.status_code == 413 and detail["code"] == "REQUEST_TOO_LARGE"
    assert detail["requestId"] == answer.headers["X-Request-ID"]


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


def test_main_builds_no_answer_from_exception_text():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    answers = re.findall(r"(?:HTTPException|JSONResponse)\([^\n]*", source)
    assert answers and not [line for line in answers if re.search(r"str\((exc|error|e)\)|\{(exc|error|e)\b", line)]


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
    assert answer.json() == {"detail": "Account service is unavailable. Check the backend configuration.",
                             "requestId": rid}
    assert "synthetic connection detail" not in answer.text
    assert any(f"request_id={rid}" in record.getMessage() for record in caplog.records)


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
