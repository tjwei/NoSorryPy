theorem proof : Statement := by
  intro T xs r h
  cases xs with
  | nil => simpa [before, after, Py.len] using h
  | cons x xs =>
    simp [after] at h
    simp [before, Py.len, ← h]
