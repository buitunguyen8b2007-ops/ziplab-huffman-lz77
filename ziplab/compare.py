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
