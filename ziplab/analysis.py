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
