theorem search {T : Type} [DecidableEq T] (x : T) (xs : List T) (b : Bool) :
    (do let mut found := b
        for y in xs do
          if decide (y = x) then
            found := true
        return found : Option Bool) = some (b || decide (x ∈ xs)) := by
  induction xs generalizing b with
  | nil => simp
  | cons y ys ih =>
    simp only [List.forIn_cons]
    by_cases e : y = x
    · have := ih true
      simp at this
      simp [e, this]
    · have := ih b
      simp at this
      simp [e, this, Ne.symm e]

theorem proof : Statement := by
  intro T _ x xs r h
  have s := search x xs false
  simp only [after] at h
  simp only [s, Bool.false_or, Option.some.injEq] at h
  simp [before, h]
