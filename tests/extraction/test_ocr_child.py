"""OPS-02: OCR runs in a child process that lives for one document.

Most tests run the real child program with a stand-in OCR engine, chosen by the grey level of the page, so they
check the process handling without the model. The last two use the real engine and weights on synthetic pages.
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

from services.extraction.lite import ocr_worker, pages, pipeline

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.runtime_defaults
READ, PRINT, CRASH, HANG, RAISE = 10, 50, 90, 130, 170

FAKE_CHILD = f'''
import os, sys, time, types
import numpy
sys.path.insert(0, {str(ROOT)!r})

class Engine:
    def __init__(self, params):
        self.beat = params['beat']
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


def test_the_api_process_never_loads_the_ocr_libraries():
    buffer = io.BytesIO()
    sample().save(buffer, 'PNG')
    code = ('import sys; from services.extraction.lite import pages\n'
            'from PIL import Image; import io\n'
            'pages.warm_engine()\n'
            'rows, _ = pages.ocr_image(Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGB"))\n'
            'print(len(rows), sorted({"rapidocr", "onnxruntime", "cv2", "numpy"} & set(sys.modules)))')
    done = subprocess.run([sys.executable, '-c', code], input=buffer.getvalue(), cwd=ROOT, capture_output=True,
                          timeout=240, check=False)
    assert done.stdout.decode().strip() == '3 []', done.stderr.decode()[-2000:]
