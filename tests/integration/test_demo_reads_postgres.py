"""DATA-08 against the real schema and routes. Eleven documents are read by the real reader with a scripted model,
then loaded into co1, twice, with a reset between: the same values and regions, "fully verified" both times, no
model call and no job. Then what a load refuses, and that a failed or raced load leaves nothing half done.

The scripted readings stay in the test's own folder. They are not the bundle in ``ai/synthetic/demo_reads``."""
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from database.schema_compatibility import apply_migrations
from services.admin import demo_reads, world_seed
from services.admin.demo_company import SeedError, _remote_destination
from tests.integration.demo_reads_script import BILL, RECEIPT, SECOND_BILL, install

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "FixtureWorld!2026"  # synthetic, this test only
# Every document of the bundle but the last, which stays without a reading. That is more than the three the plan asks for.
ITEMS = [f"co1-demo-{number:02d}" for number in range(1, 12)]


@pytest.fixture(scope="module")
def loaded(tmp_path_factory):
    """(connect, bundle folder, world): a database holding co1, and a bundle with eleven scripted readings."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("Demo read tests require a disposable loopback PostgreSQL database")
    folder, name = tmp_path_factory.mktemp("demo-reads"), "test_reads_" + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    with pytest.MonkeyPatch.context() as patch:
        for key, value in {"DATABASE_URL": target, "APP_ENV": "development", "S3_BUCKET": "", "DB_POOL_SIZE": "0",
                           "AUTH_SECRET": "synthetic-auth-secret-for-demo-read-tests",
                           "DOCUMENT_STORAGE_PATH": str(folder / "objects")}.items():
            patch.setenv(key, value)
        try:
            with psycopg.connect(target, row_factory=dict_row) as db:
                apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
            from database.connection import connect

            demo_reads.write_sources(folder / "bundle")
            with pytest.MonkeyPatch.context() as reader:
                model = install(reader)
                demo_reads.save_reads(folder / "bundle", only=ITEMS, reader=demo_reads.SCRIPTED)
                assert model.requests == len(ITEMS)
            world = world_seed.build("demo", codes=["co1"])
            assert world_seed.apply(*world, None, folder / "out", local=True, password=PASSWORD) == 0
            yield connect, folder / "bundle", world
        finally:
            with psycopg.connect(url, autocommit=True) as admin:
                admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def guarded(loaded, monkeypatch):
    """The same, with the reader forbidden. co1 may already hold the demo reads of an earlier test."""
    from database.connection import connect as _connect  # noqa: F401  (imported before the guards below)
    from services.extraction.ai import text_llm
    from services.extraction.workflow import execution

    def never(*args, **kwargs):
        raise AssertionError("a load runs no reader")
    monkeypatch.setattr(execution, "execute_document_extraction", never)
    monkeypatch.setattr(text_llm, "complete_json", never)
    return loaded


@pytest.fixture
def company(guarded):
    """The same, with co1 at its start. A reset takes over a minute, so the tests that load nothing come first."""
    connect, _bundle, _world = loaded = guarded
    with connect() as db:
        if db.execute("SELECT 1 FROM raw_extractions WHERE raw_json ? 'replay' LIMIT 1").fetchone():
            reset(loaded)
    return loaded


def reset(loaded):
    _connect, bundle, world = loaded
    assert world_seed.apply(*world, None, bundle.parent / "out", local=True, reset=True, password=PASSWORD) == 0


def load(loaded):
    connect, bundle, _world = loaded
    return demo_reads.load_reads(connect, bundle, allow_scripted=True)


def tenant_id(db, world):
    return world_seed.find_company(db, world[2][0])["id"]


def counts(connect, world) -> dict:
    with connect() as db:
        tenant = tenant_id(db, world)
        one = lambda table: db.execute(
            sql.SQL("SELECT count(*) AS n FROM {} WHERE tenant_id=%s").format(sql.Identifier(table)),
            (tenant,)).fetchone()["n"]
        return {table: one(table) for table in ("documents", "pending_jobs", "journal_headers", "standardised_records",
                                                "agent_jobs", "agent_actions", "agent_lane_state", "review_submissions")}


def files(bundle) -> set:
    return {path for path in (bundle.parent / "objects").rglob("*") if path.is_file()}


def seen(connect, world, documents) -> dict:
    """What a person and the controls facts see of each document, without its ids and times."""
    from fastapi.testclient import TestClient

    import main
    from services.admin.demo_company import Api
    from services.agents import levels
    from services.agents.facts import controls

    found = {}
    with connect() as db:
        tenant = tenant_id(db, world)
        admin = db.execute("SELECT * FROM users WHERE tenant_id=%s AND role='local_admin' AND status='active' "
                           "ORDER BY email LIMIT 1", (tenant,)).fetchone()
        facts = {item: controls.explain(db, tenant, document) for item, document in documents.items()}
        assert all(levels.document_is_replay(db, tenant, document) for document in documents.values())
    tokens, _sessions = world_seed.issue_tokens({"admin": admin})
    with TestClient(main.app, base_url="http://127.0.0.1") as client:
        api = Api(client, tokens)
        for item, document in documents.items():
            body = api.call("local_admin", "GET", f"/api/documents/{document}/extraction").json()
            file = api.call("local_admin", "GET", f"/api/documents/{document}/file").content
            fields = {row["key"]: {key: row[key] for key in ("value", "reviewSignal", "evidence", "modelName",
                                                              "modelVersion")} for row in body["fields"]}
            assert body["raw"]["evidence"] == "replay" and body["raw"]["replay"]["reader"] == demo_reads.SCRIPTED
            found[item] = {"fields": fields, "file": hashlib.sha256(file).hexdigest(),
                           "facts": {name: facts[item][name]["codes"] for name in ("fields_verified", "no_flags")}}
    return found


def test_a_load_that_fails_part_way_leaves_no_document_and_no_file(company, monkeypatch):
    from services.agents.facts import controls

    connect, bundle, world = company
    before, stored = counts(connect, world), files(bundle)
    real, calls = demo_reads.insert_read, []

    def third_fails(*args, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise OSError("the disk is full")
        return real(*args, **kwargs)
    monkeypatch.setattr(demo_reads, "insert_read", third_fails)
    with pytest.raises(OSError, match="disk is full"):
        load(company)
    assert counts(connect, world) == before and files(bundle) == stored

    # A document that would not show as fully verified stops the load as well.
    monkeypatch.setattr(demo_reads, "insert_read", real)
    monkeypatch.setattr(controls, "fields_verified_result", lambda *args, **kwargs: {
        "passed": False, "codes": ["validation_failed"], "details": {}})
    with pytest.raises(SeedError, match="validation_failed"):
        load(company)
    assert counts(connect, world) == before and files(bundle) == stored


def test_a_company_that_is_missing_or_closed_for_july_is_refused(company, monkeypatch):
    connect, _bundle, world = company
    before = counts(connect, world)
    with connect() as db:
        db.execute("UPDATE accounting_periods SET status='closed' WHERE tenant_id=%s AND period_code='2026-07'",
                   (tenant_id(db, world),))
    try:
        with pytest.raises(SeedError, match="2026-07 is not an open period"):
            load(company)
    finally:
        with connect() as db:
            db.execute("UPDATE accounting_periods SET status='open' WHERE tenant_id=%s AND period_code='2026-07'",
                       (tenant_id(db, world),))
    monkeypatch.setattr(world_seed, "find_company", lambda db, books: None)
    with pytest.raises(SeedError, match="Load it first"):
        load(company)
    monkeypatch.undo()
    assert counts(connect, world) == before


def test_two_loads_at_once_store_the_documents_once(company):
    connect, bundle, world = company
    before = counts(connect, world)["documents"]

    def attempt(_number):
        try:
            return demo_reads.load_reads(connect, bundle, local=False, allow_scripted=True)["documents"]
        except SeedError as error:
            return str(error)
    # local=False: outbound_guard patches the process, so two threads must not nest the blocking form.
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert sorted(type(result).__name__ for result in results) == ["dict", "str"], results
    assert counts(connect, world)["documents"] == before + len(ITEMS)


def test_the_same_documents_are_fully_verified_with_the_same_regions_after_a_reset(company):
    connect, bundle, world = company
    before = counts(connect, world)
    first = load(company)
    assert list(first["documents"]) == ITEMS and first["requests"] == first["connections"] == 0
    assert len(first["without_reading"]) == 1
    shown = seen(connect, world, first["documents"])
    # The documents, and nothing else: no job, no record, no journal, no approval, no agent row.
    assert counts(connect, world) == {**before, "documents": before["documents"] + len(ITEMS)}

    items = {item.item: item for item in demo_reads.read_bundle(bundle).items}
    for name, document in shown.items():
        printed, fields = items[name].printed, document["fields"]
        assert document["facts"] == {"fields_verified": [], "no_flags": []}
        assert document["file"] == items[name].sha256
        assert (fields["supplier"]["value"], fields["date"]["value"], fields["total"]["value"]) == (
            printed["supplier"], printed["date"], printed["total"])
        for key in ("supplier", "date", "total"):
            assert fields[key]["reviewSignal"] == "verified" and fields[key]["modelName"] == "scripted-test-model"
            assert all(row["page"] == 1 and row["bbox"] for row in fields[key]["evidence"])
    assert [shown[name]["fields"]["tax"]["value"] for name in (BILL, SECOND_BILL)] == ["20.48", "253.27"]
    assert shown[RECEIPT]["fields"]["supplier"]["evidence"][0]["bbox"]

    reset(company)
    assert counts(connect, world) == before
    second = load(company)
    assert set(second["documents"].values()).isdisjoint(first["documents"].values())
    assert seen(connect, world, second["documents"]) == shown


def test_a_second_load_is_refused_and_another_company_sees_nothing(guarded):
    from fastapi.testclient import TestClient

    import main
    from security.authentication import create_access_token

    connect, _bundle, world = guarded
    with connect() as db:
        held = db.execute("""SELECT document_id FROM raw_extractions
            WHERE raw_json->'replay'->>'item'=%s AND is_current""", (BILL,)).fetchone()
    document = held["document_id"] if held else load(guarded)["documents"][BILL]
    after = counts(connect, world)
    with pytest.raises(SeedError, match="already holds.*--reset"):
        load(guarded)
    assert counts(connect, world) == after

    with connect() as db:
        code = uuid4().hex[:8]
        other = db.execute("INSERT INTO tenants(registration_number,name,admin_email) VALUES (%s,%s,%s) RETURNING id",
                           (f"OTHER-{code}", f"Other {code}", f"{code}@other.test")).fetchone()["id"]
        user = db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
            VALUES (%s,'Other admin',%s,'local_admin','active') RETURNING *""", (other, f"{code}@other.test")).fetchone()
        session, _refresh, _expires = main.issue_session(db, user)
    cookie = {"Cookie": f"{main.ACCESS}={create_access_token(str(user['id']), session)}"}
    with TestClient(main.app, base_url="http://127.0.0.1") as client:
        for path in ("extraction", "file"):
            assert client.get(f"/api/documents/{document}/{path}", headers=cookie).status_code == 404
