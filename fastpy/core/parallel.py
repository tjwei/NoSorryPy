"""Loops whose iterations do not depend on each other are shared among threads.

What has to hold is `independent` (theorems/library/parallel.lean): whatever an iteration writes is touched by no other one.  It has two halves.  Here, when the
program is compiled: every list or buffer that the loop writes is only used at the place `v + c`, where v is the number of the iteration.  And when it runs: what
is written does not overlap with anything else that the loop reads or writes (rt_par.c), because two names can stand for the same list.

The body becomes a function of its own that touches no Python object: no reference is counted (nothing that the loop looks at can go away meanwhile, because it
changes no reference), and what would raise an exception just fails.  Then everything is put back as it was, and the ordinary loop runs.  That one also does the
last iteration in any case, so that all variables have the values that they should have afterwards."""
from io import open  # (a program may have put something else in builtins)
import copy
import os

from .ir import ARRAY, BOOL, BYTES, CSTR, ELEM, FLOAT, INT, NONE, QUIET, SCALAR, Block, Const, Func, Instr, Loop, Temp, head, is_buf, is_list, is_ref, nexts, plain_list, stored
from .passes import loops_of

COUNTING = {"retain", "release", "mark", "stackcheck"}
FINE = {"copy", "iadd", "isub", "imul", "idiv", "imod", "iand", "ior", "ixor", "ishl", "ishr", "fadd", "fsub", "fmul", "fdiv", "fneg", "fabs", "fsqrt", "icmp", "fcmp", "bnot", "band", "bor", "bxor",
        "select", "i2f", "b2i", "f2i", "rangelen", "llen", "index", "inrange", "blen", "fits", "cget", "same", "isnull", "tyof", "typeis", "chkty", "load", "store", "raiseif", "konst", "part",
        "nfind", "eat", "ecount", "elive", "ekey", "eget", "tget", "fget"}
READS = {"lget", "aget", "bget"}
WRITES = {"lset": "a list", "aset": "an array", "bset": "a buffer"}
RUNTIME = {"cmp_if", "fdiv_floor", "fmod", "epoch", "stale", *QUIET}
SUMS = {"iadd": "+", "isub": "+", "ixor": "^", "ior": "|"}


class Touch:
    """The body of a function or a loop: which lists and buffers it reads and writes, and where"""

    def __init__(self, blocks, funcs, names, var=(), seen=()):
        self.blocks, self.funcs, self.var, self.why, self.seen = blocks, funcs, set(var), [], seen
        self.defs = {i.dst.n: i for b in blocks for i in b.ins if i.dst}
        self.stores = {}
        for b in blocks:
            for i in b.ins:
                if i.op == "store" and not (isinstance(i.args[0], Const) and i.args[0].v is None):
                    self.stores.setdefault(i.mode, []).append(i.args[0])
        self.nulls = {i.mode for b in blocks for i in b.ins if i.op == "store"}
        self.access = []                             # [(write, root, form, type, line)]
        self.calls = set()                           # functions that need a quiet copy
        self.cold = set()                            # ids of blocks that only fail here
        self.line = 0
        for b in blocks:
            old = len(self.why)
            for i in b.ins:
                self.line = i.line or self.line
                self.look(i)
            if b.cold and len(self.why) > old:       # it is hardly ever needed: then the ordinary loop does it
                del self.why[old:]
                self.cold.add(id(b))

    def no(self, why):
        if (self.line, why) not in self.why:
            self.why.append((self.line, why))

    # a root: ("var", name) of a variable that is not changed | ("row", root, form): an item of a list of lists | ("field", name, number) | None: some object of that type
    def root(self, v, deep=0):
        if not isinstance(v, Temp) or deep > 20:
            return None
        i = self.defs[v.n]
        if i.op == "load":
            if i.mode not in self.nulls:
                return "var", i.mode
            rs = {self.root(x, deep + 1) for x in self.stores.get(i.mode, ())}
            return rs.pop() if len(rs) == 1 else None
        if i.op in ("copy", "chkty"):
            return self.root(i.args[0], deep + 1)
        if i.op == "lget":
            r = self.root(i.args[0], deep + 1)
            return r and r[0] in ("var", "field") and ("row", r, self.form(i.args[1])) or None
        if i.op == "fget":
            o = self.root(i.args[0], deep + 1)
            return ("field", o[1], i.mode, i.dst.ty) if o and o[0] == "var" else None
        return None

    def form(self, v, deep=0):
        """v = the number of the iteration + these terms: a sorted tuple of (sign, name or number); None: something else"""
        f = self.linear(v, deep)
        return f[1] if f and f[0] else None

    def linear(self, v, deep=0):
        if isinstance(v, Const):
            return False, ((1, v.v),)
        if deep > 20:
            return None
        i = self.defs[v.n]
        if i.op == "load":
            if i.mode in self.var:
                return True, ()
            if i.mode not in self.nulls:
                return False, ((1, i.mode),)
            s = self.stores.get(i.mode, ())
            return self.linear(s[0], deep + 1) if len(s) == 1 else None
        if i.op in ("copy", "index"):
            return self.linear(i.args[0], deep + 1)
        if i.op in ("iadd", "isub"):
            a, b = (self.linear(x, deep + 1) for x in i.args)
            if a and b and not (b[0] and (a[0] or i.op == "isub")):
                k = sum(s * x for s, x in a[1] if type(x) is int) + (1 if i.op == "iadd" else -1) * sum(s * x for s, x in b[1] if type(x) is int)
                rest = [t for t in a[1] if type(t[1]) is str] + [(s if i.op == "iadd" else -s, x) for s, x in b[1] if type(x) is str]
                return a[0] or b[0], tuple(sorted(rest)) + (((1, k),) if k else ())
        return None

    def look(self, i):
        o = i.op
        if o in COUNTING or o in FINE or o == "rt" and i.mode in RUNTIME:
            return
        if o in READS or o in WRITES:
            t = i.args[0].ty
            if o == "lset" and is_ref(i.args[2].ty):
                return self.no("it puts an object into a list")
            if is_buf(t) and t[3] and o == "bset":
                return self.no("it writes a buffer whose items may have gaps")
            if o == "lget" and is_ref(i.dst.ty):
                return                               # (nothing here writes a list of objects)
            self.access.append((o in WRITES, self.root(i.args[0]), self.form(i.args[1]), t, self.line))
            return
        if o == "call":
            return self.call(i)
        if o == "lsetlen" or o == "rt" and i.mode in ("list_grow", "pop", "extend", "list_insert", "list_del", "set_slice", "set_two", "set_part", "sort", "sort_by", "heap", "reverse"):
            return self.no("it changes the length or the order of a list")
        if o == "fset":
            return self.no("it changes a field of an object")
        if o == "eset" or o == "rt" and i.mode[:3] in ("nd_", "pd_", "dic", "set"):
            return self.no("it uses a dict or set in a way that is not possible in several threads")
        if o == "rt" and i.mode in ("list_new", "list_repeat", "new", "tuple_of", "slice", "slice_two") or o == "vrt" and i.mode in ("tuple", "named") or o == "gencall":
            return self.no("it makes a new object in every round")
        if o == "vrt" and i.mode[:5] == "print":
            return self.no("it prints")
        if o in ("vrt", "rt"):
            return self.no("it uses a Python object")
        return self.no("it does something that is not known here")

    def call(self, i):
        f = self.funcs.get(i.mode)
        if f is None or i.mode in self.seen or len(self.seen) > 20:
            return self.no(f"'{i.mode}' calls itself" if f else f"'{i.mode}' is not known")
        t = Touch(f.blocks, self.funcs, None, (), (*self.seen, i.mode))
        self.calls |= {i.mode} | t.calls
        if t.why:
            return self.no(f"'{i.mode}', which it calls: {t.why[0][1]} (line {t.why[0][0]})")
        at = {x: a for (x, _), a in zip(f.params, i.args)}
        for write, r, form, ty, line in t.access:
            r = self.moved(r, at)
            self.access.append((write, r, None, ty, self.line))

    def moved(self, r, at):
        """A root in a function that is called, as this one sees it"""
        if r is None:
            return None
        if r[0] == "var":
            return self.root(at[r[1]]) if r[1] in at else None
        if r[0] == "row":
            o = self.moved(r[1], at)
            return o and o[0] in ("var", "field") and ("row", o, None) or None
        o = self.root(at[r[1]]) if r[1] in at else None
        return ("field", o[1], *r[2:]) if o and o[0] == "var" else None


def loops(f):
    """The loops over ranges with step 1: [(head, [blocks], counter, limit, first block of the body, block after it, the user's variable or None)]"""
    out, found = [], loops_of(f)
    if not found:
        return []
    every = {}
    for ls in found.values():
        for h, body, back in ls:
            every[id(h)] = h, body
    for h, body in every.values():
        t = h.term
        if t is None or t.op != "cbr" or len(h.ins) != 3 or [i.op for i in h.ins] != ["load", "load", "icmp"] or h.ins[2].mode != "lt" or h.ins[0].mode not in f.bound:
            continue
        i, lim = h.ins[0].mode, h.ins[1].mode
        blocks = [b for b in f.blocks if id(b) in body]
        if id(t.args[1]) not in body or id(t.args[2]) in body:
            continue
        ups = [(b, k) for b in blocks for k, x in enumerate(b.ins) if x.op == "store" and x.mode == i]
        if len(ups) != 1 or any(x.op == "store" and x.mode == lim for b in blocks for x in b.ins):
            continue
        add = next((x for x in ups[0][0].ins if x.dst is ups[0][0].ins[ups[0][1]].args[0]), None)
        if add is None or add.op != "iadd" or not isinstance(add.args[1], Const) or add.args[1].v != 1:
            continue
        do = t.args[1]
        var = do.ins[1].mode if len(do.ins) > 1 and do.ins[0].op == "load" and do.ins[0].mode == i and do.ins[1].op == "store" and do.ins[1].args[0] is do.ins[0].dst else None
        if var and sum(x.op == "store" and x.mode == var for b in blocks for x in b.ins) != 1:
            var = None
        out.append((h, blocks, i, lim, do, t.args[2], var))
    return sorted(out, key=lambda l: -len(l[1]))


def needed(f, start):
    """Variables whose value at the start of the block `start` is used later.  What is only released does not count."""
    return lives(f)[id(start)]


def lives(f):
    """The same for every block: {id of the block: names}"""
    use, define = {}, {}
    for b in f.blocks:
        counted = {x.args[0].n for x in b.ins if x.op == "release" and isinstance(x.args[0], Temp)}
        other = {a.n for x in [*b.ins, b.term] if x.op != "release" for y in x.args for a in (y if isinstance(y, tuple) else (y,)) if isinstance(a, Temp)}
        u, d = set(), set()
        for i in b.ins:
            if i.op == "load" and i.mode not in d and not (i.dst.n in counted and i.dst.n not in other):
                u.add(i.mode)
            elif i.op == "store":
                d.add(i.mode)
        use[id(b)], define[id(b)] = u, d
    live = {k: set(u) for k, u in use.items()}
    to = {id(b): [x for x in nexts(b)] for b in f.blocks}
    changed = True
    while changed:
        changed = False
        for b in reversed(f.blocks):
            new = use[id(b)] | (set().union(*(live[id(x)] for x in to[id(b)])) - define[id(b)] if to[id(b)] else set())
            if new != live[id(b)]:
                live[id(b)], changed = new, True
    return live


def study(f, funcs, loop):
    """-> Touch with .why, .sums {name: what it does}, .spans, .needs"""
    head_, blocks, i, lim, do, done, var = loop
    line = next((x.line for b in blocks for x in b.ins if x.line), 0)
    t = Touch(blocks, funcs, None, {i, var} - {None})
    t.at, t.loop, t.sums, t.needs = line, loop, {}, []
    inside = {id(b) for b in blocks}
    if any(id(x) not in inside and not (b is head_ and x is done) for b in blocks for x in b.term.args if isinstance(x, Block)) or any(b.term.op in ("ret", "reterr") for b in blocks):
        t.why.append((line, "it can be left before its end"))
    if any(b.catches or b.caught for b in blocks):
        t.why.append((line, "it handles exceptions"))
    live = needed(f, do)
    kept = {x for x in t.nulls if x in live and x not in (i, var)}
    for x in sorted(kept):
        how, bad = set(), None
        for b in blocks:
            for k, y in enumerate(b.ins):
                line = y.line or line
                if y.op == "load" and y.mode == x:
                    users = [z for z in [*b.ins, b.term] for a in z.args if a is y.dst]
                    if len(users) == 1 and users[0].op in SUMS and (users[0].args[0] is y.dst or users[0].op != "isub") and any(z.op == "store" and z.mode == x and z.args[0] is users[0].dst for z in b.ins) \
                            and sum(a is users[0].dst for z in [*b.ins, b.term] for a in z.args) == 1:
                        how.add(SUMS[users[0].op])
                    else:
                        bad = bad or y.line or line
                elif y.op == "store" and y.mode == x:
                    made = t.defs.get(getattr(y.args[0], "n", None))
                    if made is None or made.op not in SUMS or sum(isinstance(a, Temp) and t.defs[a.n].op == "load" and t.defs[a.n].mode == x for a in made.args) != 1:   # (`t += t` is no sum)
                        bad = bad or y.line or line
        name = x if x[0] != "$" else None
        if bad or len(how) != 1 or f.locals.get(x, dict(f.params).get(x)) != INT:
            what = dict(f.params, **f.locals).get(x)
            t.why.append((bad or t.at, f"a sum of floats depends on the order ('{name}')" if what == FLOAT and name and not_only(blocks, x) else f"a round needs what an earlier one left in '{name}'" if name else "a round needs something from an earlier one"))
        else:
            t.sums[x] = how.pop()
    writes = [a for a in t.access if a[0]]
    spans, seen = [], set()
    for _, r, form, ty, at in writes:
        if r is None:
            t.why.append((at, "it is not clear which list it writes to"))
        elif r[0] == "row" and r[2] is None or r[0] != "row" and form is None:
            t.why.append((at, "another round may write to the same place"))
    if not t.why:
        place = lambda r, form: (r[1], r[2]) if r and r[0] == "row" else (r, form)
        for w in writes:
            r, form = place(w[1], w[2])
            for _, r2, f2, ty, at in t.access:
                if r2 is None:
                    if same_kind(ty, w[3]):
                        t.why.append((at, "it may read what another round writes"))
                    continue
                if place(r2, f2)[0] == r and place(r2, f2)[1] != form:
                    t.why.append((at, "a round uses what another one writes"))
            k = "rows" if w[1][0] == "row" else "flat", r
            if k not in seen:
                seen.add(k)
                spans.append((k[0], True, r, form, w[3]))
        for _, r2, f2, ty, at in t.access if writes else ():
            if r2 is None:
                continue
            k = "rows" if r2[0] == "row" else "flat", place(r2, f2)[0]
            if k not in seen:
                seen.add(k)
                if any(same_kind(ty, w[3]) for w in writes):
                    spans.append((k[0], False, k[1], (), ty))
    t.spans = spans
    if len(spans) > 32 or len(t.sums) > 16:
        t.why.append((t.at, "it uses too many lists"))
    if writes and len(spans) + sum(s[0] == "rows" for s in spans) > 1:
        t.needs.append("the lists that a loop writes do not overlap with others")
    if t.sums and "+" in t.sums.values():
        t.needs.append("the sums fit in 64 bits")
    t.why.sort()
    return t


def not_only(blocks, x):
    return any(i.op in ("fadd", "fsub") for b in blocks for i in b.ins)


def same_kind(a, b):
    """Can a list or buffer of type a be, or share memory with, one of type b?"""
    if is_buf(a) or is_buf(b):
        return is_buf(a) == is_buf(b) or head(a) == "array" or head(b) == "array"
    if head(a) == "array" or head(b) == "array":
        return head(a) == head(b)
    return stored(a[1]) == stored(b[1])


def look(f, funcs, names=None):
    """[(line, [(line, why not)], [what is tested when it runs], accesses)] of the outer loops, and of the loops in those that cannot be shared"""
    out, done = [], set()
    for loop in loops(f):
        if done & {id(b) for b in loop[1]}:
            continue
        t = study(f, funcs, loop)
        if not t.why:
            done |= {id(b) for b in loop[1]}
        out.append((t.at, t.why, t.needs, [] if t.why else accesses(t)))
    return sorted(out, key=lambda x: x[0])


def accesses(t):
    """For Lean: [(write, root, number of the distance or None)]"""
    roots, offs, out = {}, {}, []
    for w, r, form, _, _ in t.access:
        r, form = (r[1], r[2]) if r and r[0] == "row" else (r, form)
        out.append((w, roots.setdefault(r, len(roots)), None if form is None else offs.setdefault(form, len(offs))))
    return list(dict.fromkeys(out))


class Proof:
    """That the iterations of these loops do not depend on each other, for Lean: [(line, accesses)]"""

    def __init__(self, name, found):
        self.name, self.found = name, found

    def text(self, label="it"):
        b = lambda x: "true" if x else "false"
        lists = ["[" + ", ".join(f"⟨{b(w)}, {r}, {'none' if o is None else f'some {o}'}⟩" for w, r, o in xs) + "]" for _, xs in self.found]
        return (f"/- {self.name}: the loops in the lines {', '.join(str(n) for n, _ in self.found)} -/\n"
                f"theorem {label}_holds : {' ∧ '.join(f'Parallel.Loop {x}' for x in lists)} :=\n  ⟨{', '.join('Parallel.loop _ (by decide)' for _ in lists)}⟩\n#print axioms {label}_holds\n").replace("⟨Parallel.loop _ (by decide)⟩", "Parallel.loop _ (by decide)")


def library():
    from ..theorems.steps import HOME
    with open(os.path.join(HOME, "parallel.lean")) as f:
        return f.read()


# ---- the function for the threads
class Quiet:
    """Copies blocks without everything that needs the interpreter"""

    def __init__(self, name, params, ret, old, cold, own=None, fixed=None, texts=None):
        """own: for a call that runs without the GIL (free.py), where lists and objects are made and counted, but by functions that need no Python: {name: name of the twin};
        fixed: {number of a string of the module: function that gives the number of a copy which is never counted}; texts: {temporary: its string}"""
        self.own, self.fixed, self.texts = own, fixed, texts
        self.f = Func(name, params, ret, quiet=True)
        self.f.ntemps = old.ntemps
        self.old, self.cold, self.to = old, cold, {}
        self.fail = Block("fail", cold=True)
        self.fail.term = Instr("reterr", [])

    def blocks(self, blocks, stop=None):
        """stop: {id of a block outside: the block that takes its place}"""
        to = self.to = {id(b): self.fail if id(b) in self.cold else Block(b.name, cold=b.cold) for b in blocks}
        to.update(stop or {})
        temps = {}

        def arg(a):
            if isinstance(a, tuple):
                return tuple(map(arg, a))
            return to.get(id(a), self.fail) if isinstance(a, Block) else temps.setdefault(a.n, Temp(a.n, a.ty)) if isinstance(a, Temp) else a
        for b in blocks:
            n = to[id(b)]
            if n is self.fail:
                continue
            for i in b.ins:
                if self.own and i.op == "release":
                    n.ins.append(Instr("rt", [arg(i.args[0])], None, "o_drop", None, i.line))
                    continue
                if self.own and i.op == "stackcheck":
                    n.ins.append(Instr("rt", [], None, "o_deep", self.fail, i.line))
                    continue
                if self.own and i.op == "rt" and i.mode == "stale" or i.op == "raiseif" and i.mode == "stale":       # the call is as good as over, as far as others can see
                    if i.op == "rt":
                        n.ins.append(Instr("copy", [Const(False, BOOL)], arg(i.dst), None, None, i.line))
                    continue
                if self.own and i.op == "konst" and i.mode in self.fixed:
                    n.ins.append(Instr("konst", [], arg(i.dst), self.fixed[i.mode](), None, i.line))
                    continue
                if self.own and i.op == "vrt" and i.mode == "method":
                    n.ins.append(Instr("vrt", [arg(a) for a in i.args[1:]], arg(i.dst) if i.dst else None, ("y_" if getattr(i.args[1], "ty", None) == BYTES else "s_") + self.texts[i.args[0].n], self.fail, i.line))
                    continue
                if i.op in COUNTING and not (self.own and i.op == "retain"):
                    continue
                if self.own and (i.op == "call" or i.op in ("rt", "vrt") and i.mode in self.own):
                    n.ins.append(Instr(i.op, [arg(a) for a in i.args], arg(i.dst) if i.dst else None, self.own.get(i.mode) if i.op != "call" else i.mode + "$o", self.fail if i.err is not None else None, i.line))
                    continue
                m = QUIET.get(i.mode, i.mode) if i.op == "rt" else i.mode + "$q" if i.op == "call" else i.mode
                err = self.fail if i.err is not None else None
                n.ins.append(Instr(i.op, [arg(a) for a in i.args], arg(i.dst) if i.dst else None, m, err, i.line))
            n.term = Instr(b.term.op, [arg(a) for a in b.term.args], line=b.term.line)
            self.f.blocks.append(n)
        used = {i.mode for b in self.f.blocks for i in b.ins if i.op in ("load", "store")}
        self.f.locals.update({x: t for x, t in {**dict(self.old.params), **self.old.locals}.items() if x in used or x in dict(self.f.params)})
        for l in self.old.loops:
            if all(id(b) in to and to[id(b)] is not self.fail for b in [l.pre, *l.blocks]):
                self.f.loops.append(Loop(to[id(l.pre)], to[id(l.head)], [to[id(b)] for b in l.blocks], l.var, l.mn, l.mx))

    def finish(self):
        self.f.blocks.append(self.fail)
        return self.f


def quiet(f, funcs):
    t = Touch(f.blocks, funcs, None, (), (f.name,))
    q = Quiet(f.name + "$q", f.params, f.ret, f, t.cold)
    q.blocks(f.blocks)
    return q.finish()


def share(funcs, wanted):
    """Splits the loops of these functions -> {function: how many}"""
    new, count = {}, {}
    for name in sorted(wanted):
        f = funcs[name]
        done = set()
        for loop in loops(f):
            if done & {id(b) for b in loop[1]}:
                continue
            t = study(f, funcs, loop)
            if t.why:
                continue
            done |= {id(b) for b in loop[1]}
            count[name] = count.get(name, 0) + 1
            for g in t.calls:
                new.setdefault(g + "$q", quiet(funcs[g], funcs))
            split(f, t, f"{name}$par{count[name]}", new)
    funcs.update(new)
    return count


def split(f, t, name, new):
    head_, blocks, i, lim, do, done, var = t.loop
    types = {**dict(f.params), **f.locals}
    sums = list(t.sums)
    body = Quiet(name, [], NONE if not sums else INT if len(sums) == 1 else ("rec", *[INT] * len(sums)), f, t.cold)
    end = Block("end_")
    body.blocks(blocks, {id(done): end})
    w = body.f
    reads = {x.mode for b in w.blocks for x in b.ins if x.op == "load"}
    live = sorted(x for x in reads if x not in t.nulls and x not in (i, lim))
    w.params = [(x, types[x]) for x in live] + [("$lo", INT), ("$hi", INT)]
    w.locals.update({**{x: types[x] for x in live}, "$lo": INT, "$hi": INT, i: INT, lim: INT})
    first = Block("start_")
    mn, mx = f.bound[i]

    def store(b, x, v):
        b.ins.append(Instr("store", [v], None, x, line=t.at))

    def emit(b, func, op, args, ty, mode=None):
        d = func.temp(ty)
        b.ins.append(Instr(op, args, d, mode, line=t.at))
        return d
    lo, hi = emit(first, w, "load", [], INT, "$lo"), emit(first, w, "load", [], INT, "$hi")
    store(first, i, lo)
    store(first, lim, hi)
    w.locals.update({mn: INT, mx: INT})
    store(first, mn, lo)
    store(first, mx, emit(first, w, "isub", [hi, Const(1, INT)], INT, "wrap"))
    w.bound = {i: (mn, mx)}
    for x in sums:
        store(first, x, Const(0, INT))
    first.term = Instr("br", [body.to[id(head_)]])
    end.term = Instr("ret", [emit(end, w, "load", [], INT, x) for x in sums] or [Const(None, NONE)])
    for b in w.blocks:                               # what was known about a sum holds for the whole one, not for a part of it
        for k, x in enumerate(b.ins):
            if x.op in ("iadd", "isub") and any(y.op == "store" and y.mode in sums and y.args[0] is x.dst for y in b.ins):
                x.mode, x.err = "trap", body.fail
    # a number that is negative is a place from the end: another round may use the same one
    writes = {(r[1] if r[0] == "row" else r) for ww, r, _, _, _ in t.access if ww}
    for b in w.blocks:
        out = []
        for x in b.ins:
            if x.op == "index" and writes:
                out.append(Instr("raiseif", [neg := w.temp(BOOL), Const("IndexError", CSTR), Const("", CSTR)], err=body.fail, line=x.line))
                out.insert(-1, Instr("icmp", [x.args[0], Const(0, INT)], neg, "lt", line=x.line))
            out.append(x)
        b.ins = out
    w.blocks[:0] = [first]
    w.blocks.append(end)
    for l in f.loops:
        if l.head is head_:
            w.loops.append(Loop(first, body.to[id(l.head)], [body.to[id(b)] for b in l.blocks], l.var, l.mn, l.mx))
    body.finish()
    new[name] = w
    # in front of the loop: share all iterations but the last one
    pre = [b for b in f.blocks if id(b) not in {id(x) for x in blocks} and head_ in b.term.args]
    land, ask, ok = Block(name + "_go"), Block(name + "_ask"), Block(name + "_ok")
    for b in pre:
        b.term.args = [ask if a is head_ else a for a in b.term.args]
    for l in f.loops:
        if l.head is head_:
            l.pre = land
    land.term = Instr("br", [head_])
    args = [emit(ask, f, "load", [], types[x], x) for x in live]
    a, b = emit(ask, f, "load", [], INT, i), emit(ask, f, "load", [], INT, lim)
    last = emit(ask, f, "isub", [b, Const(1, INT)], INT, "wrap")
    starts = [emit(ask, f, "load", [], INT, x) for x in sums]
    spans, given = [], []
    can_fail = bool(sums) or any(x.err is not None for b in w.blocks for x in b.ins)
    guard = []
    for kind, write, r, form, ty in t.spans:
        if r[0] == "var":
            o = emit(ask, f, "load", [], types[r[1]], r[1])
        else:
            o = emit(ask, f, "fget", [emit(ask, f, "load", [], types[r[1]], r[1])], r[3], r[2])
        off = Const(0, INT)
        for s, x in form or ():
            y = Const(x, INT) if type(x) is int else emit(ask, f, "load", [], INT, x)
            off = emit(ask, f, "iadd" if s > 0 else "isub", [off, y], INT, "wrap")
        size = ord({INT: "i", FLOAT: "d", BOOL: "?"}[ty[1]]) if kind == "rows" else 0 if is_buf(ty) else ELEM[ARRAY[ty[1]]][3] if head(ty) == "array" else 1 if ty[1] == BOOL else 8
        spans.append((kind == "rows" and 1 or 0, (1 if can_fail else 2) if write else 0, size))
        given += [o, off]
        if not is_buf(o.ty):
            guard.append(o)
    # a variable may still hold no list (it would be an error in the loop)
    null = None
    for o in guard:
        x = emit(ask, f, "isnull", [o], BOOL)
        null = x if null is None else emit(ask, f, "bor", [null, x], BOOL)
    call = Block(name + "_call")
    ops = "".join(t.sums[x] for x in sums)
    if null is not None:                             # (temporaries do not cross blocks: compute the arguments again)
        ask.term = Instr("cbr", [null, land, call])
        temps = {}
        for x in ask.ins:
            if x.op not in ("isnull", "bor"):
                y = copy.copy(x)
                y.args = [temps.get(z.n, z) if isinstance(z, Temp) else z for z in x.args]
                y.dst = temps[x.dst.n] = f.temp(x.dst.ty)
                call.ins.append(y)
        ask.ins = [x for x in ask.ins if x.op in ("isnull", "bor") or wants(ask.ins, x)]
        args, starts, given = ([temps.get(z.n, z) if isinstance(z, Temp) else z for z in xs] for xs in (args, starts, given))
        a, last = temps[a.n], temps[last.n]
    else:
        call.ins, ask.ins = ask.ins, []
        ask.term = Instr("br", [call])
    yes = emit(call, f, "par", [*args, a, last, *starts, *given], BOOL, (name, len(args), ops, spans))
    call.term = Instr("cbr", [yes, ok, land])
    for k, x in enumerate(sums):
        store(ok, x, emit(ok, f, "parout", [], INT, (name, k)))
    b = emit(ok, f, "load", [], INT, lim)
    store(ok, i, emit(ok, f, "isub", [b, Const(1, INT)], INT, "wrap"))
    ok.term = Instr("br", [land])
    at = next(k for k, b in enumerate(f.blocks) if b is head_)
    f.blocks[at:at] = [ask, call, ok, land]


def wants(ins, x):
    """Is x needed for one of the tests?"""
    need = set()
    for y in reversed(ins):
        if y.op in ("isnull", "bor") or y.dst and y.dst.n in need:
            need |= {a.n for a in y.args if isinstance(a, Temp)}
    return x.dst is not None and x.dst.n in need
