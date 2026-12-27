# === __init__.py ===
"""ZipLab: Lossless file compression library implementing Huffman, Adaptive Huffman (FGK), LZ77+Huffman, and Arithmetic Coding."""

from .crc32 import crc32
from .metrics import (
    CompressionStats,
    compute_frequencies,
    compute_entropy,
    compute_average_length,
    compute_kraft_sum,
    sha256_hex,
)
from .huffman_static import (
    HuffmanNode,
    build_huffman_tree,
    assign_code_lengths,
    build_canonical_codes,
    encode_static_huffman,
    decode_static_huffman,
)
from .huffman_adaptive import (
    AdaptiveHuffmanEncoder,
    AdaptiveHuffmanDecoder,
    encode_adaptive_huffman,
    decode_adaptive_huffman,
)
from .lz77 import LZ77Token, lz77_compress, lz77_decompress
from .lz77_huffman import encode_lz77_huffman, decode_lz77_huffman
from .arithmetic import encode_arithmetic, decode_arithmetic
from .gzip_codec import compress_gzip, decompress_gzip
from .format import (
    MAGIC,
    VERSION,
    MODE_STATIC_HUFFMAN,
    MODE_ADAPTIVE_HUFFMAN,
    MODE_LZ77_HUFFMAN,
    MODE_ARITHMETIC,
    MODE_NAMES,
    compress_bytes,
    decompress_bytes,
    inspect_zlab,
    compress_path,
    decompress_path,
)

__version__ = "1.0.0"

__all__ = [
    "crc32",
    "CompressionStats",
    "compute_frequencies",
    "compute_entropy",
    "compute_average_length",
    "compute_kraft_sum",
    "sha256_hex",
    "HuffmanNode",
    "build_huffman_tree",
    "assign_code_lengths",
    "build_canonical_codes",
    "encode_static_huffman",
    "decode_static_huffman",
    "AdaptiveHuffmanEncoder",
    "AdaptiveHuffmanDecoder",
    "encode_adaptive_huffman",
    "decode_adaptive_huffman",
    "LZ77Token",
    "lz77_compress",
    "lz77_decompress",
    "encode_lz77_huffman",
    "decode_lz77_huffman",
    "encode_arithmetic",
    "decode_arithmetic",
    "compress_gzip",
    "decompress_gzip",
    "MAGIC",
    "VERSION",
    "MODE_STATIC_HUFFMAN",
    "MODE_ADAPTIVE_HUFFMAN",
    "MODE_LZ77_HUFFMAN",
    "MODE_ARITHMETIC",
    "MODE_NAMES",
    "compress_bytes",
    "decompress_bytes",
    "inspect_zlab",
    "compress_path",
    "decompress_path",
]


# === __main__.py ===
"""Allow running `python -m ziplab`."""

from .cli import main

if __name__ == "__main__":
    main()


# === analysis.py ===
"""Inspect the prefix codes of a file, whether it is raw or already compressed (F3).

`analyze_blob` accepts any bytes. A `.zlab` container is decoded first, so the trees,
entropy H and average length L describe the codes that the container really uses,
instead of treating the compressed bytes as ordinary data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Mapping, Optional, Tuple

from .format import (
    HEADER_SIZE,
    MAGIC,
    MODE_ADAPTIVE_HUFFMAN,
    MODE_ARITHMETIC,
    MODE_LZ77_HUFFMAN,
    MODE_STATIC_HUFFMAN,
    decompress_bytes,
)
from .huffman_adaptive import NYT_SYMBOL, build_adaptive_tree
from .huffman_static import (
    HuffmanNode,
    assign_code_lengths,
    build_canonical_codes,
    build_huffman_tree,
    deserialize_code_lengths,
)
from .lz77_huffman import decode_lz77_huffman, distance_range, length_range
from .metrics import compute_average_length, compute_entropy, compute_frequencies, compute_kraft_sum


@dataclass
class CodeRow:
    symbol: int
    label: str
    freq: int
    prob: float
    code: str

    @property
    def length(self) -> int:
        return len(self.code)


@dataclass
class CodeTable:
    """One prefix code: its tree, its table, and the quantities bounded in T2."""

    title: str
    root: Optional[HuffmanNode]
    rows: List[CodeRow]
    entropy_bits: float
    avg_code_length: float
    kraft_sum: float
    label_of: Callable[[int], str]

    @property
    def shannon_bound_ok(self) -> Optional[bool]:
        """H <= L < H+1, or None when the theorem does not apply (fewer than 2 symbols)."""
        if sum(1 for r in self.rows if r.freq > 0) < 2:
            return None
        return self.entropy_bits - 1e-9 <= self.avg_code_length < self.entropy_bits + 1.0


@dataclass
class FileAnalysis:
    data: bytes  # original (decompressed) content
    entropy_bits: float
    symbol_count: int
    tables: List[CodeTable] = field(default_factory=list)
    header: Optional[dict] = None  # .zlab metadata, None for a raw file


def byte_label(sym: int) -> str:
    if sym == NYT_SYMBOL:
        return "NYT"
    named = {9: "\\t", 10: "\\n", 13: "\\r", 32: "␠"}
    if sym in named:
        return named[sym]
    return chr(sym) if 33 <= sym <= 126 else f"0x{sym:02X}"


def litlen_label(sym: int) -> str:
    if sym < 256:
        return byte_label(sym)
    if sym == 256:
        return "EOB"
    lo, hi = length_range(sym)
    return f"dài {lo}" if lo == hi else f"dài {lo}–{hi}"


def distance_label(sym: int) -> str:
    lo, hi = distance_range(sym)
    return f"lùi {lo}" if lo == hi else f"lùi {lo}–{hi}"


def tree_from_codes(codes: Mapping[int, Tuple[int, int]], freqs: Mapping[int, int]) -> Optional[HuffmanNode]:
    """Rebuild the binary tree of a prefix code, so tree paths match the code table."""
    if not codes:
        return None
    root = HuffmanNode(freq=0)
    for sym, (value, length) in codes.items():
        weight = freqs.get(sym, 0)
        node = root
        node.freq += weight
        for shift in range(length - 1, -1, -1):
            side = "right" if (value >> shift) & 1 else "left"
            child = getattr(node, side)
            if child is None:
                child = HuffmanNode(freq=0)
                setattr(node, side, child)
            node = child
            node.freq += weight
        node.symbol = sym
    return root


def _make_table(
    title: str,
    freqs: Mapping[int, int],
    codes: Mapping[int, Tuple[int, int]],
    label_of: Callable[[int], str],
) -> CodeTable:
    total = sum(freqs.values())
    lengths = {sym: length for sym, (_, length) in codes.items()}
    rows = [
        CodeRow(
            symbol=sym,
            label=label_of(sym),
            freq=freqs.get(sym, 0),
            prob=freqs.get(sym, 0) / total if total else 0.0,
            code=format(value, f"0{length}b") if length else "",
        )
        for sym, (value, length) in sorted(codes.items(), key=lambda kv: (kv[1][1], kv[0]))
    ]
    return CodeTable(
        title=title,
        root=tree_from_codes(codes, freqs),
        rows=rows,
        entropy_bits=compute_entropy(freqs),
        avg_code_length=compute_average_length(freqs, lengths),
        kraft_sum=compute_kraft_sum(lengths),
        label_of=label_of,
    )


def analyze_raw(data: bytes) -> FileAnalysis:
    """Analyze uncompressed bytes using the static canonical Huffman code they would get."""
    freqs = compute_frequencies(data)
    result = FileAnalysis(data=data, entropy_bits=compute_entropy(freqs), symbol_count=len(freqs))
    if freqs:
        codes = build_canonical_codes(assign_code_lengths(build_huffman_tree(freqs)))
        result.tables.append(_make_table("Huffman tĩnh (chính tắc)", freqs, codes, byte_label))
    return result


def analyze_zlab(blob: bytes) -> FileAnalysis:
    """Decode a `.zlab` container (verifying CRC-32) and expose the codes stored in it."""
    data, meta = decompress_bytes(blob)
    payload = blob[HEADER_SIZE:]
    freqs = compute_frequencies(data)
    result = FileAnalysis(
        data=data, entropy_bits=compute_entropy(freqs), symbol_count=len(freqs), header=meta
    )
    if not data:
        return result

    mode = meta["mode_id"]
    if mode == MODE_STATIC_HUFFMAN:
        lengths, _ = deserialize_code_lengths(payload)
        result.tables.append(
            _make_table("Huffman tĩnh (chính tắc)", freqs, build_canonical_codes(lengths), byte_label)
        )
    elif mode == MODE_ADAPTIVE_HUFFMAN:
        codes = build_adaptive_tree(data).codes()
        result.tables.append(_make_table("Cây FGK sau byte cuối cùng", freqs, codes, byte_label))
    elif mode == MODE_LZ77_HUFFMAN:
        litlen_freq: Dict[int, int] = {}
        dist_freq: Dict[int, int] = {}
        decode_lz77_huffman(payload, len(data), litlen_freq=litlen_freq, dist_freq=dist_freq)
        ll_lengths, offset = deserialize_code_lengths(payload)
        d_lengths, _ = deserialize_code_lengths(payload, offset)
        result.tables.append(
            _make_table("Cây ký tự / độ dài", litlen_freq, build_canonical_codes(ll_lengths), litlen_label)
        )
        if d_lengths:
            result.tables.append(
                _make_table("Cây khoảng cách lùi", dist_freq, build_canonical_codes(d_lengths), distance_label)
            )
    else:
        assert mode == MODE_ARITHMETIC  # no prefix code, hence no tree
    return result


def analyze_blob(blob: bytes) -> FileAnalysis:
    """Analyze a file's bytes, decoding it first when it is a `.zlab` container."""
    return analyze_zlab(blob) if blob[:4] == MAGIC else analyze_raw(blob)


# === arithmetic.py ===
"""Extension: 32-bit integer Arithmetic Coding (approaches Shannon entropy H on skewed data)."""

from __future__ import annotations

import math
import struct
from typing import Dict, List, Tuple

from .bitstream import BitReader, BitWriter
from .metrics import compute_frequencies

_NUM_BITS = 32
_FULL = 1 << _NUM_BITS
_HALF = _FULL >> 1
_QUARTER = _HALF >> 1
_THREE_QUARTER = _QUARTER * 3
_MASK = _FULL - 1
_MAX_FREQ = 1 << 14  # Scale total frequency <= 16384 to guarantee zero underflow


def _scale_frequencies(freqs: Dict[int, int]) -> List[Tuple[int, int]]:
    """Return sorted list of (symbol, scaled_count >= 1) with total <= _MAX_FREQ."""
    items = sorted((sym, cnt) for sym, cnt in freqs.items() if cnt > 0)
    if not items:
        return []
    total = sum(cnt for _, cnt in items)
    if total <= _MAX_FREQ:
        return items

    # Proportional scaling ensuring every present symbol retains count >= 1
    scaled = []
    for sym, cnt in items:
        s = max(1, (cnt * (_MAX_FREQ - len(items))) // total)
        scaled.append((sym, s))
    # Cap strictly if rounding pushed us over
    cur_total = sum(s for _, s in scaled)
    while cur_total > _MAX_FREQ:
        # Reduce largest count
        idx = max(range(len(scaled)), key=lambda i: scaled[i][1])
        sym, s = scaled[idx]
        if s <= 1:
            break
        scaled[idx] = (sym, s - 1)
        cur_total -= 1
    return scaled


def encode_arithmetic(data: bytes) -> Tuple[bytes, float]:
    """Encode raw bytes using static integer Arithmetic Coding.

    Payload layout:
        [u16 symbol_count] ( [u8 sym, u16 freq] )* [bitstream]
    Returns (payload, estimated_bits_per_symbol).
    """
    if not data:
        return struct.pack(">H", 0), 0.0

    freqs = compute_frequencies(data)
    scaled = _scale_frequencies(freqs)
    header = bytearray()
    header.extend(struct.pack(">H", len(scaled)))

    cum: Dict[int, Tuple[int, int]] = {}
    running = 0
    for sym, cnt in scaled:
        header.extend(struct.pack(">BH", sym, cnt))
        cum[sym] = (running, running + cnt)
        running += cnt
    total = running

    low = 0
    high = _MASK
    pending = 0
    writer = BitWriter()

    def write_bit_plus_pending(bit: int) -> None:
        nonlocal pending
        writer.write_bit(bit)
        inv = bit ^ 1
        while pending > 0:
            writer.write_bit(inv)
            pending -= 1

    for b in data:
        sym_low, sym_high = cum[b]
        rng = high - low + 1
        high = low + (rng * sym_high) // total - 1
        low = low + (rng * sym_low) // total

        while True:
            if high < _HALF:
                write_bit_plus_pending(0)
            elif low >= _HALF:
                write_bit_plus_pending(1)
                low -= _HALF
                high -= _HALF
            elif low >= _QUARTER and high < _THREE_QUARTER:
                pending += 1
                low -= _QUARTER
                high -= _QUARTER
            else:
                break
            low = (low << 1) & _MASK
            high = ((high << 1) | 1) & _MASK

    # Flush termination bits so decoder lands strictly inside [low, high]
    pending += 1
    if low < _QUARTER:
        write_bit_plus_pending(0)
    else:
        write_bit_plus_pending(1)

    bit_bytes = writer.flush()
    avg_bits = (writer.total_bits / len(data)) if data else 0.0
    return bytes(header) + bit_bytes, avg_bits


def decode_arithmetic(payload: bytes, original_size: int) -> bytes:
    """Decode an Arithmetic Coding payload back to `original_size` bytes."""
    if original_size == 0:
        return b""
    if len(payload) < 2:
        raise ValueError("Truncated arithmetic coding header")

    (sym_count,) = struct.unpack_from(">H", payload, 0)
    offset = 2
    if offset + sym_count * 3 > len(payload):
        raise ValueError("Truncated arithmetic coding frequency table")

    symbols: List[int] = []
    cum_low: List[int] = []
    cum_high: List[int] = []
    running = 0
    for _ in range(sym_count):
        sym, cnt = struct.unpack_from(">BH", payload, offset)
        offset += 3
        symbols.append(sym)
        cum_low.append(running)
        running += cnt
        cum_high.append(running)
    total = running
    if total == 0:
        raise ValueError("Empty frequency table in arithmetic payload")
    if sym_count == 1:
        # A lone symbol carries 0 bits of information; the size alone defines the data
        return bytes([symbols[0]]) * original_size

    # Each symbol costs at least log2(total / max_count) bits. Reject sizes that the
    # payload cannot hold (1% + 34 bits of slack covers integer rounding and the flush).
    max_count = max(hi - lo for lo, hi in zip(cum_low, cum_high))
    if max_count < total:
        capacity = ((len(payload) - offset) * 8 + 34) / math.log2(total / max_count) * 1.01
        if original_size > capacity:
            raise ValueError(f"Declared size {original_size} is impossible for this payload")

    reader = BitReader(payload[offset:])

    def read_bit_safe() -> int:
        if reader.bits_remaining > 0:
            return reader.read_bit()
        return 0

    low = 0
    high = _MASK
    value = 0
    for _ in range(_NUM_BITS):
        value = (value << 1) | read_bit_safe()

    out = bytearray(original_size)
    for i in range(original_size):
        rng = high - low + 1
        scaled_val = ((value - low + 1) * total - 1) // rng

        # Binary search for symbol such that cum_low[idx] <= scaled_val < cum_high[idx]
        lo_i, hi_i = 0, sym_count - 1
        idx = 0
        while lo_i <= hi_i:
            mid = (lo_i + hi_i) >> 1
            if cum_high[mid] <= scaled_val:
                lo_i = mid + 1
            elif cum_low[mid] > scaled_val:
                hi_i = mid - 1
            else:
                idx = mid
                break

        out[i] = symbols[idx]
        high = low + (rng * cum_high[idx]) // total - 1
        low = low + (rng * cum_low[idx]) // total

        while True:
            if high < _HALF:
                pass
            elif low >= _HALF:
                value -= _HALF
                low -= _HALF
                high -= _HALF
            elif low >= _QUARTER and high < _THREE_QUARTER:
                value -= _QUARTER
                low -= _QUARTER
                high -= _QUARTER
            else:
                break
            low = (low << 1) & _MASK
            high = ((high << 1) | 1) & _MASK
            value = ((value << 1) | read_bit_safe()) & _MASK

    return bytes(out)


# === bitstream.py ===
"""MSB-first bit-level reader and writer for ZipLab codecs."""

from __future__ import annotations


class BitWriter:
    """Writes variable-length bit strings into a byte buffer (MSB-first)."""

    __slots__ = ("_buf", "_cur", "_nbits", "total_bits")

    def __init__(self) -> None:
        self._buf = bytearray()
        self._cur = 0
        self._nbits = 0
        self.total_bits = 0

    def write_bit(self, bit: int) -> None:
        self._cur = (self._cur << 1) | (bit & 1)
        self._nbits += 1
        self.total_bits += 1
        if self._nbits == 8:
            self._buf.append(self._cur)
            self._cur = 0
            self._nbits = 0

    def write_bits(self, value: int, num_bits: int) -> None:
        """Write the lowest `num_bits` bits of `value`, most significant bit first."""
        if num_bits <= 0:
            return
        self.total_bits += num_bits
        # Fast path when accumulating into _cur
        value &= (1 << num_bits) - 1
        cur = (self._cur << num_bits) | value
        nbits = self._nbits + num_bits
        while nbits >= 8:
            nbits -= 8
            self._buf.append((cur >> nbits) & 0xFF)
            cur &= (1 << nbits) - 1 if nbits > 0 else 0
        self._cur = cur
        self._nbits = nbits

    def write_bitstring(self, bits: str) -> None:
        if not bits:
            return
        self.write_bits(int(bits, 2), len(bits))

    def flush(self) -> bytes:
        """Pad the final partial byte with zero bits and return bytes."""
        if self._nbits > 0:
            self._buf.append(self._cur << (8 - self._nbits))
            self._cur = 0
            self._nbits = 0
        return bytes(self._buf)

    def to_bytes(self) -> bytes:
        """Non-destructive snapshot padded with zero bits."""
        if self._nbits > 0:
            return bytes(self._buf) + bytes([self._cur << (8 - self._nbits)])
        return bytes(self._buf)


class BitReader:
    """Reads variable-length bit strings from a byte buffer (MSB-first)."""

    __slots__ = ("_data", "_byte_pos", "_bit_pos", "_total_bytes", "_cur")

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._byte_pos = 0
        self._bit_pos = 0  # bits remaining in _cur
        self._total_bytes = len(data)
        self._cur = 0

    @property
    def bits_remaining(self) -> int:
        return (self._total_bytes - self._byte_pos) * 8 + self._bit_pos

    def read_bit(self) -> int:
        if self._bit_pos == 0:
            if self._byte_pos >= self._total_bytes:
                raise EOFError("Unexpected end of bitstream")
            self._cur = self._data[self._byte_pos]
            self._byte_pos += 1
            self._bit_pos = 8
        self._bit_pos -= 1
        return (self._cur >> self._bit_pos) & 1

    def read_bits(self, num_bits: int) -> int:
        if num_bits <= 0:
            return 0
        cur = self._cur
        bpos = self._bit_pos
        byte_pos = self._byte_pos
        data = self._data
        total_bytes = self._total_bytes

        while bpos < num_bits:
            if byte_pos >= total_bytes:
                raise EOFError("Unexpected end of bitstream")
            cur = (cur << 8) | data[byte_pos]
            byte_pos += 1
            bpos += 8

        bpos -= num_bits
        result = (cur >> bpos) & ((1 << num_bits) - 1)
        self._cur = cur & ((1 << bpos) - 1) if bpos > 0 else 0
        self._bit_pos = bpos
        self._byte_pos = byte_pos
        return result


class LSBWriter:
    """LSB-first bit writer required by RFC 1951 (DEFLATE / gzip) streams."""

    __slots__ = ("_buf", "_cur", "_nbits")

    def __init__(self) -> None:
        self._buf = bytearray()
        self._cur = 0
        self._nbits = 0

    def write_bits(self, value: int, num_bits: int) -> None:
        if num_bits <= 0:
            return
        self._cur |= (value & ((1 << num_bits) - 1)) << self._nbits
        self._nbits += num_bits
        while self._nbits >= 8:
            self._buf.append(self._cur & 0xFF)
            self._cur >>= 8
            self._nbits -= 8

    def flush(self) -> bytes:
        if self._nbits > 0:
            self._buf.append(self._cur & 0xFF)
            self._cur = 0
            self._nbits = 0
        return bytes(self._buf)


# === cli.py ===
"""Command-line interface for ZipLab (F1–F4)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .analysis import analyze_blob
from .compare import compare
from .format import compress_path, decompress_path, inspect_zlab, pack_directory
from .gzip_codec import compress_gzip, decompress_gzip
from .lz77_huffman import MAX_WINDOW_SIZE


def _cmd_compress(args: argparse.Namespace) -> None:
    stats = compress_path(args.input, args.output, mode=args.mode, window_size=args.window)
    print(f"Compressed: {args.input} -> {args.output}")
    print(f"  Mode         : {stats.mode}")
    print(f"  Original     : {stats.original_size:,} bytes")
    print(f"  Compressed   : {stats.compressed_size:,} bytes")
    print(f"  Ratio        : {stats.ratio:.3f}x  ({stats.space_saving_pct:+.2f}%)")
    print(f"  Entropy H    : {stats.entropy_bits:.4f} bits/symbol")
    print(f"  Avg length L : {stats.avg_code_length:.4f} bits/symbol")
    print(f"  Kraft sum    : {stats.kraft_sum:.6f} (<= 1.0)")
    print(f"  CRC-32       : {stats.crc32_hex}")
    print(f"  SHA-256      : {stats.sha256[:16]}...")
    print(f"  Time         : {stats.compression_time_ms:.2f} ms")


def _cmd_decompress(args: argparse.Namespace) -> None:
    meta = decompress_path(args.input, args.output)
    print(f"Decompressed: {args.input} -> {args.output}")
    print(f"  Mode         : {meta['mode_name']}")
    print(f"  Size         : {meta['original_size']:,} bytes")
    print(f"  CRC-32 OK    : {meta['crc_ok']} ({meta['actual_crc32']})")
    print(f"  SHA-256      : {meta['sha256'][:16]}...")
    print(f"  Time         : {meta['decompression_time_ms']:.2f} ms")
    if "extracted_files" in meta:
        print(f"  Files        : {len(meta['extracted_files'])}")


def _cmd_inspect(args: argparse.Namespace) -> None:
    meta = inspect_zlab(Path(args.input).read_bytes())
    print(json.dumps(meta, indent=2, ensure_ascii=False))


def _cmd_tree(args: argparse.Namespace) -> None:
    info = analyze_blob(Path(args.input).read_bytes())
    print(f"Huffman Analysis for {args.input}")
    if info.header is not None:
        print(f"  Compressed file: {info.header['mode_name']}, {info.header['total_size']:,} bytes, CRC-32 OK")
    print(f"  Original data  : {len(info.data):,} bytes, |Σ|={info.symbol_count}, H = {info.entropy_bits:.6f} bits/byte")
    if not info.tables:
        print("  No prefix code to display (empty data or arithmetic coding)")
    for table in info.tables:
        # The upper bound L < H+1 only holds for |Σ| >= 2 (a lone symbol has H = 0 but L = 1)
        bound = "n/a (|Σ| < 2)" if table.shannon_bound_ok is None else str(table.shannon_bound_ok)
        print(f"\n{table.title} ({len(table.rows)} symbols)")
        print(
            f"  H = {table.entropy_bits:.6f} bits/symbol | L = {table.avg_code_length:.6f} bits/symbol"
            f" | H <= L < H+1: {bound}"
        )
        print(f"  Kraft sum = {table.kraft_sum:.6f} <= 1.0")
        print(f"{'Symbol':>14} {'Freq':>8} {'Prob':>9} {'Len':>4}  Code")
        for row in table.rows[: args.limit]:
            print(f"{row.label:>14} {row.freq:8d} {row.prob:9.5f} {row.length:4d}  {row.code}")
        if len(table.rows) > args.limit:
            print(f"  ... {len(table.rows) - args.limit} more (use --limit)")


def _cmd_compare(args: argparse.Namespace) -> None:
    src = Path(args.input)
    data = pack_directory(src)[0] if src.is_dir() else src.read_bytes()
    print(f"{args.input}: {len(data):,} bytes")
    print(f"{'Algorithm':<28} {'Size':>12} {'Ratio':>8} {'Comp MB/s':>10} {'Decomp MB/s':>12}")

    def show(r: dict) -> None:
        print(
            f"{r['display']:<28} {r['compressed_size']:>12,} {r['ratio']:>7.3f}x"
            f" {r['speed_mb_s']:>10.3f} {r['decompress_speed_mb_s']:>12.3f}",
            flush=True,
        )

    _, missing = compare(data, on_result=show)
    if missing:
        print(f"Not installed on this machine, skipped: {', '.join(missing)}")


def _cmd_gzip(args: argparse.Namespace) -> None:
    src = Path(args.input)
    if args.decompress:
        out, meta = decompress_gzip(src.read_bytes())
        Path(args.output).write_bytes(out)
        print(f"Gunzipped {args.input} -> {args.output} ({len(out):,} bytes, CRC-32={meta['crc32']})")
    else:
        gz = compress_gzip(src.read_bytes(), filename=src.name, level=args.level)
        Path(args.output).write_bytes(gz)
        print(f"Gzipped (RFC 1952) {args.input} -> {args.output} ({len(gz):,} bytes)")


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="ziplab", description="ZipLab: Huffman, Adaptive FGK, LZ77+Huffman & Arithmetic Coding CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_c = sub.add_parser("compress", help="Compress a file or directory to .zlab")
    p_c.add_argument("input")
    p_c.add_argument("output")
    p_c.add_argument("-m", "--mode", default="lz77", choices=["static", "adaptive", "lz77", "arithmetic"])
    p_c.add_argument("-w", "--window", type=int, default=MAX_WINDOW_SIZE, help=f"LZ77 window size in bytes (1..{MAX_WINDOW_SIZE})")
    p_c.set_defaults(func=_cmd_compress)

    p_d = sub.add_parser("decompress", help="Decompress a .zlab file or directory archive")
    p_d.add_argument("input")
    p_d.add_argument("output")
    p_d.set_defaults(func=_cmd_decompress)

    p_i = sub.add_parser("inspect", help="Inspect .zlab binary header metadata")
    p_i.add_argument("input")
    p_i.set_defaults(func=_cmd_inspect)

    p_t = sub.add_parser("tree", help="Show the codes, entropy H, average length L and Kraft sum of a raw or .zlab file")
    p_t.add_argument("input")
    p_t.add_argument("--limit", type=int, default=32)
    p_t.set_defaults(func=_cmd_tree)

    p_b = sub.add_parser("compare", help="Compare all modes with gzip, zstd and xz on a file or directory")
    p_b.add_argument("input")
    p_b.set_defaults(func=_cmd_compare)

    p_g = sub.add_parser("gzip", help="Read/write RFC 1952 standard .gz files")
    p_g.add_argument("input")
    p_g.add_argument("output")
    p_g.add_argument("-d", "--decompress", action="store_true")
    p_g.add_argument("-l", "--level", type=int, default=6)
    p_g.set_defaults(func=_cmd_gzip)

    # Windows consoles may default to a legacy code page that cannot print Σ or Vietnamese
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (ValueError, OSError) as exc:
        print(f"ziplab: error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()


# === compare.py ===
"""Measure ZipLab against gzip, zstd and xz on the current machine (F4).

Command-line tools are used when installed. If one is missing, the matching module of the
Python standard library is used instead when it exists; otherwise that tool is skipped.
"""

from __future__ import annotations

import gzip
import importlib
import lzma
import re
import shutil
import subprocess
import sys
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .format import (
    MODE_ADAPTIVE_HUFFMAN,
    MODE_ARITHMETIC,
    MODE_LZ77_HUFFMAN,
    MODE_STATIC_HUFFMAN,
    compress_bytes,
    decompress_bytes,
)

ZIPLAB_MODES: Sequence[Tuple[str, str, int]] = (
    ("static", "Huffman tĩnh", MODE_STATIC_HUFFMAN),
    ("adaptive", "Huffman thích nghi (FGK)", MODE_ADAPTIVE_HUFFMAN),
    ("lz77", "LZ77 + Huffman", MODE_LZ77_HUFFMAN),
    ("arithmetic", "Mã số học", MODE_ARITHMETIC),
)

# tool -> (compress arguments, decompress arguments)
EXTERNAL_TOOLS: Dict[str, Tuple[List[str], List[str]]] = {
    "gzip": (["-6", "-c"], ["-d", "-c"]),
    "zstd": (["-q", "-c"], ["-d", "-q", "-c"]),
    "xz": (["-c"], ["-d", "-c"]),
}

# Keep Windows from flashing a console window for every subprocess
_NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def tool_version(tool: str) -> Optional[str]:
    """Return e.g. "gzip 1.12", or None if the command is not installed."""
    if shutil.which(tool) is None:
        return None
    try:
        proc = subprocess.run([tool, "--version"], capture_output=True, text=True, timeout=5, **_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"\d+(?:\.\d+)+", proc.stdout or proc.stderr)
    return f"{tool} {match.group()}" if match else tool


def _library_codec(tool: str) -> Optional[Tuple[Callable[[bytes], bytes], Callable[[bytes], bytes]]]:
    if tool == "gzip":
        return (lambda d: gzip.compress(d, compresslevel=6)), gzip.decompress
    if tool == "xz":
        return lzma.compress, lzma.decompress
    if tool == "zstd":
        try:
            zstd = importlib.import_module("compression.zstd")  # Python 3.14+
        except ImportError:
            return None
        return zstd.compress, zstd.decompress
    return None


def _speed(size: int, ms: float) -> float:
    return round((size / 1e6) / (ms / 1000.0), 3) if ms > 0 else 0.0


def _result(algo: str, display: str, family: str, original: int, compressed: int, comp_ms: float, decomp_ms: float) -> dict:
    return {
        "algo": algo,
        "display": display,
        "family": family,
        "original_size": original,
        "compressed_size": compressed,
        "ratio": round(original / compressed, 4) if compressed else 0.0,
        "space_saving_pct": round((1.0 - compressed / original) * 100.0, 2) if original else 0.0,
        "bits_per_byte": round(compressed * 8.0 / original, 4) if original else 0.0,
        "avg_code_length": None,
        "kraft_sum": None,
        "shannon_bound_ok": None,
        "compress_ms": round(comp_ms, 3),
        "decompress_ms": round(decomp_ms, 3),
        "speed_mb_s": _speed(original, comp_ms),
        "decompress_speed_mb_s": _speed(original, decomp_ms),
        "sha256_match": True,
    }


def measure_mode(slug: str, data: bytes) -> dict:
    """Compress and decompress `data` with one ZipLab mode, checking the round trip."""
    display, mode_id = next((d, m) for s, d, m in ZIPLAB_MODES if s == slug)
    blob, stats = compress_bytes(data, mode=mode_id)
    restored, meta = decompress_bytes(blob)
    if restored != data or meta["sha256"] != stats.sha256:
        raise RuntimeError(f"ZipLab mode {slug} did not restore the original data")
    result = _result(
        slug, display, "ziplab", len(data), len(blob), stats.compression_time_ms, meta["decompression_time_ms"]
    )
    result.update(
        avg_code_length=round(stats.avg_code_length, 4),
        kraft_sum=round(stats.kraft_sum, 6),
        shannon_bound_ok=stats.satisfies_shannon_bound if mode_id == MODE_STATIC_HUFFMAN else None,
        crc32=stats.crc32_hex,
    )
    return result


def measure_tool(tool: str, data: bytes) -> Optional[dict]:
    """Measure an external tool, or return None when this machine has no way to run it.

    Times of command-line tools include starting the process (a few milliseconds).
    """
    comp_args, decomp_args = EXTERNAL_TOOLS[tool]
    if shutil.which(tool) is not None:
        display = tool

        def compress(d: bytes) -> bytes:
            return subprocess.run([tool, *comp_args], input=d, capture_output=True, check=True, **_NO_WINDOW).stdout

        def decompress(d: bytes) -> bytes:
            return subprocess.run([tool, *decomp_args], input=d, capture_output=True, check=True, **_NO_WINDOW).stdout

    else:
        codec = _library_codec(tool)
        if codec is None:
            return None
        display = f"{tool} (thư viện Python)"
        compress, decompress = codec

    t0 = time.perf_counter()
    packed = compress(data)
    t1 = time.perf_counter()
    restored = decompress(packed)
    t2 = time.perf_counter()
    if restored != data:
        raise RuntimeError(f"{tool} did not restore the original data")
    return _result(tool, display, "external", len(data), len(packed), (t1 - t0) * 1000.0, (t2 - t1) * 1000.0)


def compare(
    data: bytes,
    modes: Optional[Sequence[str]] = None,
    tools: Optional[Sequence[str]] = None,
    on_start: Optional[Callable[[str], None]] = None,
    on_result: Optional[Callable[[dict], None]] = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> Tuple[List[dict], List[str]]:
    """Run every mode and tool on `data`. Returns (results, tools missing on this machine)."""
    results: List[dict] = []
    missing: List[str] = []
    jobs = [(s, measure_mode) for s in (modes if modes is not None else [m[0] for m in ZIPLAB_MODES])]
    jobs += [(t, measure_tool) for t in (tools if tools is not None else EXTERNAL_TOOLS)]
    for name, measure in jobs:
        if should_stop():
            break
        if on_start:
            on_start(name)
        result = measure(name, data)
        if result is None:
            missing.append(name)
            continue
        results.append(result)
        if on_result:
            on_result(result)
    return results, missing


# === crc32.py ===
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


# === format.py ===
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


# === gzip_codec.py ===
"""Extension: RFC 1952 gzip header/trailer writer and reader (interoperable with GNU gzip).

ZipLab implements the RFC 1952 container (header, optional fields, CRC-32, ISIZE,
multi-member files). The inner RFC 1951 DEFLATE stream is handled by Python's `zlib`.
"""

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
    """Parse an RFC 1952 .gz file (one or more members), verifying each CRC-32 and ISIZE.

    The returned metadata describes the first member, except `isize` and `crc32`, which
    cover the whole output, and `members`, which counts the members.
    """
    out = bytearray()
    first: dict = {}
    pos = 0
    members = 0
    while True:
        data, meta, pos = _read_member(gz_bytes, pos)
        out.extend(data)
        members += 1
        if members == 1:
            first = meta
        # Zero padding after the last member is allowed (e.g. tape blocks)
        if not gz_bytes[pos:].strip(b"\x00"):
            break
    raw = bytes(out)
    if members > 1:
        first["crc32"] = f"{crc32(raw):08x}"
        first["isize"] = len(raw) & 0xFFFFFFFF
    first["members"] = members
    return raw, first


def _read_member(gz_bytes: bytes, pos: int) -> Tuple[bytes, dict, int]:
    """Decode the gzip member starting at `pos`; return (data, metadata, end offset)."""
    if len(gz_bytes) - pos < 18:
        raise ValueError("Truncated gzip stream")
    id1, id2, cm, flags, mtime, xfl, os_id = struct.unpack_from("<BBBBIBB", gz_bytes, pos)
    if id1 != _ID1 or id2 != _ID2:
        raise ValueError(f"Invalid gzip magic bytes: {id1:#04x} {id2:#04x}")
    if cm != _CM_DEFLATE:
        raise ValueError(f"Unsupported gzip compression method: {cm}")

    pos += 10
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

    inflater = zlib.decompressobj(-zlib.MAX_WBITS)
    try:
        decomp = inflater.decompress(gz_bytes[pos:])
    except zlib.error as exc:
        raise ValueError(f"Corrupted DEFLATE stream: {exc}") from exc
    end = len(gz_bytes) - len(inflater.unused_data)
    if not inflater.eof or end + 8 > len(gz_bytes):
        raise ValueError("Truncated gzip stream")
    expected_crc, expected_isize = struct.unpack_from("<II", gz_bytes, end)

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
    return decomp, meta, end + 8


# === huffman_adaptive.py ===
"""Adaptive Huffman coding (FGK algorithm) preserving the Sibling Property (T4)."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .bitstream import BitReader, BitWriter

_MAX_NODES = 515  # 2 * 256 + 1 = 513 (plus slack for NYT)
NYT_SYMBOL = -1  # marks the "not yet transmitted" leaf


class _FGKNode:
    __slots__ = ("weight", "order", "symbol", "parent", "left", "right")

    def __init__(self, weight: int, order: int, symbol: Optional[int] = None, parent: Optional["_FGKNode"] = None) -> None:
        self.weight = weight
        self.order = order  # unique number from 512 down to 0
        self.symbol = symbol  # None for internal, -1 for NYT, 0..255 for byte
        self.parent = parent
        self.left: Optional["_FGKNode"] = None
        self.right: Optional["_FGKNode"] = None

    @property
    def is_leaf(self) -> bool:
        return self.left is None and self.right is None


class _AdaptiveHuffmanTree:
    """Dynamic Huffman tree maintained by the Faller–Gallager–Knuth (FGK) algorithm.

    Invariant (Sibling Property):
        Every node (except the root) has a sibling, and nodes can be listed in
        order of non-decreasing weight such that each node is adjacent to its sibling.
        Nodes are indexed by `order` descending from root (_MAX_NODES).
    """

    def __init__(self) -> None:
        self.root = _FGKNode(weight=0, order=_MAX_NODES, symbol=-1)
        self.nyt = self.root
        self.leaves: Dict[int, _FGKNode] = {}
        self.nodes_by_order: Dict[int, _FGKNode] = {_MAX_NODES: self.root}

    def get_code_bits(self, node: _FGKNode) -> List[int]:
        bits: List[int] = []
        cur = node
        while cur.parent is not None:
            bits.append(0 if cur.parent.left is cur else 1)
            cur = cur.parent
        bits.reverse()
        return bits

    def _block_leader(self, node: _FGKNode) -> _FGKNode:
        """Highest-order node with the same weight as `node`.

        Weights never decrease with `order` (sibling property), so equal weights are
        contiguous and it is enough to climb from `node` to the end of its block.
        """
        weight = node.weight
        order = node.order
        nodes = self.nodes_by_order
        while order < _MAX_NODES and nodes[order + 1].weight == weight:
            order += 1
        return nodes[order]

    def codes(self) -> Dict[int, Tuple[int, int]]:
        """Current code of every leaf as symbol -> (value, length), including NYT."""
        table: Dict[int, Tuple[int, int]] = {}
        stack = [(self.root, 0, 0)]
        while stack:
            node, value, depth = stack.pop()
            if node.is_leaf:
                assert node.symbol is not None
                table[node.symbol] = (value, depth)
            else:
                assert node.left is not None and node.right is not None
                stack.append((node.left, value << 1, depth + 1))
                stack.append((node.right, (value << 1) | 1, depth + 1))
        return table

    def _swap(self, a: _FGKNode, b: _FGKNode) -> None:
        if a is b or a.parent is None or b.parent is None:
            return
        # Never swap a node with its own ancestor (caller guards this too)
        pa, pb = a.parent, b.parent
        if pa is pb:
            # Direct siblings: swap left/right slots
            pa.left, pa.right = pa.right, pa.left
        else:
            if pa.left is a:
                pa.left = b
            else:
                pa.right = b
            if pb.left is b:
                pb.left = a
            else:
                pb.right = a
            a.parent, b.parent = pb, pa

        # Swap order numbers and update map
        a.order, b.order = b.order, a.order
        self.nodes_by_order[a.order] = a
        self.nodes_by_order[b.order] = b

    def update(self, symbol: int) -> None:
        node = self.leaves.get(symbol)
        if node is None:
            # Split NYT into new internal node (old NYT order) with:
            # left = new NYT (order - 2, weight 0)
            # right = new leaf for symbol (order - 1, weight 0 -> incremented to 1)
            old_nyt = self.nyt
            old_order = old_nyt.order

            new_nyt = _FGKNode(weight=0, order=old_order - 2, symbol=-1, parent=old_nyt)
            new_leaf = _FGKNode(weight=0, order=old_order - 1, symbol=symbol, parent=old_nyt)

            old_nyt.symbol = None
            old_nyt.left = new_nyt
            old_nyt.right = new_leaf

            self.nodes_by_order[new_nyt.order] = new_nyt
            self.nodes_by_order[new_leaf.order] = new_leaf
            self.leaves[symbol] = new_leaf
            self.nyt = new_nyt

            node = new_leaf

        # Increment weights from the leaf up to the root, moving each node to the end of
        # its block first. A block led by the node's own parent needs no swap (T4, case 2b).
        while node is not None:
            leader = self._block_leader(node)
            if leader is not node and leader is not node.parent and leader is not self.root:
                self._swap(node, leader)
            node.weight += 1
            node = node.parent

    def verify_sibling_property(self) -> Tuple[bool, str]:
        """Explicitly verify the FGK Sibling Property (T4).

        Checks:
        1. Full binary tree: every internal node has exactly 2 children.
        2. Weight consistency: parent.weight == left.weight + right.weight.
        3. Sibling ordering: sorting nodes by ascending `order` yields
           non-decreasing weights and every consecutive pair `(2i, 2i+1)`
           are true siblings sharing the same parent.
        """
        ordered = sorted(self.nodes_by_order.values(), key=lambda n: n.order)
        if not ordered:
            return False, "Empty tree"
        if ordered[-1] is not self.root:
            return False, "Root does not have the highest order"

        # 1 & 2: Full binary tree and weight sum
        for node in ordered:
            if node.is_leaf:
                continue
            if node.left is None or node.right is None:
                return False, f"Internal node order={node.order} missing a child"
            if node.weight != node.left.weight + node.right.weight:
                return (
                    False,
                    f"Weight mismatch at order={node.order}: {node.weight} != {node.left.weight}+{node.right.weight}",
                )

        # 3: Non-decreasing weights
        for i in range(len(ordered) - 1):
            if ordered[i].weight > ordered[i + 1].weight:
                return (
                    False,
                    f"Weight inversion: order={ordered[i].order} (w={ordered[i].weight}) > order={ordered[i+1].order} (w={ordered[i+1].weight})",
                )

        # 4: Sibling adjacency (exclude root at index len-1)
        non_root = ordered[:-1]
        if len(non_root) % 2 != 0:
            return False, "Odd number of non-root nodes"
        for i in range(0, len(non_root), 2):
            a, b = non_root[i], non_root[i + 1]
            if a.parent is None or a.parent is not b.parent:
                return (
                    False,
                    f"Adjacent nodes order={a.order} and order={b.order} are not siblings",
                )

        return True, "OK"

    def avg_bits_estimate(self) -> float:
        """Weighted average leaf depth (excluding NYT) of the final dynamic tree."""
        total_w = 0
        total_len = 0
        for leaf in self.leaves.values():
            depth = len(self.get_code_bits(leaf))
            total_w += leaf.weight
            total_len += leaf.weight * depth
        return (total_len / total_w) if total_w > 0 else 0.0


class AdaptiveHuffmanEncoder:
    """Single-pass FGK Adaptive Huffman encoder."""

    def __init__(self, check_invariant: bool = False) -> None:
        self.tree = _AdaptiveHuffmanTree()
        self.check_invariant = check_invariant
        self.invariant_checks = 0

    def encode(self, data: bytes) -> bytes:
        writer = BitWriter()
        tree = self.tree
        for b in data:
            node = tree.leaves.get(b)
            if node is None:
                # Transmit NYT code followed by raw 8-bit symbol
                for bit in tree.get_code_bits(tree.nyt):
                    writer.write_bit(bit)
                writer.write_bits(b, 8)
            else:
                for bit in tree.get_code_bits(node):
                    writer.write_bit(bit)
            tree.update(b)
            if self.check_invariant:
                ok, msg = tree.verify_sibling_property()
                self.invariant_checks += 1
                if not ok:
                    raise AssertionError(f"Sibling property violated after symbol {b}: {msg}")
        return writer.flush()


class AdaptiveHuffmanDecoder:
    """Single-pass FGK Adaptive Huffman decoder."""

    def __init__(self, check_invariant: bool = False) -> None:
        self.tree = _AdaptiveHuffmanTree()
        self.check_invariant = check_invariant

    def decode(self, payload: bytes, original_size: int) -> bytes:
        if original_size == 0:
            return b""
        # Every symbol costs at least 1 bit, so reject corrupt sizes before allocating
        if original_size > len(payload) * 8:
            raise ValueError(f"Declared size {original_size} is impossible for this payload")
        reader = BitReader(payload)
        tree = self.tree
        out = bytearray(original_size)
        for i in range(original_size):
            node = tree.root
            while not node.is_leaf:
                bit = reader.read_bit()
                next_node = node.left if bit == 0 else node.right
                if next_node is None:
                    raise ValueError("Corrupted adaptive Huffman bitstream")
                node = next_node
            if node.symbol == -1:
                sym = reader.read_bits(8)
            else:
                assert node.symbol is not None
                sym = node.symbol
            out[i] = sym
            tree.update(sym)
            if self.check_invariant:
                ok, msg = tree.verify_sibling_property()
                if not ok:
                    raise AssertionError(f"Sibling property violated during decode: {msg}")
        return bytes(out)


def build_adaptive_tree(data: bytes) -> _AdaptiveHuffmanTree:
    """Return the FGK tree as it stands after processing all of `data`."""
    tree = _AdaptiveHuffmanTree()
    for b in data:
        tree.update(b)
    return tree


def encode_adaptive_huffman(data: bytes, check_invariant: bool = False) -> Tuple[bytes, float]:
    """Encode bytes using single-pass FGK Adaptive Huffman. Returns (payload, avg_code_length)."""
    encoder = AdaptiveHuffmanEncoder(check_invariant=check_invariant)
    payload = encoder.encode(data)
    return payload, encoder.tree.avg_bits_estimate()


def decode_adaptive_huffman(payload: bytes, original_size: int, check_invariant: bool = False) -> bytes:
    """Decode bytes encoded by FGK Adaptive Huffman."""
    decoder = AdaptiveHuffmanDecoder(check_invariant=check_invariant)
    return decoder.decode(payload, original_size)


# === huffman_static.py ===
"""Static Huffman coding (T1: O(|Σ| log |Σ|) min-heap) and Canonical Huffman (T3)."""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Tuple

from .bitstream import BitReader, BitWriter
from .metrics import compute_frequencies


@dataclass
class HuffmanNode:
    freq: int
    symbol: Optional[int] = None
    left: Optional["HuffmanNode"] = None
    right: Optional["HuffmanNode"] = None
    order: int = 0  # deterministic tie-breaker

    def is_leaf(self) -> bool:
        return self.symbol is not None

    def to_dict(self, codes: Optional[Mapping[int, Tuple[int, int]]] = None) -> dict:
        d: dict = {"freq": self.freq, "symbol": self.symbol}
        if self.symbol is not None and codes is not None and self.symbol in codes:
            val, length = codes[self.symbol]
            d["code"] = format(val, f"0{length}b") if length > 0 else ""
            d["length"] = length
        if self.left is not None:
            d["left"] = self.left.to_dict(codes)
        if self.right is not None:
            d["right"] = self.right.to_dict(codes)
        return d


def build_huffman_tree(freqs: Mapping[int, int]) -> Optional[HuffmanNode]:
    """Build an optimal Huffman tree in O(|Σ| log |Σ|) using a binary min-heap (T1)."""
    items = [(sym, cnt) for sym, cnt in sorted(freqs.items()) if cnt > 0]
    if not items:
        return None
    if len(items) == 1:
        sym, cnt = items[0]
        return HuffmanNode(freq=cnt, symbol=sym, order=0)

    heap: List[Tuple[int, int, HuffmanNode]] = []
    counter = 0
    for sym, cnt in items:
        node = HuffmanNode(freq=cnt, symbol=sym, order=counter)
        heapq.heappush(heap, (cnt, counter, node))
        counter += 1

    while len(heap) > 1:
        f1, _, left = heapq.heappop(heap)
        f2, _, right = heapq.heappop(heap)
        parent = HuffmanNode(freq=f1 + f2, symbol=None, left=left, right=right, order=counter)
        heapq.heappush(heap, (parent.freq, counter, parent))
        counter += 1

    return heap[0][2]


def assign_code_lengths(root: Optional[HuffmanNode]) -> Dict[int, int]:
    """Compute code length (depth) of every leaf in a Huffman tree."""
    lengths: Dict[int, int] = {}
    if root is None:
        return lengths
    if root.is_leaf():
        assert root.symbol is not None
        lengths[root.symbol] = 1
        return lengths

    stack: List[Tuple[HuffmanNode, int]] = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        if node.is_leaf():
            assert node.symbol is not None
            lengths[node.symbol] = depth
        else:
            if node.right is not None:
                stack.append((node.right, depth + 1))
            if node.left is not None:
                stack.append((node.left, depth + 1))
    return lengths


def limit_code_lengths(code_lengths: Mapping[int, int], max_bits: int = 31) -> Dict[int, int]:
    """Clamp Huffman code lengths to `max_bits` while preserving Kraft inequality <= 1.

    Uses package-merge-free redistribution if any length exceeds `max_bits`.
    For standard byte inputs on realistic sizes, max length is well under 31 bits.
    """
    if not code_lengths:
        return {}
    if max(code_lengths.values()) <= max_bits:
        return dict(code_lengths)

    # Sort by length descending, then symbol
    items = sorted(code_lengths.items(), key=lambda kv: (kv[1], kv[0]))
    clamped: Dict[int, int] = {sym: min(l, max_bits) for sym, l in items}
    # Compute Kraft overflow in integer units of 2^(-max_bits)
    max_kraft = 1 << max_bits
    total = sum(1 << (max_bits - l) for l in clamped.values())
    # Reduce overflow by lengthening the longest codes that are < max_bits
    ordered_syms = [sym for sym, _ in sorted(clamped.items(), key=lambda kv: (-kv[1], kv[0]))]
    while total > max_kraft:
        for sym in ordered_syms:
            l = clamped[sym]
            if l < max_bits:
                total -= 1 << (max_bits - l - 1)
                clamped[sym] = l + 1
                break
        ordered_syms = [sym for sym, _ in sorted(clamped.items(), key=lambda kv: (-kv[1], kv[0]))]
    return clamped


def build_canonical_codes(code_lengths: Mapping[int, int]) -> Dict[int, Tuple[int, int]]:
    """Assign canonical Huffman codes uniquely from the sequence of code lengths (T3).

    Returns a dict: symbol -> (code_int, bit_length).
    Symbols are ordered by (length ASC, symbol ASC).
    """
    if not code_lengths:
        return {}
    sorted_items = sorted(
        ((length, sym) for sym, length in code_lengths.items() if length > 0),
        key=lambda x: (x[0], x[1]),
    )
    codes: Dict[int, Tuple[int, int]] = {}
    code = 0
    prev_len = 0
    for length, sym in sorted_items:
        if prev_len > 0:
            code <<= length - prev_len
        codes[sym] = (code, length)
        code += 1
        prev_len = length
    return codes


class CanonicalDecoder:
    """Fast canonical Huffman decoder using first-code arrays (O(length) per symbol)."""

    def __init__(self, code_lengths: Mapping[int, int]) -> None:
        self.codes = build_canonical_codes(code_lengths)
        if not self.codes:
            self.max_len = 0
            self.min_len = 0
            self.first_code: List[int] = []
            self.first_idx: List[int] = []
            self.counts: List[int] = []
            self.symbols: List[int] = []
            return

        sorted_items = sorted(
            ((length, sym) for sym, (_, length) in self.codes.items()),
            key=lambda x: (x[0], x[1]),
        )
        self.symbols = [sym for _, sym in sorted_items]
        self.max_len = sorted_items[-1][0]
        self.min_len = sorted_items[0][0]
        self.counts = [0] * (self.max_len + 1)
        for length, _ in sorted_items:
            self.counts[length] += 1

        self.first_code = [0] * (self.max_len + 1)
        self.first_idx = [0] * (self.max_len + 1)
        code = 0
        idx = 0
        for length in range(1, self.max_len + 1):
            self.first_code[length] = code
            self.first_idx[length] = idx
            code = (code + self.counts[length]) << 1
            idx += self.counts[length]

    def decode_symbol(self, reader: BitReader) -> int:
        code = 0
        for length in range(1, self.max_len + 1):
            code = (code << 1) | reader.read_bit()
            cnt = self.counts[length]
            if cnt > 0:
                offset = code - self.first_code[length]
                if 0 <= offset < cnt:
                    return self.symbols[self.first_idx[length] + offset]
        raise ValueError("Invalid canonical Huffman code encountered in bitstream")


def serialize_code_lengths(code_lengths: Mapping[int, int]) -> bytes:
    """Compact canonical table representation: count (u16), then (symbol: u16, length: u8)."""
    items = sorted((sym, l) for sym, l in code_lengths.items() if l > 0)
    out = bytearray()
    out.extend(len(items).to_bytes(2, "big"))
    for sym, length in items:
        out.extend(sym.to_bytes(2, "big"))
        out.append(length & 0xFF)
    return bytes(out)


def deserialize_code_lengths(data: bytes, offset: int = 0) -> Tuple[Dict[int, int], int]:
    if offset + 2 > len(data):
        raise ValueError("Truncated canonical Huffman table header")
    count = int.from_bytes(data[offset : offset + 2], "big")
    offset += 2
    needed = count * 3
    if offset + needed > len(data):
        raise ValueError("Truncated canonical Huffman table entries")
    lengths: Dict[int, int] = {}
    for _ in range(count):
        sym = int.from_bytes(data[offset : offset + 2], "big")
        length = data[offset + 2]
        offset += 3
        if length == 0:
            raise ValueError("Zero code length in Huffman table")
        lengths[sym] = length
    return lengths, offset


def encode_static_huffman(data: bytes, max_bits: int = 31) -> Tuple[bytes, Dict[int, int], Dict[int, Tuple[int, int]], Optional[HuffmanNode]]:
    """Compress raw bytes using static Canonical Huffman coding.

    Payload layout:
        [canonical table: u16 count, (u16 sym, u8 len)*] [bitstream]
    """
    if not data:
        return serialize_code_lengths({}), {}, {}, None

    freqs = compute_frequencies(data)
    root = build_huffman_tree(freqs)
    raw_lengths = assign_code_lengths(root)
    lengths = limit_code_lengths(raw_lengths, max_bits=max_bits)
    codes = build_canonical_codes(lengths)

    table_bytes = serialize_code_lengths(lengths)
    writer = BitWriter()
    for b in data:
        code_val, bit_len = codes[b]
        writer.write_bits(code_val, bit_len)

    return table_bytes + writer.flush(), lengths, codes, root


def decode_static_huffman(payload: bytes, original_size: int) -> bytes:
    """Decompress a static Canonical Huffman payload back to `original_size` bytes."""
    if original_size == 0:
        return b""
    lengths, offset = deserialize_code_lengths(payload, 0)
    if not lengths:
        raise ValueError("Empty Huffman table for non-empty payload")
    # Every symbol costs at least 1 bit, so reject corrupt sizes before allocating
    if original_size > (len(payload) - offset) * 8:
        raise ValueError(f"Declared size {original_size} is impossible for this payload")
    decoder = CanonicalDecoder(lengths)
    reader = BitReader(payload[offset:])
    out = bytearray(original_size)
    for i in range(original_size):
        out[i] = decoder.decode_symbol(reader)
    return bytes(out)


# === lz77.py ===
"""LZ77 sliding-window compressor using a 3-byte chained hash table (T4)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class LZ77Token:
    """Represents either a literal byte or a (distance, length) back-reference."""

    literal: Optional[int] = None
    distance: int = 0
    length: int = 0

    @property
    def is_match(self) -> bool:
        return self.literal is None

    def to_dict(self, position: int = 0) -> dict:
        if self.is_match:
            return {"type": "match", "pos": position, "distance": self.distance, "length": self.length}
        return {"type": "literal", "pos": position, "byte": self.literal}


def _hash3(data: bytes, pos: int) -> int:
    # Fast multiplicative hash over 3 bytes -> 15-bit bucket (32768 buckets)
    v = (data[pos] << 16) | (data[pos + 1] << 8) | data[pos + 2]
    return ((v * 2654435761) >> 17) & 0x7FFF


def lz77_compress(
    data: bytes,
    window_size: int = 32768,
    min_match: int = 3,
    max_match: int = 258,
    max_chain: int = 64,
    stats: Optional[Dict[str, int]] = None,
) -> List[LZ77Token]:
    """Compress `data` into a stream of LZ77 literal and (distance, length) tokens.

    Uses a 3-byte hash table with bounded collision chains:
        Worst-case time: O(n * min(window_size, max_chain) * max_match).
        Space: O(n + hash_buckets), since `prev` keeps one link per input position.

    If `stats` is given, it receives `searches` (positions where a match was looked for)
    and `probes` (candidates examined), whose quotient is the average chain length.
    """
    n = len(data)
    if n == 0:
        return []

    tokens: List[LZ77Token] = []
    head: Dict[int, int] = {}
    prev = [-1] * n
    pos = 0
    searches = probes = 0

    while pos < n:
        best_len = 0
        best_dist = 0

        if pos + min_match <= n:
            h = _hash3(data, pos)
            cand = head.get(h, -1)
            chain = 0
            limit = min(max_match, n - pos)
            while cand != -1 and pos - cand <= window_size and chain < max_chain:
                # Fast-reject on first and best-length byte before full comparison
                if best_len == 0 or data[cand + best_len] == data[pos + best_len]:
                    if (
                        data[cand] == data[pos]
                        and data[cand + 1] == data[pos + 1]
                        and data[cand + 2] == data[pos + 2]
                    ):
                        mlen = 3
                        while mlen < limit and data[cand + mlen] == data[pos + mlen]:
                            mlen += 1
                        if mlen > best_len:
                            best_len = mlen
                            best_dist = pos - cand
                            if best_len == limit:
                                break
                cand = prev[cand]
                chain += 1
            searches += 1
            probes += chain

            # Insert current position into hash chain
            prev[pos] = head.get(h, -1)
            head[h] = pos

        if best_len >= min_match:
            tokens.append(LZ77Token(literal=None, distance=best_dist, length=best_len))
            # Insert intermediate positions into hash table for future matches
            end = min(pos + best_len, n - min_match + 1)
            for k in range(pos + 1, end):
                hk = _hash3(data, k)
                prev[k] = head.get(hk, -1)
                head[hk] = k
            pos += best_len
        else:
            tokens.append(LZ77Token(literal=data[pos]))
            pos += 1

    if stats is not None:
        stats.update(searches=searches, probes=probes)
    return tokens


def lz77_decompress(tokens: List[LZ77Token]) -> bytes:
    """Reconstruct raw bytes from a list of LZ77 tokens (supports overlapping matches)."""
    out = bytearray()
    for tok in tokens:
        if tok.is_match:
            start = len(out) - tok.distance
            if start < 0 or tok.distance <= 0:
                raise ValueError(f"Invalid LZ77 back-reference distance={tok.distance} at len={len(out)}")
            # Byte-by-byte copy handles overlapping matches (distance < length)
            for i in range(tok.length):
                out.append(out[start + i])
        else:
            assert tok.literal is not None
            out.append(tok.literal & 0xFF)
    return bytes(out)


# === lz77_huffman.py ===
"""Mode 3: LZ77 + Canonical Huffman coding (DEFLATE-style lit/len and distance trees)."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .bitstream import BitReader, BitWriter
from .huffman_static import (
    CanonicalDecoder,
    assign_code_lengths,
    build_canonical_codes,
    build_huffman_tree,
    deserialize_code_lengths,
    limit_code_lengths,
    serialize_code_lengths,
)
from .lz77 import LZ77Token, lz77_compress

# DEFLATE RFC 1951 length base table for symbols 257..285
_LEN_BASE: Tuple[int, ...] = (
    3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
    35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258,
)
_LEN_EXTRA: Tuple[int, ...] = (
    0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2,
    3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0,
)

# DEFLATE RFC 1951 distance base table for symbols 0..29
_DIST_BASE: Tuple[int, ...] = (
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193,
    257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577,
)
_DIST_EXTRA: Tuple[int, ...] = (
    0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6,
    7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13,
)

_EOB_SYMBOL = 256

# The distance alphabet (symbols 0..29) cannot express anything beyond 32 KiB
MAX_WINDOW_SIZE = 32768


def length_range(symbol: int) -> Tuple[int, int]:
    """Match lengths covered by a length symbol (257..285)."""
    if symbol == 285:
        return 258, 258
    base = _LEN_BASE[symbol - 257]
    return base, min(base + (1 << _LEN_EXTRA[symbol - 257]) - 1, 257)


def distance_range(symbol: int) -> Tuple[int, int]:
    """Distances covered by a distance symbol (0..29)."""
    base = _DIST_BASE[symbol]
    return base, base + (1 << _DIST_EXTRA[symbol]) - 1


def _encode_length(length: int) -> Tuple[int, int, int]:
    """Map match length (3..258) to (symbol 257..285, extra_val, extra_bits)."""
    if length == 258:
        return 285, 0, 0
    for i in range(len(_LEN_BASE) - 1):
        base = _LEN_BASE[i]
        extra = _LEN_EXTRA[i]
        max_val = base + (1 << extra) - 1
        if base <= length <= max_val:
            return 257 + i, length - base, extra
    raise ValueError(f"Match length out of range: {length}")


def _encode_distance(dist: int) -> Tuple[int, int, int]:
    """Map distance (1..32768) to (symbol 0..29, extra_val, extra_bits)."""
    for i in range(len(_DIST_BASE)):
        base = _DIST_BASE[i]
        extra = _DIST_EXTRA[i]
        max_val = base + (1 << extra) - 1
        if base <= dist <= max_val:
            return i, dist - base, extra
    raise ValueError(f"Distance out of range: {dist}")


def encode_lz77_huffman(
    data: bytes,
    window_size: int = 32768,
    min_match: int = 3,
    max_match: int = 258,
    max_chain: int = 64,
) -> Tuple[bytes, List[LZ77Token], Dict[int, int], float]:
    """Compress raw bytes with LZ77 + dual Canonical Huffman trees (lit/len & dist).

    Returns (payload, tokens, litlen_lengths, avg_litlen_bits).
    """
    if not 1 <= window_size <= MAX_WINDOW_SIZE:
        raise ValueError(f"window_size must be in 1..{MAX_WINDOW_SIZE}, got {window_size}")
    if not data:
        empty_tbl = serialize_code_lengths({})
        return empty_tbl + empty_tbl, [], {}, 0.0

    tokens = lz77_compress(
        data,
        window_size=window_size,
        min_match=min_match,
        max_match=max_match,
        max_chain=max_chain,
    )

    litlen_freq: Dict[int, int] = {_EOB_SYMBOL: 1}
    dist_freq: Dict[int, int] = {}
    encoded_items: List[Tuple] = []

    for tok in tokens:
        if tok.is_match:
            lsym, lextra, lbits = _encode_length(tok.length)
            dsym, dextra, dbits = _encode_distance(tok.distance)
            litlen_freq[lsym] = litlen_freq.get(lsym, 0) + 1
            dist_freq[dsym] = dist_freq.get(dsym, 0) + 1
            encoded_items.append((lsym, lextra, lbits, dsym, dextra, dbits))
        else:
            assert tok.literal is not None
            litlen_freq[tok.literal] = litlen_freq.get(tok.literal, 0) + 1
            encoded_items.append((tok.literal,))

    ll_root = build_huffman_tree(litlen_freq)
    ll_lengths = limit_code_lengths(assign_code_lengths(ll_root), max_bits=31)
    ll_codes = build_canonical_codes(ll_lengths)

    if dist_freq:
        d_root = build_huffman_tree(dist_freq)
        d_lengths = limit_code_lengths(assign_code_lengths(d_root), max_bits=31)
        d_codes = build_canonical_codes(d_lengths)
    else:
        d_lengths = {}
        d_codes = {}

    writer = BitWriter()
    for item in encoded_items:
        if len(item) == 1:
            sym = item[0]
            c, l = ll_codes[sym]
            writer.write_bits(c, l)
        else:
            lsym, lextra, lbits, dsym, dextra, dbits = item
            lc, ll = ll_codes[lsym]
            writer.write_bits(lc, ll)
            if lbits > 0:
                writer.write_bits(lextra, lbits)
            dc, dl = d_codes[dsym]
            writer.write_bits(dc, dl)
            if dbits > 0:
                writer.write_bits(dextra, dbits)

    eob_c, eob_l = ll_codes[_EOB_SYMBOL]
    writer.write_bits(eob_c, eob_l)

    payload = serialize_code_lengths(ll_lengths) + serialize_code_lengths(d_lengths) + writer.flush()

    total_syms = sum(litlen_freq.values())
    avg_ll = sum(litlen_freq[s] * ll_lengths[s] for s in litlen_freq) / total_syms if total_syms else 0.0

    return payload, tokens, ll_lengths, avg_ll


def decode_lz77_huffman(
    payload: bytes,
    original_size: int,
    litlen_freq: Optional[Dict[int, int]] = None,
    dist_freq: Optional[Dict[int, int]] = None,
) -> bytes:
    """Decompress a Mode 3 (LZ77 + Canonical Huffman) payload.

    The optional dictionaries receive how often each symbol of either code occurs.
    """
    if original_size == 0:
        return b""
    ll_lengths, off1 = deserialize_code_lengths(payload, 0)
    d_lengths, off2 = deserialize_code_lengths(payload, off1)
    ll_dec = CanonicalDecoder(ll_lengths)
    d_dec = CanonicalDecoder(d_lengths) if d_lengths else None
    reader = BitReader(payload[off2:])

    out = bytearray()
    while True:
        sym = ll_dec.decode_symbol(reader)
        if litlen_freq is not None:
            litlen_freq[sym] = litlen_freq.get(sym, 0) + 1
        if sym == _EOB_SYMBOL:
            break
        if sym < 256:
            out.append(sym)
        else:
            if d_dec is None:
                raise ValueError("Match token encountered without distance Huffman table")
            idx = sym - 257
            if not (0 <= idx < len(_LEN_BASE)):
                raise ValueError(f"Invalid length symbol: {sym}")
            length = _LEN_BASE[idx]
            lextra = _LEN_EXTRA[idx]
            if lextra > 0:
                length += reader.read_bits(lextra)
            dsym = d_dec.decode_symbol(reader)
            if dist_freq is not None:
                dist_freq[dsym] = dist_freq.get(dsym, 0) + 1
            if not (0 <= dsym < len(_DIST_BASE)):
                raise ValueError(f"Invalid distance symbol: {dsym}")
            dist = _DIST_BASE[dsym]
            dextra = _DIST_EXTRA[dsym]
            if dextra > 0:
                dist += reader.read_bits(dextra)
            start = len(out) - dist
            if start < 0 or dist <= 0:
                raise ValueError(f"Invalid back-reference distance={dist} at pos={len(out)}")
            for i in range(length):
                out.append(out[start + i])
        if len(out) > original_size:
            raise ValueError(f"Decoded data exceeds declared size {original_size}")

    if len(out) != original_size:
        raise ValueError(f"Decoded size mismatch: got {len(out)}, expected {original_size}")
    return bytes(out)


# === metrics.py ===
"""Information-theoretic metrics: Shannon entropy, average code length, Kraft sum, SHA-256."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Dict, Mapping


@dataclass
class CompressionStats:
    mode: str
    original_size: int
    compressed_size: int
    entropy_bits: float
    avg_code_length: float
    kraft_sum: float
    compression_time_ms: float
    decompression_time_ms: float
    crc32_hex: str
    sha256: str
    symbol_count: int

    @property
    def ratio(self) -> float:
        if self.compressed_size == 0:
            return 0.0
        return self.original_size / self.compressed_size

    @property
    def space_saving_pct(self) -> float:
        if self.original_size == 0:
            return 0.0
        return (1.0 - self.compressed_size / self.original_size) * 100.0

    @property
    def bits_per_byte(self) -> float:
        if self.original_size == 0:
            return 0.0
        return (self.compressed_size * 8.0) / self.original_size

    @property
    def satisfies_shannon_bound(self) -> bool:
        if self.original_size == 0 or self.symbol_count <= 1:
            return True
        return (self.entropy_bits - 1e-9) <= self.avg_code_length < (self.entropy_bits + 1.0 + 1e-9)


def compute_frequencies(data: bytes) -> Dict[int, int]:
    freq: Dict[int, int] = {}
    for b in data:
        freq[b] = freq.get(b, 0) + 1
    return freq


def compute_entropy(freqs: Mapping[int, int]) -> float:
    """Compute zero-order Shannon entropy H = -sum p_a * log2(p_a) in bits/symbol."""
    total = sum(freqs.values())
    if total == 0:
        return 0.0
    h = 0.0
    for count in freqs.values():
        if count > 0:
            p = count / total
            h -= p * math.log2(p)
    return h


def compute_average_length(freqs: Mapping[int, int], code_lengths: Mapping[int, int]) -> float:
    """Compute L = sum p_a * l_a in bits/symbol."""
    total = sum(freqs.values())
    if total == 0:
        return 0.0
    weighted = 0
    for sym, count in freqs.items():
        if count > 0:
            weighted += count * code_lengths[sym]
    return weighted / total


def compute_kraft_sum(code_lengths: Mapping[int, int]) -> float:
    """Compute Kraft sum S = sum 2^(-l_a)."""
    if not code_lengths:
        return 0.0
    return sum(2.0 ** (-length) for length in code_lengths.values() if length > 0)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
