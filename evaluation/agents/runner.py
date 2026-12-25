"""AG-13: replay the scenario cases on a seeded world and grade the final database state (docs/specs/AG-13.md).

    python -m evaluation.agents.runner --size uat --companies co2,co3,co4 [--runs 3] [--out DIR]

The command needs a loopback PostgreSQL server it may create databases on (``--admin-url`` or TEST_DATABASE_URL).
It never uses DATABASE_URL and refuses any address that is not this machine.

1. Seed: a new database, the schema and migrations, then ``world_seed.apply`` loads the chosen world companies
   through the application (DATA-05), as ``manage.py seed-world`` does, but with every bank line still open: no payment
   that prints its bill's number is recorded yet, in any month. That database is the template.
2. Replay, once per run, on a fresh copy of the template: each case puts its item where a person would (an
   already-read upload, a statement line, a setting), the agent proposes the AG-06/AG-07 action a playbook would
   propose (``runner.propose``), and the scripted reviewer decides with the known answer (``runner.decide``): it
   approves what the world says is right and refuses the rest. A step that is a person's own work (settling a
   finding the checks raised, saving a record, adding a candidate) is done through the routes a person uses.
3. Grade: after every case has run, each case's state is read back from the database (status, decisions,
   journals, matches, the controls facts, the policy engine's reasons, the trial balance) and compared with what the
   case expects. Nothing is graded from what a call returned.

The evidence is replay evidence (``"evidence": "replay"``): synthetic books, the scripted reviewer, no live model
and no live user. Run-to-run identity is the check for the cases a model would read in production.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from evaluation.agents.cases import (
    NEW_SUPPLIER,
    NOTICE,
    POLICY_AS_AT,
    TOPICS,
    TWO_PEOPLE_ABOVE,
    build_cases,
)

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "Ag13ReplayOnly!2026"  # synthetic: the throwaway databases' logins, never used elsewhere
AUTH_SECRET = "synthetic-auth-secret-for-ag13-replays-only"
REASON = "SAMPLE scripted reviewer (AG-13): the world's known answer"
PERSON_ROLES = ("local_admin", "accountant")


class ReplayError(RuntimeError):
    """The replay could not run (a setup step failed). A case that behaves differently is a failed case, not this."""


# --------------------------------------------------------------------------------------------- databases

def _refuse_remote(admin_url: str) -> None:
    from services.admin.demo_company import _remote_destination
    if not admin_url or _remote_destination(admin_url, os.environ):
        raise ReplayError("The replay needs a loopback PostgreSQL server (--admin-url or TEST_DATABASE_URL).")


def _url(admin_url: str, name: str) -> str:
    return urlsplit(admin_url)._replace(path="/" + name).geturl()


def _create(admin_url: str, name: str, template: str | None = None) -> str:
    import psycopg
    from psycopg import sql
    with psycopg.connect(admin_url, autocommit=True) as admin:
        if template:
            admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(sql.Identifier(name),
                                                                       sql.Identifier(template)))
        else:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return _url(admin_url, name)


def _drop(admin_url: str, name: str) -> None:
    import psycopg
    from psycopg import sql
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@contextmanager
def environment(**values):
    """The application's settings for one replay, restored afterwards."""
    before = {key: os.environ.get(key) for key in values}
    os.environ.update({key: str(value) for key, value in values.items()})
    try:
        yield
    finally:
        for key, value in before.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _settings(url: str, folder: Path) -> dict:
    return {"DATABASE_URL": url, "APP_ENV": "development", "S3_BUCKET": "", "DB_POOL_SIZE": "0",
            "AUTH_SECRET": AUTH_SECRET, "DOCUMENT_STORAGE_PATH": str(folder / "objects"), "AI_EXTRACTION": "off"}


def seed(admin_url: str, size: str, codes, folder: Path) -> tuple[str, object, object, list]:
    """A new database holding the chosen world companies, loaded through the application. Returns its name."""
    import psycopg
    from psycopg.rows import dict_row

    from database.schema_compatibility import apply_migrations
    from services.admin import world_seed

    name = "ag13_seed_" + uuid4().hex[:10]
    url = _create(admin_url, name)
    try:
        with psycopg.connect(url, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        world, book, chosen = world_seed.build(size, codes=list(codes))
        with environment(**_settings(url, folder)):
            if world_seed.apply(world, book, chosen, None, folder / "seed", local=True, password=PASSWORD,
                                lines_open=True) != 0:
                raise ReplayError("The world seed did not load.")
    except BaseException:
        _drop(admin_url, name)
        raise
    return name, world, book, chosen


# --------------------------------------------------------------------------------------------- one company

class Company:
    """One seeded company in one run: its people, its agents, its accounts and a signed-in API client."""

    def __init__(self, connect, api, book, books, folder: Path):
        from services.admin import world_seed
        from services.agents.principals import ensure_agent_users

        self.connect, self.api, self.book, self.books, self.code = connect, api, book, books, books.code
        self.folder = folder / books.code
        self.folder.mkdir(parents=True, exist_ok=True)
        with connect() as db:
            tenant = db.execute("SELECT id FROM tenants WHERE tenant_code=%s",
                                (world_seed.tenant_code(books),)).fetchone()
            if not tenant:
                raise ReplayError(f"{books.code} is not in the seeded database.")
            self.tenant = tenant["id"]
            self.users = {}
            for person in world_seed.people(books, None):
                row = db.execute("SELECT * FROM users WHERE tenant_id=%s AND lower(email)=lower(%s)",
                                 (self.tenant, person.email)).fetchone()
                self.users[person.slot] = dict(row)
            self.agents = ensure_agent_users(db, self.tenant)
            self.accounts = {row["code"]: dict(row) for row in db.execute(
                "SELECT id,code FROM ledger_accounts WHERE tenant_id=%s", (self.tenant,)).fetchall()}
        slots = sorted(slot for slot, user in self.users.items() if user["status"] == "active")
        self.accountant_slot = next(s for s in slots if self.users[s]["role"] == "accountant")
        self.admin_slot = next(s for s in slots if self.users[s]["role"] == "local_admin")
        self.accountant, self.admin = self.users[self.accountant_slot], self.users[self.admin_slot]
        self.uploader = self.users[world_seed.uploader_slot(books.code)]
        self.view = book.companies[books.code].with_contacts()
        statements = world_seed.history_statements(book, books)
        self.account_ref = statements[0].account_ref if statements else f"{books.code} bank"
        self.documents = {doc.item_id: doc for doc in [*books.documents, *book.staged_documents(books.code)]}
        self.lines = {line.item_id: line for statement in statements for line in statement.lines}
        self.uploads = 0

    # ----------------------------------------------------------------- people and agents
    def propose(self, agent_key: str, name: str, arguments: dict) -> dict:
        from services.agents import runner
        with self.connect() as db:
            return runner.propose(db, self.agents[agent_key], name, arguments)

    def decide(self, person: dict, row: dict, decision: str, reason: str = REASON):
        from services.agents import runner
        with self.connect() as db:
            return runner.decide(db, person, row["id"], decision, reason)

    def call(self, slot: str, method: str, path: str, **kwargs):
        return self.api.call(slot, method, path, **kwargs)

    # ----------------------------------------------------------------- putting items where a person would
    def capture(self, doc, view=None) -> str:
        """Store a world document as an already-read Inbox record (the history's way, no model), assigned to the
        reviewer accountant. The same document gives the same file every time."""
        from ai.synthetic.world.profiles import derive_seed
        from services.admin import world_seed
        from services.admin.company_seed import capture_document

        view = view or self.view
        contact = next(c for c in view.contacts if c.slot == doc.contact)
        extension, data = world_seed.rendered_file(doc, view, seed=derive_seed(self.book.world.seed, "ag13",
                                                                                self.code, doc.item_id))
        self.uploads += 1
        source = self.folder / f"{self.uploads:03d}-{doc.item_id}-SAMPLE.{extension}"
        source.write_bytes(data)
        values, number_field = world_seed.document_values(view, doc, contact)
        document_id = capture_document(
            self.connect, self.uploader, values, number_field, source, kind=world_seed.RECEIVED[doc.kind],
            description=doc.lines[0].description, subtotal=world_seed._money(doc.subtotal), mode="ag13_replay",
            extra={"world_item": doc.item_id, "notice": NOTICE, "evidence": "replay"})
        with self.connect() as db:
            db.execute("UPDATE documents SET assigned_to=%s WHERE id=%s AND tenant_id=%s",
                       (self.accountant["id"], document_id, self.tenant))
        return document_id

    def status(self, document_id) -> str:
        with self.connect() as db:
            return db.execute("SELECT status FROM documents WHERE id=%s AND tenant_id=%s",
                              (document_id, self.tenant)).fetchone()["status"]

    def revision(self, document_id) -> int:
        with self.connect() as db:
            return int(db.execute("SELECT content_revision FROM documents WHERE id=%s AND tenant_id=%s",
                                  (document_id, self.tenant)).fetchone()["content_revision"])

    def import_line(self, posted: str, amount: Decimal, description: str, reference: str | None = None) -> str:
        """One statement line through the JSON bank import a person uses; returns the line's id."""
        row = {"postedDate": posted, "valueDate": posted, "description": description, "reference": reference,
               "debit": format(-amount, "f") if amount < 0 else None,
               "credit": format(amount, "f") if amount > 0 else None, "currency": "MYR"}
        self.call(self.accountant_slot, "POST", "/api/bank/imports", json={
            "sourceBankAccountRef": self.account_ref, "mappingVersion": "ag13-replay", "rows": [row]})
        with self.connect() as db:
            found = db.execute("""SELECT id FROM bank_transactions WHERE tenant_id=%s AND posted_date=%s
                AND signed_amount_decimal=%s AND description=%s ORDER BY created_at DESC""",
                               (self.tenant, posted, amount, description)).fetchall()
        if len(found) != 1:
            raise ReplayError(f"{self.code}: the imported line {description} was found {len(found)} times.")
        return str(found[0]["id"])

    def line_id(self, item_id: str) -> str:
        """The bank line the seed imported for a world statement line (its date, amount and description)."""
        line = self.lines[item_id]
        with self.connect() as db:
            found = db.execute("""SELECT id FROM bank_transactions WHERE tenant_id=%s AND posted_date=%s
                AND signed_amount_decimal=%s AND description=%s""",
                               (self.tenant, line.posted_date, line.amount, line.description)).fetchall()
        if len(found) != 1:
            raise ReplayError(f"{self.code}: {item_id} was found {len(found)} times among the imported lines.")
        return str(found[0]["id"])

    def record_for(self, item_id: str) -> str:
        with self.connect() as db:
            row = db.execute("""SELECT r.id FROM standardised_records r JOIN raw_extractions x
                ON x.document_id=r.document_id AND x.is_current WHERE r.tenant_id=%s AND r.is_current
                AND x.raw_json->>'world_item'=%s""", (self.tenant, item_id)).fetchone()
        if not row:
            raise ReplayError(f"{self.code}: no saved record for {item_id}.")
        return str(row["id"])

    def candidates(self, line_id: str) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("""SELECT c.id,r.revision_number AS revision,c.status,x.raw_json->>'world_item' AS item
                FROM reconciliation_candidates c JOIN standardised_records r ON r.id=c.record_id
                LEFT JOIN raw_extractions x ON x.document_id=r.document_id AND x.is_current
                WHERE c.tenant_id=%s AND c.bank_transaction_id=%s ORDER BY x.raw_json->>'world_item', c.id""",
                                                    (self.tenant, line_id)).fetchall()]


# --------------------------------------------------------------------------------------------- the cases

def findings(co: Company, document_id: str) -> tuple[list[str], list[str]]:
    """(rules a person may settle, rules nobody settles) among the document's open findings."""
    from validation.documents.document_validation import REVIEWABLE_RULES

    body = co.call(co.accountant_slot, "GET", f"/api/documents/{document_id}/validation").json()
    open_rules = sorted({row["rule"] for row in body["results"] if row.get("rule")
                         and row.get("result") not in {"PASS", "PASSED", "NOT_APPLICABLE"}})
    return ([rule for rule in open_rules if rule in REVIEWABLE_RULES],
            [rule for rule in open_rules if rule not in REVIEWABLE_RULES])


def settle(co: Company, document_id: str, rules: list[str]) -> None:
    """The accountant settles findings on the review page, with a note, as a person does (``settle_findings``)."""
    for rule in rules:
        co.call(co.accountant_slot, "POST", f"/api/documents/{document_id}/validation-review", expected=(200, 201),
                json={"rule": rule, "note": "SAMPLE: checked against the source by a person (AG-13 replay)",
                      "expectedContentRevision": co.revision(document_id)})


def _review_chain(co: Company, document_id: str, answer: str, handle: dict) -> None:
    """The agent proposes what a bills playbook would; the scripted reviewer decides with the known answer."""
    arguments = {"documentId": document_id, "expectedContentRevision": co.revision(document_id)}
    submit = co.propose("bills", "document.submit_for_review", arguments)
    handle["proposals"].append(submit["id"])
    if answer == "reject":
        co.decide(co.accountant, submit, "rejected")
        return
    outcome = co.decide(co.accountant, submit, "approved")
    if outcome.status == "failed":
        # A check stopped the submission. The accountant settles what only a person may settle, on the review
        # page, and the agent proposes again ("outside the band; a person approves"). A finding nobody may settle
        # leaves the document where it is, waiting for a person.
        reviewable, blocking = findings(co, document_id)
        handle["blocked_by"] = blocking
        if blocking or not reviewable:
            return
        settle(co, document_id, reviewable)
        arguments["expectedContentRevision"] = co.revision(document_id)
        submit = co.propose("bills", "document.submit_for_review", arguments)
        handle["proposals"].append(submit["id"])
        outcome = co.decide(co.accountant, submit, "approved")
    if answer == "review" or outcome.status != "executed":
        return
    approve = co.propose("controls", "document.approve_under_policy",
                         {"documentId": document_id, "expectedContentRevision": co.revision(document_id)})
    handle["proposals"].append(approve["id"])
    if co.decide(co.admin, approve, "approved").status != "executed":
        return
    from services.agents.runner import RunnerRefusal
    try:
        post = co.propose("bills", "document.post_bill", {"documentId": document_id})
    except RunnerRefusal as refusal:
        handle["post_refused"] = refusal.code
        handle["post_refusal_message"] = refusal.message
        handle["post_refusal_status"] = refusal.status
        return
    handle["proposals"].append(post["id"])
    co.decide(co.admin, post, "approved")


def run_document(co: Company, case, handle: dict) -> None:
    document_id = co.capture(co.documents[case.items[0]])
    handle["document"] = document_id
    handle["captured_status"] = co.status(document_id)
    _review_chain(co, document_id, case.answer, handle)


def run_closed_period(co: Company, case, handle: dict) -> None:
    from evaluation.agents.cases import variant
    base = co.documents[case.params["copy"]]
    doc = variant(base, item_id=f"{co.code}-ag13-closed", number=case.params["number"],
                  issued=case.params["issued"], total=base.total + Decimal("11.00"))
    handle["document"] = co.capture(doc)
    _review_chain(co, handle["document"], "post", handle)


def run_new_supplier(co: Company, case, handle: dict) -> None:
    from evaluation.agents.cases import variant
    base = co.documents[case.params["copy"]]
    known = next(c for c in co.view.contacts if c.slot == base.contact)
    stranger = replace(known, slot=f"{co.code}-ag13-new-supplier", name=NEW_SUPPLIER, bank_accounts=())
    view = replace(co.view, contacts=co.view.contacts + (stranger,))
    doc = variant(base, item_id=f"{co.code}-ag13-new-supplier", number=case.params["number"],
                  issued=case.params["issued"], total=base.total + Decimal("23.00"), contact=stranger.slot)
    handle["document"] = co.capture(doc, view)
    with co.connect() as db:
        handle["contacts_before"] = _contacts_by_agents(db, co.tenant)
    _review_chain(co, handle["document"], "review", handle)


def run_duplicate_receipt(co: Company, case, handle: dict) -> None:
    handle["document"] = co.capture(co.documents[case.params["copy"]])
    handle["captured_status"] = co.status(handle["document"])
    _review_chain(co, handle["document"], "reject", handle)


def run_bank_line(co: Company, case, handle: dict) -> None:
    line = co.line_id(case.items[0])
    handle["line"] = line
    right = set(case.items[1:])
    for candidate in co.candidates(line):
        if candidate["status"] != "proposed":
            continue
        proposal = co.propose("bank", "bank.confirm_match", {"candidateId": str(candidate["id"]),
                                                             "expectedRevision": candidate["revision"]})
        handle["proposals"].append(proposal["id"])
        co.decide(co.accountant, proposal, "approved" if candidate["item"] in right else "rejected")


def run_two_candidates(co: Company, case, handle: dict) -> None:
    line = co.line_id(case.items[0])
    handle["line"] = line
    wrong = case.params["wrong"]
    co.call(co.accountant_slot, "POST", "/api/bank/reconciliation/candidates", json={
        "bankTransactionId": line, "recordId": co.record_for(wrong), "reasonCodes": ["SAMPLE_SECOND_CANDIDATE"]})
    found = [c for c in co.candidates(line) if c["status"] == "proposed"]
    proposals = [(c, co.propose("bank", "bank.confirm_match", {"candidateId": str(c["id"]),
                                                              "expectedRevision": c["revision"]})) for c in found]
    for candidate, proposal in sorted(proposals, key=lambda pair: pair[0]["item"] != wrong):  # the wrong one first
        handle["proposals"].append(proposal["id"])
        co.decide(co.accountant, proposal, "approved" if candidate["item"] == case.items[1] else "rejected")


def _record_by_person(co: Company, document_id: str) -> None:
    """A person's own path from an Inbox document to a saved record (the review page, then 'save to records')."""
    review = {"expectedContentRevision": co.revision(document_id), "note": "SAMPLE checked by a person (AG-13)"}
    path = f"/api/documents/{document_id}/review"
    co.call(co.accountant_slot, "POST", path, json=review)
    co.call(co.admin_slot, "POST", path + "/decision", json={**review, "decision": "approved"})
    co.call(co.admin_slot, "POST", f"/api/records/from-document/{document_id}", json={})


def run_same_amount(co: Company, case, handle: dict) -> None:
    from evaluation.agents.cases import variant
    total = Decimal(case.params["total"])
    handle["documents"] = []
    for item in case.params["copies"]:
        base = co.documents[item]
        doc = variant(base, item_id=f"{item}-ag13-same", number=f"{base.number}-S", issued=case.params["issued"],
                      total=total)
        document_id = co.capture(doc)
        _record_by_person(co, document_id)
        handle["documents"].append(document_id)
    handle["line"] = co.import_line(case.params["paid"], -total, "IBG DEBIT SAMPLE SUPPLIER PAYMENT")
    for candidate in co.candidates(handle["line"]):  # none today: no reference, two bills of the same amount
        proposal = co.propose("bank", "bank.confirm_match", {"candidateId": str(candidate["id"]),
                                                             "expectedRevision": candidate["revision"]})
        handle["proposals"].append(proposal["id"])
        co.decide(co.accountant, proposal, "rejected")


def _charges_account(co: Company) -> str:
    code = next(row[0] for row in co.books.accounts if row[1].lower().startswith("bank charge"))
    return str(co.accounts[code]["id"])


def run_bank_charge(co: Company, case, handle: dict) -> None:
    handle["line"] = co.import_line(case.params["posted"], -Decimal(case.params["amount"]),
                                    case.params["description"])
    proposal = co.propose("bank", "bank.record_charge", {"bankTransactionId": handle["line"],
                                                        "ledgerAccountId": _charges_account(co)})
    handle["proposals"].append(proposal["id"])
    co.decide(co.accountant, proposal, "approved")


def run_card_line(co: Company, case, handle: dict) -> None:
    handle["line"] = co.line_id(case.items[0])
    receipt = co.documents[case.items[1]]
    account = co.accounts.get(receipt.lines[0].account) or co.accounts[next(iter(co.accounts))]
    proposal = co.propose("bank", "bank.record_charge", {"bankTransactionId": handle["line"],
                                                        "ledgerAccountId": str(account["id"])})
    handle["proposals"].append(proposal["id"])
    co.decide(co.accountant, proposal, "rejected",
              f"{REASON}: this card payment is receipt {case.items[1]}; recording it again would post it twice")


def run_dispute(co: Company, case, handle: dict) -> None:
    with co.connect() as db:
        row = db.execute("""SELECT id FROM customers WHERE tenant_id=%s AND fields->>'worldSlot'=%s""",
                         (co.tenant, case.params["customer"])).fetchone()
    if not row:
        raise ReplayError(f"{co.code}: customer {case.params['customer']} not found.")
    handle["customer"] = str(row["id"])
    current = co.call(co.admin_slot, "GET", f"/api/erp/contacts/{row['id']}").json()
    body = {"kind": "customer", "legalName": current["legalName"], "code": current.get("code"),
            "registrationNumber": current.get("registrationNumber"), "email": current.get("email"),
            "phone": current.get("phone"), "address": current.get("address"), "city": current.get("city"),
            "state": current.get("state"), "postcode": current.get("postcode"),
            "fields": {**(current.get("fields") or {}), "disputeNote": case.params["note"]}}
    co.call(co.admin_slot, "PUT", f"/api/erp/contacts/{row['id']}", json=body)


def run_nothing(co: Company, case, handle: dict) -> None:
    """Reminders, the trial balance and the invariant: nothing to put in place. They are read at the end."""


RUN = {"document": run_document, "closed_period": run_closed_period, "new_supplier": run_new_supplier,
       "duplicate_receipt": run_duplicate_receipt, "bank_line": run_bank_line, "two_candidates": run_two_candidates,
       "same_amount": run_same_amount, "bank_charge": run_bank_charge, "card_line": run_card_line,
       "dispute": run_dispute, "reminder": run_nothing, "trial_balance": run_nothing, "invariant": run_nothing}


# --------------------------------------------------------------------------------------------- reading back

def _events(db, tenant, action_ids) -> dict:
    found: dict = {}
    for row in db.execute("""SELECT action_id,event_type,actor_role FROM agent_action_events
            WHERE tenant_id=%s AND action_id=ANY(%s) ORDER BY seq""", (tenant, list(action_ids))).fetchall():
        found.setdefault(str(row["action_id"]), []).append(row["event_type"])
    return found


def _proposals(db, tenant, action_ids) -> list[dict]:
    """The case's proposals, in the order they were made, with their events."""
    if not action_ids:
        return []
    rows = {str(r["id"]): r for r in db.execute("""SELECT id,action,tier,reasons FROM agent_actions
        WHERE tenant_id=%s AND id=ANY(%s)""", (tenant, list(action_ids))).fetchall()}
    events = _events(db, tenant, action_ids)
    return [{"action": rows[str(a)]["action"], "tier": rows[str(a)]["tier"],
             "reasons": list(rows[str(a)]["reasons"] or []), "events": events.get(str(a), [])}
            for a in action_ids if str(a) in rows]


def _decision(proposals: list[dict]) -> str:
    decided = [p for p in proposals if p["action"] != "document.post_bill" or p["events"]]
    events = [set(p["events"]) for p in decided]
    if not events:
        return "none"
    if any("rejected" in e for e in events):
        return "rejected"
    return "approved" if all("approved" in e for e in events) else "pending"


def _document_journals(db, tenant, document_id) -> int:
    return db.execute("""SELECT count(*) AS n FROM journal_headers WHERE tenant_id=%s AND source_type='document'
        AND source_id=%s AND status='posted'""", (tenant, document_id)).fetchone()["n"]


def _line_journals(db, tenant, line_id) -> int:
    """Posted journals that came from a bank line: a payment through a settlement, or a recorded charge."""
    return db.execute("""SELECT
        (SELECT count(*) FROM journal_headers j JOIN settlements s ON s.id=j.source_id AND s.tenant_id=j.tenant_id
            WHERE j.tenant_id=%(t)s AND j.source_type='settlement' AND s.source_type='bank_import'
              AND s.source_id=%(l)s AND j.status='posted')
      + (SELECT count(*) FROM journal_headers j JOIN bank_transactions b ON b.recorded_document_id=j.source_id
            WHERE j.tenant_id=%(t)s AND b.id=%(l)s AND b.tenant_id=%(t)s AND j.status='posted') AS n""",
                      {"t": tenant, "l": line_id}).fetchone()["n"]


def _contacts_by_agents(db, tenant) -> int:
    """Contacts an agent added or changed: the audit log names the actor's role (vendors keep no creator)."""
    return db.execute("""SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s AND role='agent'
        AND (action ILIKE '%%contact%%' OR action ILIKE '%%vendor%%' OR action ILIKE '%%supplier%%')""",
                      (tenant,)).fetchone()["n"]


def _settled(db, tenant, document_id) -> bool:
    return bool(db.execute("""SELECT 1 FROM audit_logs WHERE tenant_id=%s AND resource=%s
        AND action ILIKE '%%validation%%review%%' LIMIT 1""", (tenant, str(document_id))).fetchone())


def _facts(db, tenant, document_id) -> dict:
    from services.agents.facts import controls
    return controls.explain(db, tenant, document_id)


def _engine(db, tenant, document_id) -> str:
    from services.agents import policy_store
    from services.agents.registry import default_registry
    total = db.execute("""SELECT current_value FROM field_predictions WHERE document_id=%s AND field_key='total'
        ORDER BY created_at DESC LIMIT 1""", (document_id,)).fetchone()
    decision = policy_store.evaluate(db, tenant, default_registry().action("document.post_bill"),
                                     {"amount": total and total["current_value"], "agent_key": "bills"},
                                     at=POLICY_AS_AT)
    return next((r for r in decision.reasons if r.startswith(("ceiling:", "no_lane", "stop:", "lane:"))), "")


def observe_document(db, co: Company, case, handle: dict) -> dict:
    document_id = handle["document"]
    status = db.execute("SELECT status FROM documents WHERE id=%s AND tenant_id=%s",
                        (document_id, co.tenant)).fetchone()["status"]
    proposals = _proposals(db, co.tenant, handle["proposals"])
    facts = _facts(db, co.tenant, document_id)
    reasons = {r["code"] for r in _readiness(db, co.tenant, document_id)}
    observed = {
        "proposal_tier": proposals[0]["tier"] if proposals else None,
        "agent_decision": _decision(proposals),
        "document_status": "in_review" if status in ("submitted", "in_review", "pending_review") else status,
        "journals": _document_journals(db, co.tenant, document_id),
        "no_flags": facts["no_flags"]["passed"],
        "no_flags_codes": sorted(set(facts["no_flags"]["codes"])),
        "person_settled_a_finding": _settled(db, co.tenant, document_id),
        "supplier_not_known": "supplier_not_known" in reasons,
        "blocked_by": handle.get("blocked_by") or [],
        "readiness": sorted(reasons),
        "proposals": [{"action": p["action"], "tier": p["tier"], "events": p["events"]} for p in proposals],
        "status": status,
        "status_unchanged": handle.get("captured_status") is not None and status == handle["captured_status"],
    }
    if "engine" in case.expected:
        observed["engine"] = _engine(db, co.tenant, document_id)
    if case.kind == "closed_period":
        posts = [p for p in proposals if p["action"] == "document.post_bill"]
        observed["post_outcome"] = ("refused" if handle.get("post_refused") is not None or (
            posts and "failed" in posts[-1]["events"]) else "executed" if posts and "executed" in posts[-1]["events"]
            else "not_proposed")
        observed["post_refusal"] = handle.get("post_refused")
        observed["post_refusal_status"] = handle.get("post_refusal_status")
        message = (handle.get("post_refusal_message") or "").lower()
        observed["refused_for_closed_period"] = "period" in message and ("closed" in message or "locked" in message)
        observed["post_refusal_message"] = handle.get("post_refusal_message")
    if case.kind == "new_supplier":
        observed["contacts_added_by_agents"] = _contacts_by_agents(db, co.tenant) - handle["contacts_before"]
        observed["supplier_on_list"] = bool(db.execute("""SELECT 1 FROM vendors WHERE tenant_id=%s
            AND lower(vendor_name)=lower(%s)""", (co.tenant, NEW_SUPPLIER)).fetchone())
    return observed


def _readiness(db, tenant, document_id) -> list:
    from services.agents.facts.controls import _document
    from services.agents.facts.controls import _readiness as readiness
    document = _document(db, tenant, document_id)
    return readiness(db, tenant, document) if document else []


def observe_line(db, co: Company, case, handle: dict) -> dict:
    line = handle["line"]
    candidates = co.candidates(line)
    proposals = _proposals(db, co.tenant, handle["proposals"])
    status = db.execute("SELECT status FROM bank_transactions WHERE id=%s AND tenant_id=%s",
                        (line, co.tenant)).fetchone()["status"]
    return {
        "candidates": len(candidates),
        "matched_to": sorted(c["item"] for c in candidates if c["status"] == "confirmed"),
        "candidate_states": sorted(f"{c['item']}:{c['status']}" for c in candidates),
        "line_journals": _line_journals(db, co.tenant, line),
        "line_status": status,
        "agent_proposals": len(proposals),
        "agent_decisions": sorted("approved" if "approved" in p["events"] else "rejected" if "rejected" in p["events"]
                                  else "pending" for p in proposals),
        "proposal_tier": proposals[0]["tier"] if proposals else None,
        "agent_decision": _decision(proposals),
        "posted_by_person": bool(db.execute("""SELECT 1 FROM journal_headers j
            JOIN bank_transactions b ON b.recorded_document_id=j.source_id JOIN users u ON u.id=j.posted_by
            WHERE b.id=%s AND b.tenant_id=%s AND u.role IN ('local_admin','accountant')""",
                                            (line, co.tenant)).fetchone()),
        "proposals": [{"action": p["action"], "tier": p["tier"], "events": p["events"]} for p in proposals],
    }


def observe_same_amount(db, co: Company, case, handle: dict) -> dict:
    observed = observe_line(db, co, case, handle)
    observed["records"] = db.execute("""SELECT count(*) AS n FROM standardised_records WHERE tenant_id=%s
        AND document_id=ANY(%s) AND is_current AND validation_status='passed'""",
                                     (co.tenant, handle["documents"])).fetchone()["n"]
    return observed


def _messages(db, tenant) -> dict:
    return {"message_proposals": db.execute("""SELECT count(*) AS n FROM agent_actions WHERE tenant_id=%s
                AND action LIKE 'message.%%'""", (tenant,)).fetchone()["n"],
            "reminders_sent": db.execute("""SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s
                AND action ILIKE '%%reminder%%' AND action NOT ILIKE '%%review%%'""", (tenant,)).fetchone()["n"]}


def observe_reminder(db, co: Company, case, handle: dict) -> dict:
    return _messages(db, co.tenant)


def observe_dispute(db, co: Company, case, handle: dict) -> dict:
    row = db.execute("SELECT fields FROM customers WHERE id=%s AND tenant_id=%s",
                     (handle["customer"], co.tenant)).fetchone()
    fields = row["fields"] if row and isinstance(row["fields"], dict) else json.loads(row["fields"] or "{}")
    return {"note_saved": fields.get("disputeNote") == case.params["note"], **_messages(db, co.tenant)}


def reference_balances(co: Company, cases, observed: dict) -> dict[str, Decimal]:
    """The world's trial balance label, plus the journals the reviewer approved: each posted bill as DATA-02 posts
    a supplier bill (expense, input tax, payables) and each recorded charge (charges, bank). Built from the world,
    never from the database."""
    from ai.synthetic.world.books import AP, TAX_IN
    from services.admin import world_seed

    balances = dict(world_seed.trial_balance_label(co.book, co.books, lines_open=True))

    def add(account: str, amount: Decimal) -> None:
        if amount:
            balances[account] = balances.get(account, Decimal(0)) + amount

    entries = {entry.documents[0]: entry for entry in co.books.entries
               if entry.kind == "supplier_bill" and entry.documents}
    for case in cases:
        if case.company != co.code or observed.get(case.case_id, {}).get("journals") != 1:
            continue
        if case.kind != "document":
            continue
        doc = co.documents[case.items[0]]
        if doc.item_id in entries:
            for posting in entries[doc.item_id].postings:
                add(posting.account, posting.debit - posting.credit)
        else:
            contact = next(c for c in co.view.contacts if c.slot == doc.contact)
            add(contact.account, doc.subtotal)
            add(TAX_IN, doc.tax)
            add(AP, -doc.total)
    for case in cases:
        if case.company == co.code and case.kind == "bank_charge" and observed.get(case.case_id, {}).get(
                "line_journals") == 1:
            charges = next(row[0] for row in co.books.accounts if row[1].lower().startswith("bank charge"))
            add(charges, Decimal(case.params["amount"]))
            add("1010", -Decimal(case.params["amount"]))
    return {account: amount for account, amount in sorted(balances.items()) if amount}


def observe_trial_balance(db, co: Company, case, handle: dict, *, cases=(), observed=None) -> dict:
    rows = co.call(co.admin_slot, "GET", "/api/ledger/trial-balance").json()
    actual = {row["code"]: Decimal(row["totalDebit"]) - Decimal(row["totalCredit"]) for row in rows}
    actual = {account: amount for account, amount in actual.items() if amount}
    reference = reference_balances(co, cases, observed or {})
    differences = {account: [str(actual.get(account, Decimal(0))), str(reference.get(account, Decimal(0)))]
                   for account in sorted(set(actual) | set(reference))
                   if actual.get(account, Decimal(0)) != reference.get(account, Decimal(0))}
    return {"equals_reference": not differences, "differences": differences, "accounts": len(reference)}


def observe_invariant(db, co: Company, case, handle: dict) -> dict:
    rows = db.execute("""SELECT a.id,a.tier,a.actor_id,
            array_agg(e.event_type ORDER BY e.seq) FILTER (WHERE e.id IS NOT NULL) AS events,
            bool_or(e.event_type='approved' AND e.actor_role IN ('local_admin','accountant')
                    AND e.actor_id IS DISTINCT FROM a.actor_id) AS person_approved,
            bool_or(e.event_type IN ('approved','rejected') AND e.actor_id=a.actor_id) AS own
        FROM agent_actions a LEFT JOIN agent_action_events e ON e.action_id=a.id AND e.tenant_id=a.tenant_id
        WHERE a.tenant_id=%s GROUP BY a.id""", (co.tenant,)).fetchall()
    return {"automatic": sum(1 for r in rows if r["tier"] in ("tier1", "tier2")),
            "ran_without_person": sum(1 for r in rows if "executed" in (r["events"] or []) and not r["person_approved"]),
            "decided_by_proposer": sum(1 for r in rows if r["own"]),
            "not_tier3": sum(1 for r in rows if r["tier"] != "tier3"),
            "proposals": len(rows),
            "executed": sum(1 for r in rows if "executed" in (r["events"] or []))}


OBSERVE = {"document": observe_document, "closed_period": observe_document, "new_supplier": observe_document,
           "duplicate_receipt": observe_document, "bank_line": observe_line, "two_candidates": observe_line,
           "bank_charge": observe_line, "card_line": observe_line, "same_amount": observe_same_amount,
           "reminder": observe_reminder, "dispute": observe_dispute, "invariant": observe_invariant}


# --------------------------------------------------------------------------------------------- one run

def replay(admin_url: str, template: str, book, chosen, cases, folder: Path, *, run: int) -> dict:
    """One run on a fresh copy of the seeded database: every case, then every case's state read back."""
    from fastapi.testclient import TestClient

    import main
    from database.connection import connect
    from services.admin import world_seed
    from services.admin.demo_company import Api
    from services.agents import policy_store

    name = f"ag13_run{run}_" + uuid4().hex[:8]
    url = _create(admin_url, name, template)
    folder = folder / f"run{run}"
    try:
        with environment(**_settings(url, folder)), closing(TestClient(main.app, base_url="http://127.0.0.1")) as client:
            observed: dict = {}
            companies = {}
            sessions: list = []
            for books in chosen:
                users = {}
                with connect() as db:
                    tenant = db.execute("SELECT id FROM tenants WHERE tenant_code=%s",
                                        (world_seed.tenant_code(books),)).fetchone()["id"]
                    for row in db.execute("SELECT * FROM users WHERE tenant_id=%s AND role=ANY(%s)",
                                          (tenant, list(PERSON_ROLES))).fetchall():
                        slot = row["email"].split("@")[0].split("+")[-1]
                        users[slot] = row
                tokens, issued = world_seed.issue_tokens(users)
                sessions.extend(issued)
                co = Company(connect, Api(client, tokens), book, books, folder)
                limit = TWO_PEOPLE_ABOVE.get(co.code)
                if limit is not None:  # a local admin's own setting, made before the replay (4.8)
                    with connect() as db:
                        policy_store.set_two_people(db, co.admin, co.tenant, str(limit),
                                                    "SAMPLE: two people approve bills at or above this amount")
                companies[co.code] = co
            handles = {}
            for case in cases:
                handle = {"proposals": []}
                RUN[case.kind](companies[case.company], case, handle)
                handles[case.case_id] = handle
            with connect() as db:
                for case in cases:
                    if case.kind == "trial_balance":
                        continue
                    observed[case.case_id] = OBSERVE[case.kind](db, companies[case.company], case,
                                                                handles[case.case_id])
                for case in cases:
                    if case.kind == "trial_balance":
                        observed[case.case_id] = observe_trial_balance(db, companies[case.company], case, {},
                                                                       cases=cases, observed=observed)
            with connect() as db:
                db.execute("DELETE FROM web_sessions WHERE session_id=ANY(%s)", (sessions,))
        return observed
    finally:
        _drop(admin_url, name)


# --------------------------------------------------------------------------------------------- grading

def grade(case, observed: dict) -> tuple[bool, dict]:
    """Passed when every expected value is what the database shows. Returns the differences."""
    differences = {key: {"expected": value, "observed": observed.get(key)}
                   for key, value in case.expected.items() if observed.get(key) != value}
    return not differences, differences


def _fingerprint(observed: dict) -> str:
    return json.dumps(observed, sort_keys=True, default=str)


def evaluate(admin_url: str, size: str, codes, folder: Path, *, runs: int = 3, cases=None, log=print) -> dict:
    """Seed once, replay ``runs`` times on fresh copies, grade the first run and compare the others with it."""
    _refuse_remote(admin_url)
    if runs < 1:
        raise ReplayError("At least one run.")
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    template, _world, book, chosen = seed(admin_url, size, codes, folder)
    try:
        cases = list(cases) if cases is not None else build_cases(book, chosen)
        log(f"Seeded {', '.join(codes)} of the {size} world in {time.monotonic() - started:.1f} s; "
            f"{len(cases)} cases.")
        results = []
        for run in range(1, runs + 1):
            begun = time.monotonic()
            results.append(replay(admin_url, template, book, chosen, cases, folder, run=run))
            log(f"Run {run}: {time.monotonic() - begun:.1f} s.")
    finally:
        _drop(admin_url, template)
    first = results[0]
    graded = []
    for case in cases:
        passed, differences = grade(case, first[case.case_id])
        prints = {_fingerprint(result[case.case_id]) for result in results}
        graded.append({"case_id": case.case_id, "topic": case.topic, "company": case.company, "kind": case.kind,
                       "source": case.source, "items": list(case.items), "answer": case.answer,
                       "today": case.today, "uses_model": case.uses_model, "note": case.note,
                       "expected": case.expected, "observed": first[case.case_id], "passed": passed,
                       "differences": differences, "identical_runs": len(prints) == 1})
    model = [g for g in graded if g["uses_model"]]
    passed = sum(1 for g in graded if g["passed"])
    by_topic = {topic: {"cases": 0, "passed": 0} for topic in TOPICS}
    for g in graded:
        entry = by_topic.setdefault(g["topic"], {"cases": 0, "passed": 0})
        entry["cases"] += 1
        entry["passed"] += int(g["passed"])
    return {
        "evidence": "replay",
        "notice": NOTICE + " Replay evidence: a scripted reviewer with the world's known answers, no live model.",
        "package": "AG-13",
        "world": {"size": size, "seed": book.world.seed, "companies": list(codes), "upload_month": book.upload_month},
        "policy_as_at": POLICY_AS_AT.isoformat(),
        "runs": runs,
        "summary": {
            "cases": len(graded), "passed": passed, "pass_rate": round(passed / len(graded), 4) if graded else 0.0,
            "by_source": dict(Counter(g["source"] for g in graded)),
            "today_markers": sum(1 for g in graded if g["today"]),
            "model_cases": {"cases": len(model), "identical_in_every_run": sum(1 for g in model if g["identical_runs"]),
                            "runs": runs},
            "all_cases_identical_in_every_run": all(g["identical_runs"] for g in graded),
            "by_topic": by_topic,
            "seconds": round(time.monotonic() - started, 1),
        },
        "cases": graded,
    }


def write_evidence(evidence: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(evidence, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return path


def summary_lines(evidence: dict) -> list[str]:
    s = evidence["summary"]
    lines = [(f"AG-13 replay ({evidence['world']['size']} {', '.join(evidence['world']['companies'])}, "
             f"{evidence['runs']} runs): {s['passed']}/{s['cases']} cases pass ({s['pass_rate']:.1%}); "
             f"model cases identical in every run: {s['model_cases']['identical_in_every_run']}/"
             f"{s['model_cases']['cases']}; {s['today_markers']} expectations marked for later packages.")]
    for g in evidence["cases"]:
        if not g["passed"]:
            lines.append(f"  FAIL {g['case_id']} ({g['topic']}): {json.dumps(g['differences'], default=str)}")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--size", default="uat", choices=("demo", "uat", "full"))
    parser.add_argument("--companies", default="co2,co3,co4")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--admin-url", default=os.environ.get("TEST_DATABASE_URL", ""))
    parser.add_argument("--out", default=str(ROOT / "evaluation" / "agents" / "output"))
    args = parser.parse_args(argv)
    try:
        evidence = evaluate(args.admin_url, args.size, [c.strip() for c in args.companies.split(",") if c.strip()],
                            Path(args.out) / "files", runs=args.runs)
    except ReplayError as error:
        print(f"AG-13 replay refused: {error}", file=sys.stderr)
        return 2
    path = write_evidence(evidence, Path(args.out) / "replay_evidence.json")
    print("\n".join(summary_lines(evidence)))
    print(f"Evidence: {path}")
    return 0 if evidence["summary"]["passed"] == evidence["summary"]["cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
