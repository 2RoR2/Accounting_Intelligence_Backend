"""MAIL-01: capture mode, the reserved-domain refusal and the allowlist in services/notifications/mailer.py.

No mail leaves the machine: Brevo and SMTP are replaced by recorders, and any other network call fails the test.
Every address is invented. REAL stands for a real inbox; it is never delivered to.
"""
from __future__ import annotations

import logging
import socket
import urllib.request

import pytest

from services.notifications import mailer

REAL = "pat.lee@inbox-synthetic.net"
AGENT = "ap-clerk@agents.accordai.invalid"
FIXTURE = "accountant@knt.demo.test"
MAIL_VARS = ("EMAIL_PROVIDER", "EMAIL_ALLOWLIST", "BREVO_API_KEY", "BREVO_FROM_EMAIL", "SMTP_HOST", "SMTP_PORT",
             "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")
BREVO = {"BREVO_API_KEY": "synthetic-key", "BREVO_FROM_EMAIL": "sender@inbox-synthetic.net"}
SMTP = {"SMTP_USER": "sender@inbox-synthetic.net", "SMTP_PASSWORD": "synthetic", "SMTP_PORT": "465"}
# Every provider setting, with what a real-address message would otherwise reach.
SETTINGS = {
    "brevo": {"EMAIL_PROVIDER": "brevo", **BREVO},
    "smtp": {"EMAIL_PROVIDER": "smtp", **SMTP},
    "auto+brevo": {"EMAIL_PROVIDER": "auto", **BREVO},
    "auto+smtp": {**SMTP},
    "capture": {"EMAIL_PROVIDER": "capture", **BREVO, **SMTP},
    "mistyped": {"EMAIL_PROVIDER": "brevoo", **BREVO, **SMTP},
}


class Providers:
    def __init__(self):
        self.brevo: list[str] = []
        self.smtp: list[str] = []

    @property
    def calls(self) -> int:
        return len(self.brevo) + len(self.smtp)


@pytest.fixture
def providers(monkeypatch):
    for name in MAIL_VARS:
        monkeypatch.delenv(name, raising=False)
    seen = Providers()
    monkeypatch.setattr(mailer, "send_brevo_email", lambda *, recipient, **_: seen.brevo.append(recipient))

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host = host

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, **_):
            pass

        def login(self, *_):
            pass

        def send_message(self, message):
            seen.smtp.append(message["To"])

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)

    def no_network(*_, **__):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    return seen


def use(monkeypatch, env: dict):
    for key, value in env.items():
        monkeypatch.setenv(key, value)


def invite(recipient: str):
    # The nearest message to an AG-31 reminder today: a templated message through _deliver.
    mailer.send_invitation_email(recipient, name="Pat", company="KNT Trading Sdn Bhd", role="accountant",
                                 link="https://app.invalid/activate?token=SECRET-LINK", expires="21 Dec 2026 10:00 UTC")


SENDERS = {
    "login": lambda to: mailer.send_login_code(to, "481516"),
    "reset": lambda to: mailer.send_reset_code(to, "481516"),
    "invite": invite,
}


# --- The measure: a message to a test address reaches no provider under each setting -----------------------

@pytest.mark.parametrize("setting", SETTINGS)
@pytest.mark.parametrize("recipient", [AGENT, FIXTURE, "someone@example.com", "x@mail.example.org", "y@host.localhost",
                                       "z@demo.example", "Admin@KNT.Demo.TEST."])
def test_reserved_address_reaches_no_provider_under_any_setting(providers, monkeypatch, caplog, setting, recipient):
    use(monkeypatch, SETTINGS[setting])
    with caplog.at_level(logging.INFO, logger=mailer.__name__):
        for send in SENDERS.values():
            with pytest.raises(mailer.MailRefused) as refused:
                send(recipient)
            assert refused.value.code == "MAIL_RECIPIENT_RESERVED"
    assert providers.calls == 0
    assert recipient.lower() not in caplog.text.lower()
    assert "MAIL_RECIPIENT_RESERVED" in caplog.text


def test_allowlisting_a_reserved_address_does_not_lift_the_refusal(providers, monkeypatch):
    use(monkeypatch, {**SETTINGS["brevo"], "EMAIL_ALLOWLIST": f"{FIXTURE},knt.demo.test,{AGENT}"})
    for recipient in (FIXTURE, AGENT):
        with pytest.raises(mailer.MailRefused):
            invite(recipient)
    assert providers.calls == 0


def test_agent_address_is_refused_even_by_a_loopback_smtp_sink(providers, monkeypatch):
    use(monkeypatch, {**SETTINGS["smtp"], "SMTP_HOST": "127.0.0.1"})
    with pytest.raises(mailer.MailRefused):
        mailer.send_login_code(AGENT, "481516")
    assert providers.calls == 0


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "[::1]", "127.0.0.2"])
def test_loopback_smtp_sink_still_receives_fixture_codes(providers, monkeypatch, host):
    """scripts/load_test.py --smtp-sink signs in as a *.demo.test accountant through a local SMTP listener."""
    use(monkeypatch, {**SETTINGS["smtp"], "SMTP_HOST": host})
    mailer.send_login_code(FIXTURE, "481516")
    assert providers.smtp == [FIXTURE]


@pytest.mark.parametrize("env", [{**SETTINGS["smtp"], "SMTP_HOST": "smtp.gmail.com"},
                                 {**SETTINGS["smtp"]},
                                 {**SETTINGS["auto+smtp"], "SMTP_HOST": "127.0.0.1"},
                                 {**SETTINGS["capture"], "SMTP_HOST": "127.0.0.1"}])
def test_the_sink_exception_needs_explicit_smtp_and_a_loopback_host(providers, monkeypatch, env):
    use(monkeypatch, env)
    with pytest.raises(mailer.MailRefused):
        mailer.send_login_code(FIXTURE, "481516")
    assert providers.calls == 0


# --- Capture mode ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("sender", SENDERS)
def test_capture_logs_a_masked_record_and_sends_nothing(providers, monkeypatch, caplog, sender):
    use(monkeypatch, SETTINGS["capture"])
    with caplog.at_level(logging.INFO, logger=mailer.__name__):
        SENDERS[sender](REAL)
    assert providers.calls == 0
    records = [r.getMessage() for r in caplog.records if r.getMessage().startswith("MAIL_CAPTURED")]
    assert len(records) == 1
    line = records[0]
    assert "reason=provider=capture" in line and "to=p***@i***.net" in line and "subject=" in line
    assert REAL not in caplog.text and "pat.lee" not in caplog.text
    # Codes and activation links are credentials: never in the log.
    assert "481516" not in caplog.text and "SECRET-LINK" not in caplog.text


def test_capture_ignores_the_allowlist(providers, monkeypatch):
    use(monkeypatch, {**SETTINGS["capture"], "EMAIL_ALLOWLIST": REAL})
    invite(REAL)
    assert providers.calls == 0


# --- Allowlist ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("setting", ["brevo", "smtp", "auto+brevo", "auto+smtp"])
def test_allowlist_sends_listed_inboxes_and_plus_addresses_and_captures_the_rest(providers, monkeypatch, caplog, setting):
    use(monkeypatch, {**SETTINGS[setting], "EMAIL_ALLOWLIST": " Pat.Lee@Inbox-Synthetic.net , @team-synthetic.org ,"})
    sent = [REAL, "pat.lee+co3-sup-012@inbox-synthetic.net", "PAT.LEE+co3admin@inbox-synthetic.net",
            "anyone@team-synthetic.org"]
    captured = ["pat.leex@inbox-synthetic.net", "lee@inbox-synthetic.net", "pat.lee@other-synthetic.net",
                "anyone@sub.team-synthetic.org", "pat@team-synthetic.org.evil-synthetic.net"]
    with caplog.at_level(logging.INFO, logger=mailer.__name__):
        for to in sent + captured:
            mailer.send_login_code(to, "481516")
    assert providers.brevo + providers.smtp == sent
    assert caplog.text.count("MAIL_CAPTURED reason=not_allowlisted") == len(captured)
    assert "481516" not in caplog.text


def test_a_plus_addressed_entry_covers_only_itself(providers, monkeypatch):
    use(monkeypatch, {**SETTINGS["brevo"], "EMAIL_ALLOWLIST": "pat.lee+co3@inbox-synthetic.net"})
    mailer.send_login_code("pat.lee+co3@inbox-synthetic.net", "481516")
    mailer.send_login_code(REAL, "481516")
    mailer.send_login_code("pat.lee+co4@inbox-synthetic.net", "481516")
    assert providers.brevo == ["pat.lee+co3@inbox-synthetic.net"]


# --- Real addresses work as today -----------------------------------------------------------------------

@pytest.mark.parametrize("setting,reached", [("brevo", "brevo"), ("auto+brevo", "brevo"),
                                             ("smtp", "smtp"), ("auto+smtp", "smtp")])
@pytest.mark.parametrize("sender", SENDERS)
def test_real_address_reaches_the_provider_as_before(providers, monkeypatch, setting, reached, sender):
    use(monkeypatch, SETTINGS[setting])
    SENDERS[sender](REAL)
    assert getattr(providers, reached) == [REAL] and providers.calls == 1


def test_unknown_provider_is_still_a_configuration_error(providers, monkeypatch):
    use(monkeypatch, SETTINGS["mistyped"])
    with pytest.raises(RuntimeError, match="brevo, smtp, auto or capture"):
        mailer.send_login_code(REAL, "481516")
    assert providers.calls == 0


def test_mask_recipient_hides_all_but_first_letters_and_last_label():
    assert mailer.mask_recipient("first.last+co3@example.com") == "f***@e***.com"
    assert mailer.mask_recipient("a@localhost") == "a***@l***"
