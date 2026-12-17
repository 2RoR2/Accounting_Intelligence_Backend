"""Score stored agent proposals against world truth labels (DATA-01), per lane.

Replay evidence from synthetic data (plan 5.14). Three figures per lane, each printed with its counts
(plan 7.2):

  agreement                   proposals whose route and content equal the label, over labelled proposals
  would-be-automatic errors   proposals that passed the lane (the policy would have let them through)
                              but do not equal the label
  coverage                    items with a passing proposal in the lane, over every labelled item the lane
                              acts on (bank lines, supplier bills, receipts or sales invoices)

A proposal's route equals the label when both pass the lane, or both fail it with the same named 5.5 facts.
Names a proposal gives for conditions 5.5 does not name are ignored. A lane the label does not list counts as
"should not pass, no named fact fails". Content compares only what the lane decides (``COMPARED``) plus the
flags. A proposal whose item has no label is counted as unlabelled and scored nowhere else.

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
    FACTS,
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
    'receipt.small': ('account',),
    'reminder.friendly': ('customer',),
    'request.document': (),
}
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


def route_agrees(proposal: Proposal, route: Route | None) -> bool:
    if route is None:
        route = Route(lane=proposal.lane, passes=False, failing_facts=[])
    if proposal.passed != route.passes:
        return False
    return route.passes or {f for f in proposal.failed_facts if f in FACTS} == set(route.failing_facts)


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
        mine = [p for p in stored.proposals if p.lane == lane]
        scored = [(p, labels[p.subject_id]) for p in mine if p.subject_id in labels]
        agreed = [p for p, label in scored if agrees(p, label)]
        automatic = [p for p, _ in scored if p.passed]
        errors = [p for p in automatic if p not in agreed]
        eligible = {i for i, label in labels.items() if label.item_kind == LANE_ITEMS[lane]}
        covered = {p.subject_id for p in automatic if p.subject_id in eligible}
        expected = {i for i in eligible if any(r.lane == lane and r.passes for r in labels[i].routes)}
        lanes[lane] = {
            'proposals': len(mine), 'unlabelled': len(mine) - len(scored), 'labelled': len(scored),
            'agreed': len(agreed), 'agreement': ratio(len(agreed), len(scored)),
            'automatic': len(automatic), 'automatic_errors': len(errors),
            'automatic_error_ids': sorted(p.proposal_id for p in errors),
            'eligible': len(eligible), 'covered': len(covered), 'coverage': ratio(len(covered), len(eligible)),
            'expected': len(expected),
        }
    totals: dict[str, Any] = {key: sum(row[key] for row in lanes.values())
              for key in ('proposals', 'unlabelled', 'labelled', 'agreed', 'automatic', 'automatic_errors')}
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


def render(report: dict) -> str:
    missing = report['labels_without_proposal']
    lines = [report['heading'],
             f"World {report['world_id']} ({report['world_revision']}): {report['labels']} labels, "
             f"{report['proposals']} proposals, {len(missing)} labels with no proposal"
             + (f" ({', '.join(missing)})" if missing else ''),
             '',
             (f"{'Lane':<22} {'Proposals':>9}  {'Agreement':<17} {'Would-be-automatic errors':<26} "
              f"{'Coverage':<15} {'Labels expect':>13}")]
    for lane, row in report['lanes'].items():
        unlabelled = f" +{row['unlabelled']} unlabelled" if row['unlabelled'] else ''
        lines.append(f"{lane:<22} {row['proposals']:>9}  {percent(row['agreed'], row['labelled']):<17} "
                     f"{str(row['automatic_errors']) + ' of ' + str(row['automatic']) + ' automatic':<26} "
                     f"{percent(row['covered'], row['eligible']):<15} {row['expected']:>13}{unlabelled}")
    t = report['totals']
    lines.append(f"{'All lanes':<22} {t['proposals']:>9}  {percent(t['agreed'], t['labelled']):<17} "
                 f"{str(t['automatic_errors']) + ' of ' + str(t['automatic']) + ' automatic':<26}")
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
