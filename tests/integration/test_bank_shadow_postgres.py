"""AG-11: the Bank agent in shadow mode, against the real schema (docs/specs/AG-11.md).

- Each open line of a confirmed import gets exactly one shadow proposal, run through the AG-08 dispatcher, with the
  candidates, their labels and the tier AG-05's decide() gives; a second run adds none.
- The plan's cases: a statement with no reference column, two candidates for one line, two suppliers owed the same
  amount, plus a line with no candidate.
- Shadow changes nothing: no candidate saved, no match, no allocation, no journal, no line status, no audit row.
- No model is called: every HTTP send is counted, and the run's agent_runs row names no model and no tokens.
- With AGENTS off nothing is queued and nothing runs.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import hashlib
import json
import urllib.request
from uuid import uuid4

import httpx
import pytest
import requests

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import dispatcher, ledger, policy, policy_store
from services.agents import lanes as lane_registry
from services.agents.lanes import Lane
from services.agents.playbooks import bank as playbook
from services.agents.principals import ensure_agent_users
from tests.integration.lane_evidence import proven
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    DAY,
    company,
    database,
    insert_record,
)

pytestmark = pytest.mark.runtime_defaults
UNIQUE_LANE = "bank.match.ag11_test"  # not AG-25's bank.match.unique, which has facts of its own
TEST_LANES = lane_registry.build([Lane(UNIQUE_LANE, "bank.confirm_match", "tier1", facts=("bank_unique_match",),
                                       description="AG-11 test lane")], {"bank.confirm_match": "status"})
UNCHANGED = ("reconciliation_candidates", "reconciliation_decisions", "settlements", "settlement_allocations",
             "journal_headers", "journal_lines", "erp_document_headers", "bank_document_matches",
             "bank_coding_decisions", "audit_logs", "standardised_records")


# ------------------------------------------------------------------------------------------------ helpers

@pytest.fixture
def agents_on(monkeypatch, database):
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(playbook, "_connect", database)
    monkeypatch.setattr(lane_registry, "_registry", lane_registry.build([], {}))


@pytest.fixture
def http_calls(monkeypatch):
    """Every outgoing HTTP request any model client could make, counted and refused."""
    calls = []

    def refuse(name):
        def send(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"no model call is allowed ({name})")
        return send

    monkeypatch.setattr(httpx.Client, "send", refuse("httpx"))
    monkeypatch.setattr(httpx.AsyncClient, "send", refuse("httpx-async"))
    monkeypatch.setattr(requests.Session, "send", refuse("requests"))
    monkeypatch.setattr(urllib.request, "urlopen", refuse("urllib"))
    return calls


def _import(db, tenant, user, status="confirmed"):
    return db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
        mapping_version,imported_by,status) VALUES (%s,'OPS',%s,'csv','v1',%s,%s) RETURNING id""",
        (tenant, hashlib.sha256(uuid4().bytes).hexdigest(), user["id"], status)).fetchone()["id"]


def _line(db, tenant, batch, row, amount, description, *, reference=None, direction="money_out", day=DAY,
          status="imported"):
    incoming = direction == "money_in"
    return str(db.execute("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,description,
        reference,debit_decimal,credit_decimal,signed_amount_decimal,direction,currency,fingerprint,status)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'MYR',%s,%s) RETURNING id""",
        (tenant, batch, row, day, description, reference, None if incoming else amount, amount if incoming else None,
         amount if incoming else "-" + amount, direction, hashlib.sha256(uuid4().bytes).hexdigest(),
         status)).fetchone()["id"])


def _seed(company):
    """One confirmed statement with references, one without a reference column, and lines that are not open."""
    connect, tenant, users, _, _ = company
    with connect() as db:
        ensure_agent_users(db, tenant)
        rec = {name: insert_record(db, users, total=total, reference=reference, supplier_name=name)
               for name, total, reference in (
                   ("Alpha Supply Sdn Bhd", "500.00", "INV-7001"),
                   ("Beta Trading Sdn Bhd", "750.00", "INV-8002"),
                   ("Gamma Works Sdn Bhd", "750.00", "GW-5550"),
                   ("Delta Packaging Sdn Bhd", "300.00", "DP-1111"),
                   ("Epsilon Paper Sdn Bhd", "300.00", "EP-2222"),
                   ("Kopi Supplies Sdn Bhd", "1250.00", "KS-3333"))}
        with_refs = _import(db, tenant, users["admin"])
        no_refs = _import(db, tenant, users["admin"])  # the food-and-beverage layout: no reference column
        preview = _import(db, tenant, users["admin"], status="previewed")
        lines = {
            "exact": _line(db, tenant, with_refs, 1, "500.00", "IBG PAYMENT ALPHA SUPPLY", reference="INV-7001"),
            "two_candidates": _line(db, tenant, with_refs, 2, "750.00", "IBG PAYMENT BETA TRADING",
                                    reference="INV-8002"),
            "same_amount": _line(db, tenant, no_refs, 1, "300.00", "DUITNOW TRANSFER 0412"),
            "no_reference": _line(db, tenant, no_refs, 2, "1250.00", "DUITNOW TO KOPI SUPPLIES"),
            "no_candidate": _line(db, tenant, no_refs, 3, "42.00", "SERVICE CHARGE"),
            "matched": _line(db, tenant, with_refs, 3, "60.00", "OLD PAYMENT", status="matched"),
            "ignored": _line(db, tenant, with_refs, 4, "61.00", "DUPLICATE ROW", status="ignored"),
            "previewed": _line(db, tenant, preview, 1, "500.00", "NOT CONFIRMED YET", reference="INV-7001"),
        }
    return rec, lines


def _proposals(connect, tenant):
    with connect() as db:
        return [dict(row) for row in db.execute("""SELECT * FROM agent_actions WHERE tenant_id=%s AND mode='shadow'
            AND agent_key='bank' ORDER BY seq""", (tenant,)).fetchall()]


def _by_line(rows):
    return {row["subject_id"]: row for row in rows}


def _state(connect, tenant):
    """A fingerprint of everything a match, a payment or a charge would change."""
    with connect() as db:
        tables = {name: db.execute(f"SELECT count(*) AS n FROM {name} WHERE tenant_id=%s",
                                   (tenant,)).fetchone()["n"] for name in UNCHANGED}
        lines = [tuple(row.values()) for row in db.execute("""SELECT id::text,status,recorded_document_id
            FROM bank_transactions WHERE tenant_id=%s ORDER BY id""", (tenant,)).fetchall()]
    return tables, lines


def _run_queued(database):
    handlers = {playbook.JOB_TYPE: dispatcher.Handler(playbook.JOB_TYPE, playbook.AGENT, playbook.run, None,
                                                      playbook.__name__)}
    done = []
    while (job := dispatcher.run_one(handlers, connect=database)) is not None:
        done.append(job)
    return done


# ------------------------------------------------------------------------------------------------ the measure

def test_each_open_line_gets_exactly_one_shadow_proposal_and_nothing_changes(company, agents_on, http_calls):
    connect, tenant, users, _, _ = company
    rec, lines = _seed(company)
    other_tenant = users["outsider"]["tenant_id"]
    with connect() as db:
        ensure_agent_users(db, other_tenant)
        other_line = _line(db, other_tenant, _import(db, other_tenant, users["outsider"]), 1, "500.00",
                           "IBG PAYMENT ALPHA SUPPLY", reference="INV-7001")
    before = _state(connect, tenant)

    with connect() as db:
        assert playbook.queue(db, tenant, import_id=None, created_by=users["accountant"]["id"]) is True
        assert playbook.queue(db, tenant) is False  # one waiting job per key
    jobs = _run_queued(connect)
    assert [(job["job_type"], job["outcome"]) for job in jobs] == [("bank.shadow", "succeeded")]

    rows = _proposals(connect, tenant)
    open_lines = {lines[name] for name in ("exact", "two_candidates", "same_amount", "no_reference", "no_candidate")}
    assert sorted(row["subject_id"] for row in rows) == sorted(open_lines)  # exactly one each, and only those
    assert all((row["action"], row["subject_type"], row["mode"], row["effect_class"], row["actor_role"]) ==
               ("bank.confirm_match", "bank_transaction", "shadow", "status", "agent") for row in rows)
    by_line = _by_line(rows)

    exact = by_line[lines["exact"]]["proposal"]
    assert exact["match"]["recordId"] == rec["Alpha Supply Sdn Bhd"] and exact["why"] == "best"
    # The only open RM 500 line and the only RM 500 record, so the unique rule holds as well.
    assert exact["match"]["labels"] == ["rule", "exact_reference", "unique", "similar"]
    assert exact["bankLine"]["hasReference"] is True and exact["postsJournal"] is False

    two = by_line[lines["two_candidates"]]["proposal"]
    assert two["candidateCount"] == 2 and two["why"] == "best"
    labels = {item["recordId"]: item["labels"] for item in two["candidates"]}
    assert labels == {rec["Beta Trading Sdn Bhd"]: ["rule", "exact_reference", "similar"],
                      rec["Gamma Works Sdn Bhd"]: ["similar"]}
    assert two["match"]["recordId"] == rec["Beta Trading Sdn Bhd"]

    same = by_line[lines["same_amount"]]["proposal"]  # two suppliers owed RM 300, nothing names either
    assert same["candidateCount"] == 2 and same["match"] is None and same["why"] == "tie"
    assert {item["recordId"] for item in same["candidates"]} == {rec["Delta Packaging Sdn Bhd"],
                                                                rec["Epsilon Paper Sdn Bhd"]}
    assert all("unique" not in item["labels"] for item in same["candidates"])

    kopi = by_line[lines["no_reference"]]["proposal"]  # no reference column: only the unique rule can pick
    assert kopi["bankLine"]["hasReference"] is False
    assert kopi["match"]["recordId"] == rec["Kopi Supplies Sdn Bhd"]
    assert kopi["match"]["labels"] == ["unique", "similar"]

    none = by_line[lines["no_candidate"]]["proposal"]
    assert (none["candidateCount"], none["match"], none["why"]) == (0, None, "no_candidate")

    # The tier decide() gives with no bank lane registered: a person decides, under the company's policy version.
    for row in rows:
        assert (row["tier"], row["lane"]) == ("tier3", None)
        assert row["reasons"] == [policy.NO_LANE] and row["policy_version"] is not None
    assert by_line[lines["exact"]]["arguments"] == {
        "bankTransactionId": lines["exact"], "recordId": rec["Alpha Supply Sdn Bhd"], "candidateId": None,
        "expectedRevision": exact["match"]["revision"]}
    serialised = json.dumps(rows, default=str)
    assert "Alpha Supply" not in serialised and "DUITNOW" not in serialised  # no names or line text in the log

    # Shadow changed nothing, and no model was called.
    assert _state(connect, tenant) == before
    assert http_calls == []
    with connect() as db:
        run, = db.execute("SELECT * FROM agent_runs WHERE tenant_id=%s", (tenant,)).fetchall()
        assert all(report.ok for report in ledger.verify_company(db, tenant))
        assert not db.execute("SELECT 1 FROM agent_actions WHERE subject_id=%s", (other_line,)).fetchone()
    assert (run["mode"], run["status"], run["model"], run["provider"], run["input_tokens"], run["output_tokens"]) == (
        "shadow", "succeeded", None, None, 0, 0)
    assert all(str(row["run_id"]) == str(run["id"]) for row in rows)

    # A second job adds no proposal: one per line.
    with connect() as db:
        assert playbook.queue(db, tenant) is True
    jobs = _run_queued(connect)
    assert [job["outcome"] for job in jobs] == ["succeeded"]
    assert len(_proposals(connect, tenant)) == len(rows)
    assert _state(connect, tenant) == before and http_calls == []


def test_a_new_line_later_gets_its_own_one_proposal_and_old_ones_stay(company, agents_on):
    connect, tenant, users, _, _ = company
    _rec, lines = _seed(company)
    assert playbook.process(tenant, connect=connect)["proposed"] == 5
    with connect() as db:
        later = _line(db, tenant, _import(db, tenant, users["admin"]), 1, "88.00", "LATE LINE")
    outcome = playbook.process(tenant, connect=connect)
    assert (outcome["proposed"], outcome["already"]) == (1, 5)
    counts = {}
    for row in _proposals(connect, tenant):
        counts[row["subject_id"]] = counts.get(row["subject_id"], 0) + 1
    assert counts == {**{lines[name]: 1 for name in ("exact", "two_candidates", "same_amount", "no_reference",
                                                     "no_candidate")}, later: 1}


def test_a_long_statement_continues_in_a_follow_on_job(company, agents_on, monkeypatch):
    connect, tenant, _, _, _ = company
    _seed(company)
    monkeypatch.setattr(playbook, "MAX_LINES_PER_RUN", 2)
    with connect() as db:
        playbook.queue(db, tenant)
    jobs = _run_queued(connect)
    assert len(jobs) == 3 and {job["outcome"] for job in jobs} == {"succeeded"}
    assert [job["dedupe_key"].split("@")[1].split(":")[0] for job in jobs] == ["company", "continue", "continue"]
    assert len({row["subject_id"] for row in _proposals(connect, tenant)}) == len(_proposals(connect, tenant)) == 5


def test_the_cafe_demo_statement_with_no_reference_column(company, agents_on, http_calls):
    """The food-and-beverage demo company (DATA-02 co1, DATA-04's no-reference layout), read back through the
    app's own statement import, with its invoices and bills as approved records. Every line gets one proposal;
    no line has a reference; a record is picked only where it is the one the books say the line paid."""
    from ai.synthetic.world.bank import read_back, statements_for
    from ai.synthetic.world.books import build_world

    connect, tenant, users, _, _ = company
    world = build_world("demo")
    books = world.company("co1")
    statement, = statements_for(books, seed=world.seed)
    assert statement.layout.key == "no_reference"
    names = {contact.slot: contact.name for contact in books.contacts}
    kinds = {"sales_invoice": "accounts_receivable", "supplier_bill": "accounts_payable"}
    with connect() as db:
        ensure_agent_users(db, tenant)
        records = {doc.item_id: insert_record(db, users, day=doc.issued, category=kinds[doc.kind],
                                              total=format(doc.total, "f"), reference=doc.number,
                                              supplier_name=names[doc.contact])
                   for doc in books.documents if doc.kind in kinds}
        batch = _import(db, tenant, users["admin"])
        lines = {}
        for row, (printed, stored) in enumerate(zip(statement.lines, read_back(statement), strict=True), start=1):
            amount = stored["amount"]
            lines[_line(db, tenant, batch, row, format(abs(amount), "f"), stored["description"],
                        reference=stored["reference"], day=stored["posted_date"],
                        direction="money_in" if amount > 0 else "money_out")] = printed
    before = _state(connect, tenant)
    playbook.process(tenant, connect=connect)
    rows = _proposals(connect, tenant)
    assert sorted(row["subject_id"] for row in rows) == sorted(lines) and len(rows) == len(statement.lines) == 13

    picked = 0
    for row in rows:
        proposal, printed = row["proposal"], lines[row["subject_id"]]
        assert proposal["bankLine"]["hasReference"] is False
        assert all("rule" not in item["labels"] for item in proposal["candidates"])  # nothing to compare
        assert (row["tier"], row["reasons"]) == ("tier3", [policy.NO_LANE])
        expected = {records[item] for item in printed.matches if item in records}
        if expected:  # the record the books say this line paid is always among the candidates
            assert expected <= {item["recordId"] for item in proposal["candidates"]}
        if proposal["match"]:
            assert {proposal["match"]["recordId"]} == expected  # never a wrong pick
            picked += 1
    # The seeded demo books: 9 lines pay one document each and all 9 are picked right; the cash withdrawal, payroll,
    # bank charge and cash deposit have no candidate.
    assert picked == 9
    assert sorted(row["proposal"]["why"] for row in rows) == ["best"] * 9 + ["no_candidate"] * 4
    assert _state(connect, tenant) == before and http_calls == []


# ------------------------------------------------------------------------------------------------ the policy's tier

def test_the_stored_tier_is_what_decide_gives_with_a_live_lane(company, agents_on, monkeypatch):
    """With a (test) unique-match lane live, the no-reference line would pass it at tier 1; the tied line would not.
    The proposals stay shadow: nothing is matched."""
    connect, tenant, users, _, _ = company
    monkeypatch.setattr(lane_registry, "_registry", TEST_LANES)
    _rec, lines = _seed(company)
    with connect() as db, proven():
        settings = policy_store.snapshot(db, tenant)["settings"]
        policy_store.set_lane(db, users["admin"], tenant, UNIQUE_LANE, "live",
                              confirm=policy.lane_figures(TEST_LANES[UNIQUE_LANE], settings))
    before = _state(connect, tenant)
    playbook.process(tenant, connect=connect)
    by_line = _by_line(_proposals(connect, tenant))

    kopi = by_line[lines["no_reference"]]
    assert (kopi["tier"], kopi["lane"], str(kopi["lane_owner_id"])) == ("tier1", UNIQUE_LANE, str(users["admin"]["id"]))
    assert kopi["reasons"] == ["passed:lane_on", "passed:under_limit", "passed:bank_unique_match"]
    for name in ("same_amount", "two_candidates", "no_candidate"):
        row = by_line[lines[name]]
        assert (row["tier"], row["lane"]) == ("tier3", None)
        assert f"lane:{UNIQUE_LANE}" in row["reasons"] and "failed:bank_unique_match" in row["reasons"]
    assert _state(connect, tenant)[1] == before[1]  # no line was matched
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM reconciliation_candidates WHERE tenant_id=%s",
                          (tenant,)).fetchone()["n"] == 0


def test_a_person_can_neither_approve_nor_reject_a_bank_shadow_proposal(company, agents_on):
    """The runner's shadow guard on a real AG-11 row: approving would otherwise confirm the match as the person."""
    from services.agents import runner

    connect, tenant, users, _, _ = company
    _rec, lines = _seed(company)
    playbook.process(tenant, connect=connect)
    row = _by_line(_proposals(connect, tenant))[lines["exact"]]
    assert row["arguments"]["recordId"]  # a complete plan: without the guard it would run
    before = _state(connect, tenant)
    for person, decision in ((users["admin"], "approved"), (users["accountant"], "rejected")):
        with pytest.raises(runner.RunnerRefusal) as caught, connect() as db:
            runner.decide(db, dict(person), row["id"], decision, "SAMPLE reason")
        assert (caught.value.status, caught.value.code, caught.value.why) == (409, "AGENT_ACTION_SHADOW", "mode:shadow")
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM agent_action_events WHERE action_id=%s",
                          (row["id"],)).fetchone()["n"] == 0
    assert _state(connect, tenant) == before


# ------------------------------------------------------------------------------------------------ AGENTS off

def test_with_agents_off_nothing_is_queued_and_nothing_runs(company, database, monkeypatch, http_calls):
    connect, tenant, _, _, _ = company
    monkeypatch.delenv("AGENTS", raising=False)
    monkeypatch.setattr(playbook, "_connect", database)
    _seed(company)
    with connect() as db:
        assert playbook.queue(db, tenant) is False
        assert db.execute("SELECT count(*) AS n FROM agent_jobs WHERE tenant_id=%s", (tenant,)).fetchone()["n"] == 0
    assert dispatcher.tick() is None
    assert playbook.run({"tenant_id": tenant})["skipped"] == "agents_off"
    assert _proposals(connect, tenant) == [] and http_calls == []


def test_the_dispatcher_finds_the_playbook_by_folder():
    handler = dispatcher.discover()["bank.shadow"]
    assert (handler.agent, handler.every, handler.module) == ("bank", None, "services.agents.playbooks.bank")
