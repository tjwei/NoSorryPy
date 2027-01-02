/- What Python's expressions mean, for the theorems.  Integers have no limit, as in Python; a computation that raises an exception has no value (none).
   Compiled code computes with 64 bits: when a number does not fit, it stops, which is `none` too. -/
namespace Py

abbrev Items (T : Type) := List T

/-- Numbers that `sum` can add, and `min` and `max` can compare: of floats nothing is said about how. -/
class Num (T : Type) where
  sum : List T → T
  least : List T → Option T
  greatest : List T → Option T

def len {T : Type} (xs : List T) : Int := xs.length

/-- The items of set(xs), each once; the order is of no importance to what the theorems say. -/
def toSet : List Int → List Int
  | [] => []
  | x :: xs => if x ∈ xs then toSet xs else x :: toSet xs

def range (n : Int) : List Int := (List.range n.toNat).map Int.ofNat
def rangeFrom (a b : Int) : List Int := (List.range (b - a).toNat).map (fun (k : Nat) => a + k)
def any (xs : List Bool) : Bool := xs.any id
def all (xs : List Bool) : Bool := xs.all id
def sorted (xs : List Int) : List Int := xs.mergeSort

def leastInt : List Int → Option Int
  | [] => none
  | x :: xs => some (xs.foldl (fun a b => if b < a then b else a) x)

def greatestInt : List Int → Option Int
  | [] => none
  | x :: xs => some (xs.foldl (fun a b => if b > a then b else a) x)

instance : Num Int := ⟨List.sum, leastInt, greatestInt⟩

def least {T : Type} [Num T] (xs : List T) : Option T := Num.least xs
def greatest {T : Type} [Num T] (xs : List T) : Option T := Num.greatest xs

/-- xs[k] -/
def item {T : Type} (xs : List T) (k : Int) : Option T :=
  if 0 ≤ k then xs[k.toNat]? else if 0 ≤ xs.length + k then xs[(xs.length + k).toNat]? else none

def floordiv (a b : Int) : Option Int := if b = 0 then none else some (a.fdiv b)
def mod (a b : Int) : Option Int := if b = 0 then none else some (a.fmod b)
/-- a ** b where that is an int; 2 ** -1 is a float -/
def pow (a b : Int) : Option Int := if b < 0 then none else some (a ^ b.toNat)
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
