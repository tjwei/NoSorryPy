theorem proof : Statement := by
  intro x n r h
  simp only [after, before, Py.range, List.mem_map, List.mem_range] at h ⊢
  rw [← h]
  congr 1
  rw [← Bool.decide_and]
  congr 1
  apply propext
  constructor
  · rintro ⟨k, hk, rfl⟩
    simp only [Int.ofNat_eq_natCast]
    omega
  · intro hx
    exact ⟨x.toNat, by omega, by simp only [Int.ofNat_eq_natCast]; omega⟩
