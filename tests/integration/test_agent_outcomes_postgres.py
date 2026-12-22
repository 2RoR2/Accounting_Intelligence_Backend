"""AG-12: outcome matching, supplier levels and the shadow report, against the real schema (docs/specs/AG-12.md).

A company is seeded with shadow proposals whose outcomes are known, then people decide them through the app's own
routes (posting a scanned bill) or the tables those routes write (matching a bank line, setting a document aside):

- bills: 3 posted as proposed (a lane would have prepared them), 3 posted as proposed (no lane), 2 posted as
  proposed and 1 posted after a person edited a field (a lane would have prepared it), 1 set aside after a newer
  revision's proposal (the older proposal is superseded), 1 posted by an agent, 1 nobody has decided;
- bank: a line matched to the record the agent picked, a line matched to another record than the one picked, a line
  with no pick that a person ignored, a line still open, and a line from an AG-13 replay statement.

The nightly job records one outcome per decided proposal, and the report's numbers equal the ones worked out by hand
below (the Measure). Replay evidence is shown apart and never gates. Levels follow 5.9: 3 agreeing bills in a row
make level 1, and a supplier edit, a reversed agent posting or a Fraud Shield bank change steps the supplier down until
3 fresh agreeing bills. Nothing outside the agent log and the levels changes; with ``AGENTS`` off or the company
stopped nothing runs. Only a local admin or accountant of the company reads the report.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg import sql
from psycopg.types.json import Jsonb

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import dispatcher, ledger, levels
from services.agents.facts import levels as level_facts
from services.agents.jobs import outcomes
from services.agents.principals import ensure_agent_users
from services.insights import fraud
from services.routes.agents import shadow
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    DAY,
    SCANNED,
    company,
    database,
    insert_document,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults
REPORT = "/api/agents/shadow/report"
NUMBERS = ("decided", "agreed", "agreementRate", "wouldBeAutomatic", "wouldBeAutomaticErrors", "coverage")


# ------------------------------------------------------------------------------------------------ helpers

@pytest.fixture
def world(company, monkeypatch):
    connect, tenant, users, accounts, request = company
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(outcomes, "_connect", connect)
    monkeypatch.setattr(shadow, "connect", connect)
    with connect() as db:
        agents = ensure_agent_users(db, tenant)
    return SimpleNamespace(connect=connect, tenant=tenant, users=users, accounts=accounts, request=request,
                           agents=agents)


def _vendor(world, name):
    with world.connect() as db:
        return str(db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,%s) RETURNING id",
                              (world.tenant, name)).fetchone()["id"])


def _document_of(db, record):
    return str(db.execute("SELECT document_id FROM standardised_records WHERE id=%s", (record,)).fetchone()
               ["document_id"])


def _propose_bill(world, document, *, vendor=None, revision=1, plan_hash=None, account=None, lane=False):
    """A Bills agent shadow chain as AG-10 writes it: the row's tier is the most guarded step's."""
    steps = [{"step": "prepare", "action": "document.prepare_bill", "tier": "tier2" if lane else "tier3",
              "lane": "bill.prepare" if lane else None},
             {"step": "approve", "action": "document.approve_under_policy", "tier": "tier3", "lane": None}]
    proposal = {"contentRevision": revision, "planHash": plan_hash, "steps": steps,
                "account": {"accountId": account} if account else None,
                "supplier": {"id": vendor} if vendor else None}
    with world.connect() as db:
        return str(ledger.append_action(db, world.agents["bills"], action=outcomes.BILLS_ACTION,
                                        effect_class="draft", tier="tier3", mode="shadow",
                                        subject=("document", document), proposal=proposal)["id"])


def _extraction(db, document, fields: dict, *, corrected_by=None, raw=None):
    extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
        VALUES (%s,1,true,'parser_only',%s) RETURNING id""", (document, Jsonb(raw or {}))).fetchone()["id"]
    for key, value in fields.items():
        db.execute("""INSERT INTO field_predictions(document_id,extraction_id,field_key,field_label,extraction_state,
            current_value,normalized_value,corrected_by,corrected_at)
            VALUES (%s,%s,%s,%s,'resolved',%s,%s,%s,%s)""",
                   (document, extraction, key, key.title(), value, value, corrected_by,
                    datetime.now(UTC) if corrected_by else None))


def _bill(world, vendor, name, *, edit=False, lane=False):
    """A bill the agent proposed in shadow, then a local admin posted through the scanned-record route."""
    with world.connect() as db:
        record = insert_record(db, world.users, supplier_name=name, vendor_id=vendor)
        document = _document_of(db, record)
    preview = ok(world.request("GET", f"{SCANNED}/{record}/post-preview"))
    expense = next(line["accountId"] for line in preview["lines"] if Decimal(line["debit"]) > 0)
    action = _propose_bill(world, document, vendor=vendor, plan_hash=preview["planHash"], account=expense, lane=lane)
    if edit:  # a person corrects a field before posting
        with world.connect() as db:
            _extraction(db, document, {"total": "100.00"}, corrected_by=world.users["accountant"]["id"])
    ok(world.request("POST", f"{SCANNED}/{record}/post", json={"expectedPlanHash": preview["planHash"]}))
    return SimpleNamespace(action=action, record=record, document=document, account=expense)


def _three(world, vendor, name, **kwargs):
    return [_bill(world, vendor, name, **kwargs) for _ in range(3)]


def _journal(db, world, document, poster, *, reverses=None):
    """A balanced 100.00 journal written straight to the ledger (an agent posting, or a person's reversal of one)."""
    period = db.execute("SELECT id FROM accounting_periods WHERE tenant_id=%s AND period_code='2026-08'",
                        (world.tenant,)).fetchone()["id"]
    debit, credit = world.accounts["5000"], world.accounts["2000"]
    if reverses:
        debit, credit = credit, debit
    journal = db.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
        status,journal_date,description,reversed_journal_id,posted_by,posted_at)
        VALUES (%s,%s,%s,%s,%s,'posted',%s,'AG-12 test journal',%s,%s,clock_timestamp()) RETURNING id""",
                         (world.tenant, period, uuid4().hex, "reversal" if reverses else "document",
                          reverses or document, DAY, reverses, poster)).fetchone()["id"]
    for number, (account, dr, cr) in enumerate(((debit, "100.00", "0"), (credit, "0", "100.00")), 1):
        db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,account_id,line_number,debit,credit)
            VALUES (%s,%s,%s,%s,%s,%s)""", (world.tenant, journal, account, number, dr, cr))
    return journal


def _set_aside(world, document, actor="admin"):
    """What POST /api/documents/{id}/exclude writes: the document set aside, and who did it in the audit log."""
    user = world.users[actor]
    with world.connect() as db:
        db.execute("""UPDATE documents SET excluded_at=clock_timestamp(), excluded_reason='Duplicate scan'
            WHERE id=%s AND tenant_id=%s""", (document, world.tenant))
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,%s,'document.excluded',%s,'{}')""",
                   (world.tenant, user["id"], user["name"], user["role"], str(document)))


def _bank_line(world, amount, *, mapping="v1"):
    with world.connect() as db:
        batch = db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
            mapping_version,imported_by,status) VALUES (%s,'OPS',%s,'csv',%s,%s,'confirmed') RETURNING id""",
                           (world.tenant, hashlib.sha256(uuid4().bytes).hexdigest(), mapping,
                            world.users["admin"]["id"])).fetchone()["id"]
        return str(db.execute("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,description,
            reference,debit_decimal,credit_decimal,signed_amount_decimal,direction,currency,fingerprint,status)
            VALUES (%s,%s,1,%s,'IBG PAYMENT',NULL,%s,NULL,%s,'money_out','MYR',%s,'imported') RETURNING id""",
                              (world.tenant, batch, DAY, amount, "-" + amount,
                               hashlib.sha256(uuid4().bytes).hexdigest())).fetchone()["id"])


def _propose_line(world, line, record=None):
    """A Bank agent shadow proposal as AG-11 writes it: a pick passes the unique-match lane (tier 1)."""
    proposal = {"match": {"recordId": record} if record else None, "why": "best" if record else "no_candidate"}
    with world.connect() as db:
        return str(ledger.append_action(db, world.agents["bank"], action=outcomes.BANK_ACTION, effect_class="status",
                                        tier="tier1" if record else "tier3", mode="shadow",
                                        subject=("bank_transaction", line), proposal=proposal,
                                        lane="bank.match.unique" if record else None)["id"])


def _confirm(world, line, record, actor="admin"):
    with world.connect() as db:
        candidate = db.execute("""INSERT INTO reconciliation_candidates(tenant_id,bank_transaction_id,record_id,
            proposed_by) VALUES (%s,%s,%s,'accountant') RETURNING id""", (world.tenant, line, record)).fetchone()["id"]
        db.execute("""INSERT INTO reconciliation_decisions(tenant_id,candidate_id,decision,reviewer_id,expected_revision)
            VALUES (%s,%s,'confirmed',%s,1)""", (world.tenant, candidate, world.users[actor]["id"]))


def _record(world, total, name, vendor):
    with world.connect() as db:
        return str(insert_record(db, world.users, total=total, supplier_name=name, vendor_id=vendor))


def _run(world):
    return outcomes.run({"tenant_id": world.tenant})


def _events(world):
    with world.connect() as db:
        return [dict(row) for row in db.execute("""SELECT e.* FROM agent_action_events e
            WHERE e.tenant_id=%s AND e.event_type='outcome_recorded' ORDER BY e.seq""", (world.tenant,)).fetchall()]


def _levels(world):
    with world.connect() as db:
        return {str(row["vendor_id"]): (row["level"], row["reason"]) for row in db.execute(
            "SELECT vendor_id, level, reason FROM agent_supplier_levels WHERE tenant_id=%s AND action=%s",
            (world.tenant, levels.LEVEL_ACTION)).fetchall()}


def _fingerprint(world):
    """Every company table but the agent log and the levels, for this company's rows, hashed."""
    with world.connect() as db:
        tables = [row["table_name"] for row in db.execute("""SELECT c.table_name FROM information_schema.columns c
            JOIN information_schema.tables t ON t.table_name=c.table_name AND t.table_schema=c.table_schema
            WHERE c.table_schema='public' AND c.column_name='tenant_id' AND t.table_type='BASE TABLE'
              AND c.table_name NOT IN ('agent_action_events','agent_supplier_levels')
            ORDER BY c.table_name""").fetchall()]
        return {table: db.execute(sql.SQL("SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) AS h "
                                          "FROM {} t WHERE tenant_id=%s").format(sql.Identifier(table)),
                                  (world.tenant,)).fetchone()["h"] for table in tables}


def _code(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code, detail
    assert detail["requestId"] and response.headers["X-Request-ID"] == detail["requestId"]


def _numbers(item):
    return tuple(item[key] for key in NUMBERS)


# ------------------------------------------------------------------------------------------------ the seeded set

def _seed(world):
    names = ("Alpha Supply Sdn Bhd", "Beta Trading Sdn Bhd", "Gamma Works Sdn Bhd", "Delta Packaging Sdn Bhd",
             "Kappa Freight Sdn Bhd", "Lambda Print Sdn Bhd", "Mu Office Sdn Bhd", "Nu Logistics Sdn Bhd")
    v = {name.split()[0].lower(): _vendor(world, name) for name in names}
    _three(world, v["alpha"], "Alpha Supply Sdn Bhd", lane=True)
    _three(world, v["beta"], "Beta Trading Sdn Bhd")
    _bill(world, v["gamma"], "Gamma Works Sdn Bhd")
    _bill(world, v["gamma"], "Gamma Works Sdn Bhd")
    _bill(world, v["gamma"], "Gamma Works Sdn Bhd", lane=True, edit=True)
    with world.connect() as db:  # a document proposed at revision 1, changed, proposed again, then set aside
        doc = str(insert_document(db, world.users["accountant"]))
    superseded = _propose_bill(world, doc, revision=1)
    with world.connect() as db:
        db.execute("UPDATE documents SET content_revision=2 WHERE id=%s", (doc,))
    set_aside = _propose_bill(world, doc, revision=2)
    _set_aside(world, doc)
    with world.connect() as db:  # the Bills agent itself posted this one
        agent_doc = _document_of(db, insert_record(db, world.users, supplier_name="Delta Packaging Sdn Bhd",
                                                   vendor_id=v["delta"]))
    agent_posted = _propose_bill(world, agent_doc, vendor=v["delta"])
    with world.connect() as db:
        _journal(db, world, agent_doc, world.agents["bills"]["id"])
    with world.connect() as db:  # nobody has decided this one yet
        pending_doc = _document_of(db, insert_record(db, world.users, supplier_name="Alpha Supply Sdn Bhd",
                                                     vendor_id=v["alpha"]))
    pending_bill = _propose_bill(world, pending_doc, vendor=v["alpha"])

    r1 = _record(world, "210.00", "Kappa Freight Sdn Bhd", v["kappa"])
    r2 = _record(world, "320.00", "Lambda Print Sdn Bhd", v["lambda"])
    r3 = _record(world, "320.00", "Mu Office Sdn Bhd", v["mu"])
    r4 = _record(world, "77.00", "Kappa Freight Sdn Bhd", v["kappa"])
    r5 = _record(world, "55.00", "Nu Logistics Sdn Bhd", v["nu"])
    same, other, ignored, open_line = (_bank_line(world, amount) for amount in ("210.00", "320.00", "9.90", "77.00"))
    replay = _bank_line(world, "55.00", mapping="ag13-replay")
    bank = {"same": _propose_line(world, same, r1), "other": _propose_line(world, other, r2),
            "ignored": _propose_line(world, ignored), "open": _propose_line(world, open_line, r4),
            "replay": _propose_line(world, replay, r5)}
    _confirm(world, same, r1)
    _confirm(world, other, r3)
    _confirm(world, replay, r5, actor="accountant")
    with world.connect() as db:
        db.execute("UPDATE bank_transactions SET status='ignored' WHERE id=%s", (ignored,))
    return SimpleNamespace(vendors=v, superseded=superseded, set_aside=set_aside, agent_posted=agent_posted,
                           pending_bill=pending_bill, bank=bank, r3=r3)


# ------------------------------------------------------------------------------------------------ tests

def test_the_report_numbers_equal_the_known_outcomes(world):
    seeded = _seed(world)
    before = _fingerprint(world)
    first = _run(world)
    assert (first["recorded"], first["waiting"], first["evidence"]) == (16, 2, "live")
    assert _fingerprint(world) == before  # the run wrote nothing outside the agent log and the levels

    details = {str(event["action_id"]): event["detail"] for event in _events(world)}
    assert len(details) == 16 and seeded.pending_bill not in details and seeded.bank["open"] not in details
    assert details[seeded.superseded]["decision"] == "superseded" and not details[seeded.superseded]["counted"]
    assert details[seeded.set_aside]["decision"] == "set_aside" and details[seeded.set_aside]["counted"]
    assert details[seeded.agent_posted]["notCounted"] == "not_a_person"
    assert details[seeded.bank["other"]]["differences"] == ["other_record"]
    assert details[seeded.bank["other"]]["matchedRecordIds"] == [seeded.r3]
    assert details[seeded.bank["ignored"]]["decision"] == "ignored" and details[seeded.bank["ignored"]]["agreed"]
    assert details[seeded.bank["replay"]]["evidence"] == "replay"
    assert {detail["rule"] for detail in details.values()} == {"bills.posted_as_proposed", "bank.same_record"}

    report = ok(world.request("GET", REPORT, "accountant"))
    assert report["companyEvidence"] == "live"
    live = report["live"]
    agents = {item["agent"]: _numbers(item) for item in live["agents"]}
    # bills: 10 counted (3 Alpha, 3 Beta, 3 Gamma, 1 set aside); 8 agreed; 4 a lane would have prepared, 1 of them
    # (Gamma's edited bill) an error. bank: 3 counted (same, other, ignored); 2 agreed; 2 automatic, 1 an error.
    assert agents == {"bills": (10, 8, "0.8000", 4, 1, "0.4000"), "bank": (3, 2, "0.6667", 2, 1, "0.6667"),
                      "bank_payments": (0, 0, None, 0, 0, None)}
    lanes = {item["lane"]: item for item in live["lanes"]}
    assert _numbers(lanes["bill.prepare"]) == (4, 3, "0.7500", 4, 1, "0.4000")
    assert _numbers(lanes["bank.match.unique"]) == (2, 1, "0.5000", 2, 1, "0.6667")
    assert _numbers(lanes["bill.known_supplier"]) == (0, 0, None, 0, 0, "0.0000")
    assert not any(item["meetsThreshold"] for item in live["lanes"])
    suppliers = {item["supplierName"]: (item["decided"], item["agreed"], item["wouldBeAutomaticErrors"])
                 for item in live["suppliers"]}
    assert suppliers == {"Alpha Supply Sdn Bhd": (3, 3, 0), "Beta Trading Sdn Bhd": (3, 3, 0),
                         "Gamma Works Sdn Bhd": (3, 2, 1), "Kappa Freight Sdn Bhd": (1, 1, 0),
                         "Lambda Print Sdn Bhd": (1, 0, 1)}

    replay = report["replay"]  # the AG-13 statement line: apart, never gating, never in the live numbers
    replay_agents = {item["agent"]: _numbers(item) for item in replay["agents"]}
    assert replay_agents == {"bills": (0, 0, None, 0, 0, None), "bank": (1, 1, "1.0000", 1, 0, "1.0000"),
                             "bank_payments": (0, 0, None, 0, 0, None)}
    assert replay["gating"] is False and all("meetsThreshold" not in item for item in replay["lanes"])
    assert [item["supplierName"] for item in replay["suppliers"]] == ["Nu Logistics Sdn Bhd"]

    assert report["pending"] == {"bills": 1, "bank": 1, "bank_payments": 0}
    assert report["notCounted"] == {"newer_proposal": 1, "not_a_person": 1}
    found = {item["supplierName"]: (item["level"], item["reason"]) for item in report["levels"]}
    assert found == {"Alpha Supply Sdn Bhd": (1, "three_in_a_row:live"),
                     "Beta Trading Sdn Bhd": (1, "three_in_a_row:live"),
                     "Gamma Works Sdn Bhd": (0, "last_bill_differed:live")}

    again = _run(world)  # a second night: nothing new decided, nothing recorded twice
    assert (again["recorded"], again["waiting"], again["levelsChanged"]) == (0, 2, 0)
    assert len(_events(world)) == 16
    with world.connect() as db:
        assert all(chain.ok for chain in ledger.verify_company(db, world.tenant))


def test_a_posting_a_person_reversed_is_never_agreement(world):
    alpha = _vendor(world, "Alpha Supply Sdn Bhd")
    bill = _bill(world, alpha, "Alpha Supply Sdn Bhd")
    with world.connect() as db:
        posted = db.execute("""SELECT id FROM journal_headers WHERE tenant_id=%s AND source_type='document'
            AND source_id=%s""", (world.tenant, bill.document)).fetchone()["id"]
    with world.connect() as db:
        _journal(db, world, bill.document, world.users["admin"]["id"], reverses=posted)
    _run(world)
    (event,) = _events(world)
    assert event["detail"]["decision"] == "posted" and event["detail"]["counted"] is True
    assert event["detail"]["agreed"] is False and event["detail"]["differences"] == ["posting_reversed"]


def test_levels_step_down_and_need_three_fresh_bills(world, monkeypatch):
    alpha, beta, delta, epsilon = (_vendor(world, name) for name in (
        "Alpha Supply Sdn Bhd", "Beta Trading Sdn Bhd", "Delta Packaging Sdn Bhd", "Epsilon Paper Sdn Bhd"))
    for vendor, name in ((alpha, "Alpha Supply Sdn Bhd"), (beta, "Beta Trading Sdn Bhd"),
                         (delta, "Delta Packaging Sdn Bhd"), (epsilon, "Epsilon Paper Sdn Bhd")):
        _three(world, vendor, name)
    _run(world)
    assert set(_levels(world).values()) == {(1, "three_in_a_row:live")}

    with world.connect() as db:
        # A person edits Beta's details (the contacts route writes this audit row).
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,'admin','local_admin','contact.supplier_updated','vendors',%s)""",
                   (world.tenant, world.users["admin"]["id"], f'{{"id": "{beta}"}}'))
        # The Bills agent posted a Delta bill, and a person reversed that posting.
        agent_doc = _document_of(db, insert_record(db, world.users, supplier_name="Delta Packaging Sdn Bhd",
                                                   vendor_id=delta))
    with world.connect() as db:
        posted = _journal(db, world, agent_doc, world.agents["bills"]["id"])
    with world.connect() as db:
        _journal(db, world, agent_doc, world.users["admin"]["id"], reverses=posted)
    # Fraud Shield flags a changed bank account on an Epsilon bill (the detector itself is tested with Fraud Shield).
    flagged = SimpleNamespace(category="accounts_payable", uploaded_at=datetime.now(UTC),
                              party_key=fraud.normalize_vendor_name("Epsilon Paper Sdn Bhd"))
    monkeypatch.setattr(fraud, "load_documents", lambda db, reader: SimpleNamespace(docs=[flagged]))
    monkeypatch.setattr(fraud, "detect_bank_change", lambda doc, ctx: [{"code": "FS-BANK-CHANGE"}])
    _run(world)
    found = _levels(world)
    assert found[alpha] == (1, "three_in_a_row:live")
    assert found[beta][0] == 0 and found[beta][1].startswith("stepped_down:supplier_edited:")
    assert found[delta][0] == 0 and found[delta][1].startswith("stepped_down:agent_posting_reversed:")
    assert found[epsilon][0] == 0 and found[epsilon][1].startswith("stepped_down:bank_account_changed:")

    _bill(world, beta, "Beta Trading Sdn Bhd")
    _bill(world, beta, "Beta Trading Sdn Bhd")
    _run(world)
    assert _levels(world)[beta][1].endswith(":2_of_3")
    _bill(world, beta, "Beta Trading Sdn Bhd")
    _run(world)
    assert _levels(world)[beta] == (1, "three_in_a_row:live")  # 3 fresh agreeing bills after the edit

    def unreadable(db, reader):
        raise RuntimeError("synthetic: Fraud Shield cannot be read")

    monkeypatch.setattr(fraud, "load_documents", unreadable)
    _run(world)
    assert set(_levels(world).values()) == {(0, "check_unavailable")}  # a gap only sends work to a person


def test_the_supplier_level_fact_needs_level_one_and_the_same_account(world):
    alpha, beta = _vendor(world, "Alpha Supply Sdn Bhd"), _vendor(world, "Beta Trading Sdn Bhd")
    bills = _three(world, alpha, "Alpha Supply Sdn Bhd")
    _bill(world, beta, "Beta Trading Sdn Bhd")
    _run(world)

    def fresh(name):
        with world.connect() as db:
            document = str(insert_document(db, world.users["accountant"]))
            _extraction(db, document, {"supplier": name})
        return document

    alpha_doc, beta_doc = fresh("Alpha Supply Sdn Bhd"), fresh("Beta Trading Sdn Bhd")
    with world.connect() as db:
        passed = level_facts.result(db, world.tenant, {"documentId": alpha_doc, "accountId": bills[0].account})
        assert passed["passed"] is True and passed["details"]["supplierId"] == alpha
        other = level_facts.result(db, world.tenant, {"documentId": alpha_doc, "accountId": str(uuid4())})
        assert other["codes"] == ["account_differs"]
        assert level_facts.result(db, world.tenant, {"documentId": alpha_doc})["codes"] == ["account_not_given"]
        low = level_facts.result(db, world.tenant, {"documentId": beta_doc, "accountId": bills[0].account})
        assert low["codes"] == ["level_too_low"]
        assert level_facts.result(db, world.tenant, {"documentId": str(uuid4())})["codes"] == ["document_not_found"]


def test_a_demo_company_is_replay_evidence_and_never_live(world):
    alpha = _vendor(world, "Alpha Supply Sdn Bhd")
    with world.connect() as db:  # a document stored by a seed script marks the company as demo data
        _extraction(db, str(insert_document(db, world.users["accountant"])), {},
                    raw={"mode": "company_pack_fixture"})
    _three(world, alpha, "Alpha Supply Sdn Bhd", lane=True)
    assert _run(world)["evidence"] == "replay"
    report = ok(world.request("GET", REPORT))
    assert report["companyEvidence"] == "replay"
    assert all(item["decided"] == 0 for item in report["live"]["agents"])
    replay_bills = next(item for item in report["replay"]["agents"] if item["agent"] == "bills")
    assert (replay_bills["decided"], replay_bills["agreed"]) == (3, 3)
    assert _levels(world)[alpha] == (1, "three_in_a_row:replay")


def test_nothing_runs_with_agents_off_or_the_company_stopped(world, monkeypatch):
    alpha = _vendor(world, "Alpha Supply Sdn Bhd")
    _three(world, alpha, "Alpha Supply Sdn Bhd")
    monkeypatch.setenv("AGENTS", "off")
    assert _run(world) == {"recorded": 0, "skipped": "agents_off"}
    monkeypatch.setenv("AGENTS", "on")
    with world.connect() as db:
        db.execute("""INSERT INTO agent_lane_state(tenant_id,lane,paused,paused_reason,paused_by,paused_at)
            VALUES (%s,'*',true,'Stopped for the test',%s,now())""", (world.tenant, world.users["admin"]["id"]))
    assert _run(world)["skipped"] == "stopped"
    with world.connect() as db:
        db.execute("UPDATE agent_lane_state SET lane='agent.controls' WHERE tenant_id=%s AND lane='*'",
                   (world.tenant,))
    assert _run(world)["skipped"] == "stopped"  # only the Controls agent paused
    assert _events(world) == [] and _levels(world) == {}


def test_the_dispatcher_queues_the_nightly_job_once_a_day_and_runs_it(world):
    alpha = _vendor(world, "Alpha Supply Sdn Bhd")
    _three(world, alpha, "Alpha Supply Sdn Bhd")
    handlers = {outcomes.JOB_TYPE: dispatcher.discover()[outcomes.JOB_TYPE]}
    with world.connect() as db:
        dispatcher.schedule_due(db, handlers)
        assert dispatcher.schedule_due(db, handlers) == 0  # once a day
        mine = db.execute("SELECT count(*) AS n FROM agent_jobs WHERE tenant_id=%s AND job_type=%s",
                          (world.tenant, outcomes.JOB_TYPE)).fetchone()["n"]
        assert mine == 1
    while (job := dispatcher.run_one(handlers, connect=world.connect)) is not None:
        assert job["outcome"] == "succeeded", job
    assert len(_events(world)) == 3 and _levels(world)[alpha] == (1, "three_in_a_row:live")


def test_only_the_companys_admin_and_accountant_read_the_report(world):
    alpha = _vendor(world, "Alpha Supply Sdn Bhd")
    _three(world, alpha, "Alpha Supply Sdn Bhd")
    _run(world)
    for actor in ("admin", "accountant"):
        mine = ok(world.request("GET", REPORT, actor))
        assert next(item for item in mine["live"]["agents"] if item["agent"] == "bills")["decided"] == 3
    outsider = ok(world.request("GET", REPORT, "outsider"))  # another company's admin sees only their own company
    assert all(item["decided"] == 0 for item in outsider["live"]["agents"]) and outsider["levels"] == []
    world.users["super"] = {"id": str(uuid4()), "tenant_id": None, "role": "super_admin", "name": "Super"}
    _code(world.request("GET", REPORT, "super"), 403, "SUPER_ADMIN_NOT_ALLOWED")
    world.users["support"] = {**world.users["super"], "tenant_id": world.tenant, "support_session_id": str(uuid4())}
    _code(world.request("GET", REPORT, "support"), 403, "SUPER_ADMIN_NOT_ALLOWED")
    world.users["agent"] = dict(world.agents["controls"])
    _code(world.request("GET", REPORT, "agent"), 403, "AGENT_SHADOW_ROLE")
