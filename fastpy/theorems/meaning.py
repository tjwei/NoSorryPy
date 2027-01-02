"""Is the model right?  A proof says something about the meaning that model.lean and to_lean.py give to Python's expressions; this compares that meaning with
Python itself.  Functions are translated as the sides of a theorem are, Lean computes them, and Python does: the functions of library/_model.py, and random ones
that put the same pieces together.  What came out right, piece by piece, is written into library/model.json.  A theorem that is made of such pieces only needs no
comparison of its own."""
from io import open  # (a program may have put something else in builtins)
import ast
import collections
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile

from .rules import HOME, LEAN
from .to_lean import NoMeaning, definition, parts

CERTIFICATE = os.path.join(HOME, "model.json")
SAMPLES = os.path.join(HOME, "_model.py")
HEAD = "from __future__ import annotations\nclass GiveUp(Exception): pass\n"
ENOUGH = 40                                          # so often a piece has to be part of a computation that has a value
RAISED = ValueError, IndexError, ZeroDivisionError, OverflowError
SHOW = """
class Read (α : Type) where read : String → α
instance : Read Int := ⟨String.toInt!⟩
instance : Read Bool := ⟨(· == "True")⟩
instance {α : Type} [Read α] : Read (List α) := ⟨fun s => ((s.splitOn ",").filter (· != "")).map Read.read⟩
class Shown (α : Type) where shown : α → String
instance : Shown Int := ⟨toString⟩
instance : Shown Bool := ⟨fun b => if b then "True" else "False"⟩
def out {α : Type} [Shown α] (name : String) (f : Array String → Option α) (calls : String) : IO Unit :=
  IO.println ("=" ++ name ++ " " ++ " ".intercalate ((calls.splitOn ";").map fun x => match f (x.splitOn " ").toArray with | none => "none" | some v => Shown.shown v))
"""


class Random:
    """Random functions of the pieces that the model has"""

    def __init__(self, seed):
        self.r, self.n = random.Random(seed), 0

    def int(self, d, ints, bools, lists, loop):
        r = self.r
        k = r.randrange(16) if d else r.randrange(3)
        a = lambda: self.int(d - 1, ints, bools, lists, loop)
        if k < 3:
            return r.choice(ints) if ints and k else str(r.choice((0, 1, 2, 3, 7, -1, -5, 62)))
        if k < 6:
            return f"({a()} {r.choice('+-&|')} {a()})"
        if k == 6:
            return f"({a()} * {r.choice((2, 3, -1)) if loop else a()})"
        if k == 7:
            return f"({a()} {r.choice(('//', '%'))} {a()})"
        if k == 8:
            return f"({a()} {r.choice(('<<', '>>'))} {a()} % 9 - 1)".replace("-1)", "- 1)")
        if k == 9:
            return f"(-{a()})" if r.random() < .5 else f"(({a()} % 30 - 9) ** ({a()} % 6))"
        xs = self.items(d - 1, ints, bools, lists, loop)
        if k == 10:
            return f"{xs}[{a()} % 7 - 3]"
        return f"{r.choice(('len', 'sum', 'min', 'max', 'len', 'sum'))}({r.choice((xs, f'set({xs})'))})"

    def items(self, d, ints, bools, lists, loop):
        k = self.r.randrange(5)
        if k == 0:
            n = self.int(d, ints, bools, lists, loop)
            return f"range({n} % 9 - 2)" if self.r.random() < .5 else f"range({n}, {n} + {self.r.randrange(-2, 7)})"
        x = self.r.choice(lists)
        return x if k < 3 else f"sorted({x})" if k == 3 else f"list({x})"

    def bool(self, d, ints, bools, lists, loop):
        r = self.r
        k = r.randrange(8) if d else r.randrange(2)
        a = lambda: self.int(max(d - 1, 0), ints, bools, lists, loop)
        b = lambda: self.bool(d - 1, ints, bools, lists, loop)
        op = lambda: r.choice(("<", "<=", ">", ">=", "==", "!="))
        if k == 0:
            return r.choice((*bools, "True", "False"))
        if k < 4:
            return f"({a()} {op()} {a()})"
        if k == 4:
            return f"({a()} {op()} {a()} {op()} {a()})"
        if k == 5:
            return f"({b()} {r.choice(('and', 'or'))} {b()})"
        if k == 6:
            return f"(not {b()})"
        return f"({a()} in {self.items(d - 1, ints, bools, lists, loop)})"

    def body(self, d, pad, ints, bools, lists, loop, mine):
        """ints: what can be read; mine: what can be assigned"""
        r, out, ints, mine = self.r, [], list(ints), list(mine)
        for _ in range(r.randrange(1, 4)):
            k = r.randrange(7) if d else r.randrange(4)
            e = lambda n=2: self.int(n, ints, bools, lists, loop)
            if k < 2 or not mine:
                self.n += 1
                v = f"v{self.n}"
                out.append(f"{pad}{v} = {e()}")
                ints.append(v)
                mine.append(v)
            elif k < 4:
                v = r.choice(mine)
                out.append(f"{pad}{v} = {e()}" if r.random() < .5 else f"{pad}{v} {r.choice('+-&|')}= {e()}")
            elif k == 4:
                self.n += 1
                i = f"i{self.n}"
                out.append(f"{pad}for {i} in {self.items(1, ints, bools, lists, True)}:")
                out += self.body(d - 1, pad + "    ", [*ints, i], bools, lists, True, mine)
            else:
                out.append(f"{pad}if {self.bool(2, ints, bools, lists, loop)}:")
                out += self.body(d - 1, pad + "    ", ints, bools, lists, loop, mine)
                last = r.randrange(5)
                if last == 0 and loop:
                    out.append(f"{pad}    break")
                elif last == 1:
                    out.append(f"{pad}    return {e() if self.ret == 'int' else self.bool(1, ints, bools, lists, loop)}")
                elif last == 2 and r.random() < .3:
                    out.append(f"{pad}    raise GiveUp")
                elif r.random() < .5:
                    out.append(f"{pad}else:")
                    out += self.body(d - 1, pad + "    ", ints, bools, lists, loop, mine)
        if pad != "    " or not mine:                 # (Lean: a block does not end with a new variable)
            out.append(f"{pad}{mine[0]} = {mine[0]} + 1" if mine else f"{pad}v = 0")
        elif pad == "    ":
            out.append(f"    return {self.int(2, ints, bools, lists, False) if self.ret == 'int' else self.bool(2, ints, bools, lists, False)}")
        return out

    def function(self, name):
        self.n, self.ret = 0, self.r.choice(("int", "int", "bool"))
        return "\n".join([f"def {name}(a: int, b: int, p: bool, xs: Items[int], ys: Items[int]) -> {self.ret}:", *self.body(2, "    ", ["a", "b"], ["p"], ["xs", "ys"], False, [])]) + "\n"


def argument(t, r):
    near = r.choice((3, 5, 20, 70, 10**6, 2**70))
    number = {"int": lambda: r.randrange(-near, near), "bool": lambda: r.random() < .5, "Num": lambda: r.randrange(-near, near), "Any": lambda: r.randrange(-near, near), "Key": lambda: r.randrange(-near, near)}
    return [number[t[6:-1]]() for _ in range(r.choice((0, 1, 2, 3, 5, 9)))] if t.startswith("Items[") else number[t]()


def written(v):
    return ",".join(map(str, v)) if isinstance(v, list) else str(v)


def shape(t):
    return {"Items[int]": "List Int", "Items[Num]": "List Int", "Items[Any]": "List Int", "Items[Key]": "List Int", "Key": "Int", "Items[bool]": "List Bool", "int": "Int", "bool": "Bool"}[t]


def key():
    """Changes when the model, the translation, what is tried, Lean or Python changes"""
    h = hashlib.sha256(f"{LEAN}\nPython {sys.version_info[0]}.{sys.version_info[1]}\n".encode())
    for p in os.path.join(HOME, "model.lean"), os.path.join(os.path.dirname(__file__), "to_lean.py"), SAMPLES, __file__:
        with open(p, "rb") as f:
            h.update(f.read() + b"\0")
    return h.hexdigest()


def look(model=None, samples=None, functions=150, seed=1, calls=40):
    """({piece: in how many computations with a value it was right}, what is wrong)"""
    if model is None:
        with open(os.path.join(HOME, "model.lean")) as f:
            model = f.read()
    if samples is None:
        with open(SAMPLES) as f:
            samples = f.read()
    make, r = Random(seed), random.Random(seed)
    source = [samples]
    while len(source) <= functions:
        f = make.function(f"random_{len(source)}")
        try:
            definition(ast.parse(f).body[0], "f")
            source.append(f)
        except NoMeaning:                            # something that may never be computed, in `and` or in a chain of comparisons
            pass
    source = "\n".join(source)
    g, text, want, bad = {}, [model, SHOW], {}, []
    exec(HEAD + source, g)
    fs = {n.name: n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
    for name, f in fs.items():
        try:
            lines, ps, _ = definition(f, "f_" + name)
        except NoMeaning as e:
            bad.append(f"{name} has no meaning: {e}")
            continue
        types = [ast.unparse(a.annotation) for a in f.args.args]
        runs = [[argument(t, r) for t in types] for _ in range(calls)]
        want[name] = [], runs
        for args in runs:
            try:
                v = g[name](*args)
                want[name][0].append("none" if type(v) is float else str(v))         # (2 ** -1: no int, and the model has no others)
            except (g["GiveUp"], *RAISED):
                want[name][0].append("none")
        use = " ".join(f"(Read.read q[{k}]! : {shape(t)})" for k, t in enumerate(types))
        text += [*lines, f"#eval out \"{name}\" (fun q => f_{name} {use}) \"{';'.join(' '.join(map(written, a)) for a in runs)}\""]
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "model.lean")
        with open(path, "w") as f:
            f.write("\n".join(text) + "\n")
        try:
            p = subprocess.run(["lean", "+" + LEAN, path], capture_output=True, text=True, timeout=300)
        except OSError:
            return {}, ["Lean is not installed"]
        except subprocess.TimeoutExpired:
            return {}, ["Lean needs more than 300 s"]
    got = {x.split()[0][1:]: x.split()[1:] for x in p.stdout.splitlines() if x.startswith("=")}
    if set(got) != set(want):
        lost = sorted(set(want) - set(got))
        errors = [x for x in (p.stdout + p.stderr).splitlines() if "error" in x]
        bad.append(f"Lean does not compute {', '.join(lost[:4])}{'...' if lost[4:] else ''}: {errors[:1]}")
    good = collections.Counter()
    for name, values in got.items():
        w, runs = want[name]
        wrong = [k for k, (a, b) in enumerate(zip(w, values, strict=True)) if a != b]
        if wrong:
            k = wrong[0]
            bad.append(f"{name}{tuple(runs[k])} is {w[k]} in Python and {values[k]} in the model" + ("" if not name.startswith("random_") else "\n" + ast.unparse(fs[name])))
        else:
            for x in parts(fs[name]):
                good[x] += sum(v != "none" for v in values)
    return dict(sorted(good.items())), bad


def tried():
    """The pieces that are known to be right, as the model is now; None: nobody has looked"""
    try:
        with open(CERTIFICATE) as f:
            c = json.load(f)
        return {x for x, n in c["pieces"].items() if n >= ENOUGH} if c["key"] == key() else None
    except (OSError, ValueError, KeyError):
        return None


def certify():
    """Looks, and writes the certificate; what is wrong"""
    good, bad = look()
    if bad:
        if good and os.path.exists(CERTIFICATE):     # (nothing is known if Lean is not there)
            os.remove(CERTIFICATE)
        return bad
    with open(CERTIFICATE, "w") as f:
        json.dump({"key": key(), "pieces": good}, f, indent=1)
        f.write("\n")
    return []


def unknown(f):
    """Pieces of a function that nobody has compared with Python"""
    return sorted(parts(f) - (tried() or set()))


def missing(rule):
    """Pieces of a theorem that nobody has compared with Python"""
    return sorted((parts(rule.before) | parts(rule.after)) - (tried() or set()))
