"""Drawing primitives for fictional demo documents: a page model, fonts, and "scan" / "phone photo" effects.

Moved out of docs/demo/build_demo_pack.py (which still re-exports them) so application code, such as the AI and close
demo cases in services/, can draw realistic pages without importing from docs/. Needs Pillow and numpy.

A `Canvas` holds text, lines and boxes in PDF points (y from the top) and renders either to a one-page PDF with a
real text layer (Helvetica / Courier) or to a PIL image. Everything drawn with it is deterministic: the scan and photo
effects take a seed, so the same document always produces the same bytes on the same machine.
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


def jpeg(picture, quality=85) -> bytes:
    """Encode a PIL image as a JPEG (deterministic for the same pixels)."""
    import io

    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=quality, optimize=True)
    return buffer.getvalue()
