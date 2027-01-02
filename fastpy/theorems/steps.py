"""`no_python`, `no_gil`, `known_types`: which kinds of steps a function takes.  library/steps.lean says what that means and proves that looking at every
instruction once is enough; here an instruction of the intermediate language gets its kinds.

What has to be believed: `Kinds.of`.  An instruction that it does not know is of every kind."""
from io import open  # (a program may have put something else in builtins)
import os
from collections import defaultdict

from ..core import exact, ir
from ..core.ir import ANY, BYTES, OBJ, STR, Const, Temp
from .effects import LOOKS, SAME, INSIDE, WRITES, Translate, Unknown
from .rules import HOME

COMPUTES, OBJECTS, PYTHON, RAISES, UNKNOWN = range(5)
ALLOWED = {"no_python": (0, 1, 3, 4), "no_gil": (0, 3), "known_types": (0, 1, 2, 3)}
LEAN_NAME = {"no_python": "NoPython", "no_gil": "NoGil", "known_types": "KnownTypes"}
# runtime functions that only compute and read; those that raise set an exception
PLAIN = {"pow_i", "shl", "fdiv_floor", "fmod", "truediv", "f2i", "cmp_if", "str_eq", "str_cmp", "bytes_cmp", "char_in", "find_int", "find_float", "epoch", "stale", "given", "set_len", "fs_len", "nested",
         "gave_up", "late", "pop", "traceback", "rest_len"}


def holds(t, classes, seen=()):
    """Can a value of the type t be, or keep alive, an object of an unknown class or one with a __del__?"""
    if t == ANY:
        return True
    if ir.head(t) == "obj":
        c = classes.get(t[1])
        if c is None or "__del__" in c.methods:
            return True
        return t[1] not in seen and any(holds(u, classes, (*seen, t[1])) for b in c.mro() for u in b.fields.values())
    if ir.head(t) == "fn":
        return True
    return isinstance(t, tuple) and t[0] in ("list", "dict", "set", "frozenset", "opt", "tuple") and any(holds(u, classes, seen) for u in t[1:])


def unknown(t):
    """Is there something of unknown type in a t?"""
    return t == ANY or isinstance(t, tuple) and t[0] in ("list", "dict", "set", "frozenset", "opt", "tuple") and any(map(unknown, t[1:]))


class Kinds:
    """One function -> self.body: [(kind or name of a function that is called, line, what it is in words)]"""

    def __init__(self, f, names, classes):
        self.f, self.names, self.classes = f, names, classes
        self.look = exact.Effects(f, defaultdict(Unknown), names, False)
        self.words = Translate(f, names, False)
        self.body, line = [], 0
        for b in f.blocks:
            for i in b.ins:
                line = i.line or line
                self.body += [(k, line, w) for k, w in self.of(i)]
        for x, t in f.params:
            if unknown(t):
                self.body.append((UNKNOWN, 0, f"the parameter '{x}' is of type {ir.show(t)}"))

    def wild(self, v):
        """May this object, or one that it keeps alive, run code when it goes away?"""
        while isinstance(v, Temp):
            if v.ty != OBJ:
                return holds(v.ty, self.classes)
            i = self.look.defs[v.n]
            if i.op not in (*SAME, *INSIDE, "rt") or not i.args or i.op == "rt" and i.mode not in ("pd_get", "nd_find"):
                return False                         # (what a call of something unknown gives was counted there)
            v = i.args[0]
        return False

    def of(self, i):
        o, m, err = i.op, i.mode, [(RAISES, "it may raise an exception")] if i.err is not None and not i.soft else []
        many = []
        if i.dst is not None and unknown(i.dst.ty) and o != "load" or o == "store" and unknown(self.f.locals.get(m)) and not isinstance(i.args[0], Const):
            x = self.words.name(self.words.reg(i.dst if i.dst is not None else m)) if o != "store" else m if m[0] != "$" else None
            many = [(UNKNOWN, f"the type of '{x}' is not known" if x else "a value has no known type")]
        if o in ("release", "retain"):
            if o == "release" and self.wild(i.args[0]):
                return [(PYTHON, "an object of an unknown class, or one with a __del__, may go away here")]
            return [(OBJECTS, "it counts references to an object")]
        if o in LOOKS or o in SAME or o in INSIDE or o in WRITES or o in ("load", "store", "select", "konst", "tyof", "mark", "raiseif", "chkset", "stackcheck"):
            return [(COMPUTES, ""), *many, *err]
        if o == "call":
            return [(m, ""), *many, *err]
        if o == "gencall":
            return [(OBJECTS, "it makes a generator"), *many, *err]
        every = [(PYTHON, self.words.words(i) or f"it leaves '{m or o}' to Python"), *many, *err]
        if o == "vrt":
            return [(OBJECTS, "it makes a tuple" if m == "tuple" else "it makes a string"), *many, *err] if m in ("tuple", "concat") else every
        if o != "rt":
            return [*every, (UNKNOWN, "it does something that is not known")]
        if m in exact.ANYTHING and m != "obj_slice":
            return [*every, (UNKNOWN, "it uses an object whose type is not known")]
        if m not in exact.CHANGES | exact.RUNS | exact.QUIET | {"buf_get", "buf_put"}:
            return [*every, (UNKNOWN, "it does something that is not known")]
        if m in exact.RUNS:
            look = i.args[1:2] if m in exact.KEYED and (ir.head(i.args[0].ty) == "dict" and exact.plain_type(i.args[0].ty[1]) or self.look.module(i.args[0])) else i.args
            if not all(self.look.tame(a) or a.ty == OBJ and not self.wild(a) and self.known(a) for a in look if not isinstance(a, Const) and ir.is_ref(a.ty)):
                return [(PYTHON, "it may run code of a class (__eq__, __hash__, __repr__ ...)"), *many, *err]
        if m in exact.CHANGES and not isinstance(i.args[0], Const) and self.wild(i.args[0]) and m not in ("list_grow", "list_insert", "reverse"):
            return [(PYTHON, "an object of an unknown class, or one with a __del__, may go away here"), *many, *err]
        return [(COMPUTES, "") if m in PLAIN else (OBJECTS, "it makes or changes a Python object"), *many, *err]

    def known(self, v):
        """An object of type OBJ that comes out of a container whose type says what is in it"""
        i = self.look.defs[v.n]
        while i.op in (*SAME, *INSIDE) and i.args and isinstance(i.args[0], Temp):
            if i.args[0].ty != OBJ:
                return exact.plain_type(i.args[0].ty)
            i = self.look.defs[i.args[0].n]
        return False


class Proof:
    """`name` never takes a step that `mode` does not allow: `why` is empty and `text()` is a proof for Lean; or why: [(line, reason)].

    lines: (first, last): only what these lines of the function do, with everything that they call"""

    def __init__(self, mode, name, code, lines=None):
        self.mode, self.name, self.code, self.why, self.lines = mode, name, code, [], lines
        allowed = ALLOWED[mode]
        self.order, by, todo = [None], {}, [None]
        while todo:
            f = todo.pop(0)
            for k, line, _ in self.body(f):
                if type(k) is str and k not in by:
                    by[k] = f, line
                    self.order.append(k)
                    todo.append(k)
        for f in self.order:
            for k, line, words in self.body(f):
                if type(k) is int and k not in allowed:
                    where = f
                    while where is not None:
                        where, line = by[where]
                    why = words + (f" (in '{f}')" if f and f != name else "")
                    if (line, why) not in self.why:
                        self.why.append((line, why))
        self.why.sort()
        self.size = sum(len(self.body(f)) for f in self.order)

    def body(self, f):
        """What function f does; None: the one that this is about"""
        if f is not None:
            return self.code[f].body
        b = self.code[self.name].body
        return b if self.lines is None else [x for x in b if self.lines[0] <= x[1] <= self.lines[1]]

    def text(self, label="it"):
        at = {f: k for k, f in enumerate(self.order)}
        funs = ",\n".join("  [" + ", ".join(dict.fromkeys(f".call {at[k]}" if type(k) is str else f".does {k}" for k, _, _ in self.body(f))) + "]" for f in self.order)
        claim = LEAN_NAME[self.mode]
        return (f"/- {self.name}{f', lines {self.lines[0]} to {self.lines[1]}' if self.lines else ''}: {self.mode} -/\ndef {label} : Steps.Prog := [\n{funs}]\n"
                f"theorem {label}_holds : Steps.{claim} {label} 0 :=\n  Steps.enough {list(ALLOWED[self.mode])} {label} 0 (by decide +kernel)\n#print axioms {label}_holds\n")


def library():
    with open(os.path.join(HOME, "steps.lean")) as f:
        return f.read()
