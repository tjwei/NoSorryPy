/- What comes out the same in every round of a loop is computed in the first one.

   E is what is computed: it only looks at the world, and changes nothing that was there before.  A round uses its value and does things, each of which is either known, and
   then leaves alone what E looks at, or not known (Python code): then a counter goes up first.  The compiled loop remembers the value and where the counter was, and
   computes E again if the counter has moved.
   `once`: both loops do the same.  `alone`: if the value is an object that nobody else holds any more, giving it out again cannot be told from making another one. -/
namespace Once

structure Act (W : Type) where
  known : Bool
  does : W → W

/-- one round: what it does, given the value and the world it finds -/
abbrev Round (W V : Type) := V → W → List (Act W)

def acts {W : Type} (as : List (Act W)) (w : W) : W := as.foldl (fun w a => a.does w) w

/-- Python: E is computed in every round -/
def plain {W V : Type} (E : W → V) : List (Round W V) → W → W
  | [], w => w
  | r :: rs, w => plain E rs (acts (r (E w) w) w)

structure State (W V : Type) where
  world : W
  count : Nat
  kept : Option (V × Nat)

def act {W V : Type} (s : State W V) (a : Act W) : State W V := ⟨a.does s.world, if a.known then s.count else s.count + 1, s.kept⟩

/-- the value for this round, and what is remembered -/
def value {W V : Type} (E : W → V) (s : State W V) : V × State W V :=
  match s.kept with
  | some (v, n) => if n = s.count then (v, s) else (E s.world, { s with kept := some (E s.world, s.count) })
  | none => (E s.world, { s with kept := some (E s.world, s.count) })

def cached {W V : Type} (E : W → V) : List (Round W V) → State W V → State W V
  | [], s => s
  | r :: rs, s => let (v, s) := value E s; cached E rs ((r v s.world).foldl act s)

/-- what is remembered is right as long as the counter has not moved; and it never was ahead -/
def Good {W V : Type} (E : W → V) (s : State W V) : Prop := ∀ v n, s.kept = some (v, n) → n ≤ s.count ∧ (n = s.count → v = E s.world)

theorem value_right {W V : Type} (E : W → V) (s : State W V) (g : Good E s) :
    (value E s).1 = E s.world ∧ (value E s).2.world = s.world ∧ Good E (value E s).2 := by
  obtain ⟨w, c, k⟩ := s
  have fresh : Good E (⟨w, c, some (E w, c)⟩ : State W V) := by
    intro v n h
    simp only [Option.some.injEq, Prod.mk.injEq] at h
    obtain ⟨a, b⟩ := h
    subst a; subst b
    exact ⟨Nat.le_refl _, fun _ => rfl⟩
  cases k with
  | none => exact ⟨rfl, rfl, fresh⟩
  | some p =>
    obtain ⟨v, n⟩ := p
    by_cases h : n = c
    · simp only [value, h, ite_true]
      exact ⟨(g v n rfl).2 h, trivial, h ▸ g⟩
    · simp only [value, h, ite_false]
      exact ⟨trivial, trivial, fresh⟩

theorem act_good {W V : Type} (E : W → V) (s : State W V) (a : Act W) (h : a.known = true → ∀ w, E (a.does w) = E w) (g : Good E s) : Good E (act s a) := by
  intro v n e
  obtain ⟨le, eq⟩ := g v n e
  cases k : a.known with
  | true => simp only [act, k, ite_true]; exact ⟨le, fun x => (eq x).trans (h k _).symm⟩
  | false =>
    have c : (act s a).count = s.count + 1 := by simp [act, k]
    rw [c]
    exact ⟨Nat.le_succ_of_le le, fun x => absurd (x ▸ le) (Nat.not_succ_le_self _)⟩

theorem acts_good {W V : Type} (E : W → V) (as : List (Act W)) (h : ∀ a ∈ as, a.known = true → ∀ w, E (a.does w) = E w) :
    ∀ s : State W V, Good E s → Good E (as.foldl act s) ∧ (as.foldl act s).world = acts as s.world := by
  induction as with
  | nil => intro s g; exact ⟨g, rfl⟩
  | cons a t ih =>
    intro s g
    exact ih (fun b m => h b (List.mem_cons_of_mem _ m)) (act s a) (act_good E s a (h a (List.mem_cons_self ..)) g)

theorem cached_plain {W V : Type} (E : W → V) (rs : List (Round W V)) (h : ∀ r ∈ rs, ∀ v w, ∀ a ∈ r v w, a.known = true → ∀ x, E (a.does x) = E x) :
    ∀ s : State W V, Good E s → (cached E rs s).world = plain E rs s.world := by
  induction rs with
  | nil => intro s _; rfl
  | cons r t ih =>
    intro s g
    obtain ⟨a, b, c⟩ := value_right E s g
    obtain ⟨d, e⟩ := acts_good E (r (value E s).1 (value E s).2.world) (h r (List.mem_cons_self ..) _ _) (value E s).2 c
    have := ih (fun x m => h x (List.mem_cons_of_mem _ m)) _ d
    simp only [cached, plain]
    rw [this, e, a, b]

/-- The loop that remembers does to the world what Python does. -/
theorem once {W V : Type} (E : W → V) (rs : List (Round W V)) (h : ∀ r ∈ rs, ∀ v w, ∀ a ∈ r v w, a.known = true → ∀ x, E (a.does x) = E x) (w : W) :
    (cached E rs ⟨w, 0, none⟩).world = plain E rs w :=
  cached_plain E rs h _ (fun _ _ e => nomatch e)

/-- p: the object of the last round, which holds v and which nobody holds; q: a new one, with v put in.  What the others hold, and whether it is the object that they are given, is the
    same with either; and so is what they find in it. -/
theorem alone {V : Type} (heap : Nat → Option V) (held : List Nat) (p q : Nat) (v : V) (hp : p ∉ held) (hq : q ∉ held) (has : heap p = some v) :
    let new := fun x => if x = q then some v else heap x
    (∀ x ∈ held, (x = p ↔ x = q) ∧ heap x = new x) ∧ heap p = new q := by
  refine ⟨fun x m => ⟨⟨fun e => absurd (e ▸ m) hp, fun e => absurd (e ▸ m) hq⟩, ?_⟩, ?_⟩
  · have : x ≠ q := fun e => hq (e ▸ m)
    simp [this]
  · simp [has]

def Statement : Prop :=
  (∀ (W V : Type) (E : W → V) (rs : List (Round W V)), (∀ r ∈ rs, ∀ v w, ∀ a ∈ r v w, a.known = true → ∀ x, E (a.does x) = E x) →
    ∀ w, (cached E rs ⟨w, 0, none⟩).world = plain E rs w) ∧
  ∀ (V : Type) (heap : Nat → Option V) (held : List Nat) (p q : Nat) (v : V), p ∉ held → q ∉ held → heap p = some v →
    (∀ x ∈ held, (x = p ↔ x = q) ∧ heap x = (if x = q then some v else heap x)) ∧ heap p = (if q = q then some v else heap q)

theorem proof : Statement := ⟨fun _ _ E rs h w => once E rs h w, fun _ heap held p q v a b c => alone heap held p q v a b c⟩

end Once

abbrev Statement := Once.Statement
theorem proof : Statement := Once.proof

open Once in
/-- The premises can be met: a round that changes something, but not what is computed once; and a place that is not in use -/
theorem possible : (∃ (E : Nat × Nat → Nat) (rs : List (Round (Nat × Nat) Nat)), (∀ r ∈ rs, ∀ v w, ∀ a ∈ r v w, a.known = true → ∀ x, E (a.does x) = E x) ∧
      plain E rs (0, 0) = (0, 1)) ∧
    ∃ (heap : Nat → Option Nat) (held : List Nat) (p q v : Nat), p ∉ held ∧ q ∉ held ∧ heap p = some v ∧ p ≠ q ∧ held ≠ [] := by
  refine ⟨⟨Prod.fst, [fun _ _ => [⟨true, fun w => (w.1, w.2 + 1)⟩]], ?_, rfl⟩, fun _ => some 4, [5], 1, 2, 4, by simp, by simp, rfl, by simp, by simp⟩
  intro r hr v w a ha _ x
  simp only [List.mem_singleton] at hr
  subst hr
  simp only [List.mem_singleton] at ha
  subst ha
  rfl
