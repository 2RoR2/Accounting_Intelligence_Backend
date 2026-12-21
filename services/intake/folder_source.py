"""MAIL-02: a folder of ``.eml`` files as the intake's source (the folder reader, scripts/mail/ingest_folder.py).

A real receiving mail service reports, for each message, whether SPF, DKIM and DMARC passed, and when it received
the message. A file has no receiving service, so both come from the label beside it:

- ``<name>.eml.json`` next to the file: ``{"sender_checks": "pass" | "fail" | "none", "received_at": ISO time}``;
- or DATA-06's ``world_mail_truth.json`` at the folder's root, whose ``messages[].file`` names the file.

Only those two facts are read from a label; a label's expected outcomes are never read. A file with no label has
sender checks ``none`` (so it is held) and is received now. The message's own Authentication-Results header is never
trusted: a sender can write any header.

This module reads files and nothing else: no mailbox, no IMAP, no SMTP, no network. Files are read one at a time
in the order they were received, only regular ``.eml`` files inside the folder (no links out of it), and a file
over four times the message size cap is not read at all.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from services.intake.checks import Limits
from services.intake.message import SENDER_CHECKS, ParsedMessage, parse

TRUTH_FILE = "world_mail_truth.json"
SIDECAR = ".json"
READ_CEILING = 4   # times the message cap: a bigger file is not opened


class FolderError(ValueError):
    """The folder cannot be read as asked."""


@dataclass(frozen=True)
class Item:
    path: Path
    file: str               # the path inside the folder, with forward slashes
    sender_checks: str      # from the label: pass | fail | none
    received_at: datetime
    size: int
    labelled: bool


def _when(value, fallback: datetime) -> datetime:
    try:
        when = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return fallback
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _checks(value) -> str:
    return value if value in SENDER_CHECKS else "none"


def labels(folder: Path) -> dict[str, dict]:
    """file -> {sender_checks, received_at} from DATA-06's truth file, if there is one."""
    truth = folder / TRUTH_FILE
    if not truth.is_file():
        return {}
    try:
        data = json.loads(truth.read_text(encoding="utf-8"))
        return {str(m["file"]): {"sender_checks": m.get("sender_checks"), "received_at": m.get("received_at")}
                for m in data.get("messages", []) if isinstance(m, dict) and "file" in m}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise FolderError(f"{TRUTH_FILE} could not be read.") from exc


def items(folder: Path, *, now: datetime | None = None) -> list[Item]:
    """The folder's ``.eml`` files with their labels, in the order they were received."""
    folder = Path(folder)
    if not folder.is_dir():
        raise FolderError("The folder does not exist.")
    root = folder.resolve()
    now = now or datetime.now(UTC)
    truth = labels(folder)
    found = []
    for path in sorted(folder.rglob("*.eml")):
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        file = path.relative_to(folder).as_posix()
        label = truth.get(file)
        sidecar = path.with_name(path.name + SIDECAR)
        if sidecar.is_file() and not sidecar.is_symlink():
            try:
                label = json.loads(sidecar.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                label = None
        label = label if isinstance(label, dict) else None
        found.append(Item(path=path, file=file, sender_checks=_checks((label or {}).get("sender_checks")),
                          received_at=_when((label or {}).get("received_at"), now), size=path.stat().st_size,
                          labelled=label is not None))
    return sorted(found, key=lambda item: (item.received_at, item.file))


def read(item: Item, limits: Limits) -> ParsedMessage | None:
    """One file, parsed. None when the file is too big to open (over four times the message cap)."""
    if item.size > READ_CEILING * limits.message_bytes:
        return None
    raw = item.path.read_bytes()
    return parse(raw, sender_checks=item.sender_checks, received_at=item.received_at,
                 keep_content=len(raw) <= limits.message_bytes)


def messages(folder: Path, limits: Limits) -> Iterator[tuple[Item, ParsedMessage | None]]:
    for item in items(folder):
        yield item, read(item, limits)


# ------------------------------------------------------------------------------------------------ the synthetic world

def world_companies(folder: Path, mode: str) -> dict[str, object]:
    """For DATA-06's labelled set only: each company's facts as the synthetic world defines them (its users who may
    upload and its suppliers' addresses, from DATA-02 and DATA-05), keyed by intake code. Read from the world's own
    definition, never from the labels' expected outcomes. Used by the folder reader's ``--facts world`` dry run."""
    from ai.synthetic.world.people import address_for
    from services.admin import world_seed
    from services.intake.checks import Company

    truth = folder / TRUTH_FILE
    if not truth.is_file():
        raise FolderError(f"--facts world needs DATA-06's {TRUTH_FILE} in the folder.")
    data = json.loads(truth.read_text(encoding="utf-8"))
    if data.get("roster"):
        raise FolderError("This set was made with a roster; --facts world reads the reserved test addresses only.")
    _world, _book, chosen = world_seed.build(data["size"], seed=data["seed"])
    codes = {i["company"]: i["intake_code"] for i in data.get("intake", [])}
    return {codes[books.code]: Company(
        intake_code=codes[books.code], mode=mode,
        uploaders=frozenset(address_for(login.slot, None, owner=login.person).lower() for login in books.logins
                            if login.role in ("local_admin", "accountant")),
        suppliers=frozenset(address_for(contact.slot, None).lower() for contact in books.contacts
                            if contact.role == "supplier"))
        for books in chosen if books.code in codes}
