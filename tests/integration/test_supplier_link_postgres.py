"""RAG-01: the near-match supplier lookup and the Bills agent's shadow link proposals (docs/specs/RAG-01.md).

- The lookup tries the tax number printed on the document first, then pg_trgm similarity on the name with company
  endings removed; each candidate has a score and a basis; only the actor's company and its active suppliers count.
- For a ready bill that fails ``supplier_known``, the playbook stores one tier 3 shadow proposal to link the best
  candidate; none when no candidate reaches the threshold or the top is shared; none twice; none with AGENTS off.
- A near match NEVER makes ``supplier_known`` pass, checked with look-alike suppliers through the real fact.
- The threshold is a setting, with a floor.
- The measure: the synthetic world's name variants on the hold-out companies (co6-co10).

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import hashlib
import json
from uuid import uuid4

import pytest

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from ai.synthetic.world.books import build_world
from services.agents import dispatcher, policy_store, runner
from services.agents.facts import suppliers as supplier_facts
from services.agents.facts.policy import FactContext
from services.agents.playbooks import supplier_link as playbook
from services.agents.principals import ensure_agent_users
from services.agents.retrieval import suppliers as retrieval
from tests.integration.test_uat_d5_d7_postgres import company, database  # noqa: F401  (pytest fixtures)

pytestmark = pytest.mark.runtime_defaults

HOLD_OUT = ("co6", "co7", "co8", "co9", "co10")  # co1-co5 tuned DEFAULT_THRESHOLD
ENDINGS = (" Sdn. Bhd.", " PLT", " Trading", " Enterprise")
SHORT = {"Sdn. Bhd.": "S/B", "Trading": "Trdg", "Enterprise": "Ent", "PLT": "P.L.T"}
OTHER_ENDING = {"Sdn. Bhd.": "Enterprise", "PLT": "Sdn. Bhd.", "Trading": "Sdn. Bhd.", "Enterprise": "Trading",
                "": "Sdn. Bhd."}


@pytest.fixture
def agents_on(monkeypatch, database):
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.delenv(retrieval.THRESHOLD_SETTING, raising=False)
    monkeypatch.setattr(playbook, "_connect", database)


# ------------------------------------------------------------------------------------------------ helpers

def _vendor(db, tenant, name, *, ssm=None, tin=None, active=True):
    vendor = db.execute("""INSERT INTO vendors(tenant_id,vendor_name,registration_number,is_active)
        VALUES (%s,%s,%s,%s) RETURNING id::text AS id""", (tenant, name, ssm, active)).fetchone()["id"]
    if tin:  # where the contacts import keeps a supplier's TIN
        db.execute("""INSERT INTO supplier_contacts(tenant_id,vendor_id,contact_name,role,notes)
            VALUES (%s,%s,%s,'accounts',%s)""", (tenant, vendor, name, json.dumps({"source": "test", "tin": tin})))
    return vendor


def _bill(db, tenant, owner, supplier, *, tax_number=None, status="extracted", revision=1):
    """A ready supplier bill with a current extraction that names ``supplier`` (and prints ``tax_number``)."""
    document = db.execute("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,
            mime_type,file_size_bytes,file_hash_sha256,status,content_revision)
        VALUES (%s,%s,'bill.pdf','bill','accounts_payable','synthetic/bill.pdf','application/pdf',100,%s,%s,%s)
        RETURNING id::text AS id""", (tenant, owner, hashlib.sha256(uuid4().bytes).hexdigest(), status,
                                       revision)).fetchone()["id"]
    extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
        VALUES (%s,1,true,'parser_only','{}'::jsonb) RETURNING id""", (document,)).fetchone()["id"]
    for key, label, value in (("supplier_name", "Supplier", supplier), ("supplier_tax_id", "Supplier TIN", tax_number)):
        if value is not None:
            db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,
                    extraction_state,raw_value,normalized_value,current_value)
                VALUES (%s,%s,%s,%s,'resolved',%s,%s,%s)""", (extraction, document, key, label, value, value, value))
    return document


def _known(db, tenant, document) -> bool:
    """``supplier_known`` exactly as the policy engine calls it."""
    return supplier_facts.supplier_known(FactContext(db=db, tenant_id=tenant, snapshot={},
                                                     inputs={"documentId": document}))


def _proposals(connect, tenant):
    with connect() as db:
        return [dict(row) for row in db.execute("""SELECT * FROM agent_actions WHERE tenant_id=%s AND action=%s
            ORDER BY seq""", (tenant, playbook.ACTION)).fetchall()]


def _setup(company):
    connect, tenant, users, _, _ = company
    with connect() as db:
        agents = ensure_agent_users(db, tenant)
    return connect, tenant, users, agents


# ------------------------------------------------------------------------------------------------ the lookup

def test_company_endings_are_removed_from_the_end_only():
    assert retrieval.strip_endings("Kedai Ali Sdn. Bhd.") == "kedai ali"
    assert retrieval.strip_endings("KEDAI ALI S/B") == "kedai ali"
    assert retrieval.strip_endings("Kedai Ali Trading Sdn Bhd") == "kedai ali"
    assert retrieval.strip_endings("Kedai Ali Enterprise") == "kedai ali"
    assert retrieval.strip_endings("Kedai Ali P.L.T.") == "kedai ali"
    assert retrieval.strip_endings("Trading Post Kedai") == "trading post kedai"  # not at the end: kept
    assert retrieval.strip_endings("Enterprise") == "enterprise"  # never strips a name to nothing
    assert retrieval.strip_endings(None) == ""


def test_the_threshold_is_a_setting_with_a_floor(monkeypatch):
    monkeypatch.delenv(retrieval.THRESHOLD_SETTING, raising=False)
    assert retrieval.threshold() == retrieval.DEFAULT_THRESHOLD
    for raw, expected in (("0.8", 0.8), ("0.1", retrieval.MIN_THRESHOLD), ("lots", retrieval.DEFAULT_THRESHOLD),
                          ("1.5", retrieval.DEFAULT_THRESHOLD), ("nan", retrieval.DEFAULT_THRESHOLD)):
        monkeypatch.setenv(retrieval.THRESHOLD_SETTING, raw)
        assert retrieval.threshold() == expected, raw


def test_the_tax_number_comes_first_then_the_name(company, agents_on):
    connect, tenant, _users, agents = _setup(company)
    with connect() as db:
        ali = _vendor(db, tenant, "Kedai Ali Enterprise", tin="C2581234567")
        bakar = _vendor(db, tenant, "Kedai Abu Bakar Sdn. Bhd.", ssm="202301009876")
        _vendor(db, tenant, "Syarikat Lain Trading")
        actor = agents["bills"]
        # The printed TIN is Ali's, written with spaces; the name is closer to Abu Bakar's.
        found = retrieval.candidates(db, actor, name="Kedai Abu Bakr S/B", tax_numbers=["C 2581 234567"])
        assert [(c.vendor_id, c.basis) for c in found][:2] == [(ali, retrieval.TAX_NUMBER),
                                                               (bakar, retrieval.NAME_SIMILARITY)]
        assert found[0].score == 1.0 and 0.7 <= found[1].score < 1.0
        assert retrieval.best(found).vendor_id == ali
        # The registration number counts too, and a number too short to be one never matches.
        by_ssm = retrieval.candidates(db, actor, name=None, tax_numbers=["2023-0100-9876"])
        assert [(c.vendor_id, c.basis) for c in by_ssm] == [(bakar, retrieval.TAX_NUMBER)]
        assert retrieval.candidates(db, actor, name=None, tax_numbers=["12345"]) == []
        # Without a number, the name alone; a name that is not close finds nothing.
        assert retrieval.best(retrieval.candidates(db, actor, name="KEDAI ALI ENT.")).vendor_id == ali
        assert retrieval.candidates(db, actor, name="Totally Different Hardware") == []


def test_only_the_actors_company_and_its_active_suppliers_are_candidates(company, agents_on):
    connect, tenant, users, agents = _setup(company)
    with connect() as db:
        other = users["outsider"]["tenant_id"]
        theirs = _vendor(db, other, "Kedai Ali Enterprise", tin="C2581234567")
        _vendor(db, tenant, "Kedai Ali Trading", tin="C2581234567", active=False)
        assert retrieval.candidates(db, agents["bills"], name="Kedai Ali Enterprise", tax_numbers=["C2581234567"]) \
            == []
        assert [c.vendor_id for c in retrieval.candidates(db, users["outsider"], name="Kedai Ali S/B")] == [theirs]
        with pytest.raises(retrieval.LookupRefused):
            retrieval.candidates(db, {"role": "super_admin", "tenant_id": None}, name="Kedai Ali Enterprise")


# ------------------------------------------------------------------------------------------------ the proposals

def test_a_look_alike_supplier_never_passes_supplier_known(company, agents_on):
    """The plan's rule (5.13): a near match is a proposal for a person and never makes the fact pass."""
    connect, tenant, users, _agents = _setup(company)
    with connect() as db:
        real = _vendor(db, tenant, "Kedai Runcit Ali Bin Abu Enterprise", tin="C2581234567")
        look_alikes = {name: _bill(db, tenant, users["accountant"]["id"], name) for name in (
            "Kedai Runcit Ali Bin Abu Sdn. Bhd.",  # the same words, another company form: another legal person
            "Kedai Runcit Aii Bin Abu Enterprise",  # one letter changed
            "Kedai Rumcit Ali Bin Abu Enterprise",
            "KedaiRuncit Ali Bin Abu Enterprise",  # one space gone
        )}
        exact = _bill(db, tenant, users["accountant"]["id"], "KEDAI RUNCIT ALI BIN ABU ENTERPRISE.")  # normalised
        assert not any(_known(db, tenant, doc) for doc in look_alikes.values())
        assert _known(db, tenant, exact) is True
    outcome = playbook.process(tenant)
    assert outcome["proposed"] == len(look_alikes) and outcome["looked"] == len(look_alikes) + 1
    rows = _proposals(connect, tenant)
    assert {row["subject_id"] for row in rows} == set(look_alikes.values())  # the exact one needs no proposal
    for row in rows:
        assert (row["tier"], row["mode"], row["effect_class"], row["agent_key"]) == ("tier3", "shadow", "draft",
                                                                                     "bills")
        assert row["arguments"]["vendorId"] == real and row["proposal"]["link"]["vendorId"] == real
        assert row["proposal"]["supplierKnown"] == {"passed": False, "codes": [supplier_facts.NOT_ON_LIST]}
        assert "Kedai" not in json.dumps(row["proposal"])  # ids and scores only: no names in the agent log
    with connect() as db:  # still not known after the proposal: only a person's link changes that
        assert not any(_known(db, tenant, doc) for doc in look_alikes.values())
        with pytest.raises(runner.RunnerRefusal) as caught:
            runner.decide(db, dict(users["admin"]), rows[0]["id"], "approved", "looks right")
        assert caught.value.code == "AGENT_ACTION_SHADOW"
        assert db.execute("SELECT count(*) AS n FROM standardised_records WHERE tenant_id=%s",
                          (tenant,)).fetchone()["n"] == 0


def test_no_proposal_without_a_single_best_candidate(company, agents_on):
    connect, tenant, users, _agents = _setup(company)
    with connect() as db:
        _vendor(db, tenant, "Kedai Ali Trading")
        _vendor(db, tenant, "Kedai Ali Enterprise")  # both are "kedai ali" without their endings
        _vendor(db, tenant, "Bengkel Rahman Sdn. Bhd.", tin="IG1234567890")
        _vendor(db, tenant, "Bengkel Rahim Sdn. Bhd.", tin="IG1234567890")  # one TIN on two suppliers
        _vendor(db, tenant, "Klinik Gigi Ceria Sdn. Bhd.", active=False)
        owner = users["accountant"]["id"]
        unknown = [_bill(db, tenant, owner, "Kedai Ali S/B"),  # a tie
                   _bill(db, tenant, owner, "Bengkel R. S/B", tax_number="IG1234567890"),  # a tie on the TIN
                   _bill(db, tenant, owner, "Pustaka Hijau Books"),  # nothing close
                   _bill(db, tenant, owner, None)]  # no supplier name
        _bill(db, tenant, owner, "Klinik Gigi Ceria Sdn. Bhd.")  # an inactive supplier: a person reactivates it
    assert playbook.process(tenant) == {"proposed": 0, "looked": 5, "run": None}
    assert _proposals(connect, tenant) == []
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM agent_runs WHERE tenant_id=%s", (tenant,)).fetchone()["n"] == 0
        assert not any(_known(db, tenant, doc) for doc in unknown)


def test_through_the_dispatcher_once_per_revision_and_never_when_off_or_stopped(company, agents_on, monkeypatch):
    connect, tenant, users, _agents = _setup(company)
    handlers = {key: handler for key, handler in dispatcher.discover().items() if key == playbook.JOB_TYPE}
    assert set(handlers) == {playbook.JOB_TYPE}
    with connect() as db:
        _vendor(db, tenant, "Kedai Ali Enterprise")
        first = _bill(db, tenant, users["accountant"]["id"], "Kedai Ali S/B")
        assert playbook.queue(db, tenant) is True
        assert playbook.queue(db, tenant) is False  # one waiting job per company
    assert dispatcher.run_one(handlers, connect)["outcome"] == "succeeded"
    assert len(_proposals(connect, tenant)) == 1
    with connect() as db:
        run = db.execute("SELECT * FROM agent_runs WHERE tenant_id=%s", (tenant,)).fetchone()
        assert (run["mode"], run["model"], run["provider"], run["status"]) == ("shadow", None, None, "succeeded")
        assert playbook.queue(db, tenant) is True
    assert dispatcher.run_one(handlers, connect)["outcome"] == "succeeded"
    assert len(_proposals(connect, tenant)) == 1  # the same revision: nothing new
    with connect() as db:  # a new content revision gets its own proposal
        db.execute("UPDATE documents SET content_revision=2 WHERE id=%s", (first,))
    assert playbook.process(tenant)["proposed"] == 1
    assert [row["proposal"]["contentRevision"] for row in _proposals(connect, tenant)] == [1, 2]

    with connect() as db:
        _bill(db, tenant, users["accountant"]["id"], "Kedai Ali Ent")
        policy_store.pause(db, dict(users["admin"]), tenant, policy_store.stop_key("company"), "RAG-01 test stop")
        assert playbook.queue(db, tenant) is False
    assert playbook.process(tenant)["skipped"] == playbook.STOPPED
    monkeypatch.setenv("AGENTS", "off")
    assert playbook.run({"tenant_id": tenant}) == {"proposed": 0, "looked": 0, "skipped": playbook.AGENTS_OFF}
    assert len(_proposals(connect, tenant)) == 2


# ------------------------------------------------------------------------------------------------ the measure

def _split(name):
    for ending in ENDINGS:
        if name.endswith(ending):
            return name[:-len(ending)], ending.strip()
    return name, ""


def _variants(name):
    """The plan's variants: spelling, spacing, "S/B" (or the short form of the ending), a missing ending."""
    core, end = _split(name)
    words = core.split()
    at = max(range(len(words)), key=lambda i: len(words[i]))
    cut = len(words[at]) // 2
    tail = f" {end}" if end else ""
    out = {"spelling": " ".join([*words[:at], words[at][:cut] + words[at][cut + 1:], *words[at + 1:]]) + tail,
           "spacing": words[0] + " ".join(words[1:]) + tail,
           "missing_ending": core}
    if end:
        out["short_ending"] = f"{core} {SHORT[end]}"
    return out


def _look_alikes(name):
    core, end = _split(name)
    first, *rest = core.split()
    for old, new in (("i", "l"), ("m", "rn"), ("o", "0")):
        if old in first:
            first = first.replace(old, new, 1)
            break
    else:
        first += "s"
    tail = f" {end}" if end else ""
    return {"other_ending": f"{core} {OTHER_ENDING[end]}", "one_letter": " ".join([first, *rest]) + tail}


def test_measure_on_the_worlds_hold_out_suppliers(database, monkeypatch):
    """Found and wrong proposals on the hold-out companies' name variants at the default threshold, and zero
    look-alikes or other companies' supplier names that pass ``supplier_known``."""
    monkeypatch.delenv(retrieval.THRESHOLD_SETTING, raising=False)
    world = build_world("full")
    books = {b.code: [c for c in b.contacts if c.role == "supplier"] for b in world.companies}
    tally = dict.fromkeys(("variants", "found", "wrong", "missed", "exact", "look_alikes", "look_alikes_proposed",
                           "strangers", "stranger_proposals", "near_matches_known"), 0)
    with database() as db:
        for code in HOLD_OUT:
            tag = uuid4().hex
            tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email) VALUES (%s,%s,%s)
                RETURNING id::text AS id""", (f"RAG-01 {code} {tag[:6]}", tag[:12], f"{tag}@example.test")
                                ).fetchone()["id"]
            actor = {"tenant_id": tenant, "role": "agent"}
            ids = {c.name: _vendor(db, tenant, c.name, ssm=c.ssm, tin=c.tin) for c in books[code]}
            document = {"id": str(uuid4()), "kind": "bill", "category": "accounts_payable"}

            def known(text, tenant=tenant, document=document):
                fields = [{"field_key": "supplier_name", "extraction_state": "resolved", "current_value": text}]
                return supplier_facts.supplier_known_result(db, tenant, document, fields)["passed"]

            def chosen(text, actor=actor):
                return retrieval.best(retrieval.candidates(db, actor, name=text))

            for contact in books[code]:
                for text in _variants(contact.name).values():
                    if known(text):  # the same name once normalised: supplier_known passes, nothing to propose
                        tally["exact"] += 1
                        continue
                    tally["variants"] += 1
                    pick = chosen(text)
                    tally["missed" if pick is None else "found" if pick.vendor_id == ids[contact.name] else "wrong"] += 1
                for text in _look_alikes(contact.name).values():
                    tally["look_alikes"] += 1
                    tally["near_matches_known"] += known(text)
                    tally["look_alikes_proposed"] += chosen(text) is not None
            for other, contacts in books.items():
                if other != code:
                    for contact in contacts:
                        tally["strangers"] += 1
                        tally["near_matches_known"] += known(contact.name)
                        tally["stranger_proposals"] += chosen(contact.name) is not None
        db.rollback()
    print(f"RAG-01 measure, hold-out co6-co10, threshold {retrieval.DEFAULT_THRESHOLD}: {tally}")
    assert tally["near_matches_known"] == 0
    assert tally["wrong"] == 0 and tally["stranger_proposals"] == 0
    assert tally["found"] >= 0.95 * tally["variants"]
