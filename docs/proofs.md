# Chứng minh Toán học & Phân tích Thuật toán — ZipLab (Đề tài 30)

**Học phần:** Toán rời rạc — Trường Đại học Việt Nhật (VNU-VJU), ĐHQGHN  
**Nội dung liên quan:** 5.1 Cây có gốc; 5.2.3 Mã tiền tố và mã Huffman; 2.5 Độ phức tạp thuật toán.

---

## T1. Thuật toán Huffman $O(|\Sigma| \log |\Sigma|)$ và Chứng minh tính tối ưu

### 1.1. Mô hình bài toán
Cho bảng chữ cái $\Sigma$ với $|\Sigma| = n \ge 2$ và tần suất xuất hiện (hoặc xác suất) $p_a > 0$ cho mỗi $a \in \Sigma$. Một mã tiền tố nhị phân tương ứng 1–1 với một cây nhị phân có gốc $T$ trong đó mỗi ký tự $a \in \Sigma$ nằm ở một lá có độ sâu $\ell_a(T)$. Hàm chi phí (độ dài có trọng số) của cây là:

$$B(T) = \sum_{a \in \Sigma} p_a \ell_a(T)$$

### 1.2. Độ phức tạp khi cài đặt bằng hàng đợi ưu tiên (min-heap)
1. **Khởi tạo:** Chèn $n$ lá vào min-heap nhị phân theo khóa tần suất: $O(n)$ (hoặc $O(n \log n)$ khi push từng phần tử).
2. **Vòng lặp gộp:** Thực hiện đúng $n - 1$ lần lặp. Mỗi lần thực hiện 2 phép `heappop` và 1 phép `heappush` trên heap có kích thước tối đa $n$: mỗi phép tốn $O(\log n)$.
3. **Suy ra độ dài mã:** Duyệt DFS trên cây có $2n - 1$ đỉnh: $O(n)$.

**Tổng độ phức tạp thời gian:** $O(n \log n) = O(|\Sigma| \log |\Sigma|)$.  
**Độ phức tạp không gian:** $O(|\Sigma|)$.

*(Cài đặt thực tế: [`ziplab/huffman_static.py`](../ziplab/huffman_static.py) — hàm `build_huffman_tree`.)*

### 1.3. Bổ đề Lựa chọn Tham lam (Greedy-Choice Lemma)
> **Bổ đề 1.** Cho $x, y \in \Sigma$ là hai ký tự có tần suất nhỏ nhất ($p_x \le p_y \le p_a$ với mọi $a \in \Sigma \setminus \{x, y\}$). Khi đó tồn tại một cây mã tiền tố tối ưu $T'$ trong đó $x$ và $y$ là hai lá anh em (siblings) ở độ sâu lớn nhất của $T'$.

**Chứng minh (lập luận trao đổi — exchange argument):**  
Lấy một cây mã tiền tố tối ưu bất kỳ $T$. Gọi $d = \max_{a \in \Sigma} \ell_a(T)$ là độ sâu lớn nhất. Trong cây tối ưu, mọi nút trong đều có đúng 2 con (nếu có nút trong 1 con, ta rút gọn nút đó để giảm độ sâu mọi lá trong cây con, mâu thuẫn tính tối ưu). Vì vậy, tồn tại cặp lá anh em $b, c$ ở độ sâu $d$ sao cho $p_b \le p_c$.

Theo giả thiết, $p_x \le p_b$ và $p_y \le p_c$. Ta tạo cây $T_1$ từ $T$ bằng cách hoán đổi vị trí của $x$ và $b$. Độ thay đổi chi phí là:

$$B(T) - B(T_1) = p_x d + p_b \ell_x(T) - \big(p_b d + p_x \ell_x(T)\big) = (p_b - p_x)\big(d - \ell_x(T)\big) \ge 0$$

vì $p_b \ge p_x$ và $d \ge \ell_x(T)$. Suy ra $B(T_1) \le B(T)$, nên $T_1$ cũng là cây tối ưu và có $x$ ở độ sâu $d$.

Tiếp theo, tạo cây $T'$ từ $T_1$ bằng cách hoán đổi vị trí của $y$ và $c$ (lưu ý nếu $y = b$ hoặc $c = x$ thì sau bước 1 ta vẫn có thể giữ $x$ cố định và hoán đổi nút còn lại; trường hợp $\{x,y\} = \{b,c\}$ đã thỏa ngay). Tương tự:

$$B(T_1) - B(T') = (p_c - p_y)\big(d - \ell_y(T_1)\big) \ge 0$$

Vậy $B(T') \le B(T_1) \le B(T)$. Do $T$ tối ưu, $B(T') = B(T)$ nên $T'$ là cây tối ưu có $x, y$ là anh em ở độ sâu lớn nhất. $\square$

### 1.4. Định lý Cấu trúc con Tối ưu và Quy nạp
> **Định lý 1 (Tính tối ưu của Huffman).** Thuật toán Huffman luôn tạo ra cây mã tiền tố tối ưu.

**Chứng minh (quy nạp theo $n = |\Sigma|$):**
- **Cơ sở ($n = 2$):** Cây duy nhất đầy đủ gán độ dài 1 bit cho mỗi ký tự, rõ ràng tối ưu.
- **Giả thiết quy nạp:** Giả sử thuật toán Huffman tối ưu với mọi bảng chữ kích thước $n - 1$.
- **Bước quy nạp:** Với bảng chữ $\Sigma$ kích thước $n$, gọi $x, y$ là hai ký tự tần suất nhỏ nhất. Thay $\{x, y\}$ bằng một ký tự gộp $z$ có tần suất $p_z = p_x + p_y$, tạo bảng chữ $\Sigma' = (\Sigma \setminus \{x, y\}) \cup \{z\}$ có $n - 1$ phần tử. Với mọi cây $T$ có $x, y$ là anh em, nếu gộp $x, y$ thành lá $z$ ta thu được cây $T_{\text{sub}}$ trên $\Sigma'$ thỏa:

$$B(T) = B(T_{\text{sub}}) + p_x + p_y$$

Theo giả thiết quy nạp, thuật toán Huffman trên $\Sigma'$ tạo cây tối ưu $T'_{\text{sub}}$ sao cho $B(T'_{\text{sub}}) \le B(T_{\text{sub}})$ với mọi cây trên $\Sigma'$. Tách lá $z$ thành hai con $x, y$ thu được cây Huffman $T_{\text{Huff}}$ trên $\Sigma$. Với bất kỳ cây tối ưu $T^*$ trên $\Sigma$, theo Bổ đề 1 tồn tại cây tối ưu $T'$ cùng chi phí có $x, y$ là anh em. Khi đó:

$$B(T_{\text{Huff}}) = B(T'_{\text{sub}}) + p_x + p_y \le B(T'_{\text{sub of } T'}) + p_x + p_y = B(T') = B(T^*)$$

Vậy $T_{\text{Huff}}$ đạt chi phí nhỏ nhất. $\square$

---

## T2. Bất đẳng thức Kraft và Cận Shannon $H \le L_{\text{Huff}} < H + 1$

### 2.1. Bất đẳng thức Kraft
> **Định lý 2 (Kraft).** Cho dãy số nguyên dương $\ell_1, \ell_2, \dots, \ell_n$. Tồn tại một mã tiền tố nhị phân với các độ dài từ mã $\ell_1, \dots, \ell_n$ **khi và chỉ khi**:
> $$\sum_{i=1}^{n} 2^{-\ell_i} \le 1$$

**Chứng minh:**
- **Chiều thuận ($\Rightarrow$):** Giả sử tồn tại mã tiền tố tương ứng cây nhị phân $T$. Đặt $\ell_{\max} = \max_i \ell_i$. Mỗi từ mã độ dài $\ell_i$ (nút lá ở độ sâu $\ell_i$) "chặn" đúng $2^{\ell_{\max} - \ell_i}$ lá tiềm năng ở độ sâu $\ell_{\max}$ của cây nhị phân đầy đủ độ sâu $\ell_{\max}$. Do tính tiền tố, không có lá nào là tổ tiên của lá khác, nên các tập lá bị chặn đôi một rời nhau. Tổng số lá ở độ sâu $\ell_{\max}$ là $2^{\ell_{\max}}$, do đó:
  $$\sum_{i=1}^{n} 2^{\ell_{\max} - \ell_i} \le 2^{\ell_{\max}} \iff \sum_{i=1}^{n} 2^{-\ell_i} \le 1$$

- **Chiều nghịch ($\Leftarrow$):** Không mất tính tổng quát, giả sử $\ell_1 \le \ell_2 \le \dots \le \ell_n$ và $\sum_{i=1}^n 2^{-\ell_i} \le 1$. Ta gán tham lam từng từ mã trên cây nhị phân đầy đủ độ sâu $\ell_n$ (duyệt theo thứ tự từ điển nhị phân):
  - Chọn $c_1 = 0^{\ell_1}$.
  - Sau khi đã chọn $c_1, \dots, c_{k-1}$ đôi một không là tiền tố của nhau, tổng số lá ở mức $\ell_k$ bị loại bỏ bởi các nút trước đó là:
    $$\sum_{i=1}^{k-1} 2^{\ell_k - \ell_i} = 2^{\ell_k} \sum_{i=1}^{k-1} 2^{-\ell_i} < 2^{\ell_k} \sum_{i=1}^{n} 2^{-\ell_i} \le 2^{\ell_k}$$
  Vì đây là số nguyên nhỏ hơn $2^{\ell_k}$, vẫn còn ít nhất một nút khả dụng ở độ sâu $\ell_k$ không nằm trong cây con của bất kỳ $c_i$ ($i < k$) nào. Chọn nút đầu tiên làm $c_k$. Lặp đến $k = n$ thu được mã tiền tố hợp lệ. $\square$

### 2.2. Cận Shannon $H \le L_{\text{Huff}} < H + 1$
Với phân phối xác suất $\{p_a\}$ ($\sum_a p_a = 1, p_a > 0$) trên bảng chữ có $|\Sigma| \ge 2$, định nghĩa entropy Shannon:

$$H = -\sum_{a \in \Sigma} p_a \log_2 p_a = \sum_{a \in \Sigma} p_a \log_2 \frac{1}{p_a}$$

#### Cận dưới ($H \le L$ cho mọi mã tiền tố):
Đặt $q_a = \frac{2^{-\ell_a}}{Z}$ với $Z = \sum_{a \in \Sigma} 2^{-\ell_a} \le 1$ (theo bất đẳng thức Kraft). Xét hiệu:

$$H - L = \sum_a p_a \log_2 \frac{1}{p_a} - \sum_a p_a \ell_a = \sum_a p_a \log_2 \frac{2^{-\ell_a}}{p_a}$$

Áp dụng bất đẳng thức $\ln x \le x - 1$ (với mọi $x > 0$, dấu bằng khi và chỉ khi $x = 1$), hay $\log_2 x \le \frac{1}{\ln 2}(x - 1)$:

$$H - L \le \frac{1}{\ln 2} \sum_a p_a \left(\frac{2^{-\ell_a}}{p_a} - 1\right) = \frac{1}{\ln 2} \left(\sum_a 2^{-\ell_a} - \sum_a p_a\right) = \frac{1}{\ln 2}(Z - 1) \le 0$$

Suy ra $H \le L$ với **mọi** mã tiền tố, đặc biệt $H \le L_{\text{Huff}}$.

#### Cận trên ($L_{\text{Huff}} < H + 1$):
Chọn độ dài mã Shannon–Fano $\ell_a^* = \lceil -\log_2 p_a \rceil$. Vì $|\Sigma| \ge 2$ nên mọi $p_a < 1$, do đó $\ell_a^* \ge 1$ là số nguyên dương như Định lý Kraft yêu cầu. Khi đó:

$$-\log_2 p_a \le \ell_a^* < -\log_2 p_a + 1$$

Kiểm tra điều kiện Kraft cho $\{\ell_a^*\}$:

$$\sum_{a \in \Sigma} 2^{-\ell_a^*} \le \sum_{a \in \Sigma} 2^{\log_2 p_a} = \sum_{a \in \Sigma} p_a = 1$$

Theo chiều nghịch của Định lý Kraft, tồn tại một mã tiền tố có độ dài $\{\ell_a^*\}$. Do mã Huffman là tối ưu trong mọi mã tiền tố (Định lý 1):

$$L_{\text{Huff}} \le \sum_{a \in \Sigma} p_a \ell_a^* < \sum_{a \in \Sigma} p_a (-\log_2 p_a + 1) = H + 1$$

Kết hợp hai vế: **$H \le L_{\text{Huff}} < H + 1$**. $\square$

> **Trường hợp suy biến $|\Sigma| = 1$.** Khi đó $H = 0$, nhưng cài đặt vẫn phải dùng 1 bit cho mỗi ký tự nên $L = 1 = H + 1$: cận trên **không còn chặt ngặt**. Vì vậy định lý cần giả thiết $|\Sigma| \ge 2$, và lệnh `ziplab tree` in `n/a` cho tệp chỉ có một loại ký tự.

---

## T3. Mã Huffman chính tắc (Canonical Huffman) và Tính duy nhất

### 3.1. Thuật toán sinh mã chính tắc
Cho dãy độ dài hợp lệ $\{\ell_a\}_{a \in \Sigma}$ thỏa Kraft:
1. Sắp xếp các ký tự $a_1, a_2, \dots, a_n$ theo thứ tự ưu tiên: **độ dài $\ell_{a_i}$ tăng dần**, nếu bằng nhau thì theo **giá trị ký tự $a_i$ tăng dần** (quy tắc phá hòa cố định).
2. Gán:
   - $c_1 = 0$ (ghi đủ $\ell_{a_1}$ bit).
   - Với $i = 2, \dots, n$:
     $$c_i = (c_{i-1} + 1) \ll (\ell_{a_i} - \ell_{a_{i-1}})$$

### 3.2. Chứng minh tính duy nhất và tính tiền tố
> **Định lý 3.** Nếu $\Sigma$ có thứ tự toàn phần cố định, thì dãy độ dài $\{\ell_a\}$ thỏa bất đẳng thức Kraft **xác định duy nhất** bảng mã Huffman chính tắc $\{c_a\}$, và bảng mã đó luôn là mã tiền tố hợp lệ (không tràn quá $\ell_a$ bit).

**Chứng minh:**
1. **Tính duy nhất:** Thứ tự $(a_1, \dots, a_n)$ là duy nhất do phép sắp xếp theo cặp khóa $(\ell_a, a)$ trên tập hữu hạn có thứ tự toàn phần (không bao giờ xảy ra hai ký tự phân biệt trùng cả khóa thứ hai). Hệ thức truy hồi $c_1 = 0$ và $c_i = (c_{i-1} + 1) \cdot 2^{\ell_i - \ell_{i-1}}$ là hàm xác định (deterministic), nên mỗi $c_i$ chỉ có đúng một giá trị.
2. **Không tràn bit và tính tiền tố:** Xét biểu diễn nhị phân chuẩn hóa dưới dạng số thực thuộc $[0, 1)$: $r_i = c_i \cdot 2^{-\ell_i}$. Bằng quy nạp:
   - $r_1 = 0$ chiếm đoạn $[0, 2^{-\ell_1})$.
   - Bước $i$:
     $$r_i = (c_{i-1} + 1) \cdot 2^{\ell_i - \ell_{i-1}} \cdot 2^{-\ell_i} = r_{i-1} + 2^{-\ell_{i-1}} = \sum_{j=1}^{i-1} 2^{-\ell_j}$$
   Do đó, từ mã $c_i$ tương ứng đúng nửa khoảng nhị phân $I_i = [r_i, r_i + 2^{-\ell_i})$.
   - Các khoảng $I_1, I_2, \dots, I_n$ **đôi một rời nhau** vì điểm đầu của $I_i$ đúng bằng điểm cuối của $I_{i-1}$.
   - Không có tràn bit vì điểm cuối của $I_n$ là $\sum_{j=1}^n 2^{-\ell_j} \le 1$ (theo bất đẳng thức Kraft), nên $c_n < 2^{\ell_n}$.
   - Trong hệ cơ số 2, một từ mã $c_j$ là tiền tố của $c_k$ khi và chỉ khi $I_k \subseteq I_j$. Do các $I_i$ rời nhau, **không tồn tại tiền tố**.

**Ý nghĩa thực tiễn:** Header của tệp `.zlab` chỉ cần lưu cặp `(symbol, length)` thay vì lưu cấu trúc cây nhị phân — tiết kiệm không gian đáng kể và giải mã nhanh bằng bảng `first_code[length]`. $\square$

---

## T4. LZ77 với Bảng băm và Huffman thích nghi (FGK)

### 4.1. Phân tích độ phức tạp của LZ77 tìm kiếm khớp bằng bảng băm
Trong [`ziplab/lz77.py`](../ziplab/lz77.py):
- Dữ liệu đầu vào độ dài $n$.
- Cửa sổ trượt kích thước $W$ (mặc định $32\,768$ byte).
- Bảng băm 3 byte `head[h]` ánh xạ mỗi chuỗi 3 byte về vị trí xuất hiện gần nhất trong $2^{15} = 32\,768$ bucket, kết hợp mảng liên kết ngược `prev[pos]` để duyệt các ứng viên trong phạm vi `pos - cand <= W`.
- Giới hạn chiều dài chuỗi xung đột tối đa $C$ (`max_chain = 64`) và chiều dài khớp tối đa $M$ (`max_match = 258`).

**Độ phức tạp:**
- **Không gian:** $O(n + B)$ với $B = 2^{15}$ bucket, vì `prev` lưu một liên kết cho mỗi vị trí của dữ liệu. (Có thể giảm còn $O(W + B)$ nếu dùng bộ đệm vòng.)
- **Thời gian:** xem Mệnh đề 1.
- **Giải nén:** $O(n)$, không phụ thuộc $W$, vì mỗi byte đầu ra chỉ được chép một lần.

> **Mệnh đề 1 (Độ phức tạp theo kích thước cửa sổ).** Với cửa sổ $W$, giới hạn chuỗi $C$ và chiều dài khớp tối đa $M$, thời gian nén là
> $$T(n, W) = O\big(n \cdot \min(W, C) \cdot M\big).$$

**Chứng minh.** Bộ nén tìm khớp tại nhiều nhất $n$ vị trí (mỗi token một lần). Tại vị trí $i$, vòng lặp đi ngược chuỗi băm và dừng khi `pos - cand > W` hoặc khi đã xét $C$ ứng viên. Các ứng viên trong một chuỗi là các vị trí phân biệt và giảm dần, nên có không quá $W$ ứng viên thuộc đoạn $[i - W, i - 1]$. Vậy mỗi lần tìm xét nhiều nhất $\min(W, C)$ ứng viên, mỗi ứng viên so sánh không quá $M$ byte, tốn $O(\min(W, C) \cdot M)$. Ngoài ra, mỗi vị trí được chèn vào bảng băm đúng một lần với chi phí $O(1)$, tổng cộng $O(n)$. Cộng lại ta được điều phải chứng minh. $\square$

**Hệ quả.**
- Nếu không giới hạn chuỗi ($C \ge W$), cận trở thành $O(n \cdot W \cdot M)$: **tuyến tính theo $W$**.
- Nếu $C$ cố định và $W \ge C$, cận là $O(n \cdot C \cdot M)$: **không còn phụ thuộc $W$**. Đây là lý do có tham số `max_chain = 64`.
- **Trường hợp trung bình:** nếu $\bar c(W)$ là số ứng viên trung bình mỗi lần tìm thì thời gian là $O(n + n \cdot \bar c(W) \cdot M)$. Với dữ liệu có phân bố ổn định, một chuỗi 3 byte cho trước xuất hiện trong cửa sổ với số lần tỷ lệ với $W$, nên khi chưa chạm giới hạn $C$ ta kỳ vọng $\bar c(W) \approx \alpha W$.

**Kiểm chứng thực nghiệm** trên `alice29.txt` (152 089 byte). Số ứng viên là số đếm chính xác nên lặp lại được, khác với thời gian chạy vốn dao động theo máy:

| $W$ (byte) | Tỷ lệ nén | $\bar c$ không giới hạn | $\bar c$ với $C = 64$ |
|---:|---:|---:|---:|
| 256 | 1,978× | 0,36 | 0,35 |
| 1 024 | 2,191× | 1,47 | 1,40 |
| 4 096 | 2,402× | 5,60 | 5,38 |
| 8 192 | 2,509× | 11,05 | 9,49 |
| 16 384 | 2,608× | 21,44 | 15,69 |
| 32 768 | 2,699× | 40,74 | 22,62 |

Khi không giới hạn, $\bar c$ tăng khoảng 113 lần trong khi $W$ tăng 128 lần, tức gần tuyến tính như dự đoán. Với $C = 64$, đường cong bẹt dần khi $W$ lớn vì nhiều chuỗi đã chạm giới hạn. Tỷ lệ nén tăng theo $W$ nhưng chậm dần. Đây chính là sự đánh đổi được vẽ trong biểu đồ ở tab **Đánh giá hiệu năng**.

### 4.2. Huffman thích nghi (FGK) và Bảo toàn Tính chất Anh em (Sibling Property)
> **Định nghĩa (Tính chất anh em — Gallager 1978).** Một cây nhị phân có trọng số thỏa mãn *tính chất anh em* khi và chỉ khi:
> 1. Mọi nút (trừ gốc) đều có đúng một nút anh em;
> 2. Tồn tại một thứ tự liệt kê toàn bộ nút $v_1, v_2, \dots, v_{2k+1}$ theo **trọng số không giảm** ($w(v_1) \le w(v_2) \le \dots \le w(v_{2k+1}) = w(\text{root})$) sao cho mọi cặp liên tiếp $(v_{2j-1}, v_{2j})$ là hai anh em cùng cha.

> **Định lý (Gallager).** Một cây mã tiền tố nhị phân là **cây Huffman tối ưu** cho trọng số lá của nó khi và chỉ khi nó thỏa mãn tính chất anh em.

**Chứng minh bảo toàn theo thuật toán FGK ([`ziplab/huffman_adaptive.py`](../ziplab/huffman_adaptive.py)):**  
Quy ước đánh số `order` tăng dần từ dưới lên trên, từ trái sang phải (gốc có `order` lớn nhất). Giả sử trước khi đọc ký tự $a$, cây $T$ thỏa tính chất anh em.

Ký hiệu $v_1, v_2, \dots$ là các nút theo `order` tăng dần. `NYT` luôn là $v_1$: nó có trọng số 0, còn mọi lá ký tự có trọng số $\ge 1$ sau khi cập nhật xong.

> **Bổ đề 2.** Khi cây có ít nhất một ký tự, cha của `NYT` luôn là $v_3$, và anh em của `NYT` là $v_2$.
>
> *Chứng minh.* Ngay sau khi tách `NYT` cũ (đang ở vị trí thấp nhất), hai con mới chiếm hai vị trí thấp nhất $v_1, v_2$, còn nút cha `old_nyt` là $v_3$. Sau đó, cha $q = v_3$ chỉ có thể rời vị trí nếu bị hoán đổi:
> - *Bị chọn làm `highest` cho một nút $x$ thấp hơn:* $x$ chỉ có thể là $v_1$ hoặc $v_2$. `NYT` không bao giờ được tăng trọng số, còn $v_2$ là con của $q$ nên thuật toán không đổi chỗ với $q$.
> - *Tự đổi chỗ lên cao khi đến lượt $q$ được tăng:* vòng lặp chỉ đến $q$ sau khi con $u = v_2$ của nó được tăng tại chỗ. Vì $w(q) = w(u) + 0$, $q$ thuộc cùng khối với $u$. Nếu trong khối có nút nào cao hơn $q$ thì $u$ đã bị đổi chỗ lên đó và không còn là con của $q$. Vậy $q$ đã là nút cao nhất khối, không có hoán đổi. $\square$

1. **Trường hợp 1 ($a$ chưa từng xuất hiện):**  
   Nút `NYT` (trọng số $0$, đứng đầu dãy thứ tự) được tách thành nút trong `old_nyt` (giữ `order` cũ, trọng số 0) có hai con: `new_nyt` (trọng số 0, `order - 2`) và lá mới `leaf(a)` (trọng số 0, `order - 1`). Hai nút mới là anh em, đứng cạnh nhau ở đầu dãy, nên tính chất anh em **vẫn đúng ngay sau khi tách**. Sau đó thực hiện vòng lặp tăng trọng số từ `leaf(a)` lên gốc.

2. **Trường hợp 2 (Vòng lặp tăng trọng số từ nút `u` lên gốc):**  
   Gọi $w = u.\text{weight}$, $p = u.\text{parent}$ và `highest` là nút có `order` **lớn nhất** trong khối các nút cùng trọng số $w$.

   **(2a) `highest` không phải là cha của `u`** (có thể chính là `u`).
   - *Hoán đổi (nếu `u ≠ highest`):* đổi chỗ hai cây con tại `u` và `highest`, giữ nguyên số `order` của từng *vị trí*. Hai nút có **cùng trọng số $w$** nên dãy trọng số theo `order` **không thay đổi**, và các cặp vị trí anh em $(v_{2j-1}, v_{2j})$ **không thay đổi**. Phép đổi hợp lệ vì `highest` không thể là tổ tiên khác của $u$: tổ tiên $g$ phía trên $p$ có $w(g) = w(p) + w(\text{anh em của } p) > w(p) \ge w$, do anh em của $p$ có trọng số dương: chỉ `NYT` và các nút vừa tách mới có trọng số 0, mà anh em của `NYT` là $v_2$ luôn là lá (con phải có `order` thấp hơn cha, trong khi dưới $v_2$ chỉ còn $v_1$) nên không thể là $p$.
   - *Tăng `u.weight` lên $w + 1$:* `u` đứng ở **cuối khối** trọng số $w$, nên nút ngay sau nó có trọng số $\ge w + 1$. Dãy vẫn không giảm.

   **(2b) `highest` chính là cha $p$ của `u`.**  
   Khi đó $w(p) = w(u)$, nên anh em của $u$ có trọng số 0, tức là `NYT`. Theo Bổ đề 2, $u = v_2$ và $p = v_3$ đứng **liền kề** nhau. Thuật toán không hoán đổi mà tăng $u$ tại chỗ. Lúc này bất đẳng thức $w(v_2) \le w(v_3)$ **tạm thời bị vi phạm** ($w + 1 > w$). Bước lặp kế tiếp xử lý đúng nút $p$: nó là nút cao nhất khối $w$ nên không bị hoán đổi, và được tăng lên $w + 1$. Khi đó $w(v_2) = w(v_3) = w + 1 \le w(v_4)$, thứ tự được khôi phục. Vậy hai bước liên tiếp này, xét gộp lại, vẫn bảo toàn tính chất anh em.

   Lặp lại cho nút cha đến khi tăng xong gốc. Mỗi nút trên đường đi được cộng đúng 1, nên khi kết thúc ta lại có $w(\text{cha}) = w(\text{trái}) + w(\text{phải})$ tại mọi nút trong, và tính chất anh em đúng trên toàn cây. $\square$

Ngoài chứng minh lý thuyết, bộ kiểm thử [`tests/test_ziplab.py`](../tests/test_ziplab.py) gọi hàm `verify_sibling_property()` **sau từng byte một** trên cả phía nén và phía giải nén với dữ liệu ngẫu nhiên, văn bản tiếng Việt và phân phối lệch — tất cả đều đạt 100%.

---

## Định dạng tệp `.zlab` (F1)

Mỗi tệp `.zlab` gồm header cố định **24 byte (big-endian)** nối tiếp bởi dữ liệu nén:

| Offset | Kích thước | Trường | Mô tả |
|---:|---:|---|---|
| 0 | 4 B | `magic` | Chuỗi ASCII `ZLAB` (`5A 4C 41 42`) |
| 4 | 1 B | `version` | Phiên bản định dạng (`0x01`) |
| 5 | 1 B | `mode` | `0`: Huffman tĩnh, `1`: Huffman thích nghi FGK, `2`: LZ77+Huffman, `3`: Mã số học |
| 6 | 1 B | `flags` | Bit 0 = `1` nếu là archive thư mục nhiều tệp (thư mục rỗng được lưu thành mục có đường dẫn kết thúc bằng `/`) |
| 7 | 1 B | `reserved` | Dự phòng (`0x00`) |
| 8 | 8 B | `orig_size` | Kích thước dữ liệu gốc (`uint64`) |
| 16 | 4 B | `crc32` | Mã kiểm tra IEEE 802.3 CRC-32 của dữ liệu gốc (`uint32`) |
| 20 | 4 B | `payload_size` | Kích thước phần payload đã nén (`uint32`) |
| 24 | $N$ B | `payload` | Bảng mã chính tắc (nếu mode 0/2) + dòng bit nén |

---

## Hướng mở rộng

1. **Mã số học (Arithmetic Coding):** Huffman bị chặn dưới bởi độ dài nguyên tối thiểu 1 bit/ký tự. Khi nguồn có phân phối rất lệch (ví dụ tệp `skewed_signal.bin`: 96% byte `0x00`, 4% byte `0x01`), entropy $H \approx 0.24$ bits/byte nên Huffman tĩnh luôn cần $\ge 1.00$ bit/byte, trong khi Arithmetic Coding ([`ziplab/arithmetic.py`](../ziplab/arithmetic.py)) tiệm cận sát $H$ (~0.25 bits/byte, nhỏ hơn gấp ~4 lần!).
2. **Đọc & ghi chuẩn gzip (RFC 1952):** Module [`ziplab/gzip_codec.py`](../ziplab/gzip_codec.py) đóng gói header 10 byte (`1F 8B 08 ...`), trường `FNAME`, và trailer 8 byte (`CRC-32` + `ISIZE`), đọc được tệp gồm nhiều member, và đã được kiểm thử tương thích hai chiều với lệnh GNU `gzip`. Riêng luồng DEFLATE (RFC 1951) bên trong do thư viện chuẩn `zlib` của Python xử lý, không phải phần tự cài đặt.
