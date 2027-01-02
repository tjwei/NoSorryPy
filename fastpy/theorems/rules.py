"""The library of theorems, from which the compiler takes its optimizations.

A theorem is two files: name.py has two functions, `before` and `after`; name.lean proves that they give the same.  Nothing else has to be told to the
compiler: where a program contains `before`, and the certificate says that the proof was checked and that `after` is faster, it compiles `after`.

    python -m fastpy.theorems                      which ones there are
    python -m fastpy.theorems check [names]        proves and measures them, and writes the certificates
        --compare                                  and compares both sides on random arguments, also where the proof is enough

FASTPY_THEOREMS: more directories with theorems, separated by ':'; FASTPY_THEOREMS=off: none.
FASTPY_CONJECTURES=1: also the theorems that rest on something not proved yet (conjectures.py)."""
from io import open  # (a program may have put something else in builtins)
import ast
import glob
import hashlib
import json
import os

HOME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library")
CERTIFICATES = "certificates.json"
LEAN = "leanprover/lean4:v4.36.0"
GAIN = 1.05                                          # what is not faster than this is not worth it


class Rule:
    """A theorem whose sides are Python text"""

    def __init__(self, path):
        self.path, self.name = path, os.path.basename(path).removesuffix(".py")
        with open(path) as f:
            self.source = f.read()
        tree = ast.parse(self.source, path)
        self.doc = ast.get_docstring(tree) or ""
        d = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        self.before, self.after = d["before"], d["after"]
        if ast.dump(self.before.args) != ast.dump(self.after.args) or len(self.before.body) != 1 or not isinstance(self.before.body[0], ast.Return):
            raise ValueError(f"{path}: before and after need the same parameters, and before is one `return`")
        self.pattern, self.returns = self.before.body[0].value, ast.unparse(self.before.returns)
        self.params = {a.arg: ast.unparse(a.annotation) for a in self.before.args.args}
        names = [n for f in (self.before, self.after) for n in ast.walk(f) if isinstance(n, ast.Name)]
        self.items = {x for x, t in self.params.items() if t.startswith("Items")}
        for f in self.before, self.after:
            for x in self.items:                     # (a generator can be read once)
                if sum(isinstance(n, ast.Name) and n.id == x for n in ast.walk(f)) != 1 or any(isinstance(l, (ast.For, ast.While)) and any(isinstance(n, ast.Name) and n.id == x for b in l.body for n in ast.walk(b)) for l in ast.walk(f)):
                    raise ValueError(f"{path}: {x} has to be used exactly once, and not in a loop")
        self.locals = {n.id for n in names if isinstance(n.ctx, ast.Store)}
        self.builtins = {n.id for f in (self.before, self.after) for b in f.body for n in ast.walk(b) if isinstance(n, ast.Name)} - self.locals - set(self.params) - {"GiveUp"}
        # may it leave items unread?  Then none of them may be one that raises an exception
        first = [e for b in self.after.body for e in ([b.iter] if isinstance(b, ast.For) else [b])]          # what is certainly evaluated, if nothing returns before
        self.lazy = bool(self.items) and (sum(isinstance(n, ast.Return) for n in ast.walk(self.after)) > 1 or
                                          any(isinstance(n, ast.Return) for l in ast.walk(self.after) if isinstance(l, ast.For) for n in ast.walk(l)) or
                                          any(isinstance(n, ast.Break) for n in ast.walk(self.after)) or
                                          bool({"any", "all"} & {n.id for n in ast.walk(self.after) if isinstance(n, ast.Name)}) or not all(any(isinstance(n, ast.Name) and n.id == x for e in first if not isinstance(e, ast.If) for n in ast.walk(e)) for x in self.items))

    def proof(self):
        with open(self.path.removesuffix(".py") + ".lean") as f:
            return f.read()

    def text(self):
        """What Lean has to accept"""
        from .conjectures import lean
        from .to_lean import statement
        with open(os.path.join(HOME, "model.lean")) as f:
            model = f.read()
        return f"{model}\n{lean(self.proof())}{statement(self)}\n{self.proof()}\ntheorem checked : Statement := proof\n#print axioms checked\n"


class Pass:
    """A theorem about a transformation that is a pass of the compiler: name.lean alone, which proves `Statement` about a model of its own, and with `possible`
    that its premises can be met: what has premises that nothing meets is true, and says nothing."""
    source = ""

    def __init__(self, path):
        self.path, self.name = path, os.path.basename(path).removesuffix(".lean")
        with open(path) as f:
            self.lean = f.read()
        self.doc = self.lean.split("/-", 1)[1].split("-/")[0].strip() if "/-" in self.lean else ""

    def text(self):
        from .conjectures import lean
        more = lean(self.lean)
        if more:
            with open(os.path.join(HOME, "model.lean")) as f:
                more = f.read() + "\n" + more
        return f"{more}{self.lean}\n#print axioms possible\ntheorem checked : Statement := proof\n#print axioms checked\n"


def key(rule):
    """Changes when the rule, its proof, the model or the translation changes"""
    try:
        t = rule.text()
    except OSError:
        return None
    return hashlib.sha256(f"{LEAN}\n{rule.source}\n{t}".encode()).hexdigest()


def directories():
    more = os.environ.get("FASTPY_THEOREMS", "")
    return [] if more == "off" else [HOME, *(os.path.abspath(d) for d in more.split(":") if d)]


def certificates(d):
    try:
        with open(os.path.join(d, CERTIFICATES)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def every():
    """All theorems, proved or not"""
    out = []
    for d in directories():
        out += [Rule(p) for p in sorted(glob.glob(os.path.join(d, "*.py"))) if os.path.basename(p)[0] != "_"]
        known = {r.path.removesuffix(".py") + ".lean" for r in out if isinstance(r, Rule)}
        out += [Pass(p) for p in sorted(glob.glob(os.path.join(d, "*.lean"))) if p not in known and os.path.basename(p) != "model.lean"]
    return out


_library = {}


def library():
    """{name: theorem} that may be used: proved as they are now, and faster; what rests on a conjecture only if that is allowed"""
    from .conjectures import allowed
    k = os.environ.get("FASTPY_THEOREMS", ""), allowed()
    if k not in _library:
        _library[k] = {}
        for r in every():
            c = certificates(os.path.dirname(r.path)).get(r.name)
            if c and c["gain"] >= GAIN and c["key"] == key(r) and (not c.get("assumes") or k[1]):
                _library[k][r.name] = r
    return _library[k]


def proved(name):
    """May the compiler use this pass?"""
    return isinstance(library().get(name), Pass)
