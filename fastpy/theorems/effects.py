"""`no_side_effect`: a mode that is a theorem.  library/effects.lean says what it means and proves that a small check is enough; here a function of the
compiler's intermediate language becomes what the check looks at, and the variables are found that only hold what was made during the call.

    python -m fastpy.theorems prove FILE...        which functions have no side effect, proved by Lean, and why the others may have one

What counts: everything that existed before the call holds the same afterwards, also after an exception.  What does not count: reference counts, the traceback,
context and cause of an exception, and which exception is being handled; and nothing is said about how long it takes, or about memory.
What has to be believed: that `Translate` tells what an instruction may do (an instruction it does not know may do anything)."""
from io import open  # (a program may have put something else in builtins)
import os
from collections import defaultdict

from ..core import exact, ir
from ..core.ir import BOOL, BYTES, CHAR, CSTR, FLOAT, INT, NONE, STR, Const, Temp
from .rules import HOME

DATA = {INT, FLOAT, BOOL, CHAR, NONE, CSTR, STR, BYTES, None}      # nothing can change such a value
NOTHING = {"mark", "retain", "raiseif", "chkset", "stackcheck"}
LOOKS = {"iadd", "isub", "imul", "idiv", "imod", "iand", "ior", "ixor", "ishl", "ishr", "fadd", "fsub", "fmul", "fdiv", "fneg", "fabs", "fsqrt", "icmp", "fcmp", "bnot", "band", "bor", "bxor",
         "i2f", "b2i", "f2i", "rangelen", "llen", "lcap", "aget", "index", "inrange", "blen", "bget", "fits", "cget", "same", "isnull", "typeis", "ecount", "elive"}
SAME = {"copy", "chkty", "nfind", "eat", "bufval", "bslice", "part"}                    # the first operand, or a part of it that is changed together with it
INSIDE = {"lget", "tget", "fget", "eget", "ekey"}
WRITES = {"lset", "lsetlen", "fset", "eset", "aset", "bset"}
BOXES = {"box_int", "box_float", "box_bool", "box_none", "chr", "char", "str_int", "str_float", "str_cat", "str_obj", "repr", "format"}
UNCHANGING = {"const", "type", "math", "builtin"}    # objects that compiled code knows, and nobody can change

READS = {"union", "intersection", "difference", "symmetric_difference", "issubset", "issuperset", "isdisjoint", "copy", "count", "index", "get", "keys", "values", "items"}      # methods that leave a container as it is


class Unknown(exact.Sum):
    """What the older analysis has to think of a function that is called; here only its answers about single values are used"""
    result = held = frozenset({exact.OUT})


class Translate:
    """One function -> self.body: [(instruction of the model, line, what it is in words)]"""

    def __init__(self, f, names, finalizers):
        self.f, self.names, self.finalizers = f, names, finalizers
        self.look = exact.Effects(f, defaultdict(Unknown), names, finalizers)
        self.regs, self.body, self.results = {}, [], set()
        self.params = [self.reg(x) for x, _ in f.params]
        line = 0
        for b in f.blocks:
            for i in b.ins:
                line = i.line or line
                for ins in self.instruction(i):
                    self.body.append((ins, i.line or line, self.words(i)))
            if b.term.op == "ret":
                self.results |= {self.reg(a) for a in b.term.args if a.ty not in DATA}
        self.results = sorted(self.results)

    def reg(self, x):
        """The number of a local or a temporary; constants: a variable that nobody assigns"""
        k = ("const",) if isinstance(x, Const) or x is None else ("temp", x.n) if isinstance(x, Temp) else ("local", x)
        return self.regs.setdefault(k, len(self.regs))

    def objects(self, args):
        return [self.reg(a) for x in args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp) and a.ty not in DATA]

    def give(self, i, data):
        """The result of an instruction that changes nothing: `data` if it is no object, else unknown"""
        return [] if i.dst is None else [("data" if data or i.dst.ty in DATA else "any", self.reg(i.dst))]

    def instruction(self, i):
        o, m, d = i.op, i.mode, i.dst and self.reg(i.dst)
        if o in NOTHING:
            return []
        if o in LOOKS:
            return self.give(i, True)
        if i.dst and i.dst.ty in DATA and o in ("load", "select", *SAME, *INSIDE):
            return [("data", d)]
        if o == "load":
            return [("move", d, [self.reg(m)])]
        if o == "store":
            return [("move", self.reg(m), self.objects(i.args))]
        if o == "select":
            return [("move", d, self.objects(i.args[1:]))]
        if o in SAME:
            return [("move", d, self.objects(i.args[:1]))]
        if o in INSIDE:
            return [("get", d, self.objects(i.args[:1]))]
        if o in WRITES:
            return [("put", self.reg(i.args[0]), self.objects(i.args[1:]), [])]
        if o == "konst":
            return self.give(i, self.names[m][0] in UNCHANGING)
        if o == "tyof":
            return self.give(i, False)
        if o == "release":                           # the last reference to an object may go away
            return [("other",)] if self.finalizers else []
        if o == "gencall":
            return [("make", d, self.objects(i.args), [])]
        if o == "call":
            return [("call", self.reg(i.dst) if i.dst else self.reg("$none"), m, [self.reg(a) for a in i.args])]
        if o == "rt":
            return self.runtime(i, d)
        if o == "vrt":
            return self.python(i, d)
        return [("other",)]

    def runtime(self, i, d):
        m, args, tame = i.mode, i.args, self.look.tame
        if m not in exact.CHANGES | exact.RUNS | exact.QUIET | {"buf_get", "buf_put"}:
            return [("other",)]
        if m in exact.RUNS:
            look = args[1:2] if m in exact.KEYED and (ir.head(args[0].ty) == "dict" and exact.plain_type(args[0].ty[1]) or self.look.module(args[0])) else args
            if not all(tame(a) for a in look if not isinstance(a, Const) and ir.is_ref(a.ty)):
                return [("other",)]
        out = []
        if exact.in_place(i):
            a, b, t = self.reg(args[1]), self.objects(args[2:]), self.reg("$new")
            frozen = ir.head(args[1].ty) == "frozenset"
            return [("make", t, [], [a, *b]), ("move", d, [t])] if frozen else [("put", a, [], b), ("make", t, [], [a, *b]), ("move", d, [a, t])]
        if m == "binop" and i.dst.ty not in DATA:    # a new list or set; a frozenset may be one of the two
            t = self.reg("$new")
            return [("make", t, [], self.objects(args[1:])), ("move", d, [t] if ir.head(i.dst.ty) in ("list", "set") else [t, *self.objects(args[1:])])]
        if m in exact.CHANGES:
            rest = self.objects(args[1:])
            out.append(("put", self.reg(args[0]), rest, rest if m in exact.COPIES else []))
            if m in ("nd_add", "nd_add_i"):
                return [*out, ("move", d, [self.reg(args[0])])]
            if m == "set_pop":
                return [*out, ("get", d, self.objects(args[:1]))]
        elif m in BOXES:
            return self.give(i, True)
        elif m in exact.FRESH and i.dst.ty not in DATA:
            return [("make", d, [], self.objects(args) if m in exact.COPIES else [])]
        elif m in ("nd_find", "buf_get"):
            return [("move", d, self.objects(args[:1]))]
        elif m in ("pd_get", "class_attr"):
            return [("get", d, self.objects(args[:1]))]
        return out + self.give(i, False)

    def python(self, i, d):
        """Something that Python does"""
        m, args = i.mode, i.args
        if m == "tuple":
            return [("make", d, self.objects(args), [])]
        if m == "concat":
            return self.give(i, True)
        what = self.callee(i)
        if m == "call" and what and (what[0] == "math" or what[0] == "builtin" and what[2] in exact.HARMLESS or what[0] == "type") and all(map(self.look.tame, args[1:])):
            new = what[2] in ("tuple", "sorted", "list", "dict", "set", "frozenset")
            return [("make", d, self.objects(args[1:]), self.objects(args[1:]))] if new and i.dst.ty not in DATA else self.give(i, what[0] == "math")
        if m == "method" and args[1:] and self.look.simple(args[1]) and all(map(self.look.tame, args[1:])):
            return self.give(i, False) if i.dst is None or i.dst.ty in DATA else [("make", d, [], [])]        # of a string: a new object that holds strings
        if m == "method" and args[1:] and ir.head(args[1].ty) in ("list", "dict", "set", "frozenset") and all(map(self.look.tame, args[1:])):
            of, t = self.objects(args[1:]), self.reg("$new")                                                      # of a container: it may change, unless we know better
            out = [] if what and what[0] == "const" and what[2] in READS or ir.head(args[1].ty) == "frozenset" else [("put", self.reg(args[1]), of, of)]
            return out if d is None else [*out, ("data", d)] if i.dst.ty in DATA else [*out, ("make", t, of, of), ("move", d, [t, *of]), ("get", d, of)]
        return [("other",)]

    def callee(self, i):
        first = self.look.defs.get(getattr(i.args[0], "n", None)) if i.args else None
        while first and first.op == "copy":
            first = self.look.defs.get(getattr(first.args[0], "n", None))
        return self.names[first.mode] if first and first.op == "konst" else None

    def words(self, i):
        """What an instruction does, for whoever has to change the program"""
        if i.op == "release":
            return "an object goes away whose class has a __del__"
        if i.op == "vrt":
            what = self.callee(i)
            name = what and str(what[2]).split("\n")[0]
            if i.mode[:5] == "print":
                return "it prints"
            if i.mode[:5] == "yield":
                return "it is a generator"
            return {"call": f"it calls {name}, which is not compiled" if name else "it calls something that is not known", "method": f"it calls the method {name}, which is not compiled"}.get(i.mode[:4] if i.mode[:4] == "call" else i.mode[:6], "it runs Python code")
        if i.op == "rt" and i.mode in exact.RUNS and not (i.mode in exact.CHANGES):
            return "it may run Python code of an unknown class (__eq__, __hash__, __repr__ ...)"
        if i.op == "rt" and i.mode[:4] in ("obj_", "with"):
            return "it uses an object of an unknown class"
        return ""

    def name(self, r):
        """A name of the program for the number of a variable, if there is one"""
        seen, todo = set(), [r]
        back = {n: k for k, n in self.regs.items()}
        while todo:
            r = todo.pop()
            k = back[r]
            if k[0] == "local" and k[1][0] != "$":
                return k[1]
            if r not in seen:
                seen.add(r)
                todo += [x for ins, _, _ in self.body if ins[0] in ("move", "get") and ins[1] == r for x in ins[2]]
        return None


class Proof:
    """What is known about the function `name`: either `text()`, a proof for Lean, or `why`: [(line, reason)]"""

    def __init__(self, name, code):
        self.name, self.code, self.why = name, code, []
        for self.closed in True, False:
            self.solve()
            why = self.wrong()
            if not why:
                self.why = []
                return
            self.why = why                           # (without `closed` only what is really a change is left)

    def solve(self):
        """The variables that may hold something older: the least set that the instructions allow.  A function is looked at for each kind of call."""
        code = self.code
        root = self.root = self.name, tuple([True] * len(code[self.name].params))
        self.old = {root: set(code[self.name].params)}
        while True:
            before = {k: len(v) for k, v in self.old.items()}
            for c in list(self.old):
                old = self.old[c]
                changed = True
                while changed:
                    n = len(old)
                    for ins, _, _ in code[c[0]].body:
                        if ins[0] == "any" or ins[0] == "move" and not old.isdisjoint(ins[2]) or ins[0] == "get" and not (self.closed and old.isdisjoint(ins[2])):
                            old.add(ins[1])
                        elif ins[0] == "call":
                            k = self.called(c, ins)
                            g = self.old.setdefault(k, {p for p, x in zip(code[k[0]].params, k[1]) if x})
                            if not g.isdisjoint(code[k[0]].results):
                                old.add(ins[1])
                    changed = len(old) != n
            if before == {k: len(v) for k, v in self.old.items()}:
                break
        self.order, todo = [], [root]                # those that are still called in this way
        while todo:
            c = todo.pop(0)
            if c not in self.order:
                self.order.append(c)
                todo += [self.called(c, ins) for ins, _, _ in code[c[0]].body if ins[0] == "call"]

    def called(self, c, ins):
        return ins[2], tuple(a in self.old[c] for a in ins[3])

    def wrong(self):
        """[(line, reason)] of the instructions that the check would not accept"""
        out, by = [], {}
        for c in self.order:
            for ins, line, _ in self.code[c[0]].body:
                if ins[0] == "call":
                    by.setdefault(self.called(c, ins), (c, line))
        for c in self.order:
            t, old = self.code[c[0]], self.old[c]
            for ins, line, words in t.body:
                if ins[0] == "other":
                    why = words or "it does something that is not known"
                elif ins[0] == "put" and ins[1] in old:
                    x = t.name(ins[1])
                    why = "it changes " + (f"'{x}', or something in it, which" if x else "something that") + " may have existed before the call"
                elif self.closed and ins[0] in ("make", "put") and not old.isdisjoint((*ins[2], *ins[3])):
                    why = "something new holds something old"
                else:
                    continue
                if c != self.root:
                    why += f" (in '{c[0]}')" if c[0] != self.name else ""
                    k = c
                    while k != self.root:
                        k, line = by[k]
                if (line, why) not in out:
                    out.append((line, why))
        return out

    def program(self):
        """(the functions as the check wants them, how many variables hold only new things in each)"""
        funs, new, size = [], [], 0
        at = {c: k for k, c in enumerate(self.order)}
        for c in self.order:
            t, old = self.code[c[0]], self.old[c]
            every = range(len(t.regs))
            place = {r: k for k, r in enumerate([*(r for r in every if r not in old), *(r for r in every if r in old)])}
            rs = lambda xs: "[" + ", ".join(str(place[x]) for x in xs) + "]"
            body = []
            for ins, _, _ in t.body:
                k = ins[0]
                body.append({"other": lambda: ".other", "data": lambda: f".data {place[ins[1]]}", "any": lambda: f".any {place[ins[1]]}", "move": lambda: f".move {place[ins[1]]} {rs(ins[2])}", "get": lambda: f".get {place[ins[1]]} {rs(ins[2])}",
                             "make": lambda: f".make {place[ins[1]]} {rs(ins[2])} {rs(ins[3])}", "put": lambda: f".put {place[ins[1]]} {rs(ins[2])} {rs(ins[3])}", "call": lambda: f".call {place[ins[1]]} {at[self.called(c, ins)]} {rs(ins[3])}"}[k]())
            size += len(body)
            funs.append(f"  ⟨{rs(t.params)}, {rs(t.results)}, [{', '.join(body)}]⟩")
            new.append(len(t.regs) - len(old))
        self.size = size
        return ",\n".join(funs), new

    def text(self, label="it"):
        """Lean text, to follow effects.lean"""
        funs, new = self.program()
        return (f"/- {self.name}: function 0 of these; the others are what it calls -/\ndef {label} : Effects.Prog := [\n{funs}]\n"
                f"theorem {label}_has_no_side_effect : Effects.NoSideEffect {label} 0 :=\n  proof {label} {new} {str(self.closed).lower()} (by decide +kernel)\n#print axioms {label}_has_no_side_effect\n")


def library():
    with open(os.path.join(HOME, "effects.lean")) as f:
        return f.read()


def proofs(src, file="<source>", only=None, **kw):
    """{function: Proof}, diagnostics.  The proofs have not been checked by Lean."""
    from ..core import driver
    funcs, diags, m = driver.build(src, file, meaning=True, **kw)
    if funcs is None:
        return None, diags
    names = {k: what for what, k in m.table.items()}
    finalizers = any("__del__" in c.methods for n, c in m.classes.items() if n != driver.MODULE)
    code = {n: Translate(f, names, finalizers) for n, f in funcs.items()}
    return {n: Proof(n, code) for n in m.funcs if only is None or n in only}, diags


def lean(ps):
    """Lean looks at the proofs -> {function: None, or what is wrong}"""
    from .claims import Answer, lean
    return {a.where: None if a.lean == "accepted" else a.lean for a in lean([Answer("no_side_effect", p.name, proof=p) for p in ps if not p.why])}
