"""AG-09: the controls facts agree with the screens on the existing demo cases (docs/specs/AG-09.md).

A disposable loopback PostgreSQL gets the fictional KNT books, the AI demo cases (services/insights/demo_cases.py:
a changed bank account, a near-duplicate, a supplier not on the list) and the senior-review demo cases
(services/anomalies/demo_cases.py). Then, for every document of the company, ``controls.explain`` is compared with
what a local admin sees on the Fraud Shield panel, the review lanes and the senior-review list.
"""
import os
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

import main
from database.schema_compatibility import apply_migrations
from services.admin.demo_company import HEADERS, _remote_destination, issue_tokens
from services.admin.knt_reset import reset
from services.admin.knt_seed import locked_database
from services.agents.facts import controls
from services.agents.facts.policy import FactContext
from services.anomalies import demo_cases as senior_cases
from services.insights import demo_cases as ai_cases

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
READER = "lite-structure/0.1"  # what the lite reader records on a field it found by rules (model_version)


@pytest.fixture(scope="module")
def books(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("These tests require a disposable loopback PostgreSQL database")
    tmp = tmp_path_factory.mktemp("controls-facts")
    name = "test_controls_facts_" + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {"DATABASE_URL": target, "APP_ENV": "development", "S3_BUCKET": "", "DB_POOL_SIZE": "0",
                       "AUTH_SECRET": "synthetic-auth-secret-for-controls-facts-tests", "AI_ASSIST": "on",
                       "DOCUMENT_STORAGE_PATH": str(tmp / "objects"), "AI_EXTRACTION": "off"}.items():
        patch.setenv(key, value)
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with locked_database() as connect:
            reset(connect, tmp / "pack", "FixtureDemo!2026")
        state = {"connect": connect, "ai": ai_cases.seed(connect, apply=True, out=lambda _line: None)}
        with connect() as db:
            tenant, users = ai_cases.company_and_users(db)
        senior_cases.seed(connect, tenant, users, apply=True, out=lambda _line: None)
        with connect() as db:
            state["tenant"] = tenant["id"]
            state["documents"] = db.execute("""SELECT id, status, content_revision FROM documents
                WHERE tenant_id=%s AND excluded_at IS NULL ORDER BY uploaded_at, id""", (tenant["id"],)).fetchall()
        tokens, _ = issue_tokens(users)
        state["admin"] = tokens["local_admin"]
        yield state
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def _client():
    from fastapi.testclient import TestClient
    return TestClient(main.app, base_url="http://127.0.0.1")


def _get(client, token, path):
    response = client.get(path, headers={**HEADERS, "Cookie": f"{main.ACCESS}={token}"})
    assert response.status_code == 200, response.text[:400]
    return response.json()


@pytest.fixture(scope="module")
def explained(books):
    snapshot = {"settings": {"confirmedModels": [READER]}}
    with books["connect"]() as db:
        found = {str(doc["id"]): controls.explain(db, books["tenant"], doc["id"], snapshot=snapshot)
                 for doc in books["documents"]}
    return {"facts": found, "snapshot": snapshot}


def _no_flag_codes(facts, prefix):
    return sorted(code for code in facts["no_flags"]["codes"] if code.startswith(prefix))


def test_the_demo_company_has_documents_in_every_state_the_facts_read(books, explained):
    assert len(books["documents"]) >= 10
    passing = {name: sum(item[name]["passed"] for item in explained["facts"].values()) for name in controls.NAMES}
    failing = {name: len(explained["facts"]) - count for name, count in passing.items()}
    assert failing["fields_verified"] and failing["no_flags"] and failing["model_unchanged"], failing
    assert passing["no_flags"] and passing["not_sampled"], passing


def test_no_flags_names_exactly_the_flags_the_fraud_shield_panel_shows(books, explained):
    with closing(_client()) as client:
        for document_id, facts in explained["facts"].items():
            panel = _get(client, books["admin"], f"/api/insights/fraud?documentId={document_id}")
            assert _no_flag_codes(facts, "FS-") == sorted(flag["code"] for flag in panel["flags"]), document_id
            assert facts["no_flags"]["details"].get("acknowledged", []) == panel["acknowledgedCodes"]


def test_the_seeded_fraud_cases_fail_no_flags_and_the_usual_bill_does_not_raise_one(books, explained):
    ids, facts = books["ai"], explained["facts"]
    assert "FS-BANK-CHANGE" in facts[ids["sel-nov"]]["no_flags"]["codes"]
    assert "FS-NEAR-DUP" in facts[ids["hs-2"]]["no_flags"]["codes"]
    assert "FS-BANK-CHANGE" not in facts[ids["sel-oct"]]["no_flags"]["codes"]
    assert facts[ids["sel-nov"]]["no_flags"]["passed"] is False and facts[ids["hs-2"]]["no_flags"]["passed"] is False


def test_fields_verified_and_not_sampled_agree_with_the_review_lanes(books, explained):
    with closing(_client()) as client:
        lanes = _get(client, books["admin"], "/api/review/lanes?stage=submit")["lanes"]
    items = [item for lane in lanes.values() for item in lane]
    assert items, "the demo cases leave documents waiting to be submitted"
    for item in items:
        facts = explained["facts"][item["id"]]
        shown = [reason["code"] for reason in item["reasons"]]
        assert ([code for code in facts["fields_verified"]["codes"] if code in controls.FIELD_REASONS]
                == [code for code in shown if code in controls.FIELD_REASONS]), item["id"]
        assert ("duplicate_candidate" in facts["no_flags"]["codes"]) == ("duplicate_candidate" in shown), item["id"]
        if not item["reasons"]:  # the lanes pick a spot check among ready documents only
            assert item["spotCheck"] is (not facts["not_sampled"]["passed"]), item["id"]
        unedited = item["status"].lower() == "extracted" and "document_edited" not in facts["fields_verified"]["codes"]
        expected = unedited and not any(code in controls.FIELD_REASONS for code in shown)
        assert facts["fields_verified"]["passed"] is expected, item["id"]


def test_documents_past_review_never_have_their_fields_verified(books, explained):
    for doc in books["documents"]:
        if doc["status"] != "extracted":
            assert not explained["facts"][str(doc["id"])]["fields_verified"]["passed"], doc["status"]


def test_no_flags_carries_every_senior_review_finding_on_a_document_posting(books, explained):
    with books["connect"]() as db:
        months = sorted({f"{row['journal_date']:%Y-%m}" for row in db.execute("""SELECT journal_date FROM journal_headers
            WHERE tenant_id=%s AND source_type='document' AND status='posted'""", (books["tenant"],)).fetchall()})
    shown: dict[str, list[str]] = {}
    with closing(_client()) as client:
        for month in months:
            for finding in _get(client, books["admin"], f"/api/review/anomalies?period={month}")["findings"]:
                href = (finding.get("record") or {}).get("href") or ""
                if href.startswith("documents/"):
                    shown.setdefault(href.split("/", 1)[1], []).append(finding["check"])
    for document_id, facts in explained["facts"].items():
        assert _no_flag_codes(facts, "SR-") == sorted(shown.get(document_id, [])), document_id


def test_model_unchanged_fails_on_seeded_fields_that_record_no_reader(books, explained):
    """The demo seeds insert fields with neither a model name nor a reader version, so nothing says what read them."""
    for document_id, facts in explained["facts"].items():
        assert not facts["model_unchanged"]["passed"], document_id
        assert set(facts["model_unchanged"]["codes"]) <= {"model_not_recorded", "no_fields"}, document_id


def _read_document(db, tenant, readers):
    """A new scanned document whose current fields record what read them, one field per reader (rolled back)."""
    owner = db.execute("SELECT id FROM users WHERE tenant_id=%s ORDER BY created_at LIMIT 1", (tenant,)).fetchone()["id"]
    document_id = str(uuid4())
    db.execute("""INSERT INTO documents(id,tenant_id,owner_id,original_filename,kind,category,storage_path,mime_type,
            file_size_bytes,file_hash_sha256,status,page_count)
        VALUES (%s,%s,%s,'ag09-reader.jpg','invoice','accounts_payable','ag09/reader.jpg','image/jpeg',1,%s,
            'extracted',1)""", (document_id, tenant, owner, uuid4().hex * 2))
    extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
        VALUES (%s,1,true,'parser_only','{}'::jsonb) RETURNING id""", (document_id,)).fetchone()["id"]
    for index, (model_name, model_version) in enumerate(readers):
        db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,extraction_state,
                raw_value,normalized_value,current_value,model_name,model_version)
            VALUES (%s,%s,%s,%s,'resolved','x','x','x',%s,%s)""",
                   (extraction, document_id, f"field_{index}", f"Field {index}", model_name, model_version))
    return document_id


def test_model_unchanged_follows_the_confirmed_models_once_a_reader_is_recorded(books):
    tenant = books["tenant"]
    with books["connect"]() as db:
        by_rules = _read_document(db, tenant, [(None, READER), (None, READER)])
        confirmed = controls.explain(db, tenant, by_rules,
                                     snapshot={"settings": {"confirmedModels": [READER]}})["model_unchanged"]
        changed = controls.explain(db, tenant, by_rules,
                                   snapshot={"settings": {"confirmedModels": ["another-reader/1.0"]}})["model_unchanged"]
        unnamed = controls.explain(db, tenant, by_rules)["model_unchanged"]
        one_model = _read_document(db, tenant, [(None, READER), ("vision-model-x", "ollama/" + READER)])
        mixed = controls.explain(db, tenant, one_model,
                                 snapshot={"settings": {"confirmedModels": [READER]}})["model_unchanged"]
        both = controls.explain(db, tenant, one_model,
                                snapshot={"settings": {"confirmedModels": [READER, "vision-model-x"]}})["model_unchanged"]
        db.rollback()
    assert confirmed == {"passed": True, "codes": [], "details": {"models": [READER], "confirmed": [READER]}}
    assert changed["codes"] == ["model_not_confirmed"] and not changed["passed"]
    assert unnamed["codes"] == ["policy_names_no_models"] and not unnamed["passed"]
    assert mixed["codes"] == ["model_not_confirmed"] and mixed["details"]["models"] == [READER, "vision-model-x"]
    assert both["passed"] is True


def test_the_facts_as_ag05_calls_them_match_explain_and_stay_in_the_company(books, explained):
    with books["connect"]() as db:
        other = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
            VALUES ('Other Controls Sdn Bhd','OTHER-AG09','owner@other-ag09.example.test') RETURNING id""").fetchone()["id"]
        for doc in books["documents"][:8]:
            document_id = str(doc["id"])
            ctx = FactContext(db=db, tenant_id=books["tenant"], snapshot=explained["snapshot"],
                              inputs={"documentId": document_id})
            assert {name: function(ctx) for name, function in controls.FACTS.items()} == {
                name: explained["facts"][document_id][name]["passed"] for name in controls.NAMES}, document_id
            elsewhere = FactContext(db=db, tenant_id=other, snapshot=explained["snapshot"],
                                    inputs={"documentId": document_id})
            assert not any(function(elsewhere) for function in controls.FACTS.values())
            assert controls.explain(db, other, document_id)["no_flags"]["codes"] == ["document_not_found"]
        db.rollback()


def test_reading_the_facts_writes_nothing(books, explained):
    tables = ("audit_logs", "documents", "field_predictions", "exceptions", "validation_results", "journal_headers")
    with books["connect"]() as db:
        before = {t: db.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in tables}
        for doc in books["documents"][:5]:
            controls.explain(db, books["tenant"], doc["id"], snapshot=explained["snapshot"])
        after = {t: db.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in tables}
    assert after == before
