/- A list that only one loop reads need not be made: each item can go to that loop at once.

   `step` is the code that makes the items, `body` one round of the loop that reads them.  Both may do what they want with memory of their own; `see` is the part of
   the world that existed before.  As written (`Apart`) all items are made, then all are read.  In the other version (`Fused`) they take turns; whenever something is not as
   usual (an exception, a number that does not fit, a class nobody expected, no more memory) it forgets what it has done, and what is written runs from the start.
   Then the result is the same, if neither side changes what can be seen (`Quiet`), and if the loop reads all items or making them cannot fail. -/
namespace Fuse

inductive Made (P Y E : Type)
  | on (p : P)                             -- it has done something, and goes on
  | item (y : Y) (p : P)                   -- xs.append(y)
  | done
  | fail (e : E)

inductive Read (L E : Type)
  | go (l : L)
  | stop (l : L)                           -- break, return
  | fail (e : E)

structure Code (W V P Y L E : Type) where
  step : W → P → W × Made P Y E
  body : W → L → Y → W × Read L E
  see : W → V

variable {W V P Y L E : Type}

/-- Neither side changes what can be seen, and what they do depends only on that and on variables of their own. -/
structure Quiet (c : Code W V P Y L E) : Prop where
  step_see : ∀ w p, c.see (c.step w p).1 = c.see w
  step_same : ∀ w w' p, c.see w = c.see w' → (c.step w p).2 = (c.step w' p).2
  body_see : ∀ w l y, c.see (c.body w l y).1 = c.see w
  body_same : ∀ w w' l y, c.see w = c.see w' → (c.body w l y).2 = (c.body w' l y).2

/-- The first loop: the list that it makes, and how it ends.  (No derivation: it never ends.) -/
inductive Make (c : Code W V P Y L E) : W → P → W → List Y → Except E Unit → Prop
  | on {w p w1 q w2 ys r} : c.step w p = (w1, .on q) → Make c w1 q w2 ys r → Make c w p w2 ys r
  | item {w p w1 y q w2 ys r} : c.step w p = (w1, .item y q) → Make c w1 q w2 ys r → Make c w p w2 (y :: ys) r
  | done {w p w1} : c.step w p = (w1, .done) → Make c w p w1 [] (.ok ())
  | fail {w p w1 e} : c.step w p = (w1, .fail e) → Make c w p w1 [] (.error e)

/-- The second loop -/
def each (c : Code W V P Y L E) : W → L → List Y → W × Except E L
  | w, l, [] => (w, .ok l)
  | w, l, y :: ys => match c.body w l y with
    | (w1, .go l1) => each c w1 l1 ys
    | (w1, .stop l1) => (w1, .ok l1)
    | (w1, .fail e) => (w1, .error e)

/-- What is written -/
inductive Apart (c : Code W V P Y L E) : W → P → L → W → Except E L → Prop
  | both {w p l w1 ys} : Make c w p w1 ys (.ok ()) → Apart c w p l (each c w1 l ys).1 (each c w1 l ys).2
  | fail {w p l w1 ys e} : Make c w p w1 ys (.error e) → Apart c w p l w1 (.error e)

/-- They take turns; none: it was given up, which may happen at any time. -/
inductive Turns (c : Code W V P Y L E) : W → P → L → W → Option L → Prop
  | on {w p l w1 q w2 r} : c.step w p = (w1, .on q) → Turns c w1 q l w2 r → Turns c w p l w2 r
  | item {w p l w1 y q w2 l1 w3 r} : c.step w p = (w1, .item y q) → c.body w1 l y = (w2, .go l1) → Turns c w2 q l1 w3 r → Turns c w p l w3 r
  | stop {w p l w1 y q w2 l1} : c.step w p = (w1, .item y q) → c.body w1 l y = (w2, .stop l1) → Turns c w p l w2 (some l1)
  | done {w p l w1} : c.step w p = (w1, .done) → Turns c w p l w1 (some l)
  | never {w p l} : Turns c w p l w none
  | made {w p l} : Turns c w p l (c.step w p).1 none
  | read {w p l y} : Turns c w p l (c.body (c.step w p).1 l y).1 none

inductive Fused (c : Code W V P Y L E) : W → P → L → W → Except E L → Prop
  | good {w p l w1 l1} : Turns c w p l w1 (some l1) → Fused c w p l w1 (.ok l1)
  | again {w p l w1 w2 r} : Turns c w p l w1 none → Apart c w1 p l w2 r → Fused c w p l w2 r

/-- One round in which they take turns -/
inductive Go (c : Code W V P Y L E) : W × P × L → W × P × L → Prop
  | on {w p l w1 q} : c.step w p = (w1, .on q) → Go c (w, p, l) (w1, q, l)
  | item {w p l w1 y q w2 l1} : c.step w p = (w1, .item y q) → c.body w1 l y = (w2, .go l1) → Go c (w, p, l) (w2, q, l1)

variable {c : Code W V P Y L E}

theorem Quiet.step (h : Quiet c) {w p w1 o} (e : c.step w p = (w1, o)) : c.see w1 = c.see w := by
  have := h.step_see w p; rwa [e] at this

theorem Quiet.body (h : Quiet c) {w l y w1 o} (e : c.body w l y = (w1, o)) : c.see w1 = c.see w := by
  have := h.body_see w l y; rwa [e] at this

theorem Quiet.step' (h : Quiet c) {w p w1 o} (e : c.step w p = (w1, o)) {w'} (s : c.see w = c.see w') :
    ∃ w1', c.step w' p = (w1', o) ∧ c.see w1 = c.see w1' := by
  have a := h.step_same w w' p s
  rw [e] at a
  exact ⟨(c.step w' p).1, Prod.ext rfl a.symm, by rw [h.step e, h.step_see, s]⟩

theorem Quiet.body' (h : Quiet c) {w l y w1 o} (e : c.body w l y = (w1, o)) {w'} (s : c.see w = c.see w') :
    ∃ w1', c.body w' l y = (w1', o) ∧ c.see w1 = c.see w1' := by
  have a := h.body_same w w' l y s
  rw [e] at a
  exact ⟨(c.body w' l y).1, Prod.ext rfl a.symm, by rw [h.body e, h.body_see, s]⟩

theorem Make.see (h : Quiet c) {w p w1 ys r} (m : Make c w p w1 ys r) : c.see w1 = c.see w := by
  induction m with
  | on e _ ih => rw [ih, h.step e]
  | item e _ ih => rw [ih, h.step e]
  | done e => exact h.step e
  | fail e => exact h.step e

theorem Make.same (h : Quiet c) {w p w1 ys r} (m : Make c w p w1 ys r) : ∀ {w'}, c.see w = c.see w' → ∃ w1', Make c w' p w1' ys r := by
  induction m with
  | on e _ ih => intro w' s; obtain ⟨_, e', s'⟩ := h.step' e s; obtain ⟨x, k⟩ := ih s'; exact ⟨x, .on e' k⟩
  | item e _ ih => intro w' s; obtain ⟨_, e', s'⟩ := h.step' e s; obtain ⟨x, k⟩ := ih s'; exact ⟨x, .item e' k⟩
  | done e => intro w' s; obtain ⟨x, e', _⟩ := h.step' e s; exact ⟨x, .done e'⟩
  | fail e => intro w' s; obtain ⟨x, e', _⟩ := h.step' e s; exact ⟨x, .fail e'⟩

theorem Make.one {w p w1 ys r} (m : Make c w p w1 ys r) : ∀ {w2 zs q}, Make c w p w2 zs q → w1 = w2 ∧ ys = zs ∧ r = q := by
  induction m with
  | on e _ ih => intro _ _ _ k; cases k with
    | on f k => rw [e] at f; cases f; exact ih k
    | item f _ => rw [e] at f; cases f
    | done f => rw [e] at f; cases f
    | fail f => rw [e] at f; cases f
  | item e _ ih => intro _ _ _ k; cases k with
    | on f _ => rw [e] at f; cases f
    | item f k => rw [e] at f; cases f; obtain ⟨a, b, d⟩ := ih k; exact ⟨a, by rw [b], d⟩
    | done f => rw [e] at f; cases f
    | fail f => rw [e] at f; cases f
  | done e => intro _ _ _ k; cases k <;> rename_i f <;> first | (rw [e] at f; cases f; exact ⟨rfl, rfl, rfl⟩) | (rename_i g; rw [e] at g; cases g) | (rw [e] at f; cases f)
  | fail e => intro _ _ _ k; cases k <;> rename_i f <;> first | (rw [e] at f; cases f; exact ⟨rfl, rfl, rfl⟩) | (rename_i g; rw [e] at g; cases g) | (rw [e] at f; cases f)

theorem each_see (h : Quiet c) : ∀ ys w l, c.see (each c w l ys).1 = c.see w
  | [], _, _ => rfl
  | y :: ys, w, l => by
    unfold each
    split <;> rename_i e
    · rw [each_see h ys, h.body e]
    · exact h.body e
    · exact h.body e

theorem each_same (h : Quiet c) : ∀ ys w w' l, c.see w = c.see w' → (each c w l ys).2 = (each c w' l ys).2
  | [], _, _, _, _ => rfl
  | y :: ys, w, w', l, s => by
    match e : c.body w l y with
    | (w1, .go l1) => obtain ⟨_, e', s'⟩ := h.body' e s; simp only [each, e, e']; exact each_same h ys _ _ _ s'
    | (w1, .stop l1) => obtain ⟨_, e', _⟩ := h.body' e s; simp only [each, e, e']
    | (w1, .fail l1) => obtain ⟨_, e', _⟩ := h.body' e s; simp only [each, e, e']

theorem Apart.see (h : Quiet c) {w p l w1 r} (a : Apart c w p l w1 r) : c.see w1 = c.see w := by
  cases a with
  | both m => rw [each_see h, m.see h]
  | fail m => exact m.see h

theorem Apart.same (h : Quiet c) {w p l w1 r} (a : Apart c w p l w1 r) {w'} (s : c.see w = c.see w') : ∃ w1', Apart c w' p l w1' r := by
  cases a with
  | both m =>
    obtain ⟨x, k⟩ := m.same h s
    rw [each_same h _ _ x _ (by rw [m.see h, k.see h, s])]
    exact ⟨_, .both k⟩
  | fail m => obtain ⟨x, k⟩ := m.same h s; exact ⟨x, .fail k⟩

theorem Apart.one {w p l w1 r w2 q} (a : Apart c w p l w1 r) (b : Apart c w p l w2 q) : r = q := by
  cases a with
  | both m => cases b with
    | both k => obtain ⟨rfl, rfl, _⟩ := m.one k; rfl
    | fail k => obtain ⟨_, _, e⟩ := m.one k; cases e
  | fail m => cases b with
    | both k => obtain ⟨_, _, e⟩ := m.one k; cases e
    | fail k => obtain ⟨_, _, e⟩ := m.one k; cases e; rfl

theorem Turns.see (h : Quiet c) {w p l w1 r} (t : Turns c w p l w1 r) : c.see w1 = c.see w := by
  induction t with
  | on e _ ih => rw [ih, h.step e]
  | item e f _ ih => rw [ih, h.body f, h.step e]
  | stop e f => rw [h.body f, h.step e]
  | done e => exact h.step e
  | never => rfl
  | made => exact h.step_see _ _
  | read => rw [h.body_see, h.step_see]

/-- The loop reads all items, or making them always comes to an end without an exception. -/
def Reads (c : Code W V P Y L E) : Prop :=
  (∀ w l y w1 l1, c.body w l y ≠ (w1, .stop l1)) ∨ ∀ w p, ∃ w1 ys, Make c w p w1 ys (.ok ())

theorem Turns.right (h : Quiet c) (a : Reads c) {w p l w1 r} (t : Turns c w p l w1 r) : ∀ l1, r = some l1 → ∃ w2 ys, Make c w p w2 ys (.ok ()) ∧ (each c w2 l ys).2 = .ok l1 := by
  induction t with
  | on e _ ih => intro l1 q; obtain ⟨x, ys, m, k⟩ := ih l1 q; exact ⟨x, ys, .on e m, k⟩
  | @item w p l w1 y q w2 l1 w3 r e f _ ih =>
    intro l2 g
    obtain ⟨x, ys, m, k⟩ := ih l2 g
    obtain ⟨x', m'⟩ := m.same h (h.body f)
    refine ⟨x', y :: ys, .item e m', ?_⟩
    obtain ⟨z, f', _⟩ := h.body' f (m'.see h).symm
    simp only [each, f']
    rw [← k]
    exact each_same h _ _ _ _ (by rw [h.body f', m'.see h, m.see h, h.body f])
  | @stop w p l w1 y q w2 l1 e f =>
    intro l2 g
    cases g
    rcases a with a | a
    · exact absurd f (a _ _ _ _ _)
    · obtain ⟨x, ys, m⟩ := a w1 q
      refine ⟨x, y :: ys, .item e m, ?_⟩
      obtain ⟨z, f', _⟩ := h.body' f (m.see h).symm
      simp only [each, f']
  | done e => intro l1 g; cases g; exact ⟨_, [], .done e, rfl⟩
  | never => intro _ g; cases g
  | made => intro _ g; cases g
  | read => intro _ g; cases g

theorem Fused.right (h : Quiet c) (a : Reads c) {w p l w1 r} (f : Fused c w p l w1 r) : ∃ w2, Apart c w p l w2 r ∧ c.see w1 = c.see w2 := by
  cases f with
  | good t =>
    obtain ⟨x, ys, m, k⟩ := t.right h a _ rfl
    have b : Apart c w p l _ _ := .both (l := l) m
    exact ⟨_, k ▸ b, by rw [t.see h, b.see h]⟩
  | again t b =>
    obtain ⟨x, b'⟩ := b.same h (t.see h)
    exact ⟨x, b', by rw [b.see h, t.see h, b'.see h]⟩

/-- If making the items ends, taking turns ends as well. -/
theorem Make.ends (h : Quiet c) {w p w1 ys r} (m : Make c w p w1 ys r) : ∀ w' l, c.see w = c.see w' → Acc (fun b a => Go c a b) (w', p, l) := by
  induction m with
  | on e _ ih =>
    intro w' l s; obtain ⟨_, e', s'⟩ := h.step' e s
    constructor; rintro _ (f | ⟨f, _⟩) <;> rw [e'] at f <;> cases f
    exact ih _ _ s'
  | item e _ ih =>
    intro w' l s; obtain ⟨_, e', s'⟩ := h.step' e s
    constructor; rintro _ (f | ⟨f, g⟩) <;> rw [e'] at f <;> cases f
    exact ih _ _ (by rw [h.body g, s'])
  | done e =>
    intro w' l s; obtain ⟨_, e', _⟩ := h.step' e s
    constructor; rintro _ (f | ⟨f, _⟩) <;> rw [e'] at f <;> cases f
  | fail e =>
    intro w' l s; obtain ⟨_, e', _⟩ := h.step' e s
    constructor; rintro _ (f | ⟨f, _⟩) <;> rw [e'] at f <;> cases f

theorem Apart.ends (h : Quiet c) {w p l w1 r} (a : Apart c w p l w1 r) : Acc (fun b a => Go c a b) (w, p, l) := by
  cases a with
  | both m => exact m.ends h _ _ rfl
  | fail m => exact m.ends h _ _ rfl

/-- If what is written ends: so does the other version, with the same result or exception, and the same can be seen afterwards.
    And whatever the other version gives, what is written gives as well. -/
def Statement : Prop :=
  ∀ (W V P Y L E : Type) (c : Code W V P Y L E), Quiet c → Reads c → ∀ w p l,
    (∀ w1 r, Apart c w p l w1 r → Acc (fun b a => Go c a b) (w, p, l) ∧ ∀ w2 q, Fused c w p l w2 q → q = r ∧ c.see w2 = c.see w1) ∧
    ∀ w2 q, Fused c w p l w2 q → ∃ w1, Apart c w p l w1 q ∧ c.see w2 = c.see w1

theorem proof : Statement := fun _ _ _ _ _ _ _ h a _ _ _ =>
  ⟨fun _ _ b => ⟨b.ends h, fun _ _ f => by
    obtain ⟨x, b', s⟩ := f.right h a
    exact ⟨b'.one b, by rw [s, b'.see h, b.see h]⟩⟩, fun _ _ f => f.right h a⟩

end Fuse

abbrev Statement := Fuse.Statement
theorem proof : Statement := Fuse.proof

open Fuse in
/-- The premises can be met by loops that make items and read them: 1 + 0 -/
theorem possible : ∃ c : Code Nat Unit Nat Nat Nat Nat, Quiet c ∧ Reads c ∧ ∃ w, Apart c 0 2 0 w (.ok 1) := by
  let c : Code Nat Unit Nat Nat Nat Nat :=
    ⟨fun w p => match p with | 0 => (w, .done) | q + 1 => (w, .item q q), fun w l y => (w, .go (l + y)), fun _ => ()⟩
  refine ⟨c, ⟨fun _ _ => rfl, ?_, fun _ _ _ => rfl, fun _ _ _ _ _ => rfl⟩, .inl (fun w l y w1 l1 h => by simp [c] at h), ?_⟩
  · intro w w' p _
    cases p <;> rfl
  · have m : Make c 0 2 0 [1, 0] (.ok ()) := .item (w1 := 0) rfl (.item (w1 := 0) rfl (.done rfl))
    exact ⟨_, Apart.both (l := 0) m⟩
