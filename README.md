# ZipLab — Công cụ nén tệp Huffman và LZ77

> **Đề tài 30** — Bộ đề bài tập lớn học phần **Toán rời rạc**  
> **Trường Đại học Việt Nhật (VNU-VJU) – Đại học Quốc gia Hà Nội**  
> Nội dung giáo trình: *5.1 Cây có gốc; 5.2.3 Mã tiền tố và mã Huffman; 2.5 Độ phức tạp*

🌐 **Web Demo trực tuyến (GitHub Pages):**  
`https://buitunguyen8b2007-ops.github.io/ziplab-huffman-lz77/`

*(Chạy trực tiếp 100% trên trình duyệt bằng JavaScript thuần — hỗ trợ kéo thả tệp thật, vẽ cây Huffman tương tác, cửa sổ trượt LZ77, kiểm tra CRC-32 / tamper test, biểu đồ benchmark thực tế và chứng minh toán học T1–T4.)*

🖥️ **Ứng dụng máy tính để bàn:** xem mục [Ứng dụng để bàn](#ứng-dụng-để-bàn).

---

## Tính năng chính

| Mã | Yêu cầu | Triển khai trong ZipLab |
|---|---|---|
| **F1** | Nén/giải nén tệp & thư mục, header riêng, canonical Huffman, CRC-32 | Định dạng nhị phân `.zlab` (24-byte header + CRC-32 IEEE 802.3 + đóng gói thư mục an toàn chống path traversal) |
| **F2** | 3 chế độ nén | `static` (Huffman tĩnh chính tắc), `adaptive` (Huffman thích nghi FGK), `lz77` (LZ77 + Canonical Huffman) |
| **F3** | Hiển thị cây Huffman, bảng mã, entropy $H$, độ dài trung bình $L$ | Ứng dụng để bàn và `ziplab tree` đọc lại mã thật từ **tệp `.zlab` đã nén** (cả 3 chế độ F2) + Web SVG tương tác có zoom/pan, bảng mã chính tắc, đồng hồ bất đẳng thức Kraft & cận $[H, H+1)$ |
| **F4** | Báo cáo tỷ lệ nén, tốc độ, so sánh với `gzip`, `zstd`, `xz` | Tab **So sánh** của ứng dụng và `ziplab compare` đo trực tiếp trên máy (tỷ lệ, MB/s nén và giải nén), bỏ qua công cụ không có trên máy; `scripts/benchmark.py` xuất `docs/data/benchmarks.json` cho biểu đồ web |
| **T1–T4** | Cài đặt chuẩn + chứng minh toán học | Đầy đủ trong [`docs/proofs.md`](docs/proofs.md) và tab **Thuật toán & Chứng minh** trên web |
| **N1–N2** | Corpus chuẩn + 5 loại tệp tự chọn + SHA-256 + biểu đồ đánh đổi | 11 tệp Canterbury Corpus nguyên bản + 6 tệp tự chọn trong `sample_data/` ([nguồn](sample_data/README.md)), kiểm chứng SHA-256 100%, biểu đồ Pareto Tỷ lệ nén – Thời gian |
| **Mở rộng** | Mã số học & gzip RFC 1952 | Arithmetic Coding 32-bit (`ziplab/arithmetic.py`) + đọc/ghi `.gz` chuẩn RFC 1952 (`ziplab/gzip_codec.py`; tự cài phần vỏ RFC 1952, luồng DEFLATE bên trong dùng `zlib` của Python) |

---

## Cấu trúc dự án

```text
ziplab-huffman-lz77/
├── ziplab/                     # Thư viện nén Python thuần
│   ├── bitstream.py            # BitWriter / BitReader (MSB-first & LSB-first)
│   ├── crc32.py                # IEEE 802.3 CRC-32
│   ├── metrics.py              # Entropy H, L, tổng Kraft, SHA-256
│   ├── huffman_static.py       # T1: Min-heap O(|Σ| log |Σ|) + T3: Canonical Huffman
│   ├── huffman_adaptive.py     # T4: FGK Adaptive Huffman + verify_sibling_property()
│   ├── lz77.py                 # T4: LZ77 cửa sổ trượt với bảng băm 3 byte
│   ├── lz77_huffman.py         # Mode 3: LZ77 + dual Canonical Huffman (DEFLATE-style)
│   ├── arithmetic.py           # Mở rộng: Mã số học 32-bit
│   ├── gzip_codec.py           # Mở rộng: Đọc/ghi gzip chuẩn RFC 1952
│   ├── analysis.py             # F3: dựng lại cây và bảng mã từ tệp gốc hoặc tệp .zlab
│   ├── compare.py              # F4: đo và so sánh với gzip / zstd / xz
│   ├── format.py               # Định dạng .zlab, nén/giải nén tệp & thư mục
│   └── cli.py                  # Giao diện dòng lệnh
├── ziplab_desktop/             # Ứng dụng để bàn PySide6 (Qt)
│   ├── main_window.py          # Cửa sổ chính: Nén & Giải nén, Cây Huffman, So sánh
│   ├── widgets.py              # Cây Huffman có zoom/kéo, biểu đồ tỷ lệ – thời gian
│   ├── operations.py           # Thao tác tệp (không phụ thuộc Qt)
│   ├── tasks.py                # Chạy việc nặng ở luồng nền
│   └── theme.py
├── packaging/ziplab_app.py     # Điểm vào cho PyInstaller
├── tests/                      # Bộ kiểm thử pytest tự động
├── scripts/
│   ├── generate_samples.py     # Sinh 5 tệp mẫu tổng hợp (mã nguồn, CSV, BMP, gz, skewed)
│   ├── benchmark.py            # Chạy benchmark so sánh với gzip / zstd / xz
│   ├── experiments.py          # Các thực nghiệm bổ sung trong báo cáo
│   └── quality.py              # So với nghiệm tối ưu và đo hiệu quả của từng tối ưu
├── lean/                       # Chứng minh hình thức bằng Lean 4 (xem lean/README.md)
├── sample_data/                # Dữ liệu mẫu (nguồn gốc: sample_data/README.md)
│   └── canterbury/             # 11 tệp Canterbury Corpus nguyên bản + SHA1SUM
└── docs/                       # Ứng dụng Web tĩnh triển khai lên GitHub Pages
    ├── index.html
    ├── styles.css
    ├── js/
    │   ├── ziplab-core.js      # Port toàn bộ lõi nén sang JavaScript thuần
    │   ├── tree-viz.js         # Vẽ cây Huffman SVG tương tác
    │   ├── lz77-viz.js         # Mô phỏng cửa sổ trượt LZ77
    │   ├── charts.js           # Biểu đồ SVG hiệu năng & scaling theo cửa sổ
    │   └── app.js
    ├── data/benchmarks.json    # Kết quả đo thực tế từ Python
    └── proofs.md               # Chứng minh toán học T1–T4
```

---

## Ứng dụng để bàn

![Tab Cây Huffman của ứng dụng ZipLab](docs/images/desktop-tree.png)

Cần Python 3.9 trở lên. Mở cửa sổ lệnh trong thư mục dự án rồi chạy:

```bash
python -m pip install ".[desktop]"
python -m ziplab_desktop
```

- **Nén & Giải nén:** mở hoặc kéo thả tệp/thư mục, chọn chế độ và cửa sổ LZ77. Sau khi lưu, ứng dụng tự đọc lại tệp, giải nén và so SHA-256. Nút **Thử lật 1 bit** cho thấy CRC-32 phát hiện dữ liệu hỏng.
- **Cây Huffman & Bảng mã:** vẽ cây của tệp gốc, hoặc cây thật nằm trong tệp `.zlab`, kèm $H$, $L$ và tổng Kraft.
- **So sánh trên máy này:** đo ZipLab với `gzip`, `zstd`, `xz`, có bảng MB/s và biểu đồ đánh đổi.

Tạo bản chạy được không cần cài Python (kết quả trong `dist/ZipLab`):

```bash
python -m pip install pyinstaller
python -m PyInstaller --windowed --name ZipLab --paths . packaging/ziplab_app.py
```

---

## Cài đặt & Sử dụng CLI

```bash
# Chạy kiểm thử tự động (gồm kiểm tra bất biến sibling property từng byte)
pytest -v

# Sinh dữ liệu mẫu và chạy benchmark (bỏ qua công cụ thiếu; khoảng 1 phút)
python3 scripts/generate_samples.py
python3 scripts/benchmark.py

# Nén một tệp hoặc cả thư mục sang định dạng .zlab
python3 -m ziplab compress sample_data/vietnamese_text.txt out.zlab --mode lz77
python3 -m ziplab compress sample_data/ out_dir.zlab --mode static

# Giải nén và kiểm chứng CRC-32
python3 -m ziplab decompress out.zlab restored.txt

# Xem header nhị phân .zlab
python3 -m ziplab inspect out.zlab

# Hiển thị bảng mã Canonical Huffman, Entropy H, độ dài TB L và tổng Kraft
python3 -m ziplab tree sample_data/vietnamese_text.txt
python3 -m ziplab tree out.zlab

# So sánh tỷ lệ và tốc độ với gzip, zstd, xz trên máy này
python3 -m ziplab compare sample_data/vietnamese_text.txt

# Ghi/đọc định dạng chuẩn gzip (RFC 1952)
python3 -m ziplab gzip sample_data/vietnamese_text.txt out.gz
python3 -m ziplab gzip out.gz restored.txt -d
```

---

## Chứng minh toán học & Định dạng `.zlab`

Xem tài liệu đầy đủ tại [`docs/proofs.md`](docs/proofs.md), bao gồm:
1. **T1:** Độ phức tạp $O(|\Sigma| \log |\Sigma|)$ và chứng minh tính tối ưu Huffman (bổ đề hai lá tần suất nhỏ nhất + lập luận trao đổi).
2. **T2:** Chứng minh bất đẳng thức Kraft $\sum 2^{-\ell_a} \le 1$ (hai chiều) và cận $H \le L_{\text{Huff}} < H + 1$.
3. **T3:** Chứng minh tính duy nhất và không tiền tố của mã Huffman chính tắc.
4. **T4:** Độ phức tạp LZ77 theo kích thước cửa sổ $W$ và chứng minh bảo toàn tính chất anh em (sibling property) trong Huffman thích nghi FGK.

Sáu định lý, trong đó có tính tối ưu của Huffman, được Lean 4 kiểm tra: xem [`lean/README.md`](lean/README.md).
5. Đặc tả 24-byte header `.zlab` và so sánh **Mã số học vs Huffman** trên phân phối siêu lệch.
