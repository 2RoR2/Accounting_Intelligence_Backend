"""OBS-01: JSON log lines, masking, the unhandled-error answer and the readiness route (docs/specs/OBS-01.md).

No database: the readiness route's connection is replaced by a counter or a failure, so the tests show how often it
would touch PostgreSQL (and so keep a Neon compute awake), not that PostgreSQL answers.
"""
from __future__ import annotations

import contextlib
import io
import json
import logging
import re

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response

import main
from database import connection
from security.authentication import create_access_token
from services.observability import errors, logging_config
from services.observability.logging_config import (
    JsonFormatter,
    MaskingFilter,
    configure,
    level,
    mask,
)
from services.routes.observability import routes as readiness

HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
HEX_ID = re.compile(r"^[0-9a-f]{32}$")
SECRET = "obs01-unit-test-secret-0123456789abcdef0123456789"
FIELDS = {"time", "level", "logger", "message", "requestId", "company", "user", "route"}


def client():
    return TestClient(main.app, raise_server_exceptions=False)


@contextlib.contextmanager
def json_lines(logger_name=""):
    """Capture what the OBS-01 handler (mask, then JSON) would write for a logger, as parsed lines."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(MaskingFilter())
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger(logger_name)
    old_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    lines: list[dict] = []
    try:
        yield lines
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
        lines.extend(json.loads(text) for text in stream.getvalue().splitlines() if text.strip())


# JSON lines ----------------------------------------------------------------------------------------------------------

def test_each_log_line_is_one_json_object_with_the_named_fields():
    with json_lines("obs01.test") as lines:
        logging.getLogger("obs01.test").warning("first line\nsecond part")
    assert len(lines) == 1
    line = lines[0]
    assert FIELDS <= set(line)
    assert line["level"] == "WARNING" and line["logger"] == "obs01.test" and line["message"] == "first line\nsecond part"
    assert line["requestId"] == line["company"] == line["user"] == line["route"] == "-"  # outside a request
    assert re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$", line["time"])


def test_a_line_logged_inside_a_request_names_the_request_company_user_and_route():
    scope = {"type": "http", "method": "GET", "path": "/api/documents/abc", "query_string": b"token=abc",
             "state": {"request_id": "a" * 32}, "route": type("R", (), {"path": "/api/documents/{document_id}"})()}
    logging_config.bind_identity(scope["state"], {"id": "user-1", "tenant_id": "company-1"})
    token = main._request_scope.set(scope)
    try:
        with json_lines("obs01.test") as lines:
            logging.getLogger("obs01.test").info("inside")
    finally:
        main._request_scope.reset(token)
    assert lines[0]["requestId"] == "a" * 32
    assert (lines[0]["company"], lines[0]["user"]) == ("company-1", "user-1")
    assert lines[0]["route"] == "GET /api/documents/{document_id}"  # the template, never the path or query string


def test_a_support_session_names_the_company_it_acts_for():
    state: dict = {}
    logging_config.bind_identity(state, {"id": "admin-1", "tenant_id": None})
    assert state[logging_config.IDENTITY_KEY] == {"user": "admin-1", "company": "-"}
    logging_config.bind_identity(state, {"id": "admin-1", "tenant_id": "company-2", "support_session_id": "s"})
    assert state[logging_config.IDENTITY_KEY] == {"user": "admin-1", "company": "company-2"}


@pytest.mark.parametrize("value,expected", [
    (None, ("INFO", True)), ("", ("INFO", True)), ("debug", ("DEBUG", True)), (" Warning ", ("WARNING", True)),
    ("warn", ("WARNING", True)), ("ERROR", ("ERROR", True)), ("CRITICAL", ("CRITICAL", True)),
    ("verbose", ("INFO", False)), ("10", ("INFO", False)),
])
def test_log_level_is_read_from_the_setting(value, expected):
    assert level({} if value is None else {"LOG_LEVEL": value}) == expected


@contextlib.contextmanager
def bare_root():
    """The root and uvicorn loggers with no handler, as when uvicorn starts the app; restored afterwards. Used inside
    the test body, because pytest attaches its own capture handlers to the root for each phase of a test."""
    root = logging.getLogger()
    saved = [(name, logging.getLogger(name).handlers[:], logging.getLogger(name).propagate)
             for name in logging_config.UVICORN_LOGGERS]
    handlers, old_level = root.handlers[:], root.level
    root.handlers.clear()
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.handlers.append(logging.StreamHandler(io.StringIO()))
    uvicorn_access.propagate = False
    try:
        yield root
    finally:
        root.handlers[:] = handlers
        root.setLevel(old_level)
        for name, previous, propagate in saved:
            logging.getLogger(name).handlers[:] = previous
            logging.getLogger(name).propagate = propagate


def test_with_no_handler_the_process_writes_json_at_the_configured_level():
    stream = io.StringIO()
    with bare_root() as root:
        handler = configure(main._request_scope.get, {"LOG_LEVEL": "WARNING"}, stream=stream)
        assert handler in root.handlers and root.level == logging.WARNING
        logging.getLogger("obs01.level").info("not written at WARNING")
        logging.getLogger("obs01.level").warning("written password=hunter2")
        seeded = "synthetic-reset-value"  # a fixture, not a key
        logging.getLogger("uvicorn.access").warning('127.0.0.1 - "GET /api/reset?token=%s HTTP/1.1" 200', seeded)
        again = configure(main._request_scope.get, {"LOG_LEVEL": "WARNING"}, stream=stream)
    assert again is None  # the handler is added once
    lines = [json.loads(text) for text in stream.getvalue().splitlines()]
    assert [line["logger"] for line in lines] == ["obs01.level", "uvicorn.access"]  # uvicorn's lines are JSON too
    assert lines[0]["message"] == "written password=[masked]"
    assert "synthetic-reset-value" not in lines[1]["message"] and "token=[masked]" in lines[1]["message"]


def test_an_unknown_level_falls_back_to_info_and_says_so():
    stream = io.StringIO()
    with bare_root() as root:
        configure(main._request_scope.get, {"LOG_LEVEL": "chatty"}, stream=stream)
        assert root.level == logging.INFO
    assert "LOG_LEVEL is not one of" in json.loads(stream.getvalue().splitlines()[-1])["message"]


def test_under_pytest_the_existing_handlers_are_left_alone():
    root = logging.getLogger()
    before = root.handlers[:]
    if not before:
        pytest.skip("pytest installed no root handler in this run")
    assert configure(main._request_scope.get) is None and root.handlers == before


# Masking -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("seeded,secret", [
    ("login failed password=Hunter2!x", "Hunter2!x"),
    ("payload {'password': 'S3cret-pass', 'email': 'a@b.test'}", "S3cret-pass"),
    ('{"new_password": "Another1!"}', "Another1!"),
    ("verify code=482913 for the user", "482913"),
    ("mfa_code: 123456", "123456"),
    ("recovery code=1A2B3C4D-5E6F7A8B used", "1A2B3C4D-5E6F7A8B"),
    ("GET /api/auth/reset?token=Zm9vYmFyYmF6cXV4&next=1", "Zm9vYmFyYmF6cXV4"),
    ("Authorization: Bearer abcdefghijklmnop.qrstuv", "abcdefghijklmnop"),
    ("connecting to postgresql://postgres:hunter2pw@db.example.test:5432/app", "hunter2pw"),
    ("cookie access eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJlLXZhbHVl", "eyJzdWIiOiIxIn0"),
    ("GROQ_API_KEY=gsk_abcdefghijklmnopqrstuvwxyz123", "gsk_abcdefghijklmnop"),
    ("using key gsk_abcdefghijklmnopqrstuvwxyz123 now", "gsk_abcdefghijklmnop"),
    ("aws AKIAIOSFODNN7EXAMPLE in use", "AKIAIOSFODNN7EXAMPLE"),
    ("AUTH_SECRET=synthetic-auth-value", "synthetic-auth-value"),
    ("raw_text=INVOICE No 42 Seladah Trading total RM 1,234.00", "Seladah Trading"),
    ('{"ocr_text": "TAX INVOICE \\"Hup Seng\\" total 88.00", "status": "ok"}', "Hup Seng"),
])
def test_a_seeded_secret_in_a_log_call_comes_out_masked(seeded, secret):
    with json_lines("obs01.mask") as lines:
        logging.getLogger("obs01.mask").error("%s", seeded)
    assert secret not in json.dumps(lines[0]), lines[0]["message"]
    assert "[masked]" in lines[0]["message"] or "[document text]" in lines[0]["message"]


@pytest.mark.parametrize("kept", [
    "security_refusal code=ORIGIN_NOT_ALLOWED status=403 request_id=abc",
    "flag code=FS-BANK-CHANGE on the document",
    "agent_key=bookkeeper field_key=total period_code=2026-11",
    "Queue idle: no open jobs; the supervisor stops polling until there is work",
])
def test_reason_codes_and_ordinary_lines_are_kept(kept):
    assert mask(kept) == kept


def test_a_long_message_is_cut_and_a_trace_is_masked():
    with json_lines("obs01.mask") as lines:
        logging.getLogger("obs01.mask").info("x" * (logging_config.MAX_MESSAGE + 500))
        try:
            raise ValueError("could not connect password=TopSecret9")
        except ValueError:
            logging.getLogger("obs01.mask").exception("failed")
    assert len(lines[0]["message"]) < logging_config.MAX_MESSAGE + 60
    assert "[cut: 500 more characters]" in lines[0]["message"]
    assert "TopSecret9" not in lines[1]["trace"] and "ValueError" in lines[1]["trace"]


# The unhandled-error answer and its log line ---------------------------------------------------------------------------

def test_a_seeded_error_gives_one_log_line_with_the_request_id_and_a_coded_answer(monkeypatch):
    def broken_database():
        raise ValueError("synthetic failure password=Leaked123 at postgresql://u:pw123@db.example.test/x")
    monkeypatch.setattr(main, "connect", broken_database)
    with json_lines("main") as lines:
        answer = client().get("/api/documents", headers=HEADERS)
    rid = answer.headers["X-Request-ID"]
    assert answer.status_code == errors.STATUS and HEX_ID.match(rid)
    assert answer.json() == {"detail": {"code": "UNEXPECTED_ERROR", "message": errors.MESSAGE, "requestId": rid}}
    assert "account service" not in answer.text.lower() and "synthetic" not in answer.text and "pw123" not in answer.text
    failures = [line for line in lines if line["message"].startswith("API failure")]
    assert len(failures) == 1
    line = failures[0]
    assert line["requestId"] == rid and line["level"] == "ERROR" and line["route"].startswith("GET /api/documents")
    assert "ValueError" in line["trace"] and "Leaked123" not in line["trace"] and "pw123" not in line["trace"]


def test_the_handler_reports_through_one_function(monkeypatch):
    reported = []
    monkeypatch.setattr(errors, "report", lambda exc, **where: reported.append((type(exc).__name__, where)))

    def broken_database():
        raise RuntimeError("boom")
    monkeypatch.setattr(main, "connect", broken_database)
    answer = client().get("/api/documents", headers=HEADERS)
    assert len(reported) == 1 and reported[0][0] == "RuntimeError"
    assert reported[0][1]["request_id"] == answer.headers["X-Request-ID"]


# Readiness -------------------------------------------------------------------------------------------------------------

class _Cursor:
    def fetchone(self):
        return (1,)


class _Db:
    def execute(self, _sql):
        return _Cursor()


@pytest.fixture()
def database(monkeypatch):
    """Counts the readiness route's connections; ``fail`` makes the next ones raise."""
    calls = {"count": 0, "fail": False}

    @contextlib.contextmanager
    def connect():
        calls["count"] += 1
        if calls["fail"]:
            raise OSError("connection refused password=nope")
        yield _Db()

    monkeypatch.setattr(connection, "connect", connect)
    monkeypatch.setenv("AUTH_SECRET", SECRET)
    readiness.reset()
    yield calls
    readiness.reset()


@pytest.fixture()
def clock(monkeypatch):
    now = {"t": 10_000.0}
    monkeypatch.setattr(readiness.time, "monotonic", lambda: now["t"])
    return now


def test_an_uptime_check_alone_never_touches_the_database(database, clock):
    for _ in range(50):  # every 5 minutes for about four hours
        answer = client().get("/api/ready")
        assert answer.status_code == 200
        assert answer.json() == {"status": "ready", "database": "idle", "checkedSecondsAgo": None}
        clock["t"] += 300
    assert database["count"] == 0


def test_while_people_are_using_the_api_the_check_queries_at_most_once_in_30_seconds(database, clock):
    readiness.database_in_use()
    first = client().get("/api/ready")
    assert first.json() == {"status": "ready", "database": "ok", "checkedSecondsAgo": 0} and database["count"] == 1
    clock["t"] += 10
    assert client().get("/api/ready").json()["database"] == "ok" and database["count"] == 1
    clock["t"] += 25
    readiness.database_in_use()
    client().get("/api/ready")
    assert database["count"] == 2
    clock["t"] += readiness.AWAKE_SECONDS + 1  # nobody since: the database is left to suspend
    answer = client().get("/api/ready").json()
    assert answer["database"] == "idle" and answer["checkedSecondsAgo"] == readiness.AWAKE_SECONDS + 1
    assert database["count"] == 2


def test_a_failed_check_answers_503_with_a_code_and_keeps_checking_until_it_recovers(database, clock):
    readiness.database_in_use()
    database["fail"] = True
    answer = client().get("/api/ready")
    rid = answer.headers["X-Request-ID"]
    assert answer.status_code == 503
    assert answer.json() == {"status": "not_ready", "database": "unreachable", "code": "DATABASE_UNREACHABLE",
                             "requestId": rid}
    assert "password" not in answer.text and "refused" not in answer.text
    clock["t"] += 600  # long after the last user: the outage is still checked, and still shown
    assert client().get("/api/ready").status_code == 503 and database["count"] == 2
    clock["t"] += 10  # within 30 seconds of the last check: no new query
    assert client().get("/api/ready").status_code == 503 and database["count"] == 2
    database["fail"] = False
    clock["t"] += 30
    assert client().get("/api/ready").json()["database"] == "ok" and database["count"] == 3
    clock["t"] += 600
    assert client().get("/api/ready").json()["database"] == "idle" and database["count"] == 3


def _request(path, cookie=None):
    headers = [(b"cookie", f"{main.ACCESS}={cookie}".encode())] if cookie else []
    return Request({"type": "http", "method": "GET", "path": path, "headers": headers, "query_string": b""})


def test_only_a_successful_signed_in_request_counts_as_use(database, monkeypatch):
    monkeypatch.setattr(main.queue_inline, "nudge", lambda: None)
    token = create_access_token("11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222")
    for request, status in [(_request("/api/ready", token), 200), (_request("/api/health", token), 200),
                            (_request("/api/documents"), 200), (_request("/api/documents", "forged"), 200),
                            (_request("/api/documents", token), 500), (_request("/wp-login.php", token), 200)]:
        main._nudge_queue_after(request, Response(status_code=status))
    assert readiness._state["used"] is None
    main._nudge_queue_after(_request("/api/documents", token), Response(status_code=200))
    assert readiness._state["used"] is not None


def test_a_signed_in_browser_polling_readiness_does_not_count_as_use(database, clock):
    token = create_access_token("11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222")
    browser = client()
    browser.cookies.set(main.ACCESS, token)
    for _ in range(5):
        assert browser.get("/api/ready").status_code == 200
        clock["t"] += 120
    assert database["count"] == 0 and readiness._state["used"] is None
