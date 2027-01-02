theorem fold_greatest (xs : List Int) (a : Int) :
    let m := xs.foldl (fun a b => if b > a then b else a) a
    (m = a ∨ m ∈ xs) ∧ a ≤ m ∧ ∀ y ∈ xs, y ≤ m := by
  induction xs generalizing a with
  | nil => simp
  | cons x xs ih =>
    simp only [List.foldl_cons, List.mem_cons]
    have := ih (if x > a then x else a)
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
  | nil => simp [after, Py.greatest, Py.Num.greatest, Py.greatestInt] at h
  | cons x xs =>
    simp only [after, Py.greatest, Py.Num.greatest, Py.greatestInt] at h
    have f := fold_greatest xs x
    simp at h f
    rw [h] at f
    obtain ⟨f1, f2, f3⟩ := f
    obtain ⟨ys, e, p, s⟩ := sort (x :: xs)
    simp only [before, e, Py.item]
    have n := p.length_eq
    simp at n
    have a : ys[ys.length - 1]'(by omega) ∈ x :: xs := p.mem_iff.mp (List.getElem_mem _)
    have b : r ∈ ys := p.mem_iff.mpr (by simpa using f1)
    obtain ⟨i, hi, e'⟩ := List.getElem_of_mem b
    have c : r ≤ ys[ys.length - 1]'(by omega) := by
      by_cases l : i = ys.length - 1
      · simp only [l] at e'; omega
      · have := List.pairwise_iff_getElem.mp s i (ys.length - 1) hi (by omega) (by omega)
        omega
    have d : ys[ys.length - 1]'(by omega) ≤ r := by
      simp only [List.mem_cons] at a
      rcases a with a | a
      · omega
      · exact f3 _ a
    have k : ((ys.length : Int) + -1).toNat = ys.length - 1 := by omega
    have g : ys[ys.length - 1]? = some (ys[ys.length - 1]'(by omega)) := List.getElem?_eq_getElem _
    simp [show (0 : Int) ≤ (ys.length : Int) + -1 by omega, k, g]
    omega
