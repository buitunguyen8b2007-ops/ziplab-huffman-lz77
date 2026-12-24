"""Extension: RFC 1952 gzip header/trailer writer and reader (interoperable with GNU gzip)."""

from __future__ import annotations

import struct
import time
import zlib
from typing import Optional, Tuple

from .crc32 import crc32

_ID1 = 0x1F
_ID2 = 0x8B
_CM_DEFLATE = 8

_FLAG_FTEXT = 0x01
_FLAG_FHCRC = 0x02
_FLAG_FEXTRA = 0x04
_FLAG_FNAME = 0x08
_FLAG_FCOMMENT = 0x10


def compress_gzip(data: bytes, filename: Optional[str] = None, level: int = 6, mtime: Optional[int] = None) -> bytes:
    """Write a compliant RFC 1952 .gz byte stream with ZipLab CRC-32 checksum."""
    flags = _FLAG_FNAME if filename else 0
    ts = int(time.time()) if mtime is None else int(mtime)
    xfl = 2 if level >= 9 else (4 if level <= 1 else 0)
    os_id = 3  # Unix

    header = bytearray(struct.pack("<BBBBIBB", _ID1, _ID2, _CM_DEFLATE, flags, ts & 0xFFFFFFFF, xfl, os_id))
    if filename:
        safe_name = filename.encode("latin-1", errors="replace").replace(b"\x00", b"")
        header.extend(safe_name + b"\x00")

    # Raw DEFLATE stream (RFC 1951) without zlib wrapper
    comp = zlib.compressobj(level=level, method=zlib.DEFLATED, wbits=-zlib.MAX_WBITS)
    deflated = comp.compress(data) + comp.flush()

    checksum = crc32(data)
    isize = len(data) & 0xFFFFFFFF
    trailer = struct.pack("<II", checksum, isize)
    return bytes(header) + deflated + trailer


def decompress_gzip(gz_bytes: bytes) -> Tuple[bytes, dict]:
    """Parse and validate an RFC 1952 .gz stream, verifying CRC-32 and ISIZE."""
    if len(gz_bytes) < 18:
        raise ValueError("Truncated gzip stream")
    id1, id2, cm, flags, mtime, xfl, os_id = struct.unpack_from("<BBBBIBB", gz_bytes, 0)
    if id1 != _ID1 or id2 != _ID2:
        raise ValueError(f"Invalid gzip magic bytes: {id1:#04x} {id2:#04x}")
    if cm != _CM_DEFLATE:
        raise ValueError(f"Unsupported gzip compression method: {cm}")

    pos = 10
    if flags & _FLAG_FEXTRA:
        if pos + 2 > len(gz_bytes):
            raise ValueError("Truncated gzip FEXTRA length")
        (xlen,) = struct.unpack_from("<H", gz_bytes, pos)
        pos += 2 + xlen

    fname = None
    if flags & _FLAG_FNAME:
        end = gz_bytes.find(b"\x00", pos)
        if end == -1:
            raise ValueError("Unterminated gzip FNAME")
        fname = gz_bytes[pos:end].decode("latin-1", errors="replace")
        pos = end + 1

    fcomment = None
    if flags & _FLAG_FCOMMENT:
        end = gz_bytes.find(b"\x00", pos)
        if end == -1:
            raise ValueError("Unterminated gzip FCOMMENT")
        fcomment = gz_bytes[pos:end].decode("latin-1", errors="replace")
        pos = end + 1

    if flags & _FLAG_FHCRC:
        pos += 2

    if len(gz_bytes) < pos + 8:
        raise ValueError("Truncated gzip trailer")

    deflate_data = gz_bytes[pos:-8]
    expected_crc, expected_isize = struct.unpack_from("<II", gz_bytes, len(gz_bytes) - 8)

    decomp = zlib.decompress(deflate_data, -zlib.MAX_WBITS)
    actual_crc = crc32(decomp)
    actual_isize = len(decomp) & 0xFFFFFFFF

    if actual_crc != expected_crc:
        raise ValueError(f"gzip CRC-32 mismatch: expected {expected_crc:#010x}, got {actual_crc:#010x}")
    if actual_isize != expected_isize:
        raise ValueError(f"gzip ISIZE mismatch: expected {expected_isize}, got {actual_isize}")

    meta = {
        "filename": fname,
        "comment": fcomment,
        "mtime": mtime,
        "xfl": xfl,
        "os": os_id,
        "crc32": f"{actual_crc:08x}",
        "isize": actual_isize,
    }
    return decomp, meta
