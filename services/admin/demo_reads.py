"""DATA-08: a demo company whose documents carry saved readings.

    manage.py save-demo-reads                     # the plan: which documents, which model, how many requests
    manage.py save-demo-reads --sources           # draw the source documents and an empty bundle (no model)
    manage.py save-demo-reads --apply             # read each document once with the real reader: CALLS A MODEL
    manage.py load-demo-reads                     # what the bundle holds, and whether this database may be used
    manage.py load-demo-reads --apply             # store the saved readings in the bundle's company (no model)

A bundle is a folder: ``manifest.json``, ``sources/`` (generated SAMPLE documents) and ``reads/`` (the reader's
public result for each document, with its page evidence and reader names). Only ``save-demo-reads --apply`` calls
a model, and a person runs it once. Loading inserts the saved results as they are, marked ``"evidence":
"replay"``, with no extraction job. Nothing here writes a reading that the reader did not give: a document without
one stays without one, and a bundle that holds none says so and is refused by the load.

From a test: ``read_bundle(folder)``, then ``load_reads(connect, folder)``, or ``insert_read`` for one document.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from services.admin import world_seed
from services.admin.demo_company import SeedError

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / 'ai' / 'synthetic' / 'demo_reads'
FORMAT = 'demo-reads/1'
COMPANY, SIZE, MONTH = 'co1', 'demo', '2026-07'
HOSTED, SCRIPTED = 'hosted', 'scripted_test'   # who answered: the configured reader, or a test's stand-in
KINDS = ('invoice', 'bill', 'receipt')
MIME = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg'}
NO_READS = ('This bundle holds NO captured readings. The source documents are ready; nobody has run the reader on '
            'them yet. Run save-demo-reads --apply to capture the readings (it calls a model).')
SOME_READS = 'Some documents have no captured reading; each one says why under "problems".'
ALL_READS = 'Every document has a captured reading.'
# The story: one more month from suppliers the company already pays. Only documents that can show fully verified
# without a person are here: a bill that prints no tax waits for an accountant (rule TAX-STATUS), and the reader
# cannot find a supplier name that a receipt prints over two rows.
SUPPLIERS = ('co1-sup-006', 'co1-sup-008', 'co1-sup-009', 'co1-sup-011', 'co1-sup-012', 'co1-sup-003',
             'co1-sup-004', 'co1-sup-003', 'co1-sup-004', 'co1-sup-003', 'co1-sup-004', 'co1-sup-003')


# --------------------------------------------------------------------------- the bundle
@dataclass
class Item:
    """One document of the bundle. ``printed`` is what its page prints; ``read`` is None until it is captured."""
    item: str
    source: str
    sha256: str
    printed: dict
    read: dict | None = None
    problems: list[str] = field(default_factory=list)
    data: bytes = b''
    result: dict | None = None

    def entry(self) -> dict:
        return {'item': self.item, 'source': self.source, 'sha256': self.sha256, 'printed': self.printed,
                'read': self.read, 'problems': self.problems}


@dataclass
class Bundle:
    folder: Path
    name: str
    company: str
    size: str
    seed: int
    items: list[Item]

    @property
    def captured(self) -> list[Item]:
        return [item for item in self.items if item.read]

    @property
    def scripted(self) -> bool:
        return any(item.read['reader'] != HOSTED for item in self.items if item.read)

    def statement(self) -> str:
        if not self.captured:
            return NO_READS
        return ALL_READS if len(self.captured) == len(self.items) else SOME_READS


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(value) -> bytes:
    return (json.dumps(value, indent=1, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8')


def write_manifest(bundle: Bundle) -> None:
    """Written whole, then moved into place, so an interrupted capture leaves the last complete manifest."""
    body = {'notice': world_seed.NOTICE, 'format': FORMAT, 'bundle': bundle.name, 'company': bundle.company,
            'size': bundle.size, 'seed': bundle.seed, 'captured': len(bundle.captured),
            'statement': bundle.statement(), 'documents': [item.entry() for item in bundle.items]}
    draft = bundle.folder / 'manifest.json.tmp'
    draft.write_bytes(_json(body))
    draft.replace(bundle.folder / 'manifest.json')


def _inside(folder: Path, name) -> Path:
    path = (folder / name).resolve() if isinstance(name, str) and name else folder
    if path == folder or not path.is_relative_to(folder):
        raise SeedError(f'The bundle names a file outside its folder: {name!r}.')
    return path


def _file(folder: Path, name, sha256) -> bytes:
    path = _inside(folder, name)
    if not path.is_file():
        raise SeedError(f'The bundle has no file {name}.')
    data = path.read_bytes()
    if digest(data) != sha256:
        raise SeedError(f'{name} is not the file the manifest describes (its SHA-256 differs).')
    return data


def read_bundle(folder: Path = BUNDLE) -> Bundle:
    """The bundle, with every file checked against the manifest and every saved reading checked again."""
    folder = Path(folder).resolve()
    try:
        body = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise SeedError(f'No bundle at {folder}: it has no manifest.json.') from None
    except (OSError, ValueError):
        raise SeedError('manifest.json could not be read as JSON.') from None
    if not isinstance(body, dict) or body.get('format') != FORMAT or not body.get('documents'):
        raise SeedError(f'manifest.json is not a {FORMAT} manifest with documents.')
    items = []
    try:
        for row in body['documents']:
            item = Item(row['item'], row['source'], row['sha256'], dict(row['printed']), row['read'],
                        list(row['problems']))
            item.data = _file(folder, item.source, item.sha256)
            if Path(item.source).suffix not in MIME:
                raise SeedError(f'{item.source} is not a PDF or a JPEG.')
            if item.read:
                item.result = json.loads(_file(folder, item.read['file'], item.read['sha256']))
                if item.read['reader'] not in {HOSTED, SCRIPTED}:
                    raise SeedError(f'{item.item}: unknown reader {item.read["reader"]!r}.')
                found = check_read(item, item.result)
                if found:
                    raise SeedError(f'{item.item}: the saved reading cannot be used: {"; ".join(found)}.')
            items.append(item)
        bundle = Bundle(folder, body['bundle'], body['company'], body['size'], body['seed'], items)
        claimed = body['captured'], body['statement']
    except (KeyError, TypeError, ValueError) as error:
        raise SeedError(f'The bundle is malformed ({type(error).__name__}: {error}).') from None
    if len({item.item for item in items}) != len(items):
        raise SeedError('The manifest names a document twice.')
    if claimed != (len(bundle.captured), bundle.statement()):
        raise SeedError('The manifest does not say truthfully how many readings the bundle holds.')
    return bundle


# --------------------------------------------------------------------------- the source documents
def _next_number(number: str) -> str:
    """A later number in the supplier's own series, clear of the ones the world uses."""
    match = re.fullmatch(r'(.*?)(\d+)', number)
    if not match:
        raise SeedError(f'{number} has no number to continue.')
    head, digits = match.groups()
    return head + str(int(digits) + 20).zfill(len(digits))


def demo_documents(books) -> list:
    """Twelve July documents: each repeats a June document of the same supplier, a month later."""
    documents = []
    used: Counter = Counter()
    for number, slot in enumerate(SUPPLIERS, 1):
        known = [doc for doc in books.documents if doc.contact == slot and doc.kind in world_seed.RECEIVED]
        doc = known[used[slot]]
        used[slot] += 1
        first, due = date.fromisoformat(doc.issued), date.fromisoformat(doc.due)
        issued = date.fromisoformat(f'{MONTH}-{first.day:02d}')
        documents.append(replace(doc, item_id=f'{COMPANY}-demo-{number:02d}', number=_next_number(doc.number),
                                 issued=issued.isoformat(), due=(issued + (due - first)).isoformat()))
    return documents


def write_sources(folder: Path = BUNDLE) -> Bundle:
    """Draw the documents and write a manifest that holds no reading. Refuses to discard captured readings."""
    folder = Path(folder).resolve()
    if (folder / 'manifest.json').exists() and read_bundle(folder).captured:
        raise SeedError('This bundle holds captured readings. New sources would discard them; use a new folder.')
    world, _book, chosen = world_seed.build(SIZE, codes=[COMPANY])
    books = chosen[0]
    names = {contact.slot: contact.name for contact in books.contacts}
    (folder / 'sources').mkdir(parents=True, exist_ok=True)
    items = []
    for number, doc in enumerate(demo_documents(books), 1):
        extension, data = world_seed.rendered_file(doc, books, seed=number, finish='clean')
        source = f'sources/{doc.item_id}-SAMPLE.{extension}'
        (folder / source).write_bytes(data)
        items.append(Item(doc.item_id, source, digest(data), {
            'supplier': names[doc.contact], 'number': doc.number, 'date': doc.issued, 'currency': 'MYR',
            'tax': world_seed._money(doc.tax), 'total': world_seed._money(doc.total)}, data=data))
    bundle = Bundle(folder, f'{COMPANY}-{MONTH}', COMPANY, SIZE, world.seed, items)
    write_manifest(bundle)
    return bundle


# --------------------------------------------------------------------------- is a reading fit to show?
def _squash(value) -> str:
    return re.sub(r'\W+', '', str(value or '')).casefold()


def _boxed(evidence) -> bool:
    """Every evidence row has a page and a box that lies on that page: the region the screen outlines."""
    for row in evidence:
        box, size = row.get('bbox') or {}, row.get('page_size') or {}
        try:
            fits = (0 <= box['l'] < box['r'] <= size['width'] + 1 and 0 <= box['t'] < box['b'] <= size['height'] + 1)
        except (KeyError, TypeError):
            return False
        if not fits or not row.get('page') or not row.get('source_ref'):
            return False
    return bool(evidence)


def check_read(item: Item, result: dict) -> list[str]:
    """Why this reading could not show as fully verified. Empty when it can."""
    from services.extraction.contracts.accounting_contract import map_m2_result
    from services.review import readiness

    try:
        mapped = map_m2_result(result, result.get('document_id') if isinstance(result, dict) else None)
    except ValueError as error:
        return [f'the result does not fit the field contract ({error})']
    provenance = result['provenance']
    if provenance.get('source_sha256') != item.sha256:
        return ['the result was read from another file']
    kind = result['document_type'].get('value')
    if kind not in KINDS:
        return [f'the reader gave no usable document type ({kind})']
    document = {'kind': kind, 'category': 'accounts_payable'}
    keyed = readiness.fields_by_key(mapped['fields'])
    issues = readiness.field_issue_codes(result.get('issues'))
    problems, values = [], {}
    for key in readiness.required_fields(document):
        row = readiness._required_row(document, keyed, key)
        value = readiness._value(row) if row is not None else None
        values[key] = value
        if value is None:
            problems.append(f'{key} was not read')
        elif not readiness.field_is_verified(row, issues.get(key)):
            problems.append(f'{key} is not verified against the page')
        elif not _boxed(row['evidence']):
            problems.append(f'{key} has no region on the page')
        elif not (row.get('model_name') or row.get('model_version')):
            problems.append(f'{key} does not say which reader read it')
    read = {key: readiness._value(keyed[key]) if key in keyed else None for key in ('supplier', 'tax', 'currency')}
    read.update(values)
    read['number'] = values.get('invoice') or values.get('reference')
    for key, printed in item.printed.items():
        value = read.get(key)
        if key == 'tax' and value is None and printed == '0.00':
            continue   # nothing is printed to read
        same = _squash(value) == _squash(printed) if key in {'supplier', 'number'} else value == printed
        if value is not None and not same:
            problems.append(f'{key} was read as {value!r}, but the page prints {printed!r}')
    return problems


# --------------------------------------------------------------------------- capture: the one step with a model
def capture_reader() -> list[dict]:
    """The text models the reader is set to use, in order. Refuses a reader that would call none."""
    from services.extraction.ai import text_llm
    from services.extraction.lite import extraction_engine

    try:
        if extraction_engine() != 'lite':
            raise SeedError('Capture uses the lite reader; EXTRACTION_ENGINE names another one.')
        if text_llm.ai_mode() != 'text':
            raise SeedError('AI_EXTRACTION is not "text", so the reader would call no model and a PDF would come '
                            'back empty. Nothing was read.')
        return [{'provider': one.name, 'model': one.model} for one in text_llm.configured_providers()]
    except text_llm.TextModelError as error:
        raise SeedError(f'The text model is not configured ({error.code}). Nothing was read.') from None


def save_reads(folder: Path = BUNDLE, *, only=None, reader: str = HOSTED) -> Bundle:
    """Run the real reader once on every document that has no reading yet, and save each result.

    ``only`` limits the run to these item ids. A test that answers for the model passes ``reader=SCRIPTED``; the
    load refuses such a bundle unless it is told to accept it. A result that could not show as fully verified is
    not kept as a reading: the manifest records why, and a later run tries the document again."""
    from services.extraction.workflow.execution import execute_document_extraction

    capture_reader()
    bundle = read_bundle(folder)
    unknown = set(only or ()) - {item.item for item in bundle.items}
    if unknown:
        raise SeedError(f'The bundle has no document {", ".join(sorted(unknown))}.')
    (bundle.folder / 'reads').mkdir(exist_ok=True)
    for item in bundle.items:
        if item.read or (only and item.item not in only):
            continue
        with TemporaryDirectory(prefix='demo-reads-') as work:   # the private OCR text stays here and is deleted
            source = Path(work) / Path(item.source).name
            source.write_bytes(item.data)
            done = execute_document_extraction(str(uuid4()), source, Path(work), source_access_authorized=True)
            text = Path(done['public_result_path']).read_text(encoding='utf-8') if done.get('public_result_path') else ''
            if text and (work in text or json.dumps(work)[1:-1] in text):
                raise SeedError(f'{item.item}: the result names a folder of this machine; it was not saved.')
        result = json.loads(text) if text else None
        ai = (result or {}).get('provenance', {}).get('ai') or {}
        if result is None:
            item.problems = [f'the reader failed ({done.get("error")})']
        elif ai.get('mode') != 'text' or ai.get('error') or not ai.get('model'):
            item.problems = [f'the text model gave no answer ({ai.get("error") or "not used"})']
        else:
            item.problems = check_read(item, result)
        if not item.problems:
            data = _json(result)
            name = f'reads/{item.item}.json'
            (bundle.folder / name).write_bytes(data)
            item.result = result
            item.read = {'file': name, 'sha256': digest(data), 'reader': reader, 'provider': ai.get('provider'),
                         'model': ai['model'], 'requests': ai.get('attempts'),
                         'captured_at': datetime.now(UTC).isoformat(timespec='seconds')}
        write_manifest(bundle)   # after each document: a stopped run keeps what it paid for
        print(f'  {item.item}: ' + ('saved' if item.read else 'NOT saved: ' + '; '.join(item.problems)), flush=True)
    return bundle


# --------------------------------------------------------------------------- load: no model, no job
def insert_read(db, owner, item: Item, *, bundle: str, assigned_to=None, stored: list | None = None) -> str:
    """Store one saved reading as a new document of ``owner``'s company, inside the caller's transaction.

    The rows are the ones ``persist_extraction_result`` writes from the same result, without its queue claim: no job
    exists. ``stored`` collects the source files written, for the caller to remove if the transaction fails."""
    from psycopg.types.json import Jsonb

    from main import validate_uploaded_bytes
    from services.admin.company_seed import store_file
    from services.extraction.contracts.accounting_contract import map_m2_result
    from validation.documents.document_validation import validate_document

    if item.result is None or item.read is None:
        raise SeedError(f'{item.item} has no captured reading.')
    document_id, extraction_id = str(uuid4()), uuid4()
    filename = Path(item.source).name
    validate_uploaded_bytes(filename, item.data)
    # The saved result, unchanged but for the document it now belongs to and the mark that says it is a replay.
    result = {**item.result, 'document_id': document_id, 'evidence': 'replay',
              'replay': {'bundle': bundle, 'item': item.item, 'notice': world_seed.NOTICE,
                         'captured_document_id': item.result['document_id'], 'read_sha256': item.read['sha256'],
                         'reader': item.read['reader'], 'captured_at': item.read['captured_at']}}
    mapped = map_m2_result(result, document_id)
    path, _local = store_file(owner['tenant_id'], owner, document_id, filename, item.data)
    if stored is not None:
        stored.append(path)
    db.execute("""INSERT INTO documents(id,tenant_id,owner_id,assigned_to,original_filename,kind,category,storage_path,
            mime_type,file_size_bytes,file_hash_sha256,status,page_count)
        VALUES (%s,%s,%s,%s,%s,%s,'accounts_payable',%s,%s,%s,%s,'extracted',%s)""",
               (document_id, owner['tenant_id'], owner['id'], assigned_to, filename, result['document_type']['value'],
                path, MIME[Path(filename).suffix], len(item.data), item.sha256, len(result['provenance']['pages'])))
    # service_run_id stays empty: no reader ran here. The capturing run's id is in raw_json's provenance.
    db.execute("""INSERT INTO raw_extractions(id,document_id,run_number,is_current,routing_decision,schema_version,raw_json)
        VALUES (%s,%s,1,true,%s,%s,%s)""",
               (extraction_id, document_id, result['routing']['decision'], result['schema_version'], Jsonb(result)))
    for row in mapped['fields']:
        db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,extraction_state,
                resolution,raw_value,normalized_value,current_value,confidence,evidence,candidates,
                extraction_method,model_name,model_version,schema_version)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                   (extraction_id, document_id, row['field_key'], row['field_label'], row['extraction_state'],
                    row['resolution'], row['raw_value'], row['normalized_value'], row['current_value'],
                    row['confidence'], Jsonb(row['evidence']), Jsonb(row['candidates']), row['extraction_method'],
                    row['model_name'], row['model_version'], row['schema_version']))
    for row in mapped['line_items']:   # quantities and amounts are exact decimal strings; PostgreSQL casts them
        db.execute("""INSERT INTO line_items(extraction_id,document_id,line_number,description,quantity,unit_price,
                amount,field_states,evidence,candidates)
            VALUES (%s,%s,%s,%s,%s::numeric,%s::numeric,%s::numeric,%s,%s,%s)""",
                   (extraction_id, document_id, row['line_number'], row['description'], row['quantity'],
                    row['unit_price'], row['amount'], Jsonb(row['field_states']), Jsonb(row['evidence']),
                    Jsonb(row['candidates'])))
    validate_document(db, document_id, owner)
    return document_id


def _discard(paths) -> None:
    from database.object_storage import object_store

    for path in paths:
        try:
            object_store.delete(path) if path.startswith('s3://') else Path(path).unlink(missing_ok=True)
        except Exception:  # noqa: BLE001 - the load has already failed; report the file and raise that failure
            logging.getLogger(__name__).warning('Could not remove %s after a failed load', path)


def _uploader(db, tenant, code):
    from ai.synthetic.world.people import fixture_address

    slot = world_seed.uploader_slot(code)
    user = db.execute('SELECT * FROM users WHERE tenant_id=%s AND lower(email)=lower(%s)',
                      (tenant['id'], fixture_address(slot))).fetchone()
    if not user:
        raise SeedError(f'{code} has no uploader fixture ({slot}). Load the company with seed-world first.')
    return user


def _check_periods(db, tenant, items) -> None:
    for month in sorted({item.printed['date'][:7] for item in items}):
        row = db.execute("""SELECT status FROM accounting_periods
            WHERE tenant_id=%s AND starts_on<=%s::date AND ends_on>=%s::date""",
                         (tenant['id'], f'{month}-01', f'{month}-01')).fetchone()
        if not row or row['status'] != 'open':
            raise SeedError(f'{month} is not an open period of this company, so its documents would not fit the '
                            f'books. Load the {SIZE} world. Nothing was done.')


def load_reads(connect, folder: Path = BUNDLE, *, local: bool = True, allow_scripted: bool = False) -> dict:
    """Store every saved reading of the bundle in its company, in one transaction, and check that each document
    shows as fully verified. Anything else leaves the company as it was."""
    from services.agents.facts import controls

    bundle = read_bundle(folder)
    if not bundle.captured:
        raise SeedError(bundle.statement() + ' Nothing was loaded.')
    if bundle.scripted and not allow_scripted:
        raise SeedError('This bundle was answered by a test script, not by a model. It is not a reading. '
                        'Nothing was loaded.')
    _world, _book, chosen = world_seed.build(bundle.size, bundle.seed, [bundle.company])
    books = chosen[0]
    stored: list[str] = []
    report: dict = {}
    with world_seed.outbound_guard(block=local) as network, world_seed.company_lock(connect, bundle.company):
        try:
            with connect() as db:
                tenant = world_seed.find_company(db, books)
                if not tenant:
                    raise SeedError(f'{bundle.company} is not in this database. Load it first: seed-world --size '
                                    f'{bundle.size} --company {bundle.company} --apply. Nothing was done.')
                if db.execute("""SELECT 1 FROM documents d JOIN raw_extractions e ON e.document_id=d.id
                        WHERE d.tenant_id=%s AND e.raw_json->'replay'->>'bundle'=%s LIMIT 1""",
                              (tenant['id'], bundle.name)).fetchone():
                    raise SeedError(f'{bundle.company} already holds the {bundle.name} documents. Return it to its '
                                    f'start first: seed-world --size {bundle.size} --company {bundle.company} '
                                    '--reset --apply. Nothing was done.')
                _check_periods(db, tenant, bundle.captured)
                owner = _uploader(db, tenant, bundle.company)
                people = db.execute("""SELECT id FROM users WHERE tenant_id=%s AND role='accountant'
                    AND status='active' ORDER BY lower(email)""", (tenant['id'],)).fetchall()
                documents = {}
                for number, item in enumerate(bundle.captured):
                    reviewer = people[number % len(people)]['id'] if people else None
                    documents[item.item] = insert_read(db, owner, item, bundle=bundle.name, assigned_to=reviewer,
                                                       stored=stored)
                for name, document_id in documents.items():
                    row = db.execute('SELECT * FROM documents WHERE id=%s AND tenant_id=%s',
                                     (document_id, tenant['id'])).fetchone()
                    fact = controls.fields_verified_result(db, tenant['id'], row)
                    if not fact['passed']:
                        raise SeedError(f'{name} does not show as fully verified here: {", ".join(fact["codes"])} '
                                        f'{fact["details"].get("reasons")}. Nothing was loaded.')
                if network.problem():
                    raise SeedError(network.problem())
        except BaseException:
            _discard(stored)
            raise
        report.update(company=bundle.company, tenant_id=str(tenant['id']), documents=documents,
                      without_reading=[item.item for item in bundle.items if not item.read],
                      requests=network.requests, connections=network.connections)
    return report


# --------------------------------------------------------------------------- the commands
def add_save_arguments(parser):
    parser.add_argument('--bundle', type=Path, default=BUNDLE, help='bundle folder (default ai/synthetic/demo_reads)')
    parser.add_argument('--only', action='append', metavar='ITEM', help='read only this document (repeatable)')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--sources', action='store_true', help='draw the source documents only; calls no model')
    mode.add_argument('--apply', action='store_true', help='read the documents: CALLS THE CONFIGURED MODEL')


def add_load_arguments(parser):
    parser.add_argument('--bundle', type=Path, default=BUNDLE, help='bundle folder (default ai/synthetic/demo_reads)')
    parser.add_argument('--apply', action='store_true', help='write to the database (default: a dry run)')
    parser.add_argument('--allow-remote', action='store_true',
                        help='a database not on this machine (Jonathan approves each time; also needs --database)')
    parser.add_argument('--database', help='with --allow-remote: the database name in DATABASE_URL, typed out')


def run(args) -> int:
    try:
        return (_run_save if args.command == 'save-demo-reads' else _run_load)(args)
    except SeedError as error:
        print(f'{args.command}: {error}', flush=True)
        return 2


def _run_save(args) -> int:
    if args.sources:
        bundle = write_sources(args.bundle)
        print(f'{len(bundle.items)} source documents written to {bundle.folder}. {bundle.statement()}')
        return 0
    bundle = read_bundle(args.bundle)
    waiting = [item.item for item in bundle.items if not item.read and (not args.only or item.item in args.only)]
    print(f'{world_seed.NOTICE}\n{bundle.name}: {len(bundle.items)} documents, {len(bundle.captured)} already read. '
          f'{bundle.statement()}')
    if not args.apply:
        try:
            readers = ', then '.join(f'{one["model"]} ({one["provider"]})' for one in capture_reader())
        except SeedError as error:
            readers = f'none: {error}'
        print(f'To read: {len(waiting)} ({", ".join(waiting) or "none"}), one model request each, more only when the '
              f'provider asks for a retry.\nModel: {readers}\nDry run: nothing was read. --apply calls the model.')
        return 0
    bundle = save_reads(args.bundle, only=args.only)
    print(f'{len(bundle.captured)} of {len(bundle.items)} documents have a reading. {bundle.statement()}')
    return 0 if all(item.read for item in bundle.items if item.item in waiting) else 1


def _run_load(args) -> int:
    bundle = read_bundle(args.bundle)
    refusal = None
    try:
        target = world_seed.require_target(args.allow_remote, args.database)
    except SeedError as error:
        target, refusal = 'refused', str(error)
    print(f'{world_seed.NOTICE}\n{bundle.name}: {len(bundle.captured)} of {len(bundle.items)} documents have a '
          f'reading, for {bundle.company} of the {bundle.size} world. {bundle.statement()}')
    if not args.apply:
        print(f'Target: {target}' + (f' ({refusal})' if refusal else '') + '.\nDry run: nothing was written.')
        return 0
    if refusal:
        raise SeedError(refusal)
    import main
    from database.connection import connect

    main.check_schema_compatibility()
    report = load_reads(connect, args.bundle, local=target == 'local')
    print(f'{len(report["documents"])} documents loaded into {report["company"]}, each fully verified. Model calls and '
          f'other network requests: {report["requests"]}; outside connections: {report["connections"]}.')
    if report['without_reading']:
        print('Not loaded, no reading: ' + ', '.join(report['without_reading']))
    return 0
