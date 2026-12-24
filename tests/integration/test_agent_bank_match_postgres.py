"""AG-15: bank matches by reference at tier 1, against the real schema (docs/specs/AG-15.md).

- With ``bank.match.reference`` live, the Bank agent confirms only the match that passes every fact and every check.
  These are not confirmed:
  - two records of the amount, or two lines of the amount;
  - no reference column;
  - a set-aside record;
  - a completed reconciliation period;
  - a candidate a person typed in under the rules' name.

  Each of those lines keeps its one shadow proposal.
- The confirmation shows in Activity with its undo. A person reverses it with a reason, and the agent does not
  confirm the line again.
- With the lane off (the default), the agent paused, the company stopped, the lane paused, or ``AGENTS`` off,
  nothing is confirmed.
- The AG-11 shadow guard stands: no person can approve or reject a shadow proposal while the lane is live.
- The scenario set (AG-13's seeded uat co4 books), with the lane live, has zero wrong confirmations.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import hashlib
import os
from contextlib import contextmanager
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import dispatcher, ledger, policy, policy_store, runner
from services.agents import lanes as lane_registry
from services.agents.lanes import bank_match_reference as reference_lane
from services.agents.playbooks import bank as playbook
from services.agents.principals import ensure_agent_users
from services.routes.agents import actions as actions_route
from tests.integration.lane_evidence import proven
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    BANK,
    DAY,
    company,
    database,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults
LANE = reference_lane.NAME
ACCOUNT = "OPS"
PERIOD_DAY = "2026-08-20"  # the completed reconciliation period's one day (the other lines are on DAY)
MATCH_TABLES = ("reconciliation_decisions", "settlements", "settlement_allocations", "journal_headers",
                "journal_lines")


# ------------------------------------------------------------------------------------------------ helpers

@pytest.fixture
def agents_on(monkeypatch, database):
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(playbook, "_connect", database)
    monkeypatch.setattr(actions_route, "connect", database)


def _import(db, tenant, user):
    return db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
        mapping_version,imported_by,status) VALUES (%s,%s,%s,'csv','v1',%s,'confirmed') RETURNING id""",
                      (tenant, ACCOUNT, hashlib.sha256(uuid4().bytes).hexdigest(), user["id"])).fetchone()["id"]


def _line(db, tenant, batch, row, amount, description, reference=None, day=DAY):
    return str(db.execute("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,description,
        reference,debit_decimal,signed_amount_decimal,direction,currency,fingerprint)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'money_out','MYR',%s) RETURNING id""",
                          (tenant, batch, row, day, description, reference, amount, "-" + amount,
                           hashlib.sha256(uuid4().bytes).hexdigest())).fetchone()["id"])


def _seed(company):
    """The cases, each a line of one statement, and the candidates the matching rules store when people open them.

    | Line | Records owed that amount | Expected |
    |---|---|---|
    | exact | Alpha 500.00, INV-7001; the line prints INV-7001 | confirmed |
    | two_records | Beta and Gamma 750.00; the line prints Beta's INV-8002 | shadow (two records) |
    | two_lines_a, two_lines_b | Theta 420.00; both lines print TH-4200 | shadow (two lines) |
    | no_reference | Kopi 1250.00; the line has no reference | shadow (no rule) |
    | set_aside | Iota 610.00, IO-6100, set aside after its candidate was stored | shadow (record set aside) |
    | period_done | Kappa 880.00, KP-8800, in a completed reconciliation period | shadow (period completed) |
    | hand_made | Lambda 330.00, LM-3300; the line prints XYZ-999; a person adds the candidate as "rules" | shadow |
    """
    connect, tenant, users, _, request = company
    with connect() as db:
        ensure_agent_users(db, tenant)
        rec = {name: insert_record(db, users, total=total, reference=reference, supplier_name=name)
               for name, total, reference in (
                   ("Alpha", "500.00", "INV-7001"), ("Beta", "750.00", "INV-8002"), ("Gamma", "750.00", "GW-5550"),
                   ("Theta", "420.00", "TH-4200"), ("Kopi", "1250.00", "KS-3333"), ("Iota", "610.00", "IO-6100"),
                   ("Kappa", "880.00", "KP-8800"), ("Lambda", "330.00", "LM-3300"))}
        batch = _import(db, tenant, users["admin"])
        lines = {name: _line(db, tenant, batch, number, amount, f"IBG PAYMENT {name.upper()}", reference,
                             day=PERIOD_DAY if name == "period_done" else DAY)
                 for number, (name, amount, reference) in enumerate((
                     ("exact", "500.00", "INV-7001"), ("two_records", "750.00", "INV-8002"),
                     ("two_lines_a", "420.00", "TH-4200"), ("two_lines_b", "420.00", "TH-4200"),
                     ("no_reference", "1250.00", None), ("set_aside", "610.00", "IO-6100"),
                     ("period_done", "880.00", "KP-8800"), ("hand_made", "330.00", "XYZ-999")), start=1)}
    for line in lines.values():  # opening a line stores the matching rules' candidates (as the Money page does)
        ok(request("GET", f"{BANK}/{line}"))
    ok(request("POST", "/api/bank/reconciliation/candidates", "accountant", json={
        "bankTransactionId": lines["hand_made"], "recordId": rec["Lambda"], "proposedBy": "rules",
        "reasonCodes": ["SAMPLE_TYPED_BY_A_PERSON"]}), 201)
    with connect() as db:
        db.execute("""UPDATE documents SET excluded_at=now(), excluded_reason='SAMPLE set aside'
            WHERE id=(SELECT document_id FROM standardised_records WHERE id=%s)""", (rec["Iota"],))
        # Kappa's line alone, on its own day, in a reconciliation period a person completed (after its candidate
        # was stored: a completed period locks its lines).
        db.execute("""INSERT INTO bank_reconciliation_periods(tenant_id,bank_account_ref,starts_on,ends_on,
                opening_balance,closing_balance,book_balance,status,signed_off_by,signed_off_at)
            VALUES (%s,%s,%s,%s,0,0,0,'completed',%s,now())""",
                   (tenant, ACCOUNT, PERIOD_DAY, PERIOD_DAY, users["admin"]["id"]))
    return rec, lines


def _switch_on(company):
    connect, tenant, users, _, _ = company
    with connect() as db, proven():
        settings = policy_store.snapshot(db, tenant)["settings"]
        policy_store.set_lane(db, users["admin"], tenant, LANE, "live",
                              confirm=policy.lane_figures(lane_registry.registry()[LANE], settings))


def _rows(connect, tenant, mode):
    with connect() as db:
        return [dict(row) for row in db.execute("""SELECT * FROM agent_actions WHERE tenant_id=%s AND agent_key='bank'
            AND mode=%s ORDER BY seq""", (tenant, mode)).fetchall()]


def _events(connect, action_id):
    with connect() as db:
        return [row["event_type"] for row in db.execute(
            "SELECT event_type FROM agent_action_events WHERE action_id=%s ORDER BY seq", (action_id,)).fetchall()]


def _line_state(connect, tenant):
    with connect() as db:
        return {str(row["id"]): row["status"] for row in db.execute(
            "SELECT id,status FROM bank_transactions WHERE tenant_id=%s", (tenant,)).fetchall()}


def _counts(connect, tenant):
    with connect() as db:
        return {name: db.execute(f"SELECT count(*) AS n FROM {name} WHERE tenant_id=%s", (tenant,)).fetchone()["n"]
                for name in MATCH_TABLES}


def _run_queued(database, tenant):
    with database() as db:
        assert playbook.queue(db, tenant) is True
    handlers = {playbook.JOB_TYPE: dispatcher.Handler(playbook.JOB_TYPE, playbook.AGENT, playbook.run, None,
                                                      playbook.__name__)}
    done = []
    while (job := dispatcher.run_one(handlers, connect=database)) is not None:
        done.append(job)
    return done


# ------------------------------------------------------------------------------------------------ the lane live

def test_with_the_lane_live_only_the_match_that_passes_every_check_is_confirmed(company, agents_on):
    connect, tenant, users, _, _ = company
    rec, lines = _seed(company)
    _switch_on(company)
    before = _counts(connect, tenant)
    assert len(_run_queued(connect, tenant)) == 1

    live = _rows(connect, tenant, "live")
    assert len(live) == 1
    row = live[0]
    with connect() as db:
        candidate = db.execute("""SELECT * FROM reconciliation_candidates WHERE id=%s""",
                               (row["subject_id"],)).fetchone()
        agent = ensure_agent_users(db, tenant)["bank"]
    assert (str(candidate["bank_transaction_id"]), str(candidate["record_id"])) == (lines["exact"], rec["Alpha"])
    assert candidate["status"] == "confirmed"
    assert (row["action"], row["tier"], row["lane"], str(row["lane_owner_id"])) == (
        "bank.confirm_match", "tier1", LANE, str(users["admin"]["id"]))
    assert row["reasons"] == ["passed:lane_on", "passed:under_limit", "passed:bank_reference_match"]
    assert row["policy_id"] and row["plan_hash"] and str(row["actor_id"]) == str(agent["id"])
    assert row["arguments"] == {"candidateId": str(candidate["id"]), "expectedRevision": 1}
    assert row["evidence"]["checks"] == {"storedCandidate": True, "exactRuleNow": True,
                                         "reconciliationPeriodOpen": True}
    assert row["evidence"]["modelCalls"] == 0 and row["proposal"]["postsJournal"] is False
    assert _events(connect, row["id"]) == ["executed"]

    with connect() as db:  # confirmed as the agent: the decision is the agent's, and no journal was posted
        decision = db.execute("SELECT * FROM reconciliation_decisions WHERE candidate_id=%s",
                              (candidate["id"],)).fetchone()
        assert (decision["decision"], str(decision["reviewer_id"])) == ("confirmed", str(agent["id"]))
    after = _counts(connect, tenant)
    assert after["reconciliation_decisions"] == before["reconciliation_decisions"] + 1
    assert after["settlement_allocations"] == before["settlement_allocations"] + 1
    assert (after["journal_headers"], after["journal_lines"]) == (before["journal_headers"], before["journal_lines"])

    state = _line_state(connect, tenant)
    assert state[lines["exact"]] == "matched"
    shadow = {row["subject_id"]: row for row in _rows(connect, tenant, "shadow")}
    others = {name: line for name, line in lines.items() if name != "exact"}
    assert set(shadow) == set(others.values())  # every other line keeps its one shadow proposal, unmatched
    assert all(state[line] != "matched" for line in others.values())
    for name in ("two_records", "two_lines_a", "two_lines_b", "no_reference", "set_aside"):
        assert (shadow[others[name]]["tier"], shadow[others[name]]["lane"]) == ("tier3", None), name
        assert "failed:bank_reference_match" in shadow[others[name]]["reasons"], name
    # The fact passes for these two, so the policy says tier 1; the playbook's own checks stop the agent.
    assert shadow[lines["period_done"]]["evidence"]["notActed"] == playbook.PERIOD_COMPLETED
    assert shadow[lines["hand_made"]]["evidence"]["notActed"] == playbook.EXACT_RULE_NOT_MET
    with connect() as db:
        assert all(report.ok for report in ledger.verify_company(db, tenant))


def test_the_confirmation_shows_in_activity_and_a_person_undoes_it(company, agents_on):
    connect, tenant, _, _, request = company
    _rec, lines = _seed(company)
    _switch_on(company)
    playbook.process(tenant, connect=connect)
    row, = _rows(connect, tenant, "live")

    items = ok(request("GET", "/api/agents/actions", "accountant", params={"status": "executed"}))["items"]
    shown, = [item for item in items if item["id"] == str(row["id"])]
    assert (shown["mode"], shown["status"], shown["lane"], shown["tier"]) == ("live", "executed", LANE, "tier1")
    assert shown["undo"] == "Reverse the match with a reason" and shown["canDecide"] is False
    assert shown["proposedBy"]["role"] == "agent" and shown["subject"]["type"] == "reconciliation_candidate"
    detail = ok(request("GET", f"/api/agents/actions/{row['id']}", "accountant"))
    assert [event["type"] for event in detail["events"]] == ["executed"]
    assert detail["events"][0]["detail"]["result"]["decision"] == "confirmed"

    # The undo: the existing reverse-match decision, by an accountant, with a reason.
    candidate_id = row["subject_id"]
    ok(request("POST", f"/api/bank/reconciliation/candidates/{candidate_id}/decision", "accountant",
               json={"candidateId": candidate_id, "decision": "reversed",
                     "reason": "SAMPLE the agent picked the wrong bill", "expectedRevision": 1}),
       201)
    with connect() as db:
        allocations = db.execute("""SELECT a.status FROM settlement_allocations a JOIN settlements s
            ON s.id=a.settlement_id WHERE s.source_type='bank_import' AND s.source_id=%s ORDER BY a.created_at""",
                                 (lines["exact"],)).fetchall()
    assert [a["status"] for a in allocations] == ["active", "reversed"]
    assert _line_state(connect, tenant)[lines["exact"]] != "matched"

    # The agent never confirms a line again once it had its proposal: the line waits for a person.
    again = playbook.process(tenant, connect=connect)
    assert again["confirmed"] == 0
    assert len(_rows(connect, tenant, "live")) == 1
    assert lines["exact"] not in {r["subject_id"] for r in _rows(connect, tenant, "shadow")}


# ------------------------------------------------------------------------------------------------ nothing confirmed

def _pause(company, key):
    connect, tenant, users, _, _ = company
    with connect() as db:
        policy_store.pause(db, users["admin"], tenant, key, "SAMPLE pause for the test")


@pytest.mark.parametrize("stop, reason", [
    ("lane_off", "failed:lane_on:off"),
    ("agent_paused", policy.STOP_AGENT),
    ("company_stopped", policy.STOP_COMPANY),
    ("lane_paused", "failed:lane_on:paused"),
])
def test_with_the_lane_off_or_a_stop_nothing_is_confirmed(company, agents_on, stop, reason):
    connect, tenant, _, _, _ = company
    _rec, lines = _seed(company)
    if stop != "lane_off":
        _switch_on(company)
        _pause(company, {"agent_paused": policy_store.stop_key("agent", "bank"),
                         "company_stopped": policy_store.stop_key("company"),
                         "lane_paused": policy_store.stop_key("lane", LANE)}[stop])
    before, lines_before = _counts(connect, tenant), _line_state(connect, tenant)
    outcome = playbook.process(tenant, connect=connect)
    assert (outcome["confirmed"], outcome["failed"]) == (0, 0)
    assert _rows(connect, tenant, "live") == []
    assert _counts(connect, tenant) == before and _line_state(connect, tenant) == lines_before
    exact = next(r for r in _rows(connect, tenant, "shadow") if r["subject_id"] == lines["exact"])
    assert exact["tier"] == "tier3" and reason in exact["reasons"]


def test_with_agents_off_the_live_lane_runs_nothing(company, database, monkeypatch):
    connect, tenant, _, _, _ = company
    monkeypatch.delenv("AGENTS", raising=False)
    monkeypatch.setattr(playbook, "_connect", database)
    _seed(company)
    _switch_on(company)
    before = _counts(connect, tenant)
    with connect() as db:
        assert playbook.queue(db, tenant) is False
    assert playbook.run({"tenant_id": tenant})["skipped"] == "agents_off"
    assert _rows(connect, tenant, "live") == _rows(connect, tenant, "shadow") == []
    assert _counts(connect, tenant) == before


def test_the_shadow_guard_stands_while_the_lane_is_live(company, agents_on):
    """A person can neither approve nor reject a shadow proposal, even one the policy would have let through."""
    connect, tenant, users, _, _ = company
    _rec, lines = _seed(company)
    _switch_on(company)
    playbook.process(tenant, connect=connect)
    row = next(r for r in _rows(connect, tenant, "shadow") if r["subject_id"] == lines["hand_made"])
    assert row["tier"] == "tier1" and row["evidence"]["notActed"] == playbook.EXACT_RULE_NOT_MET
    for person, decision in ((users["admin"], "approved"), (users["accountant"], "rejected")):
        with pytest.raises(runner.RunnerRefusal) as caught, connect() as db:
            runner.decide(db, dict(person), row["id"], decision, "SAMPLE reason")
        assert (caught.value.code, caught.value.why) == ("AGENT_ACTION_SHADOW", "mode:shadow")
    with connect() as db, pytest.raises(runner.RunnerRefusal) as caught:
        runner.execute_as_agent(db, ensure_agent_users(db, tenant)["bank"], row["id"])
    assert caught.value.code == "AGENT_ACTION_NO_POLICY"
    assert _events(connect, row["id"]) == []


# ------------------------------------------------------------------------------------------------ the scenario set

@pytest.fixture
def admin_url():
    from services.admin.demo_company import _remote_destination
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("Scenario tests require a disposable loopback PostgreSQL database")
    return url


def test_the_scenario_set_has_zero_wrong_confirmations(admin_url, tmp_path, monkeypatch):
    """AG-13's seeded uat co4 books: every open line, with the lane live. Each confirmation must be the bill the
    world says the line pays by its printed reference (``cases.exact_reference``), and nothing else is confirmed."""
    from evaluation.agents import runner as scenarios
    from evaluation.agents.cases import exact_reference

    name, _world, book, chosen = scenarios.seed(admin_url, "uat", ["co4"], tmp_path)
    url = scenarios._url(admin_url, name)

    @contextmanager
    def connect():
        with psycopg.connect(url, row_factory=dict_row) as db:
            yield db

    try:
        co = scenarios.Company(connect, None, book, chosen[0], tmp_path)
        monkeypatch.setenv("AGENTS", "on")
        with connect() as db, proven():
            settings = policy_store.snapshot(db, co.tenant)["settings"]
            policy_store.set_lane(db, co.admin, co.tenant, LANE, "live",
                                  confirm=policy.lane_figures(lane_registry.registry()[LANE], settings))
        while playbook.process(co.tenant, connect=connect)["remaining"]:
            pass
        known = {}
        for item_id, line in co.lines.items():
            right = exact_reference(line, co.documents)
            try:
                known[co.line_id(item_id)] = co.record_for(right) if right else None
            except scenarios.ReplayError:
                continue  # a line the seed matched or did not import as one row is not open for the agent
        with connect() as db:
            confirmed = db.execute("""SELECT c.bank_transaction_id::text AS line, c.record_id::text AS record,
                    e.event_type
                FROM agent_actions a JOIN agent_action_events e ON e.action_id=a.id AND e.tenant_id=a.tenant_id
                JOIN reconciliation_candidates c ON c.id::text=a.subject_id AND c.tenant_id=a.tenant_id
                WHERE a.tenant_id=%s AND a.mode='live' AND a.agent_key='bank'""", (co.tenant,)).fetchall()
        wrong = [row for row in confirmed if row["event_type"] == "executed" and known.get(row["line"]) != row["record"]]
        assert wrong == []
        assert all(row["event_type"] == "executed" for row in confirmed)
        print(f"AG-15 scenario set (uat co4): {len(confirmed)} confirmed, 0 wrong; "
              f"{sum(1 for v in known.values() if v)} lines with a known exact answer")
    finally:
        scenarios._drop(admin_url, name)
