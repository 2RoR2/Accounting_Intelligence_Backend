"""A synthetic company with one bank month of 500 statement lines, for SPK-01's timing measure.

KNT, the demo company, has 17 statement lines by 23 November 2026; the measure asks for 500. This writes a second,
clearly synthetic company into the spike's own throwaway database (run_spike.py makes it on a loopback server and
drops it afterwards). Journals go through the existing `record_journal`, so they are posted and balanced exactly as
the ledger route posts them. The figures come from a seeded random generator: the same seed gives the same books.

December 2026, one confirmed statement import:
- 470 lines the bank page shows as matched, each with a journal of the same date and amount (cleared by the report's
  date-and-amount rule);
- 30 lines not in the books (status imported);
- 12 book payments not yet on the statement (unpresented cheques);
- an opening journal on 30 November equal to the reconciliation period's opening balance.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta
from decimal import Decimal

CODE = "SPKS"
NAME = "Spike Scale Trading Sdn. Bhd. (synthetic)"
BANK_REF = "SPK01-SCALE-001"
LINES = 500
NOT_IN_BOOKS = 30
UNPRESENTED = 12
OPENING = Decimal("50000.00")
START, END = date(2026, 12, 1), date(2026, 12, 31)
SEED = 1501


def seed_scale(db):
    """Write the scale company with `db` (a psycopg connection with dict rows). Returns its tenant id and as-of date."""
    import main  # noqa: F401
    from services.routes.accounting.routes import JournalInput, record_journal

    tenant = db.execute("""INSERT INTO tenants(tenant_code,name,registration_number,admin_email)
        VALUES (%s,%s,'SPK01-SCALE','spike-scale@example.test') RETURNING id""", (CODE, NAME)).fetchone()["id"]
    user = db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
        VALUES (%s,'Spike scale accountant','spike-scale-accountant@example.test','local_admin','active')
        RETURNING *""", (tenant,)).fetchone()
    accounts = {}
    for code, name, kind, statement, normal in (
            ("1010", "Bank - Current Account", "asset", "balance_sheet", "debit"),
            ("3000", "Share Capital", "equity", "balance_sheet", "credit"),
            ("4000", "Sales - Goods", "income", "profit_and_loss", "credit"),
            ("6000", "Purchases and expenses", "expense", "profit_and_loss", "debit")):
        accounts[code] = str(db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type,statement,
                normal_balance) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
                                        (tenant, code, name, kind, statement, normal)).fetchone()["id"])
    periods = {}
    for code, first, last in (("2026-11", date(2026, 11, 1), date(2026, 11, 30)), ("2026-12", START, END)):
        periods[code] = str(db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on,status)
            VALUES (%s,%s,%s,%s,'open') RETURNING id""", (tenant, code, first, last)).fetchone()["id"])

    def journal(key, when, description, amount, contra):
        bank_side, other_side = ("debit", "credit") if amount > 0 else ("credit", "debit")
        value = abs(amount)
        record_journal(db, user, JournalInput(
            periodId=periods[when.strftime("%Y-%m")], idempotencyKey=f"spk01-scale:{key}", sourceType="manual",
            journalDate=when, description=description,
            lines=[{"accountId": accounts["1010"], bank_side: value}, {"accountId": accounts[contra], other_side: value}]))

    journal("opening", date(2026, 11, 30), "Spike scale opening funds", OPENING, "3000")

    rng = random.Random(SEED)
    outside = set(rng.sample(range(1, LINES + 1), NOT_IN_BOOKS))
    lines = []
    for row in range(1, LINES + 1):
        posted = START + timedelta(days=(row - 1) * 31 // LINES)
        money_in = rng.random() < 0.55
        amount = Decimal(rng.randint(2_000, 1_500_000)) / 100
        amount = amount if money_in else -amount
        kind = rng.choice(("Customer transfer", "Card settlement", "Cash deposit") if money_in
                          else ("Supplier payment", "Payroll transfer", "Utility bill", "Bank charge"))
        lines.append((row, posted, f"{kind} {row:03d}", f"SPK-{row:04d}", amount, row not in outside))
    statement_total = sum((amount for *_, amount, _ in lines), Decimal(0))
    source = hashlib.sha256(f"spk01-scale-statement:{SEED}:{LINES}".encode()).hexdigest()
    imported = db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
            mapping_version,imported_by,row_count,status)
        VALUES (%s,%s,%s,'csv','spk01-synthetic-v1',%s,%s,'confirmed') RETURNING id""",
                          (tenant, BANK_REF, source, user["id"], LINES)).fetchone()["id"]
    for row, posted, description, reference, amount, booked in lines:
        db.execute("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,description,reference,
                debit_decimal,credit_decimal,signed_amount_decimal,direction,currency,fingerprint,status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'MYR',%s,%s)""",
                   (tenant, imported, row, posted, description, reference, -amount if amount < 0 else None,
                    amount if amount > 0 else None, amount, "money_in" if amount > 0 else "money_out",
                    hashlib.sha256(f"spk01-scale:{row}".encode()).hexdigest(), "matched" if booked else "imported"))
        if booked:
            journal(f"line-{row}", posted, description, amount, "4000" if amount > 0 else "6000")
    for n in range(1, UNPRESENTED + 1):
        amount = -(Decimal(rng.randint(10_000, 900_000)) / 100)
        journal(f"cheque-{n}", END - timedelta(days=n % 4), f"Cheque {700100 + n} not yet presented", amount, "6000")
    book = db.execute("""SELECT COALESCE(SUM(l.debit-l.credit),0) AS amount FROM journal_lines l
        JOIN journal_headers j ON j.id=l.journal_id AND j.tenant_id=l.tenant_id
        WHERE l.tenant_id=%s AND l.account_id=%s AND j.status='posted'""", (tenant, accounts["1010"])).fetchone()["amount"]
    db.execute("""INSERT INTO bank_reconciliation_periods(tenant_id,bank_account_ref,starts_on,ends_on,opening_balance,
            closing_balance,book_balance) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
               (tenant, BANK_REF, START, END, OPENING, OPENING + statement_total, book))
    return tenant, END
