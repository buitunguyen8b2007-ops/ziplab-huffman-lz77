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
