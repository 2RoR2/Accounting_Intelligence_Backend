"""EVD-01: a source page drawn with the boxes stored when the document was read."""
from __future__ import annotations

from io import BytesIO

import pytest
from evidence_sample import picture
from PIL import Image

from services.evidence.marks import MAX_SIDE, Box, MarkError, render_marked_page
from services.routes.erp.pdf import PdfCanvas

SIZE = {"width": 1000, "height": 1400}


def _box(l=100, t=200, r=500, b=300, *, size=SIZE, low=False):
    return Box(l, t, r, b, size["width"], size["height"], low=low)


def _open(data):
    return Image.open(BytesIO(data)).convert("RGB")


def _is_marked(pixel):
    return max(pixel) - min(pixel) > 25 or min(pixel) < 170


def _marked_bounds(image):
    """The smallest rectangle, as fractions of the page, that holds every pixel that is not plain paper."""
    mask = image.convert("L").point(lambda v: 255 if v < 200 else 0)
    left, top, right, bottom = mask.getbbox()
    return left / image.width, top / image.height, right / image.width, bottom / image.height


def test_the_box_lands_where_it_was_stored_whatever_size_the_page_is_drawn_at():
    for width, height in ((1000, 1400), (3000, 4200), (500, 700)):
        image = _open(render_marked_page(picture(width, height), 1, [_box()]))
        assert max(image.size) <= MAX_SIDE
        for found, stored in zip(_marked_bounds(image), (0.1, 200 / 1400, 0.5, 300 / 1400)):
            assert abs(found - stored) < 0.01, (width, height)


def test_only_a_low_score_is_highlighted():
    plain = _open(render_marked_page(picture(), 1, [_box()]))
    low = _open(render_marked_page(picture(), 1, [_box(low=True)]))
    centre = (round(plain.width * 0.3), round(plain.height * 250 / 1400))
    assert min(plain.getpixel(centre)) > 240  # an outline only: the paper inside is untouched
    red, green, blue = low.getpixel(centre)
    assert blue < 200 < min(red, green)  # yellow inside


def test_a_highlight_does_not_hide_the_print_under_it():
    source = Image.new("RGB", (1000, 1400), "white")
    source.paste((0, 0, 0), (280, 240, 320, 260))
    out = BytesIO()
    source.save(out, "PNG")
    image = _open(render_marked_page(out.getvalue(), 1, [_box(low=True)]))
    assert max(image.getpixel((round(image.width * 0.3), round(image.height * 250 / 1400)))) < 90


def test_a_phone_photo_is_turned_upright_before_the_box_is_drawn():
    # Orientation 6: the stored pixels are 1400 x 1000 and the upright page is 1000 x 1400.
    image = _open(render_marked_page(picture(1400, 1000, kind="JPEG", exif_orientation=6), 1, [_box()]))
    assert image.height > image.width
    assert abs(_marked_bounds(image)[0] - 0.1) < 0.01


def test_a_pdf_page_is_drawn_by_its_number():
    canvas = PdfCanvas()
    canvas.text(50, 50, "first")
    canvas.new_page()
    canvas.rect(297, 421, 100, 100, fill_gray=0)
    image = _open(render_marked_page(canvas.to_bytes(), 2, []))
    assert _marked_bounds(image)[0] == pytest.approx(297 / 595, abs=0.01)
    points = Box(100, 100, 300, 200, 595, 842)
    _, _, right, bottom = _marked_bounds(_open(render_marked_page(canvas.to_bytes(), 1, [points])))
    assert (right, bottom) == (pytest.approx(300 / 595, abs=0.01), pytest.approx(200 / 842, abs=0.01))


@pytest.mark.parametrize("data,page", [(b"not a picture", 1), (b"%PDF-1.4 broken", 1), (picture(50, 50), 2),
                                       (picture(50, 50), 0), (b"", 1)])
def test_a_page_that_cannot_be_drawn_says_so(data, page):
    with pytest.raises(MarkError):
        render_marked_page(data, page, [_box()])


def test_a_huge_page_is_refused_before_it_is_decoded(monkeypatch):
    monkeypatch.setattr("services.evidence.marks.MAX_PIXELS", 1000)
    with pytest.raises(MarkError):
        render_marked_page(picture(100, 100), 1, [])


@pytest.mark.parametrize("box", [(-1, 0, 10, 10), (0, 0, 1001, 10), (10, 10, 10, 20), (10, 20, 30, 10),
                                 (0, 0, 10, 1401), (0, 0, float("nan"), 10)])
def test_a_box_that_does_not_fit_its_page_is_not_a_box(box):
    assert Box.stored(dict(zip("ltrb", box)), SIZE) is None


@pytest.mark.parametrize("box,size", [(None, SIZE), ({"l": 1}, SIZE), ("text", SIZE), ({"l": 1, "t": 1, "r": 2, "b": 2}, None),
                                      ({"l": 1, "t": 1, "r": 2, "b": 2}, {"width": 0, "height": 0}),
                                      ({"l": 1, "t": 1, "r": 2, "b": 2, "coord_origin": "BOTTOMLEFT"}, SIZE)])
def test_a_stored_box_that_cannot_be_read_is_not_guessed(box, size):
    assert Box.stored(box, size) is None


def test_the_same_page_gives_the_same_bytes():
    first, second = (render_marked_page(picture(), 1, [_box(), _box(600, 600, 700, 700, low=True)]) for _ in range(2))
    assert first == second
