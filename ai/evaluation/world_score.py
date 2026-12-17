"""Score stored agent proposals against world truth labels (DATA-01), per lane.

Replay evidence from synthetic data (plan 5.14). The figures per lane, each printed with its counts (plan 7.2):

  agreement                   proposals whose route and content equal the label, over scored proposals
  would-be-automatic errors   proposals that passed the lane (the policy would have let them through)
                              but do not equal the label
  coverage                    items with a passing proposal in the lane, over every labelled item the lane
                              acts on (bank lines, supplier bills, receipts or sales invoices)
  correct coverage            the same, counting only passing proposals that agree with the label

A proposal's route equals the label when both pass the lane, or both fail it with the same named facts of
that lane. A lane the label does not list means the item should not pass it: any proposal that fails it
agrees on the route, whatever facts it names. Failed-fact names the lane does not check are counted per lane
as unrecognised, and play no part in agreement. Content compares only what the lane decides (``COMPARED``)
plus the flags.

Proposals that cannot be scored are counted apart, with how many of them passed: unlabelled (the item has
no label) and off-lane (the lane does not act on that kind of item).

No app, DB, queue or provider imports. The proposals are an exported file; reading them from the agent log
is AG-12's job.

usage:
  python -m ai.evaluation.world_score --labels LABELS.json --proposals PROPOSALS.json [--json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from ai.evaluation.dataset_contract import StrictModel, unique
from ai.evaluation.world_truth import (
    LANE_FACTS,
    LANE_ITEMS,
    LANES,
    AccountCode,
    Flag,
    Lane,
    Route,
    Slot,
    WorldLabel,
    WorldTruth,
    load_world_truth,
    read_json,
)

HEADING = "Replay evidence from synthetic data. Not from SAIC's accountants."

# What each lane decides, compared with the label besides the flags (the outcome rule for replay).
COMPARED: dict[str, tuple[str, ...]] = {
    'bank.match.reference': ('matches',),
    'bank.match.unique': ('matches',),
    'bank.payment': ('matches', 'supplier'),
    'bank.charge': ('account',),
    'bill.prepare': ('supplier', 'account'),
    'bill.known_supplier': ('supplier', 'account'),
    'bill.recurring': ('supplier', 'account'),
    # 5.5: with an unmatched bank line of the same amount, the agent proposes matching the receipt to it.
    'receipt.small': ('account', 'matches'),
    'reminder.friendly': ('customer',),
    'request.document': (),
}
COUNTS = ('proposals', 'unlabelled', 'unlabelled_automatic', 'off_lane', 'off_lane_automatic', 'labelled',
          'agreed', 'automatic', 'automatic_errors', 'unrecognised_facts')
FactName = Annotated[str, Field(pattern=r'^[a-z][a-z0-9_]*$', max_length=60)]


class Proposal(StrictModel):
    """One stored proposal: the lane it passed, or the nearest lane and the facts that failed (plan 5.5)."""
    proposal_id: Slot
    subject_id: Slot
    lane: Lane
    passed: bool
    failed_facts: list[FactName]
    account: AccountCode | None
    supplier: Slot | None
    customer: Slot | None
    matches: list[Slot]
    flags: list[Flag]

    @model_validator(mode='after')
    def consistent_proposal(self):
        unique(self.failed_facts, 'failed fact')
        if self.passed and self.failed_facts:
            raise ValueError('A proposal that passed cannot list failed facts: ' + self.proposal_id)
        return self


class StoredProposals(StrictModel):
    schema_version: Literal['1.0.0']
    artifact_type: Literal['world_proposals']
    world_id: Slot
    proposals: list[Proposal]

    @model_validator(mode='after')
    def one_per_lane(self):
        unique([p.proposal_id for p in self.proposals], 'proposal ID')
        unique([(p.subject_id, p.lane) for p in self.proposals], 'proposal for one item and lane')
        return self


def load_proposals(path: Path) -> StoredProposals:
    return StoredProposals.model_validate(read_json(path))


def unrecognised(proposal: Proposal) -> list[str]:
    """Failed-fact names the proposal's lane does not check: misspellings, or conditions 5.5 does not name."""
    return [fact for fact in proposal.failed_facts if fact not in LANE_FACTS[proposal.lane]]


def route_agrees(proposal: Proposal, route: Route | None) -> bool:
    if route is None:  # the label does not list the lane: the item should not pass it
        return not proposal.passed
    if proposal.passed != route.passes:
        return False
    named = {fact for fact in proposal.failed_facts if fact in LANE_FACTS[proposal.lane]}
    return route.passes or named == set(route.failing_facts)


def content_agrees(proposal: Proposal, label: WorldLabel) -> bool:
    for name in COMPARED[proposal.lane] + ('flags',):
        mine, truth = getattr(proposal, name), getattr(label, name)
        if isinstance(truth, list):
            mine, truth = sorted(mine), sorted(truth)
        if mine != truth:
            return False
    return True


def agrees(proposal: Proposal, label: WorldLabel) -> bool:
    route = next((r for r in label.routes if r.lane == proposal.lane), None)
    return route_agrees(proposal, route) and content_agrees(proposal, label)


def ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def score(world: WorldTruth, stored: StoredProposals) -> dict:
    if stored.world_id != world.world_id:
        raise ValueError(f'Proposals are for world {stored.world_id}, labels for {world.world_id}')
    labels = {label.item_id: label for label in world.labels}
    lanes: dict[str, dict[str, Any]] = {}
    for lane in LANES:
        kind = LANE_ITEMS[lane]
        mine = [p for p in stored.proposals if p.lane == lane]
        unlabelled = [p for p in mine if p.subject_id not in labels]
        off_lane = [p for p in mine if p.subject_id in labels and labels[p.subject_id].item_kind != kind]
        scored = [p for p in mine if p.subject_id in labels and labels[p.subject_id].item_kind == kind]
        agreed = [p for p in scored if agrees(p, labels[p.subject_id])]
        automatic = [p for p in scored if p.passed]
        errors = [p for p in automatic if p not in agreed]
        eligible = {i for i, label in labels.items() if label.item_kind == kind}
        covered = {p.subject_id for p in automatic}
        correct = {p.subject_id for p in automatic if p in agreed}
        expected = {i for i in eligible if any(r.lane == lane and r.passes for r in labels[i].routes)}
        strange = [name for p in mine for name in unrecognised(p)]
        lanes[lane] = {
            'proposals': len(mine),
            'unlabelled': len(unlabelled), 'unlabelled_automatic': sum(p.passed for p in unlabelled),
            'off_lane': len(off_lane), 'off_lane_automatic': sum(p.passed for p in off_lane),
            'labelled': len(scored), 'agreed': len(agreed), 'agreement': ratio(len(agreed), len(scored)),
            'automatic': len(automatic), 'automatic_errors': len(errors),
            'automatic_error_ids': sorted(p.proposal_id for p in errors),
            'eligible': len(eligible), 'covered': len(covered), 'coverage': ratio(len(covered), len(eligible)),
            'correct_covered': len(correct), 'correct_coverage': ratio(len(correct), len(eligible)),
            'expected': len(expected),
            'unrecognised_facts': len(strange), 'unrecognised_fact_names': sorted(set(strange)),
        }
    totals: dict[str, Any] = {key: sum(row[key] for row in lanes.values()) for key in COUNTS}
    totals['agreement'] = ratio(totals['agreed'], totals['labelled'])
    proposed = {p.subject_id for p in stored.proposals}
    return {
        'heading': HEADING, 'world_id': world.world_id, 'world_revision': world.world_revision,
        'labels': len(labels), 'proposals': len(stored.proposals),
        'labels_without_proposal': sorted(i for i in labels if i not in proposed),
        'lanes': lanes, 'totals': totals,
    }


def percent(part: int, whole: int) -> str:
    return f'{part}/{whole} ({100 * part / whole:.1f}%)' if whole else f'{part}/{whole} (n/a)'


def errors_cell(row: dict) -> str:
    cell = f"{row['automatic_errors']} of {row['automatic']} automatic"
    if row['unlabelled_automatic']:
        cell += f" +{row['unlabelled_automatic']} unlabelled"
    if row['off_lane_automatic']:
        cell += f" +{row['off_lane_automatic']} off-lane"
    return cell


def unscored_cell(row: dict) -> str:
    parts = [f"{row[key]} {name}" for key, name in (('unlabelled', 'unlabelled'), ('off_lane', 'off-lane'))
             if row[key]]
    return ', '.join(parts) or '-'


def render(report: dict) -> str:
    missing = report['labels_without_proposal']
    lines = [report['heading'],
             f"World {report['world_id']} ({report['world_revision']}): {report['labels']} labels, "
             f"{report['proposals']} proposals, {len(missing)} labels with no proposal"
             + (f" ({', '.join(missing)})" if missing else ''),
             '',
             (f"{'Lane':<21} {'Proposals':>9}  {'Agreement':<14} {'Would-be-automatic errors':<38} "
              f"{'Coverage':<13} {'Correct coverage':<16} {'Expected':>8} {'Unrecognised facts':>18}  Unscored")]
    for lane, row in report['lanes'].items():
        lines.append(f"{lane:<21} {row['proposals']:>9}  {percent(row['agreed'], row['labelled']):<14} "
                     f"{errors_cell(row):<38} {percent(row['covered'], row['eligible']):<13} "
                     f"{percent(row['correct_covered'], row['eligible']):<16} {row['expected']:>8} "
                     f"{row['unrecognised_facts']:>18}  {unscored_cell(row)}")
    t = report['totals']
    lines.append(f"{'All lanes':<21} {t['proposals']:>9}  {percent(t['agreed'], t['labelled']):<14} "
                 f"{errors_cell(t):<38} {'':<13} {'':<16} {'':>8} {t['unrecognised_facts']:>18}  "
                 f"{unscored_cell(t)}")
    return '\n'.join(line.rstrip() for line in lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Score stored proposals against world truth labels (DATA-01).')
    parser.add_argument('--labels', type=Path, required=True)
    parser.add_argument('--proposals', type=Path, required=True)
    parser.add_argument('--json', action='store_true', help='print the figures as JSON')
    args = parser.parse_args(argv)
    report = score(load_world_truth(args.labels), load_proposals(args.proposals))
    print(json.dumps(report, indent=2) if args.json else render(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
