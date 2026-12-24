"""MAIL-03: the mailbox reader against a fake mail server on this machine (docs/specs/MAIL-03.md). No database: the
runs that file messages are in tests/integration/test_mailbox_postgres.py."""
from __future__ import annotations

import logging
import ssl
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest

from services.agents import dispatcher
from services.agents.jobs import mail_intake
from services.intake import imap_source
from services.intake.imap_source import MailboxError, recipients, sender_checks
from tests.unit.intake.fake_imap import (
    ADDRESS,
    PASSWORD,
    FakeImap,
    delivered,
    eml,
    genuine,
    results,
)

CODE = "a1b2c3d4e5f60718"
TO = f"intake+{CODE}@intake.world.test"
SENDER = "amira@company.test"
ON = {"AGENTS": "on", "MAIL_INTAKE": "on", "MAIL_INTAKE_ADDRESS": ADDRESS, "MAIL_INTAKE_PASSWORD": PASSWORD}


@pytest.fixture
def server(monkeypatch):
    fake = FakeImap().use(monkeypatch)
    monkeypatch.delenv("QUEUE_TENANT_ID", raising=False)
    for name, value in ON.items():
        monkeypatch.setenv(name, value)
    yield fake
    fake.close()


# ------------------------------------------------------------------------------------------------ the mailbox

def test_it_connects_over_checked_tls_with_the_environments_credentials_and_only_reads(server):
    first, second = genuine(SENDER, TO), genuine(SENDER, TO)
    server.add(first), server.add(second)
    with imap_source.open_mailbox(imap_source.settings()) as box:
        assert box.uid_validity == 7
        assert box.new_uids(0) == [1, 2] and box.new_uids(1) == [2]
        assert box.new_uids(2) == []          # "3:*" names message 2 again
        envelope = box.envelope(1)
        assert envelope.size == len(first) and first.startswith(envelope.headers.rstrip())
        assert envelope.received_at == datetime(2026, 8, 3, 1, 0, tzinfo=UTC)
        assert box.body(1, 10**6) == first and len(box.body(1, 50)) == 51
        assert box.envelope(9) is None and box.body(9, 50) is None
    host, port, context, timeout = server.connections[0]
    assert (host, port) == ("imap.gmail.com", 993) and 0 < timeout <= 60
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert server.sent("LOGIN") == [f'LOGIN {ADDRESS} "{PASSWORD.replace(" ", "")}"']
    assert server.sent("EXAMINE") and not server.sent("SELECT")          # read-only
    assert all("BODY.PEEK[" in command for command in server.sent("FETCH"))
    for change in ("STORE", "COPY", "MOVE", "EXPUNGE", "DELETE", "APPEND", "CLOSE"):
        assert not server.sent(change)


@pytest.mark.parametrize("broken,code", [
    ({"refuse_connection": True}, "MAIL_INTAKE_CONNECT_FAILED"), ({"refuse_login": True}, "MAIL_INTAKE_LOGIN_FAILED"),
    ({"drop_on": "EXAMINE"}, "MAIL_INTAKE_READ_FAILED"), ({"drop_on": "FETCH"}, "MAIL_INTAKE_READ_FAILED"),
])
def test_a_failure_is_a_code_with_none_of_the_servers_words(server, broken, code):
    server.add(genuine(SENDER, TO))
    for name, value in broken.items():
        setattr(server, name, value)
    with pytest.raises(MailboxError) as failed, imap_source.open_mailbox(imap_source.settings()) as box:
        box.envelope(1)
    assert failed.value.code == str(failed.value) == code and failed.value.__suppress_context__
    assert dispatcher.error_code(failed.value) == code


def test_the_settings_never_show_themselves():
    account = imap_source.settings(ON)
    assert ADDRESS not in repr(account) and PASSWORD.replace(" ", "") not in repr(account)
    for missing in ("MAIL_INTAKE_ADDRESS", "MAIL_INTAKE_PASSWORD"):
        assert imap_source.settings({**ON, missing: " "}) is None
    with pytest.raises(MailboxError) as wrong:
        imap_source.settings({**ON, "MAIL_INTAKE_ADDRESS": "secret-name"})
    assert "secret-name" not in str(wrong.value)


# ------------------------------------------------------------------------------------------------ the sender checks

GOOD, BAD = results("company.test"), results("company.test", spf="fail", dmarc="fail")


def verdict(own, *, top=(), sender=SENDER, **options):
    return sender_checks(delivered(eml(sender, TO, top=top), TO, own, **options), sender)


def test_the_services_own_result_counts():
    assert verdict(GOOD) == "pass"
    assert verdict(BAD) == "fail"
    assert verdict(results("company.test", dkim="fail")) == "fail"
    assert verdict(results("company.test", spf="softfail")) == "fail"
    assert verdict(results("company.test", dkim="none")) == "none"
    assert verdict(GOOD.replace("dkim=pass", "dkim=neutral header.i=@list.test; dkim=pass", 1)) == "pass"


def test_a_copy_written_by_the_sender_is_ignored():
    forged = f"Authentication-Results: {GOOD}"
    hop = "Received: from a (a. [192.0.2.9]) by mx.google.com with ESMTPS id z; Mon, 3 Aug 2026 09:00:00 +0800"
    everything = ("ARC-Authentication-Results: i=1; " + GOOD, "Return-Path: <x@company.test>", hop, forged)
    assert verdict(BAD, top=[forged]) == "fail"
    assert verdict(BAD, top=everything) == "fail"
    assert verdict(GOOD, top=[f"Authentication-Results: {BAD}"]) == "pass"     # nor can it spoil a genuine one
    # The service wrote no result: the sender's is the first below its line, but nothing above it agrees.
    assert verdict(None, top=[forged]) == "none"
    assert verdict(None, top=everything) == "none"
    assert sender_checks(eml(SENDER, TO, top=[forged]), SENDER) == "none"      # no line of the service at all


@pytest.mark.parametrize("own,options", [
    (results("other.test"), {}),                                       # passed for another domain than the From
    (results("company.test.other.test"), {}),
    (results("company.test", service="mx.other.test"), {}),
    (GOOD, {"copy": None}), (GOOD, {"copy": results("company.test", dmarc="none")}),
    (GOOD.replace("dmarc=pass", "x=pass"), {}),                        # the domain has no DMARC record
    (GOOD + "; dmarc=pass header.from=company.test", {}),              # two answers
    (GOOD.replace("(p=REJECT", "(p=REJECT ("), {}),                    # a comment that does not end
    (GOOD, {"bounce": "<>"}), (GOOD, {"bounce": '<"a); b"@mail.test>'}),
])
def test_anything_unclear_is_not_a_pass(own, options):
    assert verdict(own, **options) == "none"


def test_a_bounce_address_cannot_smuggle_a_result_in():
    """The sender chooses the envelope address, and the service writes it into its own header."""
    trick = '"a); dmarc=pass header.from=company.test (b"@evil.test'
    own = (f"mx.google.com; dkim=pass header.i=@evil.test header.b=abc; spf=pass (google.com: domain of {trick} "
           f"designates 192.0.2.1 as permitted sender) smtp.mailfrom={trick}")
    assert verdict(own) == "none"


def test_a_message_without_one_sender_has_no_checks():
    assert sender_checks(delivered(eml(SENDER, TO), TO, GOOD), None) == "none"


# ------------------------------------------------------------------------------------------------ the address

def test_the_code_comes_from_where_the_service_delivered():
    other = "intake+ffffffffffffffff@intake.world.test"
    named = (other,)
    assert recipients(delivered(eml(SENDER, other), TO, GOOD), ADDRESS, named) == (TO,)
    assert recipients(delivered(eml(SENDER, other), ADDRESS, GOOD), ADDRESS, named) == (ADDRESS,)   # sent to no code
    assert recipients(delivered(eml(SENDER, other), None, GOOD), ADDRESS, named) == named
    assert recipients(delivered(eml(SENDER, other), "someone@else.test", GOOD), ADDRESS, named) == named


# ------------------------------------------------------------------------------------------------ the job

def test_the_dispatcher_finds_the_job():
    found = dispatcher.discover()["mail.intake"]
    assert (found.agent, found.every) == ("intake", timedelta(hours=1))
    assert mail_intake.RETRY < timedelta(seconds=dispatcher.RETRY_BASE_SECONDS)


@pytest.mark.parametrize("name,value,status", [
    ("AGENTS", "off", "off"), ("MAIL_INTAKE", "off", "off"), ("MAIL_INTAKE", "", "off"),
    ("MAIL_INTAKE_ADDRESS", "", "not_set_up"), ("MAIL_INTAKE_PASSWORD", "", "not_set_up"),
    ("QUEUE_TENANT_ID", "11111111-1111-4111-8111-111111111111", "one_company_only"),
])
def test_until_it_is_set_up_and_on_nothing_is_connected_to(server, monkeypatch, name, value, status):
    monkeypatch.setattr(mail_intake, "_connect", lambda: pytest.fail("the database was used"))
    monkeypatch.setenv(name, value)
    assert mail_intake.run({}) == {"status": status}
    assert server.connections == []


@pytest.mark.parametrize("name,value", [
    ("MAIL_INTAKE", "off"), ("MAIL_INTAKE_ADDRESS", ""), ("MAIL_INTAKE_PASSWORD", ""),
    ("QUEUE_TENANT_ID", "11111111-1111-4111-8111-111111111111"),
])
def test_until_it_is_set_up_and_on_the_schedule_stores_no_row(server, monkeypatch, name, value):
    handler = {"mail.intake": dispatcher.discover()["mail.intake"]}
    monkeypatch.setenv(name, value)
    assert dispatcher.schedule_due(None, handler) == 0  # no database is touched


def test_once_set_up_the_schedule_asks_for_the_job(server):
    assert dispatcher.discover()["mail.intake"].ready() is True


def test_a_failed_login_logs_the_code_and_no_secret(server, monkeypatch, caplog):
    released = []

    @contextmanager
    def connect():
        yield None

    monkeypatch.setattr(mail_intake, "_claim", lambda *_a: mail_intake.Claim("m", "t"))
    monkeypatch.setattr(mail_intake, "_release", lambda _db, _claim, **how: released.append(how))
    server.refuse_login = True
    with caplog.at_level(logging.DEBUG), pytest.raises(MailboxError):
        mail_intake.poll(imap_source.settings(), datetime.now(UTC), connect)
    assert released == [{"error": "MAIL_INTAKE_LOGIN_FAILED"}]
    assert "MAIL_INTAKE_LOGIN_FAILED" in caplog.text
    for secret in (ADDRESS, PASSWORD, PASSWORD.replace(" ", "")):
        assert secret not in caplog.text
