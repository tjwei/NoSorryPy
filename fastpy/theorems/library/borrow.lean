/- A variable whose object somebody else holds need not count its reference.

   `borrow x ks` gives the variable b what the path x.k1.k2... leads to, without counting it.  An address that no counted reference leads to may be used again for a new
   object (`new`).  As long as nobody sets x, or slot k1, k2 ... of any object, the object of b is reachable (`kept`): so its address is not used again, and b is what the
   path leads to now as well (`borrow`).  The compiler checks just that: `Ok`. -/
namespace Borrow

structure State where
  var : Nat → Option Nat
  slot : Nat → Nat → Option Nat
  num : Nat → Int

inductive Op
  | new (x p : Nat) (n : Int)        -- x = Obj(n), at the address p
  | copy (x y : Nat)                 -- x = y
  | drop (x : Nat)                   -- x = None
  | get (x y k : Nat)                -- x = y.k
  | put (x k y : Nat)                -- x.k = y
  | write (x : Nat) (n : Int)        -- x.num = n
  | read (x : Nat)                   -- print(x.num)
  | borrow (x : Nat) (ks : List Nat) -- b = x.k1.k2...
  | use                              -- print(b.num)
  | look (x : Nat) (ks : List Nat)   -- print(x.k1.k2... .num)

def upd {β : Type} (f : Nat → β) (a : Nat) (b : β) : Nat → β := fun k => if k = a then b else f k

/-- where the slots ks lead to from o -/
def path (s : State) : Option Nat → List Nat → Option Nat
  | o, [] => o
  | o, k :: ks => path s (o.bind fun a => s.slot a k) ks

/-- the objects to which a counted reference leads -/
inductive Reach (s : State) : Nat → Prop
  | var {x a} : s.var x = some a → Reach s a
  | slot {a k b} : Reach s a → s.slot a k = some b → Reach s b

def step (s : State) (b : Option Nat) : Op → State × Option Nat × List (Option Int)
  | .new x p n => (⟨upd s.var x (some p), upd s.slot p (fun _ => none), upd s.num p n⟩, b, [])
  | .copy x y => (⟨upd s.var x (s.var y), s.slot, s.num⟩, b, [])
  | .drop x => (⟨upd s.var x none, s.slot, s.num⟩, b, [])
  | .get x y k => (⟨upd s.var x ((s.var y).bind fun a => s.slot a k), s.slot, s.num⟩, b, [])
  | .put x k y => (match s.var x with
      | some a => ⟨s.var, upd s.slot a (upd (s.slot a) k (s.var y)), s.num⟩
      | none => s, b, [])
  | .write x n => (match s.var x with
      | some a => ⟨s.var, s.slot, upd s.num a n⟩
      | none => s, b, [])
  | .read x => (s, b, [(s.var x).map s.num])
  | .borrow x ks => (s, path s (s.var x) ks, [])
  | .use => (s, b, [b.map s.num])
  | .look x ks => (s, b, [(path s (s.var x) ks).map s.num])

def run (s : State) (b : Option Nat) : List Op → List (Option Int)
  | [] => []
  | o :: l => let r := step s b o; r.2.2 ++ run r.1 r.2.1 l

/-- a new object gets an address that nobody counts -/
def Fresh (s : State) (b : Option Nat) : List Op → Prop
  | [] => True
  | o :: l => (match o with | .new _ p _ => ¬ Reach s p | _ => True) ∧ Fresh (step s b o).1 (step s b o).2.1 l

/-- the variable that an instruction sets -/
def sets : Op → Option Nat
  | .new x _ _ => some x
  | .copy x _ => some x
  | .drop x => some x
  | .get x _ _ => some x
  | _ => none

/-- What is known after an instruction: the chain of b, or nothing. -/
def after (c : Option (Nat × List Nat)) (o : Op) : Option (Nat × List Nat) :=
  match o, c with
  | .borrow x ks, _ => some (x, ks)
  | .put _ k _, some (x, ks) => if k ∈ ks then none else some (x, ks)
  | o, some (x, ks) => if sets o = some x then none else some (x, ks)
  | _, none => none

/-- b is only used while its chain is known. -/
def Ok (c : Option (Nat × List Nat)) : List Op → Prop
  | [] => True
  | o :: l => (o = .use → c ≠ none) ∧ Ok (after c o) l

/-- the program that follows the chain instead -/
def slow (c : Option (Nat × List Nat)) : List Op → List Op
  | [] => []
  | o :: l => (match o, c with | .use, some (x, ks) => .look x ks | o, _ => o) :: slow (after c o) l

theorem path_reach {s : State} : ∀ (ks : List Nat) (o : Option Nat) (a : Nat), (∀ c, o = some c → Reach s c) → path s o ks = some a → Reach s a
  | [], _, a, h, e => h a e
  | k :: ks, o, a, h, e => by
    refine path_reach ks _ a ?_ e
    intro c hc
    cases o with
    | none => simp at hc
    | some d => exact .slot (h d rfl) (by simpa using hc)

/-- What a chain leads to is not given away: its address stays. -/
theorem kept {s : State} {x a : Nat} {ks : List Nat} (h : path s (s.var x) ks = some a) : Reach s a :=
  path_reach ks _ a (fun _ hc => .var hc) h

/-- Two states with the same slots ks of the objects that can be reached: the path leads to the same. -/
theorem path_same {s t : State} : ∀ (ks : List Nat) (o : Option Nat), (∀ c, o = some c → Reach s c) →
    (∀ a k, Reach s a → k ∈ ks → t.slot a k = s.slot a k) → path t o ks = path s o ks
  | [], _, _, _ => rfl
  | k :: ks, o, h, e => by
    have same : (o.bind fun a => t.slot a k) = (o.bind fun a => s.slot a k) := by
      cases o with
      | none => rfl
      | some d => exact e d k (h d rfl) (by simp)
    show path t (o.bind fun a => t.slot a k) ks = path s (o.bind fun a => s.slot a k) ks
    rw [same]
    refine path_same ks _ ?_ (fun a j ha hj => e a j ha (by simp [hj]))
    intro c hc
    cases o with
    | none => simp at hc
    | some d => exact .slot (h d rfl) (by simpa using hc)

theorem chain_same {s t : State} {x : Nat} {ks : List Nat} (v : t.var x = s.var x) (e : ∀ a k, Reach s a → k ∈ ks → t.slot a k = s.slot a k) :
    path t (t.var x) ks = path s (s.var x) ks := by
  rw [v]
  exact path_same ks _ (fun _ hc => .var hc) e

/-- b is what its chain leads to -/
def Inv (s : State) (b : Option Nat) (c : Option (Nat × List Nat)) : Prop :=
  ∀ x ks, c = some (x, ks) → b = path s (s.var x) ks

theorem not_set {y : Nat} {c d : Nat × List Nat} (e : (if some y = some c.1 then none else some (c.1, c.2)) = some d) : d.1 ≠ y ∧ c = d := by
  by_cases q : y = c.1
  · simp [q] at e
  · simp [q] at e
    exact ⟨fun w => q (by rw [← w, ← e]), e⟩

theorem Inv.step {s b c} (h : Inv s b c) (o : Op) (f : match o with | .new _ p _ => ¬ Reach s p | _ => True) :
    Inv (step s b o).1 (step s b o).2.1 (after c o) := by
  intro x ks e
  cases o with
  | borrow y js =>
    simp only [after, Option.some.injEq, Prod.mk.injEq] at e
    simp only [Borrow.step]
    rw [e.1, e.2]
  | new y p n =>
    cases c with
    | none => simp [after] at e
    | some c =>
      simp only [after, sets] at e
      · obtain ⟨n1, q⟩ := not_set e
        subst q
        replace n1 : x ≠ y := n1
        rw [h x ks rfl]
        refine (chain_same (by simp [Borrow.step, upd, n1]) ?_).symm
        intro a k ha _
        have : a ≠ p := fun q => f (q ▸ ha)
        simp [Borrow.step, upd, this]
  | copy y z =>
    cases c with
    | none => simp [after] at e
    | some c =>
      simp only [after, sets] at e
      · obtain ⟨n1, q⟩ := not_set e
        subst q
        replace n1 : x ≠ y := n1
        rw [h x ks rfl]
        exact (chain_same (s := s) (t := ⟨upd s.var y (s.var z), s.slot, s.num⟩) (by simp [upd, n1]) (fun _ _ _ _ => rfl)).symm
  | drop y =>
    cases c with
    | none => simp [after] at e
    | some c =>
      simp only [after, sets] at e
      · obtain ⟨n1, q⟩ := not_set e
        subst q
        replace n1 : x ≠ y := n1
        rw [h x ks rfl]
        exact (chain_same (s := s) (t := ⟨upd s.var y (none), s.slot, s.num⟩) (by simp [upd, n1]) (fun _ _ _ _ => rfl)).symm
  | get y z j =>
    cases c with
    | none => simp [after] at e
    | some c =>
      simp only [after, sets] at e
      · obtain ⟨n1, q⟩ := not_set e
        subst q
        replace n1 : x ≠ y := n1
        rw [h x ks rfl]
        exact (chain_same (s := s) (t := ⟨upd s.var y ((s.var z).bind fun a => s.slot a j), s.slot, s.num⟩) (by simp [upd, n1]) (fun _ _ _ _ => rfl)).symm
  | put y j z =>
    cases c with
    | none => simp [after] at e
    | some c =>
      obtain ⟨x', ks'⟩ := c
      simp only [after] at e
      split at e
      · simp at e
      · rename_i ne
        simp only [Option.some.injEq, Prod.mk.injEq] at e
        obtain ⟨e1, e2⟩ := e
        subst e1; subst e2
        rw [h _ _ rfl]
        simp only [Borrow.step]
        cases q : s.var y with
        | none => rfl
        | some d =>
          refine (chain_same (s := s) (t := ⟨s.var, upd s.slot d (upd (s.slot d) j (s.var z)), s.num⟩) rfl ?_).symm
          intro a k _ hk
          have : k ≠ j := fun q => ne (q ▸ hk)
          by_cases w : a = d
          · subst w; simp [upd, this]
          · simp [upd, w]
  | write y n =>
    cases c with
    | none => simp [after] at e
    | some c =>
      have e : c = (x, ks) := by simp [after, sets] at e; exact Prod.ext e.1 e.2
      subst e
      rw [h x ks rfl]
      simp only [Borrow.step]
      cases q : s.var y with
      | none => rfl
      | some d => exact (chain_same (s := s) (t := ⟨s.var, s.slot, upd s.num d n⟩) rfl (fun _ _ _ _ => rfl)).symm
  | read y => cases c with
    | none => simp [after] at e
    | some c =>
      have e : c = (x, ks) := by simp [after, sets] at e; exact Prod.ext e.1 e.2
      subst e
      exact h x ks rfl
  | use => cases c with
    | none => simp [after] at e
    | some c =>
      have e : c = (x, ks) := by simp [after, sets] at e; exact Prod.ext e.1 e.2
      subst e
      exact h x ks rfl
  | look y js => cases c with
    | none => simp [after] at e
    | some c =>
      have e : c = (x, ks) := by simp [after, sets] at e; exact Prod.ext e.1 e.2
      subst e
      exact h x ks rfl

/-- The program prints the same as the one that follows the chain each time. -/
theorem borrow : ∀ (l : List Op) (s : State) (b : Option Nat) (c : Option (Nat × List Nat)), Inv s b c → Fresh s b l → Ok c l →
    run s b l = run s b (slow c l)
  | [], _, _, _, _, _, _ => rfl
  | o :: l, s, b, c, h, f, k => by
    have ih := borrow l (step s b o).1 (step s b o).2.1 (after c o) (h.step o f.1) f.2 k.2
    cases o with
    | use =>
      cases c with
      | none => exact absurd rfl (k.1 rfl)
      | some c =>
        obtain ⟨x, ks⟩ := c
        have : b = path s (s.var x) ks := h x ks rfl
        simp only [slow, run]
        simp only [step] at ih ⊢
        rw [ih, ← this]
    | _ => simp only [slow, run]; rw [ih]

def Statement : Prop :=
  (∀ (l : List Op) (s : State) (b : Option Nat), Fresh s b l → Ok none l → run s b l = run s b (slow none l)) ∧
  ∀ (s : State) (x a : Nat) (ks : List Nat), path s (s.var x) ks = some a → Reach s a

theorem proof : Statement := ⟨fun l s b f k => borrow l s b none (fun _ _ e => nomatch e) f k, fun _ _ _ _ h => kept h⟩

end Borrow

abbrev Statement := Borrow.Statement
theorem proof : Statement := Borrow.proof

open Borrow in
/-- The premises can be met by a program that borrows an object and uses it -/
theorem possible : ∃ (l : List Op) (s : State) (b : Option Nat), Fresh s b l ∧ Ok none l ∧ run s b l = [some 7] := by
  refine ⟨[.new 0 0 7, .borrow 0 [], .use, .drop 0], ⟨fun _ => none, fun _ _ => none, fun _ => 0⟩, none, ?_, ?_, ?_⟩
  · refine ⟨?_, trivial, trivial, trivial, trivial⟩
    intro r
    cases r with
    | var h => simp at h
    | slot _ h => simp at h
  · simp [Ok, after]
  · simp [run, step, path, upd]
