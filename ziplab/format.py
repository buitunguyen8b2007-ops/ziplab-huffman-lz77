"""Custom .zlab binary format, file/directory archiving, and high-level API (F1, F2, F3)."""

from __future__ import annotations

import os
import struct
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .arithmetic import decode_arithmetic, encode_arithmetic
from .crc32 import crc32
from .huffman_adaptive import decode_adaptive_huffman, encode_adaptive_huffman
from .huffman_static import decode_static_huffman, encode_static_huffman
from .lz77_huffman import decode_lz77_huffman, encode_lz77_huffman
from .metrics import (
    CompressionStats,
    compute_average_length,
    compute_entropy,
    compute_frequencies,
    compute_kraft_sum,
    sha256_hex,
)

MAGIC = b"ZLAB"
VERSION = 1
HEADER_FMT = ">4sBBBBQII"  # 24 bytes total
HEADER_SIZE = struct.calcsize(HEADER_FMT)

MODE_STATIC_HUFFMAN = 0
MODE_ADAPTIVE_HUFFMAN = 1
MODE_LZ77_HUFFMAN = 2
MODE_ARITHMETIC = 3

FLAG_DIRECTORY = 0x01

MODE_NAMES: Dict[int, str] = {
    MODE_STATIC_HUFFMAN: "Huffman tĩnh (chính tắc)",
    MODE_ADAPTIVE_HUFFMAN: "Huffman thích nghi (FGK)",
    MODE_LZ77_HUFFMAN: "LZ77 + Huffman",
    MODE_ARITHMETIC: "Mã số học (mở rộng)",
}

MODE_SLUGS: Dict[str, int] = {
    "static": MODE_STATIC_HUFFMAN,
    "huffman": MODE_STATIC_HUFFMAN,
    "adaptive": MODE_ADAPTIVE_HUFFMAN,
    "fgk": MODE_ADAPTIVE_HUFFMAN,
    "lz77": MODE_LZ77_HUFFMAN,
    "lz77+huffman": MODE_LZ77_HUFFMAN,
    "arithmetic": MODE_ARITHMETIC,
}


def resolve_mode(mode: int | str) -> int:
    if isinstance(mode, int):
        if mode not in MODE_NAMES:
            raise ValueError(f"Unsupported mode ID: {mode}")
        return mode
    key = mode.strip().lower()
    if key not in MODE_SLUGS:
        raise ValueError(f"Unsupported mode name: {mode!r} (expected one of {sorted(MODE_SLUGS)})")
    return MODE_SLUGS[key]


def compress_bytes(
    data: bytes,
    mode: int | str = MODE_LZ77_HUFFMAN,
    is_directory: bool = False,
    window_size: int = 32768,
    max_chain: int = 64,
    check_invariant: bool = False,
) -> Tuple[bytes, CompressionStats]:
    """Compress raw bytes into a complete `.zlab` container with CRC-32 header."""
    mode_id = resolve_mode(mode)
    flags = FLAG_DIRECTORY if is_directory else 0
    freqs = compute_frequencies(data)
    entropy = compute_entropy(freqs)
    checksum = crc32(data)
    digest = sha256_hex(data)

    t0 = time.perf_counter()
    if mode_id == MODE_STATIC_HUFFMAN:
        payload, lengths, _, _ = encode_static_huffman(data)
        avg_len = compute_average_length(freqs, lengths)
        kraft = compute_kraft_sum(lengths)
    elif mode_id == MODE_ADAPTIVE_HUFFMAN:
        payload, avg_len = encode_adaptive_huffman(data, check_invariant=check_invariant)
        kraft = 1.0 if len(freqs) > 1 else (0.5 if len(freqs) == 1 else 0.0)
    elif mode_id == MODE_LZ77_HUFFMAN:
        payload, _, ll_lengths, avg_len = encode_lz77_huffman(
            data, window_size=window_size, max_chain=max_chain
        )
        kraft = compute_kraft_sum(ll_lengths)
    elif mode_id == MODE_ARITHMETIC:
        payload, avg_len = encode_arithmetic(data)
        kraft = 1.0 if data else 0.0
    else:
        raise ValueError(f"Unsupported mode: {mode_id}")
    comp_ms = (time.perf_counter() - t0) * 1000.0

    header = struct.pack(
        HEADER_FMT,
        MAGIC,
        VERSION,
        mode_id,
        flags,
        0,  # reserved
        len(data),
        checksum,
        len(payload),
    )
    container = header + payload
    stats = CompressionStats(
        mode=MODE_NAMES[mode_id],
        original_size=len(data),
        compressed_size=len(container),
        entropy_bits=entropy,
        avg_code_length=avg_len,
        kraft_sum=kraft,
        compression_time_ms=comp_ms,
        decompression_time_ms=0.0,
        crc32_hex=f"{checksum:08x}",
        sha256=digest,
        symbol_count=len(freqs),
    )
    return container, stats


def inspect_zlab(blob: bytes) -> dict:
    """Parse and inspect the 24-byte header of a `.zlab` container without decompressing."""
    if len(blob) < HEADER_SIZE:
        raise ValueError(f"Invalid .zlab file: too short ({len(blob)} < {HEADER_SIZE} bytes)")
    magic, version, mode_id, flags, reserved, orig_size, expected_crc, payload_size = struct.unpack_from(
        HEADER_FMT, blob, 0
    )
    if magic != MAGIC:
        raise ValueError(f"Invalid .zlab magic bytes: {magic!r} (expected {MAGIC!r})")
    if version != VERSION:
        raise ValueError(f"Unsupported .zlab version: {version}")
    if mode_id not in MODE_NAMES:
        raise ValueError(f"Unknown .zlab mode ID: {mode_id}")
    if HEADER_SIZE + payload_size != len(blob):
        raise ValueError(
            f"Truncated or trailing data: header declares {payload_size} payload bytes, found {len(blob) - HEADER_SIZE}"
        )
    return {
        "magic": magic.decode("ascii"),
        "version": version,
        "mode_id": mode_id,
        "mode_name": MODE_NAMES[mode_id],
        "is_directory": bool(flags & FLAG_DIRECTORY),
        "flags": flags,
        "reserved": reserved,
        "original_size": orig_size,
        "payload_size": payload_size,
        "total_size": len(blob),
        "crc32": f"{expected_crc:08x}",
        "ratio": (orig_size / len(blob)) if len(blob) else 0.0,
        "space_saving_pct": (1.0 - len(blob) / orig_size) * 100.0 if orig_size else 0.0,
    }


def decompress_bytes(blob: bytes, verify_crc: bool = True, check_invariant: bool = False) -> Tuple[bytes, dict]:
    """Decompress a `.zlab` container and verify IEEE 802.3 CRC-32 integrity."""
    meta = inspect_zlab(blob)
    payload = blob[HEADER_SIZE:]
    mode_id = meta["mode_id"]
    orig_size = meta["original_size"]

    t0 = time.perf_counter()
    try:
        if mode_id == MODE_STATIC_HUFFMAN:
            raw = decode_static_huffman(payload, orig_size)
        elif mode_id == MODE_ADAPTIVE_HUFFMAN:
            raw = decode_adaptive_huffman(payload, orig_size, check_invariant=check_invariant)
        elif mode_id == MODE_LZ77_HUFFMAN:
            raw = decode_lz77_huffman(payload, orig_size)
        elif mode_id == MODE_ARITHMETIC:
            raw = decode_arithmetic(payload, orig_size)
        else:
            raise ValueError(f"Unsupported mode: {mode_id}")
    except EOFError as exc:
        raise ValueError("Corrupted .zlab payload: unexpected end of bitstream") from exc
    except (MemoryError, OverflowError) as exc:
        raise ValueError(f"Corrupted .zlab header: cannot allocate {orig_size} bytes") from exc
    decomp_ms = (time.perf_counter() - t0) * 1000.0

    actual_crc = crc32(raw)
    actual_crc_hex = f"{actual_crc:08x}"
    if verify_crc and actual_crc_hex != meta["crc32"]:
        raise ValueError(
            f"CRC-32 mismatch! File corrupted (expected {meta['crc32']}, got {actual_crc_hex})"
        )

    meta["actual_crc32"] = actual_crc_hex
    meta["crc_ok"] = actual_crc_hex == meta["crc32"]
    meta["decompression_time_ms"] = decomp_ms
    meta["sha256"] = sha256_hex(raw)
    return raw, meta


def pack_directory(dir_path: str | os.PathLike) -> Tuple[bytes, List[str]]:
    """Serialize a directory tree deterministically into a ZipLab bundle.

    Empty directories are stored as zero-length entries whose path ends with "/".
    """
    base = Path(dir_path).resolve()
    if not base.is_dir():
        raise NotADirectoryError(f"Not a directory: {base}")

    files = sorted(p for p in base.rglob("*") if p.is_file() or (p.is_dir() and not any(p.iterdir())))
    out = bytearray()
    out.extend(struct.pack(">I", len(files)))
    rel_names: List[str] = []
    for p in files:
        rel = p.relative_to(base).as_posix()
        if p.is_dir():
            rel += "/"
            content = b""
        else:
            content = p.read_bytes()
        rel_bytes = rel.encode("utf-8")
        out.extend(struct.pack(">H", len(rel_bytes)))
        out.extend(rel_bytes)
        out.extend(struct.pack(">Q", len(content)))
        out.extend(content)
        rel_names.append(rel)
    return bytes(out), rel_names


def unpack_directory(bundle: bytes, out_dir: str | os.PathLike) -> List[str]:
    """Extract a ZipLab directory bundle safely into `out_dir` (prevents path traversal)."""
    target_root = Path(out_dir).resolve()
    target_root.mkdir(parents=True, exist_ok=True)
    if len(bundle) < 4:
        raise ValueError("Truncated directory archive")
    (count,) = struct.unpack_from(">I", bundle, 0)
    pos = 4
    extracted: List[str] = []
    for _ in range(count):
        if pos + 2 > len(bundle):
            raise ValueError("Truncated entry path length")
        (plen,) = struct.unpack_from(">H", bundle, pos)
        pos += 2
        if pos + plen + 8 > len(bundle):
            raise ValueError("Truncated entry header")
        rel = bundle[pos : pos + plen].decode("utf-8")
        pos += plen
        (fsize,) = struct.unpack_from(">Q", bundle, pos)
        pos += 8
        if pos + fsize > len(bundle):
            raise ValueError("Truncated entry data")
        data = bundle[pos : pos + fsize]
        pos += fsize

        dest = (target_root / rel).resolve()
        if not str(dest).startswith(str(target_root) + os.sep) and dest != target_root:
            raise ValueError(f"Unsafe archive path detected: {rel}")
        if rel.endswith("/"):
            dest.mkdir(parents=True, exist_ok=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        extracted.append(rel)
    return extracted


def compress_path(
    input_path: str | os.PathLike,
    output_path: str | os.PathLike,
    mode: int | str = MODE_LZ77_HUFFMAN,
    window_size: int = 32768,
) -> CompressionStats:
    """Compress a file or directory to a `.zlab` file."""
    src = Path(input_path)
    dst = Path(output_path)
    if src.is_dir():
        raw, _ = pack_directory(src)
        is_dir = True
    else:
        raw = src.read_bytes()
        is_dir = False
    blob, stats = compress_bytes(raw, mode=mode, is_directory=is_dir, window_size=window_size)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(blob)
    return stats


def decompress_path(input_path: str | os.PathLike, output_path: str | os.PathLike) -> dict:
    """Decompress a `.zlab` file into a file or directory (auto-detected from header flag)."""
    src = Path(input_path)
    dst = Path(output_path)
    raw, meta = decompress_bytes(src.read_bytes(), verify_crc=True)
    if meta["is_directory"]:
        meta["extracted_files"] = unpack_directory(raw, dst)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
    return meta
