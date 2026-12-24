"""MAIL-02: the checks of plan 5.15, as one pure function (``check``) over a parsed message, the company's facts and
its intake mode. No database, no file system, no network, no clock: the caller reads the facts first
(services/intake/filing.py, or the folder reader's dry run) and the same input always gives the same decision.

The checks, in order (5.15's table; the order is the one DATA-06's labels follow, ai/synthetic/world/mail.py):

1. The address belongs to a company: the plus-tag of the intake address is that company's current intake code.
   Otherwise the message is ``not_processed``: counted for the platform admin, no content kept.
2. The sender is genuine: SPF, DKIM and DMARC pass, as the receiving service reports. Otherwise ``held``
   (``sender_not_genuine``).
3. The sender is allowed by the mode. ``staff_only``: the From address is an active user of the company whose role
   may upload (local admin or accountant). ``staff_and_known_suppliers``: that, or the From address equals a
   supplier email on file. Otherwise ``held`` (``sender_not_allowed``). The display name is never read.
4. Not a repeat: a message id the company has already had is a ``duplicate`` (``same_message``); nothing is filed.
5. Each attachment is a document, one at a time; a refused attachment does not stop the others:
   a message over the size cap is not read, so each attachment is ``refused`` (``too_large``); a small inline image
   with a Content-ID is a layout image and is ``skipped``; anything that is not a PDF, PNG, JPG or TIFF by both its
   name and its first bytes is ``refused`` (``not_a_document``); a file over the upload limit is ``refused``
   (``too_large``); a file the company already has is a ``duplicate`` (``same_file``).
6. Caps: more than 10 attachments in a message (a layout image is not an attachment), or more than 20 documents in a
   day by email for the company: the whole message is ``held`` (``attachment_cap``, ``daily_cap``).

Everything else is ``filed``. Filing then runs the full upload file checks again (security/upload_guard.py, the
malware scan when it is on); an attachment those refuse is recorded as ``refused`` (``not_a_document``).
"""
from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from services.intake.message import Attachment, ParsedMessage, extension

MODES = ("staff_only", "staff_and_known_suppliers")
DEFAULT_MODE = "staff_only"
UPLOAD_ROLES = frozenset({"local_admin", "accountant"})
# The upload guard's signatures (security/upload_guard.py), for the four kinds of document 5.15 accepts.
SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "tif": (b"II*\x00", b"MM\x00*"),
    "tiff": (b"II*\x00", b"MM\x00*"),
}
FILE_CHECKS = ("document", "layout_image", "not_a_document", "too_large")
TAG = re.compile(r"[a-z0-9]{8,32}")


@dataclass(frozen=True)
class Limits:
    file_bytes: int = 20 * 1024 * 1024        # the upload limit (services/routes/documents/routes.py)
    message_bytes: int = 10 * 1024 * 1024     # a bigger message is not read
    daily_documents: int = 20                 # documents filed by email a day, per company
    attachments_per_message: int = 10
    layout_image_bytes: int = 64 * 1024       # an inline image this small is part of the layout, not a document


def limits_from_env(environ: Mapping[str, str] | None = None) -> Limits:
    """The caps from settings: ``MAIL_INTAKE_MESSAGE_BYTES``, ``MAIL_INTAKE_DAILY_DOCUMENTS`` and
    ``MAIL_INTAKE_ATTACHMENTS_PER_MESSAGE``. A value that is not a positive whole number keeps the default."""
    env = os.environ if environ is None else environ
    base = Limits()

    def number(name: str, fallback: int) -> int:
        text = str(env.get(name, "")).strip()
        return int(text) if text.isdigit() and int(text) > 0 else fallback

    return replace(base, message_bytes=number("MAIL_INTAKE_MESSAGE_BYTES", base.message_bytes),
                   daily_documents=number("MAIL_INTAKE_DAILY_DOCUMENTS", base.daily_documents),
                   attachments_per_message=number("MAIL_INTAKE_ATTACHMENTS_PER_MESSAGE",
                                                  base.attachments_per_message))


@dataclass(frozen=True)
class Company:
    """What the checks need to know about the company the plus-tag names. ``seen_message_ids`` and ``filed_hashes``
    need only hold the ids and hashes that could match this message."""
    intake_code: str
    mode: str = DEFAULT_MODE
    uploaders: frozenset[str] = frozenset()    # lower-case emails of active local admins and accountants
    suppliers: frozenset[str] = frozenset()    # lower-case supplier emails on file
    seen_message_ids: frozenset[str] = frozenset()
    filed_hashes: frozenset[str] = frozenset()  # the company's documents, from any channel
    filed_today: int = 0                        # documents filed by email on the message's day


@dataclass(frozen=True)
class AttachmentDecision:
    position: int
    filename: str
    outcome: str            # filed | held | refused | duplicate | skipped
    reason: str | None
    file_check: str         # what the attachment checks alone found: document | layout_image | not_a_document | too_large


@dataclass(frozen=True)
class Decision:
    outcome: str            # filed | held | refused | duplicate | not_processed
    reason: str | None
    mode: str | None
    sender_kind: str | None  # staff | supplier | other
    attachments: tuple[AttachmentDecision, ...] = field(default=())

    @property
    def to_file(self) -> tuple[int, ...]:
        return tuple(a.position for a in self.attachments if a.outcome == "filed")


# ------------------------------------------------------------------------------------------------ pieces

def plus_tag(recipients: Iterable[str], intake_address: str) -> str | None:
    """The company tag in ``local+TAG@domain`` for the intake address ``local@domain``. None when no recipient has
    one, or when two recipients carry different tags (a message is filed for one company or none)."""
    local, _, domain = intake_address.strip().lower().partition("@")
    tags = set()
    for address in recipients:
        name, _, at = address.strip().lower().rpartition("@")
        base, plus, tag = name.partition("+")
        if at == domain and base == local and plus and TAG.fullmatch(tag):
            tags.add(tag)
    return tags.pop() if len(tags) == 1 else None


def sender_kind(address: str | None, company: Company) -> str:
    if address and address in company.uploaders:
        return "staff"
    if address and address in company.suppliers:
        return "supplier"
    return "other"


def allowed(kind: str, mode: str) -> bool:
    return kind == "staff" or (kind == "supplier" and mode == "staff_and_known_suppliers")


def widens(before: str, after: str) -> bool:
    """Whether ``after`` accepts a kind of sender that ``before`` does not."""
    return any(allowed(kind, after) and not allowed(kind, before) for kind in ("staff", "supplier", "other"))


def is_layout_image(attachment: Attachment, limits: Limits) -> bool:
    return (attachment.inline and attachment.content_id is not None
            and attachment.content_type.lower().startswith("image/")
            and attachment.size <= limits.layout_image_bytes)


def file_check(attachment: Attachment, limits: Limits, *, too_big: bool) -> str:
    """What one attachment is, by the attachment checks alone (row 5 without the repeat)."""
    if too_big:
        return "too_large"
    if is_layout_image(attachment, limits):
        return "layout_image"
    signatures = SIGNATURES.get(extension(attachment.filename))
    if not signatures or not attachment.data or not attachment.data.startswith(signatures):
        return "not_a_document"
    if attachment.size > limits.file_bytes:
        return "too_large"
    return "document"


def message_outcome(attachments: tuple[AttachmentDecision, ...]) -> tuple[str, str | None]:
    """The message's outcome from its attachments' (DATA-06's ``message_outcome``)."""
    def first(name: str) -> str:
        return min(a.reason or "" for a in attachments if a.outcome == name)

    names = {a.outcome for a in attachments}
    if "held" in names:
        return "held", first("held")
    if "filed" in names:
        return "filed", None
    if "duplicate" in names:
        return "duplicate", first("duplicate")
    return "refused", first("refused") if "refused" in names else "not_a_document"


# ------------------------------------------------------------------------------------------------ the checks

def check(message: ParsedMessage, company: Company | None, limits: Limits, *, intake_address: str) -> Decision:
    """5.15's checks for one message. ``company`` is the company the plus-tag names, or None when none does."""
    tag = plus_tag(message.recipients, intake_address)
    if company is None or tag is None or tag != company.intake_code:
        return Decision("not_processed", "unknown_address", None, None)
    mode = company.mode if company.mode in MODES else DEFAULT_MODE   # an unknown mode is the narrow one
    kind = sender_kind(message.from_address, company)
    parts = message.attachments

    def every(outcome: str, reason: str, checks: list[str] | None = None) -> Decision:
        found = checks or [file_check(a, limits, too_big=message.size_bytes > limits.message_bytes) for a in parts]
        decisions = tuple(AttachmentDecision(a.position, a.filename, outcome, reason, c) for a, c in zip(parts, found))
        return Decision(*message_outcome(decisions), mode, kind, decisions) if decisions else \
            Decision(outcome, reason, mode, kind, ())

    if message.sender_checks != "pass":
        return every("held", "sender_not_genuine")
    if not allowed(kind, mode):
        return every("held", "sender_not_allowed")
    if message.message_id in company.seen_message_ids:
        return every("duplicate", "same_message")

    too_big = message.size_bytes > limits.message_bytes
    checks = [file_check(a, limits, too_big=too_big) for a in parts]
    results: list[tuple[str, str | None]] = []
    hashes: set[str] = set()
    for attachment, found in zip(parts, checks):
        if found == "layout_image":
            results.append(("skipped", "layout_image"))
        elif found != "document":
            results.append(("refused", found))
        elif attachment.sha256 in company.filed_hashes or attachment.sha256 in hashes:
            results.append(("duplicate", "same_file"))
        else:
            hashes.add(attachment.sha256)
            results.append(("filed", None))
    if sum(1 for found in checks if found != "layout_image") > limits.attachments_per_message:
        return every("held", "attachment_cap", checks)
    if company.filed_today + sum(1 for outcome, _ in results if outcome == "filed") > limits.daily_documents:
        return every("held", "daily_cap", checks)
    decisions = tuple(AttachmentDecision(a.position, a.filename, outcome, reason, found)
                      for a, (outcome, reason), found in zip(parts, results, checks))
    if not decisions:
        return Decision("refused", "not_a_document", mode, kind, ())
    return Decision(*message_outcome(decisions), mode, kind, decisions)


SENDER_HOLDS = frozenset({"sender_not_genuine", "sender_not_allowed"})


def was_read(decision: Decision) -> bool:
    """Whether the message got past the sender checks, so its id now counts as seen (5.15 checks the repeat after
    the sender: a copy held for its sender was not read, and the next copy is checked again)."""
    return decision.outcome != "not_processed" and not (decision.outcome == "held" and decision.reason in SENDER_HOLDS)


def remember(company: Company, message: ParsedMessage, decision: Decision) -> Company:
    """The company's facts after this message, for a run that reads several messages without writing (a dry run):
    the message id is seen once the message was read, and what was filed is the company's. The day's count is the
    caller's, since it depends on the day of the next message."""
    if not was_read(decision):
        return company
    filed = {a.sha256 for a in message.attachments if a.position in decision.to_file}
    return replace(company, seen_message_ids=company.seen_message_ids | {message.message_id},
                   filed_hashes=company.filed_hashes | filed)
