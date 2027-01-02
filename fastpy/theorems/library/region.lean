/- What a part of a program has made for itself can all go at once.

   `total += check(make(d))`: make gets nothing but a number, so it cannot put what it makes into an object that was there before, and neither can check, which gets
   nothing but what make has made.  When both are over and the variable is empty, no way leads to any of these objects: there is no need to go through them one by one.

   The memory is a row of places, and new objects lie behind a mark (`Old`: the places before it).  `alone`: if a part uses only variables of its own, which are empty
   at first, then everything else is as it was when these are empty again: the other variables, and each object before the mark.  `gone`: so no variable leads behind the
   mark, and the next object may go there (`Stack.anywhere`, stack.lean).  `own`: how fastpy/core/region.py finds such parts. -/
namespace Region

structure Obj where
  num : Int
  ref : Option Nat

structure State where
  var : Nat → Option Nat
  heap : Nat → Obj

inductive Op
  | new (x : Nat) (n : Int) (y : Nat) (p : Nat)      -- x = Obj(n, y), at the place p
  | copy (x y : Nat)                                 -- x = y
  | drop (x : Nat)                                   -- x = None
  | get (x y : Nat)                                  -- x = y.ref
  | put (x y : Nat)                                  -- x.ref = y
  | write (x : Nat) (n : Int)                        -- x.num = n
  | look (x : Nat)                                   -- whatever is done with the number of x

def upd {β : Type} (f : Nat → β) (a : Nat) (b : β) : Nat → β := fun k => if k = a then b else f k

def step (s : State) : Op → State
  | .new x n y p => ⟨upd s.var x (some p), upd s.heap p ⟨n, s.var y⟩⟩
  | .copy x y => ⟨upd s.var x (s.var y), s.heap⟩
  | .drop x => ⟨upd s.var x none, s.heap⟩
  | .get x y => ⟨upd s.var x ((s.var y).bind fun a => (s.heap a).ref), s.heap⟩
  | .put x y => match s.var x with
      | some a => ⟨s.var, upd s.heap a ⟨(s.heap a).num, s.var y⟩⟩
      | none => s
  | .write x n => match s.var x with
      | some a => ⟨s.var, upd s.heap a ⟨n, (s.heap a).ref⟩⟩
      | none => s
  | .look _ => s

def run (s : State) (p : List Op) : State := p.foldl step s

/-- The operation uses only variables of R. -/
def Uses (R : Nat → Prop) : Op → Prop
  | .new x _ y _ | .copy x y | .get x y | .put x y => R x ∧ R y
  | .drop x | .write x _ | .look x => R x

/-- A new object lies behind the mark. -/
def Behind (Old : Nat → Prop) : Op → Prop
  | .new _ _ _ p => ¬ Old p
  | _ => True

/-- Some variable leads to the place a. -/
inductive Reach (s : State) : Nat → Prop
  | var {x a} : s.var x = some a → Reach s a
  | ref {a b} : Reach s a → (s.heap a).ref = some b → Reach s b

/-- In the middle of the part: M are the places of what it has made. -/
structure Mid (R Old M : Nat → Prop) (s t : State) : Prop where
  new : ∀ a, M a → ¬ Old a
  mine : ∀ x a, R x → t.var x = some a → M a
  within : ∀ a b, M a → (t.heap a).ref = some b → M b
  others : ∀ x, ¬ R x → t.var x = s.var x
  old : ∀ a, Old a → t.heap a = s.heap a

theorem Mid.step {R Old M s t} (h : Mid R Old M s t) (o : Op) (u : Uses R o) (b : Behind Old o) : ∃ N, Mid R Old N s (step t o) := by
  have set (x : Nat) (v : Option Nat) (hx : R x) (hv : ∀ a, v = some a → M a) : Mid R Old M s ⟨upd t.var x v, t.heap⟩ := by
    refine ⟨h.new, ?_, h.within, ?_, h.old⟩
    · intro z a hz e
      by_cases c : z = x
      · exact hv a (by simpa [upd, c] using e)
      · exact h.mine z a hz (by simpa [upd, c] using e)
    · intro z hz
      have c : z ≠ x := fun c => hz (c ▸ hx)
      simpa [upd, c] using h.others z hz
  have write (a : Nat) (o : Obj) (ha : M a) (ho : ∀ b, o.ref = some b → M b) : Mid R Old M s ⟨t.var, upd t.heap a o⟩ := by
    refine ⟨h.new, h.mine, ?_, h.others, ?_⟩
    · intro c b hc e
      by_cases d : c = a
      · exact ho b (by simpa [upd, d] using e)
      · exact h.within c b hc (by simpa [upd, d] using e)
    · intro c hc
      have d : c ≠ a := fun d => h.new a ha (d ▸ hc)
      simpa [upd, d] using h.old c hc
  cases o with
  | new x n y p =>
    refine ⟨fun a => M a ∨ a = p, ?_, ?_, ?_, ?_, ?_⟩
    · rintro a (m | rfl)
      · exact h.new a m
      · exact b
    · intro z a hz e
      by_cases c : z = x
      · right; simpa [Region.step, upd, c, eq_comm] using e
      · left; exact h.mine z a hz (by simpa [Region.step, upd, c] using e)
    · intro a c m e
      by_cases d : a = p
      · left; exact h.mine y c u.2 (by simpa [Region.step, upd, d] using e)
      · left; exact h.within a c (m.resolve_right d) (by simpa [Region.step, upd, d] using e)
    · intro z hz
      have c : z ≠ x := fun c => hz (c ▸ u.1)
      simpa [Region.step, upd, c] using h.others z hz
    · intro a ha
      have d : a ≠ p := fun d => b (d ▸ ha)
      simpa [Region.step, upd, d] using h.old a ha
  | copy x y => exact ⟨M, set x _ u.1 fun a e => h.mine y a u.2 e⟩
  | drop x => exact ⟨M, set x _ u fun _ e => by cases e⟩
  | get x y =>
    refine ⟨M, set x _ u.1 fun a e => ?_⟩
    cases v : t.var y with
    | none => simp [v] at e
    | some c => exact h.within c a (h.mine y c u.2 v) (by simpa [v] using e)
  | put x y =>
    cases v : t.var x with
    | none => exact ⟨M, by simpa [Region.step, v] using h⟩
    | some a => exact ⟨M, by simpa [Region.step, v] using write a ⟨(t.heap a).num, t.var y⟩ (h.mine x a u.1 v) fun b e => h.mine y b u.2 e⟩
  | write x n =>
    cases v : t.var x with
    | none => exact ⟨M, by simpa [Region.step, v] using h⟩
    | some a => exact ⟨M, by simpa [Region.step, v] using write a ⟨n, (t.heap a).ref⟩ (h.mine x a u v) fun b e => h.within a b (h.mine x a u v) e⟩
  | look x => exact ⟨M, h⟩

theorem Mid.run {R Old s} (p : List Op) : ∀ {M t}, Mid R Old M s t → (∀ o ∈ p, Uses R o) → (∀ o ∈ p, Behind Old o) → ∃ N, Mid R Old N s (run t p) := by
  induction p with
  | nil => intro M t h _ _; exact ⟨M, h⟩
  | cons o p ih =>
    intro M t h u b
    obtain ⟨N, k⟩ := h.step o (u o (by simp)) (b o (by simp))
    exact ih k (fun q m => u q (by simp [m])) (fun q m => b q (by simp [m]))

/-- When the variables of the part are empty again, all others, and all objects before the mark, are as they were. -/
theorem alone {R Old : Nat → Prop} {s : State} (p : List Op) (u : ∀ o ∈ p, Uses R o) (b : ∀ o ∈ p, Behind Old o)
    (first : ∀ x, R x → s.var x = none) (last : ∀ x, R x → (run s p).var x = none) :
    (run s p).var = s.var ∧ ∀ a, Old a → (run s p).heap a = s.heap a := by
  have h : Mid R Old (fun _ => False) s s := ⟨fun _ m => m.elim, fun x a hx e => by simp [first x hx] at e, fun _ _ m => m.elim, fun _ _ => rfl, fun _ _ => rfl⟩
  obtain ⟨N, k⟩ := h.run p u b
  refine ⟨funext fun x => ?_, k.old⟩
  by_cases c : R x
  · rw [first x c, last x c]
  · exact k.others x c

/-- Nothing behind the mark can be reached then, if nothing could before. -/
theorem gone {R Old : Nat → Prop} {s : State} (p : List Op) (u : ∀ o ∈ p, Uses R o) (b : ∀ o ∈ p, Behind Old o)
    (first : ∀ x, R x → s.var x = none) (last : ∀ x, R x → (run s p).var x = none) (before : ∀ a, Reach s a → Old a) :
    ∀ a, Reach (run s p) a → Old a := by
  obtain ⟨v, h⟩ := alone p u b first last
  have : ∀ a, Reach (run s p) a → Reach s a := by
    intro a r
    induction r with
    | var e => exact .var (by rw [← v]; exact e)
    | ref _ e ih => exact .ref ih (by rw [← h _ (before _ ih)]; exact e)
  exact fun a r => before a (this a r)

/-- What region.py looks at, for each operation: the variables that it uses. -/
def vars : Op → List Nat
  | .new x _ y _ | .copy x y | .get x y | .put x y => [x, y]
  | .drop x | .write x _ | .look x => [x]

theorem own (R : List Nat) (p : List Op) (h : (p.all fun o => (vars o).all (R.contains ·)) = true) : ∀ o ∈ p, Uses (· ∈ R) o := by
  intro o m
  have := List.all_eq_true.mp h o m
  cases o <;> simp_all [vars, Uses]

def Statement : Prop :=
  (∀ (R Old : Nat → Prop) (s : State) (p : List Op), (∀ o ∈ p, Uses R o) → (∀ o ∈ p, Behind Old o) →
    (∀ x, R x → s.var x = none) → (∀ x, R x → (run s p).var x = none) →
    ((run s p).var = s.var ∧ ∀ a, Old a → (run s p).heap a = s.heap a) ∧
    ((∀ a, Reach s a → Old a) → ∀ a, Reach (run s p) a → Old a)) ∧
  ∀ (R : List Nat) (p : List Op), (p.all fun o => (vars o).all (R.contains ·)) = true → ∀ o ∈ p, Uses (· ∈ R) o

theorem proof : Statement := ⟨fun _ _ _ p u b f l => ⟨alone p u b f l, gone p u b f l⟩, own⟩

end Region

abbrev Statement := Region.Statement
theorem proof : Statement := Region.proof

open Region in
/-- The premises can be met: an object is made, changed and forgotten, and there is an older one -/
theorem possible : ∃ (R Old : Nat → Prop) (s : State) (p : List Op), (∀ o ∈ p, Uses R o) ∧ (∀ o ∈ p, Behind Old o) ∧ (∀ x, R x → s.var x = none) ∧
    (∀ x, R x → (run s p).var x = none) ∧ (∀ a, Reach s a → Old a) ∧ Reach s 5 ∧ .new 0 3 0 7 ∈ p := by
  refine ⟨(· = 0), (· = 5), ⟨fun x => if x = 1 then some 5 else none, fun _ => ⟨0, none⟩⟩, [.new 0 3 0 7, .write 0 4, .drop 0], ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · simp [Uses]
  · simp [Behind]
  · rintro x rfl; simp
  · rintro x rfl; simp [run, step, upd]
  · intro a r
    cases r with
    | var h => simp only at h; split at h <;> simp_all
    | ref _ h => simp at h
  · exact .var (x := 1) (by simp)
  · simp
