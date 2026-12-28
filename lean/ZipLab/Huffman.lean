/-
  Tính tối ưu của thuật toán Huffman (T1).
  Chỉ dùng thư viện lõi của Lean 4, không cần Mathlib.
  Tần suất là số tự nhiên; mỗi lá mang tần suất của một ký hiệu.
-/
namespace ZipLab.Huffman
open List

/-- Cây nhị phân đầy đủ, lá mang tần suất. -/
inductive Tree where
  | leaf (w : Nat)
  | node (l r : Tree)

namespace Tree
/-- Dãy tần suất ở các lá, đọc từ trái sang phải. -/
def leaves : Tree → List Nat
  | leaf w => [w]
  | node l r => l.leaves ++ r.leaves
/-- Dãy độ sâu các lá khi gốc nằm ở độ sâu `d`. -/
def depths : Tree → Nat → List Nat
  | leaf _, d => [d]
  | node l r, d => l.depths (d+1) ++ r.depths (d+1)
/-- Tổng tần suất. -/
def weight : Tree → Nat
  | leaf w => w
  | node l r => l.weight + r.weight
/-- Chi phí tính theo đỉnh trong: tổng trọng số các đỉnh trong. -/
def cost : Tree → Nat
  | leaf _ => 0
  | node l r => l.cost + r.cost + (l.weight + r.weight)
end Tree
open Tree

/-- `∑ tần suất × độ sâu` trên danh sách cặp. -/
def dot (P : List (Nat × Nat)) : Nat := (P.map fun p => p.1 * p.2).sum

@[simp] theorem dot_nil : dot [] = 0 := rfl
@[simp] theorem dot_cons (p P) : dot (p :: P) = p.1 * p.2 + dot P := by simp [dot]
@[simp] theorem dot_append (P Q) : dot (P ++ Q) = dot P + dot Q := by simp [dot]
theorem dot_perm {P Q : List (Nat × Nat)} (h : P ~ Q) : dot P = dot Q :=
  (h.map _).sum_nat

theorem length_depths (t : Tree) (d) : (t.depths d).length = t.leaves.length := by
  induction t generalizing d with
  | leaf w => rfl
  | node l r hl hr => simp [depths, leaves, hl, hr]

theorem sum_leaves (t : Tree) : t.leaves.sum = t.weight := by
  induction t with
  | leaf w => simp [leaves, weight]
  | node l r hl hr => simp [leaves, weight, hl, hr]

/-- Hai cách tính chi phí trùng nhau. -/
theorem dot_eq_cost (t : Tree) (d) :
    dot (t.leaves.zip (t.depths d)) = t.cost + t.weight * d := by
  induction t generalizing d with
  | leaf w => simp [leaves, depths, cost, weight]
  | node l r hl hr =>
    have := length_depths l (d+1)
    simp only [leaves, depths, cost, weight]
    rw [zip_append this.symm, dot_append, hl, hr]
    simp only [Nat.mul_add, Nat.add_mul, Nat.mul_one]; omega

/-- Thay toàn bộ tần suất ở lá, giữ nguyên hình dạng cây. -/
theorem relabel (t : Tree) (ws : List Nat) (h : ws.length = t.leaves.length) :
    ∃ t' : Tree, t'.leaves = ws ∧ ∀ d, t'.depths d = t.depths d := by
  induction t generalizing ws with
  | leaf w =>
    match ws, h with
    | [a], _ => exact ⟨leaf a, rfl, fun _ => rfl⟩
  | node l r hl hr =>
    simp only [leaves, length_append] at h
    obtain ⟨l', hl1, hl2⟩ := hl (ws.take l.leaves.length) (by simp; omega)
    obtain ⟨r', hr1, hr2⟩ := hr (ws.drop l.leaves.length) (by simp; omega)
    exact ⟨node l' r', by simp [leaves, hl1, hr1], fun d => by simp [depths, hl2, hr2]⟩

theorem le_depths (t : Tree) (d) : ∀ e ∈ t.depths d, d ≤ e := by
  induction t generalizing d with
  | leaf w => simp [depths]
  | node l r hl hr =>
    intro e he
    simp only [depths, mem_append] at he
    rcases he with h | h
    · have := hl _ e h; omega
    · have := hr _ e h; omega

/-- Cây không phải lá có hai lá anh em ở độ sâu lớn nhất `m+1`;
    gộp chúng lại được cây `s` có một lá ở độ sâu `m`. -/
theorem deepest_pair (l r : Tree) (d) :
    ∃ (s : Tree) (m : Nat) (A B : List Nat),
      (node l r).depths d = A ++ (m+1) :: (m+1) :: B ∧
      s.depths d = A ++ m :: B ∧
      ∀ e ∈ (node l r).depths d, e ≤ m+1 := by
  suffices H : ∀ (t : Tree) (d), (∃ w, t = leaf w) ∨
      ∃ (s : Tree) (m : Nat) (A B : List Nat),
        t.depths d = A ++ (m+1) :: (m+1) :: B ∧ s.depths d = A ++ m :: B ∧
        ∀ e ∈ t.depths d, e ≤ m+1 by
    rcases H (node l r) d with ⟨w, h⟩ | h
    · cases h
    · exact h
  intro t
  induction t with
  | leaf w => intro d; exact Or.inl ⟨w, rfl⟩
  | node l r hl hr =>
    intro d
    right
    rcases hl (d+1) with ⟨a, rfl⟩ | ⟨s1, m1, A1, B1, h1, h1', h1m⟩
    · rcases hr (d+1) with ⟨b, rfl⟩ | ⟨s2, m2, A2, B2, h2, h2', h2m⟩
      · exact ⟨leaf 0, d, [], [], by simp [depths], by simp [depths], by simp [depths]⟩
      · refine ⟨node (leaf a) s2, m2, (d+1) :: A2, B2, by simp [depths, h2],
          by simp [depths, h2'], ?_⟩
        have := le_depths r (d+1) (m2+1) (by simp [h2])
        intro e he
        simp only [depths, mem_append, mem_singleton] at he
        rcases he with h | h
        · omega
        · exact h2m e h
    · rcases hr (d+1) with ⟨b, rfl⟩ | ⟨s2, m2, A2, B2, h2, h2', h2m⟩
      · refine ⟨node s1 (leaf b), m1, A1, B1 ++ [d+1], by simp [depths, h1],
          by simp [depths, h1'], ?_⟩
        have := le_depths l (d+1) (m1+1) (by simp [h1])
        intro e he
        simp only [depths, mem_append, mem_singleton] at he
        rcases he with h | h
        · exact h1m e h
        · omega
      · by_cases hm : m2 ≤ m1
        · refine ⟨node s1 r, m1, A1, B1 ++ r.depths (d+1), by simp [depths, h1],
            by simp [depths, h1'], ?_⟩
          intro e he
          simp only [depths, mem_append] at he
          rcases he with h | h
          · exact h1m e h
          · have := h2m e h; omega
        · refine ⟨node l s2, m2, l.depths (d+1) ++ A2, B2, by simp [depths, h2],
            by simp [depths, h2'], ?_⟩
          intro e he
          simp only [depths, mem_append] at he
          rcases he with h | h
          · have := h1m e h; omega
          · exact h2m e h

/-- Bất đẳng thức đổi chỗ: `(b - x)(d - e) ≥ 0`. -/
theorem swap_le {x b e d : Nat} (h1 : x ≤ b) (h2 : e ≤ d) :
    x * d + b * e ≤ b * d + x * e := by
  obtain ⟨k, rfl⟩ := Nat.exists_eq_add_of_le h1
  obtain ⟨j, rfl⟩ := Nat.exists_eq_add_of_le h2
  simp only [Nat.mul_add, Nat.add_mul]; omega

/-- Lập luận trao đổi: đưa tần suất nhỏ nhất `x` về chỗ sâu nhất `d`. -/
theorem exchange (b d x : Nat) (Q : List (Nat × Nat))
    (hx : x ∈ b :: Q.map Prod.fst) (hmin : x ≤ b)
    (hd : ∀ e ∈ Q.map Prod.snd, e ≤ d) :
    ∃ Q' : List (Nat × Nat), Q'.map Prod.snd = Q.map Prod.snd ∧
      (x :: Q'.map Prod.fst) ~ (b :: Q.map Prod.fst) ∧
      x * d + dot Q' ≤ b * d + dot Q := by
  rcases mem_cons.1 hx with rfl | hx
  · exact ⟨Q, rfl, Perm.refl _, Nat.le_refl _⟩
  · obtain ⟨⟨x', e⟩, hp, rfl⟩ := mem_map.1 hx
    obtain ⟨Q1, Q2, rfl⟩ := append_of_mem hp
    refine ⟨Q1 ++ (b, e) :: Q2, by simp, ?_, ?_⟩
    · simp only [map_append, map_cons]
      exact (perm_middle.cons _).trans ((Perm.swap _ _ _).trans (perm_middle.symm.cons _))
    · have := swap_le hmin (hd e (by simp))
      simp only [dot_append, dot_cons]; simp only at this; omega

theorem zip_fst_snd (Q : List (Nat × Nat)) : (Q.map Prod.fst).zip (Q.map Prod.snd) = Q := by
  induction Q with
  | nil => rfl
  | cons p Q ih => simp [ih]

/-- Bước tham lam: từ một cây bất kỳ có `x ≤ y` nhỏ nhất, dựng được cây trên bảng chữ
    đã gộp `x, y` với chi phí giảm ít nhất `x + y`. -/
theorem greedy_step (t : Tree) (x y : Nat) (rest : List Nat)
    (hp : t.leaves ~ x :: y :: rest) (hxy : x ≤ y) (hy : ∀ a ∈ rest, y ≤ a) :
    ∃ s : Tree, s.leaves ~ (x + y) :: rest ∧ s.cost + (x + y) ≤ t.cost := by
  cases t with
  | leaf w => have := hp.length_eq; simp [leaves] at this
  | node l r =>
    obtain ⟨s, m, A, B, hD, hS, hM⟩ := deepest_pair l r 0
    generalize ht : node l r = t at *
    have hlen := length_depths t 0
    have hc := dot_eq_cost t 0
    rw [hD] at hlen hM hc
    -- tách dãy tần suất theo vị trí của cặp lá sâu nhất
    obtain ⟨WA, W1, hW, hWA⟩ : ∃ WA W1, t.leaves = WA ++ W1 ∧ WA.length = A.length :=
      ⟨t.leaves.take A.length, t.leaves.drop A.length, (take_append_drop _ _).symm, by
        simp at hlen ⊢; omega⟩
    rw [hW] at hlen hp hc
    match W1, hlen with
    | [], h => simp at h; omega
    | [_], h => simp at h; omega
    | b :: c :: WB, hlen =>
      have hWB : WB.length = B.length := by simp at hlen; omega
      rw [zip_append hWA] at hc
      simp only [zip_cons_cons, dot_append, dot_cons] at hc
      let Q := WA.zip A ++ WB.zip B
      have hQ1 : Q.map Prod.fst = WA ++ WB := by
        simp [Q, map_fst_zip, hWA, hWB]
      have hQ2 : Q.map Prod.snd = A ++ B := by
        simp [Q, map_snd_zip, hWA, hWB]
      have hQd : dot Q = dot (WA.zip A) + dot (WB.zip B) := by simp [Q]
      have hmax : ∀ e ∈ A ++ B, e ≤ m+1 := fun e he => hM e (by
        simp only [mem_append, mem_cons] at he ⊢
        rcases he with h | h
        · exact Or.inl h
        · exact Or.inr (Or.inr (Or.inr h)))
      have hbc : (b :: c :: (WA ++ WB)) ~ x :: y :: rest :=
        (((perm_middle (l₁ := WA) (a := c) (l₂ := WB)).cons b).symm.trans
          (perm_middle (l₁ := WA) (a := b) (l₂ := c :: WB)).symm).trans hp
      have hallx : ∀ a ∈ b :: c :: (WA ++ WB), x ≤ a := fun a ha => by
        rcases mem_cons.1 (hbc.mem_iff.1 ha) with rfl | h
        · exact Nat.le_refl _
        · rcases mem_cons.1 h with rfl | h
          · exact hxy
          · exact Nat.le_trans hxy (hy a h)
      -- đổi chỗ lần 1: x về vị trí của b
      obtain ⟨Q1, h1s, h1p, h1c⟩ := exchange b (m+1) x ((c, m+1) :: Q)
        (by simpa [hQ1] using hbc.mem_iff.2 (mem_cons_self)) (hallx b (by simp))
        (by intro e he; rw [map_cons, hQ2] at he
            rcases mem_cons.1 he with rfl | h
            · exact Nat.le_refl _
            · exact hmax e h)
      match Q1, h1s with
      | (c', d') :: Q1, h1s =>
        simp only [map_cons, cons.injEq] at h1s
        obtain ⟨hd', h1s⟩ := h1s
        subst hd'
        simp only [map_cons, hQ1] at h1p
        have h2 : (c' :: Q1.map Prod.fst) ~ y :: rest :=
          (h1p.trans hbc).cons_inv
        -- đổi chỗ lần 2: y về vị trí của c
        obtain ⟨Q2, h2s, h2p, h2c⟩ := exchange c' (m+1) y Q1
          (h2.mem_iff.2 mem_cons_self)
          (by rcases mem_cons.1 (h2.mem_iff.1 mem_cons_self) with h | h
              · exact Nat.le_of_eq h.symm
              · exact hy _ h)
          (by rw [h1s, hQ2]; exact hmax)
        have h3 : Q2.map Prod.fst ~ rest := (h2p.trans h2).cons_inv
        have h4 : Q2.map Prod.snd = A ++ B := by rw [h2s, h1s, hQ2]
        -- gán lại tần suất cho cây đã gộp
        obtain ⟨QA, QB, rfl, hA, hB⟩ := map_eq_append_iff.1 h4
        subst hA hB
        obtain ⟨s', hs1, hs2⟩ := relabel s
          (QA.map Prod.fst ++ (x+y) :: QB.map Prod.fst)
          (by rw [← length_depths s 0, hS]; simp)
        refine ⟨s', ?_, ?_⟩
        · rw [hs1]
          exact perm_middle.trans (((by simpa using h3 : _ ~ rest)).cons _)
        · have hs := dot_eq_cost s' 0
          rw [hs1, hs2, hS, zip_append (by simp), zip_cons_cons, dot_append, dot_cons,
            zip_fst_snd, zip_fst_snd] at hs
          simp only [dot_cons, dot_append, Nat.mul_zero, Nat.add_zero,
            Nat.mul_add, Nat.add_mul, Nat.mul_one] at *
          omega

/-! ### Thuật toán -/

/-- Chèn cây vào danh sách đã sắp theo trọng số (hàng đợi ưu tiên). -/
def insertT (t : Tree) : List Tree → List Tree
  | [] => [t]
  | u :: us => if t.weight ≤ u.weight then t :: u :: us else u :: insertT t us

theorem insertT_perm (t us) : insertT t us ~ t :: us := by
  induction us with
  | nil => exact Perm.refl _
  | cons u us ih =>
    unfold insertT; split
    · exact Perm.refl _
    · exact (ih.cons u).trans (Perm.swap _ _ _)

@[simp] theorem length_insertT (t us) : (insertT t us).length = us.length + 1 := by
  simpa using (insertT_perm t us).length_eq

/-- Vòng lặp chính: ghép hai cây nhẹ nhất cho đến khi còn một cây. -/
def merge : List Tree → Tree
  | [] => leaf 0
  | [t] => t
  | t :: u :: ts => merge (insertT (node t u) ts)
termination_by ts => ts.length

def sortT (ws : List Nat) : List Tree := ws.foldr (fun w ts => insertT (leaf w) ts) []

/-- Thuật toán Huffman. -/
def huffman (ws : List Nat) : Tree := merge (sortT ws)

abbrev Sorted (ts : List Tree) : Prop := ts.Pairwise fun a b => a.weight ≤ b.weight

theorem insertT_sorted (t us) (h : Sorted us) : Sorted (insertT t us) := by
  induction us with
  | nil => simp [insertT, Sorted]
  | cons u us ih =>
    have h' := pairwise_cons.1 h
    unfold insertT; split
    · rename_i hle
      refine pairwise_cons.2 ⟨fun a ha => ?_, h⟩
      rcases mem_cons.1 ha with rfl | ha
      · exact hle
      · exact Nat.le_trans hle (h'.1 a ha)
    · rename_i hle
      refine pairwise_cons.2 ⟨fun a ha => ?_, ih h'.2⟩
      rcases mem_cons.1 ((insertT_perm t us).mem_iff.1 ha) with rfl | ha
      · omega
      · exact h'.1 a ha

theorem sortT_sorted (ws) : Sorted (sortT ws) := by
  induction ws with
  | nil => simp [sortT, Sorted]
  | cons w ws ih => exact insertT_sorted _ _ ih

theorem sortT_weights (ws) : (sortT ws).map weight ~ ws := by
  induction ws with
  | nil => exact Perm.refl _
  | cons w ws ih => exact ((insertT_perm (leaf w) (sortT ws)).map weight).trans (ih.cons w)

theorem sortT_leaves (ws) : (sortT ws).flatMap leaves ~ ws := by
  induction ws with
  | nil => exact Perm.refl _
  | cons w ws ih =>
    exact ((insertT_perm (leaf w) (sortT ws)).flatMap_right leaves).trans (by
      simpa [leaves] using ih.cons w)

theorem sortT_cost (ws) : ((sortT ws).map cost).sum = 0 := by
  induction ws with
  | nil => rfl
  | cons w ws ih =>
    have := ((insertT_perm (leaf w) (sortT ws)).map cost).sum_nat
    simp only [map_cons, sum_cons, cost, ih] at this; exact this

theorem merge_leaves (ts : List Tree) (h : ts ≠ []) :
    (merge ts).leaves ~ ts.flatMap leaves := by
  induction ts using merge.induct with
  | case1 => exact absurd rfl h
  | case2 t => simp [merge]
  | case3 t u ts ih =>
    rw [merge]
    refine (ih (by intro h; have := congrArg length h; simp at this)).trans ?_
    refine ((insertT_perm (node t u) ts).flatMap_right leaves).trans ?_
    simp [leaves]

/-- Chi phí của `merge ts` không vượt quá chi phí sẵn có cộng với chi phí của
    một cây `t` bất kỳ dựng trên các trọng số của `ts`. -/
theorem merge_optimal (ts : List Tree) (h : ts ≠ []) (hs : Sorted ts)
    (t : Tree) (ht : t.leaves ~ ts.map weight) :
    (merge ts).cost ≤ (ts.map cost).sum + t.cost := by
  induction ts using merge.induct generalizing t with
  | case1 => exact absurd rfl h
  | case2 u => simp [merge]
  | case3 a b ts ih =>
    have h1 := pairwise_cons.1 hs
    have h2 := pairwise_cons.1 h1.2
    obtain ⟨s, hs1, hs2⟩ := greedy_step t a.weight b.weight (ts.map weight) (by simpa using ht)
      (h1.1 b (by simp)) (by
        intro w hw; obtain ⟨c, hc, rfl⟩ := mem_map.1 hw; exact h2.1 c hc)
    have := ih (by intro h; have := congrArg length h; simp at this)
      (insertT_sorted _ _ h2.2) s
      (hs1.trans ((insertT_perm (node a b) ts).map weight).symm)
    rw [((insertT_perm (node a b) ts).map cost).sum_nat] at this
    rw [merge]
    simp only [map_cons, sum_cons, cost] at this ⊢
    omega

/-- **Định lý (Huffman).** Cây do thuật toán dựng có đúng các tần suất đã cho, và chi phí
    `∑ tần suất × độ sâu` không lớn hơn chi phí của bất kỳ cây nào có cùng các tần suất. -/
theorem huffman_optimal (ws : List Nat) (h : ws ≠ []) :
    (huffman ws).leaves ~ ws ∧
    ∀ t : Tree, t.leaves ~ ws →
      dot ((huffman ws).leaves.zip ((huffman ws).depths 0)) ≤ dot (t.leaves.zip (t.depths 0)) := by
  have hne : sortT ws ≠ [] := by
    intro h0
    have := (sortT_weights ws).length_eq
    rw [h0] at this
    exact h (length_eq_zero_iff.1 this.symm)
  refine ⟨(merge_leaves _ hne).trans (sortT_leaves ws), fun t ht => ?_⟩
  have := merge_optimal _ hne (sortT_sorted ws) t (ht.trans (sortT_weights ws).symm)
  rw [sortT_cost, Nat.zero_add] at this
  simpa [dot_eq_cost, huffman] using this

/-- Kiểm tra trên `ABRACADABRA`: tần suất 5, 2, 2, 1, 1 cho 23 bit. -/
example : (huffman [5, 2, 1, 1, 2]).cost = 23 := by decide +kernel

end ZipLab.Huffman
