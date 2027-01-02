/- A program in which blocks have copies does the same as before, whichever copy a jump goes to.

   `p` tells of which block each block of the new program is a copy.  A copy does the same with the state, and its jumps lead to copies of the blocks where the jumps of the
   other one lead.  fastpy/core/twin.py gives a loop a twin in this way, and lets what is unexpected go on in there: what is left of the first loop has no unknown calls. -/
namespace Twin

/-- A block changes the state, tells something to the world, and jumps to a block or ends the program. -/
abbrev Code (L S O : Type) := L → S → S × List O × Option L

def run {L S O : Type} (c : Code L S O) : Nat → L → S → S × List O × Option L
  | 0, l, s => (s, [], some l)
  | n + 1, l, s => match c l s with
    | (t, o, none) => (t, o, none)
    | (t, o, some m) => let r := run c n m t; (r.1, o ++ r.2.1, r.2.2)

def Copies {L M S O : Type} (p : M → L) (c : Code L S O) (d : Code M S O) : Prop :=
  ∀ m s, c (p m) s = ((d m s).1, (d m s).2.1, (d m s).2.2.map p)

def Statement : Prop :=
  ∀ (L M S O : Type) (p : M → L) (c : Code L S O) (d : Code M S O), Copies p c d →
    ∀ n m s, run c n (p m) s = ((run d n m s).1, (run d n m s).2.1, (run d n m s).2.2.map p)

theorem same : Statement := by
  intro L M S O p c d h n
  induction n with
  | zero => intro m s; rfl
  | succ n ih =>
    intro m s
    have e := h m s
    unfold run
    rw [e]
    match d m s with
    | (t, o, none) => rfl
    | (t, o, some k) => simp [ih k t]

end Twin

abbrev Statement := Twin.Statement
theorem proof : Statement := Twin.same

open Twin in
/-- The premise can be met: one block, and two copies of it that jump to each other -/
theorem possible : ∃ (p : Bool → Unit) (c : Code Unit Nat Nat) (d : Code Bool Nat Nat), Copies p c d ∧ (run d 2 true 0).2.1 = [0, 1] :=
  ⟨fun _ => (), fun _ s => (s + 1, [s], some ()), fun m s => (s + 1, [s], some (!m)), fun _ _ => rfl, rfl⟩
