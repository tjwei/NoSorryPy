/- A reference that is handed on need not be counted up and down.

   Variables and the slots of objects are places: each holds an object or nothing.  The count of an object is the number of places that hold it (`Right`); at 0 it goes away.
   `assign p q` is what Python does for p = q: the new object of p gets one more, the old one of p one less.  `move p q` leaves nothing in q, and only the old object of p gets
   one less.  `right`: the counts stay right.  `hand`: if nobody reads q before it gets another value, everything that the program looks at is the same.
   For `y = o.f` before `o.f = z`, q is the slot; for `y = x` where x is not read again, q is x.  fastpy/core/hand.py looks for both. -/
namespace Hand

structure State where
  val : Nat → Option Nat
  cnt : Nat → Int

inductive Op
  | fresh (p a : Nat)                -- p = a new object, at the address a
  | assign (p q : Nat)               -- p = q
  | move (p q : Nat)                 -- p = q, and q is empty
  | clear (p : Nat)                  -- p = None
  | look (q : Nat)                   -- whatever depends on which object q holds

def upd {β : Type} (f : Nat → β) (a : Nat) (b : β) : Nat → β := fun k => if k = a then b else f k

/-- 1 for the object that o is -/
def one (o : Option Nat) (a : Nat) : Int := if o = some a then 1 else 0

def step (s : State) : Op → State × List (Option Nat)
  | .fresh p a => (⟨upd s.val p (some a), fun b => s.cnt b + one (some a) b - one (s.val p) b⟩, [])
  | .assign p q => (⟨upd s.val p (s.val q), fun b => s.cnt b + one (s.val q) b - one (s.val p) b⟩, [])
  | .move p q => (⟨upd (upd s.val p (s.val q)) q none, fun b => s.cnt b - one (s.val p) b⟩, [])
  | .clear p => (⟨upd s.val p none, fun b => s.cnt b - one (s.val p) b⟩, [])
  | .look q => (s, [s.val q])

def out (s : State) : List Op → List (Option Nat)
  | [] => []
  | o :: l => (step s o).2 ++ out (step s o).1 l

/-- how many of the first n places hold a -/
def num (v : Nat → Option Nat) (a : Nat) : Nat → Int
  | 0 => 0
  | n + 1 => num v a n + one (v n) a

def Right (n : Nat) (s : State) : Prop := ∀ a, s.cnt a = num s.val a n

def Below (n : Nat) : Op → Prop
  | .fresh p _ | .clear p | .look p => p < n
  | .assign p q => p < n ∧ q < n
  | .move p q => p < n ∧ q < n ∧ p ≠ q

theorem num_far (v : Nat → Option Nat) (a p : Nat) (x : Option Nat) : ∀ n, n ≤ p → num (upd v p x) a n = num v a n
  | 0, _ => rfl
  | n + 1, h => by
    have e : n ≠ p := by omega
    simp [num, upd, e]
    exact num_far v a p x n (by omega)

theorem num_upd (v : Nat → Option Nat) (a p : Nat) (x : Option Nat) : ∀ n, p < n → num (upd v p x) a n = num v a n + one x a - one (v p) a
  | 0, h => absurd h (by omega)
  | n + 1, h => by
    by_cases e : n = p
    · subst e
      have := num_far v a n x n (by omega)
      simp only [num, this]
      simp [upd]
      omega
    · have := num_upd v a p x n (by omega)
      simp only [num, this]
      simp [upd, e]
      omega

theorem right {n : Nat} {s : State} (o : Op) (b : Below n o) (r : Right n s) : Right n (step s o).1 := by
  intro a
  have c := r a
  cases o with
  | fresh p x => simp only [step, num_upd _ a p _ n b, c]
  | assign p q => simp only [step, num_upd _ a p _ n b.1, c]
  | clear p => simp only [step, num_upd _ a p _ n b, c]; simp [one]
  | look q => exact c
  | move p q =>
    have e : q ≠ p := fun e => b.2.2 e.symm
    simp only [step, num_upd _ a q _ n b.2.1, num_upd _ a p _ n b.1, c]
    simp [upd, e, one]
    omega

/-- q gets another value before anybody reads it -/
def Dead (q : Nat) : List Op → Prop
  | [] => True
  | .fresh p _ :: l | .clear p :: l => p = q ∨ Dead q l
  | .assign p r :: l => r ≠ q ∧ (p = q ∨ Dead q l)
  | .move p r :: l => r ≠ q ∧ (p = q ∨ Dead q l)
  | .look r :: l => r ≠ q ∧ Dead q l

theorem equal (l : List Op) : ∀ s t : State, s.val = t.val → out s l = out t l := by
  induction l with
  | nil => intros; rfl
  | cons o l ih =>
    intro s t e
    have h : (step s o).2 = (step t o).2 ∧ (step s o).1.val = (step t o).1.val := by cases o <;> simp [step, e]
    simp only [out, h.1, ih _ _ h.2]

theorem dead (q : Nat) (l : List Op) : ∀ s t : State, (∀ p, p ≠ q → s.val p = t.val p) → Dead q l → out s l = out t l := by
  induction l with
  | nil => intros; rfl
  | cons o l ih =>
    intro s t e d
    have put (p : Nat) (x : Option Nat) : ∀ r, r ≠ q → upd s.val p x r = upd t.val p x r := by
      intro r h
      by_cases c : r = p <;> simp [upd, c]
      exact e r h
    have all (x : Option Nat) : upd s.val q x = upd t.val q x := by
      funext r
      by_cases c : r = q <;> simp [upd, c]
      exact e r c
    cases o with
    | fresh p a =>
      simp only [out, step, List.nil_append]
      rcases d with c | d
      · subst c; exact equal l _ _ (all (some a))
      · exact ih _ _ (put p (some a)) d
    | clear p =>
      simp only [out, step, List.nil_append]
      rcases d with c | d
      · subst c; exact equal l _ _ (all none)
      · exact ih _ _ (put p none) d
    | assign p r =>
      obtain ⟨h, d⟩ := d
      simp only [out, step, e r h, List.nil_append]
      rcases d with c | d
      · subst c; exact equal l _ _ (all (t.val r))
      · exact ih _ _ (put p (t.val r)) d
    | move p r =>
      obtain ⟨h, d⟩ := d
      simp only [out, step, e r h, List.nil_append]
      rcases d with c | d
      · subst c; exact equal l _ _ (by show upd (upd s.val p (t.val r)) r none = _; rw [all])
      · refine ih _ _ ?_ d
        intro x k
        have := put p (t.val r) x k
        by_cases c : x = r <;> simp only [upd, c, if_true, if_false] at this ⊢
        exact this
    | look r =>
      simp only [out, step, e r d.1]
      exact congrArg _ (ih s t e d.2)

theorem hand (s : State) (p q : Nat) (l : List Op) (h : p ≠ q) (d : Dead q l) : out s (.move p q :: l) = out s (.assign p q :: l) := by
  simp only [out, step, List.nil_append]
  refine dead q l _ _ ?_ d
  intro r k
  simp [upd, k]

def Statement : Prop :=
  (∀ (n : Nat) (s : State) (o : Op), Below n o → Right n s → Right n (step s o).1) ∧
  ∀ (s : State) (p q : Nat) (l : List Op), p ≠ q → Dead q l → out s (.move p q :: l) = out s (.assign p q :: l)

theorem proof : Statement := ⟨fun _ _ o b r => right o b r, hand⟩

end Hand

abbrev Statement := Hand.Statement
theorem proof : Statement := Hand.proof

open Hand in
/-- The premises can be met: a reference is handed on, and then looked at -/
theorem possible : ∃ (n : Nat) (s : State) (p q : Nat) (l : List Op), Below n (.move p q) ∧ Right n s ∧ p ≠ q ∧ Dead q l ∧ s.val q = some 5 ∧ .look p ∈ l := by
  refine ⟨3, ⟨fun x => if x = 1 then some 5 else none, fun a => if a = 5 then 1 else 0⟩, 0, 1, [.look 0], ?_, ?_, ?_, ?_, ?_, ?_⟩
  · simp [Below]
  · intro a
    by_cases h : a = 5
    · subst h; simp [num, one]
    · simp [num, one, h, Ne.symm h]
  all_goals simp [Dead]
