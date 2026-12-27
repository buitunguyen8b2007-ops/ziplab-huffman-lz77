"""File operations behind the desktop interface. Free of Qt, so they are testable alone."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from ziplab.format import HEADER_SIZE, MAGIC, compress_bytes, decompress_bytes, inspect_zlab, pack_directory, unpack_directory
from ziplab.gzip_codec import compress_gzip, decompress_gzip
from ziplab.metrics import CompressionStats, sha256_hex


@dataclass
class Source:
    """What the user opened. `data` is the file content, or the bundle for a directory."""

    path: Path
    kind: str  # "file", "directory" or "zlab"
    data: bytes
    header: Optional[dict] = None
    file_count: int = 1


@dataclass
class CompressReport:
    output: Path
    blob: bytes
    stats: CompressionStats
    decompress_ms: float
    restored_sha256: str

    @property
    def identical(self) -> bool:
        return self.restored_sha256 == self.stats.sha256


@dataclass
class ExtractReport:
    output: Path
    size: int
    sha256: str
    crc32: str
    elapsed_ms: float
    files: List[str]


def open_source(path: Path) -> Source:
    path = Path(path)
    if path.is_dir():
        data, names = pack_directory(path)
        return Source(path, "directory", data, file_count=sum(not n.endswith("/") for n in names))
    data = path.read_bytes()
    if data[:4] == MAGIC:
        return Source(path, "zlab", data, header=inspect_zlab(data))
    return Source(path, "file", data)


def write_atomic(path: Path, data: bytes) -> None:
    """Write through a temporary file, so a failure never leaves a half-written output."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ziplab-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        elif os.name == "posix":
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(tmp, 0o666 & ~umask)  # mkstemp creates 0600 files
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _refuse_overwriting(source: Path, output: Path) -> None:
    if output.exists() and source.exists() and os.path.samefile(source, output):
        raise ValueError("Tệp kết quả trùng với tệp gốc. Hãy chọn tên khác.")


def compress_to(source: Source, output: Path, mode: str, window_size: int = 32768) -> CompressReport:
    """Compress, save, then read the saved file back and decompress it to verify it."""
    output = Path(output)
    _refuse_overwriting(source.path, output)
    blob, stats = compress_bytes(
        source.data, mode=mode, is_directory=source.kind == "directory", window_size=window_size
    )
    write_atomic(output, blob)
    _, meta = decompress_bytes(output.read_bytes())
    return CompressReport(output, blob, stats, meta["decompression_time_ms"], meta["sha256"])


def free_name(path: Path) -> Path:
    """Return `path`, or "name (2)", "name (3)"... if something already exists there."""
    candidate, n = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


def extract_to(source: Source, output: Path) -> ExtractReport:
    """Decompress a `.zlab` file. `output` is a file, or a new folder for a directory archive."""
    output = Path(output)
    raw, meta = decompress_bytes(source.data)
    if meta["is_directory"]:
        output = free_name(output)
        files = unpack_directory(raw, output)
    else:
        _refuse_overwriting(source.path, output)
        write_atomic(output, raw)
        files = [output.name]
    return ExtractReport(output, len(raw), meta["sha256"], meta["actual_crc32"], meta["decompression_time_ms"], files)


@dataclass
class TamperReport:
    byte_offset: int
    detected: bool
    message: str


def tamper_test(blob: bytes) -> TamperReport:
    """Flip one bit in the middle of the payload (in memory only) and try to decompress."""
    payload_size = len(blob) - HEADER_SIZE
    offset = HEADER_SIZE + payload_size // 2 if payload_size else 18  # 18: inside the CRC field
    damaged = bytearray(blob)
    damaged[offset] ^= 0x10
    try:
        decompress_bytes(bytes(damaged))
    except ValueError as exc:
        return TamperReport(offset, True, str(exc))
    return TamperReport(offset, False, "Bit bị lật không ảnh hưởng tới dữ liệu giải nén.")


def export_gzip(source: Source, output: Path) -> int:
    if source.kind == "directory" or (source.header and source.header["is_directory"]):
        raise ValueError("Định dạng gzip chỉ chứa được một tệp, không nén được thư mục.")
    output = Path(output)
    _refuse_overwriting(source.path, output)
    data = decompress_bytes(source.data)[0] if source.kind == "zlab" else source.data
    packed = compress_gzip(data, filename=output.stem)
    if decompress_gzip(packed)[0] != data:
        raise RuntimeError("Tệp .gz không giải nén về đúng dữ liệu gốc")
    write_atomic(output, packed)
    return len(packed)


def import_gzip(path: Path, output: Path) -> ExtractReport:
    output = Path(output)
    _refuse_overwriting(Path(path), output)
    data, meta = decompress_gzip(Path(path).read_bytes())
    write_atomic(output, data)
    return ExtractReport(output, len(data), sha256_hex(data), meta["crc32"], 0.0, [output.name])
