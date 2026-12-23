"""AG-05 settings gap: suppliers and customers the agents leave to people (docs/specs/AG-05-settings-gap.md).

Against PostgreSQL (TEST_DATABASE_URL, loopback only) and with the books of the lanes' own tests: the settings routes,
then every shipped lane when it decides and again when it runs. Lanes are live only inside these tests. Synthetic data.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb

import main  # noqa: F401  (first: it registers the routes)
from services.agents import lanes as lane_registry
from services.agents import ledger, policy, policy_store, runner
from services.agents.facts import contacts
from services.agents.playbooks import bills
from services.agents.principals import ensure_agent_users
from services.agents.registry import default_registry
from services.routes.agents import policy as policy_routes
from tests.integration import test_agent_bank_match_postgres as reference_tests
from tests.integration import test_agent_bank_match_unique_postgres as unique_tests
from tests.integration import test_agent_bank_payment_postgres as payment_tests
from tests.integration import test_agent_bill_known_supplier_postgres as known_tests
from tests.integration import test_agent_bill_prepare_postgres as prepare_tests
from tests.integration.test_agent_stop_races_postgres import _beside
from tests.integration.test_uat_d5_d7_postgres import insert_record, ok

pytestmark = pytest.mark.runtime_defaults

# Fixtures, by the names their own modules give them where another fixture asks for them by name.
database, company, books = prepare_tests.database, prepare_tests.company, prepare_tests.books
trusted, known, both = known_tests.trusted, known_tests.known, known_tests.both
agents_on = reference_tests.agents_on
payment_books, match_books = payment_tests.books, unique_tests.books

SETTINGS, POLICY = "/api/agents/policy/settings", "/api/agents/policy"
FAILED = f"failed:{policy.CONTACT_FACT}"
EXCLUDED = "AGENT_ACTION_CONTACT_EXCLUDED"
SUPPLIER = prepare_tests.SUPPLIER


# ------------------------------------------------------------------------------------------------ helpers

@pytest.fixture(autouse=True)
def _routes(company, monkeypatch):
    monkeypatch.setattr(policy_routes, "connect", company[0])


def _contact(connect, tenant, name, table="vendors", active=True):
    column = {"vendors": "vendor_name", "customers": "customer_name"}[table]
    with connect() as db:
        return str(db.execute(f"INSERT INTO {table}(tenant_id,{column},is_active) VALUES (%s,%s,%s) RETURNING id",
                              (tenant, name, active)).fetchone()["id"])


def _exclude(connect, tenant, admin, suppliers=(), customers=()):
    """The lists saved as the screen saves them: whole, on top of the version that was read."""
    with connect() as db:
        return policy_store.save_settings(
            db, admin, tenant, {"excludedSupplierIds": list(suppliers), "excludedCustomerIds": list(customers)},
            expected_policy_id=policy_store.view(db, tenant)["policyId"])


def _hide(books, *vendors):
    return _exclude(books["connect"], books["tenant"], books["admin_user"], vendors)


def _code(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert (detail["code"], bool(detail["requestId"])) == (code, True), detail


def _put(request, actor="admin", expected=..., **settings):
    if expected is ...:
        expected = ok(request("GET", POLICY))["policyId"]
    body = {"settings": settings, **({} if expected is None else {"expectedPolicyId": expected})}
    return request("PUT", SETTINGS, actor, json=body)


# ------------------------------------------------------------------------------------------------ the settings

def test_a_local_admin_saves_the_lists_as_a_new_audited_version(company):
    connect, tenant, _users, _accounts, request = company
    vendor, customer = _contact(connect, tenant, "Alpha"), _contact(connect, tenant, "Buyer", "customers")
    before = ok(request("GET", POLICY))["settings"]
    assert (before["excludedSupplierIds"], before["excludedCustomerIds"]) == ([], [])
    _code(_put(request, "accountant", excludedSupplierIds=[vendor]), 403, "AGENT_POLICY_ROLE")
    saved = ok(_put(request, excludedSupplierIds=[vendor], excludedCustomerIds=[customer]))
    assert (saved["source"], saved["version"]) == ("company", 1)
    assert saved["settings"] == {**before, "excludedSupplierIds": [vendor], "excludedCustomerIds": [customer]}
    with connect() as db:
        entry = db.execute("""SELECT details FROM audit_logs WHERE tenant_id=%s
            AND action='agent_policy.settings_saved'""", (tenant,)).fetchone()["details"]
    assert vendor in str(entry) and customer in str(entry)
    _code(_put(request, excludedSupplierIds=[vendor]), 409, "AGENT_POLICY_NO_CHANGE")
    cleared = ok(_put(request, excludedSupplierIds=[]))
    assert (cleared["version"], cleared["settings"]["excludedSupplierIds"]) == (2, [])


def test_only_contacts_of_this_company_on_the_right_list(company):
    connect, tenant, users, _accounts, request = company
    vendor, customer = _contact(connect, tenant, "Alpha"), _contact(connect, tenant, "Buyer", "customers")
    foreign = users["outsider"]["tenant_id"]
    theirs = _contact(connect, foreign, "Alpha"), _contact(connect, foreign, "Buyer", "customers")
    for settings in ({"excludedSupplierIds": [vendor, theirs[0]]}, {"excludedCustomerIds": [theirs[1]]},
                     {"excludedSupplierIds": [customer]}, {"excludedCustomerIds": [vendor]},
                     {"excludedSupplierIds": [str(uuid4())]}):
        _code(_put(request, **settings), 422, "AGENT_POLICY_CONTACT_UNKNOWN")
    _code(_put(request, excludedSupplierIds=[vendor, vendor]), 422, "AGENT_POLICY_INVALID")
    assert ok(request("GET", POLICY))["source"] == "defaults"


def test_an_inactive_contact_can_be_excluded_and_stays_excluded(company):
    connect, tenant, _users, _accounts, request = company
    vendor = _contact(connect, tenant, "Closed Trader", active=False)
    ok(_put(request, excludedSupplierIds=[vendor]))
    other = _contact(connect, tenant, "Alpha")
    saved = ok(_put(request, excludedSupplierIds=[vendor, other]))
    assert saved["settings"]["excludedSupplierIds"] == sorted([vendor, other])


def test_a_list_is_saved_only_on_top_of_the_version_that_was_read(company):
    connect, tenant, _users, _accounts, request = company
    vendor = _contact(connect, tenant, "Alpha")
    _code(_put(request, expected=None, excludedSupplierIds=[vendor]), 422, "AGENT_POLICY_VERSION_REQUIRED")
    _code(_put(request, expected=str(uuid4()), excludedSupplierIds=[vendor]), 409, "AGENT_POLICY_VERSION_CHANGED")
    _code(_put(request, expected="not-an-id", excludedSupplierIds=[vendor]), 422, "AGENT_POLICY_INVALID")
    ok(_put(request, expected=None, amountLimit="900.00"))  # the other settings save as they did


def test_two_people_saving_at_once_never_lose_an_exclusion(company):
    connect, tenant, _users, _accounts, request = company
    vendors = [_contact(connect, tenant, name) for name in ("Alpha", "Beta")]
    read, start = ok(request("GET", POLICY))["policyId"], threading.Barrier(2)

    def save(vendor):
        start.wait()
        return _put(request, expected=read, excludedSupplierIds=[vendor])

    with ThreadPoolExecutor(2) as pool:
        first, second = sorted(pool.map(save, vendors), key=lambda response: response.status_code)
    _code(second, 409, "AGENT_POLICY_VERSION_CHANGED")
    kept = ok(first)["settings"]["excludedSupplierIds"]
    assert len(kept) == 1 and ok(request("GET", POLICY))["settings"]["excludedSupplierIds"] == kept


def test_an_old_version_without_the_keys_reads_as_nobody_excluded(company):
    connect, tenant, users, _accounts, request = company
    old = policy_store.settings_json(policy_store.DEFAULT_SETTINGS)
    for key in ("excludedSupplierIds", "excludedCustomerIds", "receiptPaidFromAccountId"):
        del old[key]
    with connect() as db:
        db.execute("INSERT INTO autonomy_policies(tenant_id,version,settings,lanes,created_by) VALUES (%s,1,%s,'{}',%s)",
                   (tenant, Jsonb(old), users["admin"]["id"]))
    settings = ok(request("GET", POLICY))["settings"]
    assert (settings["excludedSupplierIds"], settings["receiptPaidFromAccountId"]) == ([], None)
    vendor = _contact(connect, tenant, "Alpha")
    assert ok(_put(request, excludedSupplierIds=[vendor]))["version"] == 2


# ------------------------------------------------------------------------------------------------ the bill lanes

def test_an_excluded_suppliers_bill_goes_to_a_person_in_both_bill_lanes(both):
    vendor = known_tests._vendor(both)
    _hide(both, vendor)
    document, revision = prepare_tests._bill(both)
    prepare_tests._propose(both, document, revision)
    found = prepare_tests._not_prepared(both, document)
    assert found["tier"] == "tier3"
    for step in found["proposal"]["steps"]:
        if step["action"] in (known_tests.SUBMIT, known_tests.POST):
            assert FAILED in step["reasons"], step
    _hide(both)  # taken off the list again: the lanes work as before
    document, revision = prepare_tests._bill(both)
    prepare_tests._propose(both, document, revision)
    assert known_tests.POST in prepare_tests._rows(both, document)


def test_another_suppliers_exclusion_changes_nothing_but_the_reason_given(known):
    _hide(known, _contact(known["connect"], known["tenant"], "Somebody Else"))
    document, revision = prepare_tests._bill(known)
    prepare_tests._propose(known, document, revision)
    posted = prepare_tests._rows(known, document)[known_tests.POST]
    assert posted["tier"] == "tier2" and f"passed:{policy.CONTACT_FACT}" in posted["reasons"]


@pytest.mark.parametrize("done", [0, 1, 2], ids=["submit", "approve", "post"])
def test_an_exclusion_added_after_the_decision_stops_each_step(known, done):
    document, _revision = prepare_tests._bill(known)
    rows = known_tests._chain(known, document, known_tests._journal(known, document))
    for name in known_tests.STEPS[:done]:
        assert known_tests._carry_out(known, rows[name]).status == "executed"
    _hide(known, known_tests._vendor(known))
    why = known_tests._refused(known, rows[known_tests.STEPS[done]], EXCLUDED)
    assert why == f"supplier:{contacts.EXCLUDED}"
    assert prepare_tests._one(known, "SELECT count(*) AS n FROM journal_headers WHERE source_id=%s", document)["n"] == 0


def test_an_exclusion_saved_during_the_run_waits_for_it(known):
    """The run holds the policy lock from before its last check until it commits, so the save comes after it."""
    document, _revision = prepare_tests._bill(known)
    rows = known_tests._chain(known, document, known_tests._journal(known, document))
    vendor, agents = known_tests._vendor(known), known_tests._agents(known)
    with known["connect"]() as running:
        running.execute("SELECT 1")  # one transaction for the whole chain, as the playbook's
        for name in known_tests.STEPS:
            done = runner.execute_as_agent(running, agents[known_tests.BY[name]], rows[name]["id"])
            assert done.status == "executed"
        with _beside(lambda: _hide(known, vendor)):
            payment_tests.somebody_waits(SimpleNamespace(connect=known["connect"]))
            running.commit()
    with known["connect"]() as db:
        assert policy_store.view(db, known["tenant"])["settings"]["excludedSupplierIds"] == [vendor]


# ------------------------------------------------------------------------------------------------ the match lanes

def test_the_unique_match_of_an_excluded_supplier_waits(match_books):
    book, admin = match_books, match_books.users["admin"]
    vendor = _contact(book.connect, book.tenant, unique_tests.ALPHA)
    book.bill()
    line = book.line()
    _exclude(book.connect, book.tenant, admin, [vendor])
    assert book.run()["confirmed"] == 0
    assert unique_tests.shadow(book, line)["tier"] == "tier3"
    assert unique_tests.candidates(book) == []
    _exclude(book.connect, book.tenant, admin)
    book.bill("Other Trader", "70.00")
    second = book.line("70.00", "IBG OTHER TRADER")
    assert book.run()["confirmed"] == 1, unique_tests.shadow(book, second)


def test_a_match_with_a_supplier_nobody_knows_waits_while_a_supplier_is_excluded(match_books):
    book = match_books
    _exclude(book.connect, book.tenant, book.users["admin"], [_contact(book.connect, book.tenant, "Somebody Else")])
    book.bill()  # Alpha is not on the supplier list
    book.line()
    assert book.run()["confirmed"] == 0


def test_an_excluded_customer_stops_only_the_customers_side(match_books):
    """The reference lane, on a line that pays a supplier bill: a customer's exclusion does not touch it."""
    book = match_books
    unique_tests.switch_on(book, reference_tests.LANE)
    buyer = _contact(book.connect, book.tenant, "Buyer", "customers")
    _exclude(book.connect, book.tenant, book.users["admin"], customers=[buyer])
    book.bill(reference="INV-7001")
    line = book.line(reference="INV-7001")
    ok(book.request("GET", f"{reference_tests.BANK}/{line}"))  # the rules store their candidate
    assert book.run()["confirmed"] == 1


def _match_action(book, record, line, lane):
    """A match decided by the policy and not carried out yet."""
    candidate = unique_tests.suggest(book, line, record)
    with book.connect() as db:
        agent, snap = ensure_agent_users(db, book.tenant)["bank"], policy_store.snapshot(db, book.tenant)
        action = default_registry().action("bank.confirm_match")
        args = action.args.model_validate({"candidateId": candidate, "expectedRevision": 1})
        proposal, plan_hash = action.plan(db, agent, args)
        return agent, ledger.append_action(
            db, agent, action=action.name, effect_class="status", tier="tier1", mode="live",
            subject=("reconciliation_candidate", candidate), arguments=args.model_dump(mode="json"),
            proposal=proposal, plan_hash=plan_hash, lane=lane, lane_owner_id=book.users["admin"]["id"],
            policy={"id": snap["id"], "version": snap["version"]})


@pytest.mark.parametrize("lane", [reference_tests.LANE, unique_tests.LANE])
@pytest.mark.parametrize("side", ["supplier", "customer"])
def test_an_exclusion_added_after_a_match_was_decided_stops_it(match_books, lane, side):
    book = match_books
    if lane != unique_tests.LANE:
        unique_tests.switch_on(book, lane)
    if side == "supplier":
        record, line = book.bill(), book.line()
        chosen = {"suppliers": [_contact(book.connect, book.tenant, unique_tests.ALPHA)]}
    else:
        with book.connect() as db:
            record = insert_record(db, book.users, category="accounts_receivable")
            db.execute("SET LOCAL session_replication_role=replica")  # a saved record is immutable: only this fixture
            db.execute("UPDATE standardised_records SET buyer_name='Buyer Sdn Bhd' WHERE id=%s", (record,))
        line = payment_tests.insert_bank_line(
            (book.connect, book.tenant, book.users, book.accounts, book.request), direction="money_in")
        chosen = {"customers": [_contact(book.connect, book.tenant, "Buyer Sdn. Bhd.", "customers")]}
    agent, row = _match_action(book, record, line, lane)
    _exclude(book.connect, book.tenant, book.users["admin"], **chosen)
    with pytest.raises(runner.RunnerRefusal) as caught, book.connect() as db:
        runner.execute_as_agent(db, agent, row["id"])
    assert (caught.value.status, caught.value.code, caught.value.why) == (409, EXCLUDED, f"{side}:{contacts.EXCLUDED}")
    assert [c["status"] for c in unique_tests.candidates(book)] == ["proposed"]
    _exclude(book.connect, book.tenant, book.users["admin"])  # not a final answer: nothing was written
    with book.connect() as db:
        assert runner.execute_as_agent(db, agent, row["id"]).status == "executed"


# ------------------------------------------------------------------------------------------------ the payment lane

def test_a_payment_to_an_excluded_supplier_is_proposed_to_a_person(payment_books):
    books = payment_books
    payment_tests.switch(books)
    item = payment_tests.matched(books)
    _exclude(books.connect, books.tenant, books.owner, [str(books.vendor)])
    payment_tests.work(books)
    row = payment_tests.only(payment_tests.rows(books, item.line))
    assert (row["mode"], row["tier"]) == ("live", "tier3") and FAILED in row["reasons"]
    assert payment_tests.payments(books) == []
    assert payment_tests.approve(books, row).status == "executed"  # a person still can


def test_an_exclusion_added_after_a_payment_was_decided_stops_it(payment_books, monkeypatch):
    books, real = payment_books, runner.execute_as_agent
    payment_tests.switch(books)
    item = payment_tests.matched(books)

    def excluded_first(db, agent, action_id, **kwargs):
        # On the job's own connection: it holds the policy lock, so nobody else can save now.
        policy_store.save_settings(db, books.owner, books.tenant, {"excludedSupplierIds": [str(books.vendor)]},
                                   expected_policy_id=policy_store.view(db, books.tenant)["policyId"])
        return real(db, agent, action_id, **kwargs)

    monkeypatch.setattr(runner, "execute_as_agent", excluded_first)
    payment_tests.work(books)
    row = payment_tests.only(payment_tests.rows(books, item.line))
    assert row["tier"] == "tier3" and EXCLUDED in str(row["evidence"])
    assert payment_tests.payments(books) == []


# ------------------------------------------------------------------------------------------------ whose document it is

def _why(connect, tenant, admin, inputs, **lists):
    _exclude(connect, tenant, admin, **lists)
    with connect() as db:
        return contacts.problem(db, tenant, policy_store.snapshot(db, tenant)["settings"], inputs)


def test_a_second_entry_an_inactive_entry_and_the_memory_all_lead_to_the_excluded_supplier(books):
    connect, tenant, admin = books["connect"], books["tenant"], books["admin_user"]
    document, _revision = prepare_tests._bill(books)
    inputs = {"documentId": document}
    first = known_tests._vendor(books)
    twin = _contact(connect, tenant, SUPPLIER.replace("Sdn Bhd", "Sdn. Bhd."), active=False)
    assert _why(connect, tenant, admin, inputs, suppliers=[twin]) == f"supplier:{contacts.EXCLUDED}"
    assert _why(connect, tenant, admin, inputs, suppliers=[first]) == f"supplier:{contacts.EXCLUDED}"
    remembered = _contact(connect, tenant, "Utility Headquarters", active=False)
    with connect() as db:
        db.execute("""INSERT INTO ai_supplier_memory(tenant_id,observed_name,normalized_name,vendor_id)
            VALUES (%s,%s,%s,%s)""", (tenant, SUPPLIER, contacts.normalize_vendor_name(SUPPLIER), remembered))
    assert _why(connect, tenant, admin, inputs, suppliers=[remembered]) == f"supplier:{contacts.EXCLUDED}"
    other = _contact(connect, tenant, "Somebody Else")
    assert _why(connect, tenant, admin, inputs, suppliers=[other]) is None
    assert _why(connect, tenant, admin, inputs) is None


def test_a_renamed_supplier_leaves_the_old_name_with_a_person(books):
    connect, tenant, admin = books["connect"], books["tenant"], books["admin_user"]
    document, _revision = prepare_tests._bill(books)
    vendor = known_tests._vendor(books)
    with connect() as db:
        db.execute("UPDATE vendors SET vendor_name='New Name Sdn Bhd', is_active=false WHERE id=%s", (vendor,))
    why = _why(connect, tenant, admin, {"documentId": document}, suppliers=[vendor])
    assert why == f"supplier:{contacts.UNKNOWN}"


def test_a_contact_that_cannot_be_told_is_never_taken_as_not_excluded(books):
    connect, tenant, admin = books["connect"], books["tenant"], books["admin_user"]
    stranger, _revision = prepare_tests._bill(books, supplier="Unknown Trading Sdn Bhd")
    lists = {"suppliers": [known_tests._vendor(books)]}
    unknown = f"supplier:{contacts.UNKNOWN}"
    assert _why(connect, tenant, admin, {"documentId": stranger}, **lists) == unknown
    line = payment_tests.insert_bank_line((connect, tenant, {"admin": admin}, None, None))
    with connect() as db:
        settings = policy_store.snapshot(db, tenant)["settings"]
        for inputs in ({"documentId": str(uuid4())}, {}, {"bankTransactionId": line}, {"recordId": str(uuid4())},
                       {"messageId": str(uuid4())}):
            assert contacts.problem(db, tenant, settings, inputs) == contacts.UNKNOWN, inputs


def test_a_link_a_person_accepted_counts(books):
    connect, tenant, admin = books["connect"], books["tenant"], books["admin_user"]
    document, _revision = prepare_tests._bill(books)
    linked = _contact(connect, tenant, "Linked By Hand")
    with connect() as db:
        db.execute("""INSERT INTO supplier_matches(tenant_id,document_id,vendor_id,candidate_name,source,decision)
            VALUES (%s,%s,%s,'Linked By Hand','manual','accepted')""", (tenant, document, linked))
    assert _why(connect, tenant, admin, {"documentId": document}, suppliers=[linked]) == f"supplier:{contacts.EXCLUDED}"


def test_another_companys_document_or_contact_is_never_read(books, company):
    connect, tenant, admin = books["connect"], books["tenant"], books["admin_user"]
    foreign = company[2]["outsider"]["tenant_id"]
    document, _revision = prepare_tests._bill(books)
    with connect() as db:
        settings = {"excludedSupplierIds": (known_tests._vendor(books),)}
        assert contacts.problem(db, foreign, settings, {"documentId": document}) == contacts.UNKNOWN
        assert contacts.problem(db, tenant, settings, {"documentId": document}) == f"supplier:{contacts.EXCLUDED}"
    assert admin["tenant_id"] == tenant


def test_a_check_that_breaks_stops_the_run(known, monkeypatch):
    document, _revision = prepare_tests._bill(known)
    rows = known_tests._chain(known, document, known_tests._journal(known, document))
    _hide(known, _contact(known["connect"], known["tenant"], "Somebody Else"))

    def broken(*_args):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(contacts, "problem", broken)
    assert known_tests._refused(known, rows[known_tests.SUBMIT], EXCLUDED) == contacts.UNAVAILABLE


def test_the_registry_cannot_replace_the_check(known):
    """The engine asks the function itself, so a registry with another answer under the same name changes nothing."""
    _hide(known, known_tests._vendor(known))
    document, _revision = prepare_tests._bill(known)
    shipped = default_registry()
    fake = SimpleNamespace(facts={**shipped.facts, policy.CONTACT_FACT: lambda _ctx: True})
    with known["connect"]() as db:
        snap = policy_store.snapshot(db, known["tenant"])
        facts = policy_store.gather_facts(db, known["tenant"], shipped.action(bills.POST_ACTION),
                                          {"documentId": document}, snap, registry=fake)
    assert facts[policy.CONTACT_FACT] is False
    assert policy.CONTACT_FACT not in {name for lane in lane_registry.registry().values() for name in lane.facts}
