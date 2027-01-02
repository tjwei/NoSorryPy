"""Objects that nobody else can see need no memory of their own.

`(a - b).dot(c)` makes a Vector that is gone when the line is done.  If every reference to an object is in the variables of one call, the object can lie on
the stack of that call; LLVM then keeps its fields in registers, and often nothing is left of it.

  inline    the body of a small function that makes an object and returns it, or that puts objects into the fields of its argument (an __init__), takes the place of the call: only
            then all references are in one function;
  look      for every place that makes an object (a *site*): which variables may hold it at each point, and does it get out: into a list, a field of another object, a function
            that keeps it, Python ...  Functions that only look at an argument are known (`Sum`), and may be given an object on the stack;
  release   variables that are not used again give up their object at once: the next object of the same site then finds its place empty.  (Only where nobody can see when an
            object goes away, that is without __del__);
  lift      where it gets out only on a way that is hardly ever taken (Python does the rest, a class nobody expected), it moves to the heap there, and all variables with it.

  lend      a function that gives an argument away only on such a way may be given an object on the stack as well (`Sum.lends`).  There it moves the object to the heap, with all
            that it holds (`vrt lend`), and leaves in the old place where it is now.  Every caller looks after the call whether anything has moved (`moves`), and if so sets its
            variables right, and the fields of the objects that they lead to (`vrt mend`, `rt now`).  That later is as good as at once: library/lend.lean.

An object on the stack has a reference count as any other, but it starts at BIAS: so no `release`, wherever it is, ever takes it for a count of 0.  Those that may be the last
one for it compare with BIAS as well, and then release what the fields hold.

The object that a number becomes in a variable of type `float | None` is one of these as well.  On the stack it is no real int (the number lies where a float has it), so
only `peek` may read it, which knows the difference by the count.

What is known about a value is a set of tags: a number: the object of that site; X: any object of the heap; ("in", site): something in a field of it, which lives as long as
it does; ("p", k): parameter k, or something in its fields."""
import os
from heapq import heappop, heappush
from dataclasses import replace

from .ir import BOOL, Block, Const, FLOAT, Func, INT, Instr, OBJ, Temp, head, is_ref, stored

ON = os.environ.get("FASTPY_STACK") != "off"
CHECK = os.environ.get("FASTPY_CHECK_STACK")         # test, whenever a place is used and when the function ends, that nobody has the object that was there
BIAS = 1 << 28
X = "x"
SMALL, LARGE = 168, 4000                             # instructions of what is inlined, and of a function that this may lead to
ALIAS = {"copy", "chkty", "select"}
LOOKS = {"load", "retain", "release", "fget", "isnull", "same", "tyof", "typeis", "sole", "lapse"}
CLOSED = {"par", "parout", "frame", "faddr", "cells", "gencall"}       # not to be copied to another function
NOTHING = frozenset()
PLAIN = {INT, FLOAT, BOOL}
BOXES = {"box_float": "float", "maybe_float": "float", "box_int": "int"}
UNBOX = {"unbox_float": "float", "unbox_int": "int"}


def values(i):
    return [a for x in i.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp)]


def succ(b):
    return [a for a in b.term.args if isinstance(a, Block)]


def size(f):
    return sum(len(b.ins) for b in f.blocks if not b.cold)


def rename(i, m):
    """The arguments of i with the temporaries (numbers) and blocks (ids) of m replaced"""
    one = lambda a: m.get(a.n, a) if isinstance(a, Temp) else m.get(id(a), a) if isinstance(a, Block) else tuple(map(one, a)) if isinstance(a, tuple) else a
    return [one(a) for a in i.args]


def copy_into(g, f, pre=""):
    """Copies of the blocks of f, for g; pre: for the names of its variables and blocks"""
    m, out = {}, []
    for b in f.blocks:
        m[id(b)] = Block(pre[1:] + b.name, [], None, b.cold, b.caught, b.catches, b.rare)
    for x, t in f.locals.items():
        g.locals[pre + x] = t
    for b in f.blocks:
        c = m[id(b)]
        for i in [*b.ins, b.term]:
            args = rename(i, m)
            j = replace(i, args=args, err=m.get(id(i.err), i.err), mode=pre + i.mode if pre and i.op in ("load", "store", "chkset") else i.mode)
            if i.dst:
                m[i.dst.n] = j.dst = g.temp(i.dst.ty)
            c.ins.append(j)
        c.term = c.ins.pop()
        out.append(c)
    return out, m


def twin(f):
    g = Func(f.name, f.params, f.ret, f.entry, quiet=f.quiet, maybe=f.maybe, lower=f.lower)
    g.blocks, m = copy_into(g, f)
    g.fault, g.moved = m.get(id(f.fault)), set(getattr(f, "moved", ()))
    return g


def inline(g, b, k, f, n):
    """The call number k in the block b of g becomes the body of f.  -> the block where g goes on"""
    call, pre = b.ins[k], f"$i{n}_"
    rest = Block(f"{b.name}_i{n}", b.ins[k + 1:], b.term, b.cold, False, b.catches, b.rare)
    body, m = copy_into(g, f, pre)
    g.moved |= {pre + x for x in getattr(f, "moved", ())}
    b.ins, first = b.ins[:k], []

    def slot(x, t):
        g.locals[x] = t
        g.moved.add(x)
        return x
    # what is used on both sides (temporaries do not cross blocks)
    made = {i.dst.n: i.dst for i in b.ins if i.dst}
    m2 = {}
    for i in [*rest.ins, rest.term]:
        for a in values(i):
            if a.n in made and a.n not in m2:
                x = slot(f"$t{n}_{a.n}", a.ty)
                m2[a.n] = t = g.temp(a.ty)
                b.ins.append(Instr("store", [a], mode=x, line=call.line))
                first.append(Instr("load", [], t, x, line=call.line))
    for (x, t), a in zip(f.params, call.args):
        b.ins.append(Instr("store", [a], mode=pre + x, line=call.line))
    b.term, b.catches = Instr("br", [body[0]], line=call.line), False
    # results
    ts = [t for t in (f.ret[1:] if head(f.ret) == "rec" else [f.ret] if f.ret != "none" else [])]
    out = [slot(f"$r{n}_{j}", t) for j, t in enumerate(ts)] if call.dst else []
    for c in body:
        if c.term.op == "ret":
            c.ins += [Instr("store", [a], mode=x, line=c.term.line) for x, a in zip(out, c.term.args)]
            c.term = Instr("br", [rest], line=c.term.line)
        elif c.term.op == "reterr":
            c.term = Instr("br", [call.err], line=c.term.line)
    if call.dst and head(f.ret) == "rec":
        for i in rest.ins:
            if i.op == "part" and i.args[0] is call.dst:
                i.op, i.args, i.mode = "load", [], out[i.mode]
    elif call.dst:
        m2[call.dst.n] = t = g.temp(call.dst.ty)
        first.append(Instr("load", [], t, out[0], line=call.line))
    for i in [*rest.ins, rest.term]:
        i.args = rename(i, m2)
    rest.ins[:0] = first
    at = g.blocks.index(b)
    g.blocks[at + 1:at + 1] = [*body, rest]
    return rest


class Sum:
    """What a caller has to know of a function"""
    def __init__(self):
        self.keeps, self.fills, self.gives, self.lends, self.makes = set(), set(), set(), set(), False
        # parameters that it may put somewhere (lends: only where hardly anybody comes, and it moves them to the heap before); those into whose fields it puts objects; those that it may return; does it return an object that it made?


class Look:
    """Where the objects of the sites of f can be"""

    def __init__(self, f, sums, sites, boxes, none, quiet, can=None):
        """sites: {id of an instruction: number}; boxes: {number: "int" or "float"}, for those that are only a number; none: which object of the table is None; can(type): may an object of this type be on the stack of a caller?  (None: nothing is lent)"""
        self.f, self.sums, self.sites, self.boxes, self.none, self.quiet = f, sums, sites, boxes, none, quiet
        self.types = {**f.locals, **dict(f.params)}
        self.nones = {i.dst.n for b in f.blocks for i in b.ins if i.op == "konst" and i.mode == none}
        self.out, self.sum = set(), Sum()            # sites that have to be on the heap
        self.can = {k for k, (_, t) in enumerate(f.params) if is_ref(t) and can(t)} if can else set()
        self.lends = set()                           # ids of instructions that give away what may be on the stack of a caller
        self.lent = set()                            # ids of calls after which something that a variable leads to may have moved
        self.lifts = {}                              # id of an instruction -> sites that move to the heap before it
        self.refs = {x for x, t in f.locals.items() if is_ref(t)} | {x for x, t in f.params if is_ref(t)}
        self.owned = set()                           # variables that count as a reference of their own
        self.only = set()                            # `load`s whose value is only released
        self.last = {}                               # id of a `release` -> the variable that then holds nothing any more, although nobody sets it to null (at the end of a function)
        moved = getattr(f, "moved", ())
        for b in f.blocks:
            where, uses = {}, {}
            for i in b.ins:
                for a in values(i):
                    if a.n in where:
                        uses.setdefault(a.n, []).append(i.op)
                if i.op == "load" and i.mode in self.refs and i.mode not in moved:
                    where[i.dst.n] = i
            for a in values(b.term):
                uses.setdefault(a.n, []).append("ret")
            for n, i in where.items():
                if "release" in uses.get(n, ()):
                    self.owned.add(i.mode)
                    if set(uses[n]) == {"release"}:
                        self.only.add(id(i))
            now = {}
            for i in b.ins:
                if id(i) in self.only:
                    now[i.dst.n] = i.mode
                elif i.op == "store":
                    now = {n: x for n, x in now.items() if x != i.mode}
                elif i.op == "release" and isinstance(i.args[0], Temp) and i.args[0].n in now:
                    self.last[id(i)] = now[i.args[0].n]
        self.plans = {}
        self.live()
        self.run()

    # ---- which variables are looked at later
    def before(self, b, at):
        """Live variables before each instruction of b, given those at its end; the last one: before the terminator"""
        out, at = [None] * (len(b.ins) + 1), set(at)
        out[-1] = frozenset(at)
        for k in range(len(b.ins) - 1, -1, -1):
            i = b.ins[k]
            if i.op == "store":
                at.discard(i.mode)
            elif i.op == "load" and i.mode in self.refs and id(i) not in self.only:
                at.add(i.mode)
            if i.err is not None:
                at |= self.into[id(i.err)]
            out[k] = frozenset(at)
        return out

    def live(self):
        self.into = {id(b): NOTHING for b in self.f.blocks}
        # (loads whose value is only released count for variables that own nothing)
        change = True
        while change:
            change = False
            for b in reversed(self.f.blocks):
                new = self.before(b, set().union(*(self.into[id(s)] for s in succ(b))))[0]
                if new != self.into[id(b)]:
                    self.into[id(b)], change = new, True
        self.lives = {id(b): self.before(b, set().union(*(self.into[id(s)] for s in succ(b)))) for b in self.f.blocks}

    # ---- tags
    # (a state says of each variable what it may hold, and of each site, under its number, what the fields of its object may hold)
    def inside(self, st, tags):
        """All that lives as long as an object with these tags"""
        out, todo = set(tags), [t for t in tags if type(t) is int]
        while todo:
            s = todo.pop()
            out.add(("in", s))
            for t in st.get(s, NOTHING):
                if type(t) is int and t not in out:
                    out.add(t)
                    todo.append(t)
        return out

    def family(self, st, tags):
        """The sites among the tags with those that they hold, and that hold them"""
        out, old = {t for t in self.inside(st, tags) if type(t) is int}, None
        while old != len(out):
            old = len(out)
            out |= {s for s, c in st.items() if type(s) is int and c & out}
            out |= {t for t in self.inside(st, out) if type(t) is int}
        return out

    def field(self, st, tags):
        out = set()
        for t in tags:
            if type(t) is int:
                out |= {("in", t)} | {c for c in st.get(t, NOTHING) if c != X}
            else:
                out.add(t)
        return frozenset(out)

    def escape(self, st, tags, i, b):
        """A value with these tags gets out by i"""
        s = self.family(st, tags)
        rare = (b.cold or b.rare) and i.err is not None and i.op != "ret"
        for t in set(tags).union(*(st.get(x, NOTHING) for x in s)):
            if isinstance(t, tuple) and t[0] == "p":
                if rare and t[1] in self.can:
                    self.sum.lends.add(t[1])
                    self.lends.add(id(i))
                else:
                    self.sum.keeps.add(t[1])
        if s:
            if rare:
                self.lifts.setdefault(id(i), set()).update(s)
            else:
                self.out |= s

    def hot(self, tags):
        """Can a value with these tags be on the stack?"""
        return any(type(t) is int or isinstance(t, tuple) and t[0] == "p" and t[1] in self.can for t in tags)

    def shaky(self, st, live):
        """The variables that have to be set right when something has moved"""
        return tuple(sorted(x for x, tags in st.items() if type(x) is not int and (x in live or x in self.owned) and self.hot(tags)))

    def step(self, i, b, st, tmp):
        """st: variable -> tags, tmp: number of a temporary -> tags"""
        tags = lambda a: tmp.get(a.n, NOTHING) if isinstance(a, Temp) else NOTHING
        op = i.op
        if id(i) in self.last:
            st.pop(self.last[id(i)], None)
        if op == "store":
            if i.mode in self.refs:
                t = tags(i.args[0])
                if t:
                    st[i.mode] = t
                else:
                    st.pop(i.mode, None)             # (only variables that hold something are in the state)
            return
        if op == "load":
            if i.mode in self.refs:
                tmp[i.dst.n] = st.get(i.mode, NOTHING)
            return
        r = None
        if op in ALIAS:
            r = frozenset().union(*map(tags, i.args[:1] if op == "chkty" else i.args))
        elif op == "fget":
            r = self.field(st, tags(i.args[0]))
        elif op == "fset":
            if is_ref(i.args[1].ty):
                into, v = tags(i.args[0]), tags(i.args[1])
                for t in into:
                    if type(t) is int:
                        if t in self.inside(st, v):  # one that holds itself would never go away
                            self.out.add(t)
                        st[t] = st.get(t, NOTHING) | v
                    elif isinstance(t, tuple) and t[0] == "p":
                        self.sum.fills.add(t[1])
                if not into or any(type(t) is not int for t in into):
                    self.escape(st, v, i, b)
        elif op == "call":
            s, back, lent = self.sums.get(i.mode), set(), set()
            for k, a in enumerate(i.args):
                t = tags(a)
                if t:
                    if s is None or k in s.keeps or k in s.fills:
                        self.escape(st, t, i, b)
                    elif k in s.lends:
                        lent |= self.inside(st, t)
                    if s is not None and k in s.gives:
                        back |= self.inside(st, t)
            if self.hot(lent):
                self.lent.add(id(i))
                self.sum.lends |= {t[1] for t in lent if isinstance(t, tuple) and t[0] == "p" and t[1] in self.can}
                for d in st, tmp:                    # they may be on the heap now
                    for x, ts in d.items():
                        if any(type(t) is int and t in lent for t in ts):
                            d[x] = ts | {X}
            r = tmp[i.dst.n if i.dst else None] = frozenset(back | {X})        # (also for several results)
        elif op == "part":
            r = tags(i.args[0])
        elif op == "same":                           # which object a number is, nobody may know; but it is not None
            for a, o in (i.args, i.args[::-1]):
                if not (isinstance(o, Const) or o.n in self.nones):
                    self.escape(st, [t for t in tags(a) if t in self.boxes or isinstance(t, tuple) and t[0] == "p" and self.number(a.ty)], i, b)
        elif op == "rt" and i.mode in UNBOX:
            self.escape(st, [t for t in tags(i.args[0]) if self.boxes.get(t) != UNBOX[i.mode]], i, b)
        elif op in LOOKS or op == "rt" and i.mode == "isa":
            pass
        elif op == "ret":
            for a in i.args:
                for t in tags(a):
                    if isinstance(t, tuple) and t[0] == "p":
                        self.sum.gives.add(t[1])
                    elif type(t) is int:
                        self.sum.makes = True
                self.escape(st, [t for t in tags(a) if type(t) is int], i, b)
        elif op == "rt" and id(i) in self.sites:
            r = frozenset([self.sites[id(i)]])
            st[self.sites[id(i)]] = NOTHING
        else:
            for a in values(i):
                if tags(a):
                    self.escape(st, tags(a), i, b)
        if id(i) in self.lifts:                      # from here on they are on the heap
            gone = self.lifts[id(i)]
            new = lambda ts: frozenset(X if t in gone or isinstance(t, tuple) and t[0] == "in" and t[1] in gone else t for t in ts)
            for d in st, tmp:
                for x, ts in d.items():
                    if ts and not gone.isdisjoint({t[1] if isinstance(t, tuple) else t for t in ts}):
                        d[x] = new(ts)
            r = r and new(r)
        if i.dst is not None and is_ref(i.dst.ty):
            if r is None:
                r = frozenset([X] + [t for a in values(i) for t in tags(a) if isinstance(t, tuple) and t[0] == "in"])
            tmp[i.dst.n] = r

    def number(self, t):
        """Can a t be one of the boxes?"""
        return head(t) not in ("obj", "list", "dict", "set", "frozenset", "array", "fn") and not (head(t) == "opt" and head(t[1]) in ("obj", "list", "dict", "set", "frozenset"))

    def holds(self, st):
        """Variables that may hold an object of a site"""
        return [x for x, tags in st.items() if x in self.owned and any(type(t) is int for t in tags)] if self.sites else ()

    def dead(self, st, tmp, live, later, some):
        """Those of `some` (see `holds`) that can give it up here.  later: numbers of the temporaries that are used again"""
        out, loose = [], None
        for x in some:
            if x in live:
                continue
            tags = st[x]
            if X not in tags or self.quiet(self.types[x]):
                held = self.inside(st, tags)
                if loose is None:                    # what variables hold that own nothing
                    loose = [ts for y, ts in st.items() if y in live and y not in self.owned]
                if not any(not held.isdisjoint(ts) for ts in loose) and not any(not held.isdisjoint(tmp.get(n, NOTHING)) for n in later):
                    out.append(x)
        return out

    def walk(self, b, note=None):
        """The state at the end of b.  note(k, names): what is given up before instruction k"""
        st, tmp = dict(self.state[id(b)]), {}
        lives, sent = self.lives[id(b)], []
        plan = self.plans.get(id(b))
        if plan is None:                             # each instruction with: is its result used in b? the temporaries that nobody uses after it; may it change `st`? has it only to do with numbers?
            ends = {}
            for k, i in enumerate([*b.ins, b.term]):
                for a in values(i):
                    ends[a.n] = k
            plan = self.plans[id(b)] = [(i, i.dst is not None and ends.get(i.dst.n, -1) > k, tuple({a.n for a in values(i) if ends[a.n] <= k}),
                                         i.op in ("store", "fset", "call") or id(i) in self.sites or id(i) in self.last,
                                         i.op not in ("store", "load", "call") and id(i) not in self.last and all(a.ty in PLAIN for a in (*values(i), *([i.dst] if i.dst is not None else ())))) for k, i in enumerate([*b.ins, b.term])]
        later, some = set(), self.holds(st)
        for k, (i, used, over, changes, idle) in enumerate(plan):
            gone = self.dead(st, tmp, lives[k], later, some) if some else ()
            for x in gone:
                del st[x]
            if gone and note:
                note(k, gone)
            if idle:
                if gone:
                    some = self.holds(st)
                if i.err is not None:
                    sent.append((i.err, dict(st)))
                continue
            if id(i) in self.sites:                  # its place has to be empty
                s, after = self.sites[id(i)], lives[min(k + 1, len(b.ins))]
                for x, tags in list(st.items()):
                    if type(x) is not int and s in self.inside(st, tags):
                        if x in self.owned or x in after:
                            self.out.add(s)
                            break
                        del st[x]
                if any(s in self.inside(st, tmp.get(n, NOTHING)) for n in later):
                    self.out.add(s)
            # (what happens to them before the exception is part of the step: lifts)
            self.step(i, b, st, tmp)
            if gone or changes or id(i) in self.lifts:
                some = self.holds(st)
            if i.err is not None:
                sent.append((i.err, dict(st)))
            if used:
                later.add(i.dst.n)
            if over:
                later.difference_update(over)
        return sent + [(s, st) for s in succ(b)]

    def run(self):
        f = self.f
        self.state = {id(f.blocks[0]): {x: frozenset([("p", k)]) for k, (x, t) in enumerate(f.params) if is_ref(t)}}
        old, at_block = None, {id(b): k for k, b in enumerate(f.blocks)}
        while old != (old := sum(map(len, self.lifts.values()))):
            todo = [0]                               # (the first ones first: then what comes before a block is known, except for loops)
            if old:
                todo = [k for k, b in enumerate(f.blocks) if id(b) in self.state]
            inside = set(todo)
            while todo:
                k = heappop(todo)
                b = f.blocks[k]
                inside.discard(k)
                for s, st in self.walk(b):
                    at = self.state.get(id(s))
                    if at is None:
                        self.state[id(s)], new = dict(st), True
                    else:
                        new = False
                        for x, tags in st.items():
                            if not tags <= at.get(x, NOTHING):
                                at[x], new = at.get(x, NOTHING) | tags, True
                    k = at_block[id(s)]
                    if new and k not in inside:
                        inside.add(k)
                        heappush(todo, k)


class Stack:
    def __init__(self, funcs, table, classes, lend=False):
        from .exact import plain_type
        self.funcs, self.classes, self.plain_type = funcs, classes, plain_type
        self.names, self.table = {k: key[-1] for key, k in table.items() if key[0] == "class"}, table
        self.none = table.get(("const", "NoneType", None))
        self.calm = {}
        self.todo = [n for n, f in funcs.items() if not f.entry and not f.quiet and f.blocks and not any(i.op in ("frame", "faddr") for b in f.blocks for i in b.ins)]
        self.sums, self.body, self.count, self.lend, self.made = {}, {}, 0, lend, set()

    def quiet(self, t):
        """Can a t go away without anybody noticing?"""
        if self.plain_type(t):
            return True
        if not isinstance(t, tuple) or t[0] not in ("obj", "list", "dict", "set", "frozenset", "opt", "tuple"):
            return False
        if t[0] != "obj":
            return all(map(self.quiet, t[1:]))
        if t[1] not in self.classes:
            return False
        if t[1] not in self.calm:
            self.calm[t[1]] = True
            self.calm[t[1]] = all("__del__" not in c.methods and all(self.quiet(u) for _, u in c.fields.values()) for x in self.classes[t[1]].below() for c in x.mro())
        return self.calm[t[1]]

    def fresh(self, b, i, defs):
        """The class of the object that i makes, if it could lie on the stack"""
        if i.op == "rt" and i.mode in BOXES:
            return (BOXES[i.mode],)
        d = defs.get(i.args[0].n) if i.op == "rt" and i.mode == "new" and isinstance(i.args[0], Temp) else None
        n = self.names.get(d.mode) if d is not None and d.op == "konst" else None
        return n if n in self.classes and self.quiet(("obj", n)) else None

    def can(self, t):
        """May an object of this type be on the stack of some function?"""
        if head(t) == "opt":
            return self.can(t[1])
        if head(t) == "obj" and isinstance(t, tuple):
            return t[1] not in self.classes or any(x.name in self.made for x in self.classes[t[1]].below())
        return t == OBJ or head(t) == "any"

    def sites(self, f):
        out = {}
        for b in f.blocks:
            if not b.cold:
                defs = {i.dst.n: i for i in b.ins if i.op == "konst"}
                for i in b.ins:
                    n = self.fresh(b, i, defs)
                    if n:
                        out[id(i)] = len(out) + 1, n
        return out

    def order(self):
        """Callees first; those that can call themselves are never inlined"""
        calls = {n: {i.mode for b in self.funcs[n].blocks for i in b.ins if i.op == "call"} & set(self.todo) for n in self.todo}
        done, out, self.loops = set(), [], set()

        def reach(n):
            seen, todo = set(), [n]
            while todo:
                for c in calls[todo.pop()] - seen:
                    seen.add(c)
                    todo.append(c)
            return seen
        for n in self.todo:
            if n in reach(n):
                self.loops.add(n)
        for n in self.todo:
            todo = [(n, False)]
            while todo:
                m, end = todo.pop()
                if end:
                    out.append(m)
                elif m not in done:
                    done.add(m)
                    todo.append((m, True))
                    todo += [(c, False) for c in sorted(calls[m])]
        return out

    def look(self, f):
        """What is known when the objects that get out are on the heap; the other sites"""
        sites, makes = self.sites(f), False
        while True:
            L = Look(f, self.sums, {k: s for k, (s, _) in sites.items()}, {s: n[0] for s, n in sites.values() if isinstance(n, tuple)}, self.none, self.quiet, self.can if self.lend else None)
            makes = L.sum.makes = makes or L.sum.makes
            L.out |= {s for l in L.lifts.values() if len(l) > 64 for s in l}
            if not L.out:
                return L, sites
            sites = {k: v for k, v in sites.items() if v[0] not in L.out}

    def wanted(self, i):
        """Is there something to gain if the body of this function takes the place of the call?"""
        s, g = self.sums.get(i.mode), self.body.get(i.mode)
        if s is None or g is None or self.funcs[i.mode].loud or i.mode in self.loops or i.err is None or size(g) > SMALL or any(j.op in CLOSED for b in g.blocks for j in b.ins):
            return False
        return s.makes or bool(s.fills)

    def merge(self, f):
        """f, with the functions that make objects for it inside; or f itself"""
        g = None
        if size(f) > LARGE:
            return f
        k = 0
        while k < len((g or f).blocks):
            b, j = (g or f).blocks[k], 0
            while j < len(b.ins) and not b.cold:
                i = b.ins[j]
                if i.op == "call" and i.mode != f.name and self.wanted(i) and (g is None or size(g) < LARGE):
                    if g is None:
                        g = twin(f)
                        b = g.blocks[k]
                    self.count += 1
                    inline(g, b, j, self.body[i.mode], self.count)
                    # (what was inlined has been through this already)
                    k += len(self.body[i.mode].blocks) + 1
                    b, j = g.blocks[k], 0
                    continue
                j += 1
            k += 1
        return g or f

    def go(self):
        order = self.order()
        self.made = {n for f in order for _, n in self.sites(self.funcs[f]).values() if type(n) is str}
        if not any(self.sites(self.funcs[n]) for n in order):
            return 0
        for n in order:                              # nothing is known about recursive functions until they are looked at; at first nothing they do is a problem
            if n in self.loops:
                self.sums[n] = Sum()
        for n in order:
            self.body[n] = self.merge(self.funcs[n])
            self.sums[n] = self.look(self.body[n])[0].sum
        change = bool(self.loops)
        while change:
            change = False
            for n in order:
                s, old = self.look(self.body[n])[0].sum, self.sums[n]
                if s.__dict__ != old.__dict__:
                    s.keeps |= old.keeps
                    s.fills |= old.fills
                    s.gives |= old.gives
                    s.lends |= old.lends
                    s.makes |= old.makes
                    change = change or s.__dict__ != old.__dict__
                    self.sums[n] = s
        total = 0
        for n in order:
            for f in [self.body[n]] * (self.body[n] is not self.funcs[n]) + [self.funcs[n]]:
                k = self.place(f if f is self.funcs[n] else twin(f))
                if k is not None:
                    total += k
                    break
        return total

    def place(self, f):
        """Puts the objects of f on the stack where that is right.  -> how many sites; None: f stays as it is"""
        L, sites = self.look(f)
        if not sites and not L.lends and not L.lent:
            return None
        cls = {s: n for s, n in sites.values()}
        fields = {n: () if isinstance(n, tuple) else sorted(self.classes[n].fields.values()) for n in cls.values()}
        words = {s: max(1, len(fields[n])) for s, n in cls.items()}
        used = {s: k for k, s in enumerate(sorted(cls))}

        def where(s, out, line):
            t = f.temp(OBJ if isinstance(cls[s], tuple) else ("obj", cls[s]))
            out.append(Instr("place", [], t, (used[s], words[s]), line=line))
            return t

        def drop(v, tags, out, line):
            names = sorted({cls[t] for t in tags if type(t) is int}, key=str)
            out.append(Instr("release", [v], mode=("stack", *((n if type(n) is str else n[0], tuple((k, stored(t)) for k, t in fields[n] if is_ref(stored(t)))) for n in names)), line=line))
        for b in f.blocks:
            if id(b) not in L.state:
                continue
            given = {}
            L.walk(b, lambda k, names: given.setdefault(k, []).extend(names))
            st, tmp, out, m = dict(L.state[id(b)]), {}, [], {}
            warm = lambda: frozenset(m[n].n if n in m else n for n, tags in tmp.items() if L.hot(tags))      # temporaries that may be on the stack
            for k, i in enumerate([*b.ins, b.term]):
                for x in given.get(k, ()):
                    t = f.temp(f.locals.get(x) or dict(f.params)[x])
                    out += [Instr("load", [], t, x, line=i.line), Instr("store", [Const(None, t.ty)], mode=x, line=i.line)]
                    drop(t, st.pop(x), out, i.line)
                if id(i) in L.lends:                 # (with all that they hold; those that hold them are among the sites)
                    old = f.temp(INT)
                    cells = [where(s, out, i.line) for s in sorted(L.lifts.get(id(i), ()))]
                    out += [Instr("moves", [], old, line=i.line),
                            Instr("vrt", [*{a.n: m.get(a.n, a) for a in values(i) if L.hot(tmp.get(a.n, NOTHING))}.values(), *cells], None, "lend", i.err, i.line),
                            Instr("mend", [old], None, (L.shaky(st, L.lives[id(b)][k]), L.shaky(st, L.into[id(i.err)]), warm()), line=i.line)]
                elif id(i) in L.lifts:
                    gone = sorted(L.lifts[id(i)])
                    if gone:                         # (at most 64, see n_lift)
                        cells = [where(s, out, i.line) for s in gone]
                        out.append(Instr("vrt", cells, None, "lift", i.err, i.line))
                        for x, tags in [(x, t) for x, t in st.items() if type(x) is not int]:
                            for s, c in zip(gone, cells):
                                if s in tags:
                                    ty = f.locals.get(x) or dict(f.params)[x]
                                    t, u = f.temp(ty), f.temp(ty)
                                    out += [Instr("load", [], t, x, line=i.line), Instr("moved", [t, c], u, line=i.line), Instr("store", [u], mode=x, line=i.line)]
                        for n, tags in list(tmp.items()):
                            for s, c in zip(gone, cells):
                                if s in tags and any(a.n == n for j in [i, *b.ins[k + 1:], b.term] for a in values(j)):
                                    v = m.get(n) or n
                                    v = v if isinstance(v, Temp) else next(j.dst for j in b.ins if j.dst and j.dst.n == n)
                                    m[n] = u = f.temp(v.ty)
                                    out.append(Instr("moved", [v, c], u, line=i.line))
                tags = tmp.get(i.args[0].n, NOTHING) if i.op == "release" and isinstance(i.args[0], Temp) else NOTHING
                known, i.args = i.args, rename(i, m) if m else i.args
                if id(i) in L.sites:
                    n = cls[L.sites[id(i)]]
                    p = where(L.sites[id(i)], out, i.line)
                    if CHECK:
                        out.append(Instr("vacant", [p], mode="check", line=i.line))
                    if isinstance(n, tuple):
                        t = f.temp(OBJ)
                        out += [Instr("konst", [], t, self.table.setdefault(("type", "str", n[0]), len(self.table))), Instr("number", [p, t, i.args[-1]], None, n[0], line=i.line)]
                        if len(i.args) == 2:         # maybe_float
                            t, c = f.temp(OBJ), f.temp(BOOL)
                            out += [Instr("konst", [], t, self.none), Instr("icmp", [i.args[0], Const(0, INT)], c, "ne"), Instr("select", [c, p, t], i.dst, line=i.line)]
                            if CHECK:                # (None: nobody has the number that is there now)
                                q = f.temp(OBJ)
                                out.append(Instr("select", [c, t, p], q, line=i.line))
                                drop(q, {L.sites[id(i)]}, out, i.line)
                            p = None
                    else:
                        out.append(Instr("fresh", [p, i.args[0]], None, tuple(stored(t) for _, t in fields[n]), line=i.line))
                    if p is not None:
                        out.append(Instr("copy", [p], i.dst, line=i.line))
                elif i.op == "rt" and i.mode in UNBOX and any(type(t) is int for t in tmp.get(known[0].n, NOTHING)):
                    out.append(replace(i, op="peek", mode=UNBOX[i.mode]))
                elif any(type(t) is int for t in tags):
                    drop(i.args[0], tags, out, i.line)
                elif id(i) in L.lent:
                    old = f.temp(INT)
                    out += [Instr("moves", [], old, line=i.line), i, Instr("mend", [old], None, (L.shaky(st, L.lives[id(b)][k + 1]), L.shaky(st, L.into[id(i.err)]) if i.err else (), warm()), line=i.line)]
                else:
                    out.append(i)
                new, i.args = i.args, known
                if id(i) not in L.sites:
                    L.step(i, b, st, tmp)
                else:
                    for x, ts in list(st.items()):
                        if type(x) is not int and L.sites[id(i)] in L.inside(st, ts):
                            del st[x]
                    L.step(i, b, st, tmp)
                i.args = new
            b.term = out.pop()
            if CHECK and b.term.op in ("ret", "reterr"):
                for s in sorted(cls):
                    out.append(Instr("vacant", [where(s, out, 0)], mode="check"))
            b.ins = out
        start = []
        for s in sorted(cls):
            start.append(Instr("vacant", [where(s, start, 0)]))
        f.blocks[0].ins[:0] = start
        self.mend(f)
        self.funcs[f.name] = f
        return len(cls)

    def mend(self, f):
        """`mend` becomes: if something has moved, set the variables and temporaries right, and what they hold.  Where the instruction before it fails, on the way out"""
        blocks, outs = [], {}

        def right(xs, out):
            """Loads the variables xs; sets right what they lead to"""
            old = []
            for x in xs:
                old.append(f.temp(types[x]))
                out.append(Instr("load", [], old[-1], x))
            out.append(Instr("vrt", old, None, "mend"))
            for x, a in zip(xs, old):
                t = f.temp(types[x])
                out += [Instr("rt", [a], t, "now"), Instr("store", [t], mode=x)]
        types = {**f.locals, **dict(f.params)}
        for b in f.blocks:
            blocks.append(b)
            k = 0
            while k < len(b.ins):
                i = b.ins[k]
                if i.op != "mend":
                    k += 1
                    continue
                (xs, ys, warm), did, n = i.mode, b.ins[k - 1], len(blocks)
                if did.err is not None and ys:
                    key = id(did.err), ys
                    if key not in outs:
                        outs[key] = e = Block(f"mend{n}_out", [], Instr("br", [did.err], line=i.line), True, did.err.caught)
                        right(ys, e.ins)
                        blocks.append(e)
                    did.err = outs[key]
                made, rest = {j.dst.n: j.dst for j in b.ins[:k] if j.dst}, b.ins[k + 1:]
                b.ins = b.ins[:k]
                b.ins += [j for j in rest if j.op == "part" and j.args[0].n in made]
                made.update({j.dst.n: j.dst for j in b.ins[k:]})
                rest = [j for j in rest if j.op != "part" or j.args[0].n not in made]
                later = {a.n: made[a.n] for j in [*rest, b.term] for a in values(j) if a.n in made}
                loose = [t for t in later.values() if t.n in warm]
                if not xs and not loose:
                    b.ins[k:] = [*b.ins[k:], *rest]
                    continue
                names, first, m = {}, [], {}
                for t in later.values():
                    x = names[t.n] = f"$m{n}_{t.n}"
                    f.locals[x] = types[x] = t.ty
                    b.ins.append(Instr("store", [t], mode=x, line=i.line))
                    m[t.n] = u = f.temp(t.ty)
                    first.append(Instr("load", [], u, x, line=i.line))
                go = Block(f"mend{n}_go", [*first, *rest], b.term, b.cold, False, b.catches, b.rare)
                for j in [*rest, b.term]:
                    j.args = rename(j, m)
                    if j.op == "mend":               # (the next one has to know the new names as well)
                        j.mode = *j.mode[:2], frozenset(m[n].n if n in m else n for n in j.mode[2])
                slow = Block(f"mend{n}", [], Instr("br", [go], line=i.line), True)
                right([*xs, *(names[t.n] for t in loose)], slow.ins)
                now, c = f.temp(INT), f.temp(BOOL)
                b.ins += [Instr("moves", [], now, line=i.line), Instr("icmp", [now, i.args[0]], c, "ne", line=i.line)]
                b.term = Instr("cbr", [c, slow, go], line=i.line)
                blocks += [slow, go]
                b, k = go, 0
        f.blocks[:] = blocks


def place(funcs, table, classes, lend=False):
    """-> how many places that make an object now use the stack"""
    return Stack(funcs, table, classes, lend).go() if ON else 0
