/- A tuple in variables that nobody needs as an object: a variable for each item instead.

   In Python a variable has a reference to a tuple, and the tuple has references to its items.  Here each variable has references to the items itself, and says whether there is
   a tuple at all.  `same`: whatever such a function asks (is it None? what is item k?) gets the same answer, and after every step the same objects are alive because of
   these variables, so that each of them goes away at the same step. -/
namespace Apart

abbrev Var := Nat
abbrev Obj := Nat

/-- all that is done with such a variable (fastpy/core/apart.py, `fits` and `whole`) -/
inductive Op
  | make (x : Var) (items : List Obj)      -- x = (a, b, ...)
  | copy (x y : Var)                       -- x = y
  | none (x : Var)                         -- x = None
  | asks (x : Var)                         -- x is None
  | item (x : Var) (k : Nat)               -- x[k]

/-- what is seen of a step: the answer (`some (some 0)`: yes, `some none`: no), and which objects these variables keep alive after it -/
structure Seen where
  answer : Option (Option Obj)
  alive : Obj → Prop

def set {α : Type} (f : Nat → α) (x : Nat) (v : α) : Nat → α := fun y => if y = x then v else f y

/-- Python: variables with a place, and what tuple is at each place -/
structure State where
  var : Var → Option Nat
  heap : Nat → List Obj
  next : Nat

def State.alive (s : State) (o : Obj) : Prop := ∃ x p, s.var x = some p ∧ o ∈ s.heap p

def step (s : State) : Op → State × Option (Option Obj)
  | .make x items => (⟨set s.var x (some s.next), set s.heap s.next items, s.next + 1⟩, Option.none)
  | .copy x y => (⟨set s.var x (s.var y), s.heap, s.next⟩, Option.none)
  | .none x => (⟨set s.var x Option.none, s.heap, s.next⟩, Option.none)
  | .asks x => (s, if s.var x = Option.none then some (some 0) else some Option.none)
  | .item x k => (s, some ((s.var x).bind fun p => (s.heap p)[k]?))

def run (s : State) : List Op → List Seen
  | [] => []
  | o :: os => ⟨(step s o).2, (step s o).1.alive⟩ :: run (step s o).1 os

/-- here: each variable has the items -/
abbrev Split := Var → Option (List Obj)

def Split.alive (s : Split) (o : Obj) : Prop := ∃ x l, s x = some l ∧ o ∈ l

def stepS (s : Split) : Op → Split × Option (Option Obj)
  | .make x items => (set s x (some items), Option.none)
  | .copy x y => (set s x (s y), Option.none)
  | .none x => (set s x Option.none, Option.none)
  | .asks x => (s, if s x = Option.none then some (some 0) else some Option.none)
  | .item x k => (s, some ((s x).bind fun l => l[k]?))

def runS (s : Split) : List Op → List Seen
  | [] => []
  | o :: os => ⟨(stepS s o).2, Split.alive (stepS s o).1⟩ :: runS (stepS s o).1 os

/-- the split variables for a state of Python -/
def split (s : State) : Split := fun x => (s.var x).map s.heap

/-- a new tuple gets a place that nobody has -/
def State.fine (s : State) : Prop := ∀ x p, s.var x = some p → p < s.next

theorem alive_same (s : State) : Split.alive (split s) = s.alive := by
  funext o
  apply propext
  constructor
  · rintro ⟨x, l, h, m⟩
    simp only [split, Option.map_eq_some_iff] at h
    obtain ⟨p, hp, rfl⟩ := h
    exact ⟨x, p, hp, m⟩
  · rintro ⟨x, p, h, m⟩
    exact ⟨x, s.heap p, by simp [split, h], m⟩

theorem step_fine (s : State) (h : s.fine) (o : Op) : (step s o).1.fine := by
  cases o with
  | make x items =>
    intro y p hy
    simp only [step, set] at hy ⊢
    split at hy
    · cases hy; exact Nat.lt_succ_self _
    · exact Nat.lt_succ_of_lt (h y p hy)
  | copy x y =>
    intro z p hz
    simp only [step, set] at hz ⊢
    split at hz
    · exact h y p hz
    · exact h z p hz
  | none x =>
    intro z p hz
    simp only [step, set] at hz ⊢
    split at hz
    · cases hz
    · exact h z p hz
  | asks x => exact h
  | item x k => exact h

theorem step_same (s : State) (h : s.fine) (o : Op) : stepS (split s) o = (split (step s o).1, (step s o).2) := by
  cases o with
  | make x items =>
    simp only [stepS, step, Prod.mk.injEq, and_true]
    funext y
    by_cases e : y = x
    · simp [split, set, e]
    · simp only [split, set, e, ite_false]
      cases hv : s.var y with
      | none => rfl
      | some p => simp [set, Nat.ne_of_lt (h y p hv)]
  | copy x y =>
    simp only [stepS, step, Prod.mk.injEq, and_true]
    funext z
    by_cases e : z = x <;> simp [split, set, e]
  | none x =>
    simp only [stepS, step, Prod.mk.injEq, and_true]
    funext z
    by_cases e : z = x <;> simp [split, set, e]
  | asks x => simp [stepS, step, split]
  | item x k => simp [stepS, step, split, Option.bind_map, Function.comp_def]

/-- the same answers and the same lifetimes, whatever is done -/
theorem same (ops : List Op) (s : State) (h : s.fine) : runS (split s) ops = run s ops := by
  induction ops generalizing s with
  | nil => rfl
  | cons o os ih =>
    simp only [runS, run, step_same s h o, alive_same]
    rw [ih _ (step_fine s h o)]

def Statement : Prop := ∀ (ops : List Op) (s : State), s.fine → runS (split s) ops = run s ops

theorem proof : Statement := same

end Apart

abbrev Statement := Apart.Statement
theorem proof : Statement := Apart.proof

open Apart in
/-- The premise can be met, with an object that is there and one that is made -/
theorem possible : ∃ (ops : List Op) (s : State), s.fine ∧ Op.make 1 [7] ∈ ops ∧ s.var 0 = some 0 :=
  ⟨[.make 1 [7], .item 1 0], ⟨fun x => if x = 0 then some 0 else none, fun _ => [3], 1⟩,
    by intro x p h; simp only at h; split at h <;> simp_all, by simp, by simp⟩
