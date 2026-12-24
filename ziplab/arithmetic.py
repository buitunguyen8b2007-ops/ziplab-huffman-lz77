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
