/- A function whose result is a number or None gives the number itself, and the caller makes the object.

   In Python the function makes the object, cleans up (its variables go away, which may run code) and returns; the caller gets the object.  Here the function cleans up
   and returns whether there is a number, and which; if the caller needs an object it makes it then, and often it does not need one: it only asks whether the result
   is None and what the number is.
   `late`: as the clean-up cannot reach the new object, it does not matter which of the two comes first.  `look`: what the caller learns without an object. -/
namespace Bare

structure State where
  heap : Nat → Option Int                  -- the number in the object at each place
  said : List Int                          -- what can be seen from outside

/-- what a function does with its other things before it returns -/
inductive Op
  | put (p : Nat) (v : Option Int)         -- an object at p begins, changes or ends
  | read (p : Nat)                         -- print(the number at p)
  | tell (n : Int)                         -- print(n)

def upd (h : Nat → Option Int) (p : Nat) (v : Option Int) : Nat → Option Int := fun q => if q = p then v else h q

def step (s : State) : Op → State
  | .put p v => ⟨upd s.heap p v, s.said⟩
  | .read p => ⟨s.heap, (s.heap p).getD 0 :: s.said⟩
  | .tell n => ⟨s.heap, n :: s.said⟩

def run (s : State) (ops : List Op) : State := ops.foldl step s

/-- does it leave the place p alone? -/
def Op.spares (p : Nat) : Op → Prop
  | .put q _ => q ≠ p
  | .read q => q ≠ p
  | .tell _ => True

/-- the object for the result r, at the place p; there is none for None -/
def make (p : Nat) (r : Option Int) (s : State) : State :=
  match r with
  | none => s
  | some n => ⟨upd s.heap p (some n), s.said⟩

/-- what a variable with this result holds -/
def held (p : Nat) (r : Option Int) : Option Nat := r.map fun _ => p

theorem upd_swap (h : Nat → Option Int) (p q : Nat) (v w : Option Int) (d : q ≠ p) : upd (upd h p v) q w = upd (upd h q w) p v := by
  funext x
  unfold upd
  by_cases a : x = q
  · by_cases b : x = p
    · exact absurd (a.symm.trans b) d
    · simp [a, d]
  · simp [a]

theorem step_make (p : Nat) (r : Option Int) (s : State) (o : Op) (h : o.spares p) : step (make p r s) o = make p r (step s o) := by
  cases r with
  | none => rfl
  | some n =>
    cases o with
    | put q v => simp only [make, step]; rw [upd_swap _ _ _ _ _ h]
    | read q => simp only [make, step, upd]; rw [if_neg h]
    | tell n => rfl

theorem run_make (p : Nat) (r : Option Int) (ops : List Op) (h : ∀ o ∈ ops, o.spares p) : ∀ s, run (make p r s) ops = make p r (run s ops) := by
  induction ops with
  | nil => intro s; rfl
  | cons o t ih =>
    intro s
    have a := step_make p r s o (h o (List.mem_cons_self ..))
    have b := ih (fun x m => h x (List.mem_cons_of_mem _ m)) (step s o)
    simp only [run, List.foldl] at *
    rw [a, b]

/-- Whatever the caller does with the result (`rest`), it is the same if the object is made after the clean-up instead of before it. -/
theorem late {α : Type} (p : Nat) (r : Option Int) (cleanup : List Op) (h : ∀ o ∈ cleanup, o.spares p) (rest : Option Nat → State → α) (s : State) :
    rest (held p r) (run (make p r s) cleanup) = rest (held p r) (make p r (run s cleanup)) := by
  rw [run_make p r cleanup h s]

/-- A caller that only asks whether the result is None, and for the number, gets both from r: no object is needed. -/
theorem look (p : Nat) (r : Option Int) (s : State) :
    (held p r).isNone = r.isNone ∧ ((held p r).bind fun q => (make p r s).heap q) = r := by
  cases r with
  | none => exact ⟨rfl, rfl⟩
  | some n => refine ⟨rfl, ?_⟩; simp [held, make, upd]

def Statement : Prop :=
  (∀ (α : Type) (p : Nat) (r : Option Int) (cleanup : List Op), (∀ o ∈ cleanup, o.spares p) → ∀ (rest : Option Nat → State → α) (s : State),
    rest (held p r) (run (make p r s) cleanup) = rest (held p r) (make p r (run s cleanup))) ∧
  ∀ (p : Nat) (r : Option Int) (s : State), (held p r).isNone = r.isNone ∧ ((held p r).bind fun q => (make p r s).heap q) = r

theorem proof : Statement := ⟨fun _ p r c h rest s => late p r c h rest s, look⟩

end Bare

abbrev Statement := Bare.Statement
theorem proof : Statement := Bare.proof

open Bare in
/-- The premise can be met: what is cleaned up is another object -/
theorem possible : ∃ (p : Nat) (cleanup : List Op), Op.put 1 none ∈ cleanup ∧ ∀ o ∈ cleanup, o.spares p :=
  ⟨0, [.read 1, .put 1 none], by simp, by simp [Op.spares]⟩
