/-
  Tính đúng của LZ77 (T4): giải nén dãy token hợp lệ cho đúng dữ liệu gốc,
  kể cả khi đoạn chép chồng lên chính nó (độ dài lớn hơn khoảng lùi).
-/
namespace ZipLab.LZ77
open List

variable {α : Type}

inductive Token (α : Type) where
  | lit (a : α)
  | copy (d l : Nat)

/-- Chép `l` phần tử, mỗi lần lấy phần tử cách cuối `d` vị trí. -/
def copyN (out : List α) (d : Nat) : Nat → Option (List α)
  | 0 => some out
  | l+1 => do
    let a ← if d = 0 then none else out[out.length - d]?
    copyN (out ++ [a]) d l

/-- Bộ giải nén. -/
def decode : List α → List (Token α) → Option (List α)
  | out, [] => some out
  | out, .lit a :: ts => decode (out ++ [a]) ts
  | out, .copy d l :: ts => do decode (← copyN out d l) ts

/-- `Valid x i ts`: dãy `ts` mô tả đúng phần dữ liệu của `x` từ vị trí `i` đến hết. Đây là
    điều kiện mà bộ tìm khớp bảo đảm, vì nó luôn so lại từng phần tử. -/
inductive Valid (x : List α) : Nat → List (Token α) → Prop where
  | nil : Valid x x.length []
  | lit {i a ts} : x[i]? = some a → Valid x (i+1) ts → Valid x i (.lit a :: ts)
  | copy {i d l ts} : 1 ≤ d → d ≤ i → i + l ≤ x.length →
      (∀ t < l, x[i+t]? = x[i+t-d]?) → Valid x (i+l) ts → Valid x i (.copy d l :: ts)

theorem take_snoc (x : List α) (i a) (h : x[i]? = some a) :
    x.take i ++ [a] = x.take (i+1) := by
  rw [take_add_one, h]; rfl

theorem copyN_correct (x : List α) (d l i : Nat) (h1 : 1 ≤ d) (h2 : d ≤ i)
    (h3 : i + l ≤ x.length) (h : ∀ t < l, x[i+t]? = x[i+t-d]?) :
    copyN (x.take i) d l = some (x.take (i+l)) := by
  induction l generalizing i with
  | zero => rfl
  | succ l ih =>
    have hi : i < x.length := by omega
    have h0 := h 0 (by omega)
    simp only [Nat.add_zero] at h0
    have hlen : (x.take i).length = i := by simp; omega
    have hget : (x.take i)[(x.take i).length - d]? = some x[i] := by
      rw [hlen, getElem?_take_of_lt (by omega), ← h0]; exact getElem?_eq_getElem hi
    have := ih (i+1) (by omega) (by omega) (fun t ht => by
      have := h (t+1) (by omega)
      rwa [show i + (t+1) = i+1+t by omega] at this)
    rw [copyN, ite_eq_right (by omega), hget]
    simp only [Option.bind_eq_bind, Option.bind_some]
    rw [take_snoc x i _ (getElem?_eq_getElem hi), this]
    congr 2; omega

theorem decode_from (x : List α) (i ts) (h : Valid x i ts) :
    decode (x.take i) ts = some x := by
  induction h with
  | nil => simp [decode]
  | lit ha _ ih => rw [decode, take_snoc x _ _ ha, ih]
  | copy h1 h2 h3 h4 _ ih =>
    rw [decode, copyN_correct x _ _ _ h1 h2 h3 h4]; exact ih

/-- **Khứ hồi.** Giải nén một dãy token hợp lệ cho đúng dữ liệu gốc. -/
theorem decode_correct (x : List α) (ts) (h : Valid x 0 ts) : decode [] ts = some x := by
  simpa using decode_from x 0 ts h

/-- Khớp chồng lấn: một ký tự và một cặp (lùi 1, chép 5) cho sáu ký tự giống nhau. -/
example : decode [] [Token.lit 'a', .copy 1 5] = some ['a','a','a','a','a','a'] := by decide

end ZipLab.LZ77
