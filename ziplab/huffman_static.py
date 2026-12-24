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
