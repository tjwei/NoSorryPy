/- `for x in generator: body` without the generator object: each `yield` calls the loop body.

   A generator that waits is a stack of what is left to do.  `Loop` is what Python does: it asks the generator for the next item, runs the body, and so on.
   `Run` is what the compiled code does: it runs the generator like an ordinary function, which calls the body at each `yield`.
   `proof`: both end in the same way, or both never end; and if the body leaves the loop, then the stack that `Run` puts together on its way out is the one
   that the waiting generator has.  So Python can go on from there, and `finally` in the generator still sees that it is closed.
   (fastpy/core/push.py) -/
namespace Push

/-- L: the variables of a generator; S: everything else, also the variables of the loop; V: items; E: exceptions, `break`, `return`, or "Python has to go on" -/
inductive Cmd (L S V E : Type) where
  | act (f : L → S → Except E L × S)                 -- statements without `yield`
  | yield (v : L → S → V)
  | yieldFrom (g : L → S → L)                        -- of a new generator with these variables
  | seq (a b : Cmd L S V E)
  | ite (c : L → S → Bool) (a b : Cmd L S V E)
  | while (c : L → S → Bool) (a : Cmd L S V E)

/-- what is left to do: a command, or going back to the generator that waits, with its variables -/
inductive Item (L S V E : Type) where
  | run (c : Cmd L S V E)
  | back (l : L)

inductive Result (L S V E : Type) where
  | finished (s : S)
  | raised (e : E) (s : S)                           -- by the generator
  | left (e : E) (l : L) (k : List (Item L S V E)) (s : S)        -- by the body; the generator waits

variable {L S V E : Type}

/-- one step of the generator (P: the code of all generators) -/
inductive Step (L S V E : Type) where
  | on (l : L) (k : List (Item L S V E)) (s : S)
  | item (v : V) (l : L) (k : List (Item L S V E))
  | done
  | error (e : E) (s : S)

def step (P : Cmd L S V E) (l : L) (s : S) : List (Item L S V E) → Step L S V E
  | [] => .done
  | .back l' :: k => .on l' k s
  | .run (.act f) :: k => match f l s with
    | (.ok l', s') => .on l' k s'
    | (.error e, s') => .error e s'
  | .run (.yield v) :: k => .item (v l s) l k
  | .run (.yieldFrom g) :: k => .on (g l s) (.run P :: .back l :: k) s
  | .run (.seq a b) :: k => .on l (.run a :: .run b :: k) s
  | .run (.ite c a b) :: k => .on l (.run (if c l s then a else b) :: k) s
  | .run (.while c a) :: k => if c l s then .on l (.run a :: .run (.while c a) :: k) s else .on l k s

/-- the loop body: it goes on, or it leaves the loop -/
abbrev Body (S V E : Type) := V → S → Option E × S

/-- What Python does, in n steps -/
inductive Loop (P : Cmd L S V E) (body : Body S V E) : Nat → L → List (Item L S V E) → S → Result L S V E → Prop where
  | on {n l k s l' k' s' r} : step P l s k = .on l' k' s' → Loop P body n l' k' s' r → Loop P body (n + 1) l k s r
  | next {n l k s v l' k' s' r} : step P l s k = .item v l' k' → body v s = (none, s') → Loop P body n l' k' s' r → Loop P body (n + 1) l k s r
  | leave {l k s v l' k' e s'} : step P l s k = .item v l' k' → body v s = (some e, s') → Loop P body 0 l k s (.left e l' k' s')
  | done {l k s} : step P l s k = .done → Loop P body 0 l k s (.finished s)
  | error {l k s e s'} : step P l s k = .error e s' → Loop P body 0 l k s (.raised e s')

/-- How a part of the generator ends: like the whole, but its variables matter for what follows -/
inductive End (L S V E : Type) where
  | ok (l : L) (s : S)
  | raised (e : E) (s : S)
  | left (e : E) (l : L) (k : List (Item L S V E)) (s : S)

/-- on the way out: what is left to do in this part, after what is left to do inside -/
def End.under (o : End L S V E) (i : Item L S V E) : End L S V E := match o with
  | .left e l k s => .left e l (k ++ [i]) s
  | o => o

/-- What the compiled code does -/
inductive Run (P : Cmd L S V E) (body : Body S V E) : Cmd L S V E → L → S → End L S V E → Prop where
  | act {f l s l' s'} : f l s = (.ok l', s') → Run P body (.act f) l s (.ok l' s')
  | fail {f l s e s'} : f l s = (.error e, s') → Run P body (.act f) l s (.raised e s')
  | next {v l s s'} : body (v l s) s = (none, s') → Run P body (.yield v) l s (.ok l s')
  | leave {v l s e s'} : body (v l s) s = (some e, s') → Run P body (.yield v) l s (.left e l [] s')
  | call {g l s l' s'} : Run P body P (g l s) s (.ok l' s') → Run P body (.yieldFrom g) l s (.ok l s')
  | callOut {g l s o} : Run P body P (g l s) s o → (∀ l' s', o ≠ .ok l' s') → Run P body (.yieldFrom g) l s (o.under (.back l))
  | seq {a b l s l' s' o} : Run P body a l s (.ok l' s') → Run P body b l' s' o → Run P body (.seq a b) l s o
  | seqOut {a b l s o} : Run P body a l s o → (∀ l' s', o ≠ .ok l' s') → Run P body (.seq a b) l s (o.under (.run b))
  | ite {c a b l s o} : Run P body (if c l s then a else b) l s o → Run P body (.ite c a b) l s o
  | stop {c a l s} : c l s = false → Run P body (.while c a) l s (.ok l s)
  | again {c a l s l' s' o} : c l s = true → Run P body a l s (.ok l' s') → Run P body (.while c a) l' s' o → Run P body (.while c a) l s o
  | againOut {c a l s o} : c l s = true → Run P body a l s o → (∀ l' s', o ≠ .ok l' s') → Run P body (.while c a) l s (o.under (.run (.while c a)))

variable {P : Cmd L S V E} {body : Body S V E}

/-- `o` is how the loop goes on when k is left to do after it -/
def Then (P : Cmd L S V E) (body : Body S V E) (o : End L S V E) (k : List (Item L S V E)) (n : Nat) (r : Result L S V E) : Prop := match o with
  | .ok l s => Loop P body n l k s r
  | .raised e s => r = .raised e s
  | .left e l k' s => r = .left e l (k' ++ k) s

theorem Then.under {o : End L S V E} {i k n r} (h : Then P body (o.under i) k n r) (out : ∀ l' s', o ≠ .ok l' s') : Then P body o (i :: k) n r := by
  cases o with
  | ok l s => exact absurd rfl (out l s)
  | raised e s => exact h
  | left e l k' s => simpa [Then, End.under] using h

theorem Then.under' {o : End L S V E} {i k n r} (h : Then P body o (i :: k) n r) (out : ∀ l' s', o ≠ .ok l' s') : Then P body (o.under i) k n r := by
  cases o with
  | ok l s => exact absurd rfl (out l s)
  | raised e s => exact h
  | left e l k' s => simpa [Then, End.under] using h

/-- The compiled code does what Python does. -/
theorem sound {c l s o} (h : Run P body c l s o) : ∀ {k n r}, Then P body o k n r → ∃ m, Loop P body m l (.run c :: k) s r := by
  induction h with
  | act e => intro k n r t; exact ⟨_, .on (by simp only [step, e]) t⟩
  | fail e => intro k n r t; cases t; exact ⟨_, .error (by simp only [step, e])⟩
  | next e => intro k n r t; exact ⟨_, .next rfl e t⟩
  | leave e => intro k n r t; cases t; exact ⟨_, .leave rfl e⟩
  | call _ ih =>
    intro k n r t
    obtain ⟨m, h⟩ := ih (k := .back _ :: k) (Loop.on rfl t)
    exact ⟨_, .on rfl h⟩
  | callOut _ out ih =>
    intro k n r t
    obtain ⟨m, h⟩ := ih (t.under out)
    exact ⟨_, .on rfl h⟩
  | seq _ _ iha ihb =>
    intro k n r t
    obtain ⟨m, h⟩ := ihb t
    obtain ⟨m, h⟩ := iha (k := .run _ :: k) h
    exact ⟨_, .on rfl h⟩
  | seqOut _ out ih =>
    intro k n r t
    obtain ⟨m, h⟩ := ih (t.under out)
    exact ⟨_, .on rfl h⟩
  | ite _ ih =>
    intro k n r t
    obtain ⟨m, h⟩ := ih t
    exact ⟨_, .on rfl h⟩
  | stop e => intro k n r t; exact ⟨_, .on (by simp only [step, e]; rfl) t⟩
  | again e _ _ iha ihb =>
    intro k n r t
    obtain ⟨m, h⟩ := ihb t
    obtain ⟨m, h⟩ := iha (k := .run _ :: k) h
    exact ⟨_, .on (by simp only [step, e]; rfl) h⟩
  | againOut e _ out ih =>
    intro k n r t
    obtain ⟨m, h⟩ := ih (t.under out)
    exact ⟨_, .on (by simp only [step, e]; rfl) h⟩

theorem is_ok (o : End L S V E) : (∃ l s, o = .ok l s) ∨ ∀ l' s', o ≠ .ok l' s' := by
  cases o <;> simp

/-- When the loop in Python ends, the compiled code ends. -/
theorem complete : ∀ n {c l k s r}, Loop P body n l (.run c :: k) s r → ∃ o m, Run P body c l s o ∧ Then P body o k m r ∧ m ≤ n := by
  intro n
  induction n using Nat.strongRecOn with
  | _ n ih =>
    intro c l k s r h
    -- a part, and then what follows it
    have two : ∀ {n' a i l s r}, n' < n → Loop P body n' l (.run a :: i :: k) s r →
        ∃ o m, Run P body a l s o ∧ m ≤ n' ∧ ((∃ l' s', o = .ok l' s' ∧ Loop P body m l' (i :: k) s' r) ∨ ((∀ l' s', o ≠ .ok l' s') ∧ Then P body (o.under i) k m r)) := by
      intro n' a i l s r lt h
      obtain ⟨o, m, ho, ht, hm⟩ := ih n' lt h
      refine ⟨o, m, ho, hm, ?_⟩
      rcases is_ok o with ⟨l', s', rfl⟩ | out
      · exact .inl ⟨l', s', rfl, ht⟩
      · exact .inr ⟨out, ht.under' out⟩
    cases c with
    | act f =>
      cases h with
      | on e h =>
        simp only [step] at e
        split at e <;> cases e
        rename_i e
        exact ⟨_, _, .act e, h, by omega⟩
      | next e => simp only [step] at e; split at e <;> cases e
      | leave e => simp only [step] at e; split at e <;> cases e
      | done e => simp only [step] at e; split at e <;> cases e
      | error e =>
        simp only [step] at e
        split at e <;> cases e
        rename_i e
        exact ⟨_, 0, .fail e, rfl, by omega⟩
    | yield v =>
      cases h with
      | on e h => simp [step] at e
      | next e b h => simp only [step] at e; cases e; exact ⟨_, _, .next b, h, by omega⟩
      | leave e b => simp only [step] at e; cases e; exact ⟨_, 0, .leave b, rfl, by omega⟩
      | done e => simp [step] at e
      | error e => simp [step] at e
    | yieldFrom g =>
      cases h with
      | on e h =>
        simp only [step] at e; cases e
        obtain ⟨o, m, ho, hm, ⟨l', s', rfl, h⟩ | ⟨out, t⟩⟩ := two (by omega) h
        · cases h with
          | on e h => simp only [step] at e; cases e; exact ⟨_, _, .call ho, h, by omega⟩
          | next e => simp [step] at e
          | leave e => simp [step] at e
          | done e => simp [step] at e
          | error e => simp [step] at e
        · exact ⟨_, m, .callOut ho out, t, by omega⟩
      | next e => simp [step] at e
      | leave e => simp [step] at e
      | done e => simp [step] at e
      | error e => simp [step] at e
    | seq a b =>
      cases h with
      | on e h =>
        simp only [step] at e; cases e
        obtain ⟨o, m, ho, hm, ⟨l', s', rfl, h⟩ | ⟨out, t⟩⟩ := two (by omega) h
        · obtain ⟨o, m', hb, t, hm'⟩ := ih m (by omega) h
          exact ⟨o, m', .seq ho hb, t, by omega⟩
        · exact ⟨_, m, .seqOut ho out, t, by omega⟩
      | next e => simp [step] at e
      | leave e => simp [step] at e
      | done e => simp [step] at e
      | error e => simp [step] at e
    | ite c a b =>
      cases h with
      | on e h =>
        simp only [step] at e; cases e
        obtain ⟨o, m, ho, t, hm⟩ := ih _ (by omega) h
        exact ⟨o, m, .ite ho, t, by omega⟩
      | next e => simp [step] at e
      | leave e => simp [step] at e
      | done e => simp [step] at e
      | error e => simp [step] at e
    | «while» c a =>
      cases t : c l s with
      | false =>
        cases h with
        | on e h => simp [step, t] at e; obtain ⟨rfl, rfl, rfl⟩ := e; exact ⟨_, _, .stop t, h, by omega⟩
        | next e => simp [step, t] at e
        | leave e => simp [step, t] at e
        | done e => simp [step, t] at e
        | error e => simp [step, t] at e
      | true =>
        cases h with
        | on e h =>
          simp [step, t] at e; obtain ⟨rfl, rfl, rfl⟩ := e
          obtain ⟨o, m, ho, hm, ⟨l', s', rfl, h⟩ | ⟨out, u⟩⟩ := two (by omega) h
          · obtain ⟨o, m', hb, u, hm'⟩ := ih m (by omega) h
            exact ⟨o, m', .again t ho hb, u, by omega⟩
          · exact ⟨_, m, .againOut t ho out, u, by omega⟩
        | next e => simp [step, t] at e
        | leave e => simp [step, t] at e
        | done e => simp [step, t] at e
        | error e => simp [step, t] at e

/-- the whole generator -/
def End.result : End L S V E → Result L S V E
  | .ok _ s => .finished s
  | .raised e s => .raised e s
  | .left e l k s => .left e l k s

/-- The loop over a new generator with the variables l ends with r in Python if and only if the compiled code ends with it. -/
def Statement : Prop := ∀ (L S V E : Type) (P : Cmd L S V E) (body : Body S V E) (l : L) (s : S) (r : Result L S V E),
  (∃ n, Loop P body n l [.run P] s r) ↔ ∃ o, Run P body P l s o ∧ o.result = r

theorem proof : Statement := by
  intro L S V E P body l s r
  constructor
  · rintro ⟨n, h⟩
    obtain ⟨o, m, ho, t, _⟩ := complete n h
    refine ⟨o, ho, ?_⟩
    cases o with
    | ok l' s' =>
      cases t with
      | done => rfl
      | on e => simp [step] at e
      | next e => simp [step] at e
      | leave e => simp [step] at e
      | error e => simp [step] at e
    | raised e s' => exact t.symm
    | left e l' k s' => simpa [Then, End.result] using t.symm
  · rintro ⟨o, h, rfl⟩
    have t : Then P body o [] 0 o.result := by
      cases o with
      | ok l' s' => exact .done rfl
      | raised e s' => rfl
      | left e l' k s' => simp [Then, End.result]
    exact sound h t

end Push

abbrev Statement := Push.Statement
theorem proof : Statement := Push.proof

open Push in
/-- There are such loops: a generator that yields 3, and a body that adds it -/
theorem possible : ∃ (P : Cmd Nat Nat Nat Unit) (body : Body Nat Nat Unit) (o : End Nat Nat Nat Unit), Run P body P 3 4 o ∧ o.result = .finished 7 :=
  ⟨.yield fun l _ => l, fun v s => (none, v + s), .ok 3 7, .next rfl, rfl⟩
