"""MAIL-02: one email, parsed into what the intake checks read (plan 5.15).

An email is untrusted input. This module reads the bytes with the standard library's parser and keeps only:

- the Message-ID (or, when there is none, one made from the bytes, so the same bytes are always the same message);
- the From address, only when there is exactly one; the display name is kept for the reviewer and never trusted;
- the recipient addresses (To, Cc, Delivered-To, X-Original-To), to find the company's plus-tag;
- the subject and the body, as shortened plain text. HTML is reduced to its text and never kept or displayed;
  links stay plain text and are never followed; nothing remote is fetched; the body never reaches a model;
- each attachment: a safe file name (one name, no folders, no control or direction characters), the declared
  content type, the bytes, and whether it is an inline part with a Content-ID (a layout image is one of those).

What the receiving mail service reports about the sender (SPF, DKIM and DMARC) is not read from the message: a
sender can write any Authentication-Results header. The caller passes it in (``sender_checks``), from the receiving
service, or from the label beside the file in the folder reader.
"""
from __future__ import annotations

import email
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from email.message import MIMEPart as Message  # policy=default gives EmailMessage
from email.policy import default as default_policy
from email.utils import getaddresses
from html.parser import HTMLParser

BODY_LIMIT = 2000
SUBJECT_LIMIT = 300
NAME_LIMIT = 200
FILENAME_LIMIT = 150
SENDER_CHECKS = ("pass", "fail", "none")
RECIPIENT_HEADERS = ("To", "Cc", "Delivered-To", "X-Original-To")
MORE = " [...]"


class MessageError(ValueError):
    """The bytes could not be read as an email at all."""


@dataclass(frozen=True)
class Attachment:
    position: int          # 1, 2, ... in the order the parts appear
    filename: str          # safe_filename() of the declared name
    content_type: str      # as declared by the sender; the checks read the bytes, not this
    data: bytes            # empty when the message is over the size cap: nothing in it is kept
    size: int
    sha256: str
    inline: bool           # Content-Disposition: inline, or no disposition and a Content-ID
    content_id: str | None


@dataclass(frozen=True)
class ParsedMessage:
    message_id: str
    from_address: str | None   # lower case; None unless there is exactly one From address
    from_name: str | None
    recipients: tuple[str, ...]
    subject: str
    body_text: str
    attachments: tuple[Attachment, ...]
    size_bytes: int
    raw_sha256: str
    sender_checks: str         # pass | fail | none, from the receiving service, never from the message's headers
    received_at: datetime


# ------------------------------------------------------------------------------------------------ text

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _plain(text: str) -> str:
    """Printable text: no control or format characters (direction overrides are format characters), at most two
    newlines in a row."""
    text = unicodedata.normalize("NFC", text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def shorten(text: str, limit: int) -> str:
    text = _plain(text)
    return text if len(text) <= limit else text[: limit - len(MORE)].rstrip() + MORE


def _one_line(text: str, limit: int) -> str:
    return shorten(re.sub(r"\s+", " ", _plain(text)), limit)


class _Text(HTMLParser):
    """The text of an HTML body. Script, style and head content are dropped; nothing is loaded or followed."""
    SKIP = frozenset({"script", "style", "head", "title", "noscript", "template"})
    BREAK = frozenset({"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "table"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in self.BREAK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1
        elif tag in self.BREAK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def html_text(markup: str) -> str:
    reader = _Text()
    try:
        reader.feed(markup or "")
        reader.close()
    except Exception:  # noqa: BLE001, S110 -- malformed markup: keep the text read before it
        pass
    return "".join(reader.parts)


# ------------------------------------------------------------------------------------------------ names

_UNSAFE_NAME = re.compile(r'[<>:"|?*]')


def safe_filename(name: str | None, position: int) -> str:
    """One file name a person can read and storage can use: the last path segment only (``../`` and ``..\\`` go),
    no control or direction characters, no reserved characters, no leading dots, at most 150 characters with the
    extension kept. The extension is what the checks read, so ``bill.pdf.exe`` stays an ``.exe``."""
    text = unicodedata.normalize("NFKC", name or "")
    text = text.replace("\\", "/").split("/")[-1]
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C")
    text = _UNSAFE_NAME.sub("_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if len(text) > FILENAME_LIMIT:
        stem, dot, extension = text.rpartition(".")
        extension = extension[:10] if dot and stem else ""
        text = text[: FILENAME_LIMIT - len(extension) - 1].rstrip(" .") + ("." + extension if extension else "")
    return text or f"attachment-{position}"


def extension(filename: str) -> str:
    stem, dot, ext = filename.rpartition(".")
    return ext.lower() if dot and stem else ""


# ------------------------------------------------------------------------------------------------ headers

def _header(message: Message, name: str) -> str:
    try:
        value = message.get(name)
        return "" if value is None else str(value)
    except Exception:  # noqa: BLE001 -- a malformed header reads as absent
        return ""


def _all(message: Message, name: str) -> list[str]:
    try:
        return [str(value) for value in (message.get_all(name) or [])]
    except Exception:  # noqa: BLE001
        return []


def _addresses(values: list[str]) -> list[tuple[str, str]]:
    try:
        pairs = getaddresses(values)
    except Exception:  # noqa: BLE001
        return []
    return [(name, address.strip().lower()) for name, address in pairs
            if address and address.count("@") == 1 and not _CONTROL.search(address)]


def _from(message: Message) -> tuple[str | None, str | None]:
    values = _all(message, "From")
    pairs = _addresses(values)
    if len(values) != 1 or len(pairs) != 1:
        return None, None   # no From, or more than one: no sender to allow
    name, address = pairs[0]
    return address[:320], (_one_line(name, NAME_LIMIT) or None)


# ------------------------------------------------------------------------------------------------ parts

def _leaves(part: Message):
    """The parts that are not containers. A forwarded message (message/rfc822) is one part: it is not opened."""
    if part.get_content_type() == "message/rfc822" or not part.is_multipart():
        yield part
        return
    for sub in part.iter_parts():
        yield from _leaves(sub)


def _bytes(part: Message) -> bytes:
    try:
        if part.get_content_type() == "message/rfc822":
            return part.as_bytes()
        data = part.get_payload(decode=True)
        return data if isinstance(data, bytes) else b""
    except Exception:  # noqa: BLE001 -- an unreadable part is empty, and empty is not a document
        return b""


def _text_of(part: Message) -> str:
    try:
        return part.get_content()
    except Exception:  # noqa: BLE001 -- an unknown charset: decode what is there
        return _bytes(part).decode("utf-8", errors="replace")


def _is_body(part: Message) -> bool:
    return (part.get_content_type() in ("text/plain", "text/html") and part.get_content_disposition() != "attachment"
            and not part.get_filename())


def parse(raw: bytes, *, sender_checks: str, received_at: datetime, keep_content: bool = True) -> ParsedMessage:
    """Read one email. ``keep_content=False`` (a message over the size cap) keeps the attachment names and sizes and
    no bytes."""
    if sender_checks not in SENDER_CHECKS:
        raise ValueError(f"sender_checks is one of {SENDER_CHECKS}")
    if not isinstance(raw, bytes | bytearray) or not raw:
        raise MessageError("The message is empty.")
    raw = bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    try:
        message = email.message_from_bytes(raw, policy=default_policy)
    except Exception as exc:
        raise MessageError("The message could not be read.") from exc
    message_id = _one_line(_header(message, "Message-ID"), 900)
    if not message_id or " " in message_id:
        message_id = f"<sha256-{digest}@intake.invalid>"
    from_address, from_name = _from(message)
    recipients = tuple(dict.fromkeys(a for _, a in _addresses(
        [v for name in RECIPIENT_HEADERS for v in _all(message, name)])))

    plain = html = None
    attachments: list[Attachment] = []
    for part in _leaves(message):
        if _is_body(part):
            if part.get_content_type() == "text/plain" and plain is None:
                plain = _text_of(part)
            elif part.get_content_type() == "text/html" and html is None:
                html = _text_of(part)
            continue
        data = _bytes(part)
        position = len(attachments) + 1
        content_id = _one_line(str(part.get("Content-ID") or ""), 200) or None
        disposition = part.get_content_disposition()
        inline = disposition == "inline" or (disposition is None and content_id is not None)
        attachments.append(Attachment(
            position=position, filename=safe_filename(part.get_filename(), position),
            content_type=_one_line(part.get_content_type(), 200) or "application/octet-stream",
            data=data if keep_content else b"", size=len(data), sha256=hashlib.sha256(data).hexdigest(),
            inline=inline, content_id=content_id))
    body = plain if plain is not None else html_text(html or "")
    return ParsedMessage(
        message_id=message_id, from_address=from_address, from_name=from_name, recipients=recipients,
        subject=_one_line(_header(message, "Subject"), SUBJECT_LIMIT), body_text=shorten(body, BODY_LIMIT),
        attachments=tuple(attachments), size_bytes=len(raw), raw_sha256=digest, sender_checks=sender_checks,
        received_at=received_at)
