# Chứng minh hình thức bằng Lean 4

Chỉ dùng thư viện lõi của Lean 4.37.1, không cần Mathlib. Cài [elan](https://github.com/leanprover/elan) rồi chạy:

```bash
cd lean
lake build
```

| Định lý trong Lean | Nội dung |
|---|---|
| `Huffman.huffman_optimal` | Cây do thuật toán Huffman dựng có chi phí nhỏ nhất trong mọi cây nhị phân đầy đủ có cùng các lá |
| `Prefix.kraft` | Mã tiền tố bất kỳ thỏa bất đẳng thức Kraft (chiều cần) |
| `Prefix.Code.table_prefixFree` | Bảng mã đọc từ một cây là mã tiền tố |
| `Prefix.Code.decode_encode` | Mã hóa rồi giải mã theo cây cho lại dãy ban đầu |
| `Prefix.canon_valid` | Mã chính tắc có đúng các độ dài đã cho và là mã tiền tố |
| `LZ77.decode_correct` | Giải nén dãy token LZ77 hợp lệ cho đúng dữ liệu gốc, kể cả khi đoạn chép chồng lên chính nó |

Khi dựng xong, `ZipLab.lean` in các tiên đề mà mỗi định lý dựa vào; không có `sorryAx` nghĩa là không còn chỗ bỏ trống.

Chưa hình thức hóa: cận entropy, độ phức tạp, Huffman thích nghi FGK và mã số học. Lean kiểm tra thuật toán viết lại trong Lean, không kiểm tra trực tiếp mã Python.
