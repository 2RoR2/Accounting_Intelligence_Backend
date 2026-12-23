"""OPS-02: OCR runs in a child process that lives for one document.

Most tests run the real child program with a stand-in OCR engine, chosen by the grey level of the page, so they
check the process handling without the model. The last ones use the real engine and weights on synthetic pages.
"""
from __future__ import annotations

import io
import logging
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from services.bank import statement_parser
from services.extraction.lite import ocr_worker, pages, pipeline
from services.extraction.pdfium_lock import PDFIUM_LOCK
from services.queue import attempts, jobs

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.runtime_defaults
READ, PRINT, CRASH, HANG, RAISE = 10, 50, 90, 130, 170

FAKE_CHILD = f'''
import os, sys, time, types
import numpy
sys.path.insert(0, {str(ROOT)!r})

class Engine:
    def __init__(self, params):
        self.beat = params.get('beat')  # Bank statements send only thread counts.
    def __call__(self, image):
        kind = int(image[0, 0, 0])
        if kind == {PRINT}:
            print('noise on standard output', flush=True)
        if kind == {CRASH}:
            os._exit(3)
        if kind == {RAISE}:
            raise ValueError('PRIVATE DOCUMENT TEXT')
        while kind == {HANG}:
            with open(self.beat, 'a') as handle:
                handle.write('.')
            time.sleep(0.02)
        box = numpy.array([[1, 1], [50, 1], [50, 9], [1, 9]], dtype=numpy.float32)
        return types.SimpleNamespace(boxes=[box], txts=[str(os.getpid()) + ' ' + ','.join(sorted(os.environ))], scores=[0.9])

sys.modules['rapidocr'] = types.SimpleNamespace(RapidOCR=Engine)
from services.extraction.lite.ocr_worker import _serve
_serve()
'''


@pytest.fixture
def children(monkeypatch, tmp_path):
    """Every OCR child started. Starting one while another is not yet reaped fails the test."""
    script = tmp_path / 'fake_child.py'
    script.write_text(FAKE_CHILD, encoding='utf-8')
    started, overlaps = [], []

    class Recorded(subprocess.Popen):
        def __init__(self, command, *args, **kwargs):
            ours = str(script) in command  # The standard library starts processes too (platform on Windows).
            overlaps.extend(p for p in started if ours and p.returncode is None)
            super().__init__(command, *args, **kwargs)
            if ours:
                started.append(self)

    monkeypatch.setattr(ocr_worker.subprocess, 'Popen', Recorded)
    monkeypatch.setattr(ocr_worker, 'WORKER', script)
    monkeypatch.setattr(pages, '_engine_settings', lambda: {'beat': str(tmp_path / 'beat')})
    monkeypatch.setenv('LITE_OCR_TIMEOUT_SECONDS', '60')
    yield started
    assert overlaps == []
    assert all(p.returncode is not None for p in started), 'a child was not reaped'
    assert not ocr_worker._child_lock.locked()


def page(kind, size=(700, 900)):
    return Image.new('RGB', size, (kind,) * 3)


def save(path, *kinds):
    first, *rest = [page(kind) for kind in kinds]
    first.save(path, 'PDF' if path.suffix == '.pdf' else 'PNG', **({'save_all': True, 'append_images': rest} if rest else {}))
    return path


def pid(row):
    return row['text'].split()[0]


def test_one_child_reads_every_page_of_a_document_and_then_ends(children, tmp_path):
    loaded = pages.load_pages(save(tmp_path / 'scan.pdf', READ, PRINT, READ))
    assert [p['source'] for p in loaded['pages']] == ['ocr'] * 3
    assert [r['page'] for r in loaded['rows']] == [1, 2, 3] and len({pid(r) for r in loaded['rows']}) == 1
    assert len(children) == 1
    again = pages.load_pages(tmp_path / 'scan.pdf')
    assert len(children) == 2 and pid(again['rows'][0]) != pid(loaded['rows'][0])


def test_a_digital_pdf_starts_no_child(children):
    loaded = pages.load_pages(Path(__file__).parent / 'data' / 'development' / 'synthetic_invoice_001.pdf')
    assert loaded['rows'] and children == []


def test_documents_at_the_same_time_share_no_child_and_never_overlap(children, tmp_path):
    paths = [save(tmp_path / f'{n}.pdf', READ, READ) for n in range(4)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        loaded = list(pool.map(pages.load_pages, paths))
    pids = [{pid(r) for r in document['rows']} for document in loaded]
    assert all(len(group) == 1 for group in pids) and len(set.union(*pids)) == 4
    assert len(children) == 4  # The fixture checks that none started before the last was reaped.


def test_the_child_gets_no_secret(children, tmp_path, monkeypatch):
    names = ('DATABASE_URL', 'AUTH_SECRET', 'AWS_SECRET_ACCESS_KEY', 'BREVO_API_KEY', 'GROQ_API_KEY')
    for name in names:
        monkeypatch.setenv(name, 'placeholder')
    monkeypatch.setenv('OMP_NUM_THREADS', '1')
    seen = pages.load_pages(save(tmp_path / 'a.png', READ))['rows'][0]['text'].split()[1].split(',')
    assert 'OMP_NUM_THREADS' in seen and not set(names) & set(seen)


@pytest.mark.parametrize('kind', [CRASH, RAISE])
@pytest.mark.parametrize('name', ['a.png', 'a.pdf'])
def test_a_failed_child_is_a_controlled_error_and_the_next_document_works(children, tmp_path, caplog, kind, name):
    with caplog.at_level(logging.DEBUG), pytest.raises(pages.PageError) as error:
        pages.load_pages(save(tmp_path / name, kind))
    assert error.value.code == 'OCR_CHILD_FAILED'
    assert 'OCR child failed' in caplog.text and 'PRIVATE' not in caplog.text
    assert pages.load_pages(save(tmp_path / name, READ))['rows']
    assert len(children) == 2


def stopped(beat):
    """The hanging engine writes to `beat` all the time, so a file that stays the same means it is gone."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        size = beat.stat().st_size
        time.sleep(0.5)
        if beat.stat().st_size == size:
            return True
    return False


def test_a_page_over_the_time_limit_ends_the_child(children, tmp_path):
    beat = tmp_path / 'beat'
    with ocr_worker.OcrSession() as session:
        session.read(page(READ), pages._engine_settings, 60)  # Started, so the limit below falls inside the page.
        with pytest.raises(ocr_worker.OcrChildError) as error:
            session.read(page(HANG), pages._engine_settings, 1.5)
        assert error.value.code == 'OCR_TIMEOUT'
        assert children[0].returncode is not None and stopped(beat)
        assert session.read(page(READ), pages._engine_settings, 60)[1]


def test_a_waiting_document_does_not_lose_its_own_time(children, tmp_path, monkeypatch):
    """The limit is for a document's own page. Waiting for another document's child must not use it up."""
    holder = ocr_worker.OcrSession()
    holder.read(page(READ), pages._engine_settings, 60)
    monkeypatch.setattr(threading, 'Timer', _timer_that_notes_the_lock(noted := []))
    with ThreadPoolExecutor(max_workers=1) as pool:
        waiting = pool.submit(pages.load_pages, save(tmp_path / 'b.png', READ))
        time.sleep(0.3)
        assert not waiting.done() and noted == [] and len(children) == 1
        holder.close()
        assert waiting.result(timeout=60)['rows'] and len(noted) == 1


def _timer_that_notes_the_lock(noted):
    real = threading.Timer

    def timer(*args, **kwargs):
        noted.append(args[0])
        return real(*args, **kwargs)
    return timer


def test_the_child_ends_in_the_middle_of_a_page_when_the_api_process_dies(children, tmp_path):
    beat = tmp_path / 'beat'
    code = (f'import sys; from pathlib import Path; sys.path.insert(0, {str(ROOT)!r})\n'
            'from PIL import Image\nfrom services.extraction.lite import ocr_worker\n'
            f'ocr_worker.WORKER = Path({str(ocr_worker.WORKER)!r})\n'
            f'ocr_worker.OcrSession().read(Image.new("RGB", (64, 64), ({HANG},) * 3), '
            f'lambda: {{"beat": {str(beat)!r}}}, 600)')
    api = subprocess.Popen([sys.executable, '-c', code], cwd=ROOT)
    try:
        deadline = time.monotonic() + 60
        while not beat.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert beat.exists()
    finally:
        api.kill()
        api.wait()
    assert stopped(beat)


def test_a_missing_model_or_bad_setting_keeps_its_code_and_starts_nothing(children, tmp_path, monkeypatch):
    monkeypatch.undo()  # The real settings; no child may be reached.
    path = save(tmp_path / 'a.png', READ)
    monkeypatch.setenv('RAPIDOCR_MODELS_DIR', str(tmp_path))
    with pytest.raises(pages.PageError, match='OCR_MODEL_MISSING'):
        pages.load_pages(path)
    monkeypatch.delenv('RAPIDOCR_MODELS_DIR')
    monkeypatch.setenv('OCR_THREADS', 'many')
    with pytest.raises(pages.PageError, match='INVALID_LITE_CONFIGURATION'):
        pages.load_pages(path)
    assert children == []


def test_warm_up_starts_one_child_and_keeps_nothing(children, monkeypatch):
    seconds = pages.warm_engine()
    assert isinstance(seconds, float) and len(children) == 1 and children[0].returncode is not None


def test_a_child_failure_is_recorded_as_a_retryable_document_failure(children, tmp_path):
    result = pipeline.execute_lite_extraction('d1', save(tmp_path / 'a.png', CRASH), project_root=tmp_path)
    assert (result['execution_status'], result['error_code']) == ('INFRASTRUCTURE_ERROR', 'OCR_CHILD_FAILED')


# --- bank statements --------------------------------------------------------------

DIGITAL = Path(__file__).parent / 'data' / 'development' / 'synthetic_invoice_001.pdf'


def scan(tmp_path, *kinds, size=(300, 400)):
    first, *rest = [page(kind, size) for kind in kinds]
    path = tmp_path / f'statement-{len(kinds)}-{kinds[0]}.pdf'
    first.save(path, 'PDF', save_all=True, append_images=rest)
    return path.read_bytes()


def mixed(tmp_path):
    """A page with text, then two scanned pages."""
    import pypdfium2 as pdfium
    sources = [pdfium.PdfDocument(DIGITAL.read_bytes()), pdfium.PdfDocument(scan(tmp_path, READ, READ))]
    result, buffer = pdfium.PdfDocument.new(), io.BytesIO()
    for source in sources:
        result.import_pages(source)
    result.save(buffer)
    for document in (*sources, result):
        document.close()
    return buffer.getvalue()


def child_pids(text):
    return [line.split()[0] for line in text.splitlines() if 'PATH' in line]  # The stand-in prints its variables.


def test_one_child_reads_a_scanned_statement(children, tmp_path):
    found = child_pids(statement_parser._pdf_text(scan(tmp_path, READ, PRINT, READ)))
    assert len(found) == 3 and len(set(found)) == 1 and len(children) == 1


def test_a_mixed_statement_sends_only_its_scanned_pages_to_one_child(children, tmp_path):
    text = statement_parser._pdf_text(mixed(tmp_path))
    digital = statement_parser._pdf_text(DIGITAL.read_bytes())
    assert digital.strip() and text.startswith(digital)
    found = child_pids(text)
    assert len(found) == 2 and len(set(found)) == 1 and len(children) == 1  # None for the digital statement.


def test_a_scanned_statement_is_read_up_to_fifty_pages(children, tmp_path):
    text = statement_parser._pdf_text(scan(tmp_path, *[READ] * 52, size=(40, 40)))
    assert len(child_pids(text)) == 50 and len(children) == 1


@pytest.mark.parametrize('kind', [CRASH, RAISE, HANG])
def test_a_failed_child_gives_the_normal_statement_error(children, tmp_path, monkeypatch, caplog, kind):
    monkeypatch.setenv('LITE_OCR_TIMEOUT_SECONDS', '3' if kind == HANG else '60')
    # The stand-in cannot get its beat file here, because statements send only thread counts: hang by sleeping.
    ocr_worker.WORKER.write_text(ocr_worker.WORKER.read_text(encoding='utf-8').replace(
        "with open(self.beat, 'a') as handle:\n                handle.write('.')", 'pass'), encoding='utf-8')
    with caplog.at_level(logging.DEBUG), pytest.raises(ValueError) as error:
        statement_parser.inspect_statement(scan(tmp_path, READ, kind), 'statement.pdf')
    assert str(error.value) == 'The PDF bank statement could not be read.'
    assert 'PRIVATE' not in caplog.text
    assert len(children) == 1 and children[0].returncode is not None
    monkeypatch.setenv('LITE_OCR_TIMEOUT_SECONDS', '60')
    assert child_pids(statement_parser._pdf_text(scan(tmp_path, READ)))


def test_statements_and_documents_at_the_same_time_take_turns(children, tmp_path):
    statement, document = scan(tmp_path, READ, READ), save(tmp_path / 'scan.pdf', READ, READ)
    with ThreadPoolExecutor(max_workers=4) as pool:
        statements = [pool.submit(statement_parser._pdf_text, statement) for _ in range(2)]
        documents = [pool.submit(pages.load_pages, document) for _ in range(2)]
        found = [set(child_pids(job.result(timeout=120))) for job in statements]
        found += [{pid(row) for row in job.result(timeout=120)['rows']} for job in documents]
    assert all(len(group) == 1 for group in found) and len(set.union(*found)) == 4
    assert len(children) == 4  # The fixture checks that none started before the last was reaped.


def test_nobody_waits_for_the_child_with_the_pdfium_lock(children, tmp_path):
    """Otherwise the reader that has the child could not render its next page, and both would stop for good."""
    waiting = threading.Semaphore(0)
    real = ocr_worker._child_lock

    class Noted:
        def acquire(self):
            waiting.release()
            return real.acquire()
        release, locked = real.release, real.locked

    holder = ocr_worker.OcrSession()
    holder.read(page(READ), pages._engine_settings, 60)
    ocr_worker._child_lock = Noted()
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs_waiting = [pool.submit(statement_parser._pdf_text, scan(tmp_path, READ)),
                            pool.submit(pages.load_pages, save(tmp_path / 'scan.pdf', READ))]
            try:
                assert all(waiting.acquire(timeout=30) for _ in jobs_waiting)
                free = PDFIUM_LOCK.acquire(timeout=10)
                if free:
                    PDFIUM_LOCK.release()
                assert free and not any(job.done() for job in jobs_waiting)
                assert pages.load_pages(DIGITAL)['rows']  # Digital PDFs are read in the meantime.
            finally:
                holder.close()
            assert all(job.result(timeout=60) for job in jobs_waiting)
    finally:
        ocr_worker._child_lock = real


def test_a_queue_job_that_waits_for_a_statement_keeps_its_lease(children, tmp_path, monkeypatch):
    """The heartbeat has its own thread. Waiting for the child must not stop it."""
    beats, path = [], save(tmp_path / 'scan.png', READ)

    class QuickEvent(threading.Event):
        def wait(self, timeout=None):
            return super().wait(timeout / 300 if timeout == 30 else timeout)  # Every 0.1 s instead of 30 s.

    class Threading:
        Event, Thread = QuickEvent, threading.Thread

    def extract(**_kwargs):
        assert pages.load_pages(path)['rows']
        return {'execution_status': 'STOP_HERE'}

    from services.extraction.persistence import persistence
    from services.extraction.workflow import execution
    monkeypatch.setattr(jobs, 'threading', Threading)
    monkeypatch.setattr(jobs, '_TEST_DOCUMENT_RESOLVER', lambda _id: path)
    monkeypatch.setattr(attempts, 'heartbeat_claim', lambda claim: beats.append(claim) or True)
    monkeypatch.setattr(execution, 'execute_document_extraction', extract)
    monkeypatch.setattr(persistence, 'mark_extraction_job_failed', lambda *a, **k: None)
    claim = attempts.Claim(attempts.Delivery('job', 'document', 'tenant', 'token'), 'claim')
    statement = ocr_worker.OcrSession()  # A statement in the middle of its pages.
    statement.read(page(READ), dict, 60)
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(jobs._execute_claimed, 'document', claim)
        try:
            deadline = time.monotonic() + 30
            while len(beats) < 5 and time.monotonic() < deadline:
                time.sleep(0.05)
            assert len(beats) >= 5 and not job.done() and len(children) == 1
        finally:
            statement.close()
        with pytest.raises(jobs.ExtractionExecutionError):  # STOP_HERE is not a finished extraction.
            job.result(timeout=60)
    assert len(children) == 2


# --- the real engine --------------------------------------------------------------

def sample():
    image = Image.new('RGB', (640, 320), 'white')
    draw = ImageDraw.Draw(image)
    draw.text((30, 30), 'KEDAI CONTOH SDN BHD', fill='black', font_size=32)
    draw.text((30, 120), 'Invoice No: INV-0042', fill=(150, 20, 20), font_size=28)
    draw.text((30, 200), 'Total RM 135.00', fill=(20, 20, 150), font_size=28)
    return image


def test_the_child_reads_exactly_what_the_engine_reads_in_process(monkeypatch):
    from rapidocr import RapidOCR
    monkeypatch.setenv('OCR_THREADS', '1')
    image = sample()
    direct = RapidOCR(params=pages._engine_settings())(image)
    with ocr_worker.OcrSession() as session:
        boxes, texts, scores, _seconds = session.read(image, pages._engine_settings, 120)
    assert texts == list(direct.txts) and len(texts) == 3 and 'INV-0042' in texts[1]
    assert boxes == [box.tolist() for box in direct.boxes]
    assert scores == [float(score) for score in direct.scores]
    with pytest.raises(ValueError):  # Closed once sent: the API does not hold the page while the child works.
        image.load()


def statement_pages():
    rows = (('01/09/2026', 'OPENING TRANSFER', '1,250.00'), ('03/09/2026', 'KEDAI CONTOH', '84.50'),
            ('07/09/2026', 'DEPOSIT CASH', '300.00'))
    for shift in (0, 14):  # The second page is tilted a little, so the row grouping has work to do.
        image = Image.new('RGB', (1000, 500), 'white')
        draw = ImageDraw.Draw(image)
        for number, row in enumerate(rows):
            for column, text in enumerate(row):
                draw.text((40 + column * 320, 60 + number * 110 + column * shift // 2), text, fill='black', font_size=34)
        yield image


def test_a_statement_reads_the_same_as_with_the_engine_in_process(monkeypatch):
    from rapidocr import RapidOCR
    first, second = statement_pages()
    buffer = io.BytesIO()
    first.save(buffer, 'PDF', save_all=True, append_images=[second], resolution=100)
    through_child = statement_parser._pdf_text(buffer.getvalue())

    class InProcess(ocr_worker.OcrSession):  # What the parser did before: the library's defaults, in this process.
        engine = RapidOCR()

        def read(self, image, settings, timeout):
            assert all(name.endswith('_op_num_threads') for name in settings())
            result = self.engine(image)
            return [box.tolist() for box in result.boxes], result.txts, result.scores, 0

    monkeypatch.setattr(statement_parser, 'OcrSession', InProcess)
    assert through_child == statement_parser._pdf_text(buffer.getvalue())
    assert len(through_child.splitlines()) == 6 and '1,250.00' in through_child


def test_the_api_process_never_loads_the_ocr_libraries():
    buffer = io.BytesIO()
    sample().save(buffer, 'PNG')
    code = ('import sys; from services.extraction.lite import pages\n'
            'from PIL import Image; import io\n'
            'pages.warm_engine()\n'
            'rows, _ = pages.ocr_image(Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGB"))\n'
            'from services.bank import statement_parser\n'
            'scan = io.BytesIO(); Image.new("RGB", (400, 200), "white").save(scan, "PDF")\n'
            'digital = open(sys.argv[1], "rb").read()\n'
            'assert statement_parser._pdf_text(digital).strip()\n'
            'try: statement_parser._pdf_text(scan.getvalue())\n'
            'except ValueError as error: assert "no readable" in str(error.__cause__), error.__cause__\n'
            'print(len(rows), sorted({"rapidocr", "onnxruntime", "cv2", "numpy"} & set(sys.modules)))')
    done = subprocess.run([sys.executable, '-c', code, str(DIGITAL)], input=buffer.getvalue(), cwd=ROOT, capture_output=True,
                          timeout=240, check=False)
    assert done.stdout.decode().strip() == '3 []', done.stderr.decode()[-2000:]
