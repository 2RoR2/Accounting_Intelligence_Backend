"""AG-16: a known supplier's bill submitted, approved and posted by agents (docs/specs/AG-16.md).

Uses the D5-D7 books and the synthetic bills of ``test_agent_bill_prepare_postgres.py`` (TEST_DATABASE_URL): one
company per test. The ``bill.known_supplier`` lane is live only inside these tests, switched on by the company's local
admin at the current figures. The numbers in the section titles are those of the spec's test list.
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

import dataclasses
import json
import re
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

import main  # noqa: F401  (first: it registers the routes, and a route module imported before it is left out)
from services.agents import (
    batches,
    dispatcher,
    ledger,
    levels,
    policy,
    policy_store,
    runner,
)
from services.agents import lanes as lane_registry
from services.agents.actions import documents as document_actions
from services.agents.facts import controls
from services.agents.facts import levels as level_facts
from services.agents.jobs import batch_prepare, outcomes
from services.agents.lanes import Lane, bank_payment, bill_known_supplier, bill_prepare
from services.agents.playbooks import bank_payments, bills
from services.agents.principals import ensure_agent_users
from services.agents.registry import Registry, default_registry
from services.controls import payee_accounts, payee_check
from services.insights import fraud
from services.routes.agents import batches as batches_route
from services.routes.agents import platform_hold
from tests.integration import test_agent_bill_prepare_postgres as prepared_bills
from tests.integration.lane_evidence import proven
from tests.integration.test_agent_bill_prepare_postgres import (  # noqa: F401  (pytest fixtures)
    SUPPLIER,
    _bill,
    _one,
    _propose,
    _rows,
    _status,
    books,
    company,
    database,
)
from tests.integration.test_uat_d5_d7_postgres import (
    insert_bank_line,
    insert_document,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults

KNOWN, PREPARE = bill_known_supplier.NAME, bill_prepare.NAME
SUBMIT, APPROVE, POST = "document.submit_for_review", "document.approve_under_policy", "document.post_bill"
STEPS = (SUBMIT, APPROVE, POST)
BY = {SUBMIT: "bills", APPROVE: "controls", POST: "bills"}


# ------------------------------------------------------------------------------------------------ the books

def _vendor(books, name=SUPPLIER):
    return str(_one(books, "SELECT id FROM vendors WHERE tenant_id=%s AND vendor_name=%s", books["tenant"], name)["id"])


def _agents(books):
    with books["connect"]() as db:
        return ensure_agent_users(db, books["tenant"])


def _trust(books, name=SUPPLIER, *, account="5000", count=3, agreed=True, days_ago=2):
    """Outcomes as the nightly job records them, then the level worked out by the nightly job's own code. The bills
    post to ``account``, which is also the supplier's default, so the agent proposes it."""
    vendor, when = _vendor(books, name), datetime.now(UTC) - timedelta(days=days_ago)
    with books["connect"]() as db:
        agents = ensure_agent_users(db, books["tenant"])
        account_id = str(db.execute("SELECT id FROM ledger_accounts WHERE tenant_id=%s AND code=%s",
                                    (books["tenant"], account)).fetchone()["id"])
        db.execute("UPDATE vendors SET default_expense_account_id=%s WHERE id=%s", (account_id, vendor))
        for number in range(count):
            row = ledger.append_action(db, agents["bills"], action=bills.ACTION, effect_class="draft", tier="tier3",
                                       mode="shadow", subject=("document", f"earlier-{number}"), proposal={})
            ledger.append_event(db, agents["controls"], action_id=row["id"], event_type="outcome_recorded", detail={
                "counted": True, "evidence": "live", "vendorId": vendor, "agreed": agreed, "accountId": account_id,
                "decidedAt": (when + timedelta(minutes=number)).isoformat()})
        levels.refresh(db, books["tenant"])
        return levels.current(db, books["tenant"], vendor)


def _account_on_file(books, name=SUPPLIER, account=prepared_bills.ACCOUNT):
    """An earlier approved bill of the supplier, with the account that its approval stored (FIXES-18E)."""
    with books["connect"]() as db:
        document = insert_document(db, books["accountant"], status="validated")
        payee_accounts.store(db, books["admin_user"], document, 1, payee_accounts.Reading(
            payee_accounts.supplier_key(name), fraud.digits_only(account), payee_accounts.FIELD))
    return str(document)


def _go_live(books, *names, **settings):
    """The lanes live, confirmed by the local admin at the current figures and with the readers in use."""
    with books["connect"]() as db, proven():
        if settings:
            policy_store.save_settings(db, books["admin_user"], books["tenant"], settings, note="test")
        now = policy_store.snapshot(db, books["tenant"])["settings"]
        for name in names:
            policy_store.set_lane(db, books["admin_user"], books["tenant"], name, "live",
                                  confirm=policy.lane_figures(lane_registry.registry()[name], now))


@pytest.fixture
def trusted(books):
    """A supplier at level 1 with its bank account on file, one reader in use, no lane live yet."""
    _bill(books)
    _account_on_file(books)
    assert _trust(books)["level"] == levels.QUALIFIED
    return books


@pytest.fixture
def known(trusted):
    """Only this package's lane is live."""
    _go_live(trusted, KNOWN)
    return trusted


@pytest.fixture
def both(trusted):
    _go_live(trusted, PREPARE, KNOWN)
    return trusted


# ------------------------------------------------------------------------------------------------ the chain by hand

def _run_row(db, books, agent):
    return db.execute("""INSERT INTO agent_runs(tenant_id,agent_key,agent_user_id,trigger_kind,mode,status,finished_at)
        VALUES (%s,'bills',%s,'scan','live','succeeded',clock_timestamp()) RETURNING id""",
                      (books["tenant"], agent["id"])).fetchone()["id"]


def _journal(books, document, revision=1):
    with books["connect"]() as db:
        found = bills._eligible(db, books["tenant"], document, revision)
        return bills.build(db, books["tenant"], found, policy_store.snapshot(db, books["tenant"]))["journal"]


def _chain(books, document, journal, *, lane=KNOWN, steps=STEPS, changes=None):
    """The rows the playbook stores for one bill, written by hand, committed and not carried out. ``changes`` changes
    one step's row. Returns the rows by action."""
    with books["connect"]() as db:
        agents, snap = ensure_agent_users(db, books["tenant"]), policy_store.snapshot(db, books["tenant"])
        run, out = _run_row(db, books, agents["bills"]), {}
        for name in steps:
            posting = name == POST
            row = {"by": BY[name], "action": name, "effect_class": "ledger" if posting else "status",
                   "tier": "tier2" if posting else "tier1", "mode": "live", "subject": ("document", document),
                   "arguments": {"documentId": document,
                                 **({"accountId": journal["lines"][0]["accountId"]} if posting
                                    else {"expectedContentRevision": 1})},
                   "proposal": {"documentId": document, "journalDate": journal["journalDate"],
                                "lines": journal["lines"]} if posting else None,
                   "plan_hash": journal["planHash"] if posting else None, "lane": lane,
                   "lane_owner_id": books["admin_user"]["id"], "reasons": ["synthetic decision"],
                   "policy": {"id": snap["id"], "version": snap["version"]}, "run_id": run,
                   **(changes or {}).get(name, {})}
            by = row.pop("by")
            out[name] = ledger.append_action(db, agents[by], **row)
        return out


def _carry_out(books, row):
    with books["connect"]() as db:
        return runner.execute_as_agent(db, _agents(books)[row["agent_key"]], row["id"])


def _refused(books, row, code="AGENT_ACTION_NO_POLICY"):
    with pytest.raises(runner.RunnerRefusal) as caught:
        _carry_out(books, row)
    assert caught.value.code == code, caught.value.why
    assert _one(books, "SELECT count(*) AS n FROM agent_action_events WHERE action_id=%s", row["id"])["n"] == 0
    return caught.value.why


def _submitted_by_a_person(books, document):
    sent = books["request"]("POST", f"/api/documents/{document}/review", "accountant",
                            json={"decision": "submitted", "note": "checked", "expectedContentRevision": 1})
    assert sent.status_code == 200, sent.text[:300]


def _ready_for(books, step):
    """A bill the covered ``step`` can run on, its journal, and the status it has before the step."""
    document, _revision = _bill(books)
    journal = _journal(books, document)
    if step == APPROVE:
        _submitted_by_a_person(books, document)
    return document, journal, _status(books, document)


# ------------------------------------------------------------------------------------------------ 5. a covered step

def test_the_three_rows_of_one_bill_run_in_order_each_by_its_own_agent(known):
    document, _revision = _bill(known)
    rows, agents = _chain(known, document, _journal(known, document)), _agents(known)
    assert [_carry_out(known, rows[name]).status for name in STEPS] == ["executed"] * 3
    found = _one(known, """SELECT s.submitted_by, r.reviewed_by, j.posted_by, j.status FROM review_submissions s
        JOIN review_decisions r ON r.submission_id=s.id JOIN journal_headers j ON j.source_id=s.document_id
        WHERE s.document_id=%s""", document)
    assert found == {"submitted_by": agents["bills"]["id"], "reviewed_by": agents["controls"]["id"],
                     "posted_by": agents["bills"]["id"], "status": "posted"}


@pytest.mark.parametrize("step", [SUBMIT, APPROVE])
def test_a_covered_step_alone_runs_nothing(known, step):
    document, journal, before = _ready_for(known, step)
    alone = _chain(known, document, journal, steps=(step,))[step]
    assert _refused(known, alone) == "covered:no_posting"
    assert _status(known, document) == before


@pytest.mark.parametrize("step, by", [(APPROVE, "bills"), (SUBMIT, "controls"), (APPROVE, "bank")])
def test_a_covered_step_is_carried_out_by_the_agent_the_lane_names(known, step, by):
    document, journal, before = _ready_for(known, step)
    rows = _chain(known, document, journal, changes={step: {"by": by}})
    assert _refused(known, rows[step]) == f"covered:agent:{by}"
    assert _status(known, document) == before


def _older_policy(books):
    return _one(books, """SELECT id, version FROM autonomy_policies WHERE tenant_id=%s ORDER BY version LIMIT 1""",
                books["tenant"])


@pytest.mark.parametrize("case", ["another_bill", "another_run", "no_run", "another_lane", "another_policy_version",
                                  "another_owner", "shadow", "tier1", "a_persons_row", "arguments_of_another_bill"])
@pytest.mark.parametrize("step", [SUBMIT, APPROVE])
def test_a_covered_step_needs_its_own_posting_beside_it(both, step, case):
    """The posting differs from the step's own in one thing only; the unchanged pair runs (the control)."""
    document, journal, before = _ready_for(both, step)
    other, _revision = _bill(both)
    agents = _agents(both)
    with both["connect"]() as db:
        another_run = _run_row(db, both, agents["bills"])
        colleague = db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
            VALUES (%s,'Second Admin',%s,'local_admin','active') RETURNING *""",
                               (both["tenant"], f"second.{both['tenant']}@example.test")).fetchone()
    changed = {
        "another_bill": {"subject": ("document", other), "arguments": {"documentId": other}},
        "another_run": {"run_id": another_run},
        "another_lane": {"lane": PREPARE},
        "another_policy_version": {"policy": _older_policy(both)},
        "another_owner": {"lane_owner_id": colleague["id"]},
        "shadow": {"mode": "shadow"},
        "tier1": {"tier": "tier1"},
        "arguments_of_another_bill": {"arguments": {"documentId": other}},
    }
    changes = {POST: changed.get(case, {})}
    if case == "no_run":
        changes = {name: {"run_id": None} for name in STEPS}
    rows = _chain(both, document, journal, changes=changes, steps=(step,) if case == "a_persons_row" else STEPS)
    if case == "a_persons_row":
        good = _chain(both, document, journal, steps=(POST,))[POST]
        with both["connect"]() as db:
            ledger.append_action(db, both["admin_user"], action=POST, effect_class="ledger", tier="tier2",
                                 subject=("document", document), arguments=good["arguments"], proposal=good["proposal"],
                                 lane=KNOWN, lane_owner_id=both["admin_user"]["id"], plan_hash=good["plan_hash"],
                                 policy={"id": good["policy_id"], "version": good["policy_version"]},
                                 run_id=rows[step]["run_id"])
    assert _refused(both, rows[step]) == "covered:no_posting"
    assert _status(both, document) == before
    assert _carry_out(both, _chain(both, document, journal)[step]).status == "executed"


@pytest.mark.parametrize("event", ["executed", "failed", "rejected", "approved"])
def test_a_posting_that_is_already_decided_covers_nothing(known, event):
    document, _revision = _bill(known)
    rows = _chain(known, document, _journal(known, document))
    with known["connect"]() as db:
        ledger.append_event(db, known["admin_user"], action_id=rows[POST]["id"], event_type=event)
    assert _refused(known, rows[SUBMIT]) == "covered:no_posting"
    assert _status(known, document) == "extracted"


@pytest.mark.parametrize("lane, action", [(PREPARE, APPROVE), (PREPARE, POST), (KNOWN, "document.approve_and_post")])
def test_a_row_runs_only_in_a_lane_for_its_action(both, lane, action):
    """Before AG-16 the runner did not compare them: an approval logged in ``bill.prepare`` would have run."""
    document, journal, before = _ready_for(both, APPROVE)
    changes = {POST: {"action": action}} if action not in STEPS else {}
    row = _chain(both, document, journal, lane=lane, steps=(action if action in STEPS else POST,), changes=changes)
    assert _refused(both, next(iter(row.values()))) == f"lane:{lane} action:{action}"
    assert _status(both, document) == before


# ------------------------------------------------------------------------------------------------ 5. its own subject

@pytest.mark.parametrize("step", STEPS)
def test_an_agents_row_acts_only_on_its_own_subject(known, step):
    """Filed under one bill, with the arguments of another."""
    document, journal, _before = _ready_for(known, APPROVE if step == APPROVE else SUBMIT)
    filed, _revision = _bill(known)
    row = _chain(known, document, journal, changes={name: {"subject": ("document", filed)} for name in STEPS})[step]
    before = _status(known, document), _status(known, filed)
    # A covered step finds that its posting is not for its bill; the posting is refused for itself.
    _refused(known, row, "AGENT_ACTION_SUBJECT" if step == POST else "AGENT_ACTION_NO_POLICY")
    assert (_status(known, document), _status(known, filed)) == before


def test_a_person_cannot_approve_a_row_filed_under_another_bill(books):
    document, revision = _bill(books)
    filed, _revision = _bill(books)
    _submitted_by_a_person(books, document)
    with books["connect"]() as db:
        bot = ensure_agent_users(db, books["tenant"])["bills"]
        action = default_registry().action(bill_prepare.APPROVAL)
        args = {"documentId": document, "expectedContentRevision": revision, "accountId": None}
        proposal, plan_hash = action.plan(db, bot, action.args(**args))
        row = ledger.append_action(db, bot, action=action.name, effect_class="ledger", tier="tier3",
                                   subject=("document", filed), arguments=args, proposal=proposal, plan_hash=plan_hash)
    with books["connect"]() as db, pytest.raises(runner.RunnerRefusal) as refused:
        runner.decide(db, books["admin_user"], row["id"], "approved")
    assert refused.value.code == "AGENT_ACTION_SUBJECT"
    assert (_status(books, document), _status(books, filed)) == ("in_review", "extracted")


# ------------------------------------------------------------------------------------------------ races

class _Beside:
    """``work()`` in a thread; ``done()`` returns what it returned or raises what it raised."""

    def __init__(self, work):
        self.work, self.result, self.error = work, None, None
        self.thread = threading.Thread(target=self._call, daemon=True)
        self.thread.start()

    def _call(self):
        try:
            self.result = self.work()
        except BaseException as exc:  # noqa: BLE001 - handed to the test
            self.error = exc

    def done(self):
        self.thread.join(20)
        assert not self.thread.is_alive(), "the other connection is still waiting"
        if self.error:
            raise self.error
        return self.result


def _until_waiting(books, pid, beside, timeout=10.0):
    """Until the backend ``pid`` waits for a lock. Read from ``pg_locks``, never guessed with a sleep."""
    end = time.monotonic() + timeout
    while time.monotonic() < end and beside.thread.is_alive():
        if _one(books, "SELECT 1 FROM pg_locks WHERE pid=%s AND NOT granted", pid):
            return
        time.sleep(0.01)
    raise AssertionError(f"it did not wait for a lock: {beside.result} {beside.error!r}")


def _begun(db):
    """Begin the caller's transaction, so that its locks last until the test commits."""
    db.execute("SELECT 1")
    return db


def _posted_by_hand(books):
    """One bill posted through the lane by the three rows. Returns (document, the posting row, its journal)."""
    document, _revision = _bill(books)
    rows = _chain(books, document, _journal(books, document))
    done = [_carry_out(books, rows[name]) for name in STEPS]
    assert [item.status for item in done] == ["executed"] * 3
    return document, rows[POST], done[-1].result["journalId"]


def _reverse(books, journal):
    """A local admin reverses the journal in the ledger, which pauses nothing by itself."""
    with books["connect"]() as db:
        document_actions.reverse_posting(db, books["admin_user"], journal, "synthetic mistake")


def _paused(books):
    found = _one(books, "SELECT paused FROM agent_lane_state WHERE tenant_id=%s AND lane=%s", books["tenant"], KNOWN)
    return bool(found and found["paused"])


def _run_all(db, books, rows):
    agents = _agents(books)
    return [runner.execute_as_agent(db, agents[rows[name]["agent_key"]], rows[name]["id"]).status for name in STEPS]


@pytest.fixture
def one_reversal_short(known, monkeypatch):
    """Two journals of the lane are reversed and the pause that must follow has not been made yet; a third bill is
    decided and waits to run. ``preparing``: the two callers that make the pause, each on a connection of the test's."""
    monkeypatch.setattr(dispatcher, "enabled", lambda: True)
    for _ in range(2):
        _reverse(known, _posted_by_hand(known)[2])
    document, _revision = _bill(known)
    known["third"] = document, _chain(known, document, _journal(known, document))
    assert not _paused(known)
    return known


def _prepare_by(books, monkeypatch, caller, db):
    """``batches.prepare`` through the nightly job or a person's request, on the connection ``db``."""
    @contextmanager
    def on_this_connection():
        yield db
    if caller == "job":
        monkeypatch.setattr(batch_prepare, "_connect", on_this_connection)
        return batch_prepare.run({"tenant_id": books["tenant"]})
    monkeypatch.setattr(batches_route, "connect", on_this_connection)
    answer = books["request"]("POST", "/api/agents/batches/prepare", "admin")
    assert answer.status_code == 200, answer.text[:300]
    return answer.json()


# ------------------------------------------------------------------------------------------------ 12. a lane's pause

@pytest.mark.parametrize("caller", ["job", "person"])
def test_the_pause_after_two_reversals_waits_for_a_bill_in_progress(one_reversal_short, monkeypatch, caller):
    books, (document, rows) = one_reversal_short, one_reversal_short["third"]
    with books["connect"]() as running, books["connect"]() as pausing:
        assert _run_all(_begun(running), books, rows) == ["executed"] * 3
        pause = _Beside(lambda: _prepare_by(books, monkeypatch, caller, _begun(pausing)))
        _until_waiting(books, pausing.info.backend_pid, pause)
        assert not _paused(books)
        running.commit()
        pause.done()
        pausing.commit()
    assert _paused(books)
    assert _one(books, "SELECT count(*) AS n FROM journal_headers WHERE source_id=%s", document)["n"] == 1


@pytest.mark.parametrize("caller", ["job", "person"])
def test_a_bill_that_comes_after_the_pause_is_refused(one_reversal_short, monkeypatch, caller):
    """The pause is made and not committed when the run starts: the run waits, reads it and is refused."""
    books, (document, rows) = one_reversal_short, one_reversal_short["third"]
    with books["connect"]() as pausing, books["connect"]() as running:
        _prepare_by(books, monkeypatch, caller, _begun(pausing))
        run = _Beside(lambda: _run_all(_begun(running), books, rows))
        _until_waiting(books, running.info.backend_pid, run)
        pausing.commit()
        with pytest.raises(runner.RunnerRefusal) as refused:
            run.done()
        running.rollback()
    assert (refused.value.code, refused.value.why) == ("AGENT_ACTION_STOPPED", "stop:lane_paused")
    assert _status(books, document) == "extracted"


def test_an_approved_reversal_waits_for_a_bill_in_progress(known):
    """Safe before AG-16 too: the approval's own event takes the log's lock before the pause."""
    _reverse(known, _posted_by_hand(known)[2])
    _document, posting, journal = _posted_by_hand(known)
    with known["connect"]() as db:
        ask = runner.propose(db, ensure_agent_users(db, known["tenant"])["controls"], "journal.reverse",
                             {"journalId": journal, "flaggedActionId": str(posting["id"]), "reason": "synthetic"})
    third, _revision = _bill(known)
    rows = _chain(known, third, _journal(known, third))
    with known["connect"]() as running, known["connect"]() as approving:
        assert _run_all(_begun(running), known, rows) == ["executed"] * 3
        approval = _Beside(lambda: runner.decide(_begun(approving), known["admin_user"], ask["id"], "approved"))
        _until_waiting(known, approving.info.backend_pid, approval)
        running.commit()
        assert approval.done().result["lanePaused"] is True
        approving.commit()
    assert _paused(known)


# ------------------------------------------------------------------------------------------------ 13. a proposal

def test_a_proposal_and_a_run_on_one_bill_do_not_wait_for_each_other(known):
    """The proposal has worked out its plan, so it holds the bill's row, when a run on the same bill starts. Before
    AG-16 the run held the log's lock by then and PostgreSQL ended one of them."""
    document, journal, _before = _ready_for(known, APPROVE)
    approve = _chain(known, document, journal)[APPROVE]
    shipped, agents, started = default_registry(), _agents(known), []
    with known["connect"]() as proposing, known["connect"]() as running:
        def plan(db, actor, args):
            found = shipped.action(bill_prepare.APPROVAL).plan(db, actor, args)
            started.append(_Beside(lambda: runner.execute_as_agent(running, agents["controls"], approve["id"])))
            _until_waiting(known, running.info.backend_pid, started[0])
            return found
        registry = Registry(dict(shipped.actions), dict(shipped.facts))
        registry.actions[bill_prepare.APPROVAL] = dataclasses.replace(shipped.action(bill_prepare.APPROVAL), plan=plan)
        ask = runner.propose(_begun(proposing), agents["bills"], bill_prepare.APPROVAL,
                             {"documentId": document, "expectedContentRevision": 1}, registry=registry)
        proposing.commit()
        assert ask["tier"] == "tier3"
        assert started[0].done().status == "executed"
    assert _status(known, document) == "validated"


# ------------------------------------------------------------------------------------------------ 8. step-downs

OTHER = "Synthetic Paper Sdn Bhd"


def _fact(books, document, account="5000"):
    with books["connect"]() as db:
        account_id = str(db.execute("SELECT id FROM ledger_accounts WHERE tenant_id=%s AND code=%s",
                                    (books["tenant"], account)).fetchone()["id"])
        return level_facts.result(db, books["tenant"], {"documentId": document, "accountId": account_id})


def _tonight(books, name=SUPPLIER):
    """The level the nightly job would store now."""
    with books["connect"]() as db:
        return levels.compute(db, books["tenant"])[_vendor(books, name)]


def _edited(books, name=SUPPLIER):
    """What the contacts route writes when a person edits a supplier."""
    with books["connect"]() as db:
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,'admin','local_admin','contact.supplier_updated','vendors',%s)""",
                   (books["tenant"], books["admin_user"]["id"], json.dumps({"id": _vendor(books, name)})))


def _payment(books, *names, poster="bank", undone=False, later=()):
    """One bank line paid to a bill of each supplier in ``names``: the settlement, its allocations, the journal and the
    agent's action, written as the bank routes and the runner write them. A bill of each supplier in ``later`` is
    allocated after the journal. Returns (the action's id, the journal's id)."""
    connect, tenant, users, accounts, _request = books["company"]
    line = insert_bank_line(books["company"], amount="100.00")
    with connect() as db:
        agents = ensure_agent_users(db, tenant)
        by = agents[poster] if poster in agents else books[poster]
        settlement = db.execute("""INSERT INTO settlements(tenant_id,settlement_ref,settlement_date,direction,amount,
            currency,source_type,source_id,created_by) VALUES (%s,%s,'2026-08-31','money_out','100.00','MYR',
            'bank_import',%s,%s) RETURNING id""", (tenant, uuid4().hex, line, users["admin"]["id"])).fetchone()["id"]

    def allocate(name):
        with connect() as db:
            record = insert_record(db, users, supplier_name=name, vendor_id=_vendor(books, name))
            return db.execute("""INSERT INTO settlement_allocations(tenant_id,settlement_id,record_id,amount,created_by)
                VALUES (%s,%s,%s,'10.00',%s) RETURNING id,record_id""",
                              (tenant, settlement, record, users["admin"]["id"])).fetchone()
    made = [allocate(name) for name in names]
    with connect() as db:
        period = db.execute("SELECT id FROM accounting_periods WHERE tenant_id=%s AND period_code='2026-08'",
                            (tenant,)).fetchone()["id"]
        journal = str(db.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,
            source_id,status,journal_date,description,posted_by,posted_at) VALUES (%s,%s,%s,'settlement',%s,'posted',
            '2026-08-31','AG-16 payment',%s,clock_timestamp()) RETURNING id""",
                                 (tenant, period, uuid4().hex, settlement, by["id"])).fetchone()["id"])
        for number, (code, debit, credit) in enumerate((("2000", 100, 0), ("5000", 0, 100)), 1):
            db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,account_id,line_number,debit,credit)
                VALUES (%s,%s,%s,%s,%s,%s)""", (tenant, journal, accounts[code], number, debit, credit))
        action = ledger.append_action(db, agents["bank"], action="bank.post_matched_payment", effect_class="ledger",
                                      tier="tier2", mode="live", subject=("bank_transaction", line),
                                      arguments={"bankTransactionId": line})
        ledger.append_event(db, agents["bank"], action_id=action["id"], event_type="executed",
                            detail={"result": {"journalId": journal}})
    for name in later:
        allocate(name)
    if undone:
        with connect() as db:
            for row in made:
                db.execute("""INSERT INTO settlement_allocations(tenant_id,settlement_id,record_id,amount,status,
                    created_by,reversed_at,reversal_reason,reverses_allocation_id)
                    VALUES (%s,%s,%s,'10.00','reversed',%s,now(),'synthetic undo',%s)""",
                           (tenant, settlement, row["record_id"], users["admin"]["id"], row["id"]))
    return str(action["id"]), journal


def _flag(books, action, event="flagged"):
    with books["connect"]() as db:
        ledger.append_event(db, books["accountant"], action_id=action, event_type=event, reason="synthetic")


@pytest.fixture
def two_trusted(trusted, company):
    """Both suppliers at level 1."""
    trusted["company"] = company
    with trusted["connect"]() as db:
        db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,%s)", (trusted["tenant"], OTHER))
    assert _trust(trusted, OTHER)["level"] == levels.QUALIFIED
    _account_on_file(trusted, OTHER)
    return trusted


def _levels_now(books):
    """What the fact answers now, and what the nightly job would store, for both suppliers."""
    documents = {name: _bill(books, supplier=name)[0] for name in (SUPPLIER, OTHER)}
    found = {name: _fact(books, document)["passed"] for name, document in documents.items()}
    assert found == {name: _tonight(books, name)[0] == levels.QUALIFIED for name in documents}
    return found[SUPPLIER], found[OTHER]


def test_a_supplier_edited_today_loses_its_level_at_once(trusted):
    document, _revision = _bill(trusted)
    assert _fact(trusted, document)["passed"] is True
    _edited(trusted)
    found = _fact(trusted, document)
    assert found["codes"] == ["level_too_low"] and found["details"]["reason"].startswith("stepped_down:supplier_edited:")
    assert levels.QUALIFIED == _one(trusted, "SELECT level FROM agent_supplier_levels WHERE tenant_id=%s",
                                    trusted["tenant"])["level"]  # the fact reads; only the nightly job writes


def test_the_fresh_check_never_lifts_a_supplier(trusted):
    document, _revision = _bill(trusted)
    with trusted["connect"]() as db:
        db.execute("UPDATE agent_supplier_levels SET level=0, reason='synthetic' WHERE tenant_id=%s",
                   (trusted["tenant"],))
    assert _tonight(trusted)[0] == levels.QUALIFIED
    assert _fact(trusted, document)["codes"] == ["level_too_low"]


def test_step_downs_that_cannot_be_read_fail_the_fact(trusted, monkeypatch):
    document, _revision = _bill(trusted)

    def unreadable(db, reader):
        raise RuntimeError("synthetic: Fraud Shield cannot be read")
    monkeypatch.setattr(fraud, "load_documents", unreadable)
    assert _fact(trusted, document)["codes"] == ["check_unavailable"]


@pytest.mark.parametrize("undone", [False, True], ids=["match_kept", "match_undone"])
def test_a_reversed_agent_payment_steps_its_supplier_down(two_trusted, undone):
    _action, journal = _payment(two_trusted, SUPPLIER, undone=undone)
    assert _levels_now(two_trusted) == (True, True)
    _reverse(two_trusted, journal)
    assert _levels_now(two_trusted) == (False, True)
    assert _tonight(two_trusted)[1].startswith("stepped_down:agent_posting_reversed:")


@pytest.mark.parametrize("event", ["flagged", "undone"])
def test_an_agent_payment_a_person_flags_steps_all_its_suppliers_down(two_trusted, event):
    action, _journal_id = _payment(two_trusted, SUPPLIER, OTHER)
    assert _levels_now(two_trusted) == (True, True)
    _flag(two_trusted, action, event)
    assert _levels_now(two_trusted) == (False, False)
    assert _tonight(two_trusted)[1].startswith("stepped_down:agent_action_flagged:")


def test_only_the_suppliers_a_payment_covered_step_down(two_trusted):
    """A bill matched to the line after the journal was posted is not what the agent paid."""
    action, journal = _payment(two_trusted, SUPPLIER, later=(OTHER,))
    _flag(two_trusted, action)
    _reverse(two_trusted, journal)
    assert _levels_now(two_trusted) == (False, True)


def test_a_reversed_payment_a_person_posted_changes_no_level(two_trusted):
    _action, journal = _payment(two_trusted, SUPPLIER, poster="admin_user")
    _reverse(two_trusted, journal)
    assert _levels_now(two_trusted) == (True, True)


def test_a_flagged_bank_charge_changes_no_level(two_trusted):
    action, _journal_id = _payment(two_trusted)
    _flag(two_trusted, action)
    assert _levels_now(two_trusted) == (True, True)


# ------------------------------------------------------------------------------------------------ the lane at work

def _journals(books, document):
    with books["connect"]() as db:
        return db.execute("SELECT * FROM journal_headers WHERE source_id=%s ORDER BY created_at", (document,)).fetchall()


def _total(books, document):
    return Decimal(_one(books, """SELECT current_value FROM field_predictions WHERE document_id=%s AND
        field_key='total'""", document)["current_value"])


def _is_posted(books, document, done):
    """All three steps, each by its own agent under one policy version, and one balanced journal of the bill's total."""
    rows, agents = _rows(books, document), _agents(books)
    assert set(rows) == {bills.ACTION, *STEPS}, rows[bills.ACTION]["evidence"]
    assert done["posted"] is True and done["submitted"] is True
    assert [rows[name]["actor_id"] for name in STEPS] == [agents[BY[name]]["id"] for name in STEPS]
    assert [(rows[name]["tier"], rows[name]["mode"]) for name in STEPS] == [("tier1", "live")] * 2 + [("tier2", "live")]
    for column in ("run_id", "lane", "lane_owner_id", "policy_id", "policy_version"):
        assert len({rows[name][column] for name in STEPS}) == 1 and rows[POST][column] is not None
    [journal] = _journals(books, document)
    lines = _one(books, "SELECT sum(debit) AS debit, sum(credit) AS credit FROM journal_lines WHERE journal_id=%s",
                 journal["id"])
    assert lines["debit"] == lines["credit"] == _total(books, document)
    assert (journal["status"], journal["posted_by"]) == ("posted", agents["bills"]["id"])
    assert done["journalId"] == str(journal["id"])
    return rows


def _untouched(books, document, before="extracted"):
    """Only the shadow record: no live row, review, record or journal, and the bill waits for an accountant."""
    rows = _rows(books, document)
    assert set(rows) == {bills.ACTION} and _journals(books, document) == []
    assert _status(books, document) == before
    for table in ("review_submissions", "review_decisions", "standardised_records"):
        assert _one(books, f"SELECT count(*) AS n FROM {table} WHERE document_id=%s", document)["n"] == 0
    return rows[bills.ACTION]


def _asked(books, document, done):
    """AG-28's path: submitted in ``bill.prepare`` and waiting for one local admin; nothing of this lane is left."""
    rows = _rows(books, document)
    assert set(rows) == {bills.ACTION, SUBMIT, bill_prepare.APPROVAL} and "posted" not in done
    assert rows[SUBMIT]["lane"] == PREPARE and rows[bill_prepare.APPROVAL]["tier"] == "tier3"
    assert _status(books, document) == "in_review" and _journals(books, document) == []
    return rows


def _post_step(shadow):
    [step] = [step for step in shadow["proposal"]["steps"] if step["step"] == "post"]
    return step


def _failed(step):
    return {reason.split(":")[1] for reason in step["reasons"] if reason.startswith("failed:")}


# ------------------------------------------------------------------------------------------------ 1. an eligible bill

@pytest.mark.parametrize("lanes", ["known", "both"])
def test_a_known_suppliers_clean_bill_is_submitted_approved_and_posted(request, lanes):
    books = request.getfixturevalue(lanes)
    document, revision = _bill(books)
    done = _propose(books, document, revision)
    rows = _is_posted(books, document, done)
    shadow = rows[bills.ACTION]
    assert shadow["mode"] == "shadow" and shadow["evidence"]["acted"] == {
        "submitActionId": str(rows[SUBMIT]["id"]), "approveActionId": str(rows[APPROVE]["id"]),
        "postActionId": str(rows[POST]["id"]), "journalId": done["journalId"]}
    assert "notPosted" not in shadow["evidence"] and "notActed" not in shadow["evidence"]
    assert _one(books, "SELECT mode FROM agent_runs WHERE id=%s", rows[POST]["run_id"])["mode"] == "live"
    # What AG-26's caps read: the journal on the posting's row, and nothing on the two steps before it.
    assert rows[SUBMIT]["proposal"] is None and rows[APPROVE]["proposal"] is None
    stored = rows[POST]["proposal"]
    assert set(stored) == {"documentId", "journalDate", "lines"} and stored["documentId"] == document
    assert all(set(line) == {"accountId", "code", "name", "debit", "credit"} for line in stored["lines"])
    assert all(re.fullmatch(r"[0-9]{1,12}\.[0-9]{2}", line[side]) for line in stored["lines"]
               for side in ("debit", "credit"))
    assert sum(Decimal(line["debit"]) for line in stored["lines"]) == _total(books, document)
    assert rows[POST]["plan_hash"] == shadow["plan_hash"]
    assert "passed:supplier_level" in rows[POST]["reasons"]
    assert rows[APPROVE]["reasons"] == [f"covered_by:{POST}"]


def test_the_posted_bill_is_one_item_in_the_daily_batch(known):
    document, revision = _bill(known)
    _propose(known, document, revision)
    with known["connect"]() as db:
        [batch] = batches.prepare(db, known["tenant"], at=datetime.now(UTC) + timedelta(days=1))
    assert [entry["actionId"] for entry in batch["selection"]] == [str(_rows(known, document)[POST]["id"])]


# ------------------------------------------------------------------------------------------------ 2. once

def test_a_second_run_of_the_same_bill_posts_nothing(known):
    document, revision = _bill(known)
    done = _propose(known, document, revision)
    assert _propose(known, document, revision)["status"] in (bills.NOT_READY, bills.ALREADY_PROPOSED)
    _is_posted(known, document, done)


def test_two_workers_on_one_bill_post_one_journal(known):
    document, revision = _bill(known)
    with known["connect"]() as one, known["connect"]() as two:
        first = bills.propose(_begun(one), known["tenant"], document, revision)
        second = _Beside(lambda: bills.propose(_begun(two), known["tenant"], document, revision))
        _until_waiting(known, two.info.backend_pid, second)
        one.commit()
        assert second.done()["status"] in (bills.NOT_READY, bills.ALREADY_PROPOSED)
        two.commit()
    _is_posted(known, document, first)


@pytest.mark.parametrize("step", STEPS)
def test_a_crash_after_any_step_leaves_the_bill_untouched_and_the_next_run_posts_it(known, monkeypatch, step):
    document, revision = _bill(known)
    real = runner.execute_as_agent

    def crash(db, agent, action_id, **kwargs):
        done = real(db, agent, action_id, **kwargs)
        if done.action["action"] == step:
            raise RuntimeError("synthetic crash")
        return done
    with monkeypatch.context() as patch:
        patch.setattr(runner, "execute_as_agent", crash)
        with pytest.raises(RuntimeError):
            _propose(known, document, revision)
    assert _rows(known, document) == {} and _status(known, document) == "extracted"
    assert _journals(known, document) == []
    _is_posted(known, document, _propose(known, document, revision))


# ------------------------------------------------------------------------------------------------ 3. a failed fact

def _spoil(books, monkeypatch, case):
    """A clean bill of the trusted supplier with one thing wrong. Returns (document, revision, its status)."""
    options = {"unknown_supplier": {"supplier": "Nobody Listed Trading"}, "unverified": {"evidence": False},
               "bank_account_not_read": {"account": None},
               "picked": {"picked": True}}.get(case, {})
    with monkeypatch.context() as patch:
        if case == "new_reader":
            patch.setattr(prepared_bills, "READER", "another-reader/1")
        document, revision = _bill(books, **options)
    if case == "flagged":
        flag = {"code": "FS-SYNTHETIC", "severity": "high", "title": "Synthetic flag"}
        monkeypatch.setattr(controls, "_fraud", lambda *_args: {"flags": [flag], "acknowledgedCodes": []})
    with books["connect"]() as db:
        if case == "exception":
            db.execute("UPDATE documents SET status='exception' WHERE id=%s", (document,))
        elif case == "closed_period":
            db.execute("""UPDATE accounting_periods SET status='closed' WHERE tenant_id=%s AND period_code='2026-08'""",
                       (books["tenant"],))
        elif case == "level":
            db.execute("UPDATE agent_supplier_levels SET level=0, reason='synthetic' WHERE tenant_id=%s",
                       (books["tenant"],))
        elif case == "no_bank_account_on_file":  # as before the fill-in: earlier bills, nothing stored for them
            db.execute("UPDATE documents SET excluded_at=now(),excluded_reason='SAMPLE' WHERE tenant_id=%s AND id<>%s",
                       (books["tenant"], document))
        elif case == "account":  # the supplier's default moved, so the agent proposes another account than the 3 bills
            other = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
                VALUES (%s,'5100','Synthetic utilities','expense') RETURNING id""", (books["tenant"],)).fetchone()["id"]
            db.execute("UPDATE vendors SET default_expense_account_id=%s WHERE id=%s", (other, _vendor(books)))
    return document, revision, _status(books, document)


FOR_AN_ACCOUNTANT = {"unknown_supplier": {"supplier_known", "fields_verified", "supplier_level", "payee_account_same"},
                     "unverified": {"fields_verified"}, "exception": {"fields_verified"}, "flagged": {"no_flags"},
                     "picked": {"not_sampled"}, "closed_period": {"period_open"}, "new_reader": {"model_unchanged"}}
FOR_ONE_APPROVER = {"level": {"supplier_level"}, "account": {"supplier_level"},
                    "bank_account_not_read": {"payee_account_same"}, "no_bank_account_on_file": {"payee_account_same"}}


@pytest.mark.parametrize("case", FOR_AN_ACCOUNTANT)
def test_a_fact_both_lanes_need_sends_the_bill_to_an_accountant(both, monkeypatch, case):
    document, revision, before = _spoil(both, monkeypatch, case)
    assert "submitted" not in _propose(both, document, revision)
    step = _post_step(_untouched(both, document, before))
    assert step["tier"] == "tier3" and _failed(step) == FOR_AN_ACCOUNTANT[case], step["reasons"]


@pytest.mark.parametrize("case", FOR_ONE_APPROVER)
def test_a_fact_only_this_lane_needs_sends_the_bill_to_one_approver(both, monkeypatch, case):
    document, revision, _before = _spoil(both, monkeypatch, case)
    rows = _asked(both, document, _propose(both, document, revision))
    step = _post_step(rows[bills.ACTION])
    assert _failed(step) == FOR_ONE_APPROVER[case], step["reasons"]
    assert rows[bill_prepare.APPROVAL]["evidence"]["notPostedBecause"] == step["reasons"]
    assert "notPosted" not in rows[bills.ACTION]["evidence"]  # it was never tried


@pytest.mark.parametrize("case", FOR_ONE_APPROVER)
def test_without_the_one_approver_lane_the_bill_waits_for_an_accountant(known, monkeypatch, case):
    document, revision, before = _spoil(known, monkeypatch, case)
    assert "submitted" not in _propose(known, document, revision)
    assert _failed(_post_step(_untouched(known, document, before))) == FOR_ONE_APPROVER[case]


@pytest.mark.parametrize("over", ["0.00", "0.01"])
def test_the_amount_limit_holds_to_the_sen(trusted, over):
    document, revision = _bill(trusted)
    limit = _total(trusted, document) - Decimal(over)
    _go_live(trusted, PREPARE, KNOWN, amountLimit=str(limit), smallItemsLimit="10.00")
    done = _propose(trusted, document, revision)
    if over == "0.00":
        _is_posted(trusted, document, done)
    else:
        step = _post_step(_asked(trusted, document, done)[bills.ACTION])
        assert "failed:under_limit:over_lane_limit" in step["reasons"]


# ------------------------------------------------------------------------------------------------ the daily caps

def _used(books, at=None, lane=KNOWN):
    with books["connect"]() as db:
        return policy_store.usage(db, books["tenant"], at).get(lane, {"items": 0, "value": Decimal("0.00")})


def _two_bills(books):
    """Two bills ready to be posted, and the total of both."""
    pair = [_bill(books), _bill(books)]
    return pair, sum(_total(books, document) for document, _revision in pair)


def _both_at_once(books, pair):
    """Each bill in its own worker, at the same time. Returns which were posted."""
    start = threading.Barrier(2)

    def work(bill):
        start.wait(10)
        return _propose(books, *bill).get("posted") is True
    workers = [_Beside(lambda bill=bill: work(bill)) for bill in pair]
    return [worker.done() for worker in workers]


def test_a_bill_counts_once_with_the_amount_of_its_journal(known):
    document, revision = _bill(known)
    _is_posted(known, document, _propose(known, document, revision))
    expected = {"items": 1, "value": _total(known, document)}
    assert _used(known) == _used(known, lane="*posted") == expected


@pytest.mark.parametrize(("room", "posted"), [(1, 1), (2, 2)])
def test_two_workers_share_the_last_item(trusted, room, posted):
    pair, _sum = _two_bills(trusted)
    _go_live(trusted, KNOWN, dailyCapItems=room)
    assert sum(_both_at_once(trusted, pair)) == posted
    assert _used(trusted)["items"] == posted


@pytest.mark.parametrize(("short", "posted"), [("0.00", 2), ("0.01", 1)])
def test_two_workers_share_the_last_ringgit(trusted, short, posted):
    pair, both = _two_bills(trusted)
    _go_live(trusted, KNOWN, dailyCapValue=str(both - Decimal(short)))
    assert sum(_both_at_once(trusted, pair)) == posted


def test_a_bill_decided_within_the_cap_is_refused_when_another_used_it(trusted):
    """Two bills decided before either ran: the second one's first step is refused, so nothing of it is kept."""
    pair, _sum = _two_bills(trusted)
    _go_live(trusted, KNOWN, dailyCapItems=1)
    first, second = (_chain(trusted, document, _journal(trusted, document)) for document, _revision in pair)
    assert [_carry_out(trusted, first[step]).status for step in STEPS] == ["executed"] * 3
    assert _refused(trusted, second[SUBMIT], "AGENT_ACTION_DAILY_CAP") == "daily_items"
    assert _status(trusted, pair[1][0]) == "extracted" and _journals(trusted, pair[1][0]) == []


@pytest.mark.parametrize("why", ["stored_plan", "two_people"])
def test_what_refuses_the_posting_refuses_the_first_step(known, why):
    """AG-26 checks a posting's stored plan and the two-person amount as it runs. The submission is checked on the
    posting beside it, so the bill is not submitted either."""
    document, _revision = _bill(known)
    journal = _journal(known, document)
    changes = {}
    if why == "stored_plan":
        lines = [{**line, "debit": "1.00"} if Decimal(line["debit"]) else line for line in journal["lines"]]
        changes = {POST: {"proposal": {"documentId": document, "journalDate": journal["journalDate"], "lines": lines}}}
    rows = _chain(known, document, journal, changes=changes)
    if why == "two_people":
        with known["connect"]() as db:
            policy_store.set_two_people(db, known["admin_user"], known["tenant"], str(_total(known, document)), "test")
    assert _refused(known, rows[SUBMIT], "AGENT_ACTION_DAILY_CAP") == why
    assert _status(known, document) == "extracted"


@pytest.mark.parametrize(("short", "posted"), [("0.00", True), ("0.01", False)])
def test_a_bank_payment_uses_the_same_daily_total(trusted, short, posted):
    document, revision = _bill(trusted)
    _go_live(trusted, PREPARE, KNOWN, dailyCapValue=str(_total(trusted, document) + 100 - Decimal(short)))
    with trusted["connect"]() as db:
        ledger.append_action(db, ensure_agent_users(db, trusted["tenant"])["bank"], action="bank.post_matched_payment",
                             effect_class="ledger", tier="tier2", mode="live", lane="bank.synthetic",
                             subject=("bank_transaction", str(uuid4())), proposal={"bankLine": {"amount": "-100.00"}})
    done = _propose(trusted, document, revision)
    if posted:
        _is_posted(trusted, document, done)
    else:
        assert "failed:under_limit:daily_value" in _post_step(_asked(trusted, document, done)[bills.ACTION])["reasons"]


def test_the_caps_start_again_at_midnight_in_kuala_lumpur(known):
    document, revision = _bill(known)
    _propose(known, document, revision)
    kuala_lumpur = timezone(timedelta(hours=8))
    day = _rows(known, document)[POST]["created_at"].astimezone(kuala_lumpur)
    midnight = day.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    assert _used(known, midnight - timedelta(microseconds=1))["items"] == 1
    assert _used(known, midnight)["items"] == 0


# ------------------------------------------------------------------------------------------------ 4. a refused step

def _replace(monkeypatch, name, **changes):
    actions = default_registry().actions
    monkeypatch.setitem(actions, name, dataclasses.replace(actions[name], **changes))


def _failing_once(action):
    """The action's own code, refusing the first time it is called."""
    calls = []

    def run(db, actor, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise HTTPException(409, "synthetic refusal")
        return action.run(db, actor, *args, **kwargs)
    return run


@pytest.mark.parametrize("step", STEPS)
def test_a_step_that_fails_undoes_all_three_and_the_bill_goes_to_one_approver(both, monkeypatch, step):
    document, revision = _bill(both)
    _replace(monkeypatch, step, run=_failing_once(default_registry().action(step)))
    rows = _asked(both, document, _propose(both, document, revision))
    why = rows[bills.ACTION]["evidence"]["notPosted"]
    assert why.startswith(f"{step}:failed:"), why
    assert rows[bill_prepare.APPROVAL]["evidence"]["notPostedBecause"] == [why]


def test_a_failed_step_with_no_other_lane_leaves_the_bill_untouched(known, monkeypatch):
    document, revision = _bill(known)
    _replace(monkeypatch, POST, run=_failing_once(default_registry().action(POST)))
    assert "submitted" not in _propose(known, document, revision)
    assert _untouched(known, document)["evidence"]["notPosted"].startswith(f"{POST}:failed:")


def test_a_journal_that_changes_before_the_posting_is_not_posted(both, monkeypatch):
    document, revision = _bill(both)
    plan = default_registry().action(POST).plan
    _replace(monkeypatch, POST, plan=lambda db, actor, args: (plan(db, actor, args)[0], "0" * 64))
    rows = _asked(both, document, _propose(both, document, revision))
    assert rows[bills.ACTION]["evidence"]["notPosted"].startswith(f"{POST}:")


def test_a_changed_bank_account_found_at_the_approval_is_not_posted(both, monkeypatch):
    document, revision = _bill(both)
    found = payee_check.Finding({"code": "FS-BANK-CHANGE"}, SUPPLIER, "a" * 64, "4417")
    monkeypatch.setattr(payee_check, "_finding", lambda tenant_id, doc, ctx: found)  # the lane's facts still pass
    assert "submitted" not in _propose(both, document, revision)
    evidence = _untouched(both, document)["evidence"]  # the request to one approver is held for the same reason
    assert evidence["notPosted"].startswith(f"{APPROVE}:failed:")
    assert evidence["notActed"] == "refused:PAYEE_ACCOUNT_HELD"


def test_with_the_controls_agent_paused_the_bill_goes_to_one_approver(both):
    document, revision = _bill(both)
    with both["connect"]() as db:
        policy_store.pause(db, both["admin_user"], both["tenant"], policy_store.stop_key("agent", "controls"), "test")
    rows = _asked(both, document, _propose(both, document, revision))
    assert rows[bills.ACTION]["evidence"]["notPosted"] == f"{APPROVE}:refused:AGENT_ACTION_STOPPED"


def test_a_bill_a_person_sent_back_is_not_posted(both):
    document, revision = _bill(both)
    admin = both["admin_user"]["id"]
    with both["connect"]() as db:
        sent = db.execute("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,
            content_revision) VALUES (%s,%s,%s,'submitted',%s) RETURNING id""",
                          (document, both["tenant"], admin, revision)).fetchone()["id"]
        db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision)
            VALUES (%s,%s,%s,%s,'returned')""", (sent, document, both["tenant"], admin))
        db.execute("UPDATE documents SET status='extracted' WHERE id=%s", (document,))
    assert "submitted" not in _propose(both, document, revision)
    rows = _rows(both, document)
    assert set(rows) == {bills.ACTION} and _journals(both, document) == []
    assert rows[bills.ACTION]["evidence"]["notPosted"] == bills.SENT_BACK_BEFORE


# ------------------------------------------------------------------------------------------------ 7. stops

def _stop(books, monkeypatch, case):
    admin, tenant = books["admin_user"], books["tenant"]
    with books["connect"]() as db:
        if case in ("company", "bills_agent"):
            key = policy_store.stop_key("company") if case == "company" else policy_store.stop_key("agent", "bills")
            policy_store.pause(db, admin, tenant, key, "test")
        elif case == "lane":
            policy_store.pause(db, admin, tenant, policy_store.stop_key("lane", KNOWN), "test")
        elif case == "lane_off":
            policy_store.set_lane(db, admin, tenant, KNOWN, "off")
        elif case == "hold":
            platform = db.execute("""INSERT INTO users(email,password_hash,name,role)
                VALUES (%s,'unused','Synthetic platform admin','super_admin') RETURNING *""",
                                  (f"platform-{uuid4().hex}@example.test",)).fetchone()
            platform_hold.place(db, platform, "company", tenant, "test")
        elif case == "owner_left":
            db.execute("UPDATE users SET role='accountant' WHERE id=%s", (admin["id"],))
    if case.startswith("batch_"):
        state = {"missing": case == "batch_missing", "overdue": case == "batch_overdue", "today": "2026-12-22",
                 "unreviewedDays": ["2026-12-18"]}
        monkeypatch.setattr(policy_store, "batch_state", lambda *args, **kwargs: state)


@pytest.mark.parametrize("case", ["company", "bills_agent", "lane", "lane_off", "hold", "owner_left", "batch_missing",
                                  "batch_overdue"])
def test_nothing_is_posted_while_stopped(known, monkeypatch, case):
    document, revision = _bill(known)
    _stop(known, monkeypatch, case)
    done = _propose(known, document, revision)
    assert "submitted" not in done
    if case in ("company", "bills_agent", "hold"):
        assert done == {"status": bills.STOPPED} and _rows(known, document) == {}
    else:
        assert _post_step(_untouched(known, document))["tier"] == "tier3"
    assert _status(known, document) == "extracted" and _journals(known, document) == []


# ------------------------------------------------------------------------------------------------ 8. end to end

def _posts(books, name=SUPPLIER):
    document, revision = _bill(books, supplier=name)
    return _propose(books, document, revision).get("posted") is True


@pytest.mark.parametrize("event", ["flag", "reversal", "edit", "bank_account"])
def test_a_step_down_stops_the_suppliers_next_bill_and_three_fresh_bills_bring_it_back(two_trusted, monkeypatch,
                                                                                       event):
    books = two_trusted
    _go_live(books, KNOWN)
    document, revision = _bill(books)
    done = _propose(books, document, revision)
    rows = _is_posted(books, document, done)
    if event == "flag":  # the reviewer's own route: the daily batch
        with books["connect"]() as db:
            [batch] = batches.prepare(db, books["tenant"], at=datetime.now(UTC) + timedelta(days=1))
            batches.mark(db, books["accountant"], books["tenant"], batch["id"], str(rows[POST]["id"]), "flagged",
                         "synthetic: wrong supplier")
        state = _one(books, "SELECT full_review_remaining FROM agent_lane_state WHERE tenant_id=%s AND lane=%s",
                     books["tenant"], KNOWN)
        assert state["full_review_remaining"] == batches.FULL_REVIEW_ITEMS
    elif event == "reversal":
        _reverse(books, done["journalId"])
    elif event == "edit":
        _edited(books)
    else:
        real, at = levels._bank_changes, datetime.now(UTC)

        def changed(db, tenant_id, vendors, found):
            real(db, tenant_id, vendors, found)
            levels._later(found, _vendor(books), at, levels.BANK_ACCOUNT_CHANGED)
        monkeypatch.setattr(levels, "_bank_changes", changed)
    assert not _posts(books)
    assert _posts(books, OTHER)  # another supplier is not affected
    assert _trust(books, days_ago=0)["level"] == levels.QUALIFIED  # 3 bills people posted as proposed, after the event
    assert _posts(books)


def _paid_by_the_bank_agent(books, monkeypatch, document):
    """A person matches a bank line to the bill the agents posted, and AG-26's own job posts the payment. Returns the
    payment's action and its journal."""
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(bank_payments, "_connect", books["connect"])
    line = insert_bank_line(books["company"], amount=str(_total(books, document)))
    record = str(_one(books, "SELECT id FROM standardised_records WHERE document_id=%s AND is_current", document)["id"])
    path, found = "/api/bank/reconciliation", {"bankTransactionId": line, "recordId": record}
    ok(books["request"]("POST", f"{path}/candidates", "accountant", json={**found, "reasonCodes": ["EXACT_AMOUNT"]}), 201)
    [candidate] = ok(books["request"]("GET", f"/api/bank/transactions/{line}"))["candidates"]
    ok(books["request"]("POST", f"{path}/decisions", "accountant", json={
        "candidateId": candidate["id"], "decision": "confirmed", "expectedRevision": candidate["revision"]}), 201)
    done = bank_payments.run({"id": None, "tenant_id": books["tenant"], "subject_id": line})
    action = _one(books, "SELECT id,tier,lane,evidence FROM agent_actions WHERE tenant_id=%s AND subject_id=%s AND mode='live'",
                  books["tenant"], line)
    assert (done["result"], action["tier"], action["lane"]) == ("executed", "tier2", bank_payment.NAME), action["evidence"]
    journal = _one(books, """SELECT j.id FROM journal_headers j JOIN settlements s ON s.id=j.source_id
        WHERE j.source_type='settlement' AND s.source_id=%s::uuid""", line)
    return str(action["id"]), str(journal["id"])


@pytest.mark.parametrize("event", ["flag", "reversal"])
def test_a_bad_payment_by_the_bank_agent_stops_the_suppliers_next_bill(two_trusted, monkeypatch, event):
    """AG-16 posts the bill, AG-26's lane pays it, both under the one daily total; then a person objects to the payment."""
    books = two_trusted
    _go_live(books, KNOWN, bank_payment.NAME)
    document, revision = _bill(books)
    _is_posted(books, document, _propose(books, document, revision))
    action, journal = _paid_by_the_bank_agent(books, monkeypatch, document)
    assert _used(books, lane="*posted") == {"items": 2, "value": 2 * _total(books, document)}
    if event == "flag":
        _flag(books, action)
    else:
        _reverse(books, journal)
    assert not _posts(books)
    assert _posts(books, OTHER)


# ------------------------------------------------------------------------------------------------ 9. another lane

def test_a_second_lane_with_the_same_covers_posts_with_no_change_here(trusted, monkeypatch):
    """AG-29 adds a lane file for recurring bills. The playbook follows whichever lane the policy returns."""
    second = Lane("bill.second_test", POST, "tier2", facts=bill_prepare.FACTS, limit="amount",
                  covers=bill_known_supplier.COVERS, description="AG-16 test lane")
    classes = {name: action.effect_class for name, action in default_registry().actions.items()}
    monkeypatch.setattr(lane_registry, "_registry",
                        lane_registry.build([*lane_registry.registry().values(), second], classes))
    _go_live(trusted, second.name)
    document, revision, _before = _spoil(trusted, monkeypatch, "level")  # this lane does not ask for the supplier's level
    rows = _is_posted(trusted, document, _propose(trusted, document, revision))
    assert rows[POST]["lane"] == second.name


def test_a_posting_lane_that_covers_nothing_posts_nothing(trusted, monkeypatch):
    bare = Lane("bill.bare_test", POST, "tier2", facts=bill_prepare.FACTS, limit="amount", description="AG-16 test lane")
    classes = {name: action.effect_class for name, action in default_registry().actions.items()}
    monkeypatch.setattr(lane_registry, "_registry",
                        lane_registry.build([*lane_registry.registry().values(), bare], classes))
    _go_live(trusted, bare.name)
    document, revision = _bill(trusted)
    assert "submitted" not in _propose(trusted, document, revision)
    assert _post_step(_untouched(trusted, document))["tier"] == "tier2"


# ------------------------------------------------------------------------------------------------ 10. trust

def test_agreed_bank_payments_do_not_count_towards_the_suppliers_level(books):
    """AG-26's nightly outcomes of a payment name the supplier too. Only bills people posted build its level."""
    _bill(books)
    with books["connect"]() as db:
        agents, vendor = ensure_agent_users(db, books["tenant"]), _vendor(books)
        for number in range(3):
            row = ledger.append_action(db, agents["bank"], action=outcomes.PAYMENT_ACTION, effect_class="ledger",
                                       tier="tier3", mode="shadow", subject=("bank_transaction", str(uuid4())), proposal={})
            ledger.append_event(db, agents["controls"], action_id=row["id"], event_type="outcome_recorded", detail={
                "rule": outcomes.PAYMENT_RULE, "counted": True, "evidence": "live", "vendorId": vendor, "agreed": True,
                "accountId": None, "decidedAt": (datetime.now(UTC) - timedelta(hours=number + 1)).isoformat()})
        assert vendor not in levels.compute(db, books["tenant"])  # nothing at all was found for the supplier


def test_the_lane_in_shadow_posts_nothing_and_names_itself_for_the_evidence(trusted):
    with trusted["connect"]() as db:
        policy_store.set_lane(db, trusted["admin_user"], trusted["tenant"], KNOWN, "shadow")
    document, revision = _bill(trusted)
    _propose(trusted, document, revision)
    row = _rows(trusted, document)[bills.ACTION]
    assert _post_step(row)["tier"] == "tier3" and _journals(trusted, document) == []
    assert outcomes.lanes_of(row) == {KNOWN: "tier2"}


def test_a_bill_the_agents_posted_does_not_count_towards_the_suppliers_level(known):
    document, revision = _bill(known)
    _is_posted(known, document, _propose(known, document, revision))
    with known["connect"]() as db:
        shadow = _rows(known, document)[bills.ACTION]
        found = outcomes.bills_outcome(db, known["tenant"], shadow)
        before = levels.current(db, known["tenant"], _vendor(known))
        levels.refresh(db, known["tenant"])
        after = levels.current(db, known["tenant"], _vendor(known))
    assert (found["decision"], found["counted"], found["notCounted"]) == (
        outcomes.POSTED, False, outcomes.NOT_A_PERSON)
    assert before == after


# ------------------------------------------------------------------------------------------------ 11. locks

def test_the_bills_job_takes_its_locks_in_the_documented_order(known):
    document, revision = _bill(known)
    taken = []
    with known["connect"]() as db:
        execute = db.execute

        def recording(query, params=None, **kwargs):
            if "pg_advisory_xact_lock" in str(query):
                key = str(params[0]).split(":")[0]
                if key not in taken:
                    taken.append(key)
            return execute(query, params, **kwargs)
        db.execute = recording
        assert bills.propose(db, known["tenant"], document, revision)["posted"] is True
    order = [key for key in taken if key in ("platform_holds", "agent_stops", "autonomy_policies", "agent_log")]
    assert order == ["platform_holds", "agent_stops", "autonomy_policies", "agent_log"], taken


@pytest.mark.parametrize("step", STEPS)
def test_each_step_run_by_itself_takes_the_policy_lock_before_its_own(known, step):
    document, _revision = _bill(known)
    row, taken = _chain(known, document, _journal(known, document))[step], []
    with known["connect"]() as db:
        execute = db.execute

        def recording(query, params=None, **kwargs):
            if "pg_advisory_xact_lock" in str(query):
                taken.append(str(params[0]).split(":")[0])
            return execute(query, params, **kwargs)
        db.execute = recording
        try:
            runner.execute_as_agent(db, _agents(known)[BY[step]], row["id"])
        except runner.RunnerRefusal:
            db.rollback()  # a later step before the first: only the locks matter here
    assert taken.index("autonomy_policies") < taken.index("agent_action") < taken.index("agent_log"), taken


def _saves(books, db, what):
    if what == "pause":
        return policy_store.pause(db, books["admin_user"], books["tenant"], policy_store.stop_key("company"), "test")
    if what == "two_people":
        return policy_store.set_two_people(db, books["admin_user"], books["tenant"], "1.00", "test")
    return policy_store.save_settings(db, books["admin_user"], books["tenant"], {"dailyCapItems": 7}, note="test")


@pytest.mark.parametrize("what", ["pause", "setting", "two_people"])
def test_a_stop_or_a_saved_setting_waits_for_the_bill_being_posted_and_then_applies(known, what):
    document, revision = _bill(known)
    with known["connect"]() as posting, known["connect"]() as person:
        done = bills.propose(_begun(posting), known["tenant"], document, revision)
        saved = _Beside(lambda: _saves(known, _begun(person), what))
        _until_waiting(known, person.info.backend_pid, saved)
        posting.commit()
        saved.done()
        person.commit()
    _is_posted(known, document, done)
    assert not _posts(known)
