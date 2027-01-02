/- When may a call run while other threads run Python, that is without the GIL?

   `once`      if nothing that the call touches is written by another thread meanwhile, and nothing that it writes is read by one, then whatever the mix of the
               steps, the memory is the same as if the whole call had happened in one moment: before everything that the others did, or after it.  That is what
               holding the GIL gives.
   `unseen`    how to know it for what the call has made itself: an object whose address the call has put nowhere but into such objects is known to nobody else.
   `copied`    what the call is given, others can see and change.  If the call only reads it, a copy is made in one moment, with the GIL, and the call reads the copy:
               then everything is as if the whole call had happened in that moment.  The others may write what was copied as they like.
   `enough`, `stays`, `taken`   the small check of what the compiler has found in a function (fastpy/theorems/threads.py) gives all three.

   What a place in memory can be, for the call:
     own       made by this call, and its address was not given away.  It may be read and written.
     fixed     nobody writes it while the call runs: it never changes, or whoever could change it waits.  It may be read.
     given     others may read and write it, and there is a copy for this call.  It may be read, which means that the copy is read.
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

/- A copy of what the call is given.  g: these places; c: where the copy of each of them is -/

/-- what memory looks like for somebody who finds the copy where the original is -/
def view (g : Nat → Bool) (c : Nat → Nat) (m : Mem) : Mem := fun a => if g a then m (c a) else m a

def IsCopy (g : Nat → Bool) (c : Nat → Nat) (a : Nat) : Prop := ∃ b, g b = true ∧ a = c b

open Classical in
/-- The same step, but it reads the copy. -/
noncomputable def Step.instead (g : Nat → Bool) (c : Nat → Nat) (s : Step) : Step where
  reads a := (∃ b, g b = true ∧ s.reads b ∧ a = c b) ∨ (g a = false ∧ s.reads a)
  writes := s.writes
  run m := fun a => if s.writes a then s.run (view g c m) a else m a

open Classical in
/-- The step that makes the copy -/
noncomputable def take (g : Nat → Bool) (c : Nat → Nat) : Step where
  reads a := g a = true
  writes := IsCopy g c
  run m := fun a => if h : IsCopy g c a then m h.choose else m a

open Classical in
theorem Step.instead_honest (g : Nat → Bool) (c : Nat → Nat) (s : Step) (h : Honest s) : Honest (s.instead g c) where
  keeps m a w := ite_eq_right w
  same m m' a w r := by
    show (if s.writes a then _ else _) = (if s.writes a then _ else _)
    have w : s.writes a := w
    rw [ite_eq_left w, ite_eq_left w]
    refine h.same _ _ a w fun b rb => ?_
    unfold view
    by_cases e : g b = true
    · rw [ite_eq_left e, ite_eq_left e]; exact r _ (.inl ⟨b, e, rb, rfl⟩)
    · rw [ite_eq_right e, ite_eq_right e]; exact r _ (.inr ⟨by simpa using e, rb⟩)

def steps (who : Bool) (l : List Step) : Mix := l.map (who, ·)

/-- m is what the call finds, m' what it would find without a copy -/
def Alike (g : Nat → Bool) (c : Nat → Nat) (m m' : Mem) : Prop := (∀ a, ¬ IsCopy g c a → m a = m' a) ∧ ∀ b, g b = true → m (c b) = m' b

open Classical in
theorem body_alike (g : Nat → Bool) (c : Nat → Nat) (body : List Step) (h : ∀ s ∈ body, Honest s) (w : ∀ s ∈ body, ∀ a, g a = true → ¬ s.writes a)
    (n : ∀ s ∈ body, ∀ a, IsCopy g c a → ¬ (s.reads a ∨ s.writes a)) (m m' : Mem) (e : Alike g c m m') :
    Alike g c (exec (steps true (body.map (·.instead g c))) m) (exec (steps true body) m') := by
  induction body generalizing m m' with
  | nil => exact e
  | cons s l ih =>
    refine ih (fun t x => h t (by simp [x])) (fun t x => w t (by simp [x])) (fun t x => n t (by simp [x])) _ _ ?_
    have hs := h s (by simp)
    have ns := n s (by simp)
    refine ⟨fun a na => ?_, fun b gb => ?_⟩
    · show (if s.writes a then _ else _) = _
      by_cases x : s.writes a
      · rw [ite_eq_left x]
        refine hs.same _ _ a x fun b rb => ?_
        unfold view
        by_cases y : g b = true
        · rw [ite_eq_left y]; exact e.2 b y
        · rw [ite_eq_right y]; exact e.1 b fun z => ns b z (.inl rb)
      · rw [ite_eq_right x, hs.keeps _ a x]; exact e.1 a na
    · show (if s.writes (c b) then _ else _) = _
      rw [ite_eq_right fun x => ns (c b) ⟨b, gb, rfl⟩ (.inr x), hs.keeps _ b (w s (by simp) b gb)]
      exact e.2 b gb

theorem others_alike (g : Nat → Bool) (c : Nat → Nat) (l : Mix) (h : ∀ p ∈ l, Honest p.2) (n : ∀ p ∈ l, ∀ a, IsCopy g c a → ¬ (p.2.reads a ∨ p.2.writes a))
    (m m' : Mem) (e : ∀ a, ¬ IsCopy g c a → m a = m' a) : ∀ a, ¬ IsCopy g c a → exec l m a = exec l m' a := by
  induction l generalizing m m' with
  | nil => exact e
  | cons p l ih =>
    refine ih (fun q x => h q (by simp [x])) (fun q x => n q (by simp [x])) _ _ fun a na => ?_
    have hp := h p (by simp)
    by_cases x : p.2.writes a
    · exact hp.same _ _ a x fun b rb => e b fun z => n p (by simp) b z (.inl rb)
    · rw [hp.keeps _ a x, hp.keeps _ a x]; exact e a na

open Classical in
/-- before: what happened until the copy is made; after: what happens then, the steps of the call (`body`, which read the copy) among those of the others.
    It is as if the whole call, with the original, had happened when the copy was made.  Nobody but the call ever looks at the copy. -/
theorem copied (g : Nat → Bool) (c : Nat → Nat) (one : ∀ a b, g a = true → g b = true → c a = c b → a = b)
    (before after : Mix) (body : List Step) (is : of true after = steps true (body.map (·.instead g c)))
    (hb : ∀ s ∈ body, Honest s) (ho : ∀ s, (false, s) ∈ after → Honest s)
    (w : ∀ s ∈ body, ∀ a, g a = true → ¬ s.writes a) (n : ∀ s ∈ body, ∀ a, IsCopy g c a → ¬ (s.reads a ∨ s.writes a))
    (no : ∀ s, (false, s) ∈ after → ∀ a, IsCopy g c a → ¬ (s.reads a ∨ s.writes a))
    (alone : ∀ s ∈ body, ∀ t, (false, t) ∈ after → ∀ a, (s.writes a → ¬ (t.reads a ∨ t.writes a)) ∧ (t.writes a → g a = false → ¬ (s.reads a ∨ s.writes a))) (m : Mem) :
    ∀ a, ¬ IsCopy g c a → exec (before ++ (true, take g c) :: after) m a = exec (before ++ steps true body ++ of false after) m a := by
  have mine : ∀ s, (true, s) ∈ after → ∃ t ∈ body, s = t.instead g c := by
    intro s hs
    have x : (true, s) ∈ of true after := by simp [of, hs]
    rw [is] at x
    simp only [steps, List.mem_map] at x
    obtain ⟨_, ⟨t, ht, rfl⟩, e⟩ := x
    exact ⟨t, ht, (Prod.mk.inj e).2.symm⟩
  have honest : ∀ p ∈ after, Honest p.2 := by
    rintro ⟨who, s⟩ hp
    cases who with
    | false => exact ho s hp
    | true => obtain ⟨t, ht, rfl⟩ := mine s hp; exact t.instead_honest g c (hb t ht)
  have al : Alone after := by
    intro who s s' a hs hs' x y
    cases who with
    | true =>
      obtain ⟨t, ht, rfl⟩ := mine s hs
      exact (alone t ht s' hs' a).1 x y
    | false =>
      obtain ⟨t, ht, rfl⟩ := mine s' hs'
      rcases y with (⟨b, gb, _, e⟩ | ⟨ga, r⟩) | wr
      · exact no s hs a ⟨b, gb, e⟩ (.inr x)
      · exact (alone t ht s hs a).2 x ga (.inl r)
      · by_cases ga : g a = true
        · exact w t ht a ga wr
        · exact (alone t ht s hs a).2 x (by simpa using ga) (.inr wr)
  intro a na
  rw [exec_append, exec, moment after honest al true, is, exec_append, exec_append, exec_append]
  refine others_alike g c (of false after) (fun p x => honest p (List.mem_filter.mp x).1) ?_ _ _ ?_ a na
  · rintro ⟨who, s⟩ x
    have y := List.mem_filter.mp x
    have : who = false := by simpa using y.2
    subst this
    exact no s y.1
  · refine (body_alike g c body hb w n _ _ ⟨fun b nb => ?_, fun b gb => ?_⟩).1
    · exact dite_eq_right nb
    · have x : IsCopy g c (c b) := ⟨b, gb, rfl⟩
      show (if h : IsCopy g c (c b) then _ else _) = _
      rw [dite_eq_left x, ← one b x.choose gb x.choose_spec.1 x.choose_spec.2]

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
  | own | fixed | given | common
deriving DecidableEq

structure Access where
  write : Bool
  place : Place
deriving DecidableEq

def fine (l : List Access) : Bool :=
  l.all fun x => match x.place with
    | .own => true
    | .fixed => !x.write
    | .given => false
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
      | given => simp [e] at this
      | common => simp [e] at this
  exact ⟨moment m h a true s, moment m h a false s⟩

/-- As `fine`, for a call that gets a copy of what it is given -/
def reads (l : List Access) : Bool :=
  l.all fun x => match x.place with
    | .own => true
    | .fixed => !x.write
    | .given => !x.write
    | .common => false

/-- As if the call had happened in the moment when the copy was made: everywhere but in the copy itself, memory is the same.  g: what was copied. -/
def Taken (l : List Access) : Prop :=
  ∀ (is : Place → Nat → Prop) (g : Nat → Bool) (c : Nat → Nat) (before after : Mix) (body : List Step),
    (∀ a, is .given a ↔ g a = true) → (∀ a b, g a = true → g b = true → c a = c b → a = b) →
    (∀ a, g a = true → ¬ is .own a ∧ ¬ is .fixed a) →                                    -- a place is of one kind
    of true after = steps true (body.map (·.instead g c)) → (∀ s ∈ body, Honest s) → (∀ s, (false, s) ∈ after → Honest s) →
    Does l is (steps true body) → Others is after →
    (∀ s ∈ body, ∀ a, IsCopy g c a → ¬ (s.reads a ∨ s.writes a)) → (∀ s, (false, s) ∈ after → ∀ a, IsCopy g c a → ¬ (s.reads a ∨ s.writes a)) →
    ∀ m a, ¬ IsCopy g c a → exec (before ++ (true, take g c) :: after) m a = exec (before ++ steps true body ++ of false after) m a

theorem taken (l : List Access) (ok : reads l = true) : Taken l := by
  intro is g c before after body ig one kinds b hb ho d o n no m
  have ok := List.all_eq_true.mp ok
  have mem : ∀ s ∈ body, (true, s) ∈ steps true body := fun s h => List.mem_map.mpr ⟨s, h, rfl⟩
  have writes : ∀ s ∈ body, ∀ a, s.writes a → is .own a := by
    intro s h a w
    obtain ⟨y, yl, yw, yp⟩ := (d s (mem s h) a).1 w
    have := ok y yl
    cases e : y.place <;> simp only [e, yw, Bool.not_true, Bool.false_eq_true] at this
    exact e ▸ yp
  refine copied g c one before after body b hb ho (fun s h a ga w => (kinds a ga).1 (writes s h a w)) n no (fun s h t ht a => ⟨fun w => (o t ht a).1 (writes s h a w), fun w ga x => ?_⟩) m
  rcases x with x | x
  · obtain ⟨y, yl, yp⟩ := (d s (mem s h) a).2 x
    have := ok y yl
    cases e : y.place with
    | own => exact (o t ht a).1 (e ▸ yp) (.inr w)
    | fixed => exact (o t ht a).2 (e ▸ yp) w
    | given => have := (ig a).1 (e ▸ yp); simp [this] at ga
    | common => simp [e] at this
  · exact (o t ht a).1 (writes s h a x) (.inr w)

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

def Statement : Prop := (∀ l, fine l = true → Safe l) ∧ (∀ l, kept l = true → Private l) ∧ ∀ l, reads l = true → Taken l

theorem proof : Statement := ⟨enough, stays, taken⟩

end Threads

abbrev Statement := Threads.Statement
theorem proof : Statement := Threads.proof

open Threads in
/-- The premises can be met.  One side writes to what is its own and reads what never changes, which the other one reads too; an object that only this side
knows is changed; an item that was given is read while the other side changes it -/
theorem possible :
    (∃ (l : List Access) (is : Place → Nat → Prop) (m : Mix), fine l = true ∧ (∀ p ∈ m, Honest p.2) ∧ Does l is m ∧ Others is m ∧
      (∃ s, (true, s) ∈ m ∧ s.writes 0 ∧ s.reads 1) ∧ ∃ s, (false, s) ∈ m ∧ s.writes 2 ∧ s.reads 1) ∧
    (∃ (l : List Put) (V : Nat → Prop) (w w' : World) (acts : List Act), kept l = true ∧ Hidden V w ∧ Puts l V acts ∧ Run w acts w' ∧ V 1 ∧ w'.holds 1 1) ∧
    ∃ (l : List Access) (is : Place → Nat → Prop) (g : Nat → Bool) (c : Nat → Nat) (after : Mix) (body : List Step),
      reads l = true ∧ (∀ a, is .given a ↔ g a = true) ∧ (∀ a b, g a = true → g b = true → c a = c b → a = b) ∧
      (∀ a, g a = true → ¬ is .own a ∧ ¬ is .fixed a) ∧ of true after = steps true (body.map (·.instead g c)) ∧ (∀ s ∈ body, Honest s) ∧
      (∀ s, (false, s) ∈ after → Honest s) ∧ Does l is (steps true body) ∧ Others is after ∧ (∀ s ∈ body, ∀ a, IsCopy g c a → ¬ (s.reads a ∨ s.writes a)) ∧
      (∀ s, (false, s) ∈ after → ∀ a, IsCopy g c a → ¬ (s.reads a ∨ s.writes a)) ∧ (∃ s ∈ body, s.reads 3 ∧ s.writes 0) ∧ ∃ s, (false, s) ∈ after ∧ s.writes 3 := by
  let st : Nat → Nat → Step := fun r w => ⟨(· = r), (· = w), fun m a => if a = w then m r else m a⟩          -- m[w] = m[r]
  have good : ∀ r w, Honest (st r w) := fun r w =>
    ⟨fun m a h => by simp only [st] at h ⊢; simp [h], fun m m' a h e => by simp only [st] at h e ⊢; simp [h, e r rfl]⟩
  refine ⟨⟨[⟨true, .own⟩, ⟨false, .fixed⟩], fun p a => (p = .own ∧ a = 0) ∨ (p = .fixed ∧ a = 1), [(true, st 1 0), (false, st 1 2)], rfl, ?_, ?_, ?_, ?_, ?_⟩,
    ⟨[⟨.own, .own⟩], (· = 1), ⟨fun who a => who = true ∧ a = 1, fun _ _ => False⟩, _, [.put true 1 1], rfl, ?_, ?_, .cons ⟨⟨rfl, rfl⟩, rfl, rfl⟩ .nil, rfl, .inr ⟨rfl, rfl⟩⟩,
    [⟨true, .own⟩, ⟨false, .given⟩], fun p a => (p = .own ∧ a = 0) ∨ (p = .given ∧ a = 3), (· == 3), fun _ => 4,
    steps true ([st 3 0].map (·.instead (· == 3) fun _ => 4)) ++ [(false, st 2 3)], [st 3 0], rfl, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · intro p hp; simp at hp; rcases hp with rfl | rfl <;> exact good _ _
  · intro s h a
    simp at h
    subst h
    exact ⟨fun h => ⟨_, .head _, rfl, .inl ⟨rfl, h⟩⟩, fun h => ⟨_, .tail _ (.head _), .inr ⟨rfl, h⟩⟩⟩
  · intro s h a
    simp at h
    subst h
    simp only [st]
    constructor <;> intro h <;> simp at h <;> subst h <;> simp
  · exact ⟨_, .head _, rfl, rfl⟩
  · exact ⟨_, .tail _ (.head _), rfl, rfl⟩
  · exact ⟨fun v _ h => by simp at h, fun p v _ h => h.elim⟩
  · refine ⟨fun p q h => ?_, fun a h => by simp at h⟩
    simp at h
    exact ⟨_, .head _, fun _ => rfl, fun _ => h.1⟩
  · intro a; simp
  · intro a b ha hb _; simp at ha hb; rw [ha, hb]
  · intro a h; simp at h; subst h; simp
  · simp [of, steps]
  · intro s h; simp at h; subst h; exact good _ _
  · intro s h; simp [steps] at h; subst h; exact good _ _
  · intro s h a
    simp [steps] at h
    subst h
    exact ⟨fun h => ⟨_, .head _, rfl, .inl ⟨rfl, h⟩⟩, fun h => ⟨_, .tail _ (.head _), .inr ⟨rfl, h⟩⟩⟩
  · intro s h a
    simp [steps] at h
    subst h
    simp only [st]
    constructor <;> intro h <;> simp at h
    subst h; simp
  · intro s h a ⟨b, _, e⟩
    simp at h
    subst h; subst e
    simp [st]
  · intro s h a ⟨b, _, e⟩
    simp [steps] at h
    subst h; subst e
    simp [st]
  · exact ⟨_, .head _, rfl, rfl⟩
  · exact ⟨st 2 3, by simp, rfl⟩
