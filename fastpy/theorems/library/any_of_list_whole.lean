theorem search (xs : List Bool) (b : Bool) :
    (do let mut r := b
        for x in xs do
          if x then
            r := true
        return r : Option Bool) = some (b || xs.any id) := by
  induction xs generalizing b with
  | nil => simp
  | cons y ys ih =>
    simp only [List.forIn_cons]
    cases y
    · have := ih b
      simp at this
      simp [this]
    · have := ih true
      simp at this
      simp [this]

theorem proof : Statement := by
  intro xs r h
  have s := search xs false
  simp only [after] at h
  simp only [s, Bool.false_or, Option.some.injEq] at h
  simp [before, Py.any, h]
