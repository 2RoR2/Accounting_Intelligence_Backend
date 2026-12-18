"""Drawing primitives for fictional demo documents: a page model, fonts, and "scan" / "phone photo" effects.

Moved out of docs/demo/build_demo_pack.py (which still re-exports them) so application code, such as the AI and close
demo cases in services/, can draw realistic pages without importing from docs/. Needs Pillow and numpy.

A `Canvas` holds text, lines and boxes in PDF points (y from the top) and renders either to a one-page PDF with a
real text layer (Helvetica / Courier) or to a PIL image. Everything drawn with it is deterministic: the scan and photo
effects take a seed, so the same document always produces the same bytes on the same machine.

DATA-03 adds three effects for any PIL picture, used by the document styles in ai/synthetic/world/styles/: `fade`
(thermal paper losing its ink unevenly and yellowing), `skew` (a page fed or held crooked: keystone, shear and
rotation) and `photo` (a phone photo of a page on a surface, with shadow, uneven light and blur). Each takes a seed.
"""
from __future__ import annotations

import random

FONT_FILES = {
    ("sans", False): ("arial.ttf", "DejaVuSans.ttf"), ("sans", True): ("arialbd.ttf", "DejaVuSans-Bold.ttf"),
    ("mono", False): ("cour.ttf", "DejaVuSansMono.ttf"), ("mono", True): ("courbd.ttf", "DejaVuSansMono-Bold.ttf"),
}
_cache = {}


def font(kind, bold, size):
    from PIL import ImageFont

    key = (kind, bold, round(size * 4))
    if key not in _cache:
        for name in FONT_FILES[(kind, bold)]:
            try:
                _cache[key] = ImageFont.truetype(name, size)
                break
            except OSError:
                continue
        else:
            try:  # Pillow 10.1+ ships a scalable default font
                _cache[key] = ImageFont.load_default(size=size)
            except TypeError:
                _cache[key] = ImageFont.load_default()
    return _cache[key]


def text_width(value, size, bold=False, kind="sans"):
    return font(kind, bold, 100).getlength(value) * size / 100


class Canvas:
    """Text, lines and boxes in PDF points (y from the top). Renders to a text PDF or to a PIL image."""

    def __init__(self, width, height):
        self.width, self.height, self.ops = width, height, []

    def text(self, x, y, value, size=10, bold=False, align="left", kind="sans", grey=0.0):
        width = text_width(value, size, bold, kind)
        x = x - width if align == "right" else x - width / 2 if align == "center" else x
        self.ops.append(("text", x, y, str(value), size, bold, kind, grey))

    def line(self, x1, y1, x2, y2, width=0.6, grey=0.0):
        self.ops.append(("line", x1, y1, x2, y2, width, grey))

    def box(self, x, y, w, h, fill=None, stroke=0.0, width=0.6):
        self.ops.append(("box", x, y, w, h, fill, stroke, width))

    def texts(self):
        """Every string drawn on the page, in drawing order (used by tests and checks)."""
        return [op[3] for op in self.ops if op[0] == "text"]

    # -- PDF (real text layer, Helvetica / Courier) -------------------------------------------
    def pdf(self):
        def esc(value):
            return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

        stream = ""
        for op in self.ops:
            if op[0] == "text":
                _, x, y, value, size, bold, kind, grey = op
                face = {("sans", False): "F1", ("sans", True): "F2", ("mono", False): "F3", ("mono", True): "F4"}[(kind, bold)]
                stream += f"{grey:.2f} g BT /{face} {size} Tf {x:.2f} {self.height - y - size * 0.8:.2f} Td ({esc(value)}) Tj ET\n"
            elif op[0] == "line":
                _, x1, y1, x2, y2, width, grey = op
                stream += f"{grey:.2f} G {width} w {x1:.2f} {self.height - y1:.2f} m {x2:.2f} {self.height - y2:.2f} l S\n"
            else:
                _, x, y, w, h, fill, stroke, width = op
                if fill is not None:
                    stream += f"{fill:.2f} g {x:.2f} {self.height - y - h:.2f} {w:.2f} {h:.2f} re f\n"
                if stroke is not None:
                    stream += f"{stroke:.2f} G {width} w {x:.2f} {self.height - y - h:.2f} {w:.2f} {h:.2f} re S\n"
        data = stream.encode("cp1252", "replace")
        fonts = ["Helvetica", "Helvetica-Bold", "Courier", "Courier-Bold"]
        objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                   (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.width:g} {self.height:g}] /Resources << /Font << "
                    + " ".join(f"/F{i + 1} {4 + i} 0 R" for i in range(4)) + f" >> >> /Contents {4 + len(fonts)} 0 R >>").encode()]
        objects += [f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} /Encoding /WinAnsiEncoding >>".encode() for name in fonts]
        objects.append(f"<< /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream")
        out, offsets = b"%PDF-1.4\n", []
        for number, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
        out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return out

    # -- raster ---------------------------------------------------------------------------------
    def image(self, scale=2.4, paper=(252, 252, 250)):
        from PIL import Image, ImageDraw

        picture = Image.new("RGB", (round(self.width * scale), round(self.height * scale)), paper)
        draw = ImageDraw.Draw(picture)
        gray = lambda g: (round(g * 255),) * 3  # noqa: E731
        for op in self.ops:
            if op[0] == "text":
                _, x, y, value, size, bold, kind, grey = op
                draw.text((x * scale, y * scale), value, font=font(kind, bold, size * scale), fill=gray(grey))
            elif op[0] == "line":
                _, x1, y1, x2, y2, width, grey = op
                draw.line((x1 * scale, y1 * scale, x2 * scale, y2 * scale), fill=gray(grey), width=max(1, round(width * scale)))
            else:
                _, x, y, w, h, fill, stroke, width = op
                draw.rectangle((x * scale, y * scale, (x + w) * scale, (y + h) * scale),
                               fill=None if fill is None else gray(fill), outline=None if stroke is None else gray(stroke),
                               width=max(1, round(width * scale)))
        return picture


# --------------------------------------------------------------------------- degrade to a "scan" / "photo"
def scan(picture, seed, angle=1.1, noise=7, blur=0.6):
    """A flatbed / photocopier look: grey bed margin, slight skew, uneven light, noise and dust."""
    import numpy as np
    from PIL import Image, ImageFilter

    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    desk = Image.new("RGB", (picture.width + 120, picture.height + 120), (205, 205, 200))
    desk.paste(picture, (60, 60))
    desk = desk.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(205, 205, 200))
    array = np.asarray(desk).astype("float32")
    array = array * np.linspace(1.0, 0.86, array.shape[1])[None, :, None]  # uneven lighting
    array = array * 0.94 + 6
    array += np_rng.normal(0, noise, array.shape)
    for _ in range(40):  # a few specks of dust
        cx, cy = rng.randrange(array.shape[1]), rng.randrange(array.shape[0])
        array[cy:cy + 2, cx:cx + 2] -= 70
    return Image.fromarray(np.clip(array, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(blur))


def photo_of_receipt(page, seed, scale=4.0, angle=-1.8, paper=(250, 249, 244)):
    """A phone photo of a paper slip lying on a wooden desk: curl, shadow, tilt and light fall-off."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter

    rng = np.random.default_rng(seed)
    receipt = page.image(scale=scale, paper=paper)
    arr = np.asarray(receipt).astype("float32")  # thermal paper curls: a slight sideways bow
    bow = (np.sin(np.linspace(0, np.pi, arr.shape[0])) * 7).astype(int)
    for row in range(arr.shape[0]):
        arr[row] = np.roll(arr[row], bow[row], axis=0)
    receipt = Image.fromarray(np.clip(arr * 0.9 + 12, 0, 255).astype("uint8"))
    desk = (96, 78, 62)
    canvas = Image.new("RGB", (receipt.width + 560, receipt.height + 420), desk)
    draw = ImageDraw.Draw(canvas)
    for stripe in range(0, canvas.height, 9):  # wood grain
        draw.line((0, stripe, canvas.width, stripe + int(rng.integers(-2, 3))),
                  fill=(88 + int(rng.integers(0, 16)), 72, 56), width=2)
    shadow = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(shadow).rectangle((300, 240, 300 + receipt.width, 240 + receipt.height), fill=120)
    canvas.paste((20, 14, 8), (28, 22), shadow.filter(ImageFilter.GaussianBlur(26)))
    canvas.paste(receipt, (280, 200))
    canvas = canvas.rotate(angle, resample=Image.BICUBIC, fillcolor=desk)
    array = np.asarray(canvas).astype("float32")
    array = array * np.linspace(1.0, 0.82, array.shape[0])[:, None, None]  # light falls off down the frame
    array += rng.normal(0, 6, array.shape)
    return Image.fromarray(np.clip(array, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.9))


def _smooth_noise(rng, height, width, cells=6):
    """Low-frequency noise in [0, 1]: a small random grid scaled up smoothly (blotches, uneven light)."""
    import numpy as np
    from PIL import Image

    across = max(2, round(cells * width / max(height, 1)))
    small = (rng.random((cells, across)) * 255).astype('uint8')
    return np.asarray(Image.fromarray(small).resize((width, height), Image.BICUBIC)).astype('float32') / 255


def fade(picture, seed, strength=0.55, paper=(246, 241, 222), ink=(58, 52, 66)):
    """Aged thermal paper (DATA-03): the print lightens unevenly and the paper yellows.

    The ink fades more towards one end of the slip, in streaks along the print head's columns and in soft
    blotches, but never disappears completely (at most 85% of it goes), so the slip stays readable in places.
    ``strength`` 0 leaves the ink as it is; 1 is a slip left in a hot car for a month.
    """
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(seed)
    array = np.asarray(picture.convert('RGB')).astype('float32')
    height, width = array.shape[:2]
    amount = 1 - array.mean(axis=2) / 255  # 0 is bare paper, 1 is solid ink
    start, end = sorted(rng.uniform(0.1, 0.9, 2))
    ramp = np.linspace(start, end, height) if rng.random() < 0.5 else np.linspace(end, start, height)
    streaks = np.repeat(rng.random(max(2, width // 6 + 1)), 6)[:width][None, :]
    blotches = _smooth_noise(rng, height, width)
    loss = np.clip(strength * (0.55 * ramp[:, None] + 0.2 * streaks + 0.45 * blotches), 0, 0.85)
    amount = amount * (1 - loss)
    tint = _smooth_noise(rng, height, width, cells=4)[:, :, None] * 8 - 4  # mottled yellowing
    base = np.array(paper, dtype='float32')[None, None, :] + tint
    out = base * (1 - amount[:, :, None]) + np.array(ink, dtype='float32')[None, None, :] * amount[:, :, None]
    return Image.fromarray(np.clip(out, 0, 255).astype('uint8'))


def _perspective(source, target):
    """PIL PERSPECTIVE coefficients that map each point of ``target`` (output) back to ``source`` (input)."""
    import numpy as np

    rows, values = [], []
    for (x, y), (u, v) in zip(target, source):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        values += [u, v]
    return tuple(np.linalg.solve(np.array(rows, dtype='float64'), np.array(values, dtype='float64')))


def skew(picture, seed, angle=None, shear=None, keystone=None, background=(205, 205, 200)):
    """A page fed or held crooked (DATA-03): a keystone (one edge narrower, as when photographed at an
    angle), a sideways shear and a tilt. Values not given are drawn from ``seed``: the tilt up to 7 degrees,
    the shear up to 8% and the keystone up to 9% of the width."""
    from PIL import Image

    rng = random.Random(seed)
    angle = rng.uniform(-7, 7) if angle is None else angle
    shear = rng.uniform(-0.08, 0.08) if shear is None else shear
    keystone = rng.uniform(0.02, 0.09) if keystone is None else keystone
    margin = round(0.12 * max(picture.size))
    framed = Image.new('RGB', (picture.width + 2 * margin, picture.height + 2 * margin), background)
    framed.paste(picture.convert('RGB'), (margin, margin))
    w, h = picture.size
    corners = [(margin, margin), (margin + w, margin), (margin + w, margin + h), (margin, margin + h)]
    inset, lean = keystone * w, shear * h
    far_top = rng.random() < 0.5  # which edge is further from the camera, and so narrower
    top, bottom = (inset, 0) if far_top else (0, inset)
    moved = [(margin + lean + top, margin), (margin + w + lean - top, margin),
             (margin + w - bottom, margin + h), (margin + bottom, margin + h)]
    warped = framed.transform(framed.size, Image.PERSPECTIVE, _perspective(corners, moved), Image.BICUBIC,
                              fillcolor=background)
    return warped.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=background)


# Surfaces a phone photo is taken on: (base colour, grain colour).
SURFACES = {'wood': ((96, 78, 62), (88, 72, 56)), 'desk': ((168, 164, 156), (158, 154, 146)),
            'dark': ((46, 44, 48), (40, 38, 42)), 'cloth': ((120, 132, 150), (112, 124, 142))}


def photo(picture, seed, surface=None, scale=1.0):
    """A phone photo of any page lying on a surface (DATA-03): a slight perspective, a soft shadow, a warm
    colour cast, light falling off across the frame, sensor noise and a little blur. ``photo_of_receipt``
    keeps its own look for the older demo cases; this one takes an image of any size."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter

    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    surface = surface or rng.choice(sorted(SURFACES))
    base, grain = SURFACES[surface]
    page = picture.convert('RGB')
    if scale != 1.0:
        page = page.resize((round(page.width * scale), round(page.height * scale)), Image.LANCZOS)
    pad = round(0.12 * max(page.size))
    canvas = Image.new('RGB', (page.width + 2 * pad, page.height + 2 * pad), base)
    draw = ImageDraw.Draw(canvas)
    for stripe in range(0, canvas.height, 7):  # the grain of the surface
        shade = rng.randint(-6, 6)
        draw.line((0, stripe, canvas.width, stripe + rng.randint(-2, 2)),
                  fill=tuple(max(0, min(255, c + shade)) for c in grain), width=2)
    shadow = Image.new('L', canvas.size, 0)
    offset = max(2, round(0.015 * max(page.size)))
    ImageDraw.Draw(shadow).rectangle((pad + offset, pad + offset, pad + page.width + offset,
                                      pad + page.height + offset), fill=130)
    canvas.paste((12, 10, 8), (0, 0), shadow.filter(ImageFilter.GaussianBlur(offset * 1.5)))
    canvas.paste(page, (pad, pad))
    canvas = skew(canvas, rng.randrange(1 << 30), angle=rng.uniform(-4, 4), shear=rng.uniform(-0.03, 0.03),
                  keystone=rng.uniform(0.01, 0.05), background=base)
    array = np.asarray(canvas).astype('float32')
    height, width = array.shape[:2]
    light = 1.0 - 0.22 * _smooth_noise(np_rng, height, width, cells=3)  # uneven room light
    falloff = rng.uniform(0.78, 0.92)
    if rng.random() < 0.5:
        light *= np.linspace(1.0, falloff, width)[None, :]
    else:
        light *= np.linspace(1.0, falloff, height)[:, None]
    array = array * light[:, :, None] * np.array([1.03, 1.0, 0.93], dtype='float32')[None, None, :]  # warm cast
    array += np_rng.normal(0, 5, array.shape)
    return Image.fromarray(np.clip(array, 0, 255).astype('uint8')).filter(ImageFilter.GaussianBlur(0.8))


def jpeg(picture, quality=85) -> bytes:
    """Encode a PIL image as a JPEG (deterministic for the same pixels)."""
    import io

    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=quality, optimize=True)
    return buffer.getvalue()
