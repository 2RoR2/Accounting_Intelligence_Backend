"""MAIL-02: the checks of plan 5.15, one pure function, one test per row of the table in each intake mode.

Hand-made messages (synthetic addresses on *.test). DATA-06's labelled set is test_intake_data06.py.
"""
from __future__ import annotations

import hashlib
import socket
from datetime import UTC, datetime

import pytest

from services.intake import checks
from services.intake.message import Attachment, ParsedMessage

ADDRESS = "intake@intake.test"
CODE = "a1b2c3d4e5f60718"
OTHER_CODE = "ffffffffffffffff"
STAFF = "amira.accounts@company.test"
SUPPLIER = "billing@supplier.test"
STRANGER = "someone@elsewhere.test"
PDF = b"%PDF-1.7\nSAMPLE bill\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"SAMPLE"
MODES = checks.MODES
LIMITS = checks.Limits()


def att(name="bill.pdf", data=PDF, content_type="application/pdf", *, inline=False, cid=None, position=1, size=None):
    return Attachment(position=position, filename=name, content_type=content_type, data=data,
                      size=len(data) if size is None else size, sha256=hashlib.sha256(data).hexdigest(),
                      inline=inline, content_id=cid)


def msg(*parts, sender=STAFF, sender_checks="pass", to=(f"intake+{CODE}@intake.test",), message_id="<m1@mail.test>",
        size=None, from_name="SAMPLE Sender"):
    parts = parts or (att(),)
    numbered = tuple(Attachment(**{**p.__dict__, "position": i}) for i, p in enumerate(parts, 1))
    return ParsedMessage(message_id=message_id, from_address=sender, from_name=from_name, recipients=tuple(to),
                         subject="Invoice", body_text="Please file.", attachments=numbered,
                         size_bytes=size if size is not None else 1000 + sum(p.size for p in parts),
                         raw_sha256="0" * 64, sender_checks=sender_checks, received_at=datetime(2026, 8, 3, tzinfo=UTC))


def company(mode, **facts):
    return checks.Company(intake_code=CODE, mode=mode, uploaders=frozenset({STAFF}),
                          suppliers=frozenset({SUPPLIER}), **facts)


def run(message, mode="staff_only", limits=LIMITS, **facts):
    return checks.check(message, company(mode, **facts), limits, intake_address=ADDRESS)


def outcomes(decision):
    return [(a.outcome, a.reason) for a in decision.attachments]


# ------------------------------------------------------------------------------------------------ row 1: the address

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("to", [
    (f"intake+{OTHER_CODE}@intake.test",),                       # another code
    ("intake@intake.test",),                                     # no plus-tag
    (f"intake+{CODE}@other.test",),                              # another domain
    (f"bills+{CODE}@intake.test",),                              # another mailbox
    (f"intake+{CODE}@intake.test", f"intake+{OTHER_CODE}@intake.test"),  # two companies
    ("intake+short@intake.test",),                               # not a code
])
def test_row1_an_address_of_no_company_is_not_processed_and_keeps_nothing(mode, to):
    decision = run(msg(to=to), mode)
    assert (decision.outcome, decision.reason) == ("not_processed", "unknown_address")
    assert decision.attachments == () and decision.sender_kind is None and decision.to_file == ()


@pytest.mark.parametrize("mode", MODES)
def test_row1_no_company_at_all_is_not_processed(mode):
    decision = checks.check(msg(), None, LIMITS, intake_address=ADDRESS)
    assert decision.outcome == "not_processed"


@pytest.mark.parametrize("mode", MODES)
def test_row1_the_tag_is_read_case_blind_and_from_cc(mode):
    decision = run(msg(to=("someone@company.test", f"INTAKE+{CODE.upper()}@Intake.Test".lower())), mode)
    assert decision.outcome == "filed"


# ------------------------------------------------------------------------------------------------ row 2: genuine

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("result", ["fail", "none"])
@pytest.mark.parametrize("sender", [STAFF, SUPPLIER, STRANGER])
def test_row2_a_sender_the_receiving_service_did_not_pass_is_held(mode, result, sender):
    decision = run(msg(att(), att("logo.png", PNG, "image/png", inline=True, cid="<l@x>"), sender=sender,
                       sender_checks=result), mode)
    assert (decision.outcome, decision.reason) == ("held", "sender_not_genuine")
    assert outcomes(decision) == [("held", "sender_not_genuine")] * 2  # a held message holds every part
    assert decision.to_file == ()


# ------------------------------------------------------------------------------------------------ row 3: allowed

EXPECTED_SENDER = {
    # sender: (staff_only, staff_and_known_suppliers)
    STAFF: ("filed", "filed"),
    SUPPLIER: ("held", "filed"),
    STRANGER: ("held", "held"),
    None: ("held", "held"),            # no From, or more than one
}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("sender", list(EXPECTED_SENDER))
def test_row3_the_sender_must_be_allowed_by_the_mode(mode, sender):
    decision = run(msg(sender=sender), mode)
    expected = EXPECTED_SENDER[sender][MODES.index(mode)]
    assert decision.outcome == expected
    if expected == "held":
        assert decision.reason == "sender_not_allowed" and outcomes(decision) == [("held", "sender_not_allowed")]
    assert decision.sender_kind == {STAFF: "staff", SUPPLIER: "supplier"}.get(sender, "other")


@pytest.mark.parametrize("mode", MODES)
def test_row3_the_display_name_is_never_read(mode):
    """A stranger's address under a staff member's or a supplier's name is still a stranger."""
    decision = run(msg(sender=STRANGER, from_name="Amira (Accounts)"), mode)
    assert (decision.outcome, decision.reason) == ("held", "sender_not_allowed")


@pytest.mark.parametrize("mode", MODES)
def test_row3_an_unknown_mode_is_the_narrow_one(mode):
    decision = checks.check(msg(sender=SUPPLIER), checks.Company(CODE, "everyone", frozenset({STAFF}),
                                                                 frozenset({SUPPLIER})), LIMITS, intake_address=ADDRESS)
    assert (decision.outcome, decision.mode) == ("held", "staff_only")


# ------------------------------------------------------------------------------------------------ row 4: documents

def allowed_sender(mode):
    return STAFF if mode == "staff_only" else SUPPLIER


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("part", [
    att("bill.zip", b"PK\x03\x04SAMPLE", "application/zip"),
    att("invoice-viewer.exe", b"MZSAMPLE", "application/octet-stream"),
    att("bill.pdf.exe", PDF, "application/pdf"),          # double extension: the last one counts
    att("bill.pdf", b"MZ not a pdf", "application/pdf"),   # the name says PDF, the bytes do not
    att("bill", PDF, "application/pdf"),                   # no extension
    att("sheet.xlsx", b"PK\x03\x04", "application/vnd.ms-excel"),  # an upload type, but not one 5.15 accepts
    att("notes.csv", b"a,b\n1,2\n", "text/csv"),
    att("empty.pdf", b"", "application/pdf"),
    att("forwarded.eml", b"From: x\r\n\r\nhi", "message/rfc822"),
])
def test_row4_an_attachment_that_is_not_a_document_is_refused(mode, part):
    decision = run(msg(part, sender=allowed_sender(mode)), mode)
    assert outcomes(decision) == [("refused", "not_a_document")]
    assert (decision.outcome, decision.reason) == ("refused", "not_a_document")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("name,data", [("bill.pdf", PDF), ("scan.PNG", PNG), ("r.jpg", b"\xff\xd8\xff\xe0x"),
                                       ("r.jpeg", b"\xff\xd8\xff\xe1x"), ("s.tif", b"II*\x00x"), ("s.tiff", b"MM\x00*x")])
def test_row4_pdf_png_jpg_and_tiff_are_documents(mode, name, data):
    decision = run(msg(att(name, data), sender=allowed_sender(mode)), mode)
    assert outcomes(decision) == [("filed", None)]


@pytest.mark.parametrize("mode", MODES)
def test_row4_a_refused_attachment_does_not_stop_the_others(mode):
    decision = run(msg(att("bill.pdf"), att("invoice-viewer.exe", b"MZ", "application/octet-stream"),
                       sender=allowed_sender(mode)), mode)
    assert outcomes(decision) == [("filed", None), ("refused", "not_a_document")]
    assert decision.outcome == "filed" and decision.to_file == (1,)


@pytest.mark.parametrize("mode", MODES)
def test_row4_a_small_inline_layout_image_is_skipped_and_a_large_one_is_read(mode):
    logo = att("logo.png", PNG, "image/png", inline=True, cid="<logo@mail.test>")
    photo = att("photo.png", PNG + b"x" * (LIMITS.layout_image_bytes + 1), "image/png", inline=True, cid="<p@mail.test>")
    attached = att("logo2.png", PNG, "image/png")   # a small image sent as an attachment is a document
    decision = run(msg(att(), logo, photo, attached, sender=allowed_sender(mode)), mode)
    assert outcomes(decision) == [("filed", None), ("skipped", "layout_image"), ("filed", None), ("filed", None)]


@pytest.mark.parametrize("mode", MODES)
def test_row4_a_message_over_the_size_cap_is_not_read(mode):
    decision = run(msg(att(), att("b.pdf", PDF + b"2"), sender=allowed_sender(mode),
                       size=LIMITS.message_bytes + 1), mode)
    assert outcomes(decision) == [("refused", "too_large")] * 2
    assert (decision.outcome, decision.reason) == ("refused", "too_large")


@pytest.mark.parametrize("mode", MODES)
def test_row4_a_file_over_the_upload_limit_is_refused(mode):
    limits = checks.Limits(file_bytes=10, message_bytes=10_000)
    decision = run(msg(att("big.pdf", PDF + b"x" * 20), att("ok.pdf", b"%PDF-1"), sender=allowed_sender(mode)),
                   mode, limits=limits)
    assert outcomes(decision) == [("refused", "too_large"), ("filed", None)]


# ------------------------------------------------------------------------------------------------ row 5: repeats

@pytest.mark.parametrize("mode", MODES)
def test_row5_a_message_id_seen_before_is_a_duplicate_and_files_nothing(mode):
    decision = run(msg(att(), sender=allowed_sender(mode)), mode, seen_message_ids=frozenset({"<m1@mail.test>"}))
    assert (decision.outcome, decision.reason) == ("duplicate", "same_message")
    assert outcomes(decision) == [("duplicate", "same_message")] and decision.to_file == ()


@pytest.mark.parametrize("mode", MODES)
def test_row5_a_file_the_company_has_is_a_duplicate(mode):
    known = hashlib.sha256(PDF).hexdigest()
    decision = run(msg(att(), att("new.pdf", PDF + b"new"), sender=allowed_sender(mode)), mode,
                   filed_hashes=frozenset({known}))
    assert outcomes(decision) == [("duplicate", "same_file"), ("filed", None)]
    alone = run(msg(att(), sender=allowed_sender(mode)), mode, filed_hashes=frozenset({known}))
    assert (alone.outcome, alone.reason) == ("duplicate", "same_file")


@pytest.mark.parametrize("mode", MODES)
def test_row5_the_same_file_twice_in_one_message_is_filed_once(mode):
    decision = run(msg(att("a.pdf"), att("b.pdf"), sender=allowed_sender(mode)), mode)
    assert outcomes(decision) == [("filed", None), ("duplicate", "same_file")]


@pytest.mark.parametrize("mode", MODES)
def test_row5_the_repeat_is_checked_after_the_sender(mode):
    """A copy held for its sender was not read: the next copy is checked again, not called a duplicate."""
    held = run(msg(sender=STRANGER), mode, seen_message_ids=frozenset({"<m1@mail.test>"}))
    assert (held.outcome, held.reason) == ("held", "sender_not_allowed")
    assert not checks.was_read(held)
    first = run(msg(sender=allowed_sender(mode)), mode)
    assert checks.was_read(first)
    after = checks.remember(company(mode), msg(sender=allowed_sender(mode)), first)
    assert "<m1@mail.test>" in after.seen_message_ids and hashlib.sha256(PDF).hexdigest() in after.filed_hashes


# ------------------------------------------------------------------------------------------------ row 6: caps

def docs(n):
    return [att(f"bill-{i}.pdf", PDF + str(i).encode()) for i in range(n)]


@pytest.mark.parametrize("mode", MODES)
def test_row6_more_than_ten_attachments_holds_the_message(mode):
    decision = run(msg(*docs(11), sender=allowed_sender(mode)), mode)
    assert (decision.outcome, decision.reason) == ("held", "attachment_cap")
    assert set(outcomes(decision)) == {("held", "attachment_cap")} and decision.to_file == ()
    ten = run(msg(*docs(10), att("logo.png", PNG, "image/png", inline=True, cid="<l@x>"), sender=allowed_sender(mode)),
              mode)
    assert ten.outcome == "filed" and len(ten.to_file) == 10   # a layout image is not an attachment


@pytest.mark.parametrize("mode", MODES)
def test_row6_more_than_twenty_documents_a_day_holds_the_message(mode):
    over = run(msg(*docs(2), sender=allowed_sender(mode)), mode, filed_today=19)
    assert (over.outcome, over.reason) == ("held", "daily_cap") and over.to_file == ()
    under = run(msg(*docs(1), sender=allowed_sender(mode)), mode, filed_today=19)
    assert under.outcome == "filed"
    refused_only = run(msg(att("x.exe", b"MZ"), sender=allowed_sender(mode)), mode, filed_today=20)
    assert refused_only.outcome == "refused"   # nothing to file: the cap is not reached


def test_caps_come_from_settings():
    limits = checks.limits_from_env({"MAIL_INTAKE_DAILY_DOCUMENTS": "5", "MAIL_INTAKE_ATTACHMENTS_PER_MESSAGE": "3",
                                     "MAIL_INTAKE_MESSAGE_BYTES": "nonsense"})
    assert (limits.daily_documents, limits.attachments_per_message) == (5, 3)
    assert limits.message_bytes == checks.Limits().message_bytes and limits.file_bytes == 20 * 1024 * 1024
    assert checks.limits_from_env({"MAIL_INTAKE_DAILY_DOCUMENTS": "0"}).daily_documents == 20


# ------------------------------------------------------------------------------------------------ order and purity

@pytest.mark.parametrize("mode", MODES)
def test_the_checks_run_in_the_table_order(mode):
    # genuine before allowed, allowed before the repeat, the repeat before the attachments and caps
    assert run(msg(sender=STRANGER, sender_checks="fail"), mode).reason == "sender_not_genuine"
    assert run(msg(sender=STRANGER), mode, seen_message_ids=frozenset({"<m1@mail.test>"})).reason == "sender_not_allowed"
    assert run(msg(*docs(11), sender=allowed_sender(mode)), mode,
               seen_message_ids=frozenset({"<m1@mail.test>"})).reason == "same_message"


def test_the_checks_are_pure(monkeypatch):
    """No network, no file, no clock: the same input gives the same decision."""
    def refuse(*_args, **_kwargs):
        raise AssertionError("the checks touched the outside world")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr("builtins.open", refuse)
    message = msg(att(), att("x.exe", b"MZ"), att("logo.png", PNG, "image/png", inline=True, cid="<l@x>"))
    first = run(message)
    assert all(run(message) == first for _ in range(3))


def test_the_mode_is_staff_only_by_default():
    assert checks.Company(CODE).mode == "staff_only" == checks.DEFAULT_MODE
