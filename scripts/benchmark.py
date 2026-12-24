"""Benchmark ZipLab modes against gzip, zstd (if installed), and xz (F4, N1, N2)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ziplab import (  # noqa: E402
    MODE_ADAPTIVE_HUFFMAN,
    MODE_ARITHMETIC,
    MODE_LZ77_HUFFMAN,
    MODE_STATIC_HUFFMAN,
    compress_bytes,
    compute_entropy,
    compute_frequencies,
    decompress_bytes,
    sha256_hex,
)

SAMPLE_DIR = ROOT / "sample_data"
CANTERBURY_DIR = SAMPLE_DIR / "canterbury"
OUT_JSON = ROOT / "docs" / "data" / "benchmarks.json"

FILE_LABELS: Dict[str, Dict[str, str]] = {
    "alice29.txt": {"label": "alice29.txt – văn xuôi tiếng Anh", "category": "Canterbury"},
    "asyoulik.txt": {"label": "asyoulik.txt – kịch Shakespeare", "category": "Canterbury"},
    "cp.html": {"label": "cp.html – trang HTML", "category": "Canterbury"},
    "fields.c": {"label": "fields.c – mã nguồn C", "category": "Canterbury"},
    "grammar.lsp": {"label": "grammar.lsp – mã nguồn LISP", "category": "Canterbury"},
    "kennedy.xls": {"label": "kennedy.xls – bảng tính Excel", "category": "Canterbury"},
    "lcet10.txt": {"label": "lcet10.txt – văn bản kỹ thuật", "category": "Canterbury"},
    "plrabn12.txt": {"label": "plrabn12.txt – thơ Milton", "category": "Canterbury"},
    "ptt5": {"label": "ptt5 – ảnh fax CCITT", "category": "Canterbury"},
    "sum": {"label": "sum – tệp thực thi SPARC", "category": "Canterbury"},
    "xargs.1": {"label": "xargs.1 – trang man GNU", "category": "Canterbury"},
    "vietnamese_text.txt": {"label": "Truyện Kiều (tiếng Việt, UTF-8)", "category": "Tự chọn"},
    "source_code.py": {"label": "Mã nguồn Python", "category": "Tự chọn"},
    "dataset_sales.csv": {"label": "Bảng dữ liệu CSV", "category": "Tự chọn"},
    "gradient_pattern.bmp": {"label": "Ảnh BMP không nén", "category": "Tự chọn"},
    "compressed_archive.gz": {"label": "Tệp đã nén (.gz)", "category": "Tự chọn"},
    "skewed_signal.bin": {"label": "Tín hiệu lệch 96/4 (mở rộng)", "category": "Mở rộng"},
}


def _bench_external(tool: str, args_comp: List[str], args_decomp: List[str], data: bytes) -> Optional[dict]:
    if shutil.which(tool) is None:
        return None
    t0 = time.perf_counter()
    cproc = subprocess.run([tool, *args_comp], input=data, capture_output=True, check=True)
    comp_ms = (time.perf_counter() - t0) * 1000.0
    comp_bytes = cproc.stdout

    t1 = time.perf_counter()
    dproc = subprocess.run([tool, *args_decomp], input=comp_bytes, capture_output=True, check=True)
    decomp_ms = (time.perf_counter() - t1) * 1000.0
    assert dproc.stdout == data, f"{tool} roundtrip failed!"

    orig = len(data)
    comp = len(comp_bytes)
    return {
        "algo": tool,
        "display": tool,
        "family": "external",
        "original_size": orig,
        "compressed_size": comp,
        "ratio": round(orig / comp, 4) if comp else 0.0,
        "space_saving_pct": round((1.0 - comp / orig) * 100.0, 2) if orig else 0.0,
        "bits_per_byte": round(comp * 8.0 / orig, 4) if orig else 0.0,
        "avg_code_length": None,
        "kraft_sum": None,
        "shannon_bound_ok": None,
        "compress_ms": round(comp_ms, 3),
        "decompress_ms": round(decomp_ms, 3),
        "speed_mb_s": round((orig / 1e6) / (comp_ms / 1000.0), 3) if comp_ms > 0 else 0.0,
        "sha256_match": True,
    }


def _get_tool_version(tool: str) -> Optional[str]:
    if shutil.which(tool) is None:
        return None
    try:
        out = subprocess.run([tool, "--version"], capture_output=True, text=True, timeout=5)
        first = (out.stdout or out.stderr).splitlines()[0].strip()
        version = re.search(r"\d+(?:\.\d+)+", first)
        return f"{tool} {version.group()}" if version else first
    except Exception:
        return tool


def _benchmark_inputs() -> List[Path]:
    """Canterbury Corpus files (checked against SHA1SUM) followed by the custom samples."""
    corpus = []
    for line in (CANTERBURY_DIR / "SHA1SUM").read_text(encoding="ascii").splitlines():
        digest, name = line.split()
        path = CANTERBURY_DIR / name
        if hashlib.sha1(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"{path} does not match the original Canterbury Corpus file")
        corpus.append(path)
    custom = sorted(p for p in SAMPLE_DIR.iterdir() if p.name in FILE_LABELS)
    return corpus + custom


def run_benchmarks() -> None:
    missing = [t for t in ("gzip", "zstd", "xz") if shutil.which(t) is None]
    if missing:
        raise SystemExit(f"Missing tools: {', '.join(missing)}. Install them first (e.g. apt install zstd).")
    tools_info = {
        "gzip": _get_tool_version("gzip"),
        "zstd": _get_tool_version("zstd"),
        "xz": _get_tool_version("xz"),
    }

    ziplab_modes = [
        ("static", "Huffman tĩnh", MODE_STATIC_HUFFMAN),
        ("adaptive", "Huffman thích nghi (FGK)", MODE_ADAPTIVE_HUFFMAN),
        ("lz77", "LZ77 + Huffman", MODE_LZ77_HUFFMAN),
        ("arithmetic", "Mã số học", MODE_ARITHMETIC),
    ]

    files_out = []
    for path in _benchmark_inputs():
        print(f"  {path.name} ({path.stat().st_size:,} B)", flush=True)
        data = path.read_bytes()
        freqs = compute_frequencies(data)
        entropy = compute_entropy(freqs)
        digest = sha256_hex(data)
        info = FILE_LABELS.get(path.name, {"label": path.name, "category": "Khác"})

        results = []
        for slug, display, mode_id in ziplab_modes:
            blob, stats = compress_bytes(data, mode=mode_id)
            restored, meta = decompress_bytes(blob, verify_crc=True)
            assert restored == data and meta["sha256"] == digest

            results.append({
                "algo": slug,
                "display": display,
                "family": "ziplab",
                "original_size": stats.original_size,
                "compressed_size": stats.compressed_size,
                "ratio": round(stats.ratio, 4),
                "space_saving_pct": round(stats.space_saving_pct, 2),
                "bits_per_byte": round(stats.bits_per_byte, 4),
                "avg_code_length": round(stats.avg_code_length, 4),
                "kraft_sum": round(stats.kraft_sum, 6),
                "shannon_bound_ok": stats.satisfies_shannon_bound if mode_id == MODE_STATIC_HUFFMAN else None,
                "compress_ms": round(stats.compression_time_ms, 3),
                "decompress_ms": round(meta["decompression_time_ms"], 3),
                "speed_mb_s": round(
                    (stats.original_size / 1e6) / (stats.compression_time_ms / 1000.0), 3
                )
                if stats.compression_time_ms > 0
                else 0.0,
                "sha256_match": True,
                "crc32": stats.crc32_hex,
            })

        for tool, cargs, dargs in [
            ("gzip", ["-6", "-c"], ["-d", "-c"]),
            ("zstd", ["-q", "-c"], ["-d", "-q", "-c"]),
            ("xz", ["-c"], ["-d", "-c"]),
        ]:
            res = _bench_external(tool, cargs, dargs, data)
            if res is not None:
                results.append(res)

        files_out.append({
            "filename": path.name,
            "label": info["label"],
            "category": info["category"],
            "size": len(data),
            "symbol_count": len(freqs),
            "entropy_bits": round(entropy, 4),
            "sha256": digest[:16],
            "results": results,
        })

    # Window size scaling experiment for T4 complexity analysis on source_code.py
    src_data = (SAMPLE_DIR / "source_code.py").read_bytes()
    window_exp = []
    for w in [256, 1024, 4096, 8192, 16384, 32768]:
        blob, stats = compress_bytes(src_data, mode=MODE_LZ77_HUFFMAN, window_size=w)
        restored, _ = decompress_bytes(blob, verify_crc=True)
        assert restored == src_data
        window_exp.append({
            "window_size": w,
            "compressed_size": len(blob),
            "ratio": round(stats.ratio, 4),
            "compress_ms": round(stats.compression_time_ms, 3),
        })

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "tools": tools_info,
        },
        "files": files_out,
        "window_scaling": {
            "filename": "source_code.py",
            "original_size": len(src_data),
            "points": window_exp,
        },
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote benchmark results to {OUT_JSON}")
    print("Detected tools:", tools_info)


if __name__ == "__main__":
    run_benchmarks()
