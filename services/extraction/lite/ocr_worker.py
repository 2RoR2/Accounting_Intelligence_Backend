"""Run RapidOCR in a disposable child process, so its memory is given back after each document.

The OCR libraries and weights keep well over 100 MB once they have been used, and a Python process cannot
unload them. So the web process never imports them. `OcrSession` (parent side) starts one child when a document
needs its first OCR page, reuses it for that document's other pages, and ends it with the document. A lock held
for the child's whole life means one child at a time in this process; another document waits for it.

This file is also the child's program. It is started by path with `python -I`, so it imports nothing from this
project: only the standard library here, and rapidocr and numpy inside the child.

Pipes only, no files. Parent to child: a JSON line with the engine settings, then for each page 8 bytes (width,
height) and the raw RGB pixels. Child to parent, for each page: 4 bytes (length) and that much JSON.
The child leaves as soon as its input closes, even in the middle of a page, so it cannot outlive the parent.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)
WORKER = Path(__file__).resolve()
STRIP_ROWS = 256
MAX_REPLY_BYTES = 32 * 1024 * 1024
# The only variables the child gets: thread and allocator limits, and what Python needs to start.
# No database, storage, sign-in, email or AI provider setting is passed on.
CHILD_ENVIRONMENT = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'MALLOC_ARENA_MAX',
                     'MALLOC_TRIM_THRESHOLD_', 'MALLOC_MMAP_THRESHOLD_', 'LANG', 'LC_ALL', 'LD_LIBRARY_PATH',
                     'SYSTEMROOT', 'WINDIR')

_child_lock = threading.Lock()  # Held from before a child starts until it has been reaped.


class OcrChildError(RuntimeError):
    """OCR_CHILD_FAILED or OCR_TIMEOUT. Never carries document text."""
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def child_environment():
    environment = {name: os.environ[name] for name in CHILD_ENVIRONMENT if name in os.environ}
    # glibc: give a freed block over 4 MB straight back. By default the limit grows with use, and the child then
    # keeps more from page to page. 128 KB saves a little more memory but costs about 0.7 s of CPU a page.
    environment.setdefault('MALLOC_MMAP_THRESHOLD_', str(4 * 1024 * 1024))
    return {**environment, 'PATH': os.defpath, 'CUDA_VISIBLE_DEVICES': ''}


def give_back_memory():
    """Return freed heap to the system (glibc only). It otherwise keeps up to 30 MB after a scanned PDF."""
    if sys.platform == 'linux':
        try:
            ctypes.CDLL(None).malloc_trim(0)
        except (OSError, AttributeError):
            pass  # Another C library: nothing to do.


class OcrSession:
    """One document's OCR child. Starts on the first page; close() ends and reaps it. Use from one thread."""

    def __init__(self):
        self._process = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def read(self, image, settings, timeout):
        """OCR one RGB PIL image within `timeout` seconds, including the child's start if this is the first page.

        The image is closed once it has been sent, so this process does not hold the page while the child works.

        `settings` is called once, when the child is about to start, and returns the RapidOCR parameters.
        Returns (boxes, texts, scores, inference seconds). Waiting for another document's child is not timed:
        that child has its own time limit.
        """
        if self._process is None:
            self._start(settings())
        process, expired = self._process, threading.Event()

        def expire():
            expired.set()
            process.kill()  # Unblocks the pipe calls below.

        timer = threading.Timer(timeout, expire)
        timer.daemon = True
        timer.start()
        reply = None
        try:
            width, height = image.size
            process.stdin.write(struct.pack('>II', width, height))
            for top in range(0, height, STRIP_ROWS):  # In strips: no second full copy of the page here.
                process.stdin.write(image.crop((0, top, width, min(height, top + STRIP_ROWS))).tobytes())
            process.stdin.flush()
            image.close()
            give_back_memory()
            header = process.stdout.read(4)
            size = struct.unpack('>I', header)[0] if len(header) == 4 else 0
            if 0 < size <= MAX_REPLY_BYTES:
                body = process.stdout.read(size)
                reply = json.loads(body) if len(body) == size else None
        except (OSError, ValueError):  # The child died or answered nonsense.
            reply = None
        finally:
            timer.cancel()
            if reply is None:
                self.close()
        if expired.is_set():
            self.close()
            log.warning('OCR child stopped after %s s', timeout)
            raise OcrChildError('OCR_TIMEOUT')
        if not isinstance(reply, dict) or 'error' in reply:
            # The exception's class name only: its message could hold document text.
            log.warning('OCR child failed: %s, exit code %s',
                        reply.get('error') if isinstance(reply, dict) else 'no reply', process.poll())
            self.close()
            raise OcrChildError('OCR_CHILD_FAILED')
        return reply['boxes'], reply['texts'], reply['scores'], reply['seconds']

    def _start(self, settings):
        _child_lock.acquire()
        try:
            # Its own session or process group: a Ctrl+C or stop signal for the API must not cut a page short.
            # The API decides when the child ends.
            separate = ({'creationflags': subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
                        if os.name == 'nt' else {'start_new_session': True})
            self._process = subprocess.Popen(
                [sys.executable, '-I', '-B', str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=child_environment(), **separate)
        except BaseException as exc:
            _child_lock.release()
            if isinstance(exc, OSError):
                log.warning('OCR child did not start: %s', type(exc).__name__)
                raise OcrChildError('OCR_CHILD_FAILED') from exc
            raise
        try:
            self._process.stdin.write(json.dumps(settings).encode() + b'\n')
            self._process.stdin.flush()
        except OSError:
            pass  # Already dead: the page that follows gets no reply and reports it.
        except BaseException:
            self.close()
            raise

    def close(self):
        """Kill and reap the child, then let the next document start one. Safe to call twice."""
        process, self._process = self._process, None
        if process is None:
            return
        try:
            process.kill()  # It holds nothing worth a clean exit.
            process.wait()
            for pipe in (process.stdin, process.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass  # Unsent bytes for a child that is gone.
        finally:
            _child_lock.release()
            give_back_memory()


def _serve():
    """The child's main loop."""
    import queue

    # Move both pipes off the standard handles. A library that prints must not write into the reply, and on
    # Windows loading a DLL inspects standard input, which hangs while a thread is waiting to read from it.
    source, output = os.fdopen(os.dup(0), 'rb'), os.fdopen(os.dup(1), 'wb')
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, 0)
    os.dup2(nothing, 1)
    try:  # If memory runs out, Linux should end this process and not the API.
        Path('/proc/self/oom_score_adj').write_text('1000')
    except OSError:
        pass
    settings = json.loads(source.readline())
    pages = queue.Queue()

    def receive():
        while True:
            header = source.read(8)
            if len(header) < 8:
                os._exit(0)  # The parent closed the pipe or is gone.
            width, height = struct.unpack('>II', header)
            pixels = bytearray(width * height * 3)
            if source.readinto(pixels) < len(pixels):
                os._exit(0)
            pages.put((width, height, pixels))
            del pixels

    engine = None
    threading.Thread(target=receive, daemon=True).start()
    while True:
        width, height, pixels = pages.get()
        try:
            import numpy
            # RapidOCR reads an array as BGR, and turns a PIL image into exactly this array itself.
            image = numpy.frombuffer(pixels, numpy.uint8).reshape(height, width, 3)[:, :, ::-1].copy()
            del pixels
            if engine is None:
                from rapidocr import RapidOCR
                engine = RapidOCR(params=settings)
            started = time.perf_counter()
            result = engine(image)
            seconds = round(time.perf_counter() - started, 3)
            boxes = getattr(result, 'boxes', None)
            reply = {'boxes': [] if boxes is None else [box.tolist() for box in boxes],
                     'texts': [] if boxes is None else [str(text) for text in result.txts],
                     'scores': [] if boxes is None else [float(score) for score in result.scores],
                     'seconds': seconds}
        except Exception as exc:  # noqa: BLE001 - reported by class name; the parent ends this process
            reply = {'error': type(exc).__name__}
        body = json.dumps(reply).encode()
        output.write(struct.pack('>I', len(body)) + body)
        output.flush()


if __name__ == '__main__':
    _serve()
