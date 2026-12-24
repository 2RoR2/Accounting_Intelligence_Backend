"""Bank facts (plan 5.5, 5.7; AG-11, docs/specs/AG-11.md): the records a bank line may pay, and why each one.

Read only, with no model. It reuses the rules the screens already apply, so a shadow proposal agrees with what
people see:

- the open records a line may pay (approved invoices and bills with money still owed, of the line's amount,
  currency and direction), the candidates the matching rules already stored, and the matching memory are the AI
  inbox's own queries (``services/insights/inbox.py``);
- the exact rule (amount, currency, direction and reference) is the one the bank routes run when an import is
  confirmed: ``_eligible_records`` and ``_matching_records`` in ``services/routes/bank/routes.py``.
  ``_bank_candidates`` itself saves the candidates it finds, so it is not called; its two read-only parts are;
- the labels come from ``score_candidate``.

Labels (plan AG-11):

| Label | Means |
|---|---|
| ``rule`` | The matching rules propose this record: a stored candidate, or the exact rule run now |
| ``exact_reference`` | The digits of the record's invoice or reference number appear in the line's text (``Match``) |
| ``unique`` | The rule of ``bank.match.unique`` (5.5): the only open record of this amount for the line and the only open line of this amount for the record, dated within 7 days, and the payee name agrees through a shared name word or an earlier match (``Similar`` by name, or ``Memory``) |
| ``memory`` | Lines with these description words were matched to this party before (``Memory``) |
| ``similar`` | A similar name, or a statement date within 7 days (``Similar``) |

A statement with no reference column never carries ``rule`` (the exact rule needs that column). It carries
``exact_reference`` only where the payer typed the number into the transfer details, as DuitNow lines often do;
otherwise ``unique`` is its only way to a single clear candidate, as the plan says.

``FACTS`` holds two facts for the bank match lanes AG-15 and AG-25 will add. Each one works the answer out again from
the database for the line and record in the action's inputs, so a caller cannot hand it a result.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from decimal import Decimal

from services.bank import payable

LABELS = ("rule", "exact_reference", "unique", "memory", "similar")
_LABEL_OF_BASIS = {"Rule": "rule", "Match": "exact_reference", "Memory": "memory", "Similar": "similar"}

# The same lines the AI inbox offers to match (services/insights/inbox.bank_items): in a confirmed import, not
# matched, not ignored, not part paid, not recorded as a money document and not coded to an account.
OPEN_LINES = """SELECT t.id, t.import_id, t.posted_date, t.description, t.reference, t.signed_amount_decimal,
        t.direction, t.currency, t.status, t.source_row
    FROM bank_transactions t JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
    WHERE t.tenant_id=%s AND i.status='confirmed' AND t.status IN ('imported','proposed')
      AND t.direction IS NOT NULL AND t.recorded_document_id IS NULL AND t.signed_amount_decimal IS NOT NULL
      AND NOT {classified}{one}
      AND NOT EXISTS (SELECT 1 FROM settlements s
          JOIN settlement_allocations a ON a.settlement_id=s.id AND a.tenant_id=s.tenant_id AND a.status='active'
          WHERE s.tenant_id=t.tenant_id AND s.source_type='bank_import' AND s.source_id=t.id AND s.status='recorded'
            AND NOT EXISTS (SELECT 1 FROM settlement_allocations undo WHERE undo.tenant_id=a.tenant_id
                AND undo.reverses_allocation_id=a.id))
    ORDER BY t.posted_date NULLS LAST, t.source_row, t.id"""


@dataclass(frozen=True)
class Candidate:
    """One open record a bank line may pay. Ids, amounts and labels only: no party name or free text."""
    record_id: str
    document_id: str | None
    document_code: str | None
    category: str | None
    revision: int | None
    amount: str
    currency: str
    candidate_id: str | None  # the stored reconciliation_candidates row, when the matching rules saved one
    labels: tuple[str, ...]
    score: int  # the AI inbox's ranking (BASIS_SCORE); 0 when no label but the amount agrees

    def as_dict(self) -> dict:
        return {"recordId": self.record_id, "documentId": self.document_id, "documentCode": self.document_code,
                "category": self.category, "revision": self.revision, "amount": self.amount,
                "currency": self.currency, "candidateId": self.candidate_id, "labels": list(self.labels),
                "score": self.score}


@dataclass
class Book:
    """What one company's lines are matched against, read once per run."""
    tenant_id: object
    by_amount: Mapping[tuple, list]
    stored: Mapping[tuple[str, str], Mapping]
    exact: set[tuple[str, str]]
    memory: Mapping[str, set[str]]
    open_lines_by_amount: Counter = field(default_factory=Counter)
    not_payable: AbstractSet[str] = frozenset()  # record ids whose bill was reversed and not posted again: never a candidate


def _inbox():
    # The inbox imports screen modules, so it is read only when a run needs it.
    from services.insights import inbox
    return inbox


def _bank_routes():
    """The bank route module, with the application loaded first (as services/agents/actions/bank.py does)."""
    import main  # noqa: F401  (the route modules import from main, and main registers them)
    from services.routes.bank import routes as bank
    return bank


def open_lines(db, tenant_id, line_id=None) -> list[dict]:
    """Every line of the company waiting to be matched, oldest first; or only ``line_id``, if it still waits."""
    from services.routes.home.lanes import BANK_LINE_CLASSIFIED
    return [dict(row) for row in db.execute(OPEN_LINES.format(
        classified=BANK_LINE_CLASSIFIED, one=" AND t.id::text=%s" if line_id else ""),
        (tenant_id, str(line_id)) if line_id else (tenant_id,)).fetchall()]


def _exact(db, tenant_id, lines: Iterable[Mapping]) -> set[tuple[str, str]]:
    """(line id, record id) pairs the exact rule matches now, run read-only as ``_bank_candidates`` runs it."""
    lines = [line for line in lines if line.get("reference") and line.get("posted_date")]
    if not lines:
        return set()
    bank = _bank_routes()
    by_total: dict = {}
    for record in bank._eligible_records(db, tenant_id):
        by_total.setdefault(record["total_amount"], []).append(record)
    pairs = set()
    for line in lines:
        transaction = {"amount": abs(line["signed_amount_decimal"]), "signed": line["signed_amount_decimal"],
                       "direction": line["direction"], "currency": line["currency"], "reference": line["reference"]}
        for record_id in bank._matching_records(line["id"], transaction, by_total.get(transaction["amount"], [])):
            pairs.add((str(line["id"]), str(record_id)))
    return pairs


def load(db, tenant_id, lines: Sequence[Mapping], all_open: Sequence[Mapping] | None = None) -> Book:
    """The records, stored candidates, exact-rule pairs and memory for these lines. ``all_open`` is every open line
    of the company (for "one line for the record"); it defaults to ``lines``."""
    inbox = _inbox()
    everyone = lines if all_open is None else all_open
    by_amount = inbox.bank_records_by_amount(db, tenant_id, reversed_too=True)
    wanted = {inbox.bank_amount_key(line) for line in lines}
    return Book(tenant_id=tenant_id, by_amount=by_amount,
                not_payable=payable.not_payable(db, tenant_id, [record["id"] for key in wanted
                                                                for record in by_amount.get(key, [])]),
                stored=inbox.bank_rule_candidates(db, tenant_id, [line["id"] for line in lines]),
                exact=_exact(db, tenant_id, lines), memory=inbox.bank_match_memory(db, tenant_id),
                open_lines_by_amount=Counter(inbox.bank_amount_key(line) for line in everyone))


def _unique(book: Book, line: Mapping, record: Mapping, options: list, remembered: set[str]) -> bool:
    """5.5's ``bank.match.unique`` rule, from ``score_candidate`` itself: asked once with no statement date (so
    ``Similar`` can only mean the name) and once with no name or number (so ``Similar`` can only mean the date)."""
    inbox = _inbox()
    if len(options) != 1 or book.open_lines_by_amount[inbox.bank_amount_key(line)] != 1:
        return False
    by_name = inbox.score_candidate({**line, "posted_date": None}, record, rule=False, memory=remembered)
    by_date = inbox.score_candidate(line, {**record, "party": "", "invoice_number": None, "reference_number": None},
                                    rule=False, memory=set())
    return "Similar" in by_date and bool({"Similar", "Memory"} & set(by_name))


def candidates(book: Book, line: Mapping) -> list[Candidate]:
    """Every open record of the line's amount, currency and direction with its labels, best first. A record whose bill was
    reversed is left out, but it still counts as a second explanation of the payment (``bank_reference_match`` and
    ``_unique`` count ``by_amount``), so a person decides that line."""
    inbox = _inbox()
    options = book.by_amount.get(inbox.bank_amount_key(line), [])
    remembered = inbox.remembered_parties(book.memory, line)
    found = []
    for record in options:
        if str(record["id"]) in book.not_payable:
            continue
        pair = (str(line["id"]), str(record["id"]))
        stored = book.stored.get(pair)
        basis = inbox.score_candidate(line, record, rule=stored is not None or pair in book.exact, memory=remembered)
        labels = {_LABEL_OF_BASIS[name] for name in basis}
        if _unique(book, line, record, options, remembered):
            labels.add("unique")
        found.append(Candidate(
            record_id=str(record["id"]), document_id=record["document_id"] and str(record["document_id"]),
            document_code=record.get("document_code"), category=record.get("category"),
            revision=record.get("revision_number"), amount=f"{Decimal(record['outstanding']):.2f}",
            currency=(record.get("currency") or "").strip(), candidate_id=str(stored["id"]) if stored else None,
            labels=tuple(label for label in LABELS if label in labels),
            score=sum(inbox.BASIS_SCORE[name] for name in basis)))
    return sorted(found, key=lambda item: (-item.score, item.record_id))


def choose(found: list[Candidate]) -> tuple[Candidate | None, str]:
    """The AI inbox's choice: the best labelled record, unless two are equally good. Returns it and why."""
    if not found:
        return None, "no_candidate"
    labelled = [item for item in found if item.score > 0]
    if not labelled:
        return None, "no_basis"
    if len(labelled) > 1 and labelled[0].score == labelled[1].score:
        return None, "tie"
    return labelled[0], "best"


# ------------------------------------------------------------------------------------------------ facts

def _line_and_book(ctx):
    line_id = ctx.inputs.get("bankTransactionId")
    if not line_id or not ctx.inputs.get("recordId"):
        return None, None
    everyone = open_lines(ctx.db, ctx.tenant_id)
    line = next((item for item in everyone if str(item["id"]) == str(line_id)), None)
    return (line, load(ctx.db, ctx.tenant_id, [line], everyone)) if line else (None, None)


def _pair(ctx) -> tuple[Mapping | None, Book | None, Candidate | None]:
    """The line, the book and the candidate the action's inputs name, worked out again from the database."""
    line, book = _line_and_book(ctx)
    if line is None or book is None:
        return None, None, None
    record_id = str(ctx.inputs["recordId"])
    found = next((item for item in candidates(book, line) if item.record_id == record_id), None)
    return line, book, found


def bank_reference_match(ctx) -> bool:
    """``bank.match.reference``: the exact rule matches, and the line has one candidate and the record one line."""
    line, book, pair = _pair(ctx)
    if line is None or book is None or pair is None or "rule" not in pair.labels:
        return False
    key = _inbox().bank_amount_key(line)
    return len(book.by_amount.get(key, [])) == 1 and book.open_lines_by_amount[key] == 1


def bank_unique_match(ctx) -> bool:
    """``bank.match.unique``: the line and the record carry the ``unique`` label."""
    _line, _book, pair = _pair(ctx)
    return pair is not None and "unique" in pair.labels


FACTS = {"bank_reference_match": bank_reference_match, "bank_unique_match": bank_unique_match}
