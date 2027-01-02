theorem proof : Statement := by
  intro T xs r h
  cases xs with
  | nil => simp [after] at h
  | cons x xs =>
    simp [after] at h
    simp [before, Py.item, h]
