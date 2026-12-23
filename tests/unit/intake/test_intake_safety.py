"""MAIL-02: the switches, the folder reader's refusals, and what intake never imports (no mailbox, no network, no
model). Synthetic files only."""
from __future__ import annotations

import ast
import importlib.util
import io
import json
from datetime import UTC, datetime
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path

import pytest

from services import intake
from services.intake import checks, filing
from services.intake import folder_source as source

ROOT = Path(__file__).resolve().parents[3]
ON = {"AGENTS": "on", "MAIL_INTAKE": "on", "APP_ENV": "development"}
CODE = "a1b2c3d4e5f60718"
INTAKE_CODE = ROOT / "services/intake"
NEVER = {"imaplib", "smtplib", "poplib", "nntplib", "ftplib", "telnetlib", "socket", "ssl", "http.client",
         "urllib.request", "requests", "httpx", "aiohttp", "webbrowser", "services.extraction.ai",
         "services.assistant", "services.email", "services.notifications", "anthropic", "openai"}


def reader():
    spec = importlib.util.spec_from_file_location("ingest_folder", ROOT / "scripts/mail/ingest_folder.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def eml(sender="amira@company.test") -> bytes:
    mail = EmailMessage()
    mail["Message-ID"] = "<s1@mail.test>"
    mail["From"] = sender
    mail["To"] = f"intake+{CODE}@intake.world.test"
    mail.set_content("Please file.")
    mail.add_attachment(b"%PDF-1.7\nSAMPLE\n", maintype="application", subtype="pdf", filename="bill.pdf")
    return mail.as_bytes(policy=SMTP)


# ------------------------------------------------------------------------------------------------ switches

@pytest.mark.parametrize("environ,on", [
    ({}, False), ({"AGENTS": "on"}, False), ({"MAIL_INTAKE": "on"}, False),
    ({"AGENTS": "off", "MAIL_INTAKE": "on"}, False), ({"AGENTS": "on", "MAIL_INTAKE": "off"}, False),
    ({"AGENTS": "on", "MAIL_INTAKE": "maybe"}, False), ({"AGENTS": "ON", "MAIL_INTAKE": "true"}, True),
    ({"AGENTS": "1", "MAIL_INTAKE": "1"}, True),
])
def test_intake_is_on_only_when_both_switches_are_on(environ, on):
    assert intake.enabled(environ) is on


@pytest.mark.parametrize("environ", [{"AGENTS": "off", "MAIL_INTAKE": "on"}, {"AGENTS": "on", "MAIL_INTAKE": "off"}])
def test_with_a_switch_off_nothing_is_read(monkeypatch, environ, tmp_path):
    for name, value in environ.items():
        monkeypatch.setenv(name, value)

    def no_reading(*_args, **_kwargs):
        raise AssertionError("a file or a database was read")

    monkeypatch.setattr(source, "items", no_reading)
    monkeypatch.setattr(source, "read", no_reading)
    out = io.StringIO()
    assert reader().main([str(tmp_path)], out=out, environ={**environ, "APP_ENV": "development"}) == 3
    assert "Nothing was read" in out.getvalue()
    with pytest.raises(filing.IntakeOff):
        filing.receive(object(), None)            # refused before the message or the database is touched
    with pytest.raises(filing.IntakeRefusal) as refused:
        filing.release(object(), {"tenant_id": "x"}, "y")
    assert refused.value.code == "INTAKE_OFF"


# ------------------------------------------------------------------------------------------------ the folder reader

@pytest.mark.parametrize("environ", [{"APP_ENV": "production"}, {"RENDER": "true", "APP_ENV": "development"},
                                     {"APP_ENV": "prod"}, {"RENDER": "1"}])
def test_the_folder_reader_refuses_a_production_host(monkeypatch, environ, tmp_path):
    monkeypatch.setattr(source, "items", lambda *_a, **_k: pytest.fail("read on a production host"))
    out = io.StringIO()
    assert reader().main([str(tmp_path), "--facts", "world"], out=out, environ={**ON, **environ}) == 2
    assert "production host" in out.getvalue()


def test_the_folder_reader_is_a_dry_run_by_default():
    ingest = reader()
    parser_args = ingest.main.__code__.co_consts
    assert "--apply" in parser_args
    out = io.StringIO()
    assert ingest.main(["x", "--apply", "--facts", "world"], out=out, environ=ON) == 2   # a world run never writes
    assert "dry run only" in out.getvalue()


def test_the_database_dry_run_refuses_a_database_off_this_machine(monkeypatch, tmp_path):
    (tmp_path / "a.eml").write_bytes(eml())
    from database import connection

    monkeypatch.setattr(connection, "connect", lambda *_a, **_k: pytest.fail("connected"))
    out = io.StringIO()
    environ = {**ON, "DATABASE_URL": "postgresql://user@db.example.test/books"}
    assert reader().main([str(tmp_path)], out=out, environ=environ) == 2
    assert "not on this machine" in out.getvalue()


def test_a_file_without_a_label_is_not_trusted_and_a_sidecar_label_is_read(tmp_path):
    (tmp_path / "a.eml").write_bytes(eml())
    (tmp_path / "b.eml").write_bytes(eml())
    (tmp_path / "b.eml.json").write_text(json.dumps({"sender_checks": "pass", "received_at": "2026-08-03T09:00:00+08:00",
                                                     "expected": "filed"}), encoding="utf-8")
    (tmp_path / "c.eml").write_bytes(eml())
    (tmp_path / "c.eml.json").write_text(json.dumps({"sender_checks": "spf=pass"}), encoding="utf-8")
    now = datetime(2026, 8, 4, tzinfo=UTC)
    found = {i.file: i for i in source.items(tmp_path, now=now)}
    assert (found["a.eml"].sender_checks, found["a.eml"].labelled, found["a.eml"].received_at) == ("none", False, now)
    assert found["b.eml"].sender_checks == "pass" and found["b.eml"].received_at.isoformat().startswith("2026-08-03")
    assert found["c.eml"].sender_checks == "none"   # not a value the receiving service gives
    company = checks.Company(CODE, uploaders=frozenset({"amira@company.test"}))
    decision = checks.check(source.read(found["a.eml"], checks.Limits()), company, checks.Limits(),
                            intake_address=filing.DEFAULT_ADDRESS)
    assert (decision.outcome, decision.reason) == ("held", "sender_not_genuine")


def test_a_file_far_over_the_size_cap_is_not_opened(tmp_path):
    (tmp_path / "big.eml").write_bytes(eml() + b"x" * 5000)
    limits = checks.Limits(message_bytes=1000)
    item = source.items(tmp_path)[0]
    assert source.read(item, limits) is None


def test_only_eml_files_inside_the_folder_are_read(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "x.eml").write_bytes(eml())
    (tmp_path / "notes.txt").write_text("not mail", encoding="utf-8")
    (tmp_path / "script.eml.exe").write_bytes(b"MZ")
    assert [i.file for i in source.items(tmp_path)] == ["sub/x.eml"]
    with pytest.raises(source.FolderError):
        source.items(tmp_path / "missing")


# ------------------------------------------------------------------------------------------------ what it never uses

def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names |= {f"{node.module}.{alias.name}" for alias in node.names}
    return names


MAILBOX = INTAKE_CODE / "imap_source.py"   # MAIL-03: the one file that connects to a mailbox


@pytest.mark.parametrize("path", sorted(set(INTAKE_CODE.glob("*.py")) - {MAILBOX}) + [ROOT / "scripts/mail/ingest_folder.py",
                                                                    ROOT / "services/agents/actions/intake.py"],
                         ids=lambda p: p.name)
def test_intake_imports_no_mailbox_no_network_and_no_model(path):
    found = {name for name in _imports(path) for never in NEVER if name == never or name.startswith(never + ".")}
    assert not found, f"{path.name} imports {sorted(found)}"
    text = path.read_text(encoding="utf-8")
    for call in ("urlopen(", "IMAP4", "SMTP(", "create_connection(", ".fetch(", "requests.get("):
        assert call not in text


def test_the_mailbox_reader_reads_mail_and_has_no_other_network_and_no_model():
    found = {name for name in _imports(MAILBOX) for never in NEVER - {"imaplib", "ssl"}
             if name == never or name.startswith(never + ".")}
    assert not found
    text = MAILBOX.read_text(encoding="utf-8")
    for change in (".store(", ".copy(", ".expunge(", ".delete(", '"STORE"', '"MOVE"', '"COPY"', "SMTP("):
        assert change not in text


def test_the_body_reaches_no_model_and_no_log():
    """The body is stored (shortened) and shown to people; no intake code passes it anywhere else."""
    text = (INTAKE_CODE / "filing.py").read_text(encoding="utf-8")
    insert = text.split("def _insert_message", 1)[1].split("\ndef ", 1)[0]
    assert text.count("body_text") == insert.count("body_text") > 0   # only written into inbound_messages
    function = next(node for node in ast.walk(ast.parse(text))
                    if isinstance(node, ast.FunctionDef) and node.name == "plan_release")
    plan = ast.unparse(function.body[1:])   # the code after the docstring: what goes into the proposal
    for private in ("subject", "body_text", "from_address", "filename"):
        assert private not in plan
