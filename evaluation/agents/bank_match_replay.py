"""AG-25: how many bank lines ``bank.match.reference`` and ``bank.match.unique`` confirm on synthetic books, and how
many of those are wrong (docs/specs/AG-25.md).

    python -m evaluation.agents.bank_match_replay --admin-url postgresql://postgres@127.0.0.1:5433/postgres
    python -m evaluation.agents.bank_match_replay --seeds 25001 25002        # packs from other seeds
    python -m evaluation.agents.bank_match_replay --seeds --world 25001      # the DATA-04 world alone

Each company's approved documents and bank lines are written into a throwaway database on this machine, the lanes are
set live there only, and the Bank agent's own ``process()`` runs: the candidates, the choice, the policy, the locks and
the confirmation are the application's. It runs twice, on two copies: the reference lane alone, then both lanes.

A confirmed line is **correct** only when its documents and the amount allocated to each equal the whole known answer.
Part of an answer, another amount, or any match on a line with no document is **wrong**.

What differs from a live company, on purpose:
- every document is approved and open from the start, and no person matches anything, so there are no earlier matches;
- no person has decided anything yet, so the check of the lane's evidence is answered for it (FIXES-17A2);
- the daily caps are at the hard maximum and the day's usage is read as zero, or a run would stop after a few lines.
A database that is not on this machine is refused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
PACKS = ("trading", "services", "fnb")
LIVE_VALUE = Decimal("5000.00")  # the shipped daily value cap: a larger match always goes to a person
KINDS = {"sales_invoice": "invoice", "supplier_invoice": "bill", "utility_bill": "bill", "supplier_bill": "bill"}


@dataclass
class Books:
    """One company: its documents, its parties, its statement lines and the known answer of every line."""
    name: str
    documents: list[dict] = field(default_factory=list)  # id, kind, sales, party, number, issued, due, total
    parties: list[tuple[str, str]] = field(default_factory=list)  # (customer or supplier, name)
    lines: list[dict] = field(default_factory=list)  # id, posted, description, reference, amount (signed)
    answers: dict[str, dict[str, Decimal]] = field(default_factory=dict)  # line id -> {document id: amount}
    zero_lines: int = 0  # RM 0.00 lines left out


def score(answers: dict, confirmed: dict) -> dict:
    """``answers`` and ``confirmed``: line id -> {document id: amount}. See the module's text for correct and wrong."""
    counts = Counter(lines=len(answers), withDocuments=sum(bool(answer) for answer in answers.values()))
    for line_id, documents in confirmed.items():
        counts["correct" if documents and documents == answers.get(line_id) else "wrong"] += 1
    return {key: counts[key] for key in ("lines", "withDocuments", "correct", "wrong")}


# ------------------------------------------------------------------------------------------------ the known books

def pack_books(key: str, seed: int, folder: Path) -> Books:
    from ai.synthetic.company_pack import generate_pack, read_bank_file
    from services.admin.demo_company import read_csv
    out = generate_pack(key, folder / str(seed), seed=seed)
    pack = json.loads((out / "pack.json").read_text(encoding="utf-8"))
    contacts = {row["contact_id"]: row for row in read_csv(out / "contacts.csv")}
    books = Books(key, parties=[(row["type"], row["name"]) for row in contacts.values()])
    for doc in read_csv(out / "documents.csv"):
        books.documents.append({
            "id": doc["document_id"], "kind": KINDS.get(doc["kind"], doc["kind"]), "sales": doc["direction"] == "sales",
            "party": doc["counterparty_name"], "number": doc["document_number"], "issued": doc["document_date"],
            "due": doc["due_date"] or None, "total": Decimal(doc["total"])})
    for item in read_csv(out / "opening_balances.csv"):
        if item["row_type"] in {"receivable", "payable"}:
            sales = item["row_type"] == "receivable"
            books.documents.append({
                "id": item["item_id"], "kind": "invoice" if sales else "bill", "sales": sales,
                "party": contacts[item["contact_id"]]["name"], "number": item["document_number"],
                "issued": item["document_date"], "due": item["due_date"] or None,
                "total": Decimal(item["debit"] or item["credit"])})
    for month in pack["period"]["months"]:
        name = f"bank_{month}.csv"
        for number, row in enumerate(read_bank_file(out / name, pack["bank"]["layout"]), 1):
            books.lines.append({"id": f"{name}:{number}", "posted": row["posted_date"].isoformat(),
                                "description": row["description"], "reference": row["reference"] or None,
                                "amount": row["amount"]})
    for row in read_csv(out / "expected_matches.csv"):
        ids = [item for item in row["document_ids"].split(";") if item]
        amounts = [abs(Decimal(item)) for item in row["allocated_amounts"].split(";") if item]
        books.answers[f"{row['bank_file']}:{row['source_row']}"] = dict(zip(ids, amounts, strict=True))
    if {line["id"] for line in books.lines} != set(books.answers):
        raise RuntimeError(f"{key} {seed}: the statement and the answers do not have the same lines")
    # The generator can write an RM 0.00 line (a credit note cancels the whole invoice). A statement line must move money
    # to be stored, so it is left out here and counted.
    zero = {line["id"] for line in books.lines if not line["amount"]}
    books.lines = [line for line in books.lines if line["id"] not in zero]
    books.answers = {key: value for key, value in books.answers.items() if key not in zero}
    books.zero_lines = len(zero)
    return books


def world_books(seed: int, size: str = "uat") -> list[Books]:
    """The DATA-04 world. Its labels name each line's documents but no split, so a single document's amount is the
    line's own amount."""
    from ai.synthetic.world.books import build_world
    from ai.synthetic.world.cases import build_cases
    book, result = build_cases(build_world(size, seed=seed)), []
    for code, company in book.companies.items():
        lines = [line for statement in book.statements[code] for line in statement.lines]
        documents = company.all_documents()
        books = Books(code, answers={line.item_id: dict.fromkeys(line.matches, abs(line.amount)) for line in lines})
        for doc in documents:
            books.documents.append({
                "id": doc.item_id, "kind": KINDS.get(doc.kind, doc.kind), "sales": doc.kind == "sales_invoice",
                "party": company.contact(doc.contact).name, "number": doc.number, "issued": doc.issued, "due": doc.due,
                "total": doc.total})
        books.parties = sorted({("customer" if doc["sales"] else "supplier", doc["party"]) for doc in books.documents})
        books.lines = [{"id": line.item_id, "posted": line.posted_date, "description": line.description,
                        "reference": line.reference, "amount": line.amount} for line in lines]
        result.append(books)
    return result


# ------------------------------------------------------------------------------------------------ one company in the database

def load(db, books: Books) -> SimpleNamespace:
    """A new company holding the books, with every document approved. Returns its id, people and id maps."""
    tag = uuid4().hex
    tenant = db.execute("INSERT INTO tenants(name,registration_number,admin_email) VALUES (%s,%s,%s) RETURNING id",
                        (f"Replay {books.name} {tag[:8]}", tag[:12], f"{tag}@example.test")).fetchone()["id"]
    people = {role: dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
        VALUES (%s,%s,%s,%s,'active') RETURNING *""", (tenant, role, f"{uuid4().hex}@example.test", role)).fetchone())
              for role in ("local_admin", "accountant")}
    days = [date.fromisoformat(line["posted"]) for line in books.lines]
    db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on,status)
        VALUES (%s,'replay',%s,%s,'open')""", (tenant, min(days), max(days)))
    for kind, name in set(books.parties):
        table, column = ("customers", "customer_name") if kind == "customer" else ("vendors", "vendor_name")
        db.execute(f"INSERT INTO {table}(tenant_id,{column}) VALUES (%s,%s) ON CONFLICT DO NOTHING", (tenant, name))
    records = {}
    for doc in books.documents:
        category = "accounts_receivable" if doc["sales"] else "accounts_payable"
        document = db.execute("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,
                mime_type,file_size_bytes,file_hash_sha256,status,content_revision)
            VALUES (%s,%s,'scan.pdf',%s,%s,'synthetic/scan.pdf','application/pdf',100,%s,'completed',1) RETURNING id""",
                              (tenant, people["accountant"]["id"], doc["kind"], category,
                               hashlib.sha256(uuid4().bytes).hexdigest())).fetchone()["id"]
        submission = db.execute("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,
            content_revision) VALUES (%s,%s,%s,'submitted',1) RETURNING id""",
                                (document, tenant, people["accountant"]["id"])).fetchone()["id"]
        db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,
            approved_content_revision) VALUES (%s,%s,%s,%s,'approved',1)""",
                   (submission, document, tenant, people["local_admin"]["id"]))
        party = "buyer_name" if doc["sales"] else "supplier_name"
        record = db.execute(f"""INSERT INTO standardised_records(document_id,tenant_id,category,{party},reference_number,
                invoice_date,due_date,total_amount,tax_amount,currency,validation_status,snapshot)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0,'MYR','passed','{{}}') RETURNING id""",
                            (document, tenant, category, doc["party"], doc["number"], doc["issued"], doc["due"],
                             doc["total"])).fetchone()["id"]
        records[str(record)] = doc["id"]
    batch = db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
            mapping_version,imported_by,status) VALUES (%s,'REPLAY',%s,'csv','v1',%s,'confirmed') RETURNING id""",
                       (tenant, hashlib.sha256(uuid4().bytes).hexdigest(), people["local_admin"]["id"])).fetchone()["id"]
    lines = {}
    for number, line in enumerate(books.lines, 1):
        money_in = line["amount"] > 0
        column = "credit_decimal" if money_in else "debit_decimal"
        row = db.execute(f"""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,description,reference,
                {column},signed_amount_decimal,direction,currency,fingerprint)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'MYR',%s) RETURNING id""",
                         (tenant, batch, number, line["posted"], line["description"], line["reference"],
                          abs(line["amount"]), line["amount"], "money_in" if money_in else "money_out",
                          hashlib.sha256(uuid4().bytes).hexdigest())).fetchone()["id"]
        lines[str(row)] = line["id"]
    return SimpleNamespace(tenant=tenant, admin=people["local_admin"], records=records, lines=lines)


def switch_on(db, company, lanes) -> None:
    from services.agents import evidence, policy, policy_store
    from services.agents import lanes as lane_registry
    from services.agents.principals import ensure_agent_users
    ensure_agent_users(db, company.tenant)
    enough = evidence.Evidence(kind="replay", needed=evidence.MIN_DECIDED, checked=evidence.MIN_DECIDED)
    policy_store.save_settings(db, company.admin, company.tenant, {
        "dailyCapItems": policy.HARD_DAILY_ITEMS, "dailyCapValue": str(policy.HARD_DAILY_VALUE)})
    settings = policy_store.snapshot(db, company.tenant)["settings"]
    for name in lanes:
        with mock.patch.object(evidence, "read", lambda *_args, **_kwargs: enough):
            policy_store.set_lane(db, company.admin, company.tenant, name, "live",
                                  confirm=policy.lane_figures(lane_registry.registry()[name], settings))


def store_exact_candidates(db, company) -> None:
    """The candidates the matching rules store when a person opens a line (the Money page), for every line."""
    from services.agents.facts import bank as bank_facts
    from services.routes.bank import routes
    for line_id, record_id in sorted(bank_facts._exact(db, company.tenant, bank_facts.open_lines(db, company.tenant))):
        routes._save_candidates(db, company.tenant, line_id, [record_id])


def before_the_run(db, company) -> dict:
    """For each line, before anything is matched: whether the agent picks a record, and which facts fail for the pick."""
    from services.agents.facts import bank as bank_facts
    from services.agents.facts import bank_unique
    from services.agents.facts.policy import FactContext
    lines = bank_facts.open_lines(db, company.tenant)
    book, picked, passed, refused = bank_facts.load(db, company.tenant, lines, lines), 0, 0, Counter()
    for line in lines:
        chosen, _why = bank_facts.choose(bank_facts.candidates(book, line))
        if chosen is None:
            continue
        picked += 1
        ctx = FactContext(db=db, tenant_id=company.tenant, snapshot={},
                          inputs={"bankTransactionId": str(line["id"]), "recordId": chosen.record_id})
        failed = [name for name, fact in bank_unique.FACTS.items() if not fact(ctx)]
        passed += not failed
        refused.update(failed)
    return {"picked": picked, "passedFacts": passed, "refusals": dict(refused.most_common())}


def confirmed_matches(db, company) -> dict:
    """Line id -> {document id: amount}, from the allocations the run really wrote."""
    found: dict[str, dict[str, Decimal]] = {}
    for row in db.execute("""SELECT s.source_id, a.record_id, a.amount FROM settlement_allocations a
            JOIN settlements s ON s.id=a.settlement_id AND s.tenant_id=a.tenant_id
            WHERE a.tenant_id=%s AND s.source_type='bank_import' AND a.status='active'""", (company.tenant,)).fetchall():
        documents = found.setdefault(company.lines[str(row["source_id"])], {})
        document = company.records[str(row["record_id"])]
        documents[document] = documents.get(document, Decimal(0)) + row["amount"]
    return found


def replay(connect, books: Books, lanes) -> dict:
    from services.agents.playbooks import bank as playbook
    with connect() as db:
        company = load(db, books)
        switch_on(db, company, lanes)
        store_exact_candidates(db, company)
    result = {}
    if len(lanes) > 1:
        with connect() as db:
            result = before_the_run(db, company)
    outcome = playbook.process(company.tenant, connect=connect)
    if outcome["remaining"] or outcome["failed"]:
        raise RuntimeError(f"{books.name}: the run did not finish: {outcome}")
    with connect() as db:
        confirmed = confirmed_matches(db, company)
        by_lane = Counter(row["lane"] for row in db.execute(
            "SELECT lane FROM agent_actions WHERE tenant_id=%s AND mode='live'", (company.tenant,)).fetchall())
    if len(confirmed) != outcome["confirmed"] or sum(by_lane.values()) != outcome["confirmed"]:
        raise RuntimeError(f"{books.name}: {outcome['confirmed']} confirmed, but {len(confirmed)} lines have allocations")
    counts = score(books.answers, confirmed)
    wrong = [{"line": key, "matched": sorted(value), "answer": sorted(books.answers[key])}
             for key, value in confirmed.items() if value != books.answers[key]]
    return {**result, **counts, "confirmedLines": sorted(confirmed), "byLane": dict(by_lane), "wrongLines": wrong,
            "above5000": sum(sum(value.values()) > LIVE_VALUE for value in confirmed.values())}


# ------------------------------------------------------------------------------------------------ the whole replay

def run(admin_url: str, sets: list[tuple[str, list[Books]]], *, log=print) -> list[dict]:
    """One result per company of each set. The database is made here and dropped at the end."""
    import psycopg
    from psycopg.rows import dict_row

    from database.schema_compatibility import apply_migrations
    from evaluation.agents.runner import _create, _drop, _refuse_remote, environment
    from services.agents import policy_store
    from services.agents.lanes import bank_match_reference, bank_match_unique
    _refuse_remote(admin_url)
    name, rows = "ag25_replay_" + uuid4().hex[:10], []
    url = _create(admin_url, name)

    def connect():
        return psycopg.connect(url, row_factory=dict_row)

    try:
        with connect() as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with environment(DATABASE_URL=url, APP_ENV="development", AGENTS="on"), \
                mock.patch.object(policy_store, "usage", lambda *args, **kwargs: {}):
            import main as application  # noqa: F401  (the route modules import from it)
            for label, companies in sets:
                for books in companies:
                    alone = replay(connect, books, [bank_match_reference.NAME])
                    both = replay(connect, books, [bank_match_reference.NAME, bank_match_unique.NAME])
                    rows.append({"set": label, "company": books.name, "reference": alone, "both": both,
                                 "zeroLines": books.zero_lines})
                    log(line_of(rows[-1]))
    finally:
        _drop(admin_url, name)
    return rows


HEADER = ("| Set | Company | Lines with documents | Reference: correct (wrong) | Picked | Passed the facts before the run | "
          "Unique lane confirmed | Both: correct (wrong) | Above RM 5,000 |\n|" + "---|" * 9)


def line_of(row: dict) -> str:
    from services.agents.lanes import bank_match_unique
    alone, both = row["reference"], row["both"]
    return (f"| {row['set']} | {row['company']} | {both['withDocuments']} of {both['lines']} | "
            f"{alone['correct']} ({alone['wrong']}) | {both['picked']} | {both['passedFacts']} | "
            f"{both['byLane'].get(bank_match_unique.NAME, 0)} | {both['correct']} ({both['wrong']}) | {both['above5000']} |")


def totals(rows: list[dict]) -> dict:
    refusals: Counter = Counter()
    for row in rows:
        refusals.update(row["both"]["refusals"])
    return {"withDocuments": sum(row["both"]["withDocuments"] for row in rows),
            "lines": sum(row["both"]["lines"] for row in rows), "zeroLinesLeftOut": sum(row["zeroLines"] for row in rows),
            **{f"{side}{key.title()}": sum(row[side][key] for row in rows)
               for side in ("reference", "both") for key in ("correct", "wrong")},
            "refusals": dict(refusals.most_common())}


def main(argv=None) -> int:
    from ai.synthetic.company_pack import DEFAULT_SEED
    from evaluation.agents.runner import _refuse_remote
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--admin-url", default=os.getenv("TEST_DATABASE_URL"), help="a PostgreSQL server on this machine")
    parser.add_argument("--seeds", type=int, nargs="*", default=[DEFAULT_SEED], help="company pack seeds")
    parser.add_argument("--world", type=int, nargs="*", default=[], help="DATA-04 world seeds")
    parser.add_argument("--json", type=Path, help="also write every figure here")
    args = parser.parse_args(argv)
    _refuse_remote(args.admin_url)
    with tempfile.TemporaryDirectory() as folder:
        sets = [(f"packs {seed}", [pack_books(key, seed, Path(folder)) for key in PACKS]) for seed in args.seeds]
        sets += [(f"world {seed}", world_books(seed)) for seed in args.world]
        print(HEADER)
        rows = run(args.admin_url, sets)
    summary = totals(rows)
    print("\n" + json.dumps(summary))
    for row in rows:
        for side in ("reference", "both"):
            for wrong in row[side]["wrongLines"]:
                print("WRONG", row["set"], row["company"], side, json.dumps(wrong))
    if args.json:
        args.json.write_text(json.dumps({"totals": summary, "companies": rows}, indent=2, default=str), encoding="utf-8")
    return 1 if summary["bothWrong"] or summary["referenceWrong"] else 0


if __name__ == "__main__":
    sys.exit(main())
