"""Numbers that may be None, without an object: results of functions, and variables.

A function that returns `float | None` makes an object for the number, and the caller often only asks whether it is None and what the number is.  Such a function now
returns two values, whether there is a number and which, and the caller makes the object (`maybe_float`).
A variable of this type becomes two variables, if everybody who looks at it only asks these two questions (`Split`).  Then nobody needs the object.
That this is the same is the theorem fastpy/theorems/library/bare.lean.  What it needs, and what is tested here:

  late  the object is a new one: every value that the function returns is a number that just became an object, None, or the result of another such function;
        what the function does before it returns cannot reach it: only the variable $ret has it;
  look  a variable is only compared with None, or its number is taken; which object it is, nobody asks."""
from .ir import ANY, BOOL, Block, CSTR, FLOAT, INT, OBJ, Const, Instr, Temp
from .stack import values

MAYBE = "opt", FLOAT


def sources(f, resumed):
    """The functions whose results f returns, if everything that it returns is new or None; else None"""
    defs = {i.dst.n: i for b in f.blocks for i in b.ins if i.dst is not None}
    stores = {}
    for b in f.blocks:
        for i in b.ins:
            if i.op == "store":
                stores.setdefault(i.mode, []).append(i.args[0])
    rets = [b for b in f.blocks if b.term.op == "ret"]
    uses = {}                                        # variable -> how often it is loaded
    for i in defs.values():
        if i.op == "load":
            uses[i.mode] = uses.get(i.mode, 0) + 1
    out, seen, todo = set(), set(), [b.term.args[0] for b in rets]
    while todo:
        v = todo.pop()
        if isinstance(v, Const):
            if v.v is not None:
                return None
            continue
        i = defs.get(v.n)
        if i is None:
            return None
        if i.op in ("copy", "chkty"):
            todo.append(i.args[0])
        elif i.op == "load":
            if i.mode not in seen:
                seen.add(i.mode)
                if i.mode in dict(f.params):
                    return None
                todo += stores.get(i.mode, [])
        elif i.op == "call":
            out.add(i.mode)
        elif i.op == "vrt" and i.mode in ("rest_resume", "rest_call") and i.args[0].n in resumed(f, defs):
            pass                                     # Python did the rest of this function: the same returns
        elif not (i.op == "rt" and i.mode in ("box_float", "maybe_float", "box_none")) and not (i.op == "konst" and i.mode == f.none):
            return None
    return out


class Split:
    """The variables of f that become two: x?c is 1 if x is a number, 0 if it is None and -1 if it has no value; x?v is the number"""
    def __init__(self, f, none):
        self.f, self.none = f, none
        self.strict = any(i.op == "typeis" and i.mode == FLOAT for b in f.blocks for i in b.ins)         # is an int no float here?  (see lower.conv)
        self.defs = {i.dst.n: i for b in f.blocks for i in b.ins if i.dst is not None}
        self.uses = {}
        for b in f.blocks:
            for i in [*b.ins, b.term]:
                for a in values(i):
                    self.uses.setdefault(a.n, []).append((b, i))
        full = {i.mode for b in f.blocks for i in b.ins if i.op == "store" and isinstance(i.args[0], Temp)}
        self.vars = {x for x, t in f.locals.items() if (t == MAYBE or t in (OBJ, ANY) and x[0] == "$") and x in full} - {p for p, _ in f.params}        # ($: places for temporaries)
        self.temps = {}
        old = None
        while old != (old := set(self.vars)):
            self.temps = {}
            for n, i in self.defs.items():
                if i.op == "load" and i.mode in self.vars:
                    self.vars -= self.looked(n, {i.mode})
            for b in f.blocks:
                for k, i in enumerate(b.ins):
                    if i.op == "store" and i.mode in self.vars and isinstance(i.args[0], Temp) and not self.known(i.args[0], b, k):
                        self.vars.discard(i.mode)
        # temporaries for which there is no object any more: what these variables hold, and what is made for them only
        self.flat = {n for n, i in self.defs.items() if i.op == "load" and i.mode in self.vars or i.op == "rt" and i.mode in ("box_float", "maybe_float") and not self.looked(n, {0})
                     and (i.mode == "maybe_float" or any(j.op == "store" for _, j in self.uses.get(n, ())))}
        more = True
        while more:
            more = {n for n, i in self.defs.items() if i.op == "copy" and n not in self.flat and isinstance(i.args[0], Temp) and i.args[0].n in self.flat}
            self.flat |= more

    def is_none(self, v):
        while isinstance(v, Temp) and self.defs[v.n].op == "copy":
            v = self.defs[v.n].args[0]
        return isinstance(v, Temp) and self.defs[v.n].op == "konst" and self.defs[v.n].mode == self.none

    def looked(self, n, xs):
        """xs, if somebody needs the object n itself, else nothing"""
        for b, i in self.uses.get(n, ()):
            if i.op == "copy":
                if self.looked(i.dst.n, xs):
                    return xs
            elif not (i.op in ("release", "retain", "isnull") and not i.mode or i.op == "rt" and i.mode == "unbox_float" or i.op == "typeis" and i.mode == FLOAT or i.op == "store" and i.mode in self.vars or
                      i.op == "same" and any(self.is_none(a) for a in i.args if not (isinstance(a, Temp) and a.n == n)) or i.op == "vrt" and (i.mode in ("pack", "whole") or i.mode == "tuple" and b.cold and xs != {0}) or i.op == "call" and xs != {0} or
                      i.op == "ret" and self.f.ret == ("rec", INT, FLOAT)):
                return xs
        return set()

    def known(self, v, b, k):
        """Is v, which the instruction k of b stores, a number or None for certain?  If it is an object that is needed for something else as well, no: the variable has a reference to it."""
        i, same = self.defs[v.n], {v.n}
        checked = i.op == "chkty" and i.dst.ty == MAYBE
        while i.op in ("copy", "chkty") and isinstance(i.args[0], Temp):
            same.add(i.args[0].n)
            i = self.defs[i.args[0].n]
            checked = checked or i.op == "chkty" and i.dst.ty == MAYBE
        if i.op == "copy" or i.op == "load" and i.mode in self.vars or i.op == "konst" and i.mode == self.none:
            return True
        if i.op == "rt" and i.mode in ("box_float", "maybe_float"):
            return not self.looked(i.dst.n, {0})
        if self.strict or not checked and not (i.op == "vrt" and i.mode in ("rest_resume", "rest_call")):
            return False
        for j in b.ins:
            if j.op in ("copy", "chkty") and isinstance(j.args[0], Temp) and j.args[0].n in same:
                same.add(j.dst.n)
        return not any(a.n in same for j in [*b.ins[k + 1:], b.term] for a in values(j))

    def go(self):
        f, pair = self.f, {}
        for x in self.vars:
            f.locals[x + "?c"], f.locals[x + "?v"] = INT, FLOAT
            del f.locals[x]

        def of(v, out, line):
            """The two values of v"""
            if isinstance(v, Const):
                return Const(-1, INT), Const(0.0, FLOAT)
            if v.n not in pair:                      # an object
                if self.is_none(v):
                    return Const(0, INT), Const(0.0, FLOAT)
                a, b, c, x = f.temp(OBJ), f.temp(BOOL), f.temp(INT), f.temp(FLOAT)
                out += [Instr("konst", [], a, self.none), Instr("same", [v, a], b, line=line), Instr("select", [b, Const(0, INT), Const(1, INT)], c, line=line),
                        Instr("rt", [v], x, "float_or", line=line)]
                pair[v.n] = c, x
            return pair[v.n]
        more, first = [], []
        ours = lambda a: isinstance(a, Temp) and a.n in self.flat
        for b in f.blocks:
            out = []
            for i in [*b.ins, b.term]:
                op, a = i.op, i.args[0] if i.args else None
                if op == "load" and i.mode in self.vars:
                    pair[i.dst.n] = c, x = f.temp(INT), f.temp(FLOAT)
                    out += [Instr("load", [], c, i.mode + "?c", line=i.line), Instr("load", [], x, i.mode + "?v", line=i.line)]
                elif op == "rt" and i.dst is not None and i.dst.n in self.flat:
                    pair[i.dst.n] = (Const(1, INT), a) if i.mode == "box_float" else tuple(i.args)
                elif op == "store" and i.mode in self.vars:
                    c, x = of(a, out, i.line)
                    out += [Instr("store", [c], mode=i.mode + "?c", line=i.line), Instr("store", [x], mode=i.mode + "?v", line=i.line)]
                    if isinstance(a, Temp) and not ours(a):
                        out.append(Instr("release", [a], line=i.line))
                elif op == "copy" and ours(a):
                    pair[i.dst.n] = pair[a.n]
                elif op in ("release", "retain") and ours(a):
                    pass
                elif op == "isnull" and ours(a):
                    out.append(Instr("icmp", [pair[a.n][0], Const(0, INT)], i.dst, "lt", line=i.line))
                elif op == "same" and any(ours(a) for a in i.args):
                    a = next(a for a in i.args if ours(a))
                    out.append(Instr("icmp", [pair[a.n][0], Const(0, INT)], i.dst, "eq", line=i.line))
                elif op == "typeis" and ours(a):
                    out.append(Instr("icmp", [pair[a.n][0], Const(1, INT)], i.dst, "eq", line=i.line))
                elif op == "rt" and i.mode == "unbox_float" and ours(a):
                    c, x = pair[a.n]
                    if not (isinstance(c, Const) and c.v == 1):
                        t = f.temp(BOOL)
                        out += [Instr("icmp", [c, Const(1, INT)], t, "ne", line=i.line), Instr("raiseif", [t, Const("TypeError", CSTR), Const("must be real number, not NoneType", CSTR)], None, None, i.err, i.line)]
                    out.append(Instr("copy", [x], i.dst, line=i.line))
                elif op == "call" and any(ours(a) for a in i.args):       # a function that wants the object
                    fail, after = Block(f"$b{len(f.blocks) + len(more)}", [], Instr("br", [i.err], line=i.line), True, i.err.caught), []
                    more.append(fail)
                    for k, a in enumerate(i.args):
                        if ours(a):
                            x, o, p, q = f"{fail.name}.{k}", *(f.temp(OBJ) for _ in range(3))
                            f.locals[x] = OBJ
                            f.blocks[0].ins.insert(0, Instr("store", [Const(None, OBJ)], mode=x)) if b is not f.blocks[0] else first.append(x)
                            out += [Instr("rt", list(pair[a.n]), o, "maybe_float", fail, i.line), Instr("store", [o], mode=x, line=i.line)]
                            for t, where in (p, after), (q, fail.ins):
                                where += [Instr("load", [], t, x, line=i.line), Instr("store", [Const(None, OBJ)], mode=x, line=i.line), Instr("release", [t], line=i.line)]
                            i.args[k] = cast(f, out, o, a.ty)
                    i.err = fail
                    out += [i, *after]
                elif op == "vrt" and i.mode in ("pack", "whole", "tuple", "named") and any(ours(a) for a in i.args):
                    made = []
                    for k, a in enumerate(i.args):
                        if ours(a):
                            made.append(f.temp(OBJ))
                            out.append(Instr("rt", list(pair[a.n]), made[-1], "maybe_float", i.err, i.line))
                            i.args[k] = made[-1]
                    out += [i, *(Instr("release", [t], line=i.line) for t in made)]
                elif op == "ret" and f.ret == ("rec", INT, FLOAT) and len(i.args) == 1:
                    i.args = list(of(a, out, i.line))
                    out.append(i)
                else:
                    out.append(i)
            b.term = out.pop()
            b.ins = out
        f.blocks[0].ins[:0] = [Instr("store", [Const(None, OBJ)], mode=x) for x in first]
        f.blocks += more


def cast(f, out, v, ty):
    if v.ty == ty:
        return v
    out.append(Instr("copy", [v], t := f.temp(ty)))
    return t


def gets(f, names):
    """f makes the objects for the results of these functions"""
    for b in f.blocks:
        k = 0
        while k < len(b.ins):
            i = b.ins[k]
            k += 1
            if i.op == "call" and i.mode in names and i.dst is not None:
                old, i.dst = i.dst, f.temp(("rec", INT, FLOAT))
                c, x = f.temp(INT), f.temp(FLOAT)
                b.ins[k:k] = [Instr("part", [i.dst], c, 0, line=i.line), Instr("part", [i.dst], x, 1, line=i.line), Instr("rt", [c, x], old, "maybe_float", i.err, i.line)]
                k += 3


def bare(funcs, table, others=()):
    """others: functions whose results stay as they are (something else calls them).  -> how many functions return the number itself now"""
    none = table.get(("const", "NoneType", None))
    calls = {i.mode for f in funcs.values() if not f.entry for b in f.blocks for i in b.ins if i.op == "call"} if none is not None else set()
    taken = {i.mode for f in funcs.values() for b in f.blocks for i in b.ins if i.op in ("faddr", "gencall")}
    rests = {k for key, k in table.items() if key[0] == "resume"}

    def resumed(f, defs):
        return {n for n, i in defs.items() if i.op == "konst" and i.mode in rests}
    new = {}
    for n, f in funcs.items():
        if n in calls and n not in taken and n not in others and f.ret == MAYBE and not f.entry:
            f.none = none
            s = sources(f, resumed)
            if s is not None:
                new[n] = s
    while any(not s <= new.keys() for s in new.values()):
        new = {n: s for n, s in new.items() if s <= new.keys()}
    for f in funcs.values() if new else ():
        gets(f, new)
    for n in new:
        funcs[n].ret, funcs[n].maybe = ("rec", INT, FLOAT), True
    for f in funcs.values() if none is not None else ():
        if any(t == MAYBE for t in f.locals.values()):
            Split(f, none).go()
    return len(new)
