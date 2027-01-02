/- Iterations that do not touch what another one writes may run at the same time.

   A step belongs to an iteration, looks at some places in memory and changes some.  Threads mix the steps of different iterations in any way, but keep the
   order inside of each.  `proof`: if no iteration writes a place that another one reads or writes, then the memory is the same at the end for every such mix, so
   also the same as for one iteration after the other.  `loop`: a small check of what the body of a loop touches is enough for that.  And a sum may be added up
   in parts.  (fastpy/core/parallel.py) -/
namespace Parallel

abbrev Mem := Nat → Int

structure Step where
  reads : Nat → Prop
  writes : Nat → Prop
  run : Mem → Mem

/-- A step changes only what it writes, and what it writes there depends only on what it reads. -/
structure Honest (s : Step) : Prop where
  keeps : ∀ m a, ¬ s.writes a → s.run m a = m a
  same : ∀ m m' a, s.writes a → (∀ b, s.reads b → m b = m' b) → s.run m a = s.run m' a

/-- steps of iterations, in the order in which they happen -/
abbrev Mix := List (Nat × Step)

def exec : Mix → Mem → Mem
  | [], m => m
  | (_, s) :: l, m => exec l (s.run m)

/-- what the iteration i does -/
def mine (i : Nat) (l : Mix) : Mix := l.filter (·.1 == i)

def Touches (l : Mix) (i a : Nat) : Prop := ∃ s, (i, s) ∈ l ∧ (s.reads a ∨ s.writes a)
def Writes (l : Mix) (i a : Nat) : Prop := ∃ s, (i, s) ∈ l ∧ s.writes a

def Independent (l : Mix) : Prop := ∀ i j a, i ≠ j → Writes l i a → ¬ Touches l j a

/-- Where the iteration i looks or writes, only its own steps count. -/
theorem own (i : Nat) (T : Nat → Prop) (l : Mix) (h : ∀ p ∈ l, Honest p.2) (hr : ∀ s, (i, s) ∈ l → ∀ a, s.reads a → T a)
    (hw : ∀ j s, j ≠ i → (j, s) ∈ l → ∀ a, s.writes a → ¬ T a) (m m' : Mem) (e : ∀ a, T a → m a = m' a) :
    ∀ a, T a → exec l m a = exec (mine i l) m' a := by
  induction l generalizing m m' with
  | nil => simpa [exec, mine] using e
  | cons p l ih =>
    obtain ⟨j, s⟩ := p
    have hs := h (j, s) (by simp)
    by_cases c : j = i
    · subst c
      have : mine j ((j, s) :: l) = (j, s) :: mine j l := by simp [mine]
      rw [this]
      refine ih (fun p q => h p (by simp [q])) (fun s q => hr s (by simp [q])) (fun k s c q => hw k s c (by simp [q])) _ _ ?_
      intro a ta
      by_cases w : s.writes a
      · exact hs.same m m' a w fun b rb => e b (hr s (by simp) b rb)
      · rw [hs.keeps m a w, hs.keeps m' a w]; exact e a ta
    · have : mine i ((j, s) :: l) = mine i l := by simp [mine, c]
      rw [this]
      refine ih (fun p q => h p (by simp [q])) (fun s q => hr s (by simp [q])) (fun k s c q => hw k s c (by simp [q])) _ _ ?_
      intro a ta
      have : ¬ s.writes a := fun w => hw j s c (by simp) a w ta
      rw [hs.keeps m a this]; exact e a ta

theorem untouched (l : Mix) (h : ∀ p ∈ l, Honest p.2) (a : Nat) (w : ∀ i, ¬ Writes l i a) (m : Mem) : exec l m a = m a := by
  induction l generalizing m with
  | nil => rfl
  | cons p l ih =>
    obtain ⟨j, s⟩ := p
    rw [exec, ih (fun p q => h p (by simp [q])) (fun i ⟨s, q, r⟩ => w i ⟨s, by simp [q], r⟩)]
    exact (h (j, s) (by simp)).keeps m a fun x => w j ⟨s, by simp, x⟩

theorem mix (l l' : Mix) (h : ∀ p ∈ l, Honest p.2) (h' : ∀ p ∈ l', Honest p.2) (same : ∀ i, mine i l = mine i l') (ind : Independent l) (m : Mem) :
    exec l m = exec l' m := by
  have mem : ∀ i s, (i, s) ∈ l ↔ (i, s) ∈ l' := by
    intro i s
    have : (i, s) ∈ mine i l ↔ (i, s) ∈ mine i l' := by rw [same]
    simpa [mine] using this
  have ind' : ∀ i j a, i ≠ j → Writes l' i a → ¬ Touches l' j a := fun i j a c ⟨s, q, w⟩ ⟨s', q', w'⟩ =>
    ind i j a c ⟨s, (mem i s).mpr q, w⟩ ⟨s', (mem j s').mpr q', w'⟩
  funext a
  by_cases w : ∃ i, Writes l i a
  · obtain ⟨i, w⟩ := w
    have t : Touches l i a := by obtain ⟨s, q, x⟩ := w; exact ⟨s, q, .inr x⟩
    have one := own i (Touches l i) l h (fun s q a r => ⟨s, q, .inl r⟩) (fun j s c q a w t => ind j i a c ⟨s, q, w⟩ t) m m (fun _ _ => rfl) a t
    have two := own i (Touches l' i) l' h' (fun s q a r => ⟨s, q, .inl r⟩) (fun j s c q a w t => ind' j i a c ⟨s, q, w⟩ t) m m (fun _ _ => rfl) a
      (by obtain ⟨s, q, x⟩ := t; exact ⟨s, (mem i s).mp q, x⟩)
    rw [one, two, same]
  · have w1 : ∀ i, ¬ Writes l i a := fun i x => w ⟨i, x⟩
    have w2 : ∀ i, ¬ Writes l' i a := fun i ⟨s, q, x⟩ => w ⟨i, s, (mem i s).mpr q, x⟩
    rw [untouched l h a w1, untouched l' h' a w2]

/- What the compiler finds in the body of a loop: accesses to roots (a list, a buffer, or the rows of a list of lists).  An access of iteration i is to the
   item i + off k (`at` is k), or it can be to any item (none).  `loc r j a`: the address a belongs to the item j of the root r. -/
structure Access where
  write : Bool
  root : Nat
  at_ : Option Nat
deriving DecidableEq

def covers (off : Nat → Int) (loc : Nat → Int → Nat → Prop) (i : Nat) (x : Access) (a : Nat) : Prop :=
  ∃ j, loc x.root j a ∧ ∀ k, x.at_ = some k → j = (i : Int) + off k

/-- Every root that is written is only used at one and the same distance from the number of the iteration. -/
def fine (l : List Access) : Bool :=
  l.all fun w => !w.write || (w.at_.isSome && l.all fun x => x.root != w.root || x.at_ == w.at_)

/-- This is tested when the program runs: an address of an item of a root that is written belongs to no other item, of this root or another one. -/
def Apart (l : List Access) (loc : Nat → Int → Nat → Prop) : Prop :=
  ∀ w ∈ l, w.write = true → ∀ r j j' a, loc w.root j a → loc r j' a → r = w.root ∧ j' = j

/-- The steps do no more than the accesses say. -/
def Does (l : List Access) (off : Nat → Int) (loc : Nat → Int → Nat → Prop) (m : Mix) : Prop :=
  ∀ i s, (i, s) ∈ m → ∀ a, (s.writes a → ∃ x ∈ l, x.write = true ∧ covers off loc i x a) ∧ (s.reads a → ∃ x ∈ l, covers off loc i x a)

theorem independent (l : List Access) (off : Nat → Int) (loc : Nat → Int → Nat → Prop) (m : Mix)
    (ok : fine l = true) (ap : Apart l loc) (d : Does l off loc m) : Independent m := by
  intro i j a ne ⟨s, hs, w⟩ ⟨s', hs', t⟩
  obtain ⟨x, xl, xw, p, px, pe⟩ := (d i s hs a).1 w
  have : ∃ y ∈ l, covers off loc j y a := by
    rcases t with t | t
    · exact (d j s' hs' a).2 t
    · obtain ⟨y, yl, _, c⟩ := (d j s' hs' a).1 t
      exact ⟨y, yl, c⟩
  obtain ⟨y, yl, q, qx, qe⟩ := this
  obtain ⟨re, je⟩ := ap x xl xw _ _ _ _ px qx
  have f := List.all_eq_true.mp ok x xl
  simp only [xw, Bool.not_true, Bool.false_or, Bool.and_eq_true] at f
  obtain ⟨some_, rest⟩ := f
  obtain ⟨k, hk⟩ := Option.isSome_iff_exists.mp some_
  have g := List.all_eq_true.mp rest y yl
  simp only [re, bne_self_eq_false, Bool.false_or, beq_iff_eq] at g
  have e1 := pe k hk
  have e2 := qe k (g.trans hk)
  omega

/-- A loop whose accesses pass the check gives the same for every mix of its iterations. -/
def Loop (l : List Access) : Prop :=
  ∀ off loc, Apart l loc → ∀ m m' : Mix, (∀ p ∈ m, Honest p.2) → (∀ p ∈ m', Honest p.2) → (∀ i, mine i m = mine i m') → Does l off loc m → ∀ s, exec m s = exec m' s

theorem loop (l : List Access) (ok : fine l = true) : Loop l :=
  fun off loc ap m m' h h' same d s => mix m m' h h' same (independent l off loc m ok ap d) s

theorem sums (parts : List (List Int)) : parts.flatten.sum = (parts.map List.sum).sum := by
  induction parts with
  | nil => rfl
  | cons p ps ih => simp [ih]

def Statement : Prop := (∀ l, fine l = true → Loop l) ∧ ∀ parts : List (List Int), parts.flatten.sum = (parts.map List.sum).sum

theorem proof : Statement := ⟨loop, sums⟩

end Parallel

abbrev Statement := Parallel.Statement
theorem proof : Statement := Parallel.proof

open Parallel in
/-- The premises can be met: each iteration writes its own item, in either order -/
theorem possible : ∃ (l : List Access) (off : Nat → Int) (loc : Nat → Int → Nat → Prop) (m m' : Mix), fine l = true ∧ Apart l loc ∧
    (∀ p ∈ m, Honest p.2) ∧ (∀ p ∈ m', Honest p.2) ∧ (∀ i, mine i m = mine i m') ∧ Does l off loc m ∧ m ≠ m' ∧ exec m (fun _ => 0) 1 = 1 := by
  let w : Nat → Step := fun i => ⟨fun _ => False, (· = i), fun m a => if a = i then 1 else m a⟩
  have good : ∀ i, Honest (w i) := fun i => ⟨fun m a h => by simp only [w] at h ⊢; simp [h], fun m m' a h _ => by simp only [w] at h ⊢; simp [h]⟩
  refine ⟨[⟨true, 0, some 0⟩], fun _ => 0, fun r j a => r = 0 ∧ j = (a : Int), [(0, w 0), (1, w 1)], [(1, w 1), (0, w 0)], rfl, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · intro x hx _ r j j' a h h'
    simp only [List.mem_singleton] at hx
    subst hx
    exact ⟨h'.1, by rw [h.2, h'.2]⟩
  · intro p hp; simp at hp; rcases hp with rfl | rfl <;> exact good _
  · intro p hp; simp at hp; rcases hp with rfl | rfl <;> exact good _
  · intro i
    by_cases h0 : i = 0
    · subst h0; simp [mine]
    · by_cases h1 : i = 1
      · subst h1; simp [mine]
      · simp [mine, Ne.symm h0, Ne.symm h1]
  · intro i s h a
    simp only [List.mem_cons, Prod.mk.injEq, List.not_mem_nil, or_false] at h
    rcases h with ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩
    all_goals
      refine ⟨fun e => ⟨_, List.mem_singleton.mpr rfl, rfl, _, ⟨rfl, rfl⟩, ?_⟩, fun e => e.elim⟩
      intro k hk
      simp only [w] at e
      subst e
      simp
  · simp
  · simp [exec, w]
