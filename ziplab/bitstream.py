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
