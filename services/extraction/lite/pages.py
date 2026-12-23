"""Turn a source file into positioned text rows, one list per page.

Digital PDF pages are read from their own text layer (no model, no OCR error).
Scanned pages, photos and images go through RapidOCR on the CPU, in a child process that
lives for one document (ocr_worker.py), so this process never holds the OCR memory.
Nothing here contacts a network service.

Every row is {'order', 'page', 'text', 'box_polygon_pixels', 'engine_score',
'from_ocr'}. Coordinates are pixels with a top-left origin, in the page image the
row was read from: the prepared photo for images, or the page at RENDER_SCALE for
PDFs (text-layer boxes are converted to that same frame so both sources overlay
the same rendering).
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import io
import math
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from services.extraction.lite.ocr_worker import OcrChildError, OcrSession
from services.extraction.pdfium_lock import PDFIUM_LOCK

IMAGE_SUFFIXES = {'.jpg', '.jpeg', '.png', '.tif', '.tiff'}
PDF_SUFFIXES = {'.pdf'}
SUPPORTED_SUFFIXES = IMAGE_SUFFIXES | PDF_SUFFIXES
RENDER_SCALE = 2.0  # 144 DPI: enough for 8 pt print without a huge bitmap.
# A page is trusted to its text layer only when the layer is substantial and the
# page is not mostly one picture (a scan with a hidden, often poor, OCR layer).
MIN_TEXT_LAYER_CHARACTERS = 40
MAX_TEXT_LAYER_IMAGE_FRACTION = 0.5

_current = threading.local()  # .session: the OCR child of the document this thread is reading.


class PageError(ValueError):
    """Controlled failure code; never carries document text."""
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _int_env(name, default, low, high):
    text = os.getenv(name, str(default)).strip()
    if not text.isdecimal() or not low <= int(text) <= high:
        raise PageError('INVALID_LITE_CONFIGURATION')
    return int(text)


def _package_version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return 'unknown'


def engine_versions():
    return {name: _package_version(name) for name in ('rapidocr', 'onnxruntime', 'pypdfium2', 'pillow')}


def _model_paths():
    """Explicit local weights when a models directory is configured, else RapidOCR's own."""
    root = os.getenv('RAPIDOCR_MODELS_DIR') or os.getenv('IMAGE_OCR_MODELS_DIR')
    if not root:
        return {}
    root = Path(root).expanduser().resolve()
    names = {'Det.model_path': os.getenv('RAPIDOCR_DET_MODEL', 'PP-OCRv6_det_small.onnx'),
             'Rec.model_path': os.getenv('RAPIDOCR_REC_MODEL', 'PP-OCRv6_rec_small.onnx')}
    paths = {}
    for key, name in names.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size < 1024:
            raise PageError('OCR_MODEL_MISSING')
        paths[key] = str(path)
    return paths


def engine_threads():
    """Thread counts only: they change the speed of OCR, not its result."""
    return {'EngineConfig.onnxruntime.intra_op_num_threads': _int_env('OCR_THREADS', 2, 1, 16),
            'EngineConfig.onnxruntime.inter_op_num_threads': 1}


def _engine_settings():
    """RapidOCR parameters, checked here so a bad setting or missing model keeps its own error code."""
    # Memory on a 512 MB host: cap the detection input and recognise one text line at a time
    # (the library defaults batch 6 lines, about 70 MB more at peak on a scanned receipt).
    params = {'Global.use_cls': False,
              'Det.limit_type': 'max',
              'Det.limit_side_len': _int_env('LITE_OCR_DET_SIDE', 960, 320, 2048),
              'Rec.rec_batch_num': _int_env('LITE_OCR_REC_BATCH', 1, 1, 16),
              'EngineConfig.onnxruntime.use_cuda': False,
              'EngineConfig.onnxruntime.use_dml': False,
              **engine_threads()}
    params.update(_model_paths())
    return params


@contextmanager
def _ocr_session():
    """One OCR child for the pages read inside this block, started only if a page needs OCR."""
    outer = getattr(_current, 'session', None)
    if outer is not None:
        yield outer
        return
    with OcrSession() as session:
        _current.session = session
        try:
            yield session
        finally:
            _current.session = None


def warm_engine():
    """Check OCR end to end in a child that is then ended (optional, at startup). Returns the seconds taken.

    Nothing stays loaded: this proves the weights and libraries work, it does not make the first upload faster.
    """
    from PIL import Image, ImageDraw
    started = time.perf_counter()
    sample = Image.new('RGB', (320, 64), 'white')
    ImageDraw.Draw(sample).text((16, 16), 'OCR CHECK 123', fill='black', font_size=28)
    ocr_image(sample)
    return round(time.perf_counter() - started, 3)


def ocr_page_timeout():
    """Seconds for one page, child start included. Generous: it ends a hang, not a dense page on half a CPU."""
    return _int_env('LITE_OCR_TIMEOUT_SECONDS', 300, 1, 900)


def ocr_image(image):
    """OCR one prepared RGB PIL image, and close it. Returns (rows without order/page, seconds).

    One OCR child runs at a time in this process: OCR is CPU-bound, and that bounds memory on a
    small host. Another document waits here until the running one has finished its pages.
    """
    width, height = image.size
    timeout = ocr_page_timeout()
    try:
        with _ocr_session() as session:
            boxes, texts, scores, seconds = session.read(image, _engine_settings, timeout)
    except OcrChildError as exc:
        raise PageError(exc.code) from None
    rows = []
    for box, text, score in zip(boxes, texts, scores):
        text = ' '.join(text.split())
        if not text:
            continue
        polygon = [[min(max(float(x), 0.0), float(width)), min(max(float(y), 0.0), float(height))]
                   for x, y in box]
        xs, ys = zip(*polygon)
        if len(polygon) != 4 or min(xs) >= max(xs) or min(ys) >= max(ys):
            continue
        score = float(score)
        if not math.isfinite(score):
            continue
        rows.append({'text': text[:2000], 'box_polygon_pixels': polygon,
                     'engine_score': min(max(score, 0.0), 1.0), 'from_ocr': True})
    return rows, seconds


def prepare_image(image):
    """Upright RGB at an OCR-friendly size. Returns (image, transform record).

    Phone photos carry an EXIF orientation; it is applied here so text is upright.
    Very large photos are reduced and very small receipts enlarged, both uniformly,
    so evidence boxes keep the source aspect ratio.
    """
    from PIL import Image, ImageOps
    orientation = int(image.getexif().get(274, 1) or 1)
    upright = ImageOps.exif_transpose(image)
    if 'A' in upright.getbands() or upright.info.get('transparency') is not None:
        rgba = upright.convert('RGBA')
        flat = Image.new('RGB', rgba.size, 'white')
        flat.paste(rgba, mask=rgba.getchannel('A'))
        upright = flat
    else:
        upright = upright.convert('RGB')
    original = upright.size
    limit = _int_env('LITE_OCR_MAX_SIDE', 1280, 800, 4096)
    scale = 1.0
    if max(original) > limit:
        scale = limit / max(original)
    elif min(original) < 600:
        scale = min(3.0, math.ceil(800 / min(original)), limit / max(original))
        scale = max(scale, 1.0)
    if scale != 1.0:
        size = (max(1, round(original[0] * scale)), max(1, round(original[1] * scale)))
        upright = upright.resize(size, Image.Resampling.LANCZOS)
    return upright, {'exif_orientation': orientation, 'oriented_size': list(original),
                     'page_size': list(upright.size), 'scale': round(scale, 6)}


def _finish_page(number, source, size, rows, seconds, transform):
    return {'page': number, 'source': source, 'size': {'width': int(size[0]), 'height': int(size[1])},
            'coordinate_units': 'pixels', 'rows': rows, 'seconds': seconds, 'transform': transform}


def _image_pages(data, max_pages, max_pixels):
    from PIL import Image, ImageSequence, UnidentifiedImageError
    Image.MAX_IMAGE_PIXELS = max_pixels
    pages = []
    truncated = False
    try:
        with Image.open(io.BytesIO(data)) as image:
            for index, frame in enumerate(ImageSequence.Iterator(image)):
                if index >= max_pages:
                    truncated = True
                    break
                if frame.width * frame.height > max_pixels:
                    raise PageError('IMAGE_PIXEL_LIMIT')
                prepared, transform = prepare_image(frame)
                try:
                    rows, seconds = ocr_image(prepared)
                    pages.append(_finish_page(index + 1, 'ocr', prepared.size, rows, seconds, transform))
                finally:
                    prepared.close()
    except PageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError,
            Image.DecompressionBombError) as exc:
        raise PageError('INVALID_OR_UNSAFE_IMAGE') from exc
    return pages, truncated


def _largest_image_fraction(page, area):
    largest = 0.0
    for obj in page.get_objects():
        if obj.type == 3:  # FPDF_PAGEOBJ_IMAGE
            left, bottom, right, top = obj.get_bounds()
            largest = max(largest, max(0.0, right - left) * max(0.0, top - bottom) / area)
    return largest


def _text_layer_rows(textpage, width, height):
    """PDF text rectangles as rows, converted to the top-left RENDER_SCALE pixel frame."""
    rows = []
    for index in range(textpage.count_rects()):
        left, bottom, right, top = textpage.get_rect(index)
        text = ' '.join(textpage.get_text_bounded(left=left, bottom=bottom, right=right, top=top).split())
        if not text:
            continue
        x0, x1 = max(0.0, left) * RENDER_SCALE, min(width, right) * RENDER_SCALE
        y0, y1 = max(0.0, height - top) * RENDER_SCALE, min(height, height - bottom) * RENDER_SCALE
        if x0 >= x1 or y0 >= y1:
            continue
        rows.append({'text': text[:2000],
                     'box_polygon_pixels': [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                     'engine_score': 1.0, 'from_ocr': False})
    return rows


def _read_pdf_page(pdf, index, max_pixels):
    """Everything pdfium does for one page, under PDFIUM_LOCK.

    Returns (width, height, size, rows, seconds, rendered): text-layer rows for a
    digital page (rendered is None), or a rendered RGB copy for OCR (rows is None).
    The page and bitmap are closed before the lock is released; the copy is not
    backed by pdfium memory, so the caller can OCR it without the lock.
    """
    with PDFIUM_LOCK:
        page = pdf[index]
        try:
            width, height = page.get_size()
            if width <= 0 or height <= 0:
                raise PageError('INVALID_OR_UNREADABLE_PDF')
            size = (math.ceil(width * RENDER_SCALE), math.ceil(height * RENDER_SCALE))
            started = time.perf_counter()
            textpage = page.get_textpage()
            try:
                characters = len(textpage.get_text_range().strip())
                native = (characters >= MIN_TEXT_LAYER_CHARACTERS
                          and _largest_image_fraction(page, width * height) < MAX_TEXT_LAYER_IMAGE_FRACTION)
                rows = _text_layer_rows(textpage, width, height) if native else []
            finally:
                textpage.close()
            if native and rows:
                return width, height, size, rows, round(time.perf_counter() - started, 3), None
            if size[0] * size[1] > max_pixels:
                raise PageError('IMAGE_PIXEL_LIMIT')
            bitmap = page.render(scale=RENDER_SCALE)
            try:
                rendered = bitmap.to_pil().convert('RGB')  # A copy: to_pil() shares the bitmap buffer.
            finally:
                bitmap.close()
            return width, height, size, None, None, rendered
        finally:
            page.close()


def _pdf_pages(data, max_pages, max_pixels):
    """pdfium calls hold PDFIUM_LOCK page by page; OCR runs with the lock released,
    so concurrent inline workers overlap on OCR and the AI step."""
    import pypdfium2 as pdfium
    pages = []
    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
        except Exception as exc:
            raise PageError('INVALID_OR_UNREADABLE_PDF') from exc
        try:
            count = len(pdf)
        except BaseException:
            pdf.close()
            raise
    try:
        if count < 1:
            raise PageError('INVALID_OR_UNREADABLE_PDF')
        for index in range(min(count, max_pages)):
            width, height, size, rows, seconds, rendered = _read_pdf_page(pdf, index, max_pixels)
            transform = {'render_scale': RENDER_SCALE, 'pdf_size_points': [width, height]}
            if rendered is None:
                pages.append(_finish_page(index + 1, 'text_layer', size, rows, seconds, transform))
                continue
            try:
                rows, seconds = ocr_image(rendered)
                pages.append(_finish_page(index + 1, 'ocr', rendered.size, rows, seconds, transform))
            finally:
                rendered.close()
        return pages, count > max_pages
    finally:
        with PDFIUM_LOCK:
            pdf.close()


def _reading_order(rows):
    """Top-to-bottom, then left-to-right, tolerant of small vertical jitter in a line."""
    def key(row):
        xs, ys = zip(*row['box_polygon_pixels'])
        return (round((min(ys) + max(ys)) / 2 / 8), min(xs))
    return sorted(rows, key=key)


def load_pages(path):
    """Read every page of a supported file into ordered rows.

    Returns {'source_sha256', 'source_format', 'page_count', 'truncated', 'pages',
    'rows', 'versions', 'seconds'} where 'rows' is the flat, globally ordered list.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise PageError('UNSUPPORTED_EXTRACTION_FORMAT')
    max_bytes = _int_env('IMAGE_OCR_MAX_BYTES', 20 * 1024 * 1024, 1, 20 * 1024 * 1024)
    max_pixels = _int_env('IMAGE_OCR_MAX_PIXELS', 20_000_000, 1, 40_000_000)
    max_pages = _int_env('LITE_MAX_PAGES', 10, 1, 50)
    with path.open('rb') as handle:
        data = handle.read(max_bytes + 1)
    if not 0 < len(data) <= max_bytes:
        raise PageError('SOURCE_SIZE_LIMIT')
    started = time.perf_counter()
    if suffix in PDF_SUFFIXES and not data.lstrip()[:5].startswith(b'%PDF-'):
        raise PageError('SOURCE_FORMAT_MISMATCH')
    with _ocr_session():
        read = _pdf_pages if suffix in PDF_SUFFIXES else _image_pages
        pages, truncated = read(data, max_pages, max_pixels)
    flat = []
    for page in pages:
        ordered = _reading_order(page['rows'])
        for row in ordered:
            row['page'] = page['page']
            row['order'] = len(flat)
            flat.append(row)
        page['rows'] = ordered
    if len(flat) > 4000:
        raise PageError('OCR_RESULT_LIMIT')
    return {'source_sha256': hashlib.sha256(data).hexdigest(), 'source_format': suffix,
            'page_count': len(pages), 'truncated': truncated, 'pages': pages, 'rows': flat,
            'versions': engine_versions(), 'seconds': round(time.perf_counter() - started, 3)}


def _x_span(row):
    xs = [p[0] for p in row['box_polygon_pixels']]
    return min(xs), max(xs)


def _y_span(row):
    ys = [p[1] for p in row['box_polygon_pixels']]
    return min(ys), max(ys)


def _stacked(row, others):
    """True when `row` is a separate printed line stacked close to a row of the line.

    Text on one visual line never overlaps sideways, so two rows that share horizontal
    space and sit at clearly different heights are two lines (a large company name above
    its address). Rows at the same height that overlap are one line read twice by OCR
    as overlapping fragments ("... No.: DN-26" + "e No.: DN-2603-8414") and stay together:
    on the tuning set such fragments are offset by at most 0.13 of a row height, stacked
    lines by at least 0.23.
    """
    left, right = _x_span(row)
    top, bottom = _y_span(row)
    for other in others:
        other_left, other_right = _x_span(other)
        overlap = min(right, other_right) - max(left, other_left)
        if overlap <= 0.3 * max(1, min(right - left, other_right - other_left)):
            continue
        other_top, other_bottom = _y_span(other)
        height = max(1, min(bottom - top, other_bottom - other_top))
        if abs((top + bottom) / 2 - (other_top + other_bottom) / 2) > 0.2 * height:
            return True
    return False


def page_lines(page):
    """Group one page's rows into visual lines (lists of rows, left to right)."""
    lines = []
    for row in sorted(page['rows'], key=lambda r: (min(p[1] for p in r['box_polygon_pixels']),
                                                   min(p[0] for p in r['box_polygon_pixels']))):
        ys = [p[1] for p in row['box_polygon_pixels']]
        top, bottom = min(ys), max(ys)
        centre, height = (top + bottom) / 2, bottom - top
        for line in lines:
            if abs(line['centre'] - centre) <= 0.5 * min(line['height'], height) and not _stacked(row, line['rows']):
                line['rows'].append(row)
                line['centre'] = sum((min(p[1] for p in r['box_polygon_pixels'])
                                      + max(p[1] for p in r['box_polygon_pixels'])) / 2
                                     for r in line['rows']) / len(line['rows'])
                line['height'] = max(line['height'], height)
                break
        else:
            lines.append({'centre': centre, 'height': height, 'rows': [row]})
    lines.sort(key=lambda line: line['centre'])
    return [sorted(line['rows'], key=lambda r: min(p[0] for p in r['box_polygon_pixels'])) for line in lines]


def _repeated_join(first, second):
    """Length of the longest end of `first` that `second` starts with (at least 4 characters).

    OCR sometimes reads one printed value as two overlapping fragments, for example
    "Debit Note No.: DN-26" and "e No.: DN-2603-8414"; the repeated part is printed once.
    """
    for size in range(min(len(first), len(second)) - 1, 3, -1):
        if first.endswith(second[:size]):
            return size
    return 0


def layout_text(document):
    """Plain text that keeps the page's line and column structure for a text model.

    Returns (text, lines) where lines[i] is the list of rows printed on text line i
    (page headers have an empty list). Wide gaps on a line become ' | ' so labels
    and their values, or table columns, stay distinguishable.
    """
    text_lines, line_rows = [], []
    for page in document['pages']:
        if len(document['pages']) > 1:
            text_lines.append(f"=== Page {page['page']} ===")
            line_rows.append([])
        for rows in page_lines(page):
            parts = []
            previous_right = None
            for row in rows:
                xs = [p[0] for p in row['box_polygon_pixels']]
                left, right = min(xs), max(xs)
                character = (right - left) / max(1, len(row['text']))
                text = row['text']
                if previous_right is not None:
                    shared = _repeated_join(parts[-1], text) if left < previous_right else 0
                    if shared:
                        text = text[shared:]  # One text read twice by OCR as overlapping fragments.
                    else:
                        parts.append(' | ' if left - previous_right > 2.5 * character else ' ')
                parts.append(text)
                previous_right = max(right, previous_right or right)
            text_lines.append(''.join(parts))
            line_rows.append(rows)
    return '\n'.join(text_lines), line_rows
