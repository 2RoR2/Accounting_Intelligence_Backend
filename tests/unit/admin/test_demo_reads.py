"""DATA-08 without a database: the committed bundle, the capture with a scripted model, and what is refused."""
import json
from argparse import Namespace
from pathlib import Path

import pytest

from services.admin import demo_reads, world_seed
from services.admin.demo_company import SeedError
from tests.integration.demo_reads_script import BILL, SECOND_BILL, install

pytestmark = pytest.mark.runtime_defaults
REMOTE = {"APP_ENV": "production", "DATABASE_URL": "postgresql://u:p@db.example.net:5432/uat_world", "S3_BUCKET": ""}


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    folder = tmp_path_factory.mktemp("bundle")
    demo_reads.write_sources(folder)
    return folder


@pytest.fixture
def folder(drawn, tmp_path):
    import shutil
    return Path(shutil.copytree(drawn, tmp_path / "bundle"))


def edit(folder, change):
    path = folder / "manifest.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    change(body)
    path.write_bytes(demo_reads._json(body))


def save(folder, only=(BILL,)):
    return demo_reads.save_reads(folder, only=list(only), reader=demo_reads.SCRIPTED)


def load_args(folder, **changes):
    return Namespace(**{"command": "load-demo-reads", "bundle": folder, "apply": True, "allow_remote": False,
                        "database": None, **changes})


def never(*args, **kwargs):
    raise AssertionError("must not be reached")


# ---------------------------------------------------------------- the committed bundle
def test_the_committed_bundle_is_whole_and_never_passes_a_script_off_as_a_reading():
    bundle = demo_reads.read_bundle()
    assert len(bundle.items) == 12 and not bundle.scripted
    body = json.loads((demo_reads.BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    assert body["captured"] == len(bundle.captured) and "SAMPLE" in body["notice"]
    if not bundle.captured:
        assert "NO captured readings" in body["statement"]
        assert not list(demo_reads.BUNDLE.glob("reads/*"))


def test_a_bundle_without_readings_is_refused_before_a_database_is_opened(folder):
    with pytest.raises(SeedError, match="NO captured readings.*Nothing was loaded"):
        demo_reads.load_reads(never, folder)


def test_the_documents_are_july_bills_from_known_suppliers_and_clash_with_no_world_number():
    _world, book, chosen = world_seed.build("demo", codes=["co1"])
    books = chosen[0]
    documents = demo_reads.demo_documents(books)
    taken = {doc.number for doc in [*books.documents, *book.staged_documents("co1")]}
    assert len({doc.item_id for doc in documents}) == len({doc.number for doc in documents}) == 12
    assert not taken & {doc.number for doc in documents}
    assert {doc.contact for doc in documents} <= {c.slot for c in books.contacts if c.role == "supplier"}
    assert {doc.issued[:7] for doc in documents} == {book.upload_month} == {demo_reads.MONTH}


# ---------------------------------------------------------------- capture
def test_capture_reads_each_document_once_and_keeps_its_evidence_and_reader(folder, monkeypatch):
    model = install(monkeypatch)
    save(folder, (BILL, SECOND_BILL))
    save(folder, (BILL, SECOND_BILL))   # already read: nothing is asked again
    assert model.requests == 2
    bundle = demo_reads.read_bundle(folder)
    assert [item.item for item in bundle.captured] == [BILL, SECOND_BILL] and bundle.scripted
    assert bundle.statement() == demo_reads.SOME_READS
    for item in bundle.captured:
        total = item.result["fields"]["total_amount"]
        assert total["value"] == item.printed["total"] and total["model_name"] == model.model
        assert total["evidence"][0]["page"] == 1 and total["evidence"][0]["bbox"]
        assert item.result["provenance"]["source_sha256"] == item.sha256
    assert not list(folder.rglob("*private*"))


def test_capture_refuses_when_the_reader_would_call_no_model(folder, monkeypatch):
    monkeypatch.setenv("AI_EXTRACTION", "off")
    with pytest.raises(SeedError, match="Nothing was read"):
        save(folder)
    assert not demo_reads.read_bundle(folder).captured


@pytest.mark.parametrize("change, reason", [
    (lambda answer: answer["fields"].pop("total_amount"), "total was not read"),
    (lambda answer: answer["fields"].update(total_amount={"value": "9999.99", "raw": "9999.99"}), "total"),
    (lambda answer: answer.update(document_type="unknown"), "document type"),
])
def test_a_reading_that_is_not_right_is_reported_and_not_kept(folder, monkeypatch, change, reason):
    install(monkeypatch, change)
    save(folder)
    item = demo_reads.read_bundle(folder).items[0]
    assert item.read is None and reason in "; ".join(item.problems)
    assert not (folder / "reads" / f"{BILL}.json").exists()


def test_a_provider_failure_leaves_the_document_without_a_reading(folder, monkeypatch):
    from services.extraction.ai import text_llm
    model = install(monkeypatch)

    def down(*args, **kwargs):
        raise text_llm.TextModelError("AI_UNREACHABLE")
    monkeypatch.setattr(model, "complete_json", down)
    save(folder)
    item = demo_reads.read_bundle(folder).items[0]
    assert item.read is None and "gave no answer (AI_UNREACHABLE)" in item.problems[0]


def test_new_sources_never_discard_captured_readings(folder, monkeypatch):
    install(monkeypatch)
    save(folder)
    with pytest.raises(SeedError, match="would discard them"):
        demo_reads.write_sources(folder)


def test_a_scripted_bundle_is_not_loaded_by_the_command(folder, monkeypatch):
    install(monkeypatch)
    save(folder)
    with pytest.raises(SeedError, match="test script"):
        demo_reads.load_reads(never, folder)


# ---------------------------------------------------------------- a damaged bundle
def test_a_changed_source_is_refused(folder):
    source = folder / demo_reads.read_bundle(folder).items[0].source
    source.write_bytes(source.read_bytes() + b" ")
    with pytest.raises(SeedError, match="SHA-256 differs"):
        demo_reads.read_bundle(folder)


@pytest.mark.parametrize("change, reason", [
    (lambda body: body.update(documents=[]), "with documents"),
    (lambda body: body.update(format="other"), "manifest"),
    (lambda body: body.update(captured=12, statement=demo_reads.ALL_READS), "truthfully"),
    (lambda body: body["documents"][0].pop("sha256"), "malformed"),
    (lambda body: body["documents"][0].update(source="../outside.pdf"), "outside its folder"),
    (lambda body: body["documents"].append(body["documents"][0]), "twice"),
])
def test_a_manifest_that_is_wrong_is_refused(folder, change, reason):
    edit(folder, change)
    with pytest.raises(SeedError, match=reason):
        demo_reads.read_bundle(folder)


@pytest.mark.parametrize("damage, reason", [
    (lambda cell: cell["evidence"][0].pop("bbox"), "no region"),
    (lambda cell: cell["evidence"][0]["bbox"].update(r=99999), "no region"),
    (lambda cell: cell.update(evidence=[]), "not verified"),
    (lambda cell: cell.update(model_name=None, model_version=None), "which reader"),
    (lambda cell: cell.update(value=float(cell["value"])), "field contract"),
    (lambda cell: cell.update(value="1.00"), "but the page prints"),
])
def test_a_damaged_reading_is_refused_even_with_a_matching_hash(folder, monkeypatch, damage, reason):
    install(monkeypatch)
    item = save(folder).items[0]
    damage(item.result["fields"]["total_amount"])
    data = demo_reads._json(item.result)
    (folder / item.read["file"]).write_bytes(data)
    edit(folder, lambda body: body["documents"][0]["read"].update(sha256=demo_reads.digest(data)))
    with pytest.raises(SeedError, match=reason):
        demo_reads.read_bundle(folder)


# ---------------------------------------------------------------- where it may load
@pytest.mark.parametrize("flags", [{}, {"allow_remote": True}, {"database": "uat_world"},
                                   {"allow_remote": True, "database": "another"}])
def test_a_remote_database_is_refused_before_it_is_opened(folder, monkeypatch, capsys, flags):
    for key, value in REMOTE.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(demo_reads, "load_reads", never)
    assert demo_reads.run(load_args(folder, **flags)) == 2
    assert "Nothing was done" in capsys.readouterr().out


def test_a_remote_address_override_is_refused(folder, monkeypatch, capsys):
    for key, value in {**REMOTE, "PGHOST": "other.example.net"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(demo_reads, "load_reads", never)
    assert demo_reads.run(load_args(folder, allow_remote=True, database="uat_world")) == 2
    assert "overridden" in capsys.readouterr().out


def test_both_flags_reach_the_load_as_a_remote_one(folder, monkeypatch):
    import main
    for key, value in REMOTE.items():
        monkeypatch.setenv(key, value)
    seen = {}
    monkeypatch.setattr(main, "check_schema_compatibility", lambda: None)
    monkeypatch.setattr(demo_reads, "load_reads", lambda connect, bundle, *, local: seen.update(local=local) or {
        "documents": {}, "company": "co1", "requests": 0, "connections": 0, "without_reading": []})
    assert demo_reads.run(load_args(folder, allow_remote=True, database="uat_world")) == 0
    assert seen == {"local": False}


def test_dry_runs_write_and_ask_nothing(folder, monkeypatch, capsys):
    model = install(monkeypatch)
    before = (folder / "manifest.json").read_bytes()
    assert demo_reads.run(load_args(folder, apply=False)) == 0
    assert demo_reads.run(Namespace(command="save-demo-reads", bundle=folder, only=None, sources=False, apply=False)) == 0
    printed = capsys.readouterr().out
    assert "To read: 12" in printed and "scripted-test-model" in printed and "nothing was written" in printed
    assert model.requests == 0 and (folder / "manifest.json").read_bytes() == before
