/- Premises of a function: conditions on its numbers, on the lengths of its lists and on all items of a list.

What is asked about them has three answers.  They contradict each other: from all of them follows False.  They can hold together: here are values for which they do.
Or neither was found.  For the first, only one item of a list matters (`item`); for the second, a list that has the same item everywhere is enough (`same`). -/
namespace Premises

theorem item (xs : List Int) (p : Int → Prop) (h : ∀ x ∈ xs, p x) : (xs.length : Int) = 0 ∨ ∃ x, p x := by
  cases xs with
  | nil => exact Or.inl rfl
  | cons x _ => exact Or.inr ⟨x, h x (List.mem_cons_self ..)⟩

theorem same (n : Nat) (v : Int) (p : Int → Prop) (h : p v) : ∀ x ∈ List.replicate n v, p x := by
  intro x m
  rw [List.eq_of_mem_replicate m]
  exact h

theorem square (n : Int) : 0 ≤ n * n := by
  rcases Int.le_total 0 n with h | h
  · exact Int.mul_nonneg h h
  · exact Int.mul_nonneg_of_nonpos_of_nonpos h h

/-- Looking at one item decides whether there is a list of a given length whose items are all as wanted. -/
def Statement : Prop := ∀ (n : Nat) (p : Int → Prop), (∃ xs : List Int, xs.length = n ∧ ∀ x ∈ xs, p x) ↔ (n = 0 ∨ ∃ x, p x)

theorem proof : Statement := by
  intro n p
  constructor
  · rintro ⟨xs, rfl, h⟩
    rcases item xs p h with e | e
    · exact Or.inl (by omega)
    · exact Or.inr e
  · rintro (rfl | ⟨v, h⟩)
    · exact ⟨[], rfl, by simp⟩
    · exact ⟨List.replicate n v, List.length_replicate, same n v p h⟩

end Premises

abbrev Statement := Premises.Statement
theorem proof : Statement := Premises.proof

/-- There are such lists -/
theorem possible : ∃ xs : List Int, xs.length = 2 ∧ ∀ x ∈ xs, x > 5 := ⟨[6, 7], rfl, by simp⟩
