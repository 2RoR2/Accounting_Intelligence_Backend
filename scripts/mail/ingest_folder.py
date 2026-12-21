"""MAIL-02: the folder reader. Reads a folder of ``.eml`` files through the intake checks of plan 5.15.

    python scripts/mail/ingest_folder.py FOLDER                    # dry run: facts from the local database
    python scripts/mail/ingest_folder.py FOLDER --facts world      # dry run on DATA-06's set, scored on its labels
    python scripts/mail/ingest_folder.py FOLDER --apply            # file into the local database

A dry run (the default) writes nothing: it reads the company facts, runs the checks and prints what intake would do.
``--facts world`` takes the facts from the synthetic world DATA-06's set was made from (no database), runs both modes
(or ``--mode``), and scores the outcomes against the labels: right and wrong counts. ``--results DIR`` writes the
outcomes as ``world_mail_results`` files (ai/evaluation/world_mail_score.py).

``--apply`` records each message and files the trusted attachments as uploads, one message per transaction, then
starts their processing. It needs a local database (APP_ENV=development, DATABASE_URL on this machine, S3_BUCKET
empty), like the demo seeds.

The sender-check result (SPF, DKIM, DMARC) and the receive time come from the label beside each file
(services/intake/folder_source.py); a file with no label is held. Refused: a production host (APP_ENV production or
Render), and any run while ``AGENTS`` or ``MAIL_INTAKE`` is off, which reads nothing. This script sends nothing,
connects to no mailbox and follows no link: there is no IMAP or SMTP client anywhere in it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database.connection import is_production_env
from services.intake import checks, enabled
from services.intake import folder_source as source

REFUSED, OFF = 2, 3


class Memory:
    """What a dry run has decided so far, per company: the ids read, the files filed and each day's count."""

    def __init__(self):
        self.seen: dict[str, set[str]] = defaultdict(set)
        self.hashes: dict[str, set[str]] = defaultdict(set)
        self.days: Counter = Counter()

    def facts(self, company: checks.Company, day) -> checks.Company:
        code = company.intake_code
        return replace(company, seen_message_ids=company.seen_message_ids | self.seen[code],
                       filed_hashes=company.filed_hashes | self.hashes[code],
                       filed_today=company.filed_today + self.days[(code, day)])

    def add(self, company: checks.Company, message, decision: checks.Decision, day) -> None:
        after = checks.remember(company, message, decision)
        self.seen[company.intake_code] |= set(after.seen_message_ids)
        self.hashes[company.intake_code] |= set(after.filed_hashes)
        self.days[(company.intake_code, day)] += len(decision.to_file)


def _day(message):
    from services.intake.filing import COMPANY_TIME

    return message.received_at.astimezone(COMPANY_TIME).date()


def dry_run(items, limits: checks.Limits, address: str, company_for) -> list[tuple]:
    """(item, decision or None) for each file, deciding in order and remembering each decision."""
    memory = Memory()
    out: list[tuple] = []
    for item in items:
        message = source.read(item, limits)
        if message is None:
            out.append((item, None))
            continue
        company = company_for(checks.plus_tag(message.recipients, address), message)
        if company is not None:
            company = memory.facts(company, _day(message))
        decision = checks.check(message, company, limits, intake_address=address)
        if company is not None:
            memory.add(company, message, decision, _day(message))
        out.append((item, decision))
    return out


def results_file(world_id: str, mode: str, decided) -> dict:
    return {"schema_version": "1.0.0", "artifact_type": "world_mail_results", "world_id": world_id, "mode": mode,
            "results": [{"file": item.file, "attachments": [
                {"filename": a.filename, "outcome": a.outcome, "reason": a.reason}
                for a in (decision.attachments if decision else ())]} for item, decision in decided]}


def _print(decided, out) -> None:
    totals: Counter = Counter()
    for item, decision in decided:
        if decision is None:
            out.write(f"  {item.file}: not read (over {source.READ_CEILING} times the message size cap)\n")
            totals["not read"] += 1
            continue
        totals[decision.outcome] += 1
        reason = f" ({decision.reason})" if decision.reason else ""
        out.write(f"  {item.file}: {decision.outcome}{reason}, {len(decision.attachments)} attachment(s), "
                  f"{len(decision.to_file)} to file\n")
    out.write("  " + ", ".join(f"{name} {count}" for name, count in sorted(totals.items())) + "\n")


def _score(folder: Path, mode: str, decided, out) -> int:
    """Print right and wrong counts against the labels; return the number of wrong attachments."""
    from ai.evaluation.world_mail_score import IntakeResults, load_mail_truth, score

    truth = load_mail_truth(folder / source.TRUTH_FILE)
    report = score(truth, IntakeResults.model_validate(results_file(truth.world_id, mode, decided)))
    wrong = 0
    for part in ("attachments", "messages"):
        right = sum(row["right"] for row in report[part].values())
        bad = sum(row["expected"] - row["right"] for row in report[part].values())
        wrong += bad if part == "attachments" else 0
        out.write(f"  {part}: {right} right, {bad} wrong\n")
    return wrong


def main(argv=None, out=sys.stdout, environ=None) -> int:
    environ = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(description="Read a folder of .eml files through the email intake checks.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--apply", action="store_true", help="file into the local database (default: dry run)")
    parser.add_argument("--facts", choices=("database", "world"), default="database")
    parser.add_argument("--mode", choices=checks.MODES, help="with --facts world: one mode (default: both)")
    parser.add_argument("--results", type=Path, help="with --facts world: write the results files here")
    args = parser.parse_args(argv)

    if is_production_env(environ):
        out.write("Refused: the folder reader does not run on a production host. Nothing was read.\n")
        return REFUSED
    if not enabled(environ):
        out.write("Email intake is off (AGENTS and MAIL_INTAKE must both be on). Nothing was read.\n")
        return OFF
    if args.apply and args.facts == "world":
        out.write("Refused: --apply files into the database; --facts world is a dry run only.\n")
        return REFUSED
    from services.intake.filing import DEFAULT_ADDRESS, intake_address

    limits = checks.limits_from_env(environ)
    # DATA-06's set is addressed to the reserved test mailbox, whatever this machine's setting is.
    address = intake_address(environ) if args.facts == "database" else DEFAULT_ADDRESS
    try:
        items = source.items(args.folder)
    except source.FolderError as exc:
        out.write(f"Refused: {exc}\n")
        return REFUSED

    if args.facts == "world":
        wrong = 0
        for mode in [args.mode] if args.mode else list(checks.MODES):
            companies = source.world_companies(args.folder, mode)
            decided = dry_run(items, limits, address, lambda tag, _message, found=companies: found.get(tag))
            out.write(f"Dry run, mode {mode}, {len(items)} file(s):\n")
            _print(decided, out)
            wrong += _score(args.folder, mode, decided, out)
            if args.results:
                truth = json.loads((args.folder / source.TRUTH_FILE).read_text(encoding="utf-8"))
                args.results.mkdir(parents=True, exist_ok=True)
                (args.results / f"world_mail_results_{mode}.json").write_text(
                    json.dumps(results_file(truth["world_id"], mode, decided), indent=2) + "\n", encoding="utf-8")
        return 1 if wrong else 0

    from services.admin.company_seed import SeedError, require_target

    try:
        connect = require_target(False, environ, need_local_storage=args.apply)
    except SeedError as exc:
        out.write(f"Refused: {exc}\n")
        return REFUSED
    from services.intake import filing

    if not args.apply:
        with connect() as db:
            db.execute("SET TRANSACTION READ ONLY")

            def company_for(tag, message):
                row = filing.find_company(db, tag)
                return filing.company_facts(db, row, message) if row else None

            decided = dry_run(items, limits, address, company_for)
            db.rollback()
        out.write(f"Dry run (nothing written), {len(items)} file(s):\n")
        _print(decided, out)
        return 0

    from services.queue import attempts

    filed = 0
    out.write(f"Filing {len(items)} file(s):\n")
    decided = []
    for item in items:
        message = source.read(item, limits)
        if message is None:
            decided.append((item, None))
            continue
        with connect() as db:
            received = filing.receive(db, message, source="folder", limits=limits, address=address)
        for job in received.jobs:   # after the commit, as the upload route does
            try:
                attempts.dispatch_scheduled(job)
            except attempts.AttemptRejected:
                pass                # the job stays scheduled; the queue supervisor starts it
        filed += len(received.documents)
        decided.append((item, received.decision))
    _print(decided, out)
    out.write(f"  documents filed: {filed}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
