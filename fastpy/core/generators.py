"""Generators.

Up to here the body of a generator is a function in which `yield` is an instruction like the call of an unknown function.  Now it becomes one that is
entered again for each item: at a `yield` the variables that are still needed go into the slots of the generator object, and it returns the item; when it is
entered the next time, it gets them back and goes on there.  Temporaries do not cross blocks, so that the variables are all there is."""
import ast

from .ir import BOOL, CHAR, FLOAT, INT, NONE, OBJ, Block, Const, Func, Instr, Temp, is_ref, nexts

AT, SLOTS = 15, 21                                   # numbers of the first fields of CGen in rt_obj.c, as if it were an object of a native class
YIELDS = "yield", "yield_raw"


def is_yield(i):
    return i.op == "vrt" and i.mode in YIELDS


def confined(f):
    """Does nobody else know the lists and dicts with native storage that f makes?  Then Python can get ordinary ones when it goes on."""
    from .driver import needs
    return not any(i.op in ("call", "fget", "fset", "vrt") and any(needs(a.ty) for a in [*i.args, *([i.dst] if i.dst else [])] if isinstance(a, (Temp, Const))) for b in f.blocks for i in b.ins)


def live(f):
    """id of a block -> variables whose values are needed when it starts"""
    use, define, out = {}, {}, {}
    for b in f.blocks:
        u, d = set(), set()
        for i in b.ins:
            if i.op == "load" and i.mode not in d:
                u.add(i.mode)
            elif i.op == "store":
                d.add(i.mode)
        use[id(b)], define[id(b)], out[id(b)] = u, d, set(u)
    # an instruction in the middle may fail: what is needed there is needed at the start, unless the block has set it by then
    errs = {}
    for b in f.blocks:
        errs[id(b)], d = [], set()
        for i in b.ins:
            if i.err:
                errs[id(b)].append((i.err, frozenset(d)))
            if i.op == "store":
                d.add(i.mode)
    changed = True
    while changed:
        changed = False
        for b in reversed(f.blocks):
            new = use[id(b)].union(*(out[id(n)] - define[id(b)] for n in nexts(b)), *(out[id(e)] - d for e, d in errs[id(b)]))
            if new != out[id(b)]:
                out[id(b)], changed = new, True
    return out


def empty(f, first):
    """id of a block -> variables that hold null (no reference) when it starts, from `first` on"""
    refs = frozenset(x for x, t in f.locals.items() if is_ref(t))
    at = {id(first): refs - {x for x, _ in f.params}}
    todo = [first]

    def reach(b, now):
        old = at.get(id(b))
        new = now if old is None else old & now
        if new != old:
            at[id(b)] = new
            todo.append(b)
    while todo:
        b = todo.pop()
        now = at[id(b)]
        for i in b.ins:
            if i.err:
                reach(i.err, now)
            now = after(now, i)
        for n in nexts(b):
            reach(n, now)
    return at


def after(now, i):
    """The variables that hold null after i, given those before"""
    if i.op == "store" and i.mode in now | {i.mode}:
        null = isinstance(i.args[0], Const) and i.args[0].v is None and is_ref(i.args[0].ty)
        return now | {i.mode} if null else now - {i.mode}
    return now


class Parts:
    """The body of a generator, cut at each `yield`"""

    def __init__(self, f):
        """Afterwards a `yield` is at the end of a block, which goes on to the next one as if nothing happened.  Changes f."""
        self.f, self.n = f, 0
        self.parts = []                              # (block that ends in a `yield`, the `yield`, first block after it)
        for b in list(f.blocks):
            while (k := next((k for k, i in enumerate(b.ins) if is_yield(i)), None)) is not None:
                i, rest = b.ins[k], self.block("on", b.cold)
                rest.ins, rest.term, rest.catches = b.ins[k + 1:], b.term, b.catches
                b.ins = b.ins[:k]
                over(f, b, rest, f"$over{self.n}_", i.line)
                if i.mode == "yield":
                    rest.ins.insert(0, Instr("rt", [], i.dst, "obj_sent", i.err, i.line))
                b.term = Instr("br", [rest], line=i.line)
                self.parts.append((b, i, rest))
                b = rest
        # which variables need a slot
        self.need = need = live(f)
        self.params = params = [x for x, _ in f.params]
        self.owned = owned = {x for x in f.lower.owning if x in f.locals}
        kept = set(params).union(*(need[id(r)] for _, _, r in self.parts))
        self.nulls, at = {}, empty(f, f.blocks[0])   # at a `yield`: what holds nothing then, needs none
        for b, _, _ in self.parts:
            now = at.get(id(b), frozenset())
            for i in b.ins:
                now = after(now, i)
            self.nulls[id(b)] = now & owned
        kept -= {x for x in kept - set(params) if all(x in v for v in self.nulls.values())}
        self.order = sorted(kept & owned) + sorted(kept - owned)
        self.slot = {x: SLOTS + k for k, x in enumerate(self.order)}
        self.refs = len(kept & owned)
        self.told = any(isinstance(n, (ast.Try, ast.With, ast.YieldFrom)) for n in ast.walk(f.lower.sig.node))        # must it know that it is closed?
        self.how = len(self.slot) | self.refs << 20 | self.told << 40

    def block(self, name, cold=False):
        self.n += 1
        b = Block(f"{name}$g{self.n}", cold=cold)
        self.f.blocks.append(b)
        return b

    def save(self, f, k, g, line=0):
        """Instructions of f that put the variables into the slots of the generator object g, which then waits at the `yield` number k (from 1)"""
        b, _, rest = self.parts[k - 1]
        out = []
        for x in self.order:
            if x in self.nulls[id(b)]:
                out.append(Instr("fset", [g, Const(None, f.locals[x])], mode=self.slot[x], line=line))
            elif x in self.need[id(rest)]:
                t = f.temp(f.locals[x])
                out += [Instr("load", [], t, x, line=line), Instr("fset", [g, t], mode=self.slot[x], line=line)]
            elif x in self.owned:                    # (what is there is of no use any more)
                out.append(Instr("fset", [g, Const(None, f.locals[x])], mode=self.slot[x], line=line))
        return [*out, Instr("fset", [g, Const(k, INT)], mode=AT, line=line)]

    def saved(self, k):
        """The variables whose references save() gave to the object"""
        b, _, rest = self.parts[k - 1]
        return [x for x in self.order if x in self.owned and x not in self.nulls[id(b)] and x in self.need[id(rest)]]


def over(f, b, rest, name, line):
    """The end of the block b has become the block `rest`: temporaries that are used on both sides go through locals."""
    made = {d.dst.n: d.dst for d in b.ins if d.dst}
    used = {a.n for j in [*rest.ins, rest.term] for x in j.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp) and a.n in made}
    back = []
    for t in sorted(used):
        x, new = f"{name}{t}", f.temp(made[t].ty)
        f.locals[x] = made[t].ty
        b.ins.append(Instr("store", [made[t]], mode=x, line=line))
        back.append(Instr("load", [], new, x, line=line))
        for j in [*rest.ins, rest.term]:
            j.args = [tuple(new if z is made[t] else z for z in v) if isinstance(v, tuple) else new if v is made[t] else v for v in j.args]
    rest.ins[:0] = back


def split(f, p):
    """Turns f, cut into the Parts p, into the body of generator objects."""
    parts, need, nulls, block, params = p.parts, p.need, p.nulls, p.block, p.params
    first = f.blocks[0]
    for k, (b, i, rest) in enumerate(parts, 1):
        g = f.temp(OBJ)
        b.ins += [Instr("frame", [], g, line=i.line), *p.save(f, k, g, i.line)]
        b.term = Instr("ret", [i.args[0]], line=i.line)
    enter = Block("enter$g")

    def go(b, target, names):
        g = f.temp(OBJ)
        b.ins.append(Instr("frame", [], g))
        for x in p.order:
            if x in names:
                t = f.temp(f.locals[x])
                b.ins += [Instr("fget", [g], t, p.slot[x]), Instr("store", [t], mode=x)]
        b.term = Instr("br", [target])
    g, at = f.temp(OBJ), f.temp(INT)
    enter.ins = [Instr("frame", [], g), Instr("fget", [g], at, AT)]
    enter.ins += [Instr("store", [Const(None if is_ref(t) else False if t == BOOL else 0.0 if t == FLOAT else 0, t)], mode=x) for x, t in f.locals.items()
                  if type(t) is str and t in (INT, FLOAT, BOOL, CHAR) or is_ref(t)]
    here = enter
    for k, (target, names) in enumerate([(first, set(params)), *((r, need[id(r)] - nulls[id(b)]) for b, _, r in parts)]):
        b = block("go")
        go(b, target, names)
        if k == len(parts):
            here.term = Instr("br", [b])
        else:
            nxt, v, c = block("which"), at, f.temp(BOOL)
            if here is not enter:
                g2, v = f.temp(OBJ), f.temp(INT)
                here.ins += [Instr("frame", [], g2), Instr("fget", [g2], v, AT)]
            here.ins.append(Instr("icmp", [v, Const(k, INT)], c, "eq"))
            here.term = Instr("cbr", [c, b, nxt])
            here = nxt
    f.blocks.insert(0, enter)
    for b in f.blocks:                               # its end
        if b.term.op == "ret" and not any(b is p for p, _, _ in parts):
            b.term.args = [Const(None, OBJ)]
    f.params, f.ret, f.entry = [], OBJ, "jit"


def maker(f, p, name, key):
    """The function that makes a generator object; its parameters are those of the generator function.  Call it before split().  key: number of the name"""
    new = Func(name + "$new", list(f.params), OBJ, locals=dict(f.params), lower=f.lower)
    fault, b = Block("fault", [], Instr("reterr", []), True), Block("entry")
    new.fault, new.blocks = fault, [b, fault]
    g = make(new, p, name, key, b, fault)
    for x, t in f.params:
        v = new.temp(t)
        b.ins.append(Instr("load", [], v, x))
        if is_ref(t):
            b.ins.append(Instr("retain", [v]))
        b.ins.append(Instr("fset", [g, v], mode=p.slot[x]))
    b.term = Instr("ret", [g])
    return new


def make(f, p, name, key, b, err):
    """Adds to the block b of f the making of an object for the generator function `name`, with empty slots -> the object"""
    n, a, g = f.temp(OBJ), f.temp(INT), f.temp(OBJ)
    b.ins += [Instr("konst", [], n, key), Instr("faddr", [], a, name + "$body"), Instr("rt", [n, a, Const(p.how, INT)], g, "gen_new", err)]
    return g


def called(f, gens):
    """`gencall` becomes a call of the maker; also in the entry of a generator function itself"""
    for b in f.blocks:
        for k, i in enumerate(b.ins):
            if i.op == "gencall":
                i.op, i.mode = "call", i.mode + "$new"
            elif i.op == "call" and i.mode in gens:
                i.mode, i.dst = i.mode + "$new", f.temp(OBJ)
                b.ins.insert(k + 1, Instr("store", [i.dst], mode="$ret", line=i.line))
