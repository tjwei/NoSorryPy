theorem fold_least (xs : List Int) (a : Int) :
    let m := xs.foldl (fun a b => if b < a then b else a) a
    (m = a ∨ m ∈ xs) ∧ m ≤ a ∧ ∀ y ∈ xs, m ≤ y := by
  induction xs generalizing a with
  | nil => simp
  | cons x xs ih =>
    simp only [List.foldl_cons, List.mem_cons]
    have := ih (if x < a then x else a)
    simp only at this
    generalize List.foldl _ _ xs = m at this ⊢
    obtain ⟨h1, h2, h3⟩ := this
    split at h1 <;> split at h2 <;> first | omega | skip
    · exact ⟨h1.elim (fun h => .inr (.inl h)) (fun h => .inr (.inr h)), by omega, fun y hy => hy.elim (by omega) (h3 y)⟩
    · exact ⟨h1.elim .inl (fun h => .inr (.inr h)), by omega, fun y hy => hy.elim (by omega) (h3 y)⟩

theorem sort (xs : List Int) : ∃ ys, Py.sorted xs = ys ∧ ys.Perm xs ∧ ys.Pairwise (· ≤ ·) := by
  refine ⟨_, rfl, List.mergeSort_perm _ _, ?_⟩
  have := List.pairwise_mergeSort (le := fun (a b : Int) => decide (a ≤ b)) (by simp; omega) (by simp; omega) xs
  simpa [Py.sorted] using this

theorem proof : Statement := by
  intro xs r h
  cases xs with
  | nil => simp [after, Py.least, Py.Num.least, Py.leastInt] at h
  | cons x xs =>
    simp only [after, Py.least, Py.Num.least, Py.leastInt] at h
    have f := fold_least xs x
    simp at h f
    rw [h] at f
    obtain ⟨f1, f2, f3⟩ := f
    obtain ⟨ys, e, p, s⟩ := sort (x :: xs)
    simp only [before, e, Py.item]
    cases ys with
    | nil => simpa using p.length_eq
    | cons y ys =>
      have a : y ∈ x :: xs := p.mem_iff.mp (by simp)
      have b : r ∈ y :: ys := p.mem_iff.mpr (by simpa using f1)
      simp at a b s
      have c : y ≤ r := b.elim (by omega) (s.1 r)
      have d : r ≤ y := a.elim (by omega) (f3 y)
      simp; omega
