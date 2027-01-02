/- An object that nobody can reach may give its place to the next one.

   A program has variables that hold objects or None.  An object has a number and a field that holds another object or None.  Where a new object is put is up to
   `Choice`: the heap takes a place that was never used, the stack takes the same place in every round of a loop.  `anywhere`: as long as no variable leads to the
   place that is taken, directly or through fields, the program shows the same for all choices.  And in between objects may be moved to other places (from the
   stack to the heap), if all that lead there are told: `Run.move`.  `tags`: how fastpy/core/stack.py finds out that no variable leads there. -/
namespace Stack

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

/-- Some variable leads to the place a. -/
inductive Reach (s : State) : Nat → Prop
  | var {x a} : s.var x = some a → Reach s a
  | ref {a b} : Reach s a → (s.heap a).ref = some b → Reach s b

def Both (r : Nat → Nat → Prop) : Option Nat → Option Nat → Prop
  | none, none => True
  | some a, some b => r a b
  | _, _ => False

/-- The same objects at other places: r says which place is which. -/
structure Like (r : Nat → Nat → Prop) (s t : State) : Prop where
  one : ∀ a b a' b', r a b → r a' b' → (a = a' ↔ b = b')
  var : ∀ x, Both r (s.var x) (t.var x)
  num : ∀ a b, r a b → (s.heap a).num = (t.heap b).num
  ref : ∀ a b, r a b → Both r (s.heap a).ref (t.heap b).ref

theorem Both.mono {r q : Nat → Nat → Prop} {a b} (h : Both r a b) (k : ∀ x y, a = some x → b = some y → r x y → q x y) : Both q a b := by
  cases a <;> cases b <;> simp_all [Both]

/-- Only places that variables lead to matter. -/
theorem Like.reached {r s t} (h : Like r s t) : Like (fun a b => r a b ∧ Reach s a ∧ Reach t b) s t where
  one a b a' b' p q := h.one a b a' b' p.1 q.1
  var x := (h.var x).mono fun _ _ e f q => ⟨q, .var e, .var f⟩
  num a b p := h.num a b p.1
  ref a b p := (h.ref a b p.1).mono fun _ _ e f q => ⟨q, .ref p.2.1 e, .ref p.2.2 f⟩

theorem both_upd {r : Nat → Nat → Prop} {f g : Nat → Option Nat} (h : ∀ x, Both r (f x) (g x)) {a b} (k : Both r a b) (x : Nat) :
    ∀ y, Both r (upd f x a y) (upd g x b y) := by
  intro y; unfold upd; split
  · exact k
  · exact h y

theorem Like.set {r s t} (h : Like r s t) {a b} (e : r a b) (o o' : Obj) (hn : o.num = o'.num) (hr : Both r o.ref o'.ref) :
    Like r ⟨s.var, upd s.heap a o⟩ ⟨t.var, upd t.heap b o'⟩ where
  one := h.one
  var := h.var
  num a' b' q := by
    have := h.one a' b' a b q e
    by_cases c : a' = a
    · simp [upd, c, this.mp c, hn]
    · have d : ¬ b' = b := fun d => c (this.mpr d)
      simp [upd, c, d, h.num a' b' q]
  ref a' b' q := by
    have := h.one a' b' a b q e
    by_cases c : a' = a
    · simpa [upd, c, this.mp c] using hr
    · have d : ¬ b' = b := fun d => c (this.mpr d)
      simpa [upd, c, d] using h.ref a' b' q

/-- A new object at places that nobody can reach. -/
theorem Like.new {r s t} (h : Like r s t) (x : Nat) (n : Int) (y p q : Nat) (fp : ¬ Reach s p) (fq : ¬ Reach t q) :
    ∃ r', Like r' (step p s (.new x n y)).1 (step q t (.new x n y)).1 := by
  have h := h.reached
  refine ⟨fun a b => (r a b ∧ Reach s a ∧ Reach t b) ∨ (a = p ∧ b = q), ?_, ?_, ?_, ?_⟩
  · rintro a b a' b' (u | ⟨rfl, rfl⟩) (v | ⟨rfl, rfl⟩)
    · exact h.one a b a' b' u v
    · exact ⟨fun e => absurd (e ▸ u.2.1) fp, fun e => absurd (e ▸ u.2.2) fq⟩
    · exact ⟨fun e => absurd (e ▸ v.2.1) fp, fun e => absurd (e ▸ v.2.2) fq⟩
    · simp
  · refine both_upd (fun z => (h.var z).mono fun _ _ _ _ k => .inl k) (a := some p) (b := some q) ?_ x
    simp [Both]
  · rintro a b (u | ⟨rfl, rfl⟩)
    · have c : a ≠ p := fun e => fp (e ▸ u.2.1)
      have d : b ≠ q := fun e => fq (e ▸ u.2.2)
      simpa [step, upd, c, d] using h.num a b u
    · simp [step, upd]
  · rintro a b (u | ⟨rfl, rfl⟩)
    · have c : a ≠ p := fun e => fp (e ▸ u.2.1)
      have d : b ≠ q := fun e => fq (e ▸ u.2.2)
      simpa [step, upd, c, d] using (h.ref a b u).mono fun _ _ _ _ k => Or.inl k
    · simpa [step, upd] using (h.var y).mono fun _ _ _ _ k => Or.inl k

/-- One step of the program, with two choices of the place. -/
theorem Like.step {r s t} (h : Like r s t) (o : Op) (p q : Nat) (fp : ¬ Reach s p) (fq : ¬ Reach t q) :
    (∃ r', Like r' (step p s o).1 (step q t o).1) ∧ (step p s o).2 = (step q t o).2 := by
  cases o with
  | new x n y => exact ⟨h.new x n y p q fp fq, rfl⟩
  | copy x y => exact ⟨⟨r, h.one, both_upd h.var (h.var y) x, h.num, h.ref⟩, rfl⟩
  | drop x => exact ⟨⟨r, h.one, both_upd h.var (by simp [Both]) x, h.num, h.ref⟩, rfl⟩
  | get x y =>
    refine ⟨⟨r, h.one, both_upd h.var ?_ x, h.num, h.ref⟩, rfl⟩
    have := h.var y
    revert this
    cases s.var y <;> cases t.var y <;> simp [Both]
    exact h.ref _ _
  | put x y =>
    refine ⟨⟨r, ?_⟩, rfl⟩
    have := h.var x
    simp only [Stack.step]
    revert this
    cases s.var x <;> cases t.var x <;> simp only [Both, false_implies, true_implies]
    · exact h
    · exact fun e => h.set e _ _ (h.num _ _ e) (h.var y)
  | write x n =>
    refine ⟨⟨r, ?_⟩, rfl⟩
    have := h.var x
    simp only [Stack.step]
    revert this
    cases s.var x <;> cases t.var x <;> simp only [Both, false_implies, true_implies]
    · exact h
    · exact fun e => h.set e _ _ rfl (h.ref _ _ e)
  | same x y =>
    refine ⟨⟨r, h⟩, ?_⟩
    have u := h.var x
    have v := h.var y
    simp only [Stack.step]
    revert u v
    cases s.var x <;> cases t.var x <;> cases s.var y <;> cases t.var y <;> simp [Both]
    intro u v
    exact h.one _ _ _ _ u v
  | read x =>
    refine ⟨⟨r, h⟩, ?_⟩
    have u := h.var x
    simp only [Stack.step]
    revert u
    cases s.var x <;> cases t.var x <;> simp [Both]
    exact h.num _ _

/-- A program runs, and from time to time objects move. -/
inductive Run : State → List Op → List Seen → Prop
  | done s : Run s [] []
  | step {s o l e} (p : Nat) : ¬ Reach s p → Run (step p s o).1 l e → Run s (o :: l) ((step p s o).2 ++ e)
  | move {s s' r l e} : Like r s s' → Run s' l e → Run s l e

theorem Like.trans {r q s t u} (h : Like r s t) (k : Like q t u) : Like (fun a c => ∃ b, r a b ∧ q b c) s u where
  one := by
    rintro a c a' c' ⟨b, x, y⟩ ⟨b', x', y'⟩
    exact (h.one a b a' b' x x').trans (k.one b c b' c' y y')
  var x := by
    have u := h.var x
    have v := k.var x
    revert u v
    cases s.var x <;> cases t.var x <;> cases u.var x <;> simp [Both]
    exact fun a b => ⟨_, a, b⟩
  num := by rintro a c ⟨b, x, y⟩; exact (h.num a b x).trans (k.num b c y)
  ref := by
    rintro a c ⟨b, x, y⟩
    have u' := h.ref a b x
    have v := k.ref b c y
    revert u' v
    cases (s.heap a).ref <;> cases (t.heap b).ref <;> cases (u.heap c).ref <;> simp [Both]
    exact fun a b => ⟨_, a, b⟩

theorem Like.symm {r s t} (h : Like r s t) : Like (fun a b => r b a) t s where
  one a b a' b' p q := (h.one b a b' a' p q).symm
  var x := by have u := h.var x; revert u; cases s.var x <;> cases t.var x <;> simp [Both]
  num a b p := (h.num b a p).symm
  ref a b p := by have u := h.ref b a p; revert u; cases (s.heap b).ref <;> cases (t.heap a).ref <;> simp [Both]

theorem runs {s l e} (h : Run s l e) : ∀ {t r e'}, Like r s t → Run t l e' → e = e' := by
  induction h with
  | done s =>
    intro t r e' h k
    generalize hl : ([] : List Op) = l at k
    induction k generalizing r with
    | done => rfl
    | step => cases hl
    | move m _ ih => exact ih (h.trans m) hl
  | @step s o l e p fp _ ih =>
    intro t r e' h k
    generalize hl : o :: l = m at k
    induction k generalizing r with
    | done => cases hl
    | step q fq k' _ =>
      cases hl
      obtain ⟨⟨r', h'⟩, same⟩ := h.step o p q fp fq
      rw [same, ih h' k']
    | move m _ ih' => exact ih' (h.trans m) hl
  | move m _ ih => exact fun h k => ih (m.symm.trans h) k

theorem like_self (s : State) : Like Eq s s where
  one := by rintro a _ b _ rfl rfl; rfl
  var x := by cases s.var x <;> simp [Both]
  num := by rintro a _ rfl; rfl
  ref := by rintro a _ rfl; cases (s.heap a).ref <;> simp [Both]

/-- Wherever new objects are put, and whenever they move: the program shows the same. -/
theorem anywhere (s : State) (l : List Op) (e e' : List Seen) (h : Run s l e) (h' : Run s l e') : e = e' :=
  runs h (like_self s) h'

/-- Every place has a tag (which `Obj(...)` in the source made it).  `v x` has the tags of what the variable x may hold, `c t` those of what is in the fields
   of objects with the tag t.  Then a place whose tag is in no set that is reached from the variables is free. -/
inductive Leads (v : Nat → Nat → Prop) (c : Nat → Nat → Prop) : Nat → Prop
  | var {x t} : v x t → Leads v c t
  | ref {t u} : Leads v c t → c t u → Leads v c u

theorem tags (s : State) (tag : Nat → Nat) (v c : Nat → Nat → Prop) (hv : ∀ x a, s.var x = some a → v x (tag a))
    (hc : ∀ a b, Reach s a → (s.heap a).ref = some b → c (tag a) (tag b)) (p : Nat) (free : ¬ Leads v c (tag p)) : ¬ Reach s p := by
  have : ∀ a, Reach s a → Leads v c (tag a) := by
    intro a h
    induction h with
    | var e => exact .var (hv _ _ e)
    | ref h e ih => exact .ref ih (hc _ _ h e)
  exact fun h => free (this p h)

def Statement : Prop :=
  (∀ s l e e', Run s l e → Run s l e' → e = e') ∧
  ∀ (s : State) (tag : Nat → Nat) (v c : Nat → Nat → Prop), (∀ x a, s.var x = some a → v x (tag a)) →
    (∀ a b, Reach s a → (s.heap a).ref = some b → c (tag a) (tag b)) → ∀ p, ¬ Leads v c (tag p) → ¬ Reach s p

theorem proof : Statement := ⟨anywhere, tags⟩

end Stack

abbrev Statement := Stack.Statement
theorem proof : Statement := Stack.proof

open Stack in
/-- There are such programs, one that makes an object and reads it; and the premises can be met where one object is in use and another place is not -/
theorem possible : (∃ s, Run s [.new 1 3 1, .read 1] [.num (some 3)]) ∧
    ∃ (s : State) (tag : Nat → Nat) (v c : Nat → Nat → Prop), (∀ x a, s.var x = some a → v x (tag a)) ∧
      (∀ a b, Reach s a → (s.heap a).ref = some b → c (tag a) (tag b)) ∧ Reach s 0 ∧ ¬ Leads v c (tag 1) := by
  have no : ∀ p, ¬ Reach ⟨fun _ => none, fun _ => ⟨0, none⟩⟩ p := by
    intro p r
    cases r with
    | var h => simp at h
    | ref _ h => simp at h
  refine ⟨⟨⟨fun _ => none, fun _ => ⟨0, none⟩⟩, ?_⟩, ⟨fun x => if x = 0 then some 0 else none, fun _ => ⟨0, none⟩⟩, id, fun _ t => t = 0, fun _ _ => False, ?_, ?_, ?_, ?_⟩
  · have second : Run (step 1 ⟨fun _ => none, fun _ => ⟨0, none⟩⟩ (.new 1 3 1)).1 [.read 1] [.num (some 3)] := by
      have r : ¬ Reach (step 1 ⟨fun _ => none, fun _ => ⟨0, none⟩⟩ (.new 1 3 1)).1 2 := by
        have all : ∀ a, Reach (step 1 ⟨fun _ => none, fun _ => ⟨0, none⟩⟩ (.new 1 3 1)).1 a → a = 1 := by
          intro a r
          cases r with
          | var h => simp only [step, upd] at h; split at h <;> simp_all
          | ref _ h => simp only [step, upd] at h; split at h <;> simp_all
        intro h
        exact absurd (all 2 h) (by decide)
      exact Run.step 2 r (.done _)
    exact Run.step 1 (no 1) second
  · intro x a h; simp only at h; split at h <;> simp_all
  · intro a b _ h; simp at h
  · exact .var (x := 0) (by simp)
  · intro h
    cases h with
    | var h => exact absurd h (by decide)
    | ref _ h => exact h
