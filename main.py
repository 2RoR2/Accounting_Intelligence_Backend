"""Public account API. Run: uvicorn main:app --host 127.0.0.1 --port 8000."""
import contextvars
import hmac
import json
import logging
import os
import re
import secrets
import uuid
import hashlib
import io
from decimal import Decimal
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
import jwt
from pydantic import BaseModel, Field, StringConstraints, field_validator
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from services.extraction.contracts.accounting_contract import (
    approved_snapshot, decimal_text, field_value, line_dto, prediction_dto, record_values, CURRENCY_MINOR_UNITS,
)
from validation.documents.document_validation import evaluate_invoice, evaluate_document, load_current, validate_document

from security import public_site
from security.authentication import (
    ACCESS_TOKEN_SECONDS,
    SESSION_SECONDS,
    backup_code_hash,
    create_access_token,
    decode_access_token,
    decrypt_totp_secret,
    digest,
    encrypt_totp_secret,
    hash_password,
    jwt_secret,
    needs_rehash,
    new_totp_secret,
    otp_hash,
    strong_password,
    verify_password,
    verify_totp,
)
from services.extraction.contracts.reliability import extraction_guidance
from database.connection import app_env, app_env_problem, connect, encryption_options, is_production_env
from database.object_storage import object_store
from security.refusals import REQUEST_ID_HEADER, refuse
from starlette.datastructures import Headers, MutableHeaders
from services.notifications.mailer import send_login_code, send_reset_code
from services.routes import router
from services.queue import inline as queue_inline
from services.observability import errors as observability_errors, logging_config
from services.routes.observability import routes as observability_routes


PRODUCTION_STORAGE_ERROR = "Production uploads require object storage. Configure S3_BUCKET and install boto3."
# Caps that 0 switches off. Unset keeps a non-zero default; production refuses to start with 0 (SEC-04).
PRODUCTION_CAPS = ("AI_DAILY_LIMIT", "UPLOAD_RATE_LIMIT", "AI_ASSIST_USER_LIMIT", "AI_ASSIST_TENANT_DAILY_LIMIT",
                   "AI_ASSIST_TENANT_DAILY_TOKENS", "MAX_REQUEST_BYTES", "DB_STATEMENT_TIMEOUT_MS")
DEFAULT_MAX_REQUEST_BYTES = 25 * 1024 * 1024  # a 20 MB upload plus its form encoding


def is_production():
    return is_production_env()  # one rule for the whole app, in database/connection.py (SEC-04)


def strict_browser_rules():
    """No localhost origins, HSTS, no API pages: in production, and on a staging stack with a public address (OPS-05)."""
    return is_production() or public_site.is_public()


def public_setting_problems():
    """What stops a start on a public address that is not production (OPS-05). It asks for everything production does,
    except a bucket and an encrypted database link: the stack's database is on a network of its own."""
    return public_site.setting_problems() + production_setting_problems({**os.environ, "DATABASE_URL": "?sslmode=require"})


def production_setting_problems(environ=None):
    """What stops a production start (SEC-04): a cap of 0, the injection guard off, an unencrypted database.
    Names only, never values, so the message is safe in a deploy log."""
    env = os.environ if environ is None else environ
    problems = []
    for name in PRODUCTION_CAPS:
        raw = (env.get(name) or "").strip()
        if not raw:
            continue
        try:
            if int(raw) <= 0:
                problems.append(f"{name} must be above 0")
        except ValueError:
            problems.append(f"{name} must be a whole number")
    if (env.get("AI_INJECTION_GUARD") or "on").strip().lower() in {"off", "0", "false", "no"}:
        problems.append("AI_INJECTION_GUARD must not be off")
    if (env.get("UPLOAD_MALWARE_SCAN") or "off").strip().lower() not in {"off", "clamd", "required"}:
        problems.append("UPLOAD_MALWARE_SCAN must be off, clamd or required")
    try:
        encryption_options(env.get("DATABASE_URL") or "", {**env, "APP_ENV": "production"})
    except RuntimeError as exc:
        problems.append(str(exc))
    return problems


def max_request_bytes():
    """MAX_REQUEST_BYTES: the largest request body accepted (default 25 MB). 0 switches the cap off."""
    try:
        return max(0, int(os.getenv("MAX_REQUEST_BYTES", "").strip() or DEFAULT_MAX_REQUEST_BYTES))
    except ValueError:
        return DEFAULT_MAX_REQUEST_BYTES


# The request being served, so log lines and refusals made deep in a call carry its ID (SEC-04).
_request_scope = contextvars.ContextVar("request_scope", default=None)


def current_request():
    scope = _request_scope.get()
    return Request(scope) if scope is not None else None


def current_request_id():
    scope = _request_scope.get()
    return scope["state"]["request_id"] if scope is not None else "-"


# Every log record gets the request ID, company, user and route; with no handler yet (uvicorn configures only its
# own loggers) the process writes one JSON object per line, with secrets masked, at LOG_LEVEL (OBS-01).
logging_config.configure(_request_scope.get)


class RequestGuard:
    """Outermost middleware (SEC-04): an ID for every request, in `request.state.request_id`, the X-Request-ID
    header and the request's log lines; and a cap on the body size, checked before any handler reads it."""

    def __init__(self, asgi_app):
        self.app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        token = _request_scope.set(scope)
        started = False
        over_cap: list[HTTPException] = []  # the 413 raised when a streamed body passes the cap
        replaced = False

        async def send_with_id(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        async def send_or_refuse(message):
            # Starlette 1.x reads the body for BaseHTTPMiddleware inside an anyio task group, which wraps the 413
            # raised in receive() in an ExceptionGroup; FastAPI then answers a plain 400. Send the refusal instead.
            nonlocal replaced
            if replaced:
                return
            if over_cap and not started and message["type"] == "http.response.start":
                replaced = True
                await _refusal_response(over_cap[0])(scope, receive, send_with_id)
                return
            await send_with_id(message)

        try:
            limit = max_request_bytes()
            if limit:
                declared = Headers(scope=scope).get("content-length", "")
                if declared.isdigit() and int(declared) > limit:
                    return await self._too_large(scope, receive, send_with_id, limit, "declared_length")
                receive = self._capped(scope, receive, limit, over_cap)
            try:
                await self.app(scope, receive, send_or_refuse)
            except HTTPException as exc:
                if started or exc.status_code != 413:
                    raise
                await _refusal_response(exc)(scope, receive, send_with_id)
        finally:
            _request_scope.reset(token)

    @staticmethod
    def _capped(scope, receive, limit, over_cap):
        seen = 0

        async def capped_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    # Raised to stop the handler reading; send_or_refuse makes sure the answer is this 413.
                    if not over_cap:
                        over_cap.append(_too_large_refusal(Request(scope), limit, "streamed_length"))
                    raise over_cap[0]
            return message
        return capped_receive

    @staticmethod
    async def _too_large(scope, receive, send, limit, why):
        await _refusal_response(_too_large_refusal(Request(scope), limit, why))(scope, receive, send)


def _size_words(limit):
    if limit >= 1024 * 1024:
        return f"{limit // (1024 * 1024)} MB"
    return f"{limit // 1024} KB" if limit >= 1024 else f"{limit} bytes"


def _too_large_refusal(request, limit, why):
    return refuse(request, 413, "REQUEST_TOO_LARGE", f"The request is larger than {_size_words(limit)}.", why=why)


def _refusal_response(exc: HTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)


def _configured_frontend_origins(development_default):
    configured = os.getenv("FRONTEND_ORIGINS", "")
    if not configured and not is_production():
        configured = os.getenv("FRONTEND_ORIGIN", development_default)
    return [value.strip().rstrip("/") for value in configured.split(",") if value.strip()]


def auth_cookie_samesite():
    """Allow the Vercel frontend to send Render auth cookies in production."""
    configured = os.getenv("COOKIE_SAMESITE", "").strip().lower()
    if configured in {"strict", "lax", "none"}:
        return configured
    return "none" if os.getenv("COOKIE_SECURE", "false").lower() == "true" else "lax"

def apply_compatibility_migrations():
    """Apply additive compatibility changes for existing development databases."""
    with connect() as db:
        db.execute("ALTER TABLE review_submissions ADD COLUMN IF NOT EXISTS content_revision INTEGER NOT NULL DEFAULT 1")
        # Additive AI-security storage for databases created before the
        # migration runner was introduced. This table never gates extraction;
        # it only stores approved supplier-learning hints.
        db.execute("""CREATE TABLE IF NOT EXISTS ai_supplier_memory (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            observed_name TEXT NOT NULL,
            normalized_name TEXT NOT NULL,
            vendor_id UUID NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
            approved_count INTEGER NOT NULL DEFAULT 1 CHECK (approved_count > 0),
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked')),
            source_document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
            last_approved_by UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_approved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, normalized_name)
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_ai_supplier_memory_vendor ON ai_supplier_memory (tenant_id, vendor_id, status)")
        # Additive PAM storage for existing development databases. The
        # migration file is the source of truth; this keeps older local
        # databases compatible when the application is started directly.
        db.execute("""CREATE TABLE IF NOT EXISTS support_sessions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            admin_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            reason TEXT NOT NULL CHECK (btrim(reason) <> ''),
            permission TEXT NOT NULL DEFAULT 'READ_ONLY' CHECK (permission = 'READ_ONLY'),
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked', 'expired')),
            granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at TIMESTAMPTZ NOT NULL,
            revoked_at TIMESTAMPTZ,
            last_accessed_at TIMESTAMPTZ,
            access_count INTEGER NOT NULL DEFAULT 0 CHECK (access_count >= 0),
            CONSTRAINT support_session_expiry_after_grant CHECK (expires_at > granted_at),
            CONSTRAINT support_session_revoked_at CHECK (status <> 'revoked' OR revoked_at IS NOT NULL)
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_support_sessions_admin_status ON support_sessions (admin_id, status, expires_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_support_sessions_tenant_created ON support_sessions (tenant_id, granted_at DESC)")
        # Seed data is inserted with explicit document codes, so older
        # databases can have sequences behind the highest existing code.
        # Align each sequence before accepting new uploads to avoid a unique
        # document_code collision being returned as a generic 503.
        for kind, sequence in (
            ("invoice", "document_invoice_seq"),
            ("bill", "document_bill_seq"),
            ("receipt", "document_receipt_seq"),
            ("credit_note", "document_credit_note_seq"),
            ("debit_note", "document_debit_note_seq"),
        ):
            db.execute(
                f"""SELECT setval('{sequence}', GREATEST(
                    COALESCE((SELECT max(NULLIF(regexp_replace(document_code, '[^0-9]', '', 'g'), '')::bigint)
                              FROM documents WHERE kind=%s), 100000),
                    (SELECT last_value FROM {sequence})
                ))""",
                (kind,),
            )


def check_schema_compatibility():
    """Read-only prerequisites; owner migrations are an explicit services/admin/manage.py action."""
    from database.schema_compatibility import check_runtime_schema
    with connect() as db:
        check_runtime_schema(db)


def warm_ocr_on_start():
    """OCR_WARM_ON_START=true checks OCR at startup, in a child process that is then ended (default false).

    Costs startup time. Nothing stays loaded, so the first upload is not faster.
    A failure is logged and never stops the API; each document starts its own OCR child.
    """
    if os.getenv("OCR_WARM_ON_START", "false").strip().lower() != "true":
        return None
    try:
        from services.extraction.lite import pages
        seconds = pages.warm_engine()
        logging.getLogger(__name__).info("OCR engine warmed in %ss", seconds)
        return seconds
    except Exception:
        logging.getLogger(__name__).exception("OCR warm-up failed; it will load on first use")
        return None


def log_statement_timeout():
    """Once at start (SEC-04): the timeout a fresh transaction gets, and the server's own default for this role,
    which shows whether the optional ALTER ROLE in docs/security/debug/SEC-04.md is in place."""
    try:
        with connect() as db:
            row = db.execute("""SELECT current_setting('statement_timeout') AS effective,
                reset_val || coalesce(unit, '') AS role_default FROM pg_settings
                WHERE name='statement_timeout'""").fetchone()
    except Exception as exc:  # noqa: BLE001 - a log line must not stop the start; the schema check already ran
        logging.getLogger(__name__).warning("Could not read the database statement_timeout: %s", type(exc).__name__)
        return
    logging.getLogger(__name__).info("Database statement_timeout: %s in each transaction (server default for this "
                                     "role: %s)", row["effective"], row["role_default"])


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Check storage and schema prerequisites at startup."""
    if problem := app_env_problem():
        raise RuntimeError(f"Refusing to start: {problem} See docs/security/debug/SEC-04.md.")
    if is_production() and not object_store.enabled():
        raise RuntimeError(PRODUCTION_STORAGE_ERROR)
    if is_production() and (problems := production_setting_problems()):
        raise RuntimeError("Refusing to start in production: " + "; ".join(problems)
                           + ". See docs/security/debug/SEC-04.md.")
    if public_site.is_public() and not is_production() and (problems := public_setting_problems()):
        raise RuntimeError("Refusing to start on a public address: " + "; ".join(problems)
                           + ". See docs/DEPLOY_STAGING.md, section 9.")
    check_schema_compatibility()
    log_statement_timeout()
    # With the default in-process queue this API is also the extraction worker:
    # start the loop that recovers expired leases and dispatches waiting jobs.
    from services.agents import dispatcher
    from services.queue.backend import queue_backend
    dispatcher.start()  # the agent worker may start (by the supervisor's tick) until this API stops
    inline_queue = queue_backend() == "inline"
    if inline_queue:
        from services.queue import inline
        inline.start_supervisor()
    warm_ocr_on_start()
    try:
        yield
    finally:
        if inline_queue:
            inline.stop_supervisor()
        # The agent worker (AG-08) is woken by the supervisor's tick, so it stops after the supervisor (AG-38), and
        # no tick still running can start it again. A job it was running is released by its lease if unfinished. No
        # database call.
        dispatcher.stop(final=True)


app = FastAPI(
    title="SAIC - Accounting Intelligence API",
    description="Secure accounting document ingestion, AI extraction, validation, review, approval, standardisation and platform administration.",
    version="0.1.0",
    lifespan=lifespan,
    # The interactive API pages and schema are for development only (SEC-04).
    **({} if app_env() == "development" and not strict_browser_rules()
       else {"docs_url": None, "redoc_url": None, "openapi_url": None}),
)
log = logging.getLogger(__name__)
_frontend_origins = _configured_frontend_origins(
    "http://localhost:3000,http://127.0.0.1:3000,https://accounting-intelligence-frontend.vercel.app"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_frontend_origins,
    allow_origin_regex=None if strict_browser_rules() else r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+):(3000|3001|3002)$",
    allow_credentials=True,
    allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "Origin", "X-Requested-With", "X-Support-Session"],
    expose_headers=[REQUEST_ID_HEADER],
)
SESSION = "ai_session"
ACCESS = "ai_access"
REFRESH = "ai_refresh"
MFA = "ai_mfa"
RESET = "ai_reset"
PRIVILEGED_ROLES = frozenset({"super_admin", "local_admin"})
WORKSPACE_PERMISSIONS = {
    "admin": ("super_admin", frozenset({"dashboard", "approvals", "tenants", "users", "processing", "performance", "records", "audit", "settings", "profile"})),
    "company": ("local_admin", frozenset({"dashboard", "documents", "upload", "exceptions", "approvals", "evaluation", "records", "users", "validation-rules", "reports", "audit", "settings", "profile"})),
    "workspace": ("accountant", frozenset({"dashboard", "evaluation", "documents", "upload", "exceptions", "records", "reports", "settings", "help", "profile"})),
}
DETAIL_PAGES = frozenset({"tenants", "documents", "records"})
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254,
                                         pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Password = Annotated[str, StringConstraints(min_length=1, max_length=256)]
DUMMY_PASSWORD = hash_password(secrets.token_urlsafe(32))


def utcnow():
    return datetime.now(timezone.utc)


def validate_uploaded_bytes(filename: str, data: bytes):
    """Reject unsupported or obviously corrupt uploads before they enter storage/queues."""
    from security.upload_guard import (
        SCANNER_ERROR_CODES,
        UploadSecurityError,
        validate_upload_payload,
    )
    try:
        validate_upload_payload(filename, data)
    except UploadSecurityError as exc:
        if exc.code in SCANNER_ERROR_CODES:  # scanning is on and the scanner failed: refuse (SEC-04)
            raise refuse(current_request(), 503, exc.code,
                         "The upload could not be checked for malware. Try again later.",
                         why=type(exc.__cause__).__name__ if exc.__cause__ else exc.code) from exc
        messages = {
            "UPLOAD_FILE_TYPE_UNSUPPORTED": "Unsupported file type. Accepted formats: PDF, PNG, JPG, TIFF, XLSX, or CSV.",
            "UPLOAD_SIGNATURE_INVALID": "The document could not be opened. Replace it with a valid, readable file.",
            "UPLOAD_FILE_SIGNATURE_INVALID": "The document could not be opened. Replace it with a valid, readable file.",
            "UPLOAD_MALWARE_DETECTED": "The uploaded file failed the malware scan.",
            "UPLOAD_ARCHIVE_PATH_INVALID": "The spreadsheet contains an unsafe archive path.",
        }
        raise HTTPException(422, messages.get(exc.code, "The document failed security validation.")) from exc


def secret():
    try:
        return jwt_secret()
    except RuntimeError as exc:
        log.error("Signing secret unavailable: %s", exc)  # the reason stays in the log, not the answer
        raise HTTPException(503, "Sign-in is not configured on the server.") from exc


# Super Admin platform endpoints remain available in normal mode. Endpoints
# below expose company financial evidence and therefore require a temporary,
# tenant-bound support session. The check is intentionally path based here so
# every component route gets the same guard, including routes added later.
SUPPORT_SESSION_HEADER = "X-Support-Session"
PROTECTED_FINANCIAL_PREFIXES = (
    "/api/documents",
    "/api/records",
    "/api/bank",
    "/api/bank-imports",
    "/api/ledger",
    "/api/reports",
    "/api/exports",
    "/api/erp",
    "/api/search",
    "/api/trace",
    "/api/record-amendments",
    # SEC-03: lists of one company's activity. A Super Admin with no support session read every company's here.
    "/api/exceptions",
    "/api/audit",
    "/api/ai-audit",
    "/api/processing/jobs",
    "/api/processing/metrics",
    "/api/processing/trends",
    # SEC-03: a company's user list. Outside a support session a Super Admin read every company's users.
    "/api/users",
)
# SEC-03: Super Admin routes refused with or without a support session (method, path pattern).
SUPER_ADMIN_REFUSED_ROUTES = (
    ("PATCH", re.compile(r"^/api/users/[^/]+/permissions$")),  # stored permissions belong to the company (15.9)
)
# SEC-03: platform writes under a protected prefix. A Super Admin makes them without a support session.
SUPER_ADMIN_PLATFORM_WRITES = (
    ("POST", re.compile(r"^/api/users/[^/]+/resend-invitation$")),  # a company admin's first invitation
)
# FIXES-18F1: the one read under a protected prefix that a Super Admin makes without a support session. The route then
# answers with ids, name, email, role and status only (``account_list_row``). Exactly this path, nothing under it.
ACCOUNT_LIST_PATH = "/api/users"


def is_protected_financial_request(request: Request):
    path = request.url.path.rstrip("/") or "/"
    # The support-view operation is a read-only operation even though its
    # legacy API uses POST. All other mutating requests are denied for a
    # Super Admin, including when a support session is active.
    if path.endswith("/support-view") and request.method == "POST":
        return True
    if any(request.method == method and pattern.match(path) for method, pattern in SUPER_ADMIN_PLATFORM_WRITES):
        return False
    return any(path == prefix or path.startswith(prefix + "/") for prefix in PROTECTED_FINANCIAL_PREFIXES)


def is_account_list_without_session(request: Request):
    """The account list, asked for with no support session. One that is named is checked as everywhere else."""
    return (request.method == "GET" and request.url.path == ACCOUNT_LIST_PATH
            and not request.headers.get(SUPPORT_SESSION_HEADER, "").strip())


def is_refused_for_super_admin(request: Request):
    path = request.url.path.rstrip("/") or "/"
    return any(request.method == method and pattern.match(path) for method, pattern in SUPER_ADMIN_REFUSED_ROUTES)


def _support_session_for_request(db, request: Request, user_id, tenant_id=None):
    session_id = request.headers.get(SUPPORT_SESSION_HEADER, "").strip()
    if not session_id:
        raise refuse(request, 403, "SUPPORT_SESSION_REQUIRED", "A valid tenant-bound support session is required.",
                     why="no_support_session_header")
    try:
        parsed = uuid.UUID(session_id)
    except ValueError:
        raise refuse(request, 403, "SUPPORT_SESSION_INVALID", "The support session is invalid or expired.",
                     why="malformed_support_session_id") from None
    row = db.execute("""SELECT * FROM support_sessions
        WHERE id=%s AND admin_id=%s AND status='active' AND expires_at>now()
          AND (%s::uuid IS NULL OR tenant_id=%s::uuid)""",
                     (parsed, user_id, tenant_id, tenant_id)).fetchone()
    if not row:
        raise refuse(request, 403, "SUPPORT_SESSION_INVALID",
                     "The support session is invalid, expired, revoked, or for another tenant.",
                     why="support_session_not_active")
    return row


def _audit_support_read(db, user, support_session, request: Request):
    # Log the endpoint and method only. Query strings and response bodies can
    # contain financial values and must not be copied into the audit trail.
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
        VALUES (%s,%s,%s,%s,'PRIVILEGED_FINANCIAL_READ',%s,%s)""",
               (support_session["tenant_id"], user["id"], user["name"], user["role"],
                request.url.path, json.dumps({"method": request.method,
                                              "supportSessionId": str(support_session["id"]),
                                              "permission": support_session["permission"]})))
    db.execute("""UPDATE support_sessions
        SET last_accessed_at=now(), access_count=access_count+1
        WHERE id=%s""", (support_session["id"],))


def _prepare_support_scope(request: Request, user):
    """Attach middleware-validated support scope for downstream SQL helpers."""
    if user["role"] != "super_admin" or not is_protected_financial_request(request):
        return user
    support_tenant = getattr(request.state, "support_tenant_id", None)
    if not support_tenant:
        return user
    scoped = dict(user)
    scoped["tenant_id"] = support_tenant
    scoped["support_session_id"] = getattr(request.state, "support_session_id", None)
    return scoped


def _nudge_queue_after(request: Request, response) -> None:
    """A signed-in user's request has just used the database: an idle queue supervisor may check for work now.

    Only a successful /api/ request carrying a validly signed access token counts (a local signature check, no
    query). Scanners and bots on the public URL (GET /, /wp-login.php, 404s, 401s) never wake the database (OPS-01).
    """
    if (response.status_code >= 400 or request.method == "OPTIONS" or not request.url.path.startswith("/api/")
            or request.url.path in ("/api/health", "/api/ready")):
        return
    try:
        decode_access_token(request.cookies.get(ACCESS, ""))
    except (jwt.InvalidTokenError, RuntimeError):
        return
    observability_routes.database_in_use()  # the readiness route may check the database while it is awake (OBS-01)
    queue_inline.nudge()


@app.middleware("http")
async def protect_requests(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        allowed_origins = set(_configured_frontend_origins("http://localhost:3000"))
        # Keep local development ports consistent with the CORS middleware and
        # the Playwright server (3000 is the normal app, 3001/3002 are test and
        # review servers). Production origins remain explicitly configured.
        if not strict_browser_rules():
            allowed_origins.update({
                f"http://{host}:{port}"
                for host in ("localhost", "127.0.0.1", "0.0.0.0")
                for port in (3000, 3001, 3002)
            })
        if request.headers.get("x-requested-with") != "AccountingIntelligence" or (origin and origin.rstrip("/") not in allowed_origins):
            why = "origin_not_allowed" if origin and origin.rstrip("/") not in allowed_origins else "missing_marker"
            return _refusal_response(refuse(request, 403, "ORIGIN_NOT_ALLOWED", "Request origin is not allowed.",
                                            why=why))
    protected, refused = is_protected_financial_request(request), is_refused_for_super_admin(request)
    if protected or refused:
        with connect() as db:
            try:
                user = session_user(db, request)
            except HTTPException:
                # Let the endpoint's normal authentication guard produce the
                # 401. This also keeps isolated handler tests independent from
                # the request middleware while never allowing an unauthenticated
                # request through the route itself.
                user = None
            if user and user["role"] == "super_admin" and not is_account_list_without_session(request):
                try:
                    if refused:
                        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED",
                                     "A Super Admin cannot change this for a company.", why="super_admin_refused_route")
                    # Support sessions are read-only. The only POST exception
                    # is the legacy support-view endpoint, which returns a
                    # snapshot and cannot mutate accounting state.
                    if request.method not in {"GET", "HEAD"} and not request.url.path.rstrip("/").endswith("/support-view"):
                        raise refuse(request, 403, "SUPPORT_READ_ONLY", "Super Admin support mode is read-only.",
                                     why="write_in_support_mode")
                    support = _support_session_for_request(db, request, user["id"])
                    # A support session reads one company. A request that names another company is refused (SEC-03).
                    named = request.query_params.get("tenant_id", "").strip()
                    if named and named.lower() != str(support["tenant_id"]).lower():
                        raise refuse(request, 403, "SUPPORT_SESSION_OTHER_COMPANY",
                                     "The support session is for another company.", why="tenant_id_query_mismatch")
                    request.state.support_tenant_id = support["tenant_id"]
                    request.state.support_session_id = support["id"]
                    _audit_support_read(db, user, support, request)
                except HTTPException as exc:
                    return _refusal_response(exc)
    response = await call_next(request)
    _nudge_queue_after(request, response)
    response.headers["Cache-Control"] = "no-store"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    # SAMEORIGIN, not DENY: the review page shows the original PDF in an
    # <iframe src="/api/documents/{id}/file"> served through the same-origin
    # frontend proxy. DENY blanks that preview; SAMEORIGIN still blocks
    # framing by any other site.
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if strict_browser_rules():
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


app.add_middleware(RequestGuard)  # added last, so it is outermost and every answer above gets the ID


@app.exception_handler(Exception)
async def unexpected_error(_request: Request, exc: Exception):
    # Never return connection strings, credentials or database details to the browser: the answer is a code and the
    # request ID, and the trace goes to the log with the same ID (OBS-01, services/observability/errors.py).
    # This handler runs outside RequestGuard, so the ID is read from the request and set on the answer here.
    request_id = getattr(_request.state, "request_id", None) or uuid.uuid4().hex
    _request.scope.setdefault("state", {})["request_id"] = request_id
    token = _request_scope.set(_request.scope)  # RequestGuard has already cleared it; the log fields need it
    try:
        route = logging_config.request_fields(_request.scope)["route"]
        observability_errors.report(exc, request_id=request_id, route=route)
    finally:
        _request_scope.reset(token)
    return JSONResponse(observability_errors.response_body(request_id), status_code=observability_errors.STATUS,
                        headers={REQUEST_ID_HEADER: request_id})


def rate_limit(key: str, maximum: int, seconds: int, *, message: str | None = None, code: str | None = None):
    # A separate transaction ensures failures cannot roll back the attempt counter.
    with connect() as db:
        row = db.execute("""INSERT INTO auth_rate_limits(key) VALUES (%s)
            ON CONFLICT(key) DO UPDATE SET
              hits = CASE WHEN auth_rate_limits.window_start < now() - %s * interval '1 second'
                          THEN 1 ELSE auth_rate_limits.hits + 1 END,
              window_start = CASE WHEN auth_rate_limits.window_start < now() - %s * interval '1 second'
                                  THEN now() ELSE auth_rate_limits.window_start END
            RETURNING hits""", (digest(key), seconds, seconds)).fetchone()
    if row["hits"] > maximum:
        detail = message or "Too many attempts. Please wait and try again."
        if code:
            detail = {"code": code, "message": detail}
        raise HTTPException(429, detail)


def session_seconds(db, user):
    """How long a new session lasts: the company's saved session timeout (Settings), never above SESSION_SECONDS
    (SEC-04). The refresh token keeps the end time, so it is the longest a sign-in lasts, not an idle timer."""
    row = db.execute("SELECT session_timeout_minutes FROM workspace_settings WHERE tenant_id IS NOT DISTINCT FROM %s",
                     (user.get("tenant_id"),)).fetchone()
    minutes = row["session_timeout_minutes"] if row else None
    return min(SESSION_SECONDS, max(15 * 60, int(minutes) * 60)) if minutes else SESSION_SECONDS


def issue_session(db, user):
    session_id = str(uuid.uuid4())
    refresh_token = secrets.token_urlsafe(48)
    expires_at = utcnow() + timedelta(seconds=session_seconds(db, user))
    db.execute("INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at) VALUES (%s,%s,%s,%s)",
               (session_id, digest(refresh_token), user["id"], expires_at))
    return session_id, refresh_token, expires_at


def set_user_session_cookies(response: Response, user, session_id: str, refresh_token: str, expires_at: datetime):
    response.set_cookie(ACCESS, create_access_token(str(user["id"]), session_id),
                        max_age=ACCESS_TOKEN_SECONDS, httponly=True,
                        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
                        samesite=auth_cookie_samesite(), path="/api")
    response.delete_cookie(SESSION, path="/api")
    response.set_cookie(REFRESH, refresh_token, max_age=max(1, int((expires_at - utcnow()).total_seconds())),
                        httponly=True, secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
                        samesite=auth_cookie_samesite(), path="/api/auth")


def clear_auth_cookies(response: Response):
    response.delete_cookie(ACCESS, path="/api")
    response.delete_cookie(REFRESH, path="/api/auth")
    response.delete_cookie(MFA, path="/api/auth")
    response.delete_cookie(SESSION, path="/api")


def user_by_email(db, email):
    return db.execute("""SELECT u.*, t.tenant_code, t.name AS tenant_name, t.status AS tenant_status
        FROM users u LEFT JOIN tenants t ON t.id=u.tenant_id WHERE lower(u.email)=%s""", (email,)).fetchone()


def active(user):
    # An agent account (AG-03) is never a person who can sign in, hold a session or reset a password.
    return (user and user["role"] != "agent" and user["status"] == "active"
            and (not user["tenant_id"] or user["tenant_status"] == "active"))


def public_user(user):
    return {"id": str(user["id"]), "name": user["name"], "email": user["email"],
            "role": user["role"].upper(), "tenantId": str(user['tenant_id']) if user['tenant_id'] else None,
            "tenantCode": user.get('tenant_code'),
            "tenantName": user.get("tenant_name") or "",
            "status": user["status"].upper(), "mustChangePassword": user["must_change_password"],
            "invitedBy": str(user["invited_by"] or ""),
            "invitedAt": str(user["invited_at"] or ""), "lastLogin": str(user["last_login_at"] or "")}


def session_user(db, request):
    token = request.cookies.get(ACCESS, "")
    try:
        claims = decode_access_token(token)
    except (jwt.InvalidTokenError, RuntimeError):
        raise HTTPException(401, "Sign in with an active company account.")
    user = db.execute("""SELECT u.*, t.tenant_code, t.name AS tenant_name, t.status AS tenant_status
        FROM web_sessions s JOIN users u ON u.id=s.user_id
        LEFT JOIN tenants t ON t.id=u.tenant_id
        WHERE s.session_id=%s AND u.id=%s AND s.expires_at>now()""",
        (claims["jti"], claims["sub"])).fetchone()
    if not active(user):
        raise HTTPException(401, "Sign in with an active company account.")
    logging_config.bind_identity(request.state, user)  # the log lines that follow name the user and company (OBS-01)
    return user


class Credentials(BaseModel):
    email: Email
    password: Password


class EmailInput(BaseModel):
    email: Email


class VerifyInput(EmailInput):
    code: Annotated[str, StringConstraints(pattern=r"^\d{6}$")]


class MfaInput(BaseModel):
    code: Annotated[str, StringConstraints(pattern=r"^\d{6}$")]


class NewPassword(BaseModel):
    password: Password
    confirmation: Password

    def validate_password(self):
        if self.password != self.confirmation or not strong_password(self.password):
            raise HTTPException(422, "Use 8-256 characters with uppercase, lowercase, number and symbol; match both passwords.")


class ActivationInput(NewPassword):
    token: Annotated[str, StringConstraints(min_length=32, max_length=256)]


class CompanyInput(BaseModel):
    company: Text
    registration: Text
    contact: Text
    email: Email
    phone: str = Field(default="", max_length=50)
    accounts: int = Field(ge=1, le=1000, strict=True)
    employees: list[Email] = Field(default_factory=list, max_length=1000)
    notes: str = Field(default="", max_length=4000)


class SettingsInput(BaseModel):
    timezone: str = Field(min_length=1, max_length=80)
    notifications: str = Field(min_length=1, max_length=40)
    sessionTimeoutMinutes: int = Field(default=480, ge=15, le=480)
    defaultDocumentView: str = Field(default="all", pattern="^(all|exceptions|review)$")
    emailAssignmentNotifications: bool = True
    processingStatusNotifications: bool = True
    uploadMaxSizeMb: int = Field(default=20, ge=1, le=20)
    allowCameraUploads: bool = True


class ProfileInput(BaseModel):
    name: Text
    avatar: str = Field(default="", max_length=2_000_000)


class ValidationRulesInput(BaseModel):
    supplier: bool
    invoice: bool
    date: bool
    total: bool
    duplicate: bool
    invoiceByType: bool = True
    billReferenceByType: bool = True
    receiptIdentifierByType: bool = False
    threshold: float = Field(ge=0, le=100)


class ExceptionUpdate(BaseModel):
    note: str = Field(default="", max_length=4000)


class ExceptionAssignment(BaseModel):
    userId: str


class InviteInput(BaseModel):
    name: Text
    email: Email


class CompanyUserInput(InviteInput):
    role: Literal["local_admin", "accountant"]


class UserStatusInput(BaseModel):
    status: Annotated[str, StringConstraints(pattern=r"^(active|disabled|invited|invitation_expired)$")]


class AdminCredentialsInput(BaseModel):
    name: Text
    password: Password = ""


class AIAssistInput(BaseModel):
    fields: list[Annotated[str, StringConstraints(min_length=1, max_length=64)]] | None = Field(default=None, max_length=5)


class AIAssistDecisionInput(BaseModel):
    field: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    decision: Literal["accepted", "rejected"]
    attemptId: Annotated[str, StringConstraints(max_length=64)] | None = None


class FieldCorrectionInput(BaseModel):
    value: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=4000)]
    expectedContentRevision: int = Field(strict=True, ge=1)

    @field_validator('value')
    @classmethod
    def reject_control_characters(cls, value: str):
        if any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError('Correction values must not contain control characters.')
        return value


class CompanyReviewInput(BaseModel):
    limit: int = Field(default=10, ge=1, le=10000)
    reason: str = Field(default="", max_length=4000)


class SupportSessionInput(BaseModel):
    tenantId: str = Field(min_length=1, max_length=64)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=4000)]
    durationMinutes: int = Field(default=15, ge=1, le=30)


class LimitRequestInput(BaseModel):
    requested: int = Field(ge=1, le=10000)
    reason: Text


class LimitReviewInput(BaseModel):
    approve: bool
    reason: Text


class BatchInput(BaseModel):
    name: Text
    documentIds: list[str] = Field(default_factory=list, max_length=500)


class ReviewInput(BaseModel):
    decision: Annotated[str, StringConstraints(pattern=r"^submitted$")] = "submitted"
    note: str = Field(default="", max_length=4000)
    expectedContentRevision: int = Field(ge=1)


class ReviewDecisionInput(BaseModel):
    decision: Annotated[str, StringConstraints(pattern=r"^(approved|rejected|returned)$")]
    note: str = Field(default="", max_length=4000)
    expectedContentRevision: int = Field(ge=1)


class LineItemCorrectionInput(FieldCorrectionInput):
    value: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=2000)]



class RecordAmendmentInput(BaseModel):
    reason: str = Field(min_length=1, max_length=4000)


class ReconciliationInput(BaseModel):
    relatedDocumentId: str
    relationType: Annotated[str, StringConstraints(pattern=r"^(credit_for|debit_for|adjustment_of|related_to)$")]
    amount: str | None = Field(default=None, pattern=r"^(0|[1-9]\d*)(\.\d{1,2})?$")
    note: str = Field(default="", max_length=2000)


class BankTransactionInput(BaseModel):
    postedDate: date | None = None
    valueDate: date | None = None
    description: str = Field(default="", max_length=2000)
    reference: str | None = Field(default=None, max_length=500)
    debit: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    credit: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")


class BankImportInput(BaseModel):
    sourceBankAccountRef: str = Field(min_length=1, max_length=200)
    mappingVersion: str = Field(default="v1", min_length=1, max_length=100)
    rows: list[BankTransactionInput] = Field(min_length=1, max_length=10000)


class ReconciliationCandidateInput(BaseModel):
    bankTransactionId: str
    recordId: str
    proposedBy: Annotated[str, StringConstraints(pattern=r"^(rules|semantic_match|accountant)$")] = "accountant"
    reasonCodes: list[str] = Field(default_factory=list, max_length=20)


class ReconciliationDecisionInput(BaseModel):
    candidateId: str
    decision: Annotated[str, StringConstraints(pattern=r"^(confirmed|rejected|reversed)$")]
    expectedRevision: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=2000)


class AccountInput(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    accountClass: Annotated[str, StringConstraints(pattern=r"^(asset|liability|equity|revenue|cogs|expense)$")]
    parentId: str | None = None


class CostCentreInput(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)


class BankCodingInput(BaseModel):
    accountId: str | None = None
    costCentreId: str | None = None
    decision: Annotated[str, StringConstraints(pattern=r"^(accepted|overridden|manual|cleared)$")] = "manual"
    reason: str | None = Field(default=None, max_length=2000)
    suggestionId: str | None = None

class BankReconciliationPeriodInput(BaseModel):
    bankAccountRef: str = Field(min_length=1, max_length=200)
    startsOn: date
    endsOn: date
    openingBalance: Decimal
    closingBalance: Decimal
    bookBalance: Decimal
    statementAdjustment: Decimal = Decimal("0")
    bookAdjustment: Decimal = Decimal("0")
    adjustmentEvidence: str | None = Field(default=None, max_length=4000)

class BankReconciliationReopenInput(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class NamedInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    color: str = "#64748b"


class FilterInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    resource: Annotated[str, StringConstraints(pattern=r"^(documents|exceptions|records)$")]
    definition: dict = Field(default_factory=dict)
    isShared: bool = False


class ReminderInput(BaseModel):
    documentId: str
    assignedTo: str
    remindAt: datetime


class NotificationInput(BaseModel):
    userId: str
    type: str
    title: str
    message: str
    resource: str | None = None


class BackupInput(BaseModel):
    backupType: Annotated[str, StringConstraints(pattern=r"^(database|documents|full)$")]


class VersionInput(BaseModel):
    storagePath: str
    fileHashSha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-fA-F]{64}$")]
    fileSizeBytes: int = Field(gt=0)


class ExportInput(BaseModel):
    resource: Annotated[str, StringConstraints(pattern=r"^(records|documents|exceptions)$")]
    filters: dict = Field(default_factory=dict)
    format: Annotated[str, StringConstraints(pattern=r"^(csv|json|xlsx)$")] = "csv"


class PermissionInput(BaseModel):
    permissionKey: str
    granted: bool = True


class PlatformNotificationInput(BaseModel):
    notificationType: str
    severity: Annotated[str, StringConstraints(pattern=r"^(info|warning|critical)$")]
    title: str
    message: str


class AmendmentDecisionInput(BaseModel):
    decision: Annotated[str, StringConstraints(pattern=r"^(approved|rejected)$")]


class BulkActionInput(BaseModel):
    documentIds: list[str] = Field(min_length=1, max_length=500)
    action: Annotated[str, StringConstraints(pattern=r"^(assign|tag|export)$")]
    userId: str | None = None
    tagId: str | None = None


class CustomFieldInput(BaseModel):
    fieldKey: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=200)
    fieldType: Annotated[str, StringConstraints(pattern=r"^(text|number|date|boolean|select)$")]
    options: list[str] = Field(default_factory=list)
    required: bool = False


class PartyInput(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    registrationNumber: str | None = None
    address: str | None = None


class CommentInput(BaseModel):
    comment: Text
    pageNumber: int | None = Field(default=None, ge=1)
    fieldKey: str | None = Field(default=None, max_length=100)


class WorkloadInput(BaseModel):
    userId: str
    priority: Annotated[str, StringConstraints(pattern=r"^(low|normal|high|urgent)$")] = "normal"
    dueAt: datetime | None = None


class SupplierMatchInput(BaseModel):
    vendorId: str | None = None
    decision: Annotated[str, StringConstraints(pattern=r"^(accepted|rejected)$")]


class CustomerMatchInput(BaseModel):
    customerId: str | None = None
    decision: Annotated[str, StringConstraints(pattern=r"^(accepted|rejected)$")]


def require_workspace_user(request: Request, roles=None):
    with connect() as db:
        user = session_user(db, request)
    # A Super Admin's tenant is normally NULL. During a validated support
    # session, bind every downstream query that uses user['tenant_id'] to the
    # selected tenant. The middleware has already validated and audited the
    # request; this copy prevents the database-backed identity from being
    # mutated globally.
    support_tenant = getattr(request.state, "support_tenant_id", None)
    if user["role"] == "super_admin" and support_tenant:
        user = dict(user)
        user["tenant_id"] = support_tenant
        user["support_session_id"] = getattr(request.state, "support_session_id", None)
        logging_config.bind_identity(request.state, user)  # the company the support session acts for (OBS-01)
    if roles and user["role"] not in roles:
        raise HTTPException(403, "You do not have permission for this workspace.")
    return user


def api_user(row):
    return {"id": str(row["id"]), "name": row["name"], "email": row["email"],
            "role": row["role"].upper(), "tenantId": str(row["tenant_id"]) if row["tenant_id"] else None,
            "status": row["status"].upper(), "mustChangePassword": row["must_change_password"],
            "invitedBy": str(row["invited_by"]) if row.get("invited_by") else "",
            "invitedAt": str(row["invited_at"] or ""), "lastLogin": str(row["last_login_at"] or ""),
            "avatar": row.get("avatar") or ""}


def tenant_scope(user):
    if user["role"] == "super_admin":
        return user.get("tenant_id") if user.get("support_session_id") else None
    if not user.get("tenant_id"):
        # Only a Super Admin outside a support session may have no company; for anyone else None would match
        # every company in the `%s IS NULL OR tenant_id = %s` filters, so it is refused (SEC-03; SPK-05).
        raise refuse(current_request(), 403, "COMPANY_REQUIRED", "This account has no active company.",
                     why="no_tenant_for_company_role")
    return user["tenant_id"]


def _lock_upload_identity(db,tenant_id,file_hash):
    # Shared PostgreSQL lock across API processes, held until document/job commit.
    # A 64-bit collision only serializes unrelated uploads; lookup remains tenant/hash exact.
    key=int.from_bytes(hashlib.sha256(
        ("saic:upload:v1:"+str(tenant_id)+":"+file_hash).encode("ascii")).digest()[:8],
        byteorder="big",signed=True)
    row=db.execute(
        "SELECT pg_advisory_xact_lock(%s), current_setting('transaction_isolation') AS isolation",
        (key,)).fetchone()
    # READ COMMITTED takes a fresh duplicate-query snapshot AFTER a waiting lock.
    if not row or row.get('isolation')!='read committed':
        raise HTTPException(503,"Document upload requires a READ COMMITTED database transaction.")


def _processing_error(exc, document_id, job_id=None):
    detail = {'code':exc.code,'documentId':str(document_id),'dispatchAccepted':False,
              'message':'Processing could not be dispatched.' if exc.code=='DISPATCH_UNCONFIRMED'
                        else 'Processing is not eligible for retry in its current state.'}
    if job_id:
        detail['jobId']=str(job_id)
    if exc.job:
            detail.update(jobId=str(exc.job['id']),jobStatus=str(exc.job.get('status') or 'UNKNOWN').upper())
    raise HTTPException(503 if exc.code=='DISPATCH_UNCONFIRMED' else 409,detail)


def _lock_workspace_document(db, document_id, user, *, protect_record=True):
    """Authorize and lock within the caller's transaction; display codes never scope SQL."""
    if user['role'] not in {'accountant', 'local_admin'} or not user.get('tenant_id'):
        raise HTTPException(403, 'This document action requires a company accountant or administrator.')
    visibility = ' AND (d.owner_id=%s OR d.assigned_to=%s)' if user['role'] == 'accountant' else ''
    params = [document_id, user['tenant_id']] + ([user['id'], user['id']] if visibility else [])
    document = db.execute('SELECT d.* FROM documents d WHERE d.id=%s AND d.tenant_id=%s' + visibility + ' FOR UPDATE', params).fetchone()
    if not document:
        raise HTTPException(404, 'Document not found.')
    # A set-aside document takes part in nothing (edits, review, approval, retry) until a local admin restores it.
    from services.set_aside import refuse_set_aside
    refuse_set_aside(document)
    if protect_record and (document['status'] in {'completed', 'standardised'} or db.execute(
            'SELECT 1 FROM standardised_records WHERE document_id=%s LIMIT 1', (document_id,)).fetchone()):
        raise HTTPException(409, 'Standardised documents require an amendment.')
    return document


def _require_current_extraction(db, document_id):
    extraction = db.execute('SELECT * FROM raw_extractions WHERE document_id=%s AND is_current=true', (document_id,)).fetchone()
    if not extraction:
        raise HTTPException(409, 'The document has no current extraction to review.')
    return extraction






















































































def _authorised_document(request: Request, document_id: str):
    user = require_workspace_user(request, {"super_admin", "local_admin", "accountant"})
    with connect() as db:
        visibility = " AND (owner_id=%s OR assigned_to=%s)" if user["role"] == "accountant" else ""
        params = [document_id, tenant_scope(user), tenant_scope(user)]
        if user["role"] == "accountant":
            params.extend([user["id"], user["id"]])
        row = db.execute(f"SELECT * FROM documents WHERE id=%s AND (%s IS NULL OR tenant_id=%s){visibility}", params).fetchone()
    if not row:
        raise HTTPException(404, "Document not found.")
    return user

































































# Accountant workflow endpoints backed by the workflow extension tables.






































































































def _bank_row_values(row: BankTransactionInput):
    debit = row.debit
    credit = row.credit
    if debit is not None and debit == 0:
        debit = None
    if credit is not None and credit == 0:
        credit = None
    if (debit is not None) == (credit is not None):
        return None, None, None, "A row must contain exactly one positive debit or credit amount."
    currency = row.currency.upper() if row.currency else None
    if not currency:
        return None, None, None, "A currency is required for a Money In/Money Out row."
    if debit is not None:
        return "money_out", debit, -debit, None
    return "money_in", credit, credit, None


def _bank_transaction_dto(row):
    return {
        "id": str(row["id"]), "importId": str(row["import_id"]), "sourceRow": row["source_row"],
        "postedDate": str(row["posted_date"]) if row["posted_date"] else None,
        "valueDate": str(row["value_date"]) if row["value_date"] else None,
        "description": row["description"], "reference": row["reference"],
        "debit": decimal_text(row["debit_decimal"]), "credit": decimal_text(row["credit_decimal"]),
        "amount": decimal_text(abs(row["signed_amount_decimal"])) if row["signed_amount_decimal"] is not None else None,
        "signedAmount": decimal_text(row["signed_amount_decimal"]), "direction": row["direction"],
        "currency": row["currency"], "status": row["status"], "createdAt": str(row["created_at"]),
    }














def _uuid_or_422(value, label):
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, f"Invalid {label}.")






def _account_dto(row):
    return {"id": str(row["id"]), "code": row["code"], "name": row["name"],
            "accountClass": row["account_class"], "parentId": str(row["parent_id"]) if row["parent_id"] else None,
            "isActive": row["is_active"]}










def _cost_centre_dto(row):
    return {"id": str(row["id"]), "code": row["code"], "name": row["name"], "isActive": row["is_active"]}














# Keep the generated OpenAPI documentation usable as the API grows. Routes are
# grouped by capability without changing their paths or authorization rules.
_OPENAPI_TAGS = [
    ("/api/auth", "Authentication"),
    ("/api/workspace/navigation", "Workspace"),
    ("/api/tenants", "Tenant Management"),
    ("/api/company-requests", "Tenant Management"),
    ("/api/account-limit-requests", "Tenant Management"),
    ("/api/users", "User Management"),
    ("/api/documents", "Documents"),
    ("/api/exceptions", "Validation & Exceptions"),
    ("/api/validation-rules", "Validation & Exceptions"),
    ("/api/accountant/inbox", "Accountant Workspace"),
    ("/api/accountant/batches", "Accountant Workspace"),
    ("/api/document-tags", "Document Management"),
    ("/api/saved-filters", "Document Management"),
    ("/api/review-reminders", "Notifications"),
    ("/api/notifications", "Notifications"),
    ("/api/backups", "System Operations"),
    ("/api/admin/mfa-recovery-requests", "Security Administration"),
    ("/api/supplier-matches", "Contacts"),
    ("/api/customer-matches", "Contacts"),
    ("/api/platform/notifications", "Platform Administration"),
    ("/api/custom-fields", "Workspace Configuration"),
    ("/api/documents", "Documents"),
    ("/api/suppliers", "Contacts"),
    ("/api/customers", "Contacts"),
    ("/api/processing", "AI Processing"),
    ("/api/records", "Standardised Records"),
    ("/api/record-amendments", "Standardised Records"),
    ("/api/reports", "Reports & Exports"),
    ("/api/exports", "Reports & Exports"),
    ("/api/bank", "Money In & Money Out"),
    ("/api/audit", "Audit & Security"),
    ("/api/permissions", "Audit & Security"),
]
# Register component routes before applying the shared OpenAPI tag policy.
from services.routes.registry import register_component_routes
register_component_routes(router, globals())
observability_routes.register(router)  # GET /api/ready (OBS-01)
app.include_router(router)

for _route in app.routes:
    if hasattr(_route, "path") and _route.path.startswith("/api/") and not getattr(_route, "tags", None):
        _path = _route.path
        _special = (
            "Review & Approval" if "/review" in _path or "/review/" in _path else
            "Contacts" if "-matches" in _path else
            next((tag for prefix, tag in _OPENAPI_TAGS if _path.startswith(prefix)), "Platform")
        )
        _route.tags = [_special]

