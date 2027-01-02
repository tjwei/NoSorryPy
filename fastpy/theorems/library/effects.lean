/- `no-side-effect`: whatever existed before the call is the same at every moment afterwards.

   The compiler tells for each function which variables only hold things that were made during the call.  `check` looks at every instruction once, and
   `proof` says: if `check` is content, the function has no side effect.  So the proof for a function of a program is one computation, which Lean does.
   (fastpy/theorems/effects.py makes `Prog` from the compiler's intermediate language) -/
namespace Effects

/-- A value: data that nothing can change (a number, a string, None, a type), or a reference to an object. -/
inductive Val where
  | data (n : Nat)
  | ref (a : Nat)

abbrev Heap := Nat → Option (List Val)               -- what the object at an address holds; none: there is no object
abbrev Regs := Nat → Val                             -- the variables of a function

def Heap.set (H : Heap) (a : Nat) (c : List Val) : Heap := fun x => if x = a then some c else H x
def Regs.set (R : Regs) (d : Nat) (v : Val) : Regs := fun x => if x = d then v else R x

/-- What an instruction may do, as far as objects are concerned.  d: the variable that gets the result -/
inductive Ins where
  | data (d : Nat)                                   -- d gets data
  | move (d : Nat) (vs : List Nat)                   -- d gets the value of one of vs, or data
  | get (d : Nat) (os : List Nat)                    -- d gets something that one of the objects os holds, or data
  | make (d : Nat) (vs os : List Nat)                -- d gets a new object, which holds data, some of vs, and things that the objects os hold
  | put (o : Nat) (vs os : List Nat)                 -- the object o changes: it may lose things, and get what `make` puts into a new one
  | any (d : Nat)                                    -- d gets anything
  | call (d g : Nat) (args : List Nat)               -- d gets a result of the function number g, or data
  | other                                            -- anything may happen

structure Fun where
  params : List Nat
  results : List Nat                                 -- the variables that it may return
  body : List Ins

abbrev Prog := List Fun

/-- something that `vs` are, or that the objects `os` hold; or data -/
def From (H : Heap) (R : Regs) (vs os : List Nat) (v : Val) : Prop :=
  (∃ n, v = .data n) ∨ (∃ s ∈ vs, v = R s) ∨ ∃ o ∈ os, ∃ a c, R o = .ref a ∧ H a = some c ∧ v ∈ c

inductive Act : Ins → Heap → Regs → Heap → Regs → Prop where
  | data : Act (.data d) H R H (R.set d (.data n))
  | move : From H R vs [] v → Act (.move d vs) H R H (R.set d v)
  | get : From H R [] os v → Act (.get d os) H R H (R.set d v)
  | make : H a = none → (∀ v ∈ c, From H R vs os v) → Act (.make d vs os) H R (H.set a c) (R.set d (.ref a))
  | put : R o = .ref a → H a = some b → (∀ v ∈ c, v ∈ b ∨ From H R vs os v) → Act (.put o vs os) H R (H.set a c) R
  | any : Act (.any d) H R H (R.set d v)
  | other : Act .other H R H' R'

/-- An execution of the function number f, up to some moment.  Its instructions may come in any order and any number of times: the real order is one of these.
    A function may stop anywhere (an exception); what called it can go on. -/
inductive Run (P : Prog) : Nat → Heap → Regs → Heap → Regs → Prop where
  | start : Run P f H R H R
  | act : Run P f H R H1 R1 → P[f]? = some F → i ∈ F.body → Act i H1 R1 H2 R2 → Run P f H R H2 R2
  | call : Run P f H R H1 R1 → P[f]? = some F → .call d g args ∈ F.body → P[g]? = some G →
      (∀ r, (∃ n, S r = .data n) ∨ ∃ p ∈ G.params.zip args, p.1 = r ∧ S r = R1 p.2) →          -- the variables of g at its start
      Run P g H1 S H2 S2 → (∃ n, v = .data n) ∨ (∃ r ∈ G.results, v = S2 r) →
      Run P f H R H2 (R1.set d v)

/-- The function number f never changes an object that existed when it was called, whatever it is called with. -/
def NoSideEffect (P : Prog) (f : Nat) : Prop :=
  ∀ F H R H' R', P[f]? = some F → (∀ r, r ∈ F.params ∨ ∃ n, R r = .data n) → Run P f H R H' R' → ∀ a c, H a = some c → H' a = some c

/- What the compiler tells: `new f` = m: the variables of f below m hold only data and objects that were made during the call;
   closed: and so do these objects. -/

def below (m : Nat) (rs : List Nat) : Bool := rs.all (Nat.blt · m)

def fine (P : Prog) (new : List Nat) (closed : Bool) (m : Nat) : Ins → Bool
  | .data _ => true
  | .move d vs => !Nat.blt d m || below m vs
  | .get d os => !Nat.blt d m || (closed && below m os)
  | .make _ vs os => !closed || (below m vs && below m os)
  | .put o vs os => Nat.blt o m && (!closed || (below m vs && below m os))
  | .any d => !Nat.blt d m
  | .call d g args => match P[g]?, new[g]? with
    | some G, some k => (G.params.zip args).all (fun p => !Nat.blt p.1 k || Nat.blt p.2 m) && (!Nat.blt d m || below k G.results)
    | _, _ => false
  | .other => false

def fineAll (P : Prog) (new : List Nat) (closed : Bool) : List Fun → List Nat → Bool
  | [], [] => true
  | F :: Fs, m :: ms => F.body.all (fine P new closed m) && fineAll P new closed Fs ms
  | _, _ => false

def check (P : Prog) (new : List Nat) (closed : Bool) : Bool :=
  fineAll P new closed P new && match P[0]?, new[0]? with
    | some F, some m => F.params.all (fun p => !Nat.blt p m)
    | _, _ => false

/- ---- why that is enough -/

def New (H0 : Heap) (v : Val) : Prop := ∀ a, v = .ref a → H0 a = none

structure Kept (H0 : Heap) (closed : Bool) (H : Heap) : Prop where
  old : ∀ a c, H0 a = some c → H a = some c
  inside : closed = true → ∀ a c, H0 a = none → H a = some c → ∀ v ∈ c, New H0 v

def Good (H0 : Heap) (m : Nat) (R : Regs) : Prop := ∀ r, r < m → New H0 (R r)

theorem blt {a b : Nat} : Nat.blt a b = true ↔ a < b := by simp [Nat.blt, Nat.ble_eq, Nat.succ_le_iff]

theorem good_set {H0 m R d v} (g : Good H0 m R) (h : d < m → New H0 v) : Good H0 m (R.set d v) := by
  intro r l
  simp only [Regs.set]
  split
  · rename_i e; exact h (e ▸ l)
  · exact g r l

theorem new_data {H0 n} : New H0 (.data n) := by intro a h; cases h

theorem from_new {H0 closed H m R vs os v} (k : Kept H0 closed H) (g : Good H0 m R) (hv : below m vs = true) (ho : os = [] ∨ closed = true ∧ below m os = true)
    (f : From H R vs os v) : New H0 v := by
  rcases f with ⟨n, rfl⟩ | ⟨s, hs, rfl⟩ | ⟨o, h, a, c, e, e', hc⟩
  · exact new_data
  · exact g s (blt.mp (List.all_eq_true.mp hv s hs))
  · rcases ho with rfl | ⟨cl, ho⟩
    · cases h
    · exact k.inside cl a c (g o (blt.mp (List.all_eq_true.mp ho o h)) a e) e' v hc

theorem act_kept {P new closed m H0 i H R H' R'} (ok : fine P new closed m i = true) (k : Kept H0 closed H) (g : Good H0 m R) (a : Act i H R H' R') :
    Kept H0 closed H' ∧ Good H0 m R' := by
  have cond : ∀ {d : Nat} {b : Bool}, (!Nat.blt d m || b) = true → d < m → b = true := by
    intro d b h l; simpa [blt.mpr l] using h
  cases a with
  | data => exact ⟨k, good_set g fun _ => new_data⟩
  | move f => exact ⟨k, good_set g fun l => from_new k g (cond ok l) (.inl rfl) f⟩
  | get f =>
    refine ⟨k, good_set g fun l => ?_⟩
    have := cond ok l
    simp only [Bool.and_eq_true] at this
    exact from_new k g rfl (.inr this) f
  | make e f =>
    rename_i c vs os d a
    have fresh : H0 a = none := by
      cases h : H0 a with
      | none => rfl
      | some c => rw [k.old a c h] at e; cases e
    refine ⟨⟨?_, ?_⟩, good_set g fun _ => by intro b h; cases h; exact fresh⟩
    · intro b c' h
      simp only [Heap.set]
      split
      · rename_i e'; rw [e', fresh] at h; cases h
      · exact k.old b c' h
    · intro cl b c' h h' v hv
      simp only [Heap.set] at h'
      split at h'
      · cases h'
        simp only [fine, cl, Bool.not_true, Bool.false_or, Bool.and_eq_true] at ok
        exact from_new k g ok.1 (.inr ⟨cl, ok.2⟩) (f v hv)
      · exact k.inside cl b c' h h' v hv
  | put r e f =>
    rename_i b c vs os o a
    simp only [fine, Bool.and_eq_true] at ok
    have fresh := g o (blt.mp ok.1) a r
    refine ⟨⟨?_, ?_⟩, g⟩
    · intro x c' h
      simp only [Heap.set]
      split
      · rename_i e'; rw [e', fresh] at h; cases h
      · exact k.old x c' h
    · intro cl x c' h h' v hv
      simp only [Heap.set] at h'
      split at h'
      · cases h'
        have ok := ok.2
        simp only [cl, Bool.not_true, Bool.false_or, Bool.and_eq_true] at ok
        rcases f v hv with q | q
        · exact k.inside cl a b fresh e v q
        · exact from_new k g ok.1 (.inr ⟨cl, ok.2⟩) q
      · exact k.inside cl x c' h h' v hv
  | any => exact ⟨k, good_set g fun l => by simp [fine, blt.mpr l] at ok⟩
  | other => cases ok

theorem fine_at {P new closed} : ∀ {Fs : List Fun} {ms : List Nat} {f : Nat} {F : Fun}, fineAll P new closed Fs ms = true → Fs[f]? = some F →
    ∃ m, ms[f]? = some m ∧ F.body.all (fine P new closed m) = true
  | [], _, _, _, _, h => by simp at h
  | _ :: _, [], _, _, h, _ => by simp [fineAll] at h
  | G :: Fs, m :: ms, f, F, h, e => by
    simp only [fineAll, Bool.and_eq_true] at h
    cases f with
    | zero => simp at e; subst e; exact ⟨m, by simp, h.1⟩
    | succ f => simp at e; simpa using fine_at h.2 e

theorem run_kept {P new closed H0} (ok : fineAll P new closed P new = true) {f H R H' R'} (r : Run P f H R H' R') :
    ∀ m, new[f]? = some m → Good H0 m R → Kept H0 closed H → Kept H0 closed H' ∧ Good H0 m R' := by
  induction r with
  | start => exact fun _ _ g k => ⟨k, g⟩
  | act _ e hi a ih =>
    intro m hm g k
    obtain ⟨k, g⟩ := ih m hm g k
    obtain ⟨m', hm', all⟩ := fine_at ok e
    cases hm.symm.trans hm'
    exact act_kept (List.all_eq_true.mp all _ hi) k g a
  | call _ e hi eG start _ res ih ihg =>
    rename_i g G S _ S2 v d args _ _
    intro m hm gd k
    obtain ⟨k, gd⟩ := ih m hm gd k
    obtain ⟨m', hm', all⟩ := fine_at ok e
    cases hm.symm.trans hm'
    obtain ⟨mg, hg, _⟩ := fine_at ok eG
    have c := List.all_eq_true.mp all _ hi
    simp only [fine, eG, hg, Bool.and_eq_true] at c
    have gs : Good H0 mg S := by
      intro x l
      rcases start x with ⟨n, h⟩ | ⟨p, hp, rfl, h⟩
      · rw [h]; exact new_data
      · have := List.all_eq_true.mp c.1 p hp
        rw [blt.mpr l] at this
        rw [h]; exact gd p.2 (blt.mp (by simpa using this))
    obtain ⟨k, gs⟩ := ihg mg hg gs k
    refine ⟨k, good_set gd fun l => ?_⟩
    rcases res with ⟨n, rfl⟩ | ⟨x, hx, rfl⟩
    · exact new_data
    · have b := c.2
      rw [blt.mpr l] at b
      have b : below mg G.results = true := by simpa using b
      exact gs x (blt.mp (List.all_eq_true.mp b x hx))

def Statement : Prop := ∀ (P : Prog) (new : List Nat) (closed : Bool), check P new closed = true → NoSideEffect P 0

theorem proof : Statement := by
  intro P new closed ok F H R H' R' e start run
  simp only [check, Bool.and_eq_true] at ok
  obtain ⟨m, hm, _⟩ := fine_at ok.1 e
  have ps := ok.2
  rw [e, hm] at ps
  have g : Good H m R := by
    intro r l
    rcases start r with h | ⟨n, h⟩
    · have := List.all_eq_true.mp ps r h
      rw [blt.mpr l] at this; cases this
    · rw [h]; exact new_data
  exact (run_kept ok.1 run m hm g ⟨fun _ _ h => h, fun _ a c h h' => by rw [h] at h'; cases h'⟩).1.old

end Effects

abbrev Statement := Effects.Statement
theorem proof : Statement := Effects.proof

open Effects in
/-- The premise can be met by a function that reads its argument, and makes and changes an object -/
theorem possible : ∃ (P : Prog) (new : List Nat) (closed : Bool), check P new closed = true ∧ ∃ F ∈ P, .get 6 [5] ∈ F.body ∧ .put 0 [] [] ∈ F.body :=
  ⟨[⟨[5], [0], [.get 6 [5], .make 0 [] [], .put 0 [] []]⟩], [1], true, by decide, _, .head _, .head _, .tail _ (.tail _ (.head _))⟩
