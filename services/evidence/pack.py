"""Build, store and fetch evidence packs (EVD-01, docs/specs/EVD-01.md).

`create` runs the steps in this order:

1. `snapshot` reads everything the pack shows inside one REPEATABLE READ, READ ONLY transaction.
2. `draw_pages` fetches the originals that person may open, with no database connection held, and draws the boxes.
3. `build_pack` turns that input into the two files. It is a pure function: no clock, no random value, no model.
4. `persist_pack` writes one new row and its agent-log entries in one transaction. Rows are never changed.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from services.agents import ledger
from services.evidence import PackError, PackRefusal
from services.evidence.figures import read_figures
from services.evidence.marks import Box, MarkError, render_marked_page
from services.evidence.page import render_page
from services.evidence.templates import bank_reconciliation
from services.evidence.workbook import render_workbook

__all__ = ["Pack", "PackError", "PackRefusal", "build_pack", "canonical", "create", "draw_pages", "fetch_pack", "list_packs",
           "persist_pack", "snapshot"]

log = logging.getLogger(__name__)
TEMPLATES = {bank_reconciliation.KEY: bank_reconciliation}
ACTION = "evidence.build_pack"  # the log entry of a request with no agent action behind it
MAX_ROWS = 20_000  # statement lines and book entries together: a pack is held in memory while it is built
MAX_PAGES = 20  # source pages drawn in one pack; the rest are listed as not drawn


@dataclass(frozen=True)
class Pack:
    pdf: bytes
    workbook: bytes
    input_sha256: str
    workbook_sha256: str
    pdf_sha256: str


def _plain(value):
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"A {type(value).__name__} has no place in a pack.")


def canonical(value) -> bytes:
    """Stable JSON: sorted keys, and decimals, dates and ids as text."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=_plain, ensure_ascii=True).encode("ascii")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------------------------------------ 1. snapshot

def snapshot(connect, user, template: str, as_of: date, *, bank_account_ref=None, account_id=None, action_id=None):
    """(snapshot, stored paths), all read from the books as they stood at one moment."""
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snap, paths = TEMPLATES[template].collect(db, user, as_of, bank_account_ref=bank_account_ref,
                                                  account_id=account_id, action_id=action_id)
    if len(snap["statementLines"]) + len(snap["bookEntries"]) > MAX_ROWS:
        raise PackRefusal(422, "EVIDENCE_TOO_LARGE", f"A pack holds up to {MAX_ROWS:,} lines and entries. This one needs more.")
    return snap, paths


# ------------------------------------------------------------------------------------------------ 2. source pages

def draw_pages(snap, paths, read) -> list[dict]:
    """Every page that holds a stored box in a document the person may open, drawn or with the reason it is not.

    `paths` gives each document's stored file and `read(path)` its bytes. Over the limit, documents behind an
    exception come first, then pages with a low score.
    """
    exceptions = {entry["journalId"] for entry in snap["report"]["bookOnly"]}
    wanted = []
    for order, doc in enumerate(snap["documents"]):
        boxes: dict[int, list[Box]] = {}
        for figure in doc["figures"] if doc["visible"] else ():
            box = Box.stored(figure["box"], figure["pageSize"], low=bank_reconciliation.is_low(figure))
            if box and figure["page"]:
                boxes.setdefault(figure["page"], []).append(box)
        behind = any(link["journalId"] in exceptions for link in doc["journals"])
        wanted += [((not behind, not any(b.low for b in found), order, number), doc, number, found)
                   for number, found in boxes.items()]
    chosen = {(item[1]["id"], item[2]) for item in sorted(wanted, key=lambda item: item[0])[:MAX_PAGES]}
    pages: list[dict] = []
    held: tuple = (None, None, None)  # one original in memory at a time
    for _, doc, number, found in sorted(wanted, key=lambda item: item[0][2:]):
        status, image, data = "limit", None, None
        if (doc["id"], number) in chosen:
            if held[0] != doc["id"]:
                held = (doc["id"], *_original(doc, paths, read))
            status, data = held[1:]
            if data is not None:
                try:
                    status, image = "drawn", render_marked_page(data, number, found)
                except MarkError:
                    status = "unreadable"
        pages.append({"documentId": doc["id"], "page": number, "status": status, "image": image})
    return pages


def _original(doc, paths, read):
    """(status, bytes): the stored file, only when it is still the file that was read."""
    path = paths.get(doc["id"])
    if not path:
        return "unavailable", None
    try:
        data = read(path)
    except Exception:
        log.warning("EVIDENCE_ORIGINAL_UNAVAILABLE document=%s", doc["id"], exc_info=True)
        return "unavailable", None
    return ("read", data) if _sha256(data) == doc["sha256"] else ("changed", None)


def read_original(path: str) -> bytes:
    """A stored document's bytes, from the private bucket or the local document folder and nowhere else."""
    from database.object_storage.object_store import download, local_storage_root

    if path.startswith("s3://"):
        copy = download(path)
        try:
            return copy.read_bytes()
        finally:
            copy.unlink(missing_ok=True)
    stored = Path(path).resolve()
    if local_storage_root() not in stored.parents:
        raise FileNotFoundError("The file is outside the document folder.")
    return stored.read_bytes()


# ------------------------------------------------------------------------------------------------ 3. build

def build_pack(snap, pages) -> Pack:
    shown = [{key: item[key] for key in ("documentId", "page", "status")} for item in pages]
    input_hash = _sha256(canonical({"snapshot": snap, "pages": shown}))
    workbook = render_workbook(snap, pages, input_hash)
    workbook_hash = _sha256(workbook)
    pdf = render_page(snap, input_hash, workbook_hash)
    return Pack(pdf, workbook, input_hash, workbook_hash, _sha256(pdf))


# ------------------------------------------------------------------------------------------------ 4. store and fetch

COLUMNS = """id,template,bank_account_ref,ledger_account_id,period_start,period_end,version,input_sha256,workbook_sha256,
    pdf_sha256,document_ids,review_status,reviewer_name,reviewed_on,agent_key,action_id,built_by,created_at"""
FILES = {"workbook": "workbook", "page": "pdf"}


def persist_pack(db, user, snap, pack: Pack) -> dict:
    """One new row and its log entries, in the caller's transaction: all of it is kept, or none."""
    tenant, report, period = user["tenant_id"], snap["report"], snap["period"]
    ledger.lock(db, tenant)  # one writer per company, so versions follow each other
    key = (tenant, snap["template"], report["bankAccountRef"], report["account"]["accountId"], report["asOf"])
    version = db.execute("""SELECT COALESCE(MAX(version),0)+1 AS next FROM evidence_packs WHERE tenant_id=%s AND template=%s
        AND bank_account_ref=%s AND ledger_account_id=%s AND period_end=%s""", key).fetchone()["next"]
    pack_id, agent, review = uuid4(), snap["agent"], snap["review"]
    if agent:
        action_id = agent["actionId"]
    else:
        action_id = ledger.append_action(
            db, user, action=ACTION, effect_class="read", tier="tier1", subject=("evidence_pack", str(pack_id)),
            arguments={"template": snap["template"], "asOf": report["asOf"], "ledgerAccountId": key[3]})["id"]
        ledger.append_event(db, user, action_id=action_id, event_type="executed")
    row = db.execute(f"""INSERT INTO evidence_packs(id,tenant_id,template,bank_account_ref,ledger_account_id,period_end,
            period_start,version,input_sha256,workbook_sha256,pdf_sha256,workbook,pdf,document_ids,review_status,
            reviewer_name,reviewed_on,agent_key,action_id,built_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::uuid[],%s,%s,%s,%s,%s,%s) RETURNING {COLUMNS}""",
                     (pack_id, *key, period["startsOn"] if period else None, version, pack.input_sha256,
                      pack.workbook_sha256, pack.pdf_sha256, pack.workbook, pack.pdf,
                      [doc["id"] for doc in snap["documents"] if doc["visible"]], review["status"], review["reviewer"],
                      review["reviewedOn"], agent["key"] if agent else None, action_id, user["id"])).fetchone()
    ledger.append_event(db, user, action_id=action_id, event_type="pack_built", detail={
        "packId": pack_id, "template": snap["template"], "version": version, "inputSha256": pack.input_sha256,
        "workbookSha256": pack.workbook_sha256, "pdfSha256": pack.pdf_sha256})
    return row


def create(connect, user, *, template: str, as_of: date, bank_account_ref=None, account_id=None, action_id=None) -> dict:
    """Build a pack for `user` (whose `tenant_id` is the company) and store it. Returns the new row without the files."""
    snap, paths = snapshot(connect, user, template, as_of, bank_account_ref=bank_account_ref, account_id=account_id,
                           action_id=action_id)
    built = build_pack(snap, draw_pages(snap, paths, read_original))
    with connect() as db:
        return persist_pack(db, user, snap, built)


def list_packs(db, tenant_id, limit: int) -> list[dict]:
    return db.execute(f"SELECT {COLUMNS} FROM evidence_packs WHERE tenant_id=%s ORDER BY created_at DESC,version DESC LIMIT %s",
                      (tenant_id, limit)).fetchall()


def fetch_figures(connect, user, pack_id, figure: str | None, limit: int, offset: int) -> dict:
    """The stored pack's row with its `figures` and `entries`, for a person who may have the workbook itself. The file
    is read only when it is still the one that was stored, and with no connection held."""
    with connect() as db:
        row = fetch_pack(db, user, pack_id, "workbook")
        codes = db.execute("SELECT id::text AS id,document_code FROM documents WHERE tenant_id=%s AND id=ANY(%s)",
                           (user["tenant_id"], row["document_ids"])).fetchall()
    content = row.pop("workbook")
    if _sha256(content) != row["workbook_sha256"]:
        raise PackRefusal(409, "EVIDENCE_PACK_CHANGED",
                          "The stored workbook is not the one this pack was made with, so nothing from it is shown.")
    return {**row, **read_figures(content, {code["document_code"]: code["id"] for code in codes}, figure, limit, offset)}


def fetch_pack(db, user, pack_id, file: str | None = None) -> dict:
    """One of the company's packs, with `file` ("workbook" or "page") when asked for. The workbook shows source
    documents, so a person who may not open every one of them does not get it."""
    wanted = f",{FILES[file]}" if file else ""
    row = db.execute(f"SELECT {COLUMNS}{wanted} FROM evidence_packs WHERE tenant_id=%s AND id=%s",
                     (user["tenant_id"], pack_id), binary=True).fetchone()  # as text a file takes twice the memory
    if not row:
        raise PackRefusal(404, "EVIDENCE_PACK_NOT_FOUND", "Evidence pack not found.")
    if file == "workbook" and user["role"] == "accountant":
        ids = {str(i) for i in row["document_ids"]}
        if ids - bank_reconciliation.visible_documents(db, user, list(ids)):
            raise PackRefusal(403, "EVIDENCE_DOCUMENT_NOT_ALLOWED",
                              "This workbook shows documents you may not open. Build your own pack, or ask your admin.")
    return row
