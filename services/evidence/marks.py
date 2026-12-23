"""Draw one page of a source document with the boxes stored when the document was read.

A stored box is kept with the size of the page it was measured on, so it is placed as a fraction of the page and lands
right whatever size the page is drawn at. A box that cannot be read or does not fit its page is never guessed.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO

from services.extraction.pdfium_lock import PDFIUM_LOCK

MAX_SIDE = 1100            # pixels on the longer side of the drawn page: readable, and about 100 KB
MAX_PIXELS = 60_000_000    # a larger picture is refused before it is decoded
JPEG_QUALITY = 80
OUTLINE = (70, 105, 160)
LOW_OUTLINE = (205, 90, 0)
LOW_FILL = (255, 235, 120)


class MarkError(Exception):
    """The page cannot be drawn."""


@dataclass(frozen=True)
class Box:
    left: float
    top: float
    right: float
    bottom: float
    page_width: float
    page_height: float
    low: bool = False

    @classmethod
    def stored(cls, box, size, *, low=False) -> Box | None:
        """The box as stored in `field_predictions.evidence`, or None when it cannot be trusted."""
        if not isinstance(box, Mapping) or not isinstance(size, Mapping) or box.get("coord_origin", "TOPLEFT") != "TOPLEFT":
            return None
        try:
            left, top, right, bottom = (float(box[side]) for side in "ltrb")
            width, height = float(size["width"]), float(size["height"])
        except (KeyError, TypeError, ValueError):
            return None
        if not all(map(math.isfinite, (left, top, right, bottom, width, height))):
            return None
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            return None
        return cls(left, top, right, bottom, width, height, low)


def render_marked_page(data: bytes, page: int, boxes) -> bytes:
    """Page `page` (from 1) of a PDF or picture as a JPEG, an outline round each box and a highlight on low scores."""
    from PIL import Image, ImageChops, ImageDraw

    if page < 1:
        raise MarkError("The document has no such page.")
    image = _pdf_page(data, page) if data[:5] == b"%PDF-" else _picture(data, page)
    draw = ImageDraw.Draw(image)
    for box in sorted(boxes, key=lambda b: b.low):  # a highlight is drawn last, on top
        across, down = image.width / box.page_width, image.height / box.page_height
        area = (round(box.left * across), round(box.top * down),
                max(round(box.right * across), round(box.left * across) + 1),
                max(round(box.bottom * down), round(box.top * down) + 1))
        if box.low:
            under = image.crop(area)
            image.paste(ImageChops.multiply(under, Image.new("RGB", under.size, LOW_FILL)), area)
        draw.rectangle(area, outline=LOW_OUTLINE if box.low else OUTLINE, width=3 if box.low else 2)
    out = BytesIO()
    image.save(out, "JPEG", quality=JPEG_QUALITY)
    return out.getvalue()


def _picture(data, page):
    from PIL import Image, ImageOps

    try:
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > MAX_PIXELS:
                raise MarkError("The picture is too large to draw.")
            source.seek(page - 1)
            upright = ImageOps.exif_transpose(source)  # the reader measured its boxes on the upright picture
            if "A" in upright.getbands() or "transparency" in upright.info:
                upright = upright.convert("RGBA")
                paper = Image.new("RGB", upright.size, "white")
                paper.paste(upright, mask=upright.getchannel("A"))
                upright = paper
            upright = upright.convert("RGB")
    except MarkError:
        raise
    except Exception as exc:  # Pillow raises many types for a damaged file
        raise MarkError("The picture cannot be read.") from exc
    upright.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    return upright


def _pdf_page(data, page):
    import pypdfium2 as pdfium

    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
        except Exception as exc:
            raise MarkError("The PDF cannot be read.") from exc
        try:
            if page > len(pdf):
                raise MarkError("The document has no such page.")
            sheet = pdf[page - 1]
            try:
                bitmap = sheet.render(scale=MAX_SIDE / max(*sheet.get_size(), 1))
                try:
                    return bitmap.to_pil().convert("RGB")  # a copy: to_pil() shares the bitmap's memory
                finally:
                    bitmap.close()
            finally:
                sheet.close()
        except MarkError:
            raise
        except Exception as exc:
            raise MarkError("The PDF page cannot be drawn.") from exc
        finally:
            pdf.close()
