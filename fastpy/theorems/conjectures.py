"""What is believed but not proved yet.  A proof may build on it, so that one need not begin with the foundations; Lean itself tells which proofs do.

A conjecture is a file conjectures/NAME.py beside the theorems, with one function `says(...) -> bool`.  It is translated as the sides of a theorem are; a proof
uses it as `Conjecture.NAME : ∀ ..., says ... ≠ some false` (an exception is no counterexample).

    unproved    an axiom for Lean.  `check` looks for a counterexample in Python.  What rests on it is used only with FASTPY_CONJECTURES=1
    proved      conjectures/NAME.lean has a `theorem proof : Statement`: from then on it is a theorem, and nothing rests on it any more
    refuted     every certificate that rests on it is withdrawn, and says why"""
from io import open  # (a program may have put something else in builtins)
import ast
import glob
import json
import os
import random
import re

from . import rules

STATE = "state.json"
MENTION = re.compile(r"\bConjecture\.(?:Of_)?([A-Za-z_]\w*)")


class Conjecture:
    def __init__(self, path):
        self.path, self.name = path, os.path.basename(path).removesuffix(".py")
        with open(path) as f:
            self.source = f.read()
        tree = ast.parse(self.source, path)
        self.doc = ast.get_docstring(tree) or ""
        self.says = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "says"), None)
        if self.says is None or ast.unparse(self.says.returns or ast.Constant(None)) != "bool":
            raise ValueError(f"{path}: a conjecture is one function says(...) -> bool")
        try:
            with open(path.removesuffix(".py") + ".lean") as f:
                self.proof = f.read()
        except OSError:
            self.proof = None

    def lean(self):
        from .to_lean import definition
        text, ps, head = definition(self.says, "says")
        n = self.name
        out = [f"namespace Conjecture.Of_{n}", *text, f"def Statement : Prop := ∀{head}, says {' '.join(x for x, _ in ps)} ≠ some false" if ps else "def Statement : Prop := says ≠ some false"]
        if self.proof is not None:
            out.append(self.proof)
        return "\n".join([*out, f"end Conjecture.Of_{n}", f"theorem Conjecture.{n} : Conjecture.Of_{n}.Statement := Conjecture.Of_{n}.proof" if self.proof is not None else f"axiom Conjecture.{n} : Conjecture.Of_{n}.Statement"]) + "\n"

    def refute(self, count=20000):
        """(a counterexample or None, how many of the calls had an answer)"""
        from .certify import HEAD, argument
        g, r, had = {}, random.Random(1), 0
        exec(HEAD + self.source, g)
        types = [ast.unparse(a.annotation) for a in self.says.args.args]
        big = any(isinstance(n, ast.Name) and n.id == "range" for n in ast.walk(self.says))
        for _ in range(count):
            args = [argument(t, r, r.randrange(12)) for t in types]
            if big:
                args = [min(a, 500) if type(a) is int else a for a in args]
            try:
                if not g["says"](*args):
                    return f"says({', '.join(map(repr, args))}) is False in Python", had
            except (g["GiveUp"], ValueError, IndexError, ZeroDivisionError, OverflowError):
                continue
            had += 1
        return None, had


def every():
    return {c.name: c for d in reversed(rules.directories()) for c in map(Conjecture, sorted(glob.glob(os.path.join(d, "conjectures", "*.py"))))}


def wanted(text, known=None, below=()):
    """The conjectures that a proof speaks of, those first that others build on"""
    known, out = every() if known is None else known, []
    for n in dict.fromkeys(MENTION.findall(text)):
        if n not in known:
            raise ValueError(f"there is no conjecture {n}")
        if n in below:                               # (one may not prove itself by way of another)
            raise ValueError(f"the proofs of the conjectures {', '.join([*below[below.index(n):], n])} go round in a circle")
        out += [c for c in wanted(known[n].proof or "", known, (*below, n)) + [known[n]] if c not in out]
    return out


def lean(text):
    """What has to stand before a proof"""
    return "".join(c.lean() for c in wanted(text)) if MENTION.search(text) else ""


def state(c):
    """{"had": calls without a counterexample} or {"refuted": why}, as the conjecture is now; None: nobody has looked"""
    try:
        with open(os.path.join(os.path.dirname(c.path), STATE)) as f:
            s = json.load(f).get(c.name)
    except (OSError, ValueError):
        return None
    return s if s and s["source"] == c.source else None


def look(c):
    """Looks for a counterexample, and writes down what came out"""
    why, had = c.refute()
    path, s = os.path.join(os.path.dirname(c.path), STATE), {}
    try:
        with open(path) as f:
            s = json.load(f)
    except (OSError, ValueError):
        pass
    s[c.name] = {"source": c.source, **({"refuted": why} if why else {"had": had})}
    with open(path, "w") as f:
        json.dump(dict(sorted(s.items())), f, indent=1)
        f.write("\n")
    return s[c.name]


def allowed():
    return os.environ.get("FASTPY_CONJECTURES", "0") not in ("", "0")
