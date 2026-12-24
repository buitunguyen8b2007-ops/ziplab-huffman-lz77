"""Pure-Python IEEE 802.3 CRC-32 checksum implementation (matches zlib.crc32 & gzip)."""

from __future__ import annotations

_POLY = 0xEDB88320


def _make_table() -> tuple[int, ...]:
    table = []
    for i in range(256):
        c = i
        for _ in range(8):
            if c & 1:
                c = _POLY ^ (c >> 1)
            else:
                c >>= 1
        table.append(c)
    return tuple(table)


_CRC_TABLE = _make_table()


def crc32(data: bytes, initial: int = 0) -> int:
    """Compute standard IEEE 802.3 CRC-32 of `data`."""
    c = initial ^ 0xFFFFFFFF
    table = _CRC_TABLE
    for b in data:
        c = table[(c ^ b) & 0xFF] ^ (c >> 8)
    return (c ^ 0xFFFFFFFF) & 0xFFFFFFFF
