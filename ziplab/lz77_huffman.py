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
