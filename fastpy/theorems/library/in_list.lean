theorem search {T : Type} [DecidableEq T] (x : T) (xs : List T) (r : Bool)
    (h : (do let mut found := false
             for y in xs do
               if decide (y = x) then
                 found := true
                 break
             return found : Option Bool) = some r) : r = decide (x ∈ xs) := by
  induction xs with
  | nil => simp at h; simp [h]
  | cons y ys ih =>
    by_cases e : y = x
    · simp [e] at h; simp [e, ← h]
    · simp only [List.forIn_cons, e] at h
      simp at h ih
      have := ih h
      simp [this, Ne.symm e]

theorem proof : Statement := by
  intro T _ x xs r h
  have := search x xs r h
  simp [before, this]
