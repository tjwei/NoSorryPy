theorem proof : Statement := by
  intro T xs r h
  cases xs with
  | nil => simpa [before, after, Py.len] using h
  | cons x xs =>
    simp [after] at h
    subst h
    have : ((List.length (x :: xs) : Int) = 0) = False := by simp; omega
    simp only [before, Py.len, id, this]; rfl
