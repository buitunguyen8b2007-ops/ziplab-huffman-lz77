"""Generate the synthetic benchmark samples (source code, CSV, BMP, gzip, skewed signal).

The Canterbury Corpus and the Vietnamese text are real documents, so they are committed
as-is instead of being generated; see sample_data/README.md for their origin.
"""

from __future__ import annotations

import gzip
import random
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_data"


def _make_bmp_bytes(width: int = 128, height: int = 96) -> bytes:
    """Create a valid uncompressed 24-bit BMP image with geometric bands & gradients."""
    row_stride = (width * 3 + 3) & ~3
    pixel_size = row_stride * height
    file_size = 54 + pixel_size

    header = bytearray()
    header.extend(b"BM")
    header.extend(struct.pack("<IHHI", file_size, 0, 0, 54))
    header.extend(struct.pack("<IIIHHIIIIII", 40, width, height, 1, 24, 0, pixel_size, 2835, 2835, 0, 0))

    pixels = bytearray()
    for y in range(height):
        row = bytearray(row_stride)
        for x in range(width):
            # Clean academic gradient + stripes (realistic BMP compressibility)
            band = (x // 16 + y // 16) % 2
            r = 18 if band == 0 else min(255, 40 + x)
            g = min(255, 60 + y * 2)
            b = min(255, 110 + ((x + y) % 80))
            idx = x * 3
            row[idx] = b
            row[idx + 1] = g
            row[idx + 2] = r
        pixels.extend(row)
    return bytes(header + pixels)


def generate_all() -> None:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Mã nguồn Python (tổng hợp từ chính lõi ziplab)
    src_parts = []
    for p in sorted((ROOT / "ziplab").glob("*.py")):
        src_parts.append(f"# === {p.name} ===\n" + p.read_text(encoding="utf-8"))
    source_blob = "\n\n".join(src_parts)
    (SAMPLE_DIR / "source_code.py").write_text(source_blob, encoding="utf-8")

    # 2. CSV có cấu trúc
    rng = random.Random(2026)
    lines = ["student_id,full_name,faculty,algorithm,original_bytes,compressed_bytes,entropy_bits,avg_len_bits,status"]
    faculties = ["CSE", "MTR", "ECE", "BJS", "EFM"]
    algos = ["huffman_static", "huffman_adaptive_fgk", "lz77_huffman", "arithmetic"]
    for i in range(1, 361):
        fac = rng.choice(faculties)
        alg = rng.choice(algos)
        orig = rng.choice([4096, 8192, 16384, 24576, 32768])
        comp = int(orig * rng.uniform(0.32, 0.78))
        ent = round(rng.uniform(3.8, 5.4), 4)
        avg = round(ent + rng.uniform(0.01, 0.08), 4)
        lines.append(f"VJU2026{i:04d},Nguyen Van A {i%25},{fac},{alg},{orig},{comp},{ent},{avg},PASS")
    (SAMPLE_DIR / "dataset_sales.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 3. Ảnh BMP không nén (128x96 RGB)
    (SAMPLE_DIR / "gradient_pattern.bmp").write_bytes(_make_bmp_bytes(128, 96))

    # 4. Tệp đã nén (entropy cao ~7.99 bits/byte)
    random_raw = random.Random(1337).randbytes(12288)
    compressed_bytes = gzip.compress(random_raw, compresslevel=9, mtime=0)
    (SAMPLE_DIR / "compressed_archive.gz").write_bytes(compressed_bytes)

    # 5. Skewed binary distribution (96% 0x00, 4% 0x01) — demonstrates Arithmetic > Huffman
    rng2 = random.Random(777)
    skewed = bytes(0 if rng2.random() < 0.96 else 1 for _ in range(16384))
    (SAMPLE_DIR / "skewed_signal.bin").write_bytes(skewed)

    print(f"Generated 5 synthetic sample files in {SAMPLE_DIR}")


if __name__ == "__main__":
    generate_all()
