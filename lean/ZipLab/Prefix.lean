/-
  Mã tiền tố: bất đẳng thức Kraft (T2), giải mã đúng, và mã chính tắc (T3).
  Để tránh số thực, tổng `∑ 2^(-ℓ)` được nhân với `2^m`, `m` là độ dài lớn nhất.
-/
namespace ZipLab.Prefix
open List

/-- Không từ mã nào là phần đầu của từ mã khác. -/
abbrev PrefixFree (C : List (List Bool)) : Prop :=
  C.Pairwise fun u v => ¬ u <+: v ∧ ¬ v <+: u

/-- Tổng Kraft đã nhân với `2^m`. -/
def kraftSum (m : Nat) (C : List (List Bool)) : Nat :=
  (C.map fun w => 2 ^ (m - w.length)).sum

/-- Các từ mã bắt đầu bằng bit `b`, sau khi bỏ bit đó. -/
def tail? (b : Bool) : List Bool → Option (List Bool)
  | [] => none
  | a :: w => if a = b then some w else none

def tails (b : Bool) (C : List (List Bool)) : List (List Bool) := C.filterMap (tail? b)

theorem tail?_eq {b w v} : tail? b v = some w ↔ v = b :: w := by
  cases v <;> simp [tail?]

theorem mem_tails {b C w} : w ∈ tails b C ↔ (b :: w) ∈ C := by
  simp [tails, mem_filterMap, tail?_eq]

theorem tails_prefixFree {C} (b) (h : PrefixFree C) : PrefixFree (tails b C) := by
  unfold tails PrefixFree
  rw [pairwise_filterMap]
  refine h.imp ?_
  intro u v huv u' hu v' hv
  rw [tail?_eq] at hu hv
  subst hu hv
  simpa [cons_prefix_cons] using huv

theorem kraftSum_split (m) (C : List (List Bool)) (h : [] ∉ C) :
    kraftSum (m+1) C = kraftSum m (tails false C) + kraftSum m (tails true C) := by
  induction C with
  | nil => rfl
  | cons w C ih =>
    have ih := ih (fun h' => h (mem_cons_of_mem _ h'))
    match w, h with
    | [], h => simp at h
    | a :: w, _ =>
      have e : m + 1 - (w.length + 1) = m - w.length := by omega
      cases a <;> simp [kraftSum, tails, tail?, e] at ih ⊢ <;> omega

/-- **Bất đẳng thức Kraft.** Mã tiền tố có các từ mã dài không quá `m`
    thì `∑ 2^(m - ℓ) ≤ 2^m`, tức `∑ 2^(-ℓ) ≤ 1`. -/
theorem kraft (m) (C : List (List Bool)) (hp : PrefixFree C)
    (hl : ∀ w ∈ C, w.length ≤ m) : kraftSum m C ≤ 2 ^ m := by
  by_cases h : [] ∈ C
  · -- từ mã rỗng là phần đầu của mọi từ mã nên nó là từ mã duy nhất
    obtain ⟨A, B, rfl⟩ := append_of_mem h
    have h1 := pairwise_append.1 hp
    have hA : A = [] := eq_nil_iff_forall_not_mem.2 fun a ha =>
      (h1.2.2 a ha [] (by simp)).2 nil_prefix
    have hB : B = [] := eq_nil_iff_forall_not_mem.2 fun b hb =>
      ((pairwise_cons.1 h1.2.1).1 b hb).1 nil_prefix
    subst hA hB; simp [kraftSum]
  · induction m generalizing C with
    | zero =>
      have : C = [] := eq_nil_iff_forall_not_mem.2 fun w hw =>
        h (by have := hl w hw; rw [length_eq_zero_iff.1 (by omega : w.length = 0)] at hw; exact hw)
      subst this; simp [kraftSum]
    | succ m ih =>
      have key : ∀ b, kraftSum m (tails b C) ≤ 2 ^ m := by
        intro b
        have hp' := tails_prefixFree b hp
        have hl' : ∀ w ∈ tails b C, w.length ≤ m := fun w hw => by
          have := hl _ (mem_tails.1 hw); simpa using this
        by_cases h' : [] ∈ tails b C
        · obtain ⟨A, B, hAB⟩ := append_of_mem h'
          rw [hAB] at hp' ⊢
          have h1 := pairwise_append.1 hp'
          have hA : A = [] := eq_nil_iff_forall_not_mem.2 fun a ha =>
            (h1.2.2 a ha [] (by simp)).2 nil_prefix
          have hB : B = [] := eq_nil_iff_forall_not_mem.2 fun b hb =>
            ((pairwise_cons.1 h1.2.1).1 b hb).1 nil_prefix
          subst hA hB; simp [kraftSum]
        · exact ih _ hp' hl' h'
      rw [kraftSum_split m C h, Nat.pow_succ]
      have := key false; have := key true; omega

/-! ### Cây mã và giải mã -/

inductive Code (α : Type) where
  | leaf (a : α)
  | node (l r : Code α)

namespace Code
variable {α : Type}

/-- Bảng mã: đi trái ghi `false`, đi phải ghi `true`. -/
def table : Code α → List (α × List Bool)
  | leaf a => [(a, [])]
  | node l r => (l.table.map fun p => (p.1, false :: p.2)) ++
                (r.table.map fun p => (p.1, true :: p.2))

/-- Đọc một ký hiệu từ dòng bit. -/
def read : Code α → List Bool → Option (α × List Bool)
  | leaf a, bs => some (a, bs)
  | node _ _, [] => none
  | node l r, b :: bs => if b then r.read bs else l.read bs

/-- Đọc `n` ký hiệu. -/
def decode (t : Code α) : Nat → List Bool → Option (List α)
  | 0, _ => some []
  | n+1, bs => do
    let (a, rest) ← t.read bs
    return a :: (← t.decode n rest)

theorem read_table (t : Code α) (a w rest) (h : (a, w) ∈ t.table) :
    t.read (w ++ rest) = some (a, rest) := by
  induction t generalizing w with
  | leaf b => simp [table] at h; obtain ⟨rfl, rfl⟩ := h; rfl
  | node l r hl hr =>
    simp only [table, mem_append, mem_map, Prod.mk.injEq, Prod.exists] at h
    rcases h with ⟨a', w', h, rfl, rfl⟩ | ⟨a', w', h, rfl, rfl⟩
    · simpa [read] using hl _ h
    · simpa [read] using hr _ h

/-- **Giải mã đúng.** Nối các từ mã của một dãy ký hiệu rồi giải mã thì ra đúng dãy đó. -/
theorem decode_encode (t : Code α) (msg : List (α × List Bool))
    (h : ∀ p ∈ msg, p ∈ t.table) (rest : List Bool) :
    t.decode msg.length (msg.flatMap Prod.snd ++ rest) = some (msg.map Prod.fst) := by
  induction msg with
  | nil => rfl
  | cons p msg ih =>
    have h1 := read_table t p.1 p.2 (msg.flatMap Prod.snd ++ rest) (h p (by simp))
    have h2 := ih fun q hq => h q (mem_cons_of_mem _ hq)
    simp [decode, h1, h2]

/-- Bảng mã của một cây là mã tiền tố. -/
theorem table_prefixFree (t : Code α) : PrefixFree (t.table.map Prod.snd) := by
  induction t with
  | leaf a => simp [table, PrefixFree]
  | node l r hl hr =>
    unfold PrefixFree at *
    simp only [table, map_append, map_map]
    refine pairwise_append.2 ⟨?_, ?_, ?_⟩
    · rw [pairwise_map] at hl ⊢; simpa [cons_prefix_cons] using hl
    · rw [pairwise_map] at hr ⊢; simpa [cons_prefix_cons] using hr
    · intro u hu v hv
      simp only [mem_map, Function.comp_apply] at hu hv
      obtain ⟨p, _, rfl⟩ := hu; obtain ⟨q, _, rfl⟩ := hv
      simp [cons_prefix_cons]
end Code

/-! ### Mã chính tắc -/

/-- Từ mã chính tắc (dạng số) cho dãy độ dài, bắt đầu từ giá trị `c` ở độ dài `k`. -/
def canonAux : Nat → Nat → List Nat → List (Nat × Nat)
  | _, _, [] => []
  | c, k, l :: ls => (c * 2 ^ (l - k), l) :: canonAux (c * 2 ^ (l - k) + 1) l ls

/-- Mã chính tắc của dãy độ dài không giảm: cặp (giá trị, độ dài). -/
def canon (ls : List Nat) : List (Nat × Nat) := canonAux 0 0 ls

/-- Từ mã `(c, l)` là phần đầu của `(c', l')`. -/
def IsPrefix (p q : Nat × Nat) : Prop := p.2 ≤ q.2 ∧ q.1 / 2 ^ (q.2 - p.2) = p.1

/-- Bất biến: mọi từ mã sinh ra sau giá trị `c` (độ dài `k`) đều có `k` bit đầu `≥ c`,
    và nếu tổng Kraft còn đủ chỗ thì từ mã viết vừa trong độ dài của nó. -/
theorem canonAux_spec (m : Nat) (ls : List Nat) (c k : Nat)
    (hs : (k :: ls).Pairwise (· ≤ ·)) (hm : ∀ l ∈ ls, l ≤ m)
    (hk : c * 2 ^ (m - k) + (ls.map fun l => 2 ^ (m - l)).sum ≤ 2 ^ m) :
    (canonAux c k ls).map Prod.snd = ls ∧
    (∀ p ∈ canonAux c k ls, k ≤ p.2 ∧ c ≤ p.1 / 2 ^ (p.2 - k) ∧ p.1 < 2 ^ p.2) ∧
    (canonAux c k ls).Pairwise fun p q => ¬ IsPrefix p q ∧ ¬ IsPrefix q p := by
  induction ls generalizing c k with
  | nil => simp [canonAux]
  | cons l ls ih =>
    have h1 := pairwise_cons.1 hs
    have hkl : k ≤ l := h1.1 l (by simp)
    have hlm : l ≤ m := hm l (by simp)
    have e1 : 2 ^ (l - k) * 2 ^ (m - l) = 2 ^ (m - k) := by
      rw [← Nat.pow_add]; congr 1; omega
    have e2 : 2 ^ l * 2 ^ (m - l) = 2 ^ m := by
      rw [← Nat.pow_add]; congr 1; omega
    have hpos : 0 < 2 ^ (m - l) := Nat.two_pow_pos _
    simp only [map_cons, sum_cons] at hk
    have hk' : (c * 2 ^ (l - k) + 1) * 2 ^ (m - l) + (ls.map fun l => 2 ^ (m - l)).sum ≤ 2 ^ m := by
      rw [Nat.add_mul, Nat.mul_assoc, e1]; omega
    obtain ⟨i1, i2, i3⟩ := ih (c * 2 ^ (l - k) + 1) l h1.2 (fun a ha => hm a (by simp [ha])) hk'
    refine ⟨by simp [canonAux, i1], ?_, ?_⟩
    · intro p hp
      rcases mem_cons.1 hp with rfl | hp
      · refine ⟨hkl, ?_, ?_⟩
        · simp [Nat.mul_div_cancel _ (Nat.two_pow_pos _)]
        · have : (c * 2 ^ (l - k) + 1) * 2 ^ (m - l) ≤ 2 ^ l * 2 ^ (m - l) := by omega
          exact Nat.le_of_mul_le_mul_right this hpos
      · obtain ⟨j1, j2, j3⟩ := i2 p hp
        refine ⟨by omega, ?_, j3⟩
        have e3 : 2 ^ (p.2 - k) = 2 ^ (p.2 - l) * 2 ^ (l - k) := by
          rw [← Nat.pow_add]; congr 1; omega
        rw [e3, ← Nat.div_div_eq_div_mul, Nat.le_div_iff_mul_le (Nat.two_pow_pos _)]
        omega
    · refine pairwise_cons.2 ⟨fun q hq => ?_, i3⟩
      obtain ⟨j1, j2, _⟩ := i2 q hq
      refine ⟨fun h => ?_, fun h => ?_⟩
      · have := h.2; simp only at this; omega
      · -- `q.2 ≤ l` kéo theo hai độ dài bằng nhau
        have h1 := h.1; have h2 := h.2
        simp only at h1 h2
        have : q.2 = l := by omega
        rw [this] at h2 j2
        simp at h2 j2; omega

/-- **Mã chính tắc hợp lệ.** Dãy độ dài không giảm thỏa Kraft thì mã chính tắc có đúng
    các độ dài đó, mỗi từ mã viết vừa trong số bit của nó, và không từ mã nào là
    phần đầu của từ mã khác. -/
theorem canon_valid (m : Nat) (ls : List Nat) (hs : ls.Pairwise (· ≤ ·))
    (hm : ∀ l ∈ ls, l ≤ m) (hk : (ls.map fun l => 2 ^ (m - l)).sum ≤ 2 ^ m) :
    (canon ls).map Prod.snd = ls ∧
    (∀ p ∈ canon ls, p.1 < 2 ^ p.2) ∧
    (canon ls).Pairwise fun p q => ¬ IsPrefix p q ∧ ¬ IsPrefix q p := by
  obtain ⟨h1, h2, h3⟩ := canonAux_spec m ls 0 0
    (pairwise_cons.2 ⟨fun _ _ => Nat.zero_le _, hs⟩) hm (by simpa using hk)
  exact ⟨h1, fun p hp => (h2 p hp).2.2, h3⟩

/-- `ABRACADABRA`: độ dài 1, 3, 3, 3, 3 cho các mã 0, 100, 101, 110, 111. -/
example : canon [1, 3, 3, 3, 3] = [(0, 1), (4, 3), (5, 3), (6, 3), (7, 3)] := by decide

end ZipLab.Prefix
