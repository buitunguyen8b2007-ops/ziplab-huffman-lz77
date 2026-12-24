"""Generate reproducible benchmark sample files covering N1 (Canterbury-style + 5 custom types + skewed)."""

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

    # 1. Văn bản tiếng Việt (UTF-8)
    vn_para = (
        "Nén dữ liệu không mất thông tin là ứng dụng trực tiếp của lý thuyết cây và lý thuyết thông tin. "
        "Trong học phần Toán rời rạc tại Trường Đại học Việt Nhật – ĐHQGHN, mã Huffman xây dựng cây nhị phân "
        "đầy đủ tối ưu với độ phức tạp O(|Σ| log |Σ|) nhờ hàng đợi ưu tiên (min-heap). "
        "Độ dài trung bình L của mã tiền tố luôn thỏa mãn bất đẳng thức Kraft và bị chặn trong khoảng [H, H + 1), "
        "với H là entropy Shannon. Thuật toán DEFLATE kết hợp LZ77 dùng bảng băm cửa sổ trượt cùng mã Huffman "
        "chính tắc (canonical Huffman) để đạt tỷ lệ nén cao và tốc độ giải nén rất nhanh.\n"
    )
    (SAMPLE_DIR / "vietnamese_text.txt").write_text(vn_para * 42, encoding="utf-8")

    # 2. Mã nguồn Python (tổng hợp từ chính lõi ziplab)
    src_parts = []
    for p in sorted((ROOT / "ziplab").glob("*.py")):
        src_parts.append(f"# === {p.name} ===\n" + p.read_text(encoding="utf-8"))
    source_blob = "\n\n".join(src_parts)
    (SAMPLE_DIR / "source_code.py").write_text(source_blob, encoding="utf-8")

    # 3. CSV có cấu trúc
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

    # 4. Ảnh BMP không nén (128x96 RGB)
    (SAMPLE_DIR / "gradient_pattern.bmp").write_bytes(_make_bmp_bytes(128, 96))

    # 5. Tệp đã nén (entropy cao ~7.99 bits/byte)
    random_raw = random.Random(1337).randbytes(12288)
    compressed_bytes = gzip.compress(random_raw, compresslevel=9)
    (SAMPLE_DIR / "compressed_archive.gz").write_bytes(compressed_bytes)

    # 6. Canterbury-style English prose
    prose = (
        "Alice was beginning to get very tired of sitting by her sister on the bank, "
        "and of having nothing to do: once or twice she had peeped into the book her sister was reading, "
        "but it had no pictures or conversations in it, 'and what is the use of a book,' thought Alice "
        "'without pictures or conversation?' So she was considering in her own mind whether the pleasure "
        "of making a daisy-chain would be worth the trouble of getting up and picking the daisies, "
        "when suddenly a White Rabbit with pink eyes ran close by her.\n"
    )
    (SAMPLE_DIR / "canterbury_alice.txt").write_text(prose * 48, encoding="utf-8")

    # 7. Canterbury-style structured HTML
    html_block = (
        '<section class="card"><h2>Huffman Tree Node</h2>'
        '<p class="meta">Frequency: <strong>128</strong> | Depth: <code>4</code> | Code: <code>1010</code></p>'
        '<ul><li>Left edge: bit 0</li><li>Right edge: bit 1</li><li>Kraft term: 1/16</li></ul></section>\n'
    )
    html_doc = "<!DOCTYPE html><html><head><title>ZipLab Sample</title></head><body>\n" + (html_block * 90) + "</body></html>\n"
    (SAMPLE_DIR / "canterbury_markup.html").write_text(html_doc, encoding="utf-8")

    # 8. Skewed binary distribution (96% 0x00, 4% 0x01) — demonstrates Arithmetic > Huffman
    rng2 = random.Random(777)
    skewed = bytes(0 if rng2.random() < 0.96 else 1 for _ in range(16384))
    (SAMPLE_DIR / "skewed_signal.bin").write_bytes(skewed)

    print(f"Generated {len(list(SAMPLE_DIR.iterdir()))} sample files in {SAMPLE_DIR}")


if __name__ == "__main__":
    generate_all()
