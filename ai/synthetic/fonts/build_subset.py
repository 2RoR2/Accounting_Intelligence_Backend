"""Rebuild the cut-down Noto Sans SC in ai/synthetic/fonts/noto-sans-sc (DATA-03). A developer step only.

usage (fontTools is not a project dependency, so install it somewhere temporary first):
  python -m pip install --target <TMP>/ft fonttools
  PYTHONPATH=<TMP>/ft python ai/synthetic/fonts/build_subset.py <path to NotoSansSC[wght].ttf>

The source is the variable font in google/fonts (ofl/notosanssc), under the SIL Open Font License 1.1. This
makes static Regular (weight 400) and Bold (weight 700) instances and keeps only Latin, general punctuation, the
fullwidth forms and every Chinese character used in the Python files under ai/synthetic/world/. Run it again
after adding Chinese text there: tests/unit/ai/test_world_styles.py fails while a character has no glyph.

The OFL allows modified versions under the same licence; the reserved font name of the source is "Source",
which the name "Noto Sans SC" does not use.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORLD = HERE.parent / 'world'
OUT = HERE / 'noto-sans-sc'
RANGES = [(0x20, 0x7E), (0xA0, 0x17F), (0x2010, 0x2027), (0x2030, 0x203A), (0x20AC, 0x20AC), (0x2122, 0x2122),
          (0x3000, 0x303F), (0xFF01, 0xFF5E)]
CJK = re.compile(r'[㐀-䶿一-鿿]')


def chinese_characters() -> set[int]:
    found: set[int] = set()
    for path in sorted(WORLD.rglob('*.py')):
        found.update(ord(char) for char in CJK.findall(path.read_text(encoding='utf-8')))
    return found


def build(source: Path) -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    keep = {code for low, high in RANGES for code in range(low, high + 1)} | chinese_characters()
    OUT.mkdir(exist_ok=True)
    for style, weight in (('Regular', 400), ('Bold', 700)):
        font = instantiateVariableFont(TTFont(str(source)), {'wght': weight})
        names = {1: 'Noto Sans SC', 2: style, 4: f'Noto Sans SC {style}', 6: f'NotoSansSC-{style}',
                 3: f'NotoSansSC-{style};DATA-03 subset'}
        for record in font['name'].names:
            if record.nameID in names:
                record.string = names[record.nameID]
        font['OS/2'].usWeightClass = weight
        options = subset.Options()
        options.hinting = False
        options.name_IDs = ['*']
        options.notdef_outline = True
        options.layout_features = ['kern', 'liga', 'locl']
        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=sorted(keep))
        subsetter.subset(font)
        target = OUT / f'NotoSansSC-{style}.ttf'
        font.save(str(target))
        print(f'{target.relative_to(HERE.parents[2]).as_posix()}: {len(keep)} code points, '
              f'{target.stat().st_size:,} bytes')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]))
