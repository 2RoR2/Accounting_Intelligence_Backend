"""World truth labels (DATA-01): what each generated document and bank line is, and what should happen to it.

One label per item of the synthetic world (plan 5.14). A document label holds the fields, line items and
repeated groups of the existing ground-truth format (``dataset_contract``, checked by the same rules as a
``Sample``) and adds the company, the
supplier or customer, the right account, the route the item should take through the lanes, the flags it
should raise and the items it should match. A bank-line label holds the line itself instead of fields.

Routes use the lane and fact names fixed in plan 5.5. A route is one lane and whether the item should pass
it; when it should not, the named facts that should fail. The validator rejects a lane or fact that 5.5
does not name, and a fact that the lane does not use.

No app, DB, queue or provider imports. Synthetic data only: ids that look like email addresses are refused,
because the plan keeps addresses out of the repository (5.14, the address plan).

usage:
  python -m ai.evaluation.world_truth LABELS.json [...]    validate label files
  python -m ai.evaluation.world_truth --write-schema       rewrite ai/schemas/world_truth.schema.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ai.evaluation.dataset_contract import (
    DECIMAL_PATTERN,
    GoldLabel,
    Kind,
    LineAnnotations,
    Nonempty,
    RepeatedGroup,
    StrictModel,
    check_labels,
    unique,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / 'ai' / 'schemas' / 'world_truth.schema.json'
GROUND_TRUTH_ID = 'urn:cos40005:module2:ground_truth:1.0.0'

# Plan 5.5, "Common document facts".
COMMON_FACTS = ('lane_on', 'supplier_known', 'fields_verified', 'no_flags', 'under_limit', 'period_open',
                'not_sampled', 'model_unchanged')
# Plan 5.5, lane-specific facts that have a fixed name; payee_account_same is FIXES-18E's.
FACTS = COMMON_FACTS + ('supplier_level', 'recurring_bill', 'payee_account_same')

# Plan 5.5, "The lanes": the named facts each lane checks. Conditions the plan describes without a fact
# name (an exact reference match, a payee name word, "3 days past due") cannot be listed; a label for an
# item that fails only those gives the lane with passes=false and no failing facts.
LANE_FACTS: dict[str, tuple[str, ...]] = {
    'bank.match.reference': ('lane_on',),
    'bank.match.unique': ('lane_on',),
    'bank.payment': ('lane_on', 'period_open', 'under_limit'),
    'bank.charge': ('lane_on', 'period_open', 'under_limit'),
    'bill.prepare': ('lane_on', 'supplier_known', 'fields_verified', 'no_flags', 'period_open', 'not_sampled',
                     'model_unchanged'),
    'bill.known_supplier': COMMON_FACTS + ('supplier_level', 'payee_account_same'),
    'bill.recurring': COMMON_FACTS + ('recurring_bill',),
    # 5.5 lists no under_limit for this lane but gives it the small-items limit, so the fact is allowed.
    'receipt.small': ('lane_on', 'fields_verified', 'no_flags', 'under_limit', 'period_open', 'not_sampled',
                      'model_unchanged'),
    'reminder.friendly': ('lane_on',),
    'request.document': ('lane_on',),
}
LANES = tuple(LANE_FACTS)
# Lanes whose every condition in 5.5 is a named fact: a label that says the item fails one of these must
# name at least one failing fact. The other lanes also have conditions without a name (decision 4).
FULLY_NAMED_LANES = frozenset({'bill.prepare', 'bill.known_supplier', 'bill.recurring'})

ItemKind = Literal['supplier_bill', 'receipt', 'sales_invoice', 'bank_line']
# Which items a lane can act on. These are also the coverage denominators of plan 7.2.
LANE_ITEMS: dict[str, str] = {
    'bank.match.reference': 'bank_line', 'bank.match.unique': 'bank_line', 'bank.payment': 'bank_line',
    'bank.charge': 'bank_line', 'request.document': 'bank_line',
    'bill.prepare': 'supplier_bill', 'bill.known_supplier': 'supplier_bill', 'bill.recurring': 'supplier_bill',
    'receipt.small': 'receipt', 'reminder.friendly': 'sales_invoice',
}
DOCUMENT_TYPES: dict[str, set[str]] = {'supplier_bill': {'bill', 'invoice'}, 'receipt': {'receipt'},
                                       'sales_invoice': {'invoice'}}

Lane = Literal[LANES]  # type: ignore[valid-type]
Fact = Literal[FACTS]  # type: ignore[valid-type]
# Slots and ids, never addresses: lower-case words joined by '-', '_' or '.'.
SLOT_PATTERN = r'^[a-z0-9]+(?:[-_.][a-z0-9]+)*$'
Slot = Annotated[str, Field(pattern=SLOT_PATTERN, max_length=80)]
Flag = Annotated[str, Field(pattern=r'^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$', max_length=60)]
Amount = Annotated[str, Field(pattern=DECIMAL_PATTERN)]
IsoDate = Annotated[str, Field(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')]
AccountCode = Annotated[str, Field(pattern=r'^[0-9A-Za-z][0-9A-Za-z-]*$', max_length=20)]


class Route(StrictModel):
    """One lane the item should take (passes=true) or the named facts that should fail it (passes=false)."""
    lane: Lane
    passes: bool
    failing_facts: list[Fact]

    @model_validator(mode='after')
    def facts_fit_lane(self):
        unique(self.failing_facts, 'failing fact')
        if self.passes and self.failing_facts:
            raise ValueError('A route that passes cannot list failing facts: ' + self.lane)
        stray = [fact for fact in self.failing_facts if fact not in LANE_FACTS[self.lane]]
        if stray:
            raise ValueError(f'Lane {self.lane} does not check {", ".join(stray)}')
        if not self.passes and not self.failing_facts and self.lane in FULLY_NAMED_LANES:
            raise ValueError(f'Lane {self.lane} has only named conditions: name the facts that fail')
        return self


class BankLine(StrictModel):
    posted_date: IsoDate
    amount: Amount  # signed: money in is positive, money out negative, as in expected_matches.csv
    currency: Annotated[str, Field(pattern=r'^[A-Z]{3}$')]
    description: Nonempty
    reference: Nonempty | None  # None when the statement layout has no reference column


class WorldLabel(StrictModel):
    item_id: Slot
    item_kind: ItemKind
    company: Slot
    document_type: Kind | None
    fields: list[GoldLabel]
    line_items: LineAnnotations | None  # as in a ground-truth Sample; None only on a bank line
    repeated_groups: list[RepeatedGroup]
    bank_line: BankLine | None
    supplier: Slot | None
    customer: Slot | None
    account: AccountCode | None
    routes: Annotated[list[Route], Field(min_length=1)]
    flags: list[Flag]
    matches: list[Slot]  # documents: the bank lines; bank lines: the documents
    note: Nonempty | None = None

    @model_validator(mode='after')
    def consistent_label(self):
        if self.item_kind == 'bank_line':
            if (self.bank_line is None or self.document_type is not None or self.fields
                    or self.line_items is not None or self.repeated_groups):
                raise ValueError('A bank-line label holds the line, with no document type, fields, '
                                 'line items or repeated groups')
        else:
            if self.bank_line is not None or self.document_type not in DOCUMENT_TYPES[self.item_kind]:
                raise ValueError(f'A {self.item_kind} label needs a document type in '
                                 f'{sorted(DOCUMENT_TYPES[self.item_kind])} and no bank line')
            if self.line_items is None:
                raise ValueError('A document label needs line_items (NOT_LABELLED when there are none)')
            # The same document checks as dataset_contract.Sample.consistent_sample.
            check_labels(self.fields, self.document_type, 'document')
            for row in self.line_items.rows:
                check_labels(row.cells, self.document_type, 'line')
            unique([g.group_id for g in self.repeated_groups], 'repeated group ID')
            unique([(g.scope, g.printed_order) for g in self.repeated_groups], 'group printed order within scope')
            for group in self.repeated_groups:
                check_labels(group.labels, self.document_type, group.scope)
        if self.item_kind in {'supplier_bill', 'receipt'} and (self.supplier is None or self.account is None):
            raise ValueError(f'A {self.item_kind} label needs a supplier and an account')
        unique([route.lane for route in self.routes], 'route lane')
        for route in self.routes:
            if LANE_ITEMS[route.lane] != self.item_kind:
                raise ValueError(f'Lane {route.lane} does not act on a {self.item_kind}')
        unique(self.flags, 'flag')
        unique(self.matches, 'match')
        if self.item_id in self.matches:
            raise ValueError('An item cannot match itself')
        return self


class WorldTruth(StrictModel):
    schema_version: Literal['1.0.0']
    artifact_type: Literal['world_truth']
    origin: Literal['SYNTHETIC']
    world_id: Slot
    world_revision: Nonempty
    labels: list[WorldLabel]

    @model_validator(mode='after')
    def consistent_world(self):
        unique([label.item_id for label in self.labels], 'item ID')
        by_id = {label.item_id: label for label in self.labels}
        for label in self.labels:
            for other_id in label.matches:
                other = by_id.get(other_id)
                if other is None:
                    raise ValueError(f'{label.item_id} matches unknown item {other_id}')
                if (label.item_kind == 'bank_line') == (other.item_kind == 'bank_line'):
                    raise ValueError(f'{label.item_id} must match across documents and bank lines')
                if other.company != label.company:
                    raise ValueError(f'{label.item_id} matches an item of another company')
                if label.item_id not in other.matches:
                    raise ValueError(f'Match {label.item_id} -> {other_id} is not listed both ways')
        return self


def _pairs(items):
    unique([key for key, _ in items], 'JSON object key')
    return dict(items)


def read_json(path: Path):
    """Read JSON, refusing duplicate object keys rather than silently keeping the last."""
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=_pairs)


def load_world_truth(path: Path) -> WorldTruth:
    return WorldTruth.model_validate(read_json(path))


def world_truth_json_schema() -> dict:
    """The structural schema, with the ground-truth types referenced from their own schema, not copied."""
    schema = WorldTruth.model_json_schema()
    shared = {'GoldLabel', 'Evidence', 'Candidate', 'Annotation', 'LineAnnotations', 'Row', 'RepeatedGroup'}
    for name in shared:
        schema['$defs'].pop(name, None)

    def relink(node):
        if isinstance(node, dict):
            ref = node.get('$ref', '')
            if ref.startswith('#/$defs/') and ref.removeprefix('#/$defs/') in shared:
                node['$ref'] = GROUND_TRUTH_ID + ref
            for value in node.values():
                relink(value)
        elif isinstance(node, list):
            for value in node:
                relink(value)
    relink(schema)
    schema['$schema'] = 'https://json-schema.org/draft/2020-12/schema'
    schema['$id'] = 'urn:cos40005:agentic:world_truth:1.0.0'
    schema['$comment'] = ('Structural schema, generated by python -m ai.evaluation.world_truth --write-schema. '
                          'GoldLabel comes from ground_truth.schema.json. Validate with '
                          'ai.evaluation.world_truth.load_world_truth, which also checks the lane-fact table, '
                          'the field dictionary and that every match is listed both ways.')
    return schema


def render_schema() -> str:
    return json.dumps(world_truth_json_schema(), indent=2) + '\n'


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Validate world truth label files (DATA-01).')
    parser.add_argument('paths', nargs='*', type=Path)
    parser.add_argument('--write-schema', action='store_true', help='rewrite ai/schemas/world_truth.schema.json')
    args = parser.parse_args(argv)
    if args.write_schema:
        SCHEMA_PATH.write_text(render_schema(), encoding='utf-8', newline='\n')
        print('wrote', SCHEMA_PATH.relative_to(ROOT).as_posix())
    failed = 0
    for path in args.paths:
        try:
            world = load_world_truth(path)
        except (ValueError, OSError) as error:
            failed += 1
            print(f'{path}: INVALID\n{error}', file=sys.stderr)
        else:
            print(f'{path}: {len(world.labels)} labels OK')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
