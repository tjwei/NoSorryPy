/- `S` are the numbers that were seen, the last one first. -/

theorem mem_toSet (x : Int) (S : List Int) : x ∈ Py.toSet S ↔ x ∈ S := by
  induction S with
  | nil => simp [Py.toSet]
  | cons y S ih =>
    simp only [Py.toSet]
    split
    · rename_i h; simp only [ih, List.mem_cons]
      exact ⟨.inr, fun g => g.elim (fun e => e ▸ h) id⟩
    · simp [ih]

theorem size_perm {S T : List Int} (p : S.Perm T) : (Py.toSet S).length = (Py.toSet T).length := by
  induction p with
  | nil => rfl
  | cons x p ih => simp only [Py.toSet, p.mem_iff]; split <;> simp [ih]
  | swap x y S =>
    simp only [Py.toSet, List.mem_cons]
    by_cases a : x ∈ S <;> by_cases b : y ∈ S <;> by_cases c : x = y <;> simp_all [Ne.symm] <;> simp_all [eq_comm]
  | trans _ _ a b => exact a.trans b

/-- what the bits mean -/
def Seen (first : Int) (s : Nat) (S : List Int) : Prop :=
  (∀ i, s.testBit i = decide (first + i ∈ S)) ∧ ∀ y ∈ S, first ≤ y

theorem one_bit (s d : Nat) : (s &&& 2 ^ d = 0) ↔ s.testBit d = false := by
  constructor
  · intro h
    have := congrArg (·.testBit d) h
    simpa [Nat.testBit_and, Nat.testBit_two_pow] using this
  · intro h
    apply Nat.eq_of_testBit_eq
    intro i
    simp only [Nat.testBit_and, Nat.testBit_two_pow, Nat.zero_testBit]
    by_cases e : d = i
    · subst e; simp [h]
    · simp [e]

/-- one turn of the loop; q: first, seen, n -/
def step (x : Int) (q : Int × Int × Int) : Option (ForInStep (Int × Int × Int)) := do
  let first := if q.2.2 = 0 then x - 31 else q.1
  let d := x - first
  if d < 0 ∨ d > 61 then none
  else
    let bit ← Py.shl 1 d
    if Py.band q.2.1 bit = 0 then pure (.yield (first, Py.bor q.2.1 bit, q.2.2 + 1)) else pure (.yield (first, q.2.1, q.2.2))

theorem run (xs : List Int) (first : Int) (s : Nat) (S : List Int) (r : Int × Int × Int)
    (inv : Seen first s S) (h : forIn xs (first, (s : Int), ((Py.toSet S).length : Int)) step = some r) :
    r.2.2 = (Py.toSet (xs.reverse ++ S)).length := by
  induction xs generalizing first s S with
  | nil => simp at h; simp [← h]
  | cons x xs ih =>
    -- with nothing seen, any `first` will do
    have start : ∃ first', first' = (if ((Py.toSet S).length : Int) = 0 then x - 31 else first) ∧ Seen first' s S := by
      refine ⟨_, rfl, ?_⟩
      split
      · rename_i z
        have : S = [] := by
          cases S with
          | nil => rfl
          | cons y S =>
            have := (mem_toSet y (y :: S)).mpr (by simp)
            have l := List.length_pos_of_mem this
            omega
        subst this
        exact ⟨by intro i; simpa using inv.1 i, by simp⟩
      · exact inv
    obtain ⟨f, hf, inv⟩ := start
    simp only [List.forIn_cons, step, ← hf] at h
    by_cases far : x - f < 0 ∨ x - f > 61
    · simp [far] at h
    · obtain ⟨d, hd⟩ : ∃ d : Nat, x - f = d := ⟨(x - f).toNat, by omega⟩
      have hx : x = f + d := by omega
      have pow : Py.shl 1 (x - f) = some (((2 ^ d : Nat)) : Int) := by
        simp [Py.shl, hd]
      have band : Py.band (s : Int) ((2 ^ d : Nat) : Int) = ((s &&& 2 ^ d : Nat) : Int) := rfl
      have bor : Py.bor (s : Int) ((2 ^ d : Nat) : Int) = ((s ||| 2 ^ d : Nat) : Int) := rfl
      have bit := inv.1 d
      rw [← hx] at bit
      simp only [far, ite_false, pow, Option.bind_eq_bind, Option.bind_some, band, bor] at h
      have rev : (x :: xs).reverse ++ S = xs.reverse ++ (x :: S) := by simp
      rw [rev]
      by_cases new : s.testBit d = false
      · have z := (one_bit s d).mpr new
        have out : x ∉ S := by simpa [new] using bit
        simp only [z] at h
        have size : ((Py.toSet S).length : Int) + 1 = (Py.toSet (x :: S)).length := by simp [Py.toSet, out]
        rw [size] at h
        simp at h
        refine ih f (s ||| 2 ^ d) (x :: S) ⟨?_, ?_⟩ (by simpa using h)
        · intro i
          simp only [Nat.testBit_or, Nat.testBit_two_pow, inv.1 i, List.mem_cons, hx]
          by_cases e : d = i
          · simp [e]
          · have : ¬ (f + (i : Int) = f + d) := by omega
            simp [e, this]
        · intro y hy
          rcases List.mem_cons.mp hy with e | hy
          · omega
          · exact inv.2 y hy
      · have z : ¬ (s &&& 2 ^ d = 0) := fun g => new ((one_bit s d).mp g)
        have old : x ∈ S := by simpa [new] using bit
        have z' : ¬ (((s &&& 2 ^ d : Nat) : Int) = 0) := by omega
        simp only [z', ite_false] at h
        have size : (Py.toSet S).length = (Py.toSet (x :: S)).length := by simp [Py.toSet, old]
        rw [size] at h
        refine ih f s (x :: S) ⟨?_, ?_⟩ (by simpa using h)
        · intro i
          rw [inv.1 i]
          by_cases e : f + (i : Int) = x
          · simp [e, old]
          · simp [e]
        · intro y hy
          rcases List.mem_cons.mp hy with e | hy
          · omega
          · exact inv.2 y hy

theorem proof : Statement := by
  intro xs r h
  have same : after xs = (do let q ← forIn xs (0, 0, 0) step; return q.2.2) := by
    simp only [after]
    congr 1
    congr 1
    funext x q
    obtain ⟨first, seen, n⟩ := q
    simp only [step]
    by_cases z : n = 0 <;> simp only [z, decide_true, decide_false, ite_true, ite_false, Bool.or_eq_true, decide_eq_true_eq, Bool.false_eq_true]
      <;> split <;> rfl
  rw [same] at h
  match e : forIn xs ((0 : Int), (0 : Int), (0 : Int)) step with
  | none => simp [e] at h
  | some q =>
    simp [e] at h
    have := run xs 0 0 [] q ⟨by simp, by simp⟩ (by simpa [Py.toSet] using e)
    simp only [List.append_nil, size_perm (List.reverse_perm xs)] at this
    simp [before, Py.len, ← this, h]
