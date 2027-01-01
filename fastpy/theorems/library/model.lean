/- What Python's expressions mean, for the theorems.  Integers have no limit, as in Python; a computation that raises an exception has no value (none).
   Compiled code computes with 64 bits: when a number does not fit, it stops, which is `none` too. -/
namespace Py

abbrev Items (T : Type) := List T

/-- Numbers that `sum` can add: of floats nothing is said about how. -/
class Num (T : Type) where
  sum : List T → T

instance : Num Int := ⟨List.sum⟩

def len {T : Type} (xs : List T) : Int := xs.length

/-- The items of set(xs), each once; the order is of no importance to what the theorems say. -/
def toSet : List Int → List Int
  | [] => []
  | x :: xs => if x ∈ xs then toSet xs else x :: toSet xs

def range (n : Int) : List Int := (List.range n.toNat).map Int.ofNat
def any (xs : List Bool) : Bool := xs.any id
def all (xs : List Bool) : Bool := xs.all id
def sorted (xs : List Int) : List Int := xs.mergeSort

def least : List Int → Option Int
  | [] => none
  | x :: xs => some (xs.foldl (fun a b => if b < a then b else a) x)

def greatest : List Int → Option Int
  | [] => none
  | x :: xs => some (xs.foldl (fun a b => if b > a then b else a) x)

/-- xs[k] -/
def item {T : Type} (xs : List T) (k : Int) : Option T :=
  if 0 ≤ k then xs[k.toNat]? else if 0 ≤ xs.length + k then xs[(xs.length + k).toNat]? else none

def floordiv (a b : Int) : Option Int := if b = 0 then none else some (a.fdiv b)
def mod (a b : Int) : Option Int := if b = 0 then none else some (a.fmod b)
def shl (a b : Int) : Option Int := if b < 0 then none else some (a * 2 ^ b.toNat)
def shr (a b : Int) : Option Int := if b < 0 then none else some (a.fdiv (2 ^ b.toNat))

/-- a & b and a | b: a negative number has infinitely many ones on the left (-1 - m is `negSucc m`) -/
def band : Int → Int → Int
  | .ofNat m, .ofNat n => .ofNat (m &&& n)
  | .ofNat m, .negSucc n => .ofNat (Nat.bitwise (fun a b => a && !b) m n)
  | .negSucc m, .ofNat n => .ofNat (Nat.bitwise (fun a b => !a && b) m n)
  | .negSucc m, .negSucc n => .negSucc (m ||| n)

def bor : Int → Int → Int
  | .ofNat m, .ofNat n => .ofNat (m ||| n)
  | .ofNat m, .negSucc n => .negSucc (Nat.bitwise (fun a b => !a && b) m n)
  | .negSucc m, .ofNat n => .negSucc (Nat.bitwise (fun a b => a && !b) m n)
  | .negSucc m, .negSucc n => .negSucc (m &&& n)

end Py
