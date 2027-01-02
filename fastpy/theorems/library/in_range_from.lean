theorem proof : Statement := by
  intro x a b r h
  simp only [after, before, Py.rangeFrom, List.mem_map, List.mem_range] at h ⊢
  rw [← h]
  congr 1
  rw [← Bool.decide_and]
  congr 1
  apply propext
  constructor
  · rintro ⟨k, hk, rfl⟩
    omega
  · intro hx
    exact ⟨(x - a).toNat, by omega, by omega⟩
