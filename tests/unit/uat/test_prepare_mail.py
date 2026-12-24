"""UAT-01: the email scenarios' messages get the loaded company's own intake code. No database, nothing is sent."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.uat import prepare_mail

WORLD = {"co1": "a" * 16, "co2": "b" * 16, "co4": "c" * 16, "co5": "d" * 16}
NEW = {company: digit * 16 for company, digit in zip(WORLD, "1234", strict=True)}
FILES = ("co1/002-x.eml", "co2/003-x.eml", "co5/001-x.eml", "co4/002-x.eml", "co4/004-x.eml", "co4/001-x.eml")


@pytest.fixture()
def mail(tmp_path, monkeypatch):
    # pytest's temporary folder can sit inside the checkout, so the test names its own "repository"
    monkeypatch.setattr(prepare_mail, "ROOT", tmp_path / "repo")
    messages = []
    for name in FILES:
        company = name.split("/")[0]
        path = tmp_path / "mail" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"To: intake+{WORLD[company]}@intake.world.test\r\n\r\nSAMPLE\r\n".encode())
        messages.append({"file": name, "company": company, "sender_checks": "pass",
                         "received_at": "2026-09-03T09:00:00+08:00"})
    truth = {"intake": [{"company": c, "intake_code": code} for c, code in WORLD.items()], "messages": messages}
    (tmp_path / "mail" / prepare_mail.TRUTH).write_text(json.dumps(truth), encoding="utf-8")
    return tmp_path / "mail"


def test_each_scenario_gets_its_messages_with_the_companys_own_code(mail, tmp_path):
    codes = prepare_mail.parse_addresses(f"{c}=intake+{code}@intake.world.test" for c, code in NEW.items())
    assert codes == NEW
    written = prepare_mail.prepare(mail, tmp_path / "out", codes)
    assert {name: len(files) for name, files in written.items()} == {"E1": 1, "E2": 2, "E3": 1, "E4": 1, "E5": 1}
    held = tmp_path / "out" / "E2" / "co2-003-x.eml"
    assert f"intake+{NEW['co2']}@".encode() in held.read_bytes()
    assert WORLD["co2"].encode() not in held.read_bytes()
    label = json.loads(Path(f"{held}.json").read_text(encoding="utf-8"))
    assert label == {"sender_checks": "pass", "received_at": "2026-09-03T09:00:00+08:00"}


def test_a_missing_address_and_a_bad_one_are_refused_before_anything_is_written(mail, tmp_path):
    with pytest.raises(prepare_mail.PrepareError, match="No address given for co5"):
        prepare_mail.prepare(mail, tmp_path / "out", {c: NEW[c] for c in ("co1", "co2", "co4")})
    assert not (tmp_path / "out").exists()
    with pytest.raises(prepare_mail.PrepareError, match="company=address"):
        prepare_mail.parse_addresses(["co1=someone"])


def test_the_output_folder_may_not_be_inside_the_repository(mail):
    with pytest.raises(prepare_mail.PrepareError, match="outside the repository"):
        prepare_mail.prepare(mail, prepare_mail.ROOT / "docs" / "uat" / "mail", NEW)
    assert not prepare_mail.ROOT.exists()
