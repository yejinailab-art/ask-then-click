"""Small PNG writer, so taking a picture needs no extra package."""

from __future__ import annotations

import struct
import zlib

from ..mask import has_secret
from ..view import Mark


def paint_out(raw: bytearray, size: tuple[int, int], scale: float, box: tuple[int, int, int, int], marks: list[Mark]) -> int:
    """Blacks out password fields and anything whose text looks like a secret. Returns how many were covered."""
    wide, high = size
    covered = 0
    for m in marks:
        if not (m.secret or has_secret(m.name) or has_secret(m.value)):
            continue
        x, y, w, h = m.box
        left = max(0, int((x - box[0]) * scale) - 2)
        right = min(wide, int((x - box[0] + w) * scale) + 3)
        top = max(0, int((y - box[1]) * scale) - 2)
        bottom = min(high, int((y - box[1] + h) * scale) + 3)
        if right > left and bottom > top:
            covered += 1
            for row in range(top, bottom):
                raw[(row * wide + left) * 4:(row * wide + right) * 4] = bytes((right - left) * 4)
    return covered


def png_from_bgra(raw: bytes | bytearray, size: tuple[int, int]) -> bytes:
    wide, high = size
    rgb = bytearray(wide * high * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = raw[2::4], raw[1::4], raw[0::4]
    rows = b"".join(b"\0" + rgb[y * wide * 3:(y + 1) * wide * 3] for y in range(high))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))
