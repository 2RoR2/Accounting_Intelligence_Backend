"""EVD-01: assembling a pack: hashes, which source pages are drawn, and what happens to an original that is gone."""
from __future__ import annotations

import hashlib
import socket
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from evidence_sample import BARE, BILL, HIDDEN, picture, snapshot

from services.evidence import pack
from services.routes.erp.pdf import PdfCanvas

ROOT = Path(__file__).resolve().parents[3]


def _pdf():
    canvas = PdfCanvas()
    canvas.new_page()
    return canvas.to_bytes()


def _with_file(data):
    snap = snapshot()
    snap["documents"][0]["sha256"] = hashlib.sha256(data).hexdigest()
    return snap


def test_a_pack_carries_the_hashes_of_its_own_files():
    built = pack.build_pack(snapshot(), [])
    assert built.workbook_sha256 == hashlib.sha256(built.workbook).hexdigest()
    assert built.pdf_sha256 == hashlib.sha256(built.pdf).hexdigest()
    assert built.workbook_sha256.encode() in built.pdf and built.input_sha256.encode() in built.pdf


def test_the_same_snapshot_gives_the_same_pack_and_a_changed_one_a_different_hash():
    data = _pdf()
    snap = _with_file(data)
    first, second = (pack.build_pack(snap, pack.draw_pages(snap, {BILL: "x"}, lambda path: data)) for _ in range(2))
    assert first == second
    snap["bookEntries"][0]["description"] = "Opening balance, edited"
    assert pack.build_pack(snap, []).input_sha256 != first.input_sha256


def test_a_page_that_could_not_be_drawn_changes_the_input_hash():
    data = _pdf()
    snap = _with_file(data)
    drawn = pack.build_pack(snap, pack.draw_pages(snap, {BILL: "x"}, lambda path: data))
    missing = pack.build_pack(snap, pack.draw_pages(snap, {}, lambda path: data))
    assert drawn.input_sha256 != missing.input_sha256


def test_only_documents_the_person_may_open_are_fetched():
    data, asked = _pdf(), []
    snap = _with_file(data)

    def read(path):
        asked.append(path)
        return data

    pages = pack.draw_pages(snap, {BILL: "bill", HIDDEN: "hidden", BARE: "bare"}, read)
    assert asked == ["bill"]  # hidden may not be opened; bare has no stored box; one fetch for the bill's two pages
    assert [(p["documentId"], p["page"], p["status"]) for p in pages] == [(BILL, 1, "drawn"), (BILL, 2, "drawn")]


def test_an_original_that_is_gone_or_changed_is_not_drawn():
    snap = _with_file(_pdf())

    def gone(path):
        raise OSError("no such file")

    assert {p["status"] for p in pack.draw_pages(snap, {BILL: "x"}, gone)} == {"unavailable"}
    assert {p["status"] for p in pack.draw_pages(snap, {BILL: "x"}, lambda path: picture())} == {"changed"}
    assert {p["status"] for p in pack.draw_pages(_with_file(b"junk"), {BILL: "x"}, lambda path: b"junk")} == {"unreadable"}


def test_over_the_limit_the_exceptions_and_low_scores_are_drawn_first(monkeypatch):
    data = picture()
    snap = _with_file(data)
    plain = {**snap["documents"][0], "id": "00000000-0000-4000-8000-000000000001", "journals": [],
             "figures": [{**snap["documents"][0]["figures"][0]}]}
    snap["documents"] = [plain, snap["documents"][0]]
    monkeypatch.setattr(pack, "MAX_PAGES", 1)
    pages = pack.draw_pages(snap, {plain["id"]: "a", BILL: "b"}, lambda path: data)
    assert {(p["documentId"], p["page"]): p["status"] for p in pages} == {
        (BILL, 1): "drawn", (BILL, 2): "limit", (plain["id"], 1): "limit"}


def test_building_a_pack_opens_no_connection_and_loads_no_model_client(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a pack must not reach the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    data = _pdf()
    snap = _with_file(data)
    pack.build_pack(snap, pack.draw_pages(snap, {BILL: "x"}, lambda path: data))
    code = ("import sys, services.evidence.pack, services.evidence.page, services.evidence.workbook, services.evidence.marks\n"
            "print([m for m in sys.modules if m.startswith(('services.extraction.ai', 'google', 'openai', 'anthropic', 'groq'))])")
    loaded = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)
    assert loaded.stdout.strip() == "[]", loaded.stderr


def test_the_canonical_form_does_not_depend_on_key_order():
    assert pack.canonical({"b": date(2026, 1, 2), "a": 1}) == pack.canonical({"a": 1, "b": date(2026, 1, 2)})
    with pytest.raises(TypeError):
        pack.canonical({"a": object()})
