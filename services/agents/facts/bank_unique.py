"""The facts of ``bank.match.unique`` (plan 5.5; AG-25, docs/specs/AG-25.md): a bank line and a record that agree by
amount, date and name, when nothing else could explain the payment.

Read only, with no model, and always by company. Each fact works its answer out again from the database for the line
and record in the action's inputs, so a caller cannot hand it a result. Anything missing fails. The aim is no wrong
match: where a line can be read two ways, a fact fails and a person decides.

| Fact | Passes when |
|---|---|
| ``bank_amount_unique`` | The only open record of the line's amount, currency and direction, and the only open line of it |
| ``bank_date_near`` | The statement date is within ``BANK_UNIQUE_DAYS`` of the invoice date or of the due date |
| ``bank_payee_agrees`` | A telling name word is shared, or a person matched such lines to this party before; and the line names no other party |
| ``bank_no_rival`` | No other open or waiting document could be what the line pays |
| ``bank_record_payable`` | Nothing is allocated to the record, and its journal was not reversed without a new one |
| ``bank_number_not_another`` | The line does not carry the number of a different current record |
| ``bank_period_not_completed`` | The line's reconciliation period is not completed |

A **telling** word is one that points at one party: not a company-form or bank word, not a place, and not in the name
of any other party the company knows.

The open lines and records are the ones the Bank agent's candidates are built from (``facts/bank.open_lines`` and
``inbox.bank_records_by_amount``). AG-11's ``unique`` label is a looser rule and is not used here.
"""
from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property, lru_cache

from services.agents.facts import bank as shared

# Setting -> (default, least, most). One value for the whole platform, read from the environment. Each range ends at the
# default on its loose side, so a setting only ever makes the rule stricter; any other value fails the facts that use it.
DAYS, NAME_WORDS, EARLIER_MATCHES = "BANK_UNIQUE_DAYS", "BANK_UNIQUE_NAME_WORDS", "BANK_UNIQUE_EARLIER_MATCHES"
SETTINGS: Mapping[str, tuple[int, int, int]] = {
    DAYS: (7, 0, 7),
    NAME_WORDS: (1, 1, 5),
    EARLIER_MATCHES: (1, 1, 20),
}

# Malaysian states, federal territories and main towns, with common short forms: a shared place says nothing about who
# was paid. Words of three letters or more, as names are split.
_PLACES = """
    johor kedah kelantan melaka malacca negeri sembilan pahang perak perlis penang pulau pinang sabah sarawak selangor
    terengganu kuala lumpur labuan putrajaya wilayah persekutuan malaysia malaysian borneo
    kuching sibu miri bintulu limbang sarikei samarahan kota sri aman kapit mukah betong serian lawas marudi
    kinabalu sandakan tawau lahad datu keningau beaufort
    shah alam petaling jaya subang klang kajang ampang cheras puchong rawang gombak sepang cyberjaya bangi
    georgetown george town butterworth bukit mertajam ipoh taiping teluk intan alor setar star sungai petani kulim
    kangar bharu bahru baru johore batu pahat muar kluang skudai iskandar puteri pasir gudang seremban nilai port dickson
    kuantan temerloh bentong cameron highlands kemaman dungun langkawi manjung
    jalan taman utara selatan timur barat tengah north south east west central city town
"""
PLACES = frozenset(_PLACES.split())

SUM_LIMIT = 100_000  # the sums tried for one party before the search gives up (and the fact fails)


# ------------------------------------------------------------------------------------------------ settings

def setting(name: str) -> int | None:
    """The setting's value now, its default when it is not set, or None when it is not a whole number in its range."""
    default, least, most = SETTINGS[name]
    text = (os.getenv(name) or "").strip()
    if not text:
        return default
    if not re.fullmatch(r"[0-9]{1,4}", text):
        return None
    value = int(text)
    return value if least <= value <= most else None


def thresholds() -> dict[str, int | None]:
    """The three values in force, for a live confirmation's evidence."""
    return {"days": setting(DAYS), "nameWords": setting(NAME_WORDS), "earlierMatches": setting(EARLIER_MATCHES)}


# ------------------------------------------------------------------------------------------------ the pure rules

@lru_cache(maxsize=4096)  # the same few hundred names are asked for every line of a run
def words(text: str | None) -> frozenset[str]:
    """The words that may tell one party from another: no company-form word, no bank word, no place."""
    from services.insights.inbox import BANK_NOISE, NAME_NOISE, _tokens
    return frozenset(_tokens(text, NAME_NOISE | BANK_NOISE | PLACES))


@lru_cache(maxsize=4096)
def party_key(name: str | None) -> frozenset[str]:
    """Which party a name is: its words, so "Bina Jaya Sdn. Bhd." and "BINA JAYA S/B" are one."""
    from validation.matching.vendor_matching import normalize_vendor_name
    return words(name) or frozenset({normalize_vendor_name(name or "")} - {""})


def others_words(party: str | None, known: Iterable[str]) -> frozenset[str]:
    """Every word in the names of the other parties the company knows."""
    own = party_key(party)
    return frozenset().union(*(words(name) for name in known if party_key(name) != own))


def near(posted: date | None, anchors: Iterable[date | None], days: int | None) -> bool:
    if posted is None or days is None:
        return False
    return any(anchor is not None and abs((posted - anchor).days) <= days for anchor in anchors)


def name_agrees(text: str, party: str | None, known: Iterable[str], least: int | None) -> bool:
    """At least ``least`` telling words of the party are in the line."""
    return least is not None and len((words(party) - others_words(party, known)) & words(text)) >= least


def names_another(text: str, party: str | None, known: Iterable[str]) -> bool:
    """The line carries a word of another known party that this party's own name does not have."""
    return bool((others_words(party, known) - words(party)) & words(text))


def remembered(description: str | None, party: str | None, history: Iterable[Mapping], known: Iterable[str],
               least: int | None) -> bool:
    """Whether earlier matches a person made tie one telling word of the line to this party. ``history``: earlier
    matched lines, each with ``line_id``, ``description``, ``party`` and ``by_person``. A match to anyone else, whoever
    made it, spoils the word."""
    if least is None or not party_key(party):
        return False
    telling = words(description) - others_words(party, known)
    lines: dict[str, set] = defaultdict(set)
    spoiled: set[str] = set()
    for row in history:
        shared_words = telling & words(row["description"])
        if party_key(row["party"]) != party_key(party):
            spoiled |= shared_words
        elif row["by_person"]:
            for word in shared_words:
                lines[word].add(row["line_id"])
    return any(len(found) >= least for word, found in lines.items() if word not in spoiled)


def adds_up(amounts: Iterable[Decimal], target: Decimal, limit: int = SUM_LIMIT) -> bool | None:
    """Whether two or more of the amounts add up exactly to ``target``. None when the search is too large to finish."""
    goal = int(target * 100)
    singles: set[int] = set()  # sums of one amount
    sums: set[int] = set()  # sums of two or more
    for amount in amounts:
        cents = int(amount * 100)
        if not 0 < cents < goal:
            continue
        sums |= {total + cents for total in singles | sums if total + cents <= goal}
        singles.add(cents)
        if goal in sums:
            return True
        if len(sums) > limit:
            return None
    return False


def _compact(text: str | None) -> str:
    return re.sub(r"[^0-9a-z]", "", (text or "").lower())


@lru_cache(maxsize=4096)
def number_marks(number: str | None) -> frozenset[str]:
    """What stands for a document number in a bank line: the number without punctuation, and its last group of three
    digits or more (a year is skipped when there is another group)."""
    whole = _compact(number)
    marks = {whole} if len(whole) >= 4 and re.search(r"\d", whole) else set()
    groups = re.findall(r"\d{3,}", number or "")
    running = [group for group in groups if not re.fullmatch(r"(19|20)\d\d", group)] or groups
    return frozenset(marks | ({running[-1].lstrip("0") or "0"} if running else set()))


def names_number(text: str, marks: frozenset[str]) -> bool:
    groups = {group.lstrip("0") or "0" for group in re.findall(r"\d{3,}", text or "")}
    compact = _compact(text)
    return any(mark in groups or (len(mark) >= 4 and not mark.isdigit() and mark in compact) for mark in marks)


# ------------------------------------------------------------------------------------------------ one line and record

RECORD = """SELECT r.id, r.document_id, r.category, r.invoice_date, r.due_date, r.invoice_number, r.reference_number,
        CASE WHEN r.category='accounts_payable' THEN r.supplier_name ELSE r.buyer_name END AS party,
        COALESCE(r.amount_due, r.total_amount) AS full_amount, {outstanding} AS outstanding
    FROM standardised_records r WHERE r.id=%s AND r.tenant_id=%s"""

NUMBERS = """SELECT r.id, r.invoice_number, r.reference_number FROM standardised_records r
    WHERE r.tenant_id=%s AND r.is_current AND (r.invoice_number IS NOT NULL OR r.reference_number IS NOT NULL)"""

PARTIES = """SELECT DISTINCT CASE WHEN r.category='accounts_payable' THEN r.supplier_name ELSE r.buyer_name END AS name
        FROM standardised_records r WHERE r.tenant_id=%(t)s AND r.is_current
    UNION SELECT vendor_name FROM vendors WHERE tenant_id=%(t)s
    UNION SELECT customer_name FROM customers WHERE tenant_id=%(t)s"""

# Invoices and bills nobody has approved yet, with what was read from them. They have no record row.
WAITING = """SELECT d.id, d.category, p.field_key, COALESCE(p.current_value, p.normalized_value) AS value
    FROM documents d
    JOIN raw_extractions e ON e.document_id=d.id AND e.is_current
    JOIN field_predictions p ON p.extraction_id=e.id AND p.document_id=d.id AND p.field_key=ANY(%s)
    WHERE d.tenant_id=%s AND d.excluded_at IS NULL AND d.kind IN ('invoice','bill')
      AND NOT EXISTS (SELECT 1 FROM standardised_records r
          WHERE r.document_id=d.id AND r.tenant_id=d.tenant_id AND r.is_current)"""

HISTORY = """SELECT t.id AS line_id, t.description, u.role <> 'agent' AS by_person,
        CASE WHEN r.category='accounts_payable' THEN r.supplier_name ELSE r.buyer_name END AS party
    FROM bank_transactions t
    JOIN settlements s ON s.tenant_id=t.tenant_id AND s.source_type='bank_import' AND s.source_id=t.id
    JOIN settlement_allocations a ON a.settlement_id=s.id AND a.tenant_id=s.tenant_id AND a.status='active'
        AND NOT EXISTS (SELECT 1 FROM settlement_allocations undo
            WHERE undo.tenant_id=a.tenant_id AND undo.reverses_allocation_id=a.id)
    JOIN standardised_records r ON r.id=a.record_id AND r.tenant_id=a.tenant_id
    LEFT JOIN users u ON u.id=a.created_by AND u.tenant_id=a.tenant_id
    WHERE t.tenant_id=%s AND t.status='matched'"""

JOURNALS = """SELECT bool_or(status='reversed') AS reversed, bool_or(status='posted') AS posted FROM journal_headers
    WHERE tenant_id=%s AND source_type IN ('document','adjustment') AND source_id=%s"""


class View:
    """One line and one record of one company, read when a fact asks for them."""

    def __init__(self, ctx):
        self.db, self.tenant_id = ctx.db, ctx.tenant_id
        self.line_id, self.record_id = ctx.inputs.get("bankTransactionId"), ctx.inputs.get("recordId")

    @cached_property
    def open_lines(self) -> list[dict]:
        return shared.open_lines(self.db, self.tenant_id)

    @cached_property
    def line(self) -> dict | None:
        if not self.line_id or not self.record_id:
            return None
        from services.routes.home.lanes import BANK_LINE_CLASSIFIED
        lines = shared.OPEN_LINES.format(classified=BANK_LINE_CLASSIFIED)
        return self.db.execute(f"SELECT * FROM ({lines}) line WHERE line.id::text=%s",
                               (self.tenant_id, str(self.line_id))).fetchone()

    @property
    def text(self) -> str:
        return f"{self.line['reference'] or ''} {self.line['description'] or ''}"

    @cached_property
    def record(self) -> dict | None:
        from services.routes.home.lanes import OUTSTANDING
        if not self.line:
            return None
        return self.db.execute(RECORD.format(outstanding=OUTSTANDING), (self.record_id, self.tenant_id)).fetchone()

    @cached_property
    def open_records(self) -> Mapping[tuple, list]:
        """Approved invoices and bills with money still owed, by (amount, currency, direction)."""
        from services.insights.inbox import bank_records_by_amount
        return bank_records_by_amount(self.db, self.tenant_id)

    @cached_property
    def waiting(self) -> list[dict]:
        """Each invoice or bill waiting for approval: its category, party names and amounts, as far as they were read."""
        from services.insights import fraud
        found: dict = {}
        for row in self.db.execute(WAITING, (fraud.FIELD_KEYS, self.tenant_id)).fetchall():
            item = found.setdefault(row["id"], {"category": row["category"], "parties": set(), "amounts": set()})
            if row["field_key"] in fraud.COUNTERPARTY_KEYS[row["category"]] and row["value"]:
                item["parties"].add(row["value"])
            if row["field_key"] in fraud.TOTAL_KEYS and (amount := fraud.to_decimal(row["value"])) is not None:
                item["amounts"].add(amount)
        return list(found.values())

    @cached_property
    def known(self) -> list[str]:
        """Every party name the company has: on current records, in its lists, and on documents waiting for approval."""
        names = {row["name"] for row in self.db.execute(PARTIES, {"t": self.tenant_id}).fetchall() if row["name"]}
        return sorted(names.union(*(item["parties"] for item in self.waiting)))


def _pair(ctx) -> View | None:
    view = View(ctx)
    return view if view.line and view.record else None


# ------------------------------------------------------------------------------------------------ facts

def bank_amount_unique(ctx) -> bool:
    from services.insights.inbox import bank_amount_key
    view = _pair(ctx)
    if view is None:
        return False
    key = bank_amount_key(view.line)
    return ([str(record["id"]) for record in view.open_records.get(key, [])] == [str(view.record_id)]
            and sum(1 for line in view.open_lines if bank_amount_key(line) == key) == 1)


def bank_date_near(ctx) -> bool:
    view = _pair(ctx)
    return view is not None and near(view.line["posted_date"], (view.record["invoice_date"], view.record["due_date"]),
                                     setting(DAYS))


def bank_payee_agrees(ctx) -> bool:
    view = _pair(ctx)
    if view is None or not view.record["party"]:
        return False
    party = view.record["party"]
    least_words, least_matches = setting(NAME_WORDS), setting(EARLIER_MATCHES)
    if least_words is None or least_matches is None or names_another(view.text, party, view.known):
        return False
    if name_agrees(view.text, party, view.known, least_words):
        return True
    history = view.db.execute(HISTORY, (view.tenant_id,)).fetchall()
    return remembered(view.line["description"], party, history, view.known, least_matches)


def bank_no_rival(ctx) -> bool:
    view = _pair(ctx)
    days = setting(DAYS)
    if view is None or days is None or not view.line["posted_date"]:
        return False
    own = party_key(view.record["party"])
    if not own:
        return False
    amount, category = abs(view.line["signed_amount_decimal"]), view.record["category"]
    for item in view.waiting:
        if item["category"] == category and (amount in item["amounts"]
                                             or own in {party_key(name) for name in item["parties"]}):
            return False
    latest = view.line["posted_date"] + timedelta(days=days)
    currency, direction = (view.line["currency"] or "").strip(), view.line["direction"]
    others: dict[frozenset, list[Decimal]] = defaultdict(list)
    for (owed, record_currency, record_direction), records in view.open_records.items():
        if (record_currency, record_direction) != (currency, direction):
            continue
        for record in records:
            if str(record["id"]) == str(view.record_id):
                continue
            if record["invoice_date"] is not None and record["invoice_date"] > latest:
                continue  # billed after the payment
            key = party_key(record["party"])
            if not key or key == own:
                return False  # the same party, or a party nobody can name
            others[key].append(owed)
    return all(adds_up(amounts, amount) is False for amounts in others.values())


def bank_record_payable(ctx) -> bool:
    view = _pair(ctx)
    if view is None or view.record["full_amount"] is None or view.record["outstanding"] != view.record["full_amount"]:
        return False
    journals = view.db.execute(JOURNALS, (view.tenant_id, view.record["document_id"])).fetchone()
    return bool(journals["posted"]) or not journals["reversed"]


def bank_number_not_another(ctx) -> bool:
    view = _pair(ctx)
    if view is None:
        return False
    own = number_marks(view.record["invoice_number"]) | number_marks(view.record["reference_number"])
    for row in view.db.execute(NUMBERS, (view.tenant_id,)).fetchall():
        if str(row["id"]) == str(view.record_id):
            continue
        marks = number_marks(row["invoice_number"]) | number_marks(row["reference_number"])
        if names_number(view.text, marks - own):
            return False
    return True


def bank_period_not_completed(ctx) -> bool:
    view = _pair(ctx)
    if view is None or not view.line["posted_date"]:
        return False
    done = view.db.execute("SELECT bank_period_completed(%s, %s, %s) AS done",
                           (view.tenant_id, view.line["import_id"], view.line["posted_date"])).fetchone()["done"]
    return done is False


FACTS = {
    "bank_amount_unique": bank_amount_unique,
    "bank_date_near": bank_date_near,
    "bank_payee_agrees": bank_payee_agrees,
    "bank_no_rival": bank_no_rival,
    "bank_record_payable": bank_record_payable,
    "bank_number_not_another": bank_number_not_another,
    "bank_period_not_completed": bank_period_not_completed,
}
