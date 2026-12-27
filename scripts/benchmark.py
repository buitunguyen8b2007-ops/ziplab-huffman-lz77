"""Benchmark ZipLab modes against the gzip, zstd and xz found on this machine (F4, N1, N2)."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ziplab import MODE_LZ77_HUFFMAN, compress_bytes, compute_entropy, compute_frequencies, decompress_bytes, sha256_hex  # noqa: E402
from ziplab.compare import EXTERNAL_TOOLS, compare, tool_version  # noqa: E402
from ziplab.lz77 import lz77_compress  # noqa: E402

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


def _window_scaling(path: Path) -> dict:
    """Measure how the LZ77 window size W affects ratio, time and work per search (T4).

    `avg_probes` counts the candidates examined per search with the default chain limit
    C = 64, and `avg_probes_unlimited` the same without a limit. Unlike the running time,
    these counts are exact and reproducible.
    """
    data = path.read_bytes()
    points = []
    for w in [256, 1024, 4096, 8192, 16384, 32768]:
        times = []
        for _ in range(3):
            blob, stats = compress_bytes(data, mode=MODE_LZ77_HUFFMAN, window_size=w)
            times.append(stats.compression_time_ms)
        assert decompress_bytes(blob)[0] == data
        limited: Dict[str, int] = {}
        unlimited: Dict[str, int] = {}
        lz77_compress(data, window_size=w, stats=limited)
        t0 = time.perf_counter()
        lz77_compress(data, window_size=w, max_chain=w, stats=unlimited)
        points.append({
            "window_size": w,
            "compressed_size": len(blob),
            "ratio": round(stats.ratio, 4),
            "compress_ms": round(min(times), 3),
            "unlimited_lz77_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            "avg_probes": round(limited["probes"] / limited["searches"], 2),
            "avg_probes_unlimited": round(unlimited["probes"] / unlimited["searches"], 2),
        })
    return {"filename": path.name, "original_size": len(data), "max_chain": 64, "points": points}


def run_benchmarks() -> None:
    files_out = []
    missing: List[str] = []
    for path in _benchmark_inputs():
        print(f"  {path.name} ({path.stat().st_size:,} B)", flush=True)
        data = path.read_bytes()
        freqs = compute_frequencies(data)
        info = FILE_LABELS.get(path.name, {"label": path.name, "category": "Khác"})
        results, missing = compare(data)
        files_out.append({
            "filename": path.name,
            "label": info["label"],
            "category": info["category"],
            "size": len(data),
            "symbol_count": len(freqs),
            "entropy_bits": round(compute_entropy(freqs), 4),
            "sha256": sha256_hex(data)[:16],
            "results": results,
        })

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "tools": {tool: tool_version(tool) for tool in EXTERNAL_TOOLS},
        },
        "files": files_out,
        "window_scaling": _window_scaling(CANTERBURY_DIR / "alice29.txt"),
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote benchmark results to {OUT_JSON}")
    if missing:
        print(f"Skipped, not available on this machine: {', '.join(missing)}")


if __name__ == "__main__":
    run_benchmarks()
