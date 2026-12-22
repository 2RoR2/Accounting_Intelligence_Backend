"""AG-10: the Bills agent in shadow mode on the demo company (docs/specs/AG-10.md).

A disposable loopback PostgreSQL gets the fictional KNT books with the AI and senior-review demo cases, as AG-09's
test does. With ``AGENTS`` on, the AG-08 dispatcher schedules the hourly Bills scan, the scan queues one job per
ready bill, and each job stores one shadow proposal. The tests check:

- exactly one proposal per ready bill and content revision, and none for a bill a person edited;
- the run changed no table but the agent tables (no submit, approval, record, journal or document edit);
- no model is called, and the agent's runs say so, including for suppliers with posted bills;
- the journal hash is the one posting the same bill would check;
- a person cannot approve a shadow proposal, and another company sees and queues nothing;
- with the company stopped, or ``AGENTS`` off, nothing is queued.
"""
from __future__ import annotations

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
from services.agents import dispatcher, policy, principals, runner
from services.agents.jobs import bills_scan
from services.agents.playbooks import bills
from services.anomalies import demo_cases as senior_cases
from services.extraction.ai import text_llm
from services.insights import demo_cases as ai_cases

pytestmark = pytest.mark.runtime_defaults
# The runner refuses the unregistered action today; AG-11's shadow guard (runner.py) refuses any shadow row first.
REFUSED = {"AGENT_ACTION_UNKNOWN", "AGENT_ACTION_SHADOW"}
ROOT = Path(__file__).resolve().parents[2]
HANDLERS = {key: handler for key, handler in dispatcher.discover().items() if key in (bills_scan.JOB_TYPE,
                                                                                         bills.JOB_TYPE)}
READY = """SELECT d.id::text AS id, d.content_revision FROM documents d
    WHERE d.tenant_id=%s AND d.excluded_at IS NULL AND d.category='accounts_payable' AND d.kind IN ('invoice','bill')
      AND d.status IN ('extracted','exception')
      AND NOT EXISTS (SELECT 1 FROM field_predictions p
          JOIN raw_extractions e ON e.id=p.extraction_id AND e.is_current WHERE p.document_id=d.id
          AND (p.corrected_by IS NOT NULL OR p.corrected_at IS NOT NULL
               OR EXISTS (SELECT 1 FROM field_corrections c WHERE c.field_prediction_id=p.id)))"""


@pytest.fixture(scope="module")
def books(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("These tests require a disposable loopback PostgreSQL database")
    tmp = tmp_path_factory.mktemp("bills-shadow")
    name = "test_bills_shadow_" + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {"DATABASE_URL": target, "APP_ENV": "development", "S3_BUCKET": "", "DB_POOL_SIZE": "0",
                       "AUTH_SECRET": "synthetic-auth-secret-for-bills-shadow-tests", "AI_ASSIST": "on",
                       "DOCUMENT_STORAGE_PATH": str(tmp / "objects"), "AI_EXTRACTION": "off",
                       "AGENTS": "on"}.items():
        patch.setenv(key, value)
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with locked_database() as connect:
            reset(connect, tmp / "pack", "FixtureDemo!2026")
        ai_cases.seed(connect, apply=True, out=lambda _line: None)
        with connect() as db:
            tenant, users = ai_cases.company_and_users(db)
        senior_cases.seed(connect, tenant, users, apply=True, out=lambda _line: None)
        with connect() as db:
            principals.ensure_agent_users(db, tenant["id"])
            admin_user = dict(db.execute("""SELECT * FROM users WHERE tenant_id=%s AND role='local_admin'
                AND status='active' ORDER BY created_at LIMIT 1""", (tenant["id"],)).fetchone())
        tokens, _ = issue_tokens(users)
        yield {"connect": connect, "tenant": tenant["id"], "admin": tokens["local_admin"], "admin_user": admin_user}
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def _fingerprint(db) -> dict[str, str]:
    """A digest of every table but the agent tables, so any change to the books shows."""
    tables = [row["table_name"] for row in db.execute("""SELECT table_name FROM information_schema.tables
        WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name NOT LIKE 'agent\\_%%'
        ORDER BY table_name""").fetchall()]
    return {table: db.execute(sql.SQL("SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) AS h "
                                      "FROM {} t").format(sql.Identifier(table))).fetchone()["h"]
            for table in tables}


def _drain(connect) -> list[dict]:
    done = []
    while (job := dispatcher.run_one(HANDLERS)) is not None:
        done.append(job)
        assert len(done) < 500, "the queue does not drain"
    return done


def _proposals(db, tenant) -> list[dict]:
    return [dict(row) for row in db.execute("""SELECT * FROM agent_actions WHERE tenant_id=%s AND action=%s
        ORDER BY created_at, id""", (tenant, bills.ACTION)).fetchall()]


class _Counter:
    def __init__(self, monkeypatch):
        self.calls = []
        for owner, name in ((text_llm, "complete_json"), (text_llm, "chat"),
                            (text_llm.TextModelProvider, "complete_json")):
            monkeypatch.setattr(owner, name, self._refuse(f"{owner.__name__}.{name}"))

    def _refuse(self, label):
        def called(*args, **kwargs):
            self.calls.append(label)
            raise AssertionError(f"the Bills agent called a model: {label}")
        return called


@pytest.fixture(scope="module")
def scanned(books):
    """One hourly tick's worth of work: the dispatcher schedules the scan, runs it, and runs every queued job."""
    patch = pytest.MonkeyPatch()
    counter = _Counter(patch)
    try:
        connect, tenant = books["connect"], books["tenant"]
        with connect() as db:
            before = _fingerprint(db)
            ready = {row["id"]: row["content_revision"] for row in db.execute(READY, (tenant,)).fetchall()}
            scheduled = dispatcher.schedule_due(db, HANDLERS)
        jobs = _drain(connect)
        with connect() as db:
            after = _fingerprint(db)
            proposals = _proposals(db, tenant)
            runs = [dict(row) for row in db.execute("SELECT * FROM agent_runs WHERE tenant_id=%s AND agent_key=%s",
                                                    (tenant, bills.AGENT)).fetchall()]
        yield {"before": before, "after": after, "ready": ready, "scheduled": scheduled, "jobs": jobs,
               "proposals": proposals, "runs": runs, "model_calls": list(counter.calls)}
    finally:
        patch.undo()


# ------------------------------------------------------------------------------------------------ one per revision

def test_one_proposal_for_each_ready_bill_and_revision(books, scanned):
    assert scanned["scheduled"] >= 1
    assert len(scanned["ready"]) >= 5, scanned["ready"]  # the demo company has ready bills to propose on
    assert [job["job_type"] for job in scanned["jobs"]].count(bills_scan.JOB_TYPE) == 1
    shadow_jobs = [job for job in scanned["jobs"] if job["job_type"] == bills.JOB_TYPE]
    assert all(job["outcome"] == "succeeded" for job in shadow_jobs), shadow_jobs
    found = {(row["subject_id"], row["proposal"]["contentRevision"]) for row in scanned["proposals"]}
    assert len(found) == len(scanned["proposals"])  # never two for the same document and revision
    assert found == {(document, revision) for document, revision in scanned["ready"].items()}


def test_each_proposal_holds_the_chain_the_facts_and_the_journal(scanned):
    for row in scanned["proposals"]:
        proposal = row["proposal"]
        assert (row["mode"], row["effect_class"], row["subject_type"]) == ("shadow", "draft", "document")
        assert row["arguments"] == {"documentId": row["subject_id"], "contentRevision": proposal["contentRevision"]}
        assert set(proposal["facts"]) == set(bills.COMMON_FACTS)  # JSONB keeps its own key order
        assert all(set(fact) == {"passed", "codes"} for fact in proposal["facts"].values())
        assert [step["step"] for step in proposal["steps"]] == ["submit", "approve", "post"]
        assert [step["action"] for step in proposal["steps"]] == [name for _step, name in bills.STEPS]
        assert row["tier"] == bills.chain_tier(proposal["steps"])
        # bill.prepare (AG-28) and bill.known_supplier (AG-16) are registered but off: every step stays with a person.
        assert all(step["tier"] == "tier3" and step["lane"] is None for step in proposal["steps"])
        assert proposal["steps"][0]["reasons"][:2] == ["lane:bill.prepare", "failed:lane_on:off"]
        assert proposal["steps"][1]["reasons"] == [policy.NO_LANE]  # the approval has no lane of its own
        assert proposal["steps"][2]["reasons"][:2] == ["lane:bill.known_supplier", "failed:lane_on:off"]
        assert not {"acted", "notActed", "notPosted"} & set(row["evidence"])
        assert not proposal["facts"]["lane_on"]["passed"] and not proposal["facts"]["under_limit"]["passed"]
        if "error" in proposal["journal"]:
            assert row["plan_hash"] is None
        else:
            assert row["plan_hash"] == proposal["planHash"] == proposal["journal"]["planHash"]
            lines = proposal["journal"]["lines"]
            assert sum(float(line["debit"]) for line in lines) == sum(float(line["credit"]) for line in lines) > 0
            # With no suggestion and no account the bill posts to today, posting picks its default expense account.
            account = proposal["account"]
            assert account is None or account["accountId"] in {line["accountId"] for line in lines}
    assert any("error" not in row["proposal"]["journal"] for row in scanned["proposals"])


def test_the_supplier_fact_matches_the_review_lanes(books, scanned):
    # The review lanes flag "supplier_not_known" (EX-008) for the same documents the fact fails.
    from services.review import readiness
    with books["connect"]() as db:
        for row in scanned["proposals"]:
            document = db.execute("SELECT * FROM documents WHERE id=%s", (row["subject_id"],)).fetchone()
            reasons, _fields, _policy = readiness.assess_documents(db, books["tenant"], [document])
            lane_says = any(item["code"] == "supplier_not_known" for item in reasons[row["subject_id"]])
            fact = row["proposal"]["facts"]["supplier_known"]
            assert fact["passed"] is not lane_says, (row["subject_id"], fact, reasons[row["subject_id"]])


# ------------------------------------------------------------------------------------------------ changes nothing

def test_the_shadow_run_changed_nothing_but_the_agent_tables(scanned):
    changed = sorted(table for table, digest in scanned["after"].items() if scanned["before"].get(table) != digest)
    assert changed == []
    assert set(scanned["after"]) == set(scanned["before"])


def test_no_model_is_called_including_for_suppliers_with_history(scanned):
    assert scanned["model_calls"] == []
    with_history = [row for row in scanned["proposals"] if row["proposal"]["supplier"]["postedBills"] > 0]
    assert with_history, "the demo company has a supplier with posted bills"
    assert all(row["evidence"]["modelCalls"] == 0 for row in scanned["proposals"])
    assert len(scanned["runs"]) == len(scanned["proposals"])
    assert {row["run_id"] for row in scanned["proposals"]} == {run["id"] for run in scanned["runs"]}
    for run in scanned["runs"]:
        assert (run["mode"], run["status"], run["model"], run["provider"]) == ("shadow", "succeeded", None, None)
        assert run["input_tokens"] == run["output_tokens"] == 0 and run["finished_at"] is not None


def test_the_journal_hash_is_the_one_posting_the_bill_would_check(books, scanned):
    """Save each bill to records and prepare its post exactly as the routes do, then roll it all back."""
    from services.routes.documents import routes as document_routes
    from services.routes.erp import documents as erp
    admin, tenant = books["admin_user"], books["tenant"]
    compared = 0
    for row in scanned["proposals"]:
        proposal = row["proposal"]
        if "error" in proposal["journal"] or "validation_failed" in proposal["facts"]["fields_verified"]["codes"]:
            continue  # saving to records refuses a bill whose validation failed; the fact already says so
        with closing(psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)) as db:
            revision = proposal["contentRevision"]
            db.execute("SELECT set_config('app.user_id',%s,true)", (str(admin["id"]),))
            db.execute("UPDATE documents SET status='validated' WHERE id=%s", (row["subject_id"],))
            submission = db.execute("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,
                content_revision) VALUES (%s,%s,%s,'submitted',%s) RETURNING id""",
                                    (row["subject_id"], tenant, admin["id"], revision)).fetchone()["id"]
            db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,
                approved_content_revision) VALUES (%s,%s,%s,%s,'approved',%s)""",
                       (submission, row["subject_id"], tenant, admin["id"], revision))
            saved = document_routes._standardise_document(db, admin, row["subject_id"])
            record = erp._load_scanned_record(db, tenant, saved["id"])
            account = proposal["account"]["accountId"] if proposal["account"] else None
            on, plan = erp._prepare_scanned_post(db, tenant, record, erp.ScannedPostInput(accountId=account))
            lines = [(line.account_id, line.debit, line.credit) for line in plan.lines]
            assert erp._scanned_plan_hash(on, lines) == row["plan_hash"], row["subject_id"]
            assert on.isoformat() == proposal["journal"]["journalDate"]
            db.rollback()
        compared += 1
    assert compared >= 3
    with books["connect"]() as db:
        assert _fingerprint(db) == scanned["after"]  # the comparison rolled back


# ------------------------------------------------------------------------------------------------ cannot be run

def test_a_person_cannot_approve_a_shadow_proposal(books, scanned):
    from fastapi.testclient import TestClient
    row = scanned["proposals"][0]
    with closing(TestClient(main.app, base_url="http://127.0.0.1")) as client:
        response = client.post(f"/api/agents/actions/{row['id']}/approve", json={"reason": "looks right"},
                               headers={**HEADERS, "Cookie": f"{main.ACCESS}={books['admin']}"})
    assert response.status_code == 409, response.text[:400]
    assert any(code in response.text for code in REFUSED), response.text[:400]
    assert response.headers.get("X-Request-ID")
    with books["connect"]() as db:
        with pytest.raises(runner.RunnerRefusal) as caught:
            runner.decide(db, books["admin_user"], row["id"], "approved", "looks right")
        assert caught.value.code in REFUSED
    with books["connect"]() as db:
        events = db.execute("SELECT count(*) AS n FROM agent_action_events WHERE tenant_id=%s AND action_id=%s",
                            (books["tenant"], row["id"])).fetchone()["n"]
        assert events == 0  # no approval was recorded, so nothing can run it later


# ------------------------------------------------------------------------------------------------ runs again

def test_a_second_scan_and_a_second_run_store_nothing(books, scanned):
    connect, tenant = books["connect"], books["tenant"]
    with connect() as db:
        assert bills.queue_ready(db, tenant) == 0
        row = scanned["proposals"][0]
        with db.transaction():
            outcome = bills.propose(db, tenant, row["subject_id"], row["proposal"]["contentRevision"])
        assert outcome == {"status": bills.ALREADY_PROPOSED}
        assert len(_proposals(db, tenant)) == len(scanned["proposals"])


def test_another_company_queues_and_sees_nothing(books, scanned):
    connect = books["connect"]
    with connect() as db:
        other = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,status)
            VALUES ('Other Shadow Trading','OTHER-SHADOW','other-shadow@example.test','active') RETURNING id""",
                           ).fetchone()["id"]
        principals.ensure_agent_users(db, other)
    with connect() as db:
        assert bills.queue_ready(db, other) == 0
        with db.transaction():
            outcome = bills.propose(db, other, scanned["proposals"][0]["subject_id"], 1)
        assert outcome == {"status": bills.NOT_READY}
        assert _proposals(db, other) == []


def test_a_stopped_company_and_agents_off_queue_nothing(books, scanned, monkeypatch):
    connect, tenant = books["connect"], books["tenant"]
    document, revision = next(iter(scanned["ready"].items()))
    with connect() as db:
        db.execute("UPDATE documents SET content_revision=content_revision+1 WHERE id=%s", (document,))
    try:
        for lane in (policy.COMPANY_STOP, policy.AGENT_PAUSE_PREFIX + bills.AGENT):
            with connect() as db:
                db.execute("""INSERT INTO agent_lane_state(tenant_id,lane,paused,paused_reason,paused_at)
                    VALUES (%s,%s,true,'test',now())""", (tenant, lane))
            with connect() as db:
                assert bills.queue_ready(db, tenant) == 0
                with db.transaction():
                    assert bills.propose(db, tenant, document, revision + 1) == {"status": bills.STOPPED}
                db.execute("DELETE FROM agent_lane_state WHERE tenant_id=%s AND lane=%s", (tenant, lane))
        monkeypatch.setenv("AGENTS", "off")
        assert bills_scan.run({"tenant_id": tenant}) == {"queued": 0, "skipped": bills.AGENTS_OFF}
        with connect() as db:
            assert bills.queue_ready(db, tenant) == 0
            assert dispatcher.tick() is None
    finally:
        with connect() as db:
            db.execute("UPDATE documents SET content_revision=content_revision-1 WHERE id=%s", (document,))


def test_a_new_revision_gets_its_own_proposal_and_an_edited_bill_none(books, scanned):
    connect, tenant = books["connect"], books["tenant"]
    ready = list(scanned["ready"].items())
    (fresh, fresh_revision), (edited, edited_revision) = ready[0], ready[1]
    with connect() as db:
        db.execute("UPDATE documents SET content_revision=content_revision+1 WHERE id=ANY(%s::uuid[])",
                   ([fresh, edited],))
        db.execute("""UPDATE field_predictions SET corrected_at=now() WHERE id=(SELECT p.id FROM field_predictions p
            JOIN raw_extractions e ON e.id=p.extraction_id AND e.is_current WHERE p.document_id=%s LIMIT 1)""",
                   (edited,))
        assert bills.queue_ready(db, tenant) == 1
    jobs = _drain(connect)
    assert [(job["job_type"], job["outcome"]) for job in jobs] == [(bills.JOB_TYPE, "succeeded")]
    with connect() as db:
        found = {}
        for row in _proposals(db, tenant):
            found.setdefault(row["subject_id"], []).append(row["proposal"]["contentRevision"])
        assert sorted(found[fresh]) == [fresh_revision, fresh_revision + 1]
        assert found[edited] == [edited_revision]
        with db.transaction():
            assert bills.propose(db, tenant, edited, edited_revision + 1) == {"status": bills.NOT_READY}
        assert bills.queue_ready(db, tenant) == 0
