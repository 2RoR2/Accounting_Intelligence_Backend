"""AG-25: bank matches unique by amount, date and name, at tier 1, against the real schema (docs/specs/AG-25.md).

- With ``bank.match.unique`` live, the Bank agent confirms only a match nothing else could explain. Every other line keeps
  its one shadow proposal for a person.
- One transfer for two bills, a payment plus a fee, a rounded payment and an instalment are never matched to another
  bill of the same total.
- A reversed bill and a partly paid bill are not matched.
- The confirmation shows in Activity with its undo; off, paused or stopped, nothing is confirmed or stored.
- A run never deadlocks with a person's confirmation.
- The payment job a confirmed match asks for (AG-26) goes when the match goes, and the payment lane does not trust this
  lane's matches before it has proved itself. In shadow, the lane collects its own evidence.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import hashlib
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import lanes as lane_registry
from services.agents import ledger, policy, policy_store
from services.agents.actions import bank as bank_actions
from services.agents.facts import bank_payments as payment_facts
from services.agents.facts import bank_unique as facts
from services.agents.jobs import outcomes
from services.agents.lanes import bank_match_reference, bank_match_unique
from services.agents.playbooks import bank as playbook
from services.agents.playbooks import bank_payments
from services.agents.principals import ensure_agent_users
from services.routes.bank import routes as bank_routes
from tests.integration import test_agent_bank_payment_postgres as pay
from tests.integration.test_agent_bank_match_postgres import (  # noqa: F401  (a pytest fixture)
    _counts,
    _events,
    _import,
    _line,
    _line_state,
    _rows,
    agents_on,
)
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    DAY,
    company,
    database,
    insert_document,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults
LANE = bank_match_unique.NAME
ALPHA, BINA = "Alpha Timber Kuching Sdn Bhd", "Bina Jaya Kuching Enterprise"


# ------------------------------------------------------------------------------------------------ helpers

@pytest.fixture
def books(company, agents_on):
    """One company with its Bank agent, the lane live and an empty statement."""
    connect, tenant, users, accounts, request = company
    with connect() as db:
        ensure_agent_users(db, tenant)
        batch = _import(db, tenant, users["admin"])
    rows = iter(range(1, 1000))

    def line(amount="100.00", description="IBG ALPHA TIMBER", **kwargs):
        with connect() as db:
            return _line(db, tenant, batch, next(rows), amount, description, **kwargs)

    def bill(name=ALPHA, total="100.00", **kwargs):
        with connect() as db:
            record = insert_record(db, users, total=total, supplier_name=name, **kwargs)
        if total == "100.00":
            book.exact = book.exact or record
        return record

    book = SimpleNamespace(connect=connect, tenant=tenant, users=users, request=request, batch=batch, line=line, bill=bill,
                           accounts=accounts, exact=None,  # the first bill of a line's usual amount
                           run=lambda: playbook.process(tenant, connect=connect))
    switch_on(book, LANE)
    return book


def switch_on(book, name):
    with book.connect() as db:
        settings = policy_store.snapshot(db, book.tenant)["settings"]
        policy_store.set_lane(db, book.users["admin"], book.tenant, name, "live",
                              confirm=policy.lane_figures(lane_registry.registry()[name], settings))


def candidates(book):
    with book.connect() as db:
        return [dict(row) for row in db.execute("""SELECT * FROM reconciliation_candidates WHERE tenant_id=%s
            ORDER BY created_at""", (book.tenant,)).fetchall()]


def suggest(book, line, record):
    with book.connect() as db:
        return str(db.execute("""INSERT INTO reconciliation_candidates(tenant_id,bank_transaction_id,record_id,proposed_by)
            VALUES (%s,%s,%s,'accountant') RETURNING id""", (book.tenant, line, record)).fetchone()["id"])


def decide(book, candidate, decision="confirmed"):
    return ok(book.request("POST", f"/api/bank/reconciliation/candidates/{candidate}/decision", "accountant", json={
        "candidateId": candidate, "decision": decision, "expectedRevision": 1,
        "reason": None if decision == "confirmed" else "SAMPLE reason"}), 201)


def shadow(book, line):
    row, = [row for row in _rows(book.connect, book.tenant, "shadow") if row["subject_id"] == line]
    return row


def fact_values(book, line, record):
    with book.connect() as db:
        ctx = SimpleNamespace(db=db, tenant_id=book.tenant, inputs={"bankTransactionId": line, "recordId": record})
        return {name: fact(ctx) for name, fact in facts.FACTS.items()}


def refused(book, line, *names, record=None):
    """These facts fail for the line and the bill of its amount, and the run confirms nothing and stores no candidate.
    (With no record picked, the stored reasons are those of the nearest lane, so the facts are asked here.)"""
    values = fact_values(book, line, record or book.exact)
    assert not any(values[name] for name in names), values
    before = candidates(book)
    outcome = book.run()
    assert (outcome["confirmed"], outcome["failed"]) == (0, 0)
    assert candidates(book) == before and _rows(book.connect, book.tenant, "live") == []
    assert shadow(book, line)["tier"] == "tier3"


def waiting(book, supplier, total):
    """A bill read but not approved yet."""
    with book.connect() as db:
        document = insert_document(db, book.users["accountant"])
        run = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'parser_only','{}') RETURNING id""", (document,)).fetchone()["id"]
        for key, value in (("supplier", supplier), ("total", total)):
            db.execute("""INSERT INTO field_predictions(document_id,extraction_id,field_key,field_label,extraction_state,
                normalized_value,current_value) VALUES (%s,%s,%s,%s,'resolved',%s,%s)""",
                       (document, run, key, key, value, value))


# ------------------------------------------------------------------------------------------------ the lane live

def test_only_the_match_nothing_else_explains_is_confirmed(books, monkeypatch):
    monkeypatch.setenv(facts.DAYS, "5")
    record, line = books.bill(), books.line()
    other = books.line("42.00", "SERVICE CHARGE")
    before = _counts(books.connect, books.tenant)
    outcome = books.run()
    assert (outcome["confirmed"], outcome["failed"], outcome["proposed"]) == (1, 0, 1)

    row, = _rows(books.connect, books.tenant, "live")
    candidate, = candidates(books)
    assert (str(candidate["bank_transaction_id"]), str(candidate["record_id"]), candidate["status"]) == (
        line, record, "confirmed")
    assert candidate["proposed_by"] == "rules" and candidate["reason_codes"] == list(bank_match_unique.REASON_CODES)
    assert (row["lane"], row["tier"], row["subject_id"]) == (LANE, "tier1", str(candidate["id"]))
    passed = [reason for reason in row["reasons"] if reason.startswith("passed:")]
    assert passed == ["passed:lane_on", "passed:under_limit", *(f"passed:{name}" for name in bank_match_unique.FACTS)]
    assert row["evidence"]["checks"] == {"factsUnderLock": True, "storedCandidate": True, "reconciliationPeriodOpen": True}
    assert row["evidence"]["thresholds"] == {"days": 5, "nameWords": 1, "earlierMatches": 1}
    assert row["evidence"]["match"]["candidateId"] == str(candidate["id"])
    assert _events(books.connect, row["id"]) == ["executed"]
    after = _counts(books.connect, books.tenant)
    assert after == {**before, **{name: before[name] + 1 for name in ("reconciliation_decisions", "settlements",
                                                                      "settlement_allocations")}}  # and no journal
    state = _line_state(books.connect, books.tenant)
    assert state[line] == "matched" and state[other] != "matched"
    with books.connect() as db:
        agent = ensure_agent_users(db, books.tenant)["bank"]
        assert str(db.execute("SELECT reviewer_id FROM reconciliation_decisions WHERE candidate_id=%s",
                              (candidate["id"],)).fetchone()["reviewer_id"]) == str(agent["id"])


def test_a_stored_suggestion_for_the_pair_is_used(books):
    candidate = suggest(books, books.line(), books.bill())
    assert books.run()["confirmed"] == 1
    assert [(str(c["id"]), c["status"]) for c in candidates(books)] == [(candidate, "confirmed")]


def test_two_records_of_the_amount(books):
    books.bill()
    books.bill("Lian Hardware")
    refused(books, books.line(), "bank_amount_unique")


def test_two_lines_of_the_amount(books):
    books.bill()
    books.line(description="UNKNOWN")
    refused(books, books.line(), "bank_amount_unique")


def test_a_date_eight_days_away(books):
    books.bill(day="2026-08-04")
    refused(books, books.line(), "bank_date_near")


@pytest.mark.parametrize("description", ["DUITNOW TRANSFER 0412", "IBG KUCHING", "IBG TIMBR"])
def test_no_name_agreement(books, description):
    books.bill()
    refused(books, books.line(description=description), "bank_payee_agrees")


def test_a_looser_setting_confirms_nothing(books, monkeypatch):
    monkeypatch.setenv(facts.DAYS, "8")
    books.bill()
    refused(books, books.line(), "bank_date_near", "bank_no_rival")


def test_another_records_number_on_the_line(books):
    books.bill()
    books.bill("Lian Hardware", "70.00", reference="LH-7001")
    refused(books, books.line(reference="LH-7001"), "bank_number_not_another")


def test_a_set_aside_record_is_not_matched(books):
    record, line = books.bill(), books.line()
    with books.connect() as db:
        db.execute("""UPDATE documents SET excluded_at=now(), excluded_reason='SAMPLE set aside'
            WHERE id=(SELECT document_id FROM standardised_records WHERE id=%s)""", (record,))
    refused(books, line, "bank_amount_unique")
    assert shadow(books, line)["proposal"]["match"] is None


def test_a_line_in_a_completed_period(books):
    books.bill(day="2026-08-20")
    line = books.line(day="2026-08-20")
    with books.connect() as db:
        db.execute("""INSERT INTO bank_reconciliation_periods(tenant_id,bank_account_ref,starts_on,ends_on,
                opening_balance,closing_balance,book_balance,status,signed_off_by,signed_off_at)
            VALUES (%s,'OPS','2026-08-20','2026-08-20',0,0,0,'completed',%s,now())""",
                   (books.tenant, books.users["admin"]["id"]))
    refused(books, line, "bank_period_not_completed")


def test_a_match_a_person_rejected_is_not_made_again(books):
    line, record = books.line(), books.bill()
    decide(books, suggest(books, line, record), "rejected")
    assert books.run()["confirmed"] == 0
    assert shadow(books, line)["evidence"]["notActed"] == bank_match_unique.DECIDED_BEFORE
    assert [c["status"] for c in candidates(books)] == ["rejected"]


@pytest.mark.parametrize("which", ["line", "record"])
def test_a_persons_other_suggestion_stops_it(books, which):
    line, record = books.line(), books.bill()
    if which == "line":  # the same line, for another bill
        suggest(books, line, books.bill("Lian Hardware", "70.00"))
    else:  # the same bill, for another line
        suggest(books, books.line("70.00", "UNKNOWN"), record)
    assert books.run()["confirmed"] == 0
    assert shadow(books, line)["evidence"]["notActed"] == bank_match_unique.OTHER_CANDIDATE
    assert [c["status"] for c in candidates(books)] == ["proposed"]


# --------------------------------------------------------------------------- the wrong bill of the right amount

CASES = {"two bills": ["60.00", "40.00"], "a fee": ["99.00"], "rounding": ["99.98"], "an instalment": ["300.00"]}


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("description", ["IBG KUCHING", "IBG BINA JAYA KUCHING"])
def test_a_strangers_bill_of_the_same_total(books, case, description):
    """The line pays Bina Jaya; Alpha's bill has the exact amount, is due that day and shares "Kuching"."""
    books.bill()
    for amount in CASES[case]:
        books.bill(BINA, amount)
    refused(books, books.line(description=description), "bank_payee_agrees")


@pytest.mark.parametrize("case", CASES)
def test_the_same_suppliers_other_bill(books, case):
    books.bill()
    for amount in CASES[case]:
        books.bill(ALPHA, amount)
    refused(books, books.line(), "bank_no_rival")


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("supplier", [BINA, ALPHA])
def test_the_true_bill_still_waits_for_approval(books, case, supplier):
    books.bill()
    for amount in CASES[case]:
        waiting(books, supplier, amount)
    line = books.line(description="IBG KUCHING" if supplier == BINA else "IBG ALPHA TIMBER")
    refused(books, line, "bank_payee_agrees" if supplier == BINA else "bank_no_rival")


def test_a_waiting_bill_of_the_amount_from_anyone(books):
    books.bill()
    waiting(books, "Lian Hardware", "100.00")
    refused(books, books.line(), "bank_no_rival")


def test_another_partys_bills_that_add_up_even_when_the_name_agrees(books):
    books.bill()
    for amount in ("60.00", "40.00"):
        books.bill("Lian Hardware", amount)
    refused(books, books.line(), "bank_no_rival")


def test_a_later_bill_and_another_partys_bill_do_not_stop_it(books):
    books.bill()
    books.bill(ALPHA, "55.00", day="2026-08-20")  # eight days after the payment
    books.bill("Lian Hardware", "55.00")
    books.line()
    assert books.run()["confirmed"] == 1


# ------------------------------------------------------------------------------------ reversed and partly paid bills

def journal(book, record):
    """A posted journal of the record's document."""
    with book.connect() as db:
        journal_id = db.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
                journal_date,description,posted_by,posted_at)
            SELECT r.tenant_id,p.id,%s,'document',r.document_id,%s,'SAMPLE bill',%s,now()
            FROM standardised_records r JOIN accounting_periods p ON p.tenant_id=r.tenant_id AND p.period_code='2026-08'
            WHERE r.id=%s RETURNING id""", (uuid4().hex, DAY, book.users["admin"]["id"], record)).fetchone()["id"]
        for number, (code, debit, credit) in enumerate((("5000", 100, 0), ("2000", 0, 100)), start=1):
            db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,line_number,account_id,description,debit,credit)
                VALUES (%s,%s,%s,%s,'SAMPLE',%s,%s)""",
                       (book.tenant, journal_id, number, book.accounts[code], debit, credit))
        return str(journal_id)


def reverse(book, journal_id):
    ok(book.request("POST", f"/api/ledger/journals/{journal_id}/reverse"), 201)


def test_a_reversed_bill_is_refused_until_it_is_posted_again(books):
    record, line = books.bill(), books.line()
    reverse(books, journal(books, record))
    refused(books, line, "bank_record_payable")
    journal(books, record)
    assert all(fact_values(books, line, record).values())


def test_a_reversal_between_the_decision_and_the_confirmation(books, monkeypatch):
    record, line = books.bill(), books.line()
    posted, real = journal(books, record), bank_match_unique.prepare

    def late(*args):
        reverse(books, posted)
        return real(*args)

    monkeypatch.setattr(bank_match_unique, "prepare", late)
    assert books.run()["confirmed"] == 0
    assert shadow(books, line)["evidence"]["notActed"] == bank_match_unique.CHANGED
    assert candidates(books) == []


def test_a_partly_paid_bill(books):
    record = books.bill(total="140.00")
    with books.connect() as db:
        settlement = db.execute("""INSERT INTO settlements(tenant_id,settlement_ref,settlement_date,direction,amount,currency,
            source_type,created_by) VALUES (%s,'SAMPLE-1',%s,'money_out',40,'MYR','manual_record',%s) RETURNING id""",
                                (books.tenant, DAY, books.users["admin"]["id"])).fetchone()["id"]
        db.execute("""INSERT INTO settlement_allocations(tenant_id,settlement_id,record_id,amount,created_by)
            VALUES (%s,%s,%s,40,%s)""", (books.tenant, settlement, record, books.users["admin"]["id"]))
    refused(books, books.line(), "bank_record_payable", record=record)


def test_a_failed_action_leaves_nothing_behind(books, monkeypatch):
    books.bill()
    line = books.line()

    def broken(*args, **kwargs):
        raise RuntimeError("SAMPLE failure after the match was written")

    monkeypatch.setattr(bank_routes, "_bank_audit", broken)
    before = _counts(books.connect, books.tenant)
    outcome = books.run()
    assert (outcome["confirmed"], outcome["failed"], outcome["proposed"]) == (0, 1, 1)
    assert candidates(books) == [] and _counts(books.connect, books.tenant) == before
    assert _rows(books.connect, books.tenant, "live") == []
    assert shadow(books, line)["evidence"]["notActed"].startswith("failed:")


# ------------------------------------------------------------------------------------------------ memory and isolation

def _earlier(book, name, amount, by):
    """A line "GIRO XYZSTORE" matched earlier to a bill of ``name``, by a person or the agent."""
    candidate = suggest(book, book.line(amount, "GIRO XYZSTORE 01"), book.bill(name, amount))
    if by == "person":
        decide(book, candidate)
        return
    with book.connect() as db:
        agent = dict(ensure_agent_users(db, book.tenant)["bank"])
        bank_actions.confirm_match(db, agent, bank_actions.ConfirmMatchArgs(candidateId=candidate, expectedRevision=1))


@pytest.mark.parametrize("by, confirmed", [("person", 1), ("agent", 0)])
def test_memory_is_what_a_person_matched(books, by, confirmed):
    _earlier(books, ALPHA, "31.00", by)
    books.bill()
    books.line(description="GIRO XYZSTORE 02")
    assert books.run()["confirmed"] == confirmed


def test_a_word_matched_to_two_parties_is_no_memory(books):
    _earlier(books, ALPHA, "31.00", "person")
    _earlier(books, "Lian Hardware", "32.00", "person")
    books.bill()
    refused(books, books.line(description="GIRO XYZSTORE 02"), "bank_payee_agrees")


def test_another_companys_books_change_nothing(books):
    other = books.users["outsider"]
    with books.connect() as db:
        batch = _import(db, other["tenant_id"], other)
        for name, total in ((ALPHA, "100.00"), (ALPHA, "60.00"), ("Lian Hardware", "40.00")):
            insert_record(db, {"accountant": other, "admin": other}, total=total, supplier_name=name)
        _line(db, other["tenant_id"], batch, 1, "100.00", "IBG ALPHA TIMBER")
    record, line = books.bill(), books.line()
    with books.connect() as db:
        for tenant, expected in ((books.tenant, True), (other["tenant_id"], False)):
            ctx = SimpleNamespace(db=db, tenant_id=tenant, inputs={"bankTransactionId": line, "recordId": record})
            assert {name: fact(ctx) for name, fact in facts.FACTS.items()} == dict.fromkeys(facts.FACTS, expected)
    assert books.run()["confirmed"] == 1


# ------------------------------------------------------------------------------------------------ Activity and undo

def test_the_match_shows_in_activity_and_a_person_undoes_it(books):
    books.bill()
    line = books.line()
    books.run()
    row, = _rows(books.connect, books.tenant, "live")
    items = ok(books.request("GET", "/api/agents/actions", "accountant", params={"status": "executed"}))["items"]
    shown, = [item for item in items if item["id"] == str(row["id"])]
    assert (shown["mode"], shown["lane"], shown["undo"]) == ("live", LANE, "Reverse the match with a reason")
    decide(books, row["subject_id"], "reversed")
    assert _line_state(books.connect, books.tenant)[line] != "matched"
    again = books.run()
    assert (again["confirmed"], again["proposed"]) == (0, 0)
    assert len(_rows(books.connect, books.tenant, "live")) == 1


@pytest.mark.parametrize("stop", ["off", "shadow", "agent", "company", "lane"])
def test_off_or_stopped_nothing_is_confirmed_or_stored(books, stop):
    books.bill()
    line = books.line()
    with books.connect() as db:
        if stop in ("off", "shadow"):
            policy_store.set_lane(db, books.users["admin"], books.tenant, LANE, stop)
        else:
            key = {"agent": ("agent", "bank"), "company": ("company",), "lane": ("lane", LANE)}[stop]
            policy_store.pause(db, books.users["admin"], books.tenant, policy_store.stop_key(*key), "SAMPLE pause")
    refused(books, line)


def test_with_agents_off_the_live_lane_runs_nothing(books, monkeypatch):
    monkeypatch.setenv("AGENTS", "off")
    books.bill()
    books.line()
    assert playbook.run({"tenant_id": books.tenant})["skipped"] == "agents_off"
    assert candidates(books) == [] and _rows(books.connect, books.tenant, "shadow") == []


def test_a_refusal_by_the_runner_leaves_no_candidate(books, monkeypatch):
    from services.agents import runner
    books.bill()
    line = books.line()

    def refuse(*args, **kwargs):
        raise runner.RunnerRefusal(409, "AGENT_ACTION_SAMPLE", "SAMPLE refusal")

    monkeypatch.setattr(runner, "execute_as_agent", refuse)
    assert books.run()["confirmed"] == 0
    assert shadow(books, line)["evidence"]["notActed"] == "refused:AGENT_ACTION_SAMPLE" and candidates(books) == []


def _exact(book, amount="100.00", **kwargs):
    """A line and bill the reference lane confirms, with the matching rules' candidate stored."""
    record, line = book.bill(total=amount, reference="INV-7001"), book.line(amount, reference="INV-7001", **kwargs)
    with book.connect() as db:
        bank_routes._save_candidates(db, book.tenant, line, [record])
    return line


def test_an_exact_reference_still_goes_through_its_own_lane(books):
    switch_on(books, bank_match_reference.NAME)
    _exact(books)
    books.bill("Lian Hardware", "70.00")
    books.line("70.00", "IBG LIAN HARDWARE")
    assert books.run()["confirmed"] == 2
    assert sorted(row["lane"] for row in _rows(books.connect, books.tenant, "live")) == [
        bank_match_reference.NAME, LANE]


# ------------------------------------------------------------------------------------------------ locks

@pytest.mark.parametrize("theirs", ["the same line", "another line of the record"])
def test_a_line_a_person_is_confirming_is_left_to_them(books, theirs):
    line, record = books.line(), books.bill()
    held_line = line if theirs == "the same line" else books.line("70.00", "UNKNOWN")
    candidate = suggest(books, held_line, record)
    with books.connect() as held:
        held.execute("SELECT id FROM bank_transactions WHERE id=%s FOR UPDATE", (held_line,))
        assert books.run()["confirmed"] == 0
    assert shadow(books, line)["evidence"]["notActed"] == bank_match_unique.ROW_BUSY
    assert [(str(c["id"]), c["status"]) for c in candidates(books)] == [(candidate, "proposed")]


def _wait_for_a_blocked_backend(book):
    end = time.monotonic() + 15
    while time.monotonic() < end:
        with book.connect() as db:
            if db.execute("""SELECT 1 FROM pg_stat_activity WHERE datname=current_database()
                    AND wait_event_type='Lock'""").fetchone():
                return
        time.sleep(0.05)
    raise AssertionError("nothing waited for a lock")


def test_a_person_waiting_for_a_line_the_run_holds_is_never_a_deadlock(books, monkeypatch):
    """The run confirmed line one and still holds it. A person decides a bill suggested for both lines: they have line two
    and wait for line one. If the run then waited for line two, that would be a deadlock."""
    switch_on(books, bank_match_reference.NAME)
    first = _exact(books, day="2026-08-11")
    books.bill("Lian Hardware", "70.00")
    third = books.bill("Omega Paper", "15.00")
    second = str(uuid4())
    while second > first:  # a person's decision takes its lines in id order
        second = str(uuid4())
    with books.connect() as db:
        db.execute("""INSERT INTO bank_transactions(id,tenant_id,import_id,source_row,posted_date,description,debit_decimal,
                signed_amount_decimal,direction,currency,fingerprint)
            VALUES (%s,%s,%s,900,%s,'IBG LIAN HARDWARE','70.00','-70.00','money_out','MYR',%s)""",
                   (second, books.tenant, books.batch, DAY, hashlib.sha256(uuid4().bytes).hexdigest()))
    suggest(books, first, third)
    candidate = suggest(books, second, third)
    results: list = []

    def person():
        try:
            with books.connect() as db:
                data = bank_routes.BankMatchDecisionInput(candidateId=candidate, decision="confirmed", expectedRevision=1)
                bank_routes.decide_match(db, dict(books.users["accountant"]), data)
        except Exception as error:  # noqa: BLE001  (compared by the test)
            results.append(error)

    worker, real = threading.Thread(target=person, daemon=True), bank_match_unique.prepare

    def prepare(*args):
        worker.start()
        _wait_for_a_blocked_backend(books)
        return real(*args)

    monkeypatch.setattr(bank_match_unique, "prepare", prepare)
    outcome = books.run()
    assert worker.ident, shadow(books, second)["reasons"]
    worker.join(30)
    assert not worker.is_alive() and (outcome["confirmed"], outcome["failed"]) == (1, 0)
    assert shadow(books, second)["evidence"]["notActed"] == bank_match_unique.ROW_BUSY
    # The person got both lines and an ordinary answer: the bill they chose is RM 15.00, the line RM 70.00.
    error, = results
    assert "amount" in str(getattr(error, "detail", error)).lower() and "deadlock" not in str(error).lower()
    with books.connect() as db:
        assert all(report.ok for report in ledger.verify_company(db, books.tenant))


# ------------------------------------------------------------------------------------------------ the payment job (AG-26)

@pytest.fixture
def paying(books, company, monkeypatch):
    """The same company as AG-26's own tests see it, with ``bank.payment`` live and one posted bill to match."""
    monkeypatch.setenv("QUEUE_TENANT_ID", str(books.tenant))
    monkeypatch.setattr(bank_payments, "_connect", books.connect)
    with books.connect() as db:
        books.agents = ensure_agent_users(db, books.tenant)
        books.vendor = db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,'Alpha Supplies') RETURNING id",
                                  (books.tenant,)).fetchone()["id"]
    books.company, books.owner = company, books.users["admin"]
    switch_on(books, pay.LANE)
    pay.a_bill(books)
    books.paid_line = books.line(description="IBG ALPHA SUPPLIES")
    return books


def test_the_payment_of_a_match_waits_until_this_lane_has_proved_itself(paying):
    assert paying.run()["confirmed"] == 1
    job, = pay.jobs(paying)
    assert (job["subject_id"], job["created_by"]) == (paying.paid_line, paying.agents["bank"]["id"])
    assert len(pay.work(paying)) == 1
    pay.proposal_for_a_person(paying, paying.paid_line, f"source_below_threshold:{LANE}")


def test_a_proven_lanes_match_is_paid_once(paying):
    pay.evidence(paying, LANE)
    assert paying.run()["confirmed"] == 1
    pay.work(paying)
    payment, = pay.payments(paying)
    assert payment["posted_by"] == paying.agents["bank"]["id"]
    assert paying.run()["confirmed"] == 0 and pay.jobs(paying) == []


def test_undoing_a_match_stops_the_payments_of_this_lanes_matches(paying):
    pay.evidence(paying, LANE)
    paying.run()
    row, = _rows(paying.connect, paying.tenant, "live")
    with paying.connect() as db:
        assert payment_facts.source_problem(db, paying.tenant, LANE) is None
    decide(paying, row["subject_id"], "reversed")
    with paying.connect() as db:
        assert payment_facts.source_problem(db, paying.tenant, LANE) == f"source_suspended:{LANE}"
    assert len(pay.work(paying)) == 1 and pay.payments(paying) == []


@pytest.mark.parametrize("where", ["in the action", "after the action", "refused after the action"])
def test_the_payment_job_goes_with_a_match_that_failed(paying, monkeypatch, where):
    from dataclasses import replace

    from services.agents import runner
    queue, execute, queued = bank_payments.queue, runner.execute_as_agent, []

    def asked(db, *args, **kwargs):
        queued.append(queue(db, *args, **kwargs))
        if where == "in the action":
            raise RuntimeError("SAMPLE failure after the job was written")
        return queued[-1]

    def executed(*args, **kwargs):
        outcome = execute(*args, **kwargs)
        if where == "refused after the action":
            raise runner.RunnerRefusal(409, "AGENT_ACTION_SAMPLE", "SAMPLE refusal")
        return replace(outcome, status="failed", error_code="SAMPLE") if where == "after the action" else outcome

    monkeypatch.setattr(bank_payments, "queue", asked)
    monkeypatch.setattr(runner, "execute_as_agent", executed)
    before = _counts(paying.connect, paying.tenant)
    assert paying.run()["confirmed"] == 0
    assert queued == [True]  # the job was written, and is gone
    assert pay.jobs(paying) == [] and candidates(paying) == []
    assert _counts(paying.connect, paying.tenant) == before and _rows(paying.connect, paying.tenant, "live") == []
    assert shadow(paying, paying.paid_line)["evidence"]["notActed"]


# ------------------------------------------------------------------------------------------------ evidence in shadow

def test_in_shadow_the_lane_collects_evidence_for_the_lines_it_would_match(books):
    with books.connect() as db:
        policy_store.set_lane(db, books.users["admin"], books.tenant, LANE, "shadow")
    match, far = books.bill(), books.bill(BINA, "70.00")
    lines = books.line(), books.line("70.00", "IBG UNKNOWN")
    books.run()
    assert f"shadow:{LANE}" in shadow(books, lines[0])["reasons"]
    assert f"shadow:{LANE}" not in shadow(books, lines[1])["reasons"]
    for line, record in zip(lines, (match, far), strict=True):
        decide(books, suggest(books, line, record))
    with books.connect() as db:
        assert outcomes.record(db, books.tenant)["recorded"] == 2
        found = [row["detail"]["lanes"] for row in db.execute("""SELECT e.detail FROM agent_action_events e
            JOIN agent_actions a ON a.id=e.action_id WHERE e.tenant_id=%s AND e.event_type=%s ORDER BY a.seq""",
                                                              (books.tenant, outcomes.EVENT)).fetchall()]
    assert sorted(found, key=len) == [{}, {LANE: "tier1"}]


# ------------------------------------------------------------------------------------------------ time

def test_a_full_run_of_two_hundred_lines_stays_quick(books):
    """The facts are worked out for every line even while the lane is off."""
    for number in range(200):
        books.bill(f"Supplier{chr(97 + number // 26)}{chr(97 + number % 26)} Sdn Bhd", f"{1000 + number}.00")
        books.line(f"{1000 + number}.00", "IBG UNKNOWN")
    started = time.monotonic()
    outcome = books.run()
    elapsed = time.monotonic() - started
    print(f"AG-25: 200 lines and 200 bills in {elapsed:.1f} s")
    assert outcome["proposed"] == 200 and elapsed < 60
