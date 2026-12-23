"""MAIL-03: the mailbox reader (plan 5.15, approach A; docs/MAIL_INTAKE.md). The one file of intake that uses a network.

It reads one dedicated Gmail account over TLS, with the certificate checked, and only reads: the folder is opened
read-only (``EXAMINE``) and every fetch is a ``BODY.PEEK``, so no message is changed, marked as read or deleted. The
host is fixed: the password can go nowhere else, and the rules below hold only for the headers this service writes.

Two facts are taken from the headers the mail service itself wrote when it accepted the message:

- ``sender_checks``: whether SPF, DKIM and DMARC passed for the sender's own domain;
- ``recipients``: the address the message was delivered to.

A sender can write any header, also one that names the mail service. What a sender cannot do is write above the line the
service adds when it accepts the message (``Received: ... by mx.google.com``): each server puts its lines on top. So
the topmost such line is the boundary. The result counts only from the ``Authentication-Results`` header directly under
it, and only when the copy the service puts above it (``ARC-Authentication-Results``) says the same. Anything missing,
repeated or malformed is ``none``, and the message is held for a person.

Errors are a ``MailboxError`` with a reason code. The server's own words are dropped: they can hold the address.
"""
from __future__ import annotations

import imaplib
import os
import re
import ssl
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.parser import BytesHeaderParser
from email.policy import compat32

HOST, PORT = "imap.gmail.com", 993
SERVICE = "mx.google.com"      # the name Gmail signs its Received and Authentication-Results headers with
TIMEOUT_SECONDS = 30           # for each network step, so a dead connection ends
HEADER_BYTES = 64 * 1024


class MailboxError(RuntimeError):
    """The mailbox could not be read. ``code`` is what the job's row and the log show; nothing else is kept."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Settings:
    address: str = field(repr=False)
    password: str = field(repr=False)


def settings(environ: Mapping[str, str] | None = None) -> Settings | None:
    """The mailbox from ``MAIL_INTAKE_ADDRESS`` and ``MAIL_INTAKE_PASSWORD``, or None until both are filled in."""
    from services.intake.filing import intake_address

    env = os.environ if environ is None else environ
    # Google shows an app password in groups of four; the spaces are not part of it.
    password = "".join(str(env.get("MAIL_INTAKE_PASSWORD") or "").split())
    if not str(env.get("MAIL_INTAKE_ADDRESS") or "").strip() or not password:
        return None
    try:
        return Settings(intake_address(env), password)
    except ValueError:
        raise MailboxError("MAIL_INTAKE_ADDRESS_INVALID") from None


# ------------------------------------------------------------------------------------------------ the mailbox

@dataclass(frozen=True)
class Envelope:
    uid: int
    size: int
    received_at: datetime      # when the mail service received it, not the sender's Date
    headers: bytes


class Mailbox:
    """One open, read-only connection. ``uid_validity`` changes when the service renumbers its messages."""

    def __init__(self, connection, uid_validity: int):
        self._connection = connection
        self.uid_validity = uid_validity

    def new_uids(self, after: int) -> list[int]:
        found = _ask(self._connection.uid, "SEARCH", None, f"UID {after + 1}:*")
        numbers = {int(word) for line in found if isinstance(line, bytes) for word in line.split() if word.isdigit()}
        return sorted(n for n in numbers if n > after)   # "n:*" always names the last message, however old

    def envelope(self, uid: int) -> Envelope | None:
        """The size, the receive time and the headers, without the message. None when it is no longer there."""
        found = self._fetch(uid, f"(UID RFC822.SIZE INTERNALDATE BODY.PEEK[HEADER]<0.{HEADER_BYTES}>)")
        if found is None:
            return None
        facts, headers = found
        size = re.search(r"RFC822\.SIZE (\d+)", facts, re.IGNORECASE)
        when = re.search(r'INTERNALDATE "([^"]+)"', facts, re.IGNORECASE)
        if not size or not when:
            raise MailboxError("MAIL_INTAKE_READ_FAILED")
        try:
            received = datetime.strptime(when[1].strip(), "%d-%b-%Y %H:%M:%S %z").astimezone(UTC)
        except ValueError:
            raise MailboxError("MAIL_INTAKE_READ_FAILED") from None
        return Envelope(uid, int(size[1]), received, headers)

    def body(self, uid: int, limit: int) -> bytes | None:
        """The whole message, at most one byte over ``limit`` whatever size the service gave before."""
        found = self._fetch(uid, f"(UID BODY.PEEK[]<0.{limit + 1}>)")
        return found[1] if found else None

    def _fetch(self, uid: int, items: str) -> tuple[str, bytes] | None:
        found = _ask(self._connection.uid, "FETCH", str(uid), items)
        for position, part in enumerate(found):
            if not isinstance(part, tuple):
                continue
            tail = found[position + 1] if position + 1 < len(found) else b""
            facts = part[0].decode("ascii", "replace") + " " + (
                tail.decode("ascii", "replace") if isinstance(tail, bytes) else "")
            if re.search(rf"\bUID {uid}\b", facts):
                return facts, part[1]
        return None


def _ask(call: Callable, *args) -> list:
    try:
        status, data = call(*args)
    except Exception:  # noqa: BLE001 -- whatever the connection raised, its text stays here
        raise MailboxError("MAIL_INTAKE_READ_FAILED") from None
    if status != "OK":
        raise MailboxError("MAIL_INTAKE_READ_FAILED")
    return data or []


def _uid_validity(connection) -> int:
    try:
        return int(connection.response("UIDVALIDITY")[1][0])
    except Exception:  # noqa: BLE001
        raise MailboxError("MAIL_INTAKE_READ_FAILED") from None


@contextmanager
def open_mailbox(account: Settings) -> Iterator[Mailbox]:
    """Connect, sign in and open the inbox read-only."""
    try:
        connection = imaplib.IMAP4_SSL(HOST, PORT, ssl_context=ssl.create_default_context(), timeout=TIMEOUT_SECONDS)
    except Exception:  # noqa: BLE001
        raise MailboxError("MAIL_INTAKE_CONNECT_FAILED") from None
    try:
        try:
            connection.login(account.address, account.password)
        except Exception:  # noqa: BLE001
            raise MailboxError("MAIL_INTAKE_LOGIN_FAILED") from None
        _ask(connection.select, "INBOX", True)   # True: read-only
        yield Mailbox(connection, _uid_validity(connection))
    finally:
        try:
            connection.logout()
        except Exception:  # noqa: BLE001, S110 -- the connection is gone already
            pass


# ------------------------------------------------------------------------------------------------ the service's headers

_ACCEPTED = re.compile(rf"\bby {re.escape(SERVICE)}\b(.*)", re.IGNORECASE | re.DOTALL)
_ADDRESS = re.compile(r"<[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+>")
_SIGNATURE = re.compile(r'\bheader\.b="[A-Za-z0-9+/=]*"')


@dataclass(frozen=True)
class _Trace:
    above: tuple[tuple[str, str], ...]     # written by the service, above the line where it accepted the message
    accepted: str                          # that line, after "by mx.google.com"
    below: tuple[tuple[str, str], ...]     # the service's own lines first, then everything the sender wrote


def _trace(headers: bytes) -> _Trace | None:
    parsed = BytesHeaderParser(policy=compat32).parsebytes(headers)
    lines = tuple((name.lower(), re.sub(r"\s+", " ", str(value)).strip()) for name, value in parsed.items())
    for position, (name, value) in enumerate(lines):
        if name == "received" and (found := _ACCEPTED.search(value)):
            return _Trace(lines[:position], found[1], lines[position + 1:])
    return None


def _without_comments(text: str) -> str | None:
    out, depth = [], 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return None
        elif not depth:
            out.append(ch)
    return None if depth else "".join(out)


def _verdict(value: str, domain: str) -> str:
    """pass, fail or none for one result header. A quote or a backslash anywhere but in a signature could hide a
    separator inside an address the sender chose, so it is ``none``."""
    signed = _SIGNATURE.sub("", value)
    text = None if '"' in signed or "\\" in signed else _without_comments(signed)
    if text is None:
        return "none"
    service, *parts = (part.strip() for part in text.split(";"))
    if service.lower() != SERVICE:
        return "none"
    results: dict[str, list[tuple[str, str]]] = {"spf": [], "dkim": [], "dmarc": []}
    for part in parts:
        found = re.match(r"([a-z0-9-]+)\s*=\s*([a-z]+)\b(.*)", part, re.IGNORECASE)
        if found and found[1].lower() in results:
            results[found[1].lower()].append((found[2].lower(), found[3]))
    if len(results["spf"]) != 1 or len(results["dmarc"]) != 1 or not results["dkim"]:
        return "none"
    # A message may carry several DKIM signatures; DMARC says whether one of them is the sender's domain's.
    best = {method: "pass" if any(result == "pass" for result, _ in found) else found[0][0]
            for method, found in results.items()}
    if set(best.values()) != {"pass"}:
        return "fail" if {"fail", "softfail"} & set(best.values()) else "none"
    checked = re.search(r"\bheader\.from=(\S+)", results["dmarc"][0][1], re.IGNORECASE)
    return "pass" if checked and checked[1].lower() == domain else "none"


def sender_checks(headers: bytes, from_address: str | None) -> str:
    """What the mail service reports about the sender: ``pass``, ``fail`` or ``none`` (the module's text)."""
    trace = _trace(headers)
    if trace is None or not from_address:
        return "none"
    domain = from_address.rpartition("@")[2]
    bounce = [value for name, value in trace.above if name == "return-path"]
    copies = [value for name, value in trace.above if name == "arc-authentication-results"]
    if len(bounce) != 1 or not _ADDRESS.fullmatch(bounce[0]) or len(copies) != 1:
        return "none"
    own = trace.below[1:] if trace.below and trace.below[0][0] == "received-spf" else trace.below
    if not own or own[0][0] != "authentication-results":
        return "none"
    verdicts = {_verdict(own[0][1], domain), _verdict(re.sub(r"^i=\d+;\s*", "", copies[0]), domain)}
    if "fail" in verdicts:
        return "fail"
    return "pass" if verdicts == {"pass"} else "none"


def recipients(headers: bytes, address: str, written: tuple[str, ...]) -> tuple[str, ...]:
    """The addresses to look for the company's code in. When the service's own line says which address of this mailbox
    it delivered to, that is the only one; otherwise the ones the message names (``written``)."""
    trace = _trace(headers)
    found = re.search(r"\bfor <([^<>\s]+)>", trace.accepted, re.IGNORECASE) if trace else None
    if found:
        delivered = found[1].lower()
        name, _, domain = delivered.rpartition("@")
        local, _, own = address.partition("@")
        if domain == own and name.partition("+")[0] == local:
            return (delivered,)
    return written
