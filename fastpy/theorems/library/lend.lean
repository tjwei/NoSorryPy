/- A function may move the objects that it was lent, and tell the caller when it is back.

   The caller has objects on its stack and passes them to a function.  Where the function gives one away (that is rare), it moves to the heap, with all that the
   function reaches.  The variables and fields of the caller still lead to the old place; they are set right only when the call returns.  `late`: as nobody looks at
   them in the meantime, that is the same as setting them right at once -- and for that, see `Run.move` in stack.lean. -/
namespace Lend

structure Obj where
  num : Int
  ref : Option Nat

structure State where
  var : Nat → Option Nat
  heap : Nat → Obj

inductive Op
  | new (x : Nat) (n : Int) (y : Nat)      -- x = Obj(n, y)
  | copy (x y : Nat)                       -- x = y
  | drop (x : Nat)                         -- x = None
  | get (x y : Nat)                        -- x = y.ref
  | put (x y : Nat)                        -- x.ref = y
  | write (x : Nat) (n : Int)              -- x.num = n
  | same (x y : Nat)                       -- print(x is y)
  | read (x : Nat)                         -- print(x.num)

inductive Seen
  | bool (b : Bool)
  | num (n : Option Int)

def upd {β : Type} (f : Nat → β) (a : Nat) (b : β) : Nat → β := fun k => if k = a then b else f k

/-- one step, where a new object goes to the place p -/
def step (p : Nat) (s : State) : Op → State × List Seen
  | .new x n y => (⟨upd s.var x (some p), upd s.heap p ⟨n, s.var y⟩⟩, [])
  | .copy x y => (⟨upd s.var x (s.var y), s.heap⟩, [])
  | .drop x => (⟨upd s.var x none, s.heap⟩, [])
  | .get x y => (⟨upd s.var x ((s.var y).bind fun a => (s.heap a).ref), s.heap⟩, [])
  | .put x y => (match s.var x with
      | some a => ⟨s.var, upd s.heap a ⟨(s.heap a).num, s.var y⟩⟩
      | none => s, [])
  | .write x n => (match s.var x with
      | some a => ⟨s.var, upd s.heap a ⟨n, (s.heap a).ref⟩⟩
      | none => s, [])
  | .same x y => (s, [.bool (decide (s.var x = s.var y))])
  | .read x => (s, [.num ((s.var x).map fun a => (s.heap a).num)])

/-- the variables that an instruction names -/
def Op.names : Op → List Nat
  | .new x _ y => [x, y]
  | .copy x y => [x, y]
  | .drop x => [x]
  | .get x y => [x, y]
  | .put x y => [x, y]
  | .write x _ => [x]
  | .same x y => [x, y]
  | .read x => [x]

/-- The function runs: instructions, and where each puts a new object. -/
def run (s : State) : List (Nat × Op) → State × List Seen
  | [] => (s, [])
  | (p, o) :: l => let r := step p s o; let q := run r.1 l; (q.1, r.2 ++ q.2)

/-- What is set right: the variables V of the caller and its objects at the places H. -/
def tell (V H : Nat → Bool) (v : Nat → Option Nat) (h : Nat → Obj) (s : State) : State :=
  ⟨fun x => if V x then v x else s.var x, fun a => if H a then h a else s.heap a⟩

/-- The places H cannot be reached from the variables of the function. -/
structure Apart (V H : Nat → Bool) (s : State) : Prop where
  var : ∀ x a, V x = false → s.var x = some a → H a = false
  ref : ∀ a b, H a = false → (s.heap a).ref = some b → H b = false

theorem upd_if {β : Type} (V : Nat → Bool) (v f : Nat → β) (x : Nat) (b : β) (hx : V x = false) :
    (fun k => if V k then v k else upd f x b k) = upd (fun k => if V k then v k else f k) x b := by
  funext k
  unfold upd
  by_cases e : k = x
  · simp [e, hx]
  · simp [e]

theorem Apart.keep {V H s} (h : Apart V H s) {x : Nat} {o : Option Nat} (k : ∀ a, o = some a → H a = false) :
    Apart V H ⟨upd s.var x o, s.heap⟩ where
  var y a hy e := by
    by_cases c : y = x
    · simp only [upd, c, ite_true] at e; exact k a e
    · simp only [upd, c, ite_false] at e; exact h.var y a hy e
  ref := h.ref

theorem Apart.set {V H s} (h : Apart V H s) {p : Nat} {o : Obj} (k : ∀ a, o.ref = some a → H a = false) :
    Apart V H ⟨s.var, upd s.heap p o⟩ where
  var := h.var
  ref a b ha e := by
    by_cases c : a = p
    · simp only [upd, c, ite_true] at e; exact k b e
    · simp only [upd, c, ite_false] at e; exact h.ref a b ha e

theorem step_late {V H s} (v h) (a : Apart V H s) (p : Nat) (hp : H p = false) (o : Op) (n : ∀ x ∈ o.names, V x = false) :
    step p (tell V H v h s) o = (tell V H v h (step p s o).1, (step p s o).2) ∧ Apart V H (step p s o).1 := by
  cases o with
  | new x m y =>
    have hx := n x (by simp [Op.names])
    have hy := n y (by simp [Op.names])
    refine ⟨?_, ?_⟩
    · simp only [step, tell, upd_if V _ _ _ _ hx, upd_if H _ _ _ _ hp, hy]; rfl
    · have b := a.set (p := p) (o := ⟨m, s.var y⟩) fun q e => a.var y q hy e
      exact b.keep (x := x) (o := some p) fun q e => by cases e; exact hp
  | copy x y =>
    have hx := n x (by simp [Op.names])
    have hy := n y (by simp [Op.names])
    exact ⟨by simp only [step, tell, upd_if V _ _ _ _ hx, hy]; rfl, a.keep fun q e => a.var y q hy e⟩
  | drop x =>
    have hx := n x (by simp [Op.names])
    exact ⟨by simp only [step, tell, upd_if V _ _ _ _ hx], a.keep fun q e => by cases e⟩
  | get x y =>
    have hx := n x (by simp [Op.names])
    have hy := n y (by simp [Op.names])
    refine ⟨?_, a.keep fun q e => ?_⟩
    · simp only [step, tell, upd_if V _ _ _ _ hx, hy]
      cases e : s.var y with
      | none => simp
      | some b => simp [a.var y b hy e]
    · cases c : s.var y with
      | none => simp [c] at e
      | some b => simp [c] at e; exact a.ref b q (a.var y b hy c) e
  | put x y =>
    have hx := n x (by simp [Op.names])
    have hy := n y (by simp [Op.names])
    cases e : s.var x with
    | none => exact ⟨by simp [step, tell, hx, e], by simpa [step, e] using a⟩
    | some b =>
      have hb := a.var x b hx e
      refine ⟨?_, ?_⟩
      · simp [step, tell, hx, hy, e, hb, upd_if H _ _ _ _ hb]
      · simpa [step, e] using a.set (p := b) (o := ⟨(s.heap b).num, s.var y⟩) fun q c => a.var y q hy c
  | write x m =>
    have hx := n x (by simp [Op.names])
    cases e : s.var x with
    | none => exact ⟨by simp [step, tell, hx, e], by simpa [step, e] using a⟩
    | some b =>
      have hb := a.var x b hx e
      refine ⟨?_, ?_⟩
      · simp [step, tell, hx, e, hb, upd_if H _ _ _ _ hb]
      · simpa [step, e] using a.set (p := b) (o := ⟨m, (s.heap b).ref⟩) fun q c => a.ref b q hb c
  | same x y =>
    have hx := n x (by simp [Op.names])
    have hy := n y (by simp [Op.names])
    exact ⟨by simp [step, tell, hx, hy], a⟩
  | read x =>
    have hx := n x (by simp [Op.names])
    refine ⟨?_, a⟩
    cases e : s.var x with
    | none => simp [step, tell, hx, e]
    | some b => simp [step, tell, hx, e, a.var x b hx e]

/-- To tell the caller when the call is over is the same as to tell it at once, and the function shows the same. -/
theorem late (V H : Nat → Bool) (v : Nat → Option Nat) (h : Nat → Obj) (l : List (Nat × Op)) :
    ∀ s, Apart V H s → (∀ q ∈ l, H q.1 = false ∧ ∀ x ∈ q.2.names, V x = false) →
      run (tell V H v h s) l = (tell V H v h (run s l).1, (run s l).2) := by
  induction l with
  | nil => intro s _ _; rfl
  | cons q l ih =>
    intro s a k
    obtain ⟨p, o⟩ := q
    have k0 := k (p, o) (by simp)
    obtain ⟨e, b⟩ := step_late v h a p k0.1 o k0.2
    simp only [run, e]
    rw [ih _ b fun q hq => k q (by simp [hq])]

def Statement : Prop :=
  ∀ (V H : Nat → Bool) (v : Nat → Option Nat) (h : Nat → Obj) (l : List (Nat × Op)) (s : State), Apart V H s →
    (∀ q ∈ l, H q.1 = false ∧ ∀ x ∈ q.2.names, V x = false) →
      run (tell V H v h s) l = (tell V H v h (run s l).1, (run s l).2)

theorem proof : Statement := fun V H v h l s a k => late V H v h l s a k

end Lend

abbrev Statement := Lend.Statement
theorem proof : Statement := Lend.proof

open Lend in
/-- The premises can be met: the function makes an object and reads it, and there is a variable and an object that are not its own -/
theorem possible : ∃ (V H : Nat → Bool) (l : List (Nat × Op)) (s : State), Apart V H s ∧ (∀ q ∈ l, H q.1 = false ∧ ∀ x ∈ q.2.names, V x = false) ∧
    V 9 = true ∧ H 9 = true ∧ (1, .new 1 3 0) ∈ l ∧ s.var 0 = some 0 := by
  refine ⟨(· == 9), (· == 9), [(1, .new 1 3 0), (0, .read 1)], ⟨fun x => if x = 0 then some 0 else none, fun _ => ⟨0, none⟩⟩, ⟨?_, ?_⟩, ?_, rfl, rfl, by simp, by simp⟩
  · intro x a _ h
    simp only at h
    split at h <;> simp at h
    subst h; decide
  · intro a b _ h
    simp at h
  · simp [Op.names]
