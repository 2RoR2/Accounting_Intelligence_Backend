"""A small IMAP server on this machine for MAIL-03's tests: the real ``imaplib`` talks to it over a loopback socket, so
the replies are read as from a real server. It keeps every command it was sent. Synthetic mail only.

``use(monkeypatch)`` puts it in the place of ``imaplib.IMAP4_SSL`` and records how the reader asked for TLS.
"""
from __future__ import annotations

import imaplib
import re
import socketserver
import threading
import uuid
from email.message import EmailMessage
from email.policy import SMTP

ADDRESS = "intake@intake.world.test"
PASSWORD = "synthetic app password"
WHEN = "03-Aug-2026 09:00:00 +0800"


class FakeImap:
    def __init__(self):
        self.messages: dict[int, tuple[bytes, str]] = {}
        self.uid_validity, self.commands, self.connections = 7, [], []
        self.refuse_login = self.refuse_connection = False
        self.drop_on: str | None = None       # close the connection when a command holds this text
        self.before_fetch = None              # called with each FETCH command
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                outer.serve(self.rfile, self.wfile)

        self._server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()

    def add(self, raw: bytes, when: str = WHEN) -> int:
        uid = max(self.messages, default=0) + 1
        self.messages[uid] = (raw, when)
        return uid

    def sent(self, word: str) -> list[str]:
        return [command for command in self.commands if word in command]

    def use(self, monkeypatch):
        def connect(host, port, *, ssl_context, timeout):
            self.connections.append((host, port, ssl_context, timeout))
            if self.refuse_connection:
                raise OSError(f"no route for {ADDRESS}")
            return imaplib.IMAP4(*self._server.server_address, timeout=5)

        monkeypatch.setattr(imaplib, "IMAP4_SSL", connect)
        return self

    # -------------------------------------------------------------------------------------------- the protocol

    def serve(self, incoming, out):
        out.write(b"* OK ready\r\n")
        for line in incoming:
            tag, _, command = line.decode().strip().partition(" ")
            self.commands.append(command)
            if self.drop_on and self.drop_on in command:
                return
            word = command.split()[0].upper()
            if word == "CAPABILITY":
                out.write(b"* CAPABILITY IMAP4REV1\r\n")
            elif word == "LOGIN" and self.refuse_login:
                out.write(f"{tag} NO [AUTHENTICATIONFAILED] {ADDRESS} {PASSWORD}\r\n".encode())
                continue
            elif word in ("EXAMINE", "SELECT"):
                out.write(f"* {len(self.messages)} EXISTS\r\n* OK [UIDVALIDITY {self.uid_validity}] ok\r\n".encode())
            elif command.upper().startswith("UID SEARCH"):
                first = int(re.search(r"UID (\d+):\*", command)[1])
                found = [u for u in sorted(self.messages) if u >= first] or sorted(self.messages)[-1:]
                out.write(("* SEARCH " + " ".join(map(str, found)) + "\r\n").encode())
            elif command.upper().startswith("UID FETCH"):
                if self.before_fetch:
                    self.before_fetch(command)
                self._fetch(command, out)
            elif word == "LOGOUT":
                out.write(f"* BYE\r\n{tag} OK done\r\n".encode())
                return
            out.write(f"{tag} OK done\r\n".encode())

    def _fetch(self, command, out):
        uid = int(command.split()[2])
        if uid not in self.messages:
            return
        raw, when = self.messages[uid]
        _, part, count = re.search(r"BODY(\.PEEK)?\[(HEADER)?\]<0\.(\d+)>", command).groups()
        data = (raw.partition(b"\r\n\r\n")[0] + b"\r\n\r\n" if part else raw)[: int(count)]
        facts = f'RFC822.SIZE {len(raw)} INTERNALDATE "{when}" ' if part else ""
        out.write(f"* {uid} FETCH (UID {uid} {facts}BODY[{part or ''}]<0> {{{len(data)}}}\r\n".encode())
        out.write(data)
        out.write(b")\r\n")


# ------------------------------------------------------------------------------------------------ messages

def results(domain: str, spf="pass", dkim="pass", dmarc="pass", service="mx.google.com") -> str:
    return (f'{service}; dkim={dkim} header.i=@{domain} header.s=s1 header.b="a+b/c="; spf={spf} (google.com: domain '
            f"of x@{domain} designates 192.0.2.1 as permitted sender) smtp.mailfrom=x@{domain}; dmarc={dmarc} "
            f"(p=REJECT sp=REJECT dis=NONE) header.from={domain}")


def delivered(raw: bytes, to: str | None, own: str | None, *, copy: str | None = "same",
              bounce="<bounce@mail.test>") -> bytes:
    """``raw`` as the mail service stores it: its own lines above everything the sender wrote. ``own`` is its result
    header, ``copy`` the one above the accepting line (``same``: equal to ``own``)."""
    copy = own if copy == "same" else copy
    lines = [f"Delivered-To: {ADDRESS}", "Received: by 2002:a05:6000:: with SMTP id a1csp1; Mon, 3 Aug 2026 09:00:00 +0800"]
    lines += [f"ARC-Authentication-Results: i=1; {copy}"] if copy else []
    lines += [f"Return-Path: {bounce}",
              "Received: from out.mail.test (out.mail.test. [192.0.2.1])\r\n        by mx.google.com with ESMTPS id b2"
              + (f"\r\n        for <{to}>" if to else "") + ";\r\n        Mon, 3 Aug 2026 09:00:00 +0800",
              "Received-SPF: pass (google.com: domain of x@mail.test designates 192.0.2.1 as permitted sender)"]
    lines += [f"Authentication-Results: {own}"] if own else []
    return "\r\n".join(lines).encode() + b"\r\n" + raw


def eml(sender: str, to: str, *, files=1, message_id=None, top=(), padding=0) -> bytes:
    """What a sender writes. ``top`` are header lines put above everything else in it."""
    mail = EmailMessage()
    mail["Message-ID"] = message_id or f"<{uuid.uuid4().hex}@mail.test>"
    mail["From"] = f"SAMPLE Sender <{sender}>"
    mail["To"] = to
    mail["Subject"] = "Invoice"
    mail.set_content("Please file the attached bill.")
    for _ in range(files):
        mail.add_attachment(b"%PDF-1.7\nSAMPLE " + uuid.uuid4().hex.encode() + b"\n" + b"x" * padding,
                            maintype="application", subtype="pdf", filename="bill.pdf")
    return "".join(line + "\r\n" for line in top).encode() + mail.as_bytes(policy=SMTP)


def genuine(sender: str, to: str, **options) -> bytes:
    return delivered(eml(sender, to, **options), to, results(sender.partition("@")[2]))
