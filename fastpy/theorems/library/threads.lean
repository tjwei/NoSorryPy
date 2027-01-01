/- When may a call run while other threads run Python, that is without the GIL?

   `once`      if nothing that the call touches is written by another thread meanwhile, and nothing that it writes is read by one, then whatever the mix of the
               steps, the memory is the same as if the whole call had happened in one moment: before everything that the others did, or after it.  That is what
               holding the GIL gives.
   `unseen`    how to know it for what the call has made itself: an object whose address the call has put nowhere but into such objects is known to nobody else.
   `enough`, `stays`   the small check of what the compiler has found in a function (fastpy/theorems/threads.py) gives both.

   What a place in memory can be, for the call:
     own       made by this call, and its address was not given away.  It may be read and written.
     fixed     nobody writes it while the call runs: it never changes, or whoever could change it waits.  It may be read.
     common    anything else, also the count of the references to an object that others can see.  It may not be touched. -/
namespace Threads

abbrev Mem := Nat → Int

structure Step where
  reads : Nat → Prop
  writes : Nat → Prop
  run : Mem → Mem

/-- A step changes only what it writes, and what it writes there depends only on what it reads. -/
structure Honest (s : Step) : Prop where
  keeps : ∀ m a, ¬ s.writes a → s.run m a = m a
  same : ∀ m m' a, s.writes a → (∀ b, s.reads b → m b = m' b) → s.run m a = s.run m' a

/-- steps in the order in which they happen: true for those of the call, false for those of all other threads -/
abbrev Mix := List (Bool × Step)

def exec : Mix → Mem → Mem
  | [], m => m
  | (_, s) :: l, m => exec l (s.run m)

def of (who : Bool) (l : Mix) : Mix := l.filter (·.1 == who)

/-- What one side writes, the other one does not touch. -/
def Alone (l : Mix) : Prop :=
  ∀ who s s' a, (who, s) ∈ l → (!who, s') ∈ l → s.writes a → ¬ (s'.reads a ∨ s'.writes a)

theorem exec_append (l l' : Mix) (m : Mem) : exec (l ++ l') m = exec l' (exec l m) := by
  induction l generalizing m with
  | nil => rfl
  | cons p l ih => obtain ⟨_, s⟩ := p; exact ih (s.run m)

/-- Two steps that do not touch what the other one writes may change places. -/
theorem swap (s t : Step) (hs : Honest s) (ht : Honest t) (st : ∀ a, s.writes a → ¬ (t.reads a ∨ t.writes a)) (ts : ∀ a, t.writes a → ¬ (s.reads a ∨ s.writes a)) (m : Mem) :
    t.run (s.run m) = s.run (t.run m) := by
  funext a
  by_cases w : s.writes a
  · have nt : ¬ t.writes a := fun x => st a w (.inr x)
    rw [ht.keeps _ a nt]
    exact hs.same m (t.run m) a w fun b r => (ht.keeps m b fun x => ts b x (.inl r)).symm
  · rw [hs.keeps _ a w]
    by_cases x : t.writes a
    · exact ht.same (s.run m) m a x fun b r => hs.keeps m b fun y => st b y (.inl r)
    · rw [ht.keeps _ a x, ht.keeps _ a x, hs.keeps _ a w]

/-- One step of one side goes to the other end of what the other side does. -/
theorem through (s : Step) (who : Bool) (l : Mix) (hs : Honest s) (h : ∀ p ∈ l, Honest p.2)
    (a : ∀ t, (!who, t) ∈ l → (∀ a, s.writes a → ¬ (t.reads a ∨ t.writes a)) ∧ (∀ a, t.writes a → ¬ (s.reads a ∨ s.writes a))) (m : Mem) :
    exec (of (!who) l) (s.run m) = s.run (exec (of (!who) l) m) := by
  induction l generalizing m with
  | nil => rfl
  | cons p l ih =>
    obtain ⟨w, t⟩ := p
    have rest := ih (fun p q => h p (by simp [q])) (fun t q => a t (by simp [q]))
    by_cases c : w = !who
    · subst c
      have e : of (!who) ((!who, t) :: l) = (!who, t) :: of (!who) l := by simp [of]
      obtain ⟨x, y⟩ := a t (by simp)
      rw [e, exec, exec, swap s t hs (h (!who, t) (by simp)) x y, rest]
    · have e : of (!who) ((w, t) :: l) = of (!who) l := by simp [of, c]
      rw [e, rest]

/-- Every mix is the same as all steps of one side, and then all of the other one: whichever side that is. -/
theorem moment (l : Mix) (h : ∀ p ∈ l, Honest p.2) (a : Alone l) (who : Bool) (m : Mem) : exec l m = exec (of who l ++ of (!who) l) m := by
  induction l generalizing m with
  | nil => rfl
  | cons p l ih =>
    obtain ⟨w, s⟩ := p
    have hl := fun p q => h p (List.mem_cons_of_mem _ q)
    have rest := ih hl (fun w s s' b x y => a w s s' b (List.mem_cons_of_mem _ x) (List.mem_cons_of_mem _ y)) (s.run m)
    rw [exec, rest]
    by_cases c : w = who
    · subst c
      simp [of, exec]
    · have cw : w = !who := by cases w <;> cases who <;> simp_all
      subst cw
      have e1 : of who ((!who, s) :: l) = of who l := by simp [of]
      have e2 : of (!who) ((!who, s) :: l) = (!who, s) :: of (!who) l := by simp [of]
      rw [e1, e2, exec_append, exec_append, exec]
      have t := through s (!who) l (h (!who, s) (by simp)) hl (fun t q =>
        ⟨fun b x => a (!who) s t b (by simp) (List.mem_cons_of_mem _ q) x,
         fun b x => a (!(!who)) t s b (List.mem_cons_of_mem _ q) (by simp) x⟩) m
      simp only [Bool.not_not] at t
      rw [t]

/- Who knows the address of what -/

structure World where
  knows : Bool → Nat → Prop                          -- this side has the address in a variable
  holds : Nat → Nat → Prop                           -- an object holds the address of another one

inductive Act where
  | make (who : Bool) (a : Nat)                      -- a new object
  | get (who : Bool) (p q : Nat)                     -- reads q out of p
  | put (who : Bool) (p q : Nat)                     -- writes q into p

/-- What can happen: nobody uses an address that they do not know; a new object is new. -/
def Act.can (w : World) : Act → Prop
  | .make _ a => (∀ x, ¬ w.knows x a) ∧ ∀ p, ¬ w.holds p a ∧ ¬ w.holds a p
  | .get who p q => w.knows who p ∧ w.holds p q
  | .put who p q => w.knows who p ∧ w.knows who q

def Act.go (w : World) : Act → World
  | .make who a => { w with knows := fun x b => w.knows x b ∨ (x = who ∧ b = a) }
  | .get who _ q => { w with knows := fun x b => w.knows x b ∨ (x = who ∧ b = q) }
  | .put _ p q => { w with holds := fun x b => w.holds x b ∨ (x = p ∧ b = q) }

inductive Run : World → List Act → World → Prop where
  | nil : Run w [] w
  | cons {a : Act} {w : World} {l : List Act} {w' : World} : a.can w → Run (a.go w) l w' → Run w (a :: l) w'

/-- V: what the call makes and keeps to itself.  Others make none of these, and the call puts none of them into anything else. -/
def Keeps (V : Nat → Prop) : Act → Prop
  | .make who a => V a → who = true
  | .get .. => True
  | .put who p q => who = true → V q → V p

def Hidden (V : Nat → Prop) (w : World) : Prop := (∀ v, V v → ¬ w.knows false v) ∧ ∀ p v, V v → w.holds p v → V p

theorem unseen (V : Nat → Prop) (w w' : World) (l : List Act) (start : Hidden V w) (k : ∀ a ∈ l, Keeps V a) (run : Run w l w') : Hidden V w' := by
  induction run with
  | nil => exact start
  | @cons a w l w' can _ ih =>
    refine ih ?_ (fun b h => k b (by simp [h]))
    obtain ⟨h1, h2⟩ := start
    have ka := k a (by simp)
    cases a with
    | make who a =>
      refine ⟨fun v hv x => ?_, h2⟩
      rcases x with x | ⟨x, y⟩
      · exact h1 v hv x
      · subst y; have := ka hv; rw [this] at x; cases x
    | get who p q =>
      refine ⟨fun v hv x => ?_, h2⟩
      rcases x with x | ⟨x, y⟩
      · exact h1 v hv x
      · subst y; subst x; exact h1 p (h2 p v hv can.2) can.1
    | put who p q =>
      refine ⟨h1, fun x v hv y => ?_⟩
      rcases y with y | ⟨y, z⟩
      · exact h2 x v hv y
      · subst y; subst z
        cases who with
        | true => exact ka rfl hv
        | false => exact absurd can.2 (h1 v hv)

/- What the compiler has found in a function and in all that it calls -/

inductive Place where
  | own | fixed | common
deriving DecidableEq

structure Access where
  write : Bool
  place : Place
deriving DecidableEq

def fine (l : List Access) : Bool :=
  l.all fun x => match x.place with
    | .own => true
    | .fixed => !x.write
    | .common => false

/-- The call does no more than the accesses say; `is p a`: the address a is a place of the kind p. -/
def Does (l : List Access) (is : Place → Nat → Prop) (m : Mix) : Prop :=
  ∀ s, (true, s) ∈ m → ∀ a, (s.writes a → ∃ x ∈ l, x.write = true ∧ is x.place a) ∧ (s.reads a → ∃ x ∈ l, is x.place a)

/-- The others: they do not touch what is `own`, and do not write what is `fixed`. -/
def Others (is : Place → Nat → Prop) (m : Mix) : Prop :=
  ∀ s, (false, s) ∈ m → ∀ a, (is .own a → ¬ (s.reads a ∨ s.writes a)) ∧ (is .fixed a → ¬ s.writes a)

/-- As if the call had happened in one moment, at the start or at the end -/
def Safe (l : List Access) : Prop :=
  ∀ is m, (∀ p ∈ m, Honest p.2) → Does l is m → Others is m → ∀ s,
    exec m s = exec (of true m ++ of false m) s ∧ exec m s = exec (of false m ++ of true m) s

theorem enough (l : List Access) (ok : fine l = true) : Safe l := by
  intro is m h d o s
  have ok := List.all_eq_true.mp ok
  have a : Alone m := by
    intro who t t' a ht ht' w x
    cases who with
    | true =>
      obtain ⟨y, yl, yw, yp⟩ := (d t ht a).1 w
      have := ok y yl
      cases e : y.place <;> simp only [e, yw, Bool.not_true, Bool.false_eq_true] at this
      exact ((o t' ht' a).1 (e ▸ yp)) x
    | false =>
      have : ∃ y ∈ l, is y.place a := by
        rcases x with x | x
        · exact (d t' ht' a).2 x
        · obtain ⟨y, yl, _, yp⟩ := (d t' ht' a).1 x
          exact ⟨y, yl, yp⟩
      obtain ⟨y, yl, yp⟩ := this
      have := ok y yl
      cases e : y.place with
      | own => exact ((o t ht a).1 (e ▸ yp)) (.inr w)
      | fixed => exact ((o t ht a).2 (e ▸ yp)) w
      | common => simp [e] at this
  exact ⟨moment m h a true s, moment m h a false s⟩

/-- Where the program of the call puts the address of an object: an object of the kind `into` gets one of the kind `what`. -/
structure Put where
  into : Place
  what : Place
deriving DecidableEq

def kept (l : List Put) : Bool := l.all fun x => x.what != .own || x.into == .own

/-- The call puts addresses only where the list says; V are the objects that it makes. -/
def Puts (l : List Put) (V : Nat → Prop) (acts : List Act) : Prop :=
  (∀ p q, .put true p q ∈ acts → ∃ x ∈ l, (V q → x.what = .own) ∧ (x.into = .own → V p)) ∧ ∀ a, .make false a ∈ acts → ¬ V a

/-- What the call makes stays its own: nobody else can come to know it. -/
def Private (l : List Put) : Prop :=
  ∀ V w w' acts, Hidden V w → Puts l V acts → Run w acts w' → Hidden V w'

theorem stays (l : List Put) (ok : kept l = true) : Private l := by
  intro V w w' acts h p run
  refine unseen V w w' acts h ?_ run
  intro a ha
  cases a with
  | make who a =>
    intro hv
    cases who with
    | true => rfl
    | false => exact absurd hv (p.2 a ha)
  | get => trivial
  | put who q r =>
    intro e hv
    subst e
    obtain ⟨x, xl, x1, x2⟩ := p.1 q r ha
    have := List.all_eq_true.mp ok x xl
    simp only [x1 hv, bne_self_eq_false, Bool.false_or, beq_iff_eq] at this
    exact x2 this

def Statement : Prop := (∀ l, fine l = true → Safe l) ∧ ∀ l, kept l = true → Private l

theorem proof : Statement := ⟨enough, stays⟩

end Threads

abbrev Statement := Threads.Statement
theorem proof : Statement := Threads.proof
