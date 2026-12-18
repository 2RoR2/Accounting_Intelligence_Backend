"""A small QR code encoder for the e-Invoice style (DATA-03), so no QR library is added.

Byte mode, error correction level M, versions 1 to 6 (up to 106 bytes), chosen automatically. The mask is the
one with the lowest penalty under the standard's rules 1, 2 and 4 (rule 3, finder-like runs, is left out: it only
changes which valid mask is picked). Follows ISO/IEC 18004 as Project Nayuki's reference implementation lays it out.

    modules = encode('https://e-invoice.example/sample/ABC')   # list of rows of bools, True is dark
"""
from __future__ import annotations

from itertools import pairwise

# Error correction level M, per version: (EC codewords per block, number of blocks, data codewords per block).
# Versions 1 to 6 have one block size each, so the interleaving needs no short blocks.
_LEVEL_M = {1: (10, 1, 16), 2: (16, 1, 28), 3: (26, 1, 44), 4: (18, 2, 32), 5: (24, 2, 43), 6: (16, 4, 27)}
_ALIGNMENT = {1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30), 6: (6, 34)}
_FORMAT_M = 0b00  # the two format bits of level M


def _gf_multiply(x: int, y: int) -> int:
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree: int) -> list[int]:
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_multiply(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_multiply(root, 0x02)
    return result


def _rs_remainder(data: list[int], divisor: list[int]) -> list[int]:
    result = [0] * len(divisor)
    for byte in data:
        factor = byte ^ result.pop(0)
        result.append(0)
        for i, coefficient in enumerate(divisor):
            result[i] ^= _gf_multiply(coefficient, factor)
    return result


def _codewords(payload: bytes) -> tuple[int, list[int]]:
    for version, (ec, blocks, per_block) in _LEVEL_M.items():
        capacity = blocks * per_block
        if 4 + 8 + 8 * len(payload) <= capacity * 8:
            break
    else:
        raise ValueError(f'QR payload of {len(payload)} bytes is too long for versions 1 to 6')
    bits = [0, 1, 0, 0] + [(len(payload) >> i) & 1 for i in reversed(range(8))]
    for byte in payload:
        bits += [(byte >> i) & 1 for i in reversed(range(8))]
    bits += [0] * min(4, capacity * 8 - len(bits))  # terminator
    bits += [0] * (-len(bits) % 8)
    data = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(data) < capacity:
        data.append(pad)
        pad ^= 0xEC ^ 0x11
    divisor = _rs_divisor(ec)
    split = [data[i * per_block:(i + 1) * per_block] for i in range(blocks)]
    ecc = [_rs_remainder(block, divisor) for block in split]
    interleaved = [block[i] for i in range(per_block) for block in split]
    interleaved += [block[i] for i in range(ec) for block in ecc]
    return version, interleaved


class _Grid:
    def __init__(self, version: int):
        self.size = version * 4 + 17
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]

    def set(self, x: int, y: int, dark: bool) -> None:
        self.dark[y][x] = dark
        self.fixed[y][x] = True

    def function_patterns(self, version: int) -> None:
        size = self.size
        for i in range(size):  # timing patterns
            self.set(6, i, i % 2 == 0)
            self.set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):  # finder patterns and their separators
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < size and 0 <= y < size:
                        self.set(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        positions = _ALIGNMENT[version]
        last = len(positions) - 1
        for i, cx in enumerate(positions):
            for j, cy in enumerate(positions):
                if (i, j) in ((0, 0), (0, last), (last, 0)):
                    continue  # these would overlap a finder pattern
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.set(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
        self.format_bits(0)  # reserve the format areas; overwritten once the mask is chosen

    def format_bits(self, mask: int) -> None:
        data = _FORMAT_M << 3 | mask
        remainder = data
        for _ in range(10):
            remainder = (remainder << 1) ^ ((remainder >> 9) * 0x537)
        bits = (data << 10 | remainder) ^ 0x5412
        bit = [(bits >> i) & 1 == 1 for i in range(15)]
        size = self.size
        for i in range(6):
            self.set(8, i, bit[i])
        self.set(8, 7, bit[6])
        self.set(8, 8, bit[7])
        self.set(7, 8, bit[8])
        for i in range(9, 15):
            self.set(14 - i, 8, bit[i])
        for i in range(8):
            self.set(size - 1 - i, 8, bit[i])
        for i in range(8, 15):
            self.set(8, size - 15 + i, bit[i])
        self.set(8, size - 8, True)  # the dark module

    def place(self, codewords: list[int]) -> None:
        size, index, total = self.size, 0, len(codewords) * 8
        right = size - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vertical in range(size):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = size - 1 - vertical if upward else vertical
                    if not self.fixed[y][x] and index < total:
                        self.dark[y][x] = (codewords[index >> 3] >> (7 - (index & 7))) & 1 == 1
                        index += 1
            right -= 2

    def masked(self, mask: int) -> list[list[bool]]:
        rule = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
                lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
                lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
                lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)[mask]
        return [[self.dark[y][x] ^ (not self.fixed[y][x] and rule(x, y)) for x in range(self.size)]
                for y in range(self.size)]


def _penalty(modules: list[list[bool]]) -> int:
    size, score = len(modules), 0
    for lines in (modules, [list(column) for column in zip(*modules)]):
        for line in lines:  # rule 1: runs of five or more of one colour
            run = 1
            for a, b in pairwise(line):
                if a == b:
                    run += 1
                else:
                    score += run - 2 if run >= 5 else 0
                    run = 1
            score += run - 2 if run >= 5 else 0
    for y in range(size - 1):  # rule 2: 2x2 blocks of one colour
        for x in range(size - 1):
            if modules[y][x] == modules[y][x + 1] == modules[y + 1][x] == modules[y + 1][x + 1]:
                score += 3
    dark = sum(map(sum, modules))  # rule 4: balance of dark and light
    score += 10 * (abs(dark * 20 - size * size * 10) // (size * size))
    return score


def encode(text: str) -> list[list[bool]]:
    """The QR symbol for ``text`` (UTF-8, byte mode, level M), without the quiet zone. True is dark."""
    version, codewords = _codewords(text.encode('utf-8'))
    grid = _Grid(version)
    grid.function_patterns(version)
    grid.place(codewords)
    best = None
    for mask in range(8):
        grid.format_bits(mask)
        modules = grid.masked(mask)
        score = _penalty(modules)
        if best is None or score < best[0]:
            best = (score, mask, modules)
    assert best is not None
    grid.format_bits(best[1])
    return grid.masked(best[1])
