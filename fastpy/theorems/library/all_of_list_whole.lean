theorem search (xs : List Bool) (b : Bool) :
    (do let mut r := b
        for x in xs do
          if (!x) then
            r := false
        return r : Option Bool) = some (b && xs.all id) := by
  induction xs generalizing b with
  | nil => simp
  | cons y ys ih =>
    simp only [List.forIn_cons]
    cases y
    · have := ih false
      simp at this
      simp [this]
    · have := ih b
      simp at this
      simp [this]

theorem proof : Statement := by
  intro xs r h
  have s := search xs true
  simp only [after] at h
  simp only [s, Bool.true_and, Option.some.injEq] at h
  simp [before, Py.all, h]
