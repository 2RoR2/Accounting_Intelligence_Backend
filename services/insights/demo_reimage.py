"""Replace the stored images of AI and close demo cases that are already seeded, without touching anything else.

Used by scripts/reimage_demo_cases.py. For each case (services/insights/demo_cases.py BILLS with the AIDEMO- marker
and services/close/demo_cases.py BILLS with CLOSEDEMO-) it finds the KNT document by its exact file name, renders the
case again with services/insights/demo_documents.py, and, when the bytes differ, writes them over the stored file
(object storage when the row points at s3://, otherwise the local document store) and sets file_size_bytes and
file_hash_sha256 on the same row. Nothing else changes: not the file name, storage path, MIME type, status, read values,
line items, records, reviews or audit rows.

The database row is updated inside a transaction and the file is written before it commits, so a failed write leaves
the row as it was. A row whose hash changed after it was read is skipped (someone else replaced it).
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

MIME = 'image/jpeg'
FILE_FIELDS = ('file_size_bytes', 'file_hash_sha256')


@dataclass
class Item:
    filename: str
    document_id: str | None = None
    storage_path: str = ''
    old_size: int | None = None
    old_hash: str = ''
    data: bytes = b''
    status: str = ''  # replace | up to date | missing | not a JPEG | storage unavailable

    @property
    def new_hash(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def line(self) -> str:
        if self.status != 'replace':
            return f'  {self.filename}: {self.status}'
        return (f'  {self.filename} ({self.document_id}): {self.old_size} bytes {self.old_hash[:12]} -> '
                f'{len(self.data)} bytes {self.new_hash[:12]}')


def cases():
    """(file name, bill) for every seeded demo case, in seeding order."""
    from services.close import demo_cases as close_cases
    from services.insights import demo_cases as ai_cases

    return [(f'{marker}{bill.key}-{bill.number}.jpg', bill)
            for marker, bills in ((ai_cases.MARKER, ai_cases.BILLS), (close_cases.MARKER, close_cases.BILLS))
            for bill in bills]


def _storage_problem(storage_path: str) -> str:
    """Why this run cannot write the stored file ('' when it can)."""
    from database.object_storage import object_store

    if storage_path.startswith('s3://'):
        bucket = storage_path[5:].split('/', 1)[0]
        if not object_store.enabled() or os.environ.get('S3_BUCKET') != bucket:
            return 'storage unavailable (the file is in object storage that this run is not configured for)'
        return ''
    root = object_store.local_storage_root()
    path = Path(storage_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return 'storage unavailable (the file is not in this machine\'s document store)'
    return ''


def plan(db, tenant_id) -> list[Item]:
    from services.insights.demo_documents import render_bill

    items = []
    for filename, bill in cases():
        rows = db.execute("""SELECT id,storage_path,mime_type,file_size_bytes,file_hash_sha256 FROM documents
            WHERE tenant_id=%s AND original_filename=%s ORDER BY uploaded_at,id""", (tenant_id, filename)).fetchall()
        if not rows:
            items.append(Item(filename, status='missing (not seeded in this company)'))
            continue
        data = render_bill(bill)
        for row in rows:
            item = Item(filename, str(row['id']), str(row['storage_path'] or ''), row['file_size_bytes'],
                        row['file_hash_sha256'] or '', data)
            if row['mime_type'] != MIME:
                item.status = f'skipped (stored as {row["mime_type"]}, not {MIME})'
            elif item.old_hash == item.new_hash:
                item.status = 'up to date'
            else:
                item.status = _storage_problem(item.storage_path) or 'replace'
            items.append(item)
    return items


def write_file(storage_path: str, data: bytes):
    from database.object_storage import object_store

    if storage_path.startswith('s3://'):
        key = storage_path[5:].split('/', 1)[1]
        object_store.put_bytes(key, data, MIME)
        return
    root = object_store.local_storage_root()
    path = Path(storage_path).resolve()
    if not path.is_relative_to(root):
        raise ValueError('The stored file is outside the document store.')
    path.write_bytes(data)


def apply(connect, items: list[Item], write=write_file) -> int:
    """Replace each planned file and its two file fields; returns how many were replaced."""
    done = 0
    for item in items:
        if item.status != 'replace':
            continue
        with connect() as db:
            updated = db.execute("""UPDATE documents SET file_size_bytes=%s, file_hash_sha256=%s
                WHERE id=%s AND file_hash_sha256 IS NOT DISTINCT FROM %s AND mime_type=%s RETURNING id""",
                                 (len(item.data), item.new_hash, item.document_id, item.old_hash or None,
                                  MIME)).fetchone()
            if not updated:
                item.status = 'skipped (changed since it was read)'
                continue
            write(item.storage_path, item.data)  # an error here rolls the row back
        item.status = 'replaced'
        done += 1
    return done


def run(connect, *, apply_changes: bool = False, out=print, write=write_file) -> list[Item]:
    from services.insights.demo_cases import company_and_users

    with connect() as db:
        tenant, _ = company_and_users(db)  # DemoError when KNT or its users are missing
        items = plan(db, tenant['id'])
    replace = [item for item in items if item.status == 'replace']
    out(f'{len(items)} demo case documents checked; {len(replace)} to replace.')
    for item in items:
        out(item.line())
    if not apply_changes:
        out('Dry run: nothing written. Pass --apply to replace these files.')
        return items
    count = apply(connect, items, write)
    for item in items:
        if item.status.startswith('skipped (changed'):
            out(item.line())
    out(f'Replaced {count} file(s); only file_size_bytes and file_hash_sha256 changed on those rows.')
    return items
