"""Emailed documents of the synthetic world (DATA-06): the label format, and the scorer for email intake.

``ai/synthetic/world/mail.py`` writes one ``.eml`` file for each emailed document and a truth file in the format
below (``world_mail_truth``). Each message is labelled with the company, the supplier whose document it carries,
the sender, the result of the receiving service's sender checks, and the expected outcome under each intake mode
of plan 5.15, for the message and for each attachment:

  filed       the attachment is filed in the company's inbox
  held        nothing is filed; a person releases or rejects the message (with its reason)
  refused     that attachment is not a document a company may receive (with its reason)
  duplicate   the message or the file was received before; nothing is filed twice (with its reason)
  skipped     a small image that is part of the message's layout (5.15: "skipped"); never scored as a document

The scorer compares an intake run's results (``world_mail_results``, exported by MAIL-02's folder reader) with
the labels, per intake mode, and prints right and wrong counts for each expected outcome. An attachment is right
when both its outcome and its reason equal the label.

Replay evidence from synthetic data. No app, DB, queue or provider imports; nothing here reads or sends mail.

usage:
  python -m ai.evaluation.world_mail_score --truth TRUTH.json --results RESULTS.json [...] [--json]
  python -m ai.evaluation.world_mail_score --write-schema    rewrite ai/schemas/world_mail_truth.schema.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from ai.evaluation.dataset_contract import StrictModel, unique
from ai.evaluation.world_truth import Slot, read_json

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / 'ai' / 'schemas' / 'world_mail_truth.schema.json'
HEADING = "Replay evidence from synthetic data. Not from SAIC's accountants."

# Plan 5.15: the company's intake mode. "Staff only" is the default.
Mode = Literal['staff_only', 'staff_and_known_suppliers']
OutcomeName = Literal['filed', 'held', 'refused', 'duplicate', 'skipped']
MODES: tuple[Mode, ...] = ('staff_only', 'staff_and_known_suppliers')
OUTCOMES: tuple[OutcomeName, ...] = ('filed', 'held', 'refused', 'duplicate', 'skipped')
# The reason each outcome may give (5.15, "Email is the least trusted way in"). A filed attachment has none.
REASONS: dict[str, tuple[str, ...]] = {
    'filed': (),
    'held': ('sender_not_genuine', 'sender_not_allowed', 'daily_cap', 'attachment_cap'),
    'refused': ('not_a_document', 'too_large'),
    'duplicate': ('same_message', 'same_file'),
    'skipped': ('layout_image',),
}
# Plan 5.15, "Cases with known answers", in its order.
CASES = (
    'forwarded_by_accountant',        # a bill forwarded by the company's own accountant
    'forwarded_by_no_upload_role',    # a bill forwarded by a user whose role may not upload
    'supplier_direct',                # a known supplier writing directly
    'supplier_new_address',           # a known supplier writing from a new address
    'automatic_rule',                 # a bill passed on by an automatic rule, the supplier still the sender
    'display_name_spoof',             # a display name that says one supplier above another supplier's address
    'stranger',                       # a stranger
    'sender_check_failed',            # a message that fails the sender checks
    'two_bills',                      # two bills in one message
    'logo_image',                     # a logo image beside the bill
    'archive_or_program',             # a .zip or .exe
    'same_message_twice',             # the same message twice
    'instruction_in_body',            # an instruction to the AI in the body
    'over_size_limit',                # a file over the size limit
)
SENDER_KINDS = ('staff_uploader', 'staff_no_upload', 'supplier', 'supplier_new_address', 'stranger')
PARTS = ('document', 'layout_image', 'archive', 'program')

CaseName = Literal[CASES]  # type: ignore[valid-type]
Reason = Annotated[str, Field(pattern=r'^[a-z][a-z_]*$', max_length=40)]
FileName = Annotated[str, Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$')]
RelativePath = Annotated[str, Field(pattern=r'^[a-z0-9][a-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]{0,160}\.eml$')]
Sha256 = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]
# A mailbox address. With no roster it is on the reserved test domain; with a roster the truth file is written
# only to a git-ignored folder (mail.py refuses anything else).
Address = Annotated[str, Field(pattern=r'^[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$', max_length=254)]


class Outcome(StrictModel):
    outcome: OutcomeName
    reason: Reason | None

    @model_validator(mode='after')
    def reason_fits(self):
        allowed = REASONS[self.outcome]
        if (self.reason is None) != (not allowed) or (self.reason is not None and self.reason not in allowed):
            raise ValueError(f'{self.outcome} takes ' + (f'one of {", ".join(allowed)}' if allowed else 'no reason'))
        return self


class Attachment(StrictModel):
    filename: FileName
    content_type: Annotated[str, Field(pattern=r'^[a-z]+/[a-z0-9.+-]+$')]
    part: Literal[PARTS]  # type: ignore[valid-type]
    document: Slot | None  # the world document the part carries (inside the archive for an archive)
    sha256: Sha256
    size_bytes: Annotated[int, Field(ge=1)]
    expected: dict[Mode, Outcome]

    @model_validator(mode='after')
    def every_mode(self):
        if set(self.expected) != set(MODES):
            raise ValueError(f'{self.filename}: an expected outcome for each mode')
        if self.part == 'document' and self.document is None:
            raise ValueError(f'{self.filename}: a document part names its world document')
        return self


class Sender(StrictModel):
    kind: Literal[SENDER_KINDS]  # type: ignore[valid-type]
    slot: Slot
    address: Address
    display_name: Annotated[str, Field(min_length=1, max_length=200)]
    role: Literal['local_admin', 'accountant', 'viewer'] | None  # a company login's role; None for others


class MailLabel(StrictModel):
    file: RelativePath
    message_id: Annotated[str, Field(pattern=r'^<[A-Za-z0-9._-]+@[A-Za-z0-9.-]+>$')]
    company: Slot
    supplier: Slot  # the supplier or merchant whose document the message carries
    sender: Sender
    sender_checks: Literal['pass', 'fail']  # what the receiving mail service reports (SPF, DKIM, DMARC)
    received_at: str
    cases: list[CaseName]
    attachments: Annotated[list[Attachment], Field(min_length=1)]
    expected: dict[Mode, Outcome]
    note: Annotated[str, Field(min_length=1, max_length=600)]

    @field_validator('received_at')
    @classmethod
    def fixed_time(cls, value: str) -> str:
        if datetime.fromisoformat(value).utcoffset() is None:
            raise ValueError('received_at needs a time zone')
        return value

    @model_validator(mode='after')
    def consistent(self):
        unique(self.cases, 'case')
        unique([a.filename for a in self.attachments], 'attachment file name')
        if set(self.expected) != set(MODES):
            raise ValueError(f'{self.file}: an expected outcome for each mode')
        for mode in MODES:
            if self.expected[mode] != message_outcome([a.expected[mode] for a in self.attachments]):
                raise ValueError(f'{self.file}: the {mode} outcome does not follow from its attachments')
        return self


class Limits(StrictModel):
    """Plan 5.15's caps, all settings. The file limit is the upload route's (20 MB); the message cap is the mail
    reader's (10 MB). A file or message over either is refused as ``too_large``."""
    file_bytes: Annotated[int, Field(ge=1)]
    message_bytes: Annotated[int, Field(ge=1)]
    daily_documents: Annotated[int, Field(ge=1)]
    attachments_per_message: Annotated[int, Field(ge=1)]


class IntakeAddress(StrictModel):
    company: Slot
    intake_code: Annotated[str, Field(pattern=r'^[a-z0-9]{8,32}$')]
    address: Address


class MailTruth(StrictModel):
    schema_version: Literal['1.0.0']
    artifact_type: Literal['world_mail_truth']
    world_id: Slot
    size: Literal['demo', 'uat', 'full']
    seed: int
    notice: Annotated[str, Field(min_length=1)]
    roster: bool  # True when the senders' addresses came from a roster (then the files stay out of git)
    limits: Limits
    intake: list[IntakeAddress]
    messages: list[MailLabel]

    @model_validator(mode='after')
    def known_companies(self):
        unique([m.file for m in self.messages], 'message file')
        unique([i.company for i in self.intake], 'intake company')
        companies = {i.company for i in self.intake}
        if any(m.company not in companies for m in self.messages):
            raise ValueError('A message for a company with no intake address')
        return self


def message_outcome(parts: list[Outcome]) -> Outcome:
    """The message's outcome from its attachments': held or duplicate when the whole message is; otherwise
    filed when one attachment is filed, a duplicate when one is a duplicate, and refused when none is a document
    that could be filed."""
    def first(name: str) -> str:
        return min(part.reason or '' for part in parts if part.outcome == name)

    names = {part.outcome for part in parts}
    if 'held' in names:  # a held message holds every attachment
        return Outcome(outcome='held', reason=first('held'))
    if 'filed' in names:
        return Outcome(outcome='filed', reason=None)
    if 'duplicate' in names:
        return Outcome(outcome='duplicate', reason=first('duplicate'))
    return Outcome(outcome='refused', reason=first('refused') if 'refused' in names else 'not_a_document')


def load_mail_truth(path: Path) -> MailTruth:
    return MailTruth.model_validate(read_json(path))


# ------------------------------------------------------------------------------------------------ results

class ResultAttachment(StrictModel):
    filename: FileName
    outcome: OutcomeName
    reason: Reason | None


class Result(StrictModel):
    file: RelativePath
    attachments: list[ResultAttachment]

    @model_validator(mode='after')
    def unique_names(self):
        unique([a.filename for a in self.attachments], 'result attachment')
        return self


class IntakeResults(StrictModel):
    """What one intake run did with each message file, in one mode."""
    schema_version: Literal['1.0.0']
    artifact_type: Literal['world_mail_results']
    world_id: Slot
    mode: Mode
    results: list[Result]

    @model_validator(mode='after')
    def unique_files(self):
        unique([r.file for r in self.results], 'result file')
        return self


def load_results(path: Path) -> IntakeResults:
    return IntakeResults.model_validate(read_json(path))


def score(truth: MailTruth, results: IntakeResults) -> dict:
    """Right and wrong counts per expected outcome, for the attachments and for the messages, in the results'
    mode. A labelled attachment with no result counts as wrong (``missing``); results for files or attachments the
    truth does not have are counted apart (``unlabelled``)."""
    if results.world_id != truth.world_id:
        raise ValueError(f'The results are for world {results.world_id}, the truth for {truth.world_id}')
    mode = results.mode
    found = {r.file: {a.filename: a for a in r.attachments} for r in results.results}
    rows: dict[str, Counter] = {name: Counter() for name in OUTCOMES}
    messages: dict[str, Counter] = {name: Counter() for name in OUTCOMES}
    confusion: Counter = Counter()
    labelled = set()
    for message in truth.messages:
        got = found.get(message.file, {})
        all_right = True
        for attachment in message.attachments:
            labelled.add((message.file, attachment.filename))
            expected = attachment.expected[mode]
            actual = got.get(attachment.filename)
            row = rows[expected.outcome]
            row['expected'] += 1
            if actual is None:
                row['wrong'] += 1
                row['missing'] += 1
                all_right = False
                confusion[(expected.outcome, 'missing')] += 1
            elif actual.outcome == expected.outcome and actual.reason == expected.reason:
                row['right'] += 1
            else:
                row['wrong'] += 1
                all_right = False
                reported: str = actual.outcome
                if actual.outcome == expected.outcome:
                    row['wrong_reason'] += 1
                    reported += ' (other reason)'
                confusion[(expected.outcome, reported)] += 1
        whole = messages[message.expected[mode].outcome]
        whole['expected'] += 1
        whole['right' if all_right else 'wrong'] += 1
    unlabelled = sum(1 for file, parts in found.items() for name in parts if (file, name) not in labelled)

    def table(counts):
        return {name: {key: counts[name][key] for key in ('expected', 'right', 'wrong', 'wrong_reason', 'missing')}
                for name in OUTCOMES}

    attachments = table(rows)
    return {
        'heading': HEADING, 'world_id': truth.world_id, 'mode': mode,
        'messages_labelled': len(truth.messages), 'messages_with_results': len(set(found) & {m.file for m in
                                                                                         truth.messages}),
        'attachments': attachments,
        'attachment_totals': {key: sum(row[key] for row in attachments.values())
                              for key in ('expected', 'right', 'wrong', 'wrong_reason', 'missing')},
        'messages': {name: {key: messages[name][key] for key in ('expected', 'right', 'wrong')} for name in OUTCOMES},
        'confusion': {f'{a}->{b}': n for (a, b), n in sorted(confusion.items())},
        'unlabelled': unlabelled,
    }


def render(report: dict) -> str:
    lines = [report['heading'],
             (f"World {report['world_id']}, intake mode {report['mode']}: {report['messages_labelled']} labelled "
             f"messages, {report['messages_with_results']} with results, {report['unlabelled']} unlabelled "
             f"attachment results"), '',
             (f"{'Attachments expected':<22} {'Expected':>8} {'Right':>6} {'Wrong':>6}  {'(wrong reason)':>14} "
             f"{'(missing)':>9}")]
    for name, row in report['attachments'].items():
        lines.append(f"{name:<22} {row['expected']:>8} {row['right']:>6} {row['wrong']:>6}  {row['wrong_reason']:>14} "
                     f"{row['missing']:>9}")
    t = report['attachment_totals']
    lines += [(f"{'All attachments':<22} {t['expected']:>8} {t['right']:>6} {t['wrong']:>6}  {t['wrong_reason']:>14} "
              f"{t['missing']:>9}"), '',
              f"{'Messages expected':<22} {'Expected':>8} {'Right':>6} {'Wrong':>6}"]
    for name, row in report['messages'].items():
        lines.append(f"{name:<22} {row['expected']:>8} {row['right']:>6} {row['wrong']:>6}")
    if report['confusion']:
        lines += ['', 'Wrong outcomes (expected->got): '
                  + ', '.join(f'{key} {n}' for key, n in report['confusion'].items())]
    return '\n'.join(line.rstrip() for line in lines)


def mail_truth_json_schema() -> dict:
    schema = MailTruth.model_json_schema()
    schema['$schema'] = 'https://json-schema.org/draft/2020-12/schema'
    schema['$id'] = 'urn:cos40005:agentic:world_mail_truth:1.0.0'
    schema['$comment'] = ('Structural schema, generated by python -m ai.evaluation.world_mail_score --write-schema. '
                          'Validate with ai.evaluation.world_mail_score.load_mail_truth, which also checks that each '
                          "message's outcome follows from its attachments' and that each outcome has an allowed "
                          'reason.')
    return schema


def render_schema() -> str:
    return json.dumps(mail_truth_json_schema(), indent=2) + '\n'


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Score email intake results against world mail labels (DATA-06).')
    parser.add_argument('--truth', type=Path)
    parser.add_argument('--results', type=Path, nargs='*', default=[])
    parser.add_argument('--json', action='store_true', help='print the figures as JSON')
    parser.add_argument('--write-schema', action='store_true', help='rewrite ai/schemas/world_mail_truth.schema.json')
    args = parser.parse_args(argv)
    if args.write_schema:
        SCHEMA_PATH.write_text(render_schema(), encoding='utf-8', newline='\n')
        print('wrote', SCHEMA_PATH.relative_to(ROOT).as_posix())
        if args.truth is None:
            return 0
    if args.truth is None or not args.results:
        parser.error('--truth and at least one --results file are needed')
    try:
        truth = load_mail_truth(args.truth)
        reports = [score(truth, load_results(path)) for path in args.results]
    except (ValueError, OSError) as error:
        print(f'INVALID: {error}', file=sys.stderr)
        return 2
    print(json.dumps(reports, indent=2) if args.json else '\n\n'.join(render(report) for report in reports))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
