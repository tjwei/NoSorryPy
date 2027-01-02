"""Tuples in variables that nobody needs as an object: a variable for each item instead.

    best = None                             best, best.0, best.1 = None, None, None
    for p in ...:                           for ...:
        if best is None or p[1] < best[1]:      if best is None or p.1 < best.1:
            best = p               ----->           best, best.0, best.1 = SOME, p.0, p.1
    if best is not None:                    if best is not None:
        a, b = best                             a, b = best.0, best.1

(p has been taken apart by fuse.py already.)  That this is the same is the theorem fastpy/theorems/library/apart.lean.  What it needs, and what is tested here, for a group of variables
that are only set from each other, from tuples made here or given by our functions, all of one length, and from None:

  whole  whoever looks at such a variable asks whether it is None, takes an item, or gives it to another variable of the group: which object it is, nobody asks;
  held   the items stay as long as they did in the tuple: each variable has a reference to them.

The variable itself says whether there is a tuple: null, None, or a tuple of as many None, which only stands for one; that one is not counted.
Where Python does the rest of the function (`pack`) the tuple is made."""
from .bare import MAYBE
from .ir import BOOL, FLOAT, INT, OBJ, Const, Instr, Temp
from .stack import values

ASK = {"isnull", "same", "chkty", "typeis"}          # these look at the variable itself; what stands for the tuple is as good


def flat(x):
    return [z for y in x for z in flat(y)] if isinstance(x, (tuple, list)) else [x]


def length(t):
    """The number of items of a tuple, or None, of this type"""
    t = t[1] if isinstance(t, tuple) and t[0] == "opt" else t
    return len(t) - 1 if isinstance(t, tuple) and t[0] == "tuple" else 0


def item(t, k):
    return (t[1] if t[0] == "opt" else t)[k + 1]


class Apart:
    def __init__(self, f, none):
        self.f, self.none = f, none
        self.defs = {i.dst.n: i for b in f.blocks for i in b.ins if i.dst is not None}
        self.uses, stores, named = {}, {}, {p for p, _ in f.params}
        for b in f.blocks:
            for i in [*b.ins, b.term]:
                for a in values(i):
                    self.uses.setdefault(a.n, []).append(i)
                if i.op == "store":
                    stores.setdefault(i.mode, []).append(i.args[0])
                elif i.op != "load":
                    named |= {x for x in flat([i.mode, i.args]) if isinstance(x, str)}
        made = {n: len(i.args) for n, i in self.defs.items() if i.op == "vrt" and i.mode == "tuple" and i.args}
        self.given = {n: k for n, i in self.defs.items() if i.op == "call" and (k := length(i.dst.ty))}
        self.vars = {}                               # variable -> how many items
        for size in set(made.values()):
            xs = {x for x in stores if x not in named and x not in self.vars}
            old = None
            while old != (old := set(xs)):
                xs = {x for x in xs if all(self.fits(v, xs, size) for v in stores[x])}
                xs -= {i.mode for n, i in self.defs.items() if i.op == "load" and i.mode in xs and not self.whole(n, xs)}
            # those that a tuple comes to; the others are only None, or nothing at all
            have, old = set(), None
            while old != (old := set(have)):
                have |= {x for x in xs if any((i := self.source(v)) is not None and ((i.dst.n in made or i.dst.n in self.given) or i.op == "load" and i.mode in have) for v in stores[x])}
            self.vars |= {x: size for x in have}
        # (what is stored into one of them comes from one of them, or is None: `fits`)
        self.made = {n for n in [*made, *self.given] if any(i.op == "store" and i.mode in self.vars for i in self.after(n))}

    def source(self, v):
        """The instruction that made v, or None for null"""
        while isinstance(v, Temp):
            i = self.defs[v.n]
            if i.op not in ("copy", "chkty"):
                return i
            v = i.args[0]

    def after(self, n):
        """What is done with the value n, under any name"""
        for i in self.uses.get(n, ()):
            yield i
            if i.op in ("copy", "chkty") and i.dst is not None:
                yield from self.after(i.dst.n)

    def fits(self, v, xs, size):
        i = self.source(v)
        if i is None:
            return isinstance(v, Const) and v.v is None or isinstance(v, Temp)
        if i.op == "konst":
            return i.mode == self.none
        if i.op == "vrt" and i.mode == "tuple":
            return len(i.args) == size and self.whole(i.dst.n, xs)
        if i.op == "call":
            return self.given.get(i.dst.n) == size and self.whole(i.dst.n, xs)
        return i.op == "load" and i.mode in xs

    def whole(self, n, xs):
        """Does nobody need the object?"""
        for i in self.after(n):
            if i.op in ("copy", "release", "retain") and not i.mode or i.op in ASK or i.op == "tget" and isinstance(i.args[1], Const) or i.op == "rt" and i.mode == "truth" or i.op == "store" and i.mode in xs:
                continue
            if i.op == "vrt" and i.mode == "pack":
                continue
            return False
        return True

    def go(self, some):
        """some(n): the number of the constant that stands for a tuple of n items"""
        f, at = self.f, {}
        name = lambda x, k: f"$a.{x}.{k}"
        for x, n in self.vars.items():
            for k in range(n):
                f.locals[name(x, k)] = OBJ
        for b in f.blocks:
            out, empty = [], None

            def nothing(line):
                nonlocal empty
                if empty is None:
                    empty = f.temp(OBJ)
                    out.append(Instr("konst", [], empty, self.none, line=line))
                return empty
            for i in [*b.ins, b.term]:
                op, a = i.op, i.args[0] if i.args else None
                mine = at.get(a.n) if isinstance(a, Temp) else None
                if op == "load" and i.mode in self.vars:
                    out.append(i)
                    at[i.dst.n] = ts = [f.temp(OBJ) for _ in range(self.vars[i.mode])]
                    out += [Instr("load", [], t, name(i.mode, k), line=i.line) for k, t in enumerate(ts)]
                elif op == "vrt" and i.mode == "tuple" and i.dst.n in self.made:
                    at[i.dst.n] = ts = [f.temp(OBJ) for _ in i.args]
                    out += [Instr("copy", [x], t, line=i.line) for x, t in zip(i.args, ts)] + [Instr("retain", [t], line=i.line) for t in ts]
                    out.append(Instr("konst", [], i.dst, some(len(ts)), line=i.line))
                elif op == "call" and i.dst is not None and i.dst.n in self.made:
                    whole, i.dst, ts = i.dst, f.temp(i.dst.ty), [f.temp(OBJ) for _ in range(self.given[i.dst.n])]
                    mark = f.temp(OBJ)
                    out += [i, Instr("konst", [], mark, some(len(ts)), line=i.line), Instr("rt", [i.dst, mark], whole, "stands", line=i.line)]
                    for k, t in enumerate(ts):
                        if item(whole.ty, k) != MAYBE:
                            out += [Instr("rt", [i.dst, Const(k, INT)], t, "item_or", line=i.line), Instr("retain", [t], line=i.line)]
                            continue
                        o, c, x = f.temp(OBJ), f.temp(BOOL), [f.temp(INT), f.temp(FLOAT)]       # a new object, that bare.py can do without
                        out += [Instr("rt", [i.dst, Const(k, INT)], o, "item_or", line=i.line), Instr("same", [o, nothing(i.line)], c, line=i.line),
                                Instr("select", [c, Const(0, INT), Const(1, INT)], x[0], line=i.line), Instr("rt", [o], x[1], "float_or", line=i.line), Instr("rt", x, t, "maybe_float", i.err, i.line)]
                    out.append(Instr("release", [i.dst], line=i.line))
                    at[whole.n] = ts
                elif op == "store" and i.mode in self.vars:
                    ts = mine or [nothing(i.line)] * self.vars[i.mode]
                    out += [i, *(Instr("store", [t], mode=name(i.mode, k), line=i.line) for k, t in enumerate(ts))]
                elif mine is None and not (op == "vrt" and i.mode == "pack" and any(isinstance(x, Temp) and x.n in at for x in i.args)):
                    out.append(i)
                elif op in ("copy", "chkty"):
                    at[i.dst.n] = mine
                    out.append(i)
                elif op in ("retain", "release"):
                    out += [Instr(op, [t], line=i.line) for t in reversed(mine)]        # (a tuple lets go of its last item first)
                elif op == "tget":
                    out.append(Instr("copy", [mine[i.args[1].v]], i.dst, line=i.line))
                elif op == "vrt" and i.mode == "pack":
                    made = []
                    for k, x in enumerate(i.args):
                        if isinstance(x, Temp) and x.n in at:
                            made.append(f.temp(OBJ))
                            out.append(Instr("vrt", [x, *at[x.n]], made[-1], "whole", i.err, i.line))
                            i.args[k] = made[-1]
                    out += [i, *(Instr("release", [t], line=i.line) for t in made)]
                else:
                    out.append(i)
            b.term = out.pop()
            b.ins = out


def apart(funcs, table, others=()):
    """-> how many variables"""
    none, n = table.get(("const", "NoneType", None)), 0
    if none is None:
        return 0

    def some(k):
        return table.setdefault(("const", "tuple", (None,) * k), len(table))
    for name, f in funcs.items():
        if name not in others and not f.entry and any(i.op == "vrt" and i.mode == "tuple" for b in f.blocks for i in b.ins):
            a = Apart(f, none)
            if a.vars:
                a.go(some)
                n += len(a.vars)
    return n
