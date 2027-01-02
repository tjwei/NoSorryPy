/- `no_python`, `no_gil`, `known_types`: an execution never takes a step of a kind that is not allowed, not in the functions that it calls either.

   What an instruction of the compiler's intermediate language does is of these kinds (fastpy/theorems/steps.py); one instruction can do several:
     0  computes, or reads and writes memory
     1  makes, counts or frees Python objects, or calls C code of Python
     2  Python code runs, or may run, or something is done in the way of the interpreter
     3  an exception is set
     4  handles a value whose type is not known -/
namespace Steps

inductive Step where
  | does (kind : Nat)
  | call (g : Nat)

abbrev Prog := List (List Step)

/-- The kinds of the steps of an execution of the function number f.  Its instructions may come in any order and any number of times. -/
inductive Trace (P : Prog) : Nat → List Nat → Prop where
  | start : Trace P f []
  | does : Trace P f t → P[f]? = some F → .does k ∈ F → Trace P f (t ++ [k])
  | call : Trace P f t → P[f]? = some F → .call g ∈ F → Trace P g u → Trace P f (t ++ u)

/-- The function number f takes only steps of these kinds. -/
def Only (allowed : List Nat) (P : Prog) (f : Nat) : Prop := ∀ t, Trace P f t → ∀ k ∈ t, k ∈ allowed

def NoPython := Only [0, 1, 3, 4]
def NoGil := Only [0, 3]
def KnownTypes := Only [0, 1, 2, 3]

def fine (allowed : List Nat) : Step → Bool
  | .does k => allowed.contains k
  | .call _ => true

def check (allowed : List Nat) (P : Prog) : Bool :=
  P.all fun F => F.all (fine allowed)

/-- The check is enough; and a claim that allows less implies one that allows more. -/
def Statement : Prop := (∀ allowed P f, check allowed P = true → Only allowed P f) ∧ (∀ P f, NoGil P f → NoPython P f)

theorem enough (allowed : List Nat) (P : Prog) (f : Nat) (ok : check allowed P = true) : Only allowed P f := by
  intro t run
  have at_ : ∀ {f : Nat} {F : List Step} {s : Step}, P[f]? = some F → s ∈ F → fine allowed s = true := by
    intro f F s e h
    exact List.all_eq_true.mp (List.all_eq_true.mp ok F (List.mem_of_getElem? e)) s h
  induction run with
  | start => intro k h; cases h
  | does _ e h ih =>
    intro k hk
    rcases List.mem_append.mp hk with hk | hk
    · exact ih k hk
    · simp only [List.mem_singleton] at hk
      subst hk
      simpa [fine] using at_ e h
  | call _ _ _ _ ih ihg =>
    intro k hk
    rcases List.mem_append.mp hk with hk | hk
    · exact ih k hk
    · exact ihg k hk

theorem weaker {a b : List Nat} (h : ∀ k ∈ a, k ∈ b) {P f} : Only a P f → Only b P f := fun o t r k m => h k (o t r k m)

theorem proof : Statement := ⟨enough, fun _ _ => weaker (by decide)⟩

end Steps

abbrev Statement := Steps.Statement
theorem proof : Statement := Steps.proof

open Steps in
/-- The premise can be met by a program that does something and calls another function -/
theorem possible : ∃ P : Prog, check [0, 3] P = true ∧ Trace P 0 [0, 3] :=
  ⟨[[.does 0, .call 1], [.does 3]], by decide,
    .call (t := [0]) (u := [3]) (g := 1) (.does (t := []) .start rfl (.head _)) rfl (.tail _ (.head _)) (.does (t := []) .start rfl (.head _))⟩
