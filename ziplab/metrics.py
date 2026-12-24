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
