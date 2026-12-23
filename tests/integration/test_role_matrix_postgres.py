"""RBAC-01: the role matrix in security/role_matrix/ against the code, route by route (docs/specs/RBAC-01.md).

Every registered route method is called as nobody, as an accountant, as a local admin, and as a Super Admin without
and with a support session, with one synthetic company's own ids (SEC-03's route walk: its seed, actors and
argument filling). Each answer is read as "the role check let the caller through" or "the role check refused", and
the five answers must equal the route's row in the matrix file of its own module.

Two things keep the answers about roles and the walk harmless:

- the role checks run inside the handlers, after FastAPI has validated the request, so a 422 would hide them. During
  the walk a request that fails validation still reaches its handler, with empty values for what was missing;
- every commit the app makes during the walk is a rollback, so no route changes the company or signs an actor out.

The file checks without a database also run in CI: every route has a row in its own module's file, no row is
stale, the two stored-permission routes are marked, and the files follow the format.
"""
from __future__ import annotations

import importlib
import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from urllib.parse import urlsplit

import fastapi.routing
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

import main
from database.schema_compatibility import apply_migrations
from security import role_matrix
from tests.integration import test_company_isolation_postgres as sec03

pytestmark = pytest.mark.runtime_defaults
ACTORS = ("nobody", "accountant", "local_admin", "super_admin", "super_admin_session")
READS = frozenset({"GET", "HEAD"})

# Answers in which the role check refuses the caller: (status, detail text or reason code).
ROLE_REFUSALS = frozenset({
    (401, "Sign in with an active company account."),
    (403, "You do not have permission for this workspace."),
    (403, "Your account role cannot access this workspace route."),
    (403, "SUPPORT_SESSION_REQUIRED"),
    (403, "SUPPORT_SESSION_INVALID"),
    (403, "SUPPORT_SESSION_OTHER_COMPANY"),
    (403, "SUPPORT_READ_ONLY"),
    (403, "SUPER_ADMIN_NOT_ALLOWED"),
    (403, "COMPANY_REQUIRED"),
    (403, "RECOVERY_SUPER_ADMIN_REQUIRED"),
    (403, "This operation requires a company workspace."),
    (403, "AGENT_POLICY_ROLE"),  # AG-05: services/routes/agents/policy.py, a role the route does not allow
})
# 401 and 403 answers that are not about who calls: a server switch that is off, or a public route's own input check.
# Any other 401 or 403 fails the walk until it is put in one of the two lists.
OTHER_REFUSALS = frozenset({
    (403, "AI_ASSIST_OFF"),
    (401, "Verify your email code before resetting your password."),
    (401, "AUTH_INVALID_CREDENTIALS"),
    (403, "Use the email reset flow to change your password."),  # an account state (no forced change), not a role
    # The proposal's own action narrows approve and reject after the route's role check let the caller through
    # (AG-04 decision 4; agents.actions.toml). Seen since AG-06 registered the seed's document.submit_for_review.
    (403, "AGENT_ACTION_ROLE"),
    # The walk's people have no authenticator, so the fresh-code route has nothing to check a code against (RBAC-05).
    (403, "STEP_UP_NOT_ENROLLED"),
})
# Inputs that some handlers check before their role check; without them every caller, nobody included, would get the
# same input error and look let through. They fill what SEC-03's walk leaves generic.
PATH_VALUES = {"document_type": "invoice", "report": "aged-receivables-summary"}
QUERY_BY_NAME = {"asOf": "2026-08-31", "fromDate": "2026-08-01", "toDate": "2026-08-31", "fromMonth": "2026-01",
                 "toMonth": "2026-08", "type": "receivables"}
# The workspace check answers per path (main.WORKSPACE_PERMISSIONS); it is walked with a page of the local admin's area.
QUERY_VALUES = {("GET", "/api/auth/authorize"): {"path": "company/dashboard"}}
NOBODY_EMAIL = "nobody.rbac01@example.test"
STRONG = "Rbac01-Walk-Password!"
BODIES = {
    ("POST", "/api/auth/login"): {"email": NOBODY_EMAIL, "password": STRONG},
    ("POST", "/api/auth/forgot-password"): {"email": NOBODY_EMAIL},
    ("POST", "/api/auth/verify-reset-code"): {"email": NOBODY_EMAIL, "code": "000000"},
    ("POST", "/api/auth/verify-mfa"): {"code": "000000"},
    ("POST", "/api/auth/change-password"): {"password": STRONG, "confirmation": STRONG},
    ("POST", "/api/auth/reset-password"): {"password": STRONG, "confirmation": STRONG},
    ("POST", "/api/auth/activate"): {"password": STRONG, "confirmation": STRONG, "token": "rbac01-" + "0" * 40},
    ("POST", "/api/company-requests"): {"company": "RBAC-01 Walk Trading", "registration": "RBAC01WALK",
                                        "contact": "RBAC-01 Walk", "email": NOBODY_EMAIL, "accounts": 1},
    ("POST", "/api/bank/reconciliation/candidates/{candidate_id}/decision"): {
        "candidateId": sec03.PLACEHOLDER, "decision": "rejected", "expectedRevision": 1},
    ("POST", "/api/myinvois/consolidated"): {"documentType": "invoice", "dateFrom": "2026-08-01",
                                             "dateTo": "2026-08-31", "documentIds": [sec03.PLACEHOLDER],
                                             "idempotencyKey": "rbac01-walk"},
    ("POST", "/api/erp/documents/{document_type}/{document_id}/transfer"): {"targetType": "invoice"},
}
# The routes of the stored permissions: the permissions are stored and granted, and no request reads them.
PERMISSION_ROUTES = {("GET", "/api/permissions"), ("PATCH", "/api/users/{user_id}/permissions")}


def _registered() -> dict[tuple[str, str], str]:
    return {(method, route.path): route.endpoint.__module__ for route, method in sec03._routes()}


# ------------------------------------------------------------------------------------------------ the files

def test_every_registered_route_has_a_row_in_its_own_modules_file():
    rows, registered = role_matrix.load(), _registered()
    missing = sorted(f"{m} {p} (add it to security/role_matrix/{role_matrix.file_name(module)})"
                     for (m, p), module in registered.items() if (m, p) not in rows)
    misplaced = sorted(f"{m} {p} is in {role_matrix.file_name(rows[(m, p)].module)}, its module's file is "
                       f"{role_matrix.file_name(module)}"
                       for (m, p), module in registered.items() if (m, p) in rows and rows[(m, p)].module != module)
    stale = sorted(f"{m} {p} in {role_matrix.file_name(row.module)} is not a registered route"
                   for (m, p), row in rows.items() if (m, p) not in registered)
    assert missing == [] and misplaced == [] and stale == []


def test_the_two_permission_routes_are_marked_stored_not_enforced():
    rows = role_matrix.load()
    assert {route for route, row in rows.items() if row.note == role_matrix.STORED_NOT_ENFORCED} == PERMISSION_ROUTES


def test_agents_are_not_a_column():
    assert "agent" not in role_matrix.ROLES  # an agent cannot sign in (AG-03); its actions are decided by decide (AG-05)


@pytest.mark.parametrize("text,message", [
    ('"GET /x" = { roles = ["accountant"] }', "super_admin"),
    ('"GET /x" = { roles = ["agent"], super_admin = "no" }', "roles"),
    ('"GET /x" = { roles = ["accountant"], super_admin = "sometimes" }', "super_admin"),
    ('"FETCH /x" = { roles = [], super_admin = "no" }', "METHOD"),
    ('"GET /x" = { roles = [], super_admin = "no", owner = "me" }', "may have note"),
    ('"GET /x" = { roles = [], super_admin = "no", note = " " }', "note"),
])
def test_a_broken_matrix_file_is_refused(tmp_path, text, message):
    (tmp_path / "documents.routes.toml").write_text(text, encoding="utf-8")
    with pytest.raises(role_matrix.MatrixError, match=message):
        role_matrix.load(tmp_path)


def test_a_route_may_have_a_row_in_one_file_only(tmp_path):
    for name in ("documents.routes.toml", "bank.routes.toml"):
        (tmp_path / name).write_text('"GET /x" = { roles = [], super_admin = "no" }', encoding="utf-8")
    with pytest.raises(role_matrix.MatrixError, match="already has a row"):
        role_matrix.load(tmp_path)


def test_a_file_is_named_after_its_module():
    assert role_matrix.file_name("services.routes.erp.documents") == "erp.documents.toml"
    assert role_matrix.module_name(role_matrix.FOLDER / "erp.documents.toml") == "services.routes.erp.documents"


# ------------------------------------------------------------------------------------------------ the walk

@pytest.fixture(scope="module")
def world(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    name = "rbac01_matrix_" + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "8", "S3_BUCKET": "",
                       "AUTH_SECRET": "synthetic-auth-secret-for-rbac01-matrix-tests",
                       "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects")),
                       "AI_EXTRACTION": "off", "AI_PROVIDERS": "gemini", "AI_ASSIST_PROVIDERS": "",
                       # Switches that answer before a route's role check: on, so the check is reached. With every
                       # key blank below, no model provider can be built and nothing leaves the machine.
                       "AI_ASSIST": "on", "ENABLE_SHARE_LINKS": "true", "ENABLE_MYINVOIS_PREP": "true"}.items():
        patch.setenv(key, value)
    for key in list(os.environ):  # a laptop's .env must not let the walk call a model or send an email
        if key.endswith("API_KEY") or key.startswith(("SMTP_", "BREVO_")):
            patch.setenv(key, "")

    @contextmanager
    def connect():
        with psycopg.connect(target, row_factory=dict_row) as db:
            yield db

    try:
        with connect() as db:
            apply_migrations(db, sec03.ROOT / "database/PostgreSQL Database schema.sql",
                             sec03.ROOT / "database/migrations")
        with connect() as db:
            company = sec03._seed_company(db, "alpha")
            super_admin = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                VALUES (NULL,'RBAC-01 Super Admin','super.rbac01@example.test','super_admin','active',false)
                RETURNING id""").fetchone()["id"]
            support = db.execute("""INSERT INTO support_sessions(admin_id,tenant_id,reason,expires_at)
                VALUES (%s,%s,'RBAC-01 role matrix test',now()+interval '1 hour') RETURNING id""",
                                 (super_admin, company["id"])).fetchone()["id"]
        world = {"connect": connect, "company": company}
        world["headers"] = {
            "nobody": dict(sec03.HEADERS),
            "accountant": sec03.Actor(world, company["accountant"]).headers,
            "local_admin": sec03.Actor(world, company["admin"]).headers,
            "super_admin": sec03.Actor(world, super_admin).headers,
            "super_admin_session": sec03.Actor(world, super_admin, support).headers,
        }
        yield world
    finally:
        patch.undo()
        sec03._close_idle_connections()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def harmless(monkeypatch):
    """During the walk every commit is a rollback, and a request that fails validation still reaches its handler."""
    original = fastapi.routing.solve_dependencies

    async def lenient(*, dependant, **kwargs):
        solved = await original(dependant=dependant, **kwargs)
        if solved.errors:
            for param in (*dependant.path_params, *dependant.query_params, *dependant.header_params,
                          *dependant.cookie_params, *dependant.body_params):
                solved.values.setdefault(param.name, None)
            for sub in dependant.dependencies:
                if sub.name:
                    solved.values.setdefault(sub.name, None)
            solved.errors.clear()
        return solved

    monkeypatch.setattr(fastapi.routing, "solve_dependencies", lenient)
    monkeypatch.setattr(psycopg.Connection, "commit", psycopg.Connection.rollback)


def _key(response) -> tuple[int, str]:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, dict):
        detail = detail.get("code")
    return response.status_code, detail if isinstance(detail, str) else ""


def _passed(response, actor: str) -> bool | str:
    """True when the role check let the caller through, False when it refused, a text when the answer says neither.

    A signed-in caller's crash (5xx) counts as let through: empty inputs often break a handler after its role check.
    Nobody never gets that far on a route that checks sign-in, so nobody's crash means the handler failed on its
    input first; the route then needs inputs in PATH_VALUES, QUERY_BY_NAME or BODIES."""
    key = _key(response)
    if key in ROLE_REFUSALS:
        return False
    if response.status_code in (401, 403) and key not in OTHER_REFUSALS:
        return f"unclassified answer {key}"
    if actor == "nobody" and response.status_code >= 500:
        return f"nobody's call crashed ({response.status_code}) before any sign-in check"
    return True


def _call(db, route, method, company, ids):
    """One request for a route, as SEC-03's walk builds it with the company's own ids, plus the inputs above."""
    values = sec03._path_values(db, route, company)
    values.update({name: value for name, value in PATH_VALUES.items() if name in values})
    params = sec03._query_values(db, route, company)
    params.update({q.name: QUERY_BY_NAME[q.name] for q in route.dependant.query_params if q.name in QUERY_BY_NAME})
    params.update(QUERY_VALUES.get((method, route.path), {}))
    body = None if method in READS else BODIES.get((method, route.path), sec03._body(route, ids))
    return method, route.path, route.path.format(**values), params, body


def observe(world, routes) -> dict[tuple[str, str], dict[str, bool | str]]:
    """Call each (route, method) once as every actor, the actors in parallel. Returns each actor's reading."""
    company = world["company"]["id"]
    with world["connect"]() as db:
        ids = {name: sec03._value(db, name, company) or sec03.PLACEHOLDER for name in sec03.PARAM_SOURCES}
        calls = [_call(db, route, method, company, ids) for route, method in routes]
    seen: dict[tuple[str, str], dict[str, bool | str]] = {(m, p): {} for m, p, *_ in calls}
    errors: list[BaseException] = []

    def run(actor):
        try:
            client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
            for method, template, path, params, body in calls:
                response = client.request(method, path, params=params, json=body, headers=world["headers"][actor])
                seen[(method, template)][actor] = _passed(response, actor)
        except BaseException as error:  # noqa: BLE001  reported below, in the test's own thread
            errors.append(error)

    threads = [threading.Thread(target=run, args=(actor,), name=f"rbac01-{actor}") for actor in ACTORS]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(600)
    assert errors == []
    return seen


def differences(rows, seen) -> list[str]:
    found = []
    for (method, path), answers in sorted(seen.items()):
        unknown = sorted(f"{actor}: {value}" for actor, value in answers.items() if isinstance(value, str))
        if unknown:
            found.append(f"{method} {path}: {'; '.join(unknown)}")
            continue
        roles = frozenset(role for role in role_matrix.ROLES if answers[role])
        super_admin = role_matrix.super_admin_value(answers["super_admin"], answers["super_admin_session"])
        row = rows.get((method, path))
        if row is None:  # the line to add, as the code answers today; check it before adding it
            found.append(f'{method} {path}: no row; the code answers '
                         f'"{method} {path}" = {{ roles = {json.dumps(sorted(roles))}, super_admin = "{super_admin}" }}')
        elif (row.roles, row.super_admin) != (roles, super_admin):
            found.append(f"{method} {path} ({role_matrix.file_name(row.module)}): the file says roles="
                         f"{sorted(row.roles)} super_admin={row.super_admin}; the code answers roles={sorted(roles)} "
                         f"super_admin={super_admin}")
    return found


def test_every_route_answers_each_role_as_its_matrix_file_says(world, harmless):
    started = time.monotonic()
    seen = observe(world, sec03._routes())
    elapsed = time.monotonic() - started
    assert set(seen) == set(_registered()), "every registered route method is called"
    assert differences(role_matrix.load(), seen) == []
    print(f"RBAC-01 walk: {len(seen)} route methods x {len(ACTORS)} callers in {elapsed:.1f} s")


# A module whose file restricts roles, and the check it calls. Letting every signed-in caller through there must fail.
CHANGED_MODULE = "services.routes.collections.routes"


def test_a_role_set_changed_on_purpose_fails(world, harmless, monkeypatch):
    module = importlib.import_module(CHANGED_MODULE)
    monkeypatch.setattr(module, "require_workspace_user", lambda request, roles=None: main.require_workspace_user(request))
    routes = [(route, method) for route, method in sec03._routes() if route.endpoint.__module__ == CHANGED_MODULE]
    found = differences(role_matrix.load(), observe(world, routes))
    assert len(found) == len(routes), found
