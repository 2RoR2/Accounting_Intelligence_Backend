"""FIXES-18F1 item 4: a freshly seeded UAT company has books that agree, through the product's own documents.

Each company of the uat size is loaded as the hosted demo does (TEST_DATABASE_URL), then read at every history month end
and at the end of the upload month. Then a person confirms one bank line of a payment nobody recorded, and matches one customer
deposit to its receipt. Every load prints its figures (``pytest -s``); docs/specs/FIXES-18F1.md lists them. Set WORLD_CODES (for example ``co1,co3``) to load only some of them.
"""
# ruff: noqa: F811  (the fixture is imported, and tests take it as a parameter of the same name)
from __future__ import annotations

import calendar
import os
from collections import defaultdict
from datetime import date
from decimal import Decimal

import pytest

from tests.integration.test_world_seed_postgres import PASSWORD, fresh_db  # noqa: F401  (a pytest fixture)

pytestmark = pytest.mark.runtime_defaults
CODES = [code for code in os.getenv("WORLD_CODES", "co1,co2,co3,co4,co5,co10").split(",") if code]
ZERO = Decimal("0.00")


def _month_end(month: str) -> date:
    year, number = map(int, month.split("-"))
    return date(year, number, calendar.monthrange(year, number)[1])


def _owed(entries, account: str, sign: int, until: date) -> Decimal:
    return sum((sign * (posting.debit - posting.credit) for entry in entries if entry.date <= until.isoformat()
                for posting in entry.postings if posting.account == account), ZERO)


@pytest.mark.parametrize("code", CODES)
def test_a_seeded_company_has_books_that_agree(fresh_db, code):
    import main  # noqa: F401  (loaded first: a route module imported before it is a cycle)
    from services.admin import world_seed
    from services.close import books_balance
    from services.close.common import Period
    from services.collections import positions
    from services.routes.reporting import report_pack

    connect, folder = fresh_db
    world, book, chosen = world_seed.build("uat", codes=[code])
    books = chosen[0]
    entries = world_seed.loaded_entries(book, books)
    assert world_seed.apply(world, book, chosen, world_seed.read_roster(world_seed.EXAMPLE_ROSTER), folder / "out",
                            local=True, password=PASSWORD) == 0

    found = []  # every difference, so that one run shows them all
    with connect() as db:
        tenant = world_seed.find_company(db, books)["id"]
        for statement in world_seed.history_statements(book, books):
            end = _month_end(statement.month)
            db.execute("""INSERT INTO bank_reconciliation_periods(tenant_id,bank_account_ref,starts_on,ends_on,
                    opening_balance,closing_balance,book_balance) VALUES (%s,%s,%s,%s,%s,%s,0)""",
                       (tenant, statement.account_ref, end.replace(day=1), end, statement.opening, statement.closing))
        for month in [*books.months, book.upload_month]:
            end = _month_end(month)
            row = db.execute("SELECT * FROM accounting_periods WHERE tenant_id=%s AND ends_on=%s", (tenant, end)).fetchone()
            period = Period(id=str(row["id"]), code=row["period_code"], starts_on=row["starts_on"], ends_on=end,
                            status=row["status"])
            checks = {check["key"]: check for check in books_balance.build_books_balance(db, tenant, period)["checks"]}
            for key, account, sign in (("payables-control", "2000", -1), ("receivables-control", "1100", 1)):
                sides = [figure["amount"] for figure in checks[key]["figures"]]
                expected = _owed(entries, account, sign, end)
                if checks[key]["state"] != "balances" or sides != [expected, expected]:
                    found.append(f"{month} {key}: {sides}, the world says {expected}")
            if month in books.months:
                pack = report_pack.bank_reconciliation(db, tenant, end)["summary"]
                if pack["difference"] != ZERO:
                    found.append(f"{month} bank reconciliation: {pack['difference']}")
                found += _pack_differs_from_world(book, books, entries, month, pack)

        # Today is the first day after the history: what is still unpaid is placed on its own due date.
        today = date.fromisoformat(f"{book.upload_month}-01")
        report = _forecast(db, tenant, today)
        paid = {item for entry in entries if entry.kind == "supplier_payment" for item in entry.documents}
        documents = {doc.item_id: doc for doc in books.documents}
        not_recorded = {item for entry, _line in world_seed.held_back_payments(book, books) for item in entry.documents}
        week_1 = [documents[item] for entry in entries if entry.kind == "supplier_bill" for item in entry.documents
                  if item not in paid and (date.fromisoformat(documents[item].due or documents[item].issued) - today).days < 7]
        due = sum((doc.total for doc in week_1), ZERO)
        if report != due:
            found.append(f"forecast week 1 pays {report}, the world's unpaid bills due then are {due}")
        old = {doc.item_id for doc in week_1 if (doc.due or doc.issued) < today.isoformat()}
        held = sum((doc.total for doc in week_1 if doc.item_id in not_recorded), ZERO)
        print(f"FACTS {code} week 1: {report}, of which payments not recorded {held}; other overdue bills: "
              f"{[(d.item_id, d.due, str(d.total)) for d in week_1 if d.item_id in old - not_recorded]}")

        end = _month_end(book.upload_month)
        owing = {str(row["customerId"]): row["openItems"] for row in positions.positions(db, tenant, end) if row["openItems"]}
        if sum(owing.values(), ZERO) != _owed(entries, "1100", 1, end) or not owing:
            found.append(f"collections: {len(owing)} customers owe {sum(owing.values(), ZERO)}")

        # The supplier accounts of FIXES-18E are still on file.
        stored = db.execute("SELECT count(*) AS n FROM payee_accounts WHERE tenant_id=%s AND source='field'",
                            (tenant,)).fetchone()["n"]
        if stored != len([doc for _entry, doc in world_seed.received_entries(books, book) if doc.pay_to]):
            found.append(f"supplier accounts stored: {stored}")
    found += _a_person_matches(connect, book, books, tenant)
    assert not found, "\n".join(found)


def _pack_differs_from_world(book, books, entries, month: str, pack) -> list[str]:
    """The gap between the statement and the books is the lines nobody recorded, less the recorded payments the statement
    does not print (a staged line stands for them, such as one transfer for two bills), and nothing else."""
    from services.admin import world_seed

    end, statements = _month_end(month), world_seed.history_statements(book, books)
    source = {line.item_id: line.entry for line in books.bank_lines}
    loaded = {entry.entry_id for entry in entries}
    unrecorded = sum((line.amount for statement in statements if statement.month <= month for line in statement.lines
                      if source.get(line.item_id) not in loaded), ZERO)
    printed = {line.item_id for statement in statements for line in statement.lines}
    replaced = sum((line.amount for line in books.bank_lines if line.posted_date[:7] <= month and line.entry in loaded
                    and line.item_id not in printed), ZERO)
    held = sum((line.amount for _entry, line in world_seed.held_back_payments(book, books) if line.posted_date[:7] <= month), ZERO)
    gap = pack["statementBalance"] - pack["bookBalance"]
    print(f"FACTS {books.code} {month} pack: difference {pack['difference']}, statement less books {gap} "
          f"(payments not recorded {held}, staged lines {unrecorded - held}, less recorded "
          f"payments they stand for {replaced}), cleared {pack['clearedLines']} of "
          f"{pack['statementLines']} lines")
    if pack["bookBalance"] != _owed(entries, "1010", 1, end) or gap != unrecorded - replaced:
        return [f"{month} bank: statement less books is {gap}, the world says {unrecorded - replaced}"]
    return []


def _a_person_matches(connect, book, books, tenant) -> list[str]:
    """Each open customer deposit is offered the receipt that settles the invoices the customer paid, and each payment
    nobody recorded is offered its bill. One of each is then confirmed: the payment settles and posts once, and the
    receipt posts nothing again."""
    from fastapi.testclient import TestClient

    import main
    from services.admin import world_seed
    from services.admin.demo_company import Api

    entries = {entry.entry_id: entry for entry in books.entries}
    numbers = {doc.item_id: doc.number for doc in books.documents}
    held = world_seed.held_back_payments(book, books)
    receipts = [line for line in books.bank_lines if entries[line.entry].kind == "customer_receipt"
                and line.posted_date[:7] in books.months]
    deposits = [line for line in receipts if line.posted_date[:7] == books.months[-1]]
    assert deposits

    def state():
        with connect() as db:
            journals = db.execute("SELECT count(*) AS n FROM journal_headers WHERE tenant_id=%s", (tenant,)).fetchone()["n"]
            balances = {row["code"]: row["net_balance"] for row in db.execute(
                "SELECT code,net_balance FROM internal_trial_balance WHERE tenant_id=%s", (tenant,)).fetchall()}
        return journals, balances["2000"], balances["1100"], balances["1010"]

    with connect() as db:
        people = db.execute("SELECT * FROM users WHERE tenant_id=%s AND status='active'", (tenant,)).fetchall()
        rows = db.execute("SELECT id,posted_date,signed_amount_decimal,reference FROM bank_transactions WHERE tenant_id=%s "
                          "AND status IN ('imported','proposed')", (tenant,)).fetchall()
    tokens, _sessions = world_seed.issue_tokens({user["role"]: user for user in people})

    def bank_line(line):
        return [row["id"] for row in rows
                if (str(row["posted_date"]), row["signed_amount_decimal"]) == (line.posted_date, line.amount)]

    found = [f"{line.item_id}: still open in a closed month" for line in receipts if line not in deposits and bank_line(line)]
    with TestClient(main.app, base_url="http://127.0.0.1") as client:
        api = Api(client, tokens)
        usable = {}
        for line in deposits:
            here = bank_line(line)
            if not here:
                found.append(f"{line.item_id}: no open bank line")
                continue
            path = f"/api/bank/transactions/{here[0]}"
            offered = [doc for doc in api.call("accountant", "GET", path + "/recorded-documents").json() if not doc["problem"]]
            wanted = {numbers[item] for item in entries[line.entry].documents}
            for doc in offered:
                parts = api.call("accountant", "GET", f"/api/erp/documents/{doc['documentType']}/{doc['documentId']}").json()
                if {part["targetNumber"] for part in parts["allocations"]} == wanted:
                    usable[line.item_id] = (line, path, doc, sorted(wanted))
            if line.item_id not in usable:
                found.append(f"{line.item_id}: no offered receipt settles {sorted(wanted)}")
        before = state()
        line, path, doc, settled = next(iter(usable.values()))
        print(f"FACTS {books.code} deposit: {line.posted_date} {line.amount} -> {doc['number']} settles {settled}; "
              f"{len(usable)} of {len(deposits)} deposits are offered their receipt")
        api.call("accountant", "POST", path + "/match-document", json={"documentId": doc["documentId"]})
        api.call("accountant", "POST", path + "/match-document", json={"documentId": doc["documentId"]}, expected=(409,))
        if state() != before:
            found.append(f"matching a deposit to its receipt changed the books: {before} to {state()}")

        for number, (entry, line) in enumerate(held):
            here = [row["id"] for row in rows if (str(row["posted_date"]), row["signed_amount_decimal"], row["reference"])
                    == (line.posted_date, line.amount, line.reference)]
            offers = api.call("accountant", "GET", f"/api/bank/transactions/{here[0]}").json()["candidates"]
            print(f"FACTS {books.code} payment not recorded: {line.posted_date} {line.amount} {line.reference}")
            if [offer["reference"] for offer in offers] != [numbers[entry.documents[0]]]:
                found.append(f"{line.item_id}: offered {offers}, not {numbers[entry.documents[0]]}")
                continue
            if number:
                continue
            journals, payables, receivables, bank = state()
            decision = {"candidateId": offers[0]["id"], "decision": "confirmed", "expectedRevision": offers[0]["revision"],
                        "postPayment": True}
            for _click in range(2):  # the second is a double click
                api.call("local_admin", "POST", "/api/bank/reconciliation/decisions", json=decision)
            if state() != (journals + 1, payables - line.amount, receivables, bank + line.amount):
                found.append(f"{line.item_id}: confirming it moved the books from {(journals, payables, bank)} to {state()}")
    return found


def _forecast(db, tenant, today: date) -> Decimal:
    """The supplier bills the forecast pays in week 1, without the regular bills it expects."""
    from services.forecast import engine, rows

    items = rows.open_items(rows.load_items(db, tenant, today))
    weeks: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for item in items:
        week = engine.week_of(today, item.due_on) if item.due_on else None
        if item.direction == rows.OUT and week:
            weeks[week] += item.outstanding
    return weeks[1]
