theorem range_succ (n : Nat) : Py.range (n + 1 : Nat) = Py.range (n : Nat) ++ [(n : Int)] := by
  simp [Py.range, List.range_succ]

theorem twice (n : Nat) : 2 * (Py.range n).sum = n * (n - 1 : Int) := by
  induction n with
  | zero => simp [Py.range]
  | succ n ih =>
    rw [range_succ, List.sum_append, Int.mul_add, ih]
    simp only [List.sum_cons, List.sum_nil, Int.natCast_succ]
    have a : ((n : Int) + 1) * (n + 1 - 1) = n * n + n := by rw [Int.add_sub_cancel, Int.add_mul, Int.one_mul]
    have b : (n : Int) * (n - 1) = n * n - n := by rw [Int.mul_sub, Int.mul_one]
    rw [a, b]; omega

theorem proof : Statement := by
  intro n r h
  simp only [before, Py.Num.sum]
  by_cases neg : n ≤ 0
  · have : n.toNat = 0 := by omega
    simp [after, neg] at h
    simp [Py.range, this, h]
  · obtain ⟨m, rfl⟩ : ∃ m : Nat, n = m := ⟨n.toNat, by omega⟩
    have t := twice m
    simp only [after, neg, Py.mod, Py.floordiv] at h
    have two : (2 : Int) ≠ 0 := by decide
    simp only [two, if_false, Int.fdiv_eq_ediv_of_nonneg _ (show (0 : Int) ≤ 2 by decide), Int.fmod_eq_emod_of_nonneg _ (show (0 : Int) ≤ 2 by decide)] at h
    by_cases even : (m : Int) % 2 = 0
    · simp [even] at h
      obtain ⟨k, hk⟩ : ∃ k : Int, (m : Int) = 2 * k := ⟨m / 2, by omega⟩
      have e : (m : Int) / 2 = k := by omega
      rw [e] at h
      have : (m : Int) * (m - 1) = 2 * (k * (m - 1)) := by rw [← Int.mul_assoc, ← hk]
      simp; omega
    · simp [even] at h
      obtain ⟨k, hk⟩ : ∃ k : Int, (m : Int) - 1 = 2 * k := ⟨(m - 1) / 2, by omega⟩
      have e : ((m : Int) - 1) / 2 = k := by omega
      rw [e] at h
      have : (m : Int) * (m - 1) = 2 * (k * m) := by rw [hk, Int.mul_comm, Int.mul_assoc]
      simp; omega
