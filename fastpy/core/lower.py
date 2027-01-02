"""Typed AST -> IR.  Python's rules (evaluation order, floor division, negative
indices, who owns a reference) are written out here, once, for every backend.

Values: temporaries and constants of the IR, and for tuples `Tup` (one value for
each item) or `Boxed` (a tuple object that came out of a container)."""
import ast
import builtins
import math
from contextlib import contextmanager, nullcontext

from .check import apart, least, native_storage, MATH2, METHODS, MODULE, Default, Given, imports, open_, wide
from . import blind, rand, resume, stale
from .keys import keyed
from .ir import (ARRAY, LIMITS, ANY, BOOL, BYTES, CHAR, FLOAT, INT, NONE, OBJ, RT, STR, CSTR, ENT, VRT, Block, Const, Func, Instr, Loop, MATH, Temp, ELEM, ELEMS, EXC, SCALAR,
                 dict_kinds, head, is_buf, is_list, is_named, is_opt, is_ref, is_set, is_sub, is_tuple, kind, plain_list, results, show, stored)

PRED = {ast.Lt: "lt", ast.LtE: "le", ast.Eq: "eq", ast.NotEq: "ne", ast.Gt: "gt", ast.GtE: "ge"}
RICH = {"lt": 0, "le": 1, "eq": 2, "ne": 3, "gt": 4, "ge": 5}
IBIN = {ast.Add: "iadd", ast.Sub: "isub", ast.Mult: "imul", ast.BitAnd: "iand", ast.BitOr: "ior", ast.BitXor: "ixor"}
FBIN = {ast.Add: "fadd", ast.Sub: "fsub", ast.Mult: "fmul"}
WRAP = (ast.Add, ast.Sub, ast.Mult, ast.BitAnd, ast.BitOr, ast.BitXor)
# operations on objects, by their number in rt_obj.c
OBIN = {ast.Add: 0, ast.Sub: 1, ast.Mult: 2, ast.Mod: 3, ast.BitAnd: 4, ast.BitOr: 5, ast.BitXor: 6}
DYNAMIC = {**OBIN, ast.Div: 7, ast.FloorDiv: 8, ast.MatMult: 9, ast.LShift: 10, ast.RShift: 11, ast.Pow: 12}
PURE = {"len", "range", "abs", "min", "max", "int", "float", "bool", "ord", "chr", "sum", "any", "all", "enumerate", "zip", "reversed", "round", "divmod", "isinstance", "str"}
ZERO, TRUE = Const(0, INT), Const(True, BOOL)
NIL = Const(None, NONE)
FS = "frozenset", INT
I = lambda v: Const(int(v), INT)
NAMES = {STR: "str", BYTES: "bytes", "list": "list", "dict": "dict", "set": "set", "frozenset": "frozenset", "tuple": "tuple"}


class Tup:
    """A tuple as separate values.  kept: the object that they came from, if the variable has kept it, or null"""
    __slots__ = ("items", "ty", "kept")

    def __init__(self, items, ty=None, kept=None):
        self.items, self.ty, self.kept = items, ty or ("tuple", *(v.ty for v in items)), kept


def used_whole(d):
    """The variables whose value is used as a whole somewhere in the function d, not only x[i], x.y and a, b = x; and those of them that are never taken apart
    and get what a list or dict holds, where the object exists already"""
    out, parts, other = set(), set(), set()
    up = {id(c): n for n in ast.walk(d) if isinstance(n, ast.Compare) and all(isinstance(o, (ast.Is, ast.IsNot)) for o in n.ops) for c in ast.iter_child_nodes(n)
          if all(isinstance(x, ast.Constant) and x.value is None for x in n.comparators)}         # (x is None looks at no object)
    for n in ast.walk(d):
        if isinstance(n, (ast.Attribute, ast.Subscript, ast.Starred)) or isinstance(n, ast.Assign) and all(isinstance(t, (ast.Tuple, ast.List)) for t in n.targets):
            if not (isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Slice)):
                parts.add(id(n.value))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            out |= {n.func.value.id} if isinstance(n.func.value, ast.Name) else set()
            other.add(id(n.func))                    # (x.m() is no field)
    # x = y only hands the parts on, and so does `return y`: y is used as a whole if x is
    on = [(n.targets[0].id, n.value) for n in ast.walk(d) if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Name)]
    passed = {id(y) for _, y in on} | {id(n.value) for n in ast.walk(d) if isinstance(n, ast.Return) and isinstance(n.value, ast.Name)}
    out |= {n.id for n in ast.walk(d) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in parts and id(n) not in passed and not isinstance(up.get(id(n)), ast.Compare)}
    while more := {y.id for x, y in on if x in out} - out:
        out |= more
    good = {id(n.target) for n in ast.walk(d) if isinstance(n, ast.For)} | {id(n.targets[0]) for n in ast.walk(d) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Subscript)}
    apart = {x.id for n in ast.walk(d) if id(n) not in other and not isinstance(n, ast.Call) for x in ast.iter_child_nodes(n) if id(x) in parts and isinstance(x, ast.Name)}
    return out, out - apart - {n.id for n in ast.walk(d) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and id(n) not in good}


FIELDS = "fields"                                    # arguments that go into the fields of a new object


class Boxed:
    __slots__ = ("v", "ty")

    def __init__(self, v, ty):
        self.v, self.ty = v, ty


class Raw(Boxed):
    """An object of which it is not tested yet that it is a `ty`"""
    __slots__ = ()


class Clean:
    """Something that has to be done when the code leaves a `try`, and what was around that"""

    def __init__(self, do, runs, *state):
        self.do, self.runs, self.state = do, runs, state          # runs: may it run code of the user?

    def enter(self, L):
        L.pad, L.edges, tries, loops, names, caught = self.state
        L.tries, L.loops, L.names, L.caught = list(tries), list(loops), dict(names), list(caught)


def plain_name(x):
    """What Python calls the function x: that of "C.f", or of "C-f-12" (see units.py)"""
    return x.split("-")[-2] if "-" in x else x.rpartition(".")[2]


EXACT_RESULTS = {**dict.fromkeys(("hasattr", "callable", "issubclass", "isinstance", "any", "all"), BOOL), **dict.fromkeys(("len", "ord", "hash", "id"), INT)}


def is_refusal(e):
    return isinstance(e, ast.Name) and e.id == "NotImplemented"


def hands_on(e, f):
    """Is e, in the method f, super().f(names)?  Then NotImplemented goes on to the caller of f."""
    return isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr == f.name and isinstance(e.func.value, ast.Call) and isinstance(e.func.value.func, ast.Name) \
        and e.func.value.func.id == "super" and not e.func.value.args and not e.keywords and all(isinstance(a, ast.Name) for a in e.args)


class Lower:
    def __init__(self, m, sig, recursive):
        self.setup(m, sig.view or sig.name, sig.ret, sig.node.lineno)
        self.sure_at = None
        self.given = []                              # [(block, {list: what is known about its items there and in what it dominates})], see assume.py
        self.sig = sig
        self.renewed = {n.target.id for n in ast.walk(sig.node) if isinstance(n, ast.NamedExpr)} if isinstance(getattr(sig, "node", None), ast.AST) else set()       # (see e_Name)
        written = {n.id for n in ast.walk(sig.node) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
        params, (whole, never) = dict(sig.params), used_whole(sig.node)
        for x, t in sig.locals.items():
            if is_tuple(t) and len(t) > 1 and not sig.gen and x in never and x not in params:
                self.declare(f"{x}.=", OBJ)          # one object, as it is
                self.vty[x] = t
                self.objects.add(x)
                continue
            self.declare(x, t, x not in params or x in written or sig.gen)
            if is_tuple(t) and len(t) > 1 and not sig.gen and x in whole and (x not in params or x in written):
                self.kept[x] = self.declare(f"{x}.=", OBJ)
        for x in sorted(x for n, x in m.half if n == self.f.name):
            self.half[x] = self.declare(f"{x}.int", BOOL)
            self.emit("store", [Const(False, BOOL)], mode=self.half[x])
        for x, _ in sig.params:
            self.f.params += [(y, self.f.locals[y]) for y in self.parts(x)]
        self.params = {y for y, _ in self.f.params}
        if sig.gen:                                  # (closed before it began: only clear() of the object has to do with that)
            pass
        elif recursive:
            self.emit("stackcheck", [], err=self.err())
        for x in self.owning if not sig.gen else ():             # (the generator object gives its references)
            if x in self.params:
                self.emit("retain", [self.load(x)])
        self.body(sig.node.body)
        self.given = [] if sig.gen else self.given   # (while a generator waits, others can change the lists)
        if not sig.gen and (self.ret == ANY or is_opt(self.ret)):
            self.s_Return(ast.Return(None))          # (as in Python: None)
        self.falls_off = self.cur                    # reachable only if some path returns nothing
        self.cur.term = Instr("br", [self.exit])
        self.finish()

    def setup(self, m, name, ret, line):
        self.m, self.sig, self.line, self.params = m, None, line, set()
        self.goal = None, None                       # (an expression, the type that is needed there)
        self.f = f = Func(name, [], results(ret))
        self.ret = ret
        self.n = 0
        self.vty = {}                                # variable -> its type; a tuple x is kept in the locals x.0, x.1 ...
        self.names = {}                              # comprehension variables -> their local
        self.home, self.spilled = {}, {}             # temp -> block that defines it / local that carries it to other blocks
        self.root = {}                               # temp -> the temp it is only another name (or type) of
        self.renewed = set()
        self.mine = set()                            # temps loaded from a variable of the function, which holds the reference
        self.eternal = set()                         # temps that are None: never counted
        self.kept = {}                               # {variable with a tuple: the local that has the object it was given, or null}
        self.objects = set()                         # variables with a tuple that is kept as the object only
        self.half = {}                               # {variable with a float: the local that tells whether Python has an int there}, see blind.py
        self.owning = []                             # locals that hold a reference of their own
        self.tmps, self.cold, self.edges, self.loops = [], [], {}, []
        self.sure = set()                            # attributes that are constants
        self.other = None                            # the operator whose method is called next, see refusal
        self.wanted = ()                             # expressions whose values are kept
        self.calm = {}                               # see stale.quiet()
        self.open = set()                            # tests of which the answer is not kept: only what is in them counts
        self.decided = {}                               # e -> (its value in `kept` or None, local with the answer), see decide()
        self.is_sure = self.later = self.ahead = False
        self.op = None                               # an operator with a method, see invoke()
        self.src = None                              # the expression that is being calculated
        self.within, self.kept, self.looking = (), {}, None              # the calls being evaluated; call -> local with its value, or None
        self.thin = []                               # values that are needed after what is evaluated now, without a reference of our own: see over()
        self.runs_over = {}                               # {id of a `for`: the locals with what it runs over}
        self.at, self.fors, self.knode, self.mark = None, [], None, m.soft and ret != "?"       # for resume.py: the present statement, the loops around it, the call
        self.pool, self.shared = None, {}            # see takeover: only one of them runs, so they use the same locals; else the exits merge thousands of values and LLVM takes minutes
        self.ignored = set()                         # ids of expressions whose values nobody wants
        self.answer = None                           # in the text of a theorem: the local for the result, and where to go on
        self.soft, self.used = False, []             # is this code whose failure only means that something else is done?; names of the theorems that were used
        self.gone = set()                            # locals of the present scope whose reference was given away
        self.loose = False                           # do types depend on what objects of any type turn out to be?
        self.doubt, self.stuck = False, None         # may something be replaced in the middle of this statement, where Python cannot take over? (stale.py); can it never, in this function?
        self.stale, self.items = [], ()              # locals with results of calls in the last statement; the items of the tuple in f(*t)
        self.uncut = set()                           # slices whose items are looked at without a copy, see cursor
        self.inside, self.access = None, {}          # in the code of an accessor: would a failure be caught here?; see accessor()
        self.tries, self.caught, self.handled = [], [], []      # what must be done on the way out (Clean); (`try`, locals with the exception and with the one before) around the present statement; all the latter
        self.cur = self.entry = Block("entry")
        f.blocks.append(self.entry)
        self.fault, self.exit = Block("fault", cold=True), Block("exit")
        f.fault, f.lower = self.fault, self
        self.pad, self.outer = self.fault, self.edges          # where a failing instruction leads to, after its line was noted (in a block of self.edges)
        f.locals["$line"] = INT
        if ret != NONE:
            self.declare("$ret", ret, False)

    def last_first(self):
        """What the variables hold goes away in the order in which Python 3.14 lets it go: what is being calculated, then the variables, from the last one that appears in the
        function to the first, and the parameters"""
        seen = {p: k for k, (p, _) in enumerate(self.sig.params)}

        def visit(n):
            if isinstance(n, ast.Name):
                seen.setdefault(n.id, len(seen))
            elif isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                for c in [n.value] * (n.value is not None) + (n.targets if isinstance(n, ast.Assign) else [n.target]):
                    visit(c)
            elif isinstance(n, ast.For):
                for c in (n.iter, n.target, *n.body, *n.orelse):
                    visit(c)
            else:
                for c in ast.iter_child_nodes(n):
                    visit(c)
        for b in self.sig.node.body if isinstance(getattr(self.sig.node, "body", None), list) else ():
            visit(b)
        at = {x: k for k, x in enumerate(self.owning)}
        return sorted(self.owning, key=lambda x: (0, -at[x]) if x[0] == "$" else (1, -seen.get(x.partition(".")[0], len(seen)), -at[x]))

    def finish(self):
        f = self.f
        self.owning = self.last_first()
        for b, ret in ((self.exit, True), (self.fault, False)):
            f.blocks.append(b)
            self.cur = b
            for h in reversed(self.handled) if self.m.exact else ():        # (without `exact` nothing jumps out of a handler)
                self.emit("rt", [self.load(h)], mode="exc_handle")
            if not ret:
                self.emit("rt", [Const(plain_name(self.sig.name), CSTR), Const(self.m.file, CSTR), self.load("$line")], mode="traceback")
            for x in self.owning:
                self.emit("release", [self.load(x)])
            if "$made" in f.locals:                  # its lists become ordinary ones, now that no variable holds them
                if ret:
                    self.emit("rt", [self.load("$made")], mode="made_end")
                self.emit("release", [self.load("$made")])
            b.term = Instr("reterr", []) if not ret else Instr("ret", [self.load(x) for x in self.parts("$ret")] if f.ret != NONE else [NIL])
        self.close()

    def takeover(self, point, calls, call, line, names, maybe, convert, how, strict=None):
        """A block for the failure of an instruction: if a number did not fit, Python does the rest of the function, from the statement of `point`.
        calls: those in the statement that are done, and the locals with their values.
        how: "resume" if Python may then put large numbers into native lists, else "call".
        call: the instruction is this call (its result may be what does not fit).  names: the variables that have a value there; maybe: {others: the local that tells whether they do}
        strict: None, or (what the callers know about numbers in the result, can some of them not go on with anything else?)"""
        f, old = self.f, self.err
        self.line, self.at, self.tmps, self.gone = line, None, [], set()
        self.pool = {}
        first = self.cur = self.block("unfit", True)
        go, other, fail = self.block("resume", True), self.block("other", True), None
        code = self.rt("unfit" if self.m.exact or call is None else "given")       # (without `exact`, only a number in the result is no error)
        self.cbr(self.emit("icmp", [code, ZERO], BOOL, "ne"), go, other)
        self.cur = other
        self.pad, self.edges = point.pad
        self.br(self.err())
        self.pad, self.edges = self.fault, self.outer             # Python's version has the `try` itself
        ways = [(go, None)]
        if call is not None:
            again, value = self.block("again", True), self.block("value", True)
            self.cur = go
            self.cbr(self.emit("icmp", [code, I(2)], BOOL, "eq"), value, again)
            ways = [(again, None), (value, call)]
        used = dict(self.pool)
        for b, k in ways:
            self.cur, self.pool = b, dict(used)
            with self.scope():
                extra = [self.box(self.load(x)) for _, x in calls] + ([self.own(self.rt("late"))] if k is not None else [])
                vals, loops = [self.shown(x) for x in names], []
                for x, flag in maybe.items():
                    if x == flag:                    # resume.hand_over sees that it is null
                        vals.append(self.box(self.load(x)))
                        continue
                    v = self.local(OBJ, "m", True)
                    yes, no, on = self.block("set", True), self.block("unset", True), self.block("on", True)
                    self.cbr(self.load(flag), yes, no) if self.f.locals[flag] == BOOL else self.cbr(self.emit("isnull", [self.load(flag)], BOOL), no, yes)
                    self.cur = yes
                    with self.scope():
                        self.store(v, self.cast(self.take(self.shown(x)), OBJ))
                    self.br(on)
                    self.cur = no
                    self.store(v, self.take(self.konst(("const", resume.UNSET))))
                    self.br(on)
                    self.cur = on
                    vals.append(self.load(v))
                for s, rest in point.loops:
                    recipe, vs = rest()
                    loops.append((s, recipe))
                    vals += map(self.box, vs)
                for _, _, _, h in reversed(point.caught):
                    if h:
                        self.rt("exc_handle", self.load(h))
                vals[len(names):len(names)] = [self.box(self.get(x)) for _, _, x, _ in point.caught if x]
                r = resume.Resume(self.sig.node, point, names, list(maybe), loops, [c for c, _ in calls] + ([k] if k is not None else []), convert, self.m.file, self.sig.cls and self.sig.cls.name, bool(self.sig.gen))
                r.method_of = id(k) if k is not None and resume.sides(k) and self.operator(k) else None
                self.err = lambda: self.way(-1)      # (Python's version is in the traceback)
                o = self.vrt(how, self.konst(("resume", r)), vals + extra)
                self.err = old
                if self.sig.gen:
                    self.rt("gen_rest", o)
                if self.ret != NONE:
                    big = self.block("big", True)    # what goes wrong now: the result may not fit, or is of another type
                    keep = self.local(OBJ, "r")
                    self.store(keep, o)
                    self.err = lambda: big
                    loose = self.loose
                    v = self.from_any(o, self.ret)   # (also if everything here has a type: a function that it calls may have given Python something else)
                    self.loose = loose
                    v = self.split(v) if is_tuple(self.ret) else v
                    for x, t in zip(v.items, self.ret[1:]) if is_tuple(self.ret) else [(v, self.ret)]:
                        if t == ("opt", INT):
                            self.rt("fits", self.cast(x, OBJ))
                    if strict:
                        flat = [x for x in (self.split(v).items if is_tuple(self.ret) else [v])]
                        for k, x in enumerate(flat):
                            lim = (strict[0] or {}).get(k)
                            if x.ty == INT and lim:
                                self.must(self.emit("icmp", [x, I(lim[0])], BOOL, "ge"))
                                self.must(self.emit("icmp", [x, I(lim[1])], BOOL, "le"))
                    self.put_parts("$ret", self.take(v))
                    self.err = old
                    here, self.cur = self.cur, big
                    self.rt("stuck") if strict and strict[1] else self.rt("defer", self.load(keep))
                    self.br(old())
                    self.cur = here
            self.br(self.exit)
        self.pool = None
        return first

    def by_python(self, b, i, how):
        """The function that the instruction i in the block b calls gave up before it changed anything: Python runs that function instead, and then it goes on here."""
        f, s, bad = self.f, i.sig, i.err
        self.line, self.at, self.tmps, self.gone, self.pool = i.line, None, [], set(), {}
        k = next(k for k, j in enumerate(b.ins) if j is i)
        rest = self.block("after")
        rest.ins, rest.term, rest.catches = b.ins[k + 1:], b.term, b.catches
        b.ins, b.term = b.ins[:k + 1], Instr("br", [rest])
        for l in f.loops:
            l.pre = rest if l.pre is b else l.pre
        f.loops[:] = [l for l in f.loops if not any(x is b for x in l.blocks)]
        # temporaries do not cross blocks: what is needed later goes through locals
        made, spilt = {d.dst.n: d for d in b.ins[:k] if d.dst}, {}

        def used(j):
            return [a for x in j.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp) and a.n in made]
        for a in [*i.args, *(a for j in [*rest.ins, rest.term] for a in used(j))]:
            if isinstance(a, Temp) and a.n not in spilt:
                spilt[a.n] = self.local(a.ty, "spill"), a
                b.ins.insert(next(n for n, d in enumerate(b.ins) if d.dst is a) + 1, Instr("store", [a], mode=spilt[a.n][0], line=i.line))
        for n in {a.n for j in [*rest.ins, rest.term] for a in used(j)}:
            y, a = spilt[n]
            new = f.temp(a.ty)
            for j in [*rest.ins, rest.term]:
                j.args = [tuple(new if z is a else z for z in v) if isinstance(v, tuple) else new if v is a else v for v in j.args]
            rest.ins.insert(0, Instr("load", [], new, y, line=i.line))
        x = None
        if i.dst:
            x, t = self.local(i.dst.ty, "got"), i.dst
            i.dst = f.temp(t.ty)
            b.ins.append(Instr("store", [i.dst], mode=x, line=i.line))
            rest.ins.insert(0, Instr("load", [], t, x, line=i.line))
        i.err = self.cur = self.block("unfit", True)
        go, old, self.err = self.block("python", True), self.err, lambda: bad
        self.cbr(self.emit("icmp", [self.rt("unfit"), ZERO], BOOL, "ne"), go, bad)
        self.cur = go
        with self.scope():
            c, _, m = s.name.rpartition(".")
            fn = self.make("obj_attr", self.cast(self.konst(("class", c)), OBJ), self.konst(("const", m), STR), ty=OBJ) if c else self.konst(("global", s.name))
            r = self.vrt(how, fn, [self.box(self.load(spilt[v.n][0]) if isinstance(v, Temp) else v) for v in i.args])
            if x:
                v = self.conv(self.unbox(r, s.ret), i.dst.ty)
                if is_ref(v.ty):
                    self.emit("retain", [v])
                self.store(x, v)
        self.br(rest)
        self.err, self.pool = old, None

    def as_written(self, e, s, given, skip=1):
        """How the arguments of the call e reach the parameters of the method s (without self): 0 by position, 1 *, 2 **, a name, or None: left out"""
        names = [p for p, _ in s.params[skip:]]
        return [None if isinstance(g, Default) else 1 if p == s.rest else 2 if p == s.more else 0 if k < min(len(e.args), s.fixed - skip) else p for k, (p, g) in enumerate(zip(names, given))]

    def more_blocks(self, make):
        """make() calls takeover() after the function was finished: the new locals are set and released like the others, and blocks may be needed again."""
        f = self.f
        have, owning = set(f.locals), len(self.owning)
        make()
        self.entry.ins[:0] = [Instr("store", [Const(None, t)], mode=x) for x, t in f.locals.items() if x not in have and is_ref(t)]
        for b in (self.exit, self.fault):
            self.cur, at = b, len(b.ins)
            for x in self.owning[owning:]:
                self.emit("release", [self.load(x)])
            b.ins = b.ins[at:] + b.ins[:at]
        seen, todo = set(map(id, f.blocks)), list(f.blocks)
        while todo:
            b = todo.pop()
            for s in [*(a for a in b.term.args if isinstance(a, Block)), *(i.err for i in b.ins if i.err)]:
                if id(s) not in seen:
                    seen.add(id(s))
                    f.blocks.append(s)
                    todo.append(s)

    def close(self):
        f = self.f
        f.blocks += self.cold
        empty = [x for x, t in f.locals.items() if (is_buf(t) or is_ref(t)) and x not in self.params and x.split(".")[0] != "$ret"]
        self.entry.ins[:0] = [Instr("store", [Const(None, f.locals[x])], mode=x) for x in empty]

    # ---- building blocks
    def block(self, name, cold=False):
        self.n += 1
        b = Block(f"{name}{self.n}", cold=cold)
        self.f.blocks.append(b)
        return b

    def declare(self, x, ty, own=True):
        """Makes the locals of a variable; if `own`, it holds references of its own."""
        self.vty[x] = ty
        if is_tuple(ty):
            for k, t in enumerate(ty[1:]):
                self.declare(f"{x}.{k}", t, own)
        elif ty != NONE:
            self.f.locals[x] = ty
            if own and is_ref(ty):
                self.owning.append(x)
        return x

    def parts(self, x):
        """The locals of a variable"""
        if x in self.objects:
            return [f"{x}.="]
        t = self.vty.get(x) or self.f.locals[x]
        return [y for k in range(len(t) - 1) for y in self.parts(f"{x}.{k}")] if is_tuple(t) else [x] if t != NONE else []

    def local(self, ty, name="t", own=False):
        if self.pool is not None:                    # one of those that all ways into Python share
            k = self.pool[ty, name, own] = self.pool.get((ty, name, own), 0) + 1
            x = self.shared.get((ty, name, own, k))
            if x:
                return x
        self.n += 1
        x = self.declare(f"${name}{self.n}", ty, own)
        if self.pool is not None:
            self.shared[ty, name, own, k] = x
        return x

    def value(self, v):
        """v as usable in the current block: a temporary from another block travels in a local."""
        if isinstance(v, Temp) and self.home[v.n] is not self.cur:
            x = self.spilled.get(v.n)
            if x is None:
                x = self.spilled[v.n] = self.local(v.ty, "s")
                self.home[v.n].ins.append(Instr("store", [v], mode=x))
            return self.load(x)
        return v

    def emit(self, op, args, ty=None, mode=None, err=None):
        args = [tuple(map(self.value, a)) if isinstance(a, tuple) else self.value(a) for a in args]
        d = self.f.temp(ty) if ty else None
        if d:
            self.home[d.n] = self.cur
        self.cur.ins.append(Instr(op, args, d, mode, err, self.line, self.at, None, self.looking, self.within, soft=self.soft and err is not None, src=self.src))
        self.cur.catches |= err is not None and err.caught
        return d

    def rt(self, name, *args, ty=None):
        _, ret, raises = RT[name]
        return self.emit("rt", list(args), None if ret == NONE else ty or ret, name, self.err() if raises else None)

    def make(self, name, *args, ty=None):
        """A runtime function whose result is a new reference"""
        return self.own(self.rt(name, *args, ty=ty))

    def vrt(self, name, first, vals, ty=None):
        """A runtime function on any number of objects"""
        _, ret, _ = VRT[name]
        r = self.emit("vrt", [*([first] if first else []), *map(self.box, vals)], None if ret == NONE else ty or ret, name, self.err())
        return r and self.own(r)

    def konst(self, what, ty=OBJ):
        """An object that is known when the code is loaded: ("const", value), ("type", type) or ("class", name)"""
        k = self.m.table.setdefault((what[0], type(what[1]).__name__, what[1]), len(self.m.table))
        return self.emit("konst", [], ty, k)

    def none(self):
        v = self.konst(("const", None))
        self.eternal.add(v.n)
        return v

    def load(self, x):
        return self.emit("load", [], self.f.locals[x], x)

    def store(self, x, v):
        self.emit("store", [v], mode=x)
        if x in self.half:
            self.emit("store", [Const(False, BOOL)], mode=self.half[x])

    def was_int(self, value, targets):
        """`targets` have got the int constant `value` as a float: that is noted for those where somebody may look (blind.py)"""
        for t in targets if (self.f.name, id(value)) in self.m.blind_values else ():
            if isinstance(t, ast.Name) and t.id in self.half:
                self.emit("store", [Const(True, BOOL)], mode=self.half[t.id])

    def shown(self, x):
        """The variable x as an object for Python"""
        v = self.get(x)
        if x not in self.half:
            return self.box(v)
        r, a, b, end = self.result(OBJ), self.block("int", True), self.block("float", True), self.block("shown", True)
        self.cbr(self.load(self.half[x]), a, b)
        for self.cur, w in (a, lambda: self.emit("f2i", [self.get(x)], INT)), (b, lambda: self.get(x)):
            with self.scope():
                self.put(r, self.box(w()))
            self.br(end)
        self.cur = end
        return self.finish_result(r)

    def br(self, b):
        self.cur.term = Instr("br", [b], line=self.line)

    def cbr(self, c, a, b):
        self.cur.term = Instr("cbr", [self.value(c), a, b], line=self.line)

    def goto(self, b):
        self.br(b)
        self.cur = b

    def err(self):
        """Where a failing instruction of the current line continues."""
        b = self.edges.get(self.line)
        if b is None:
            b = self.edges[self.line] = self.way(self.line)
        return b

    def way(self, line):
        """line: -1 if the traceback has the present function already"""
        plain = self.pad is self.fault and line >= 0
        self.n += not plain
        b = Block(f"err{line}" if plain else f"err{max(line, 0)}_{self.n}", [Instr("store", [I(line)], mode="$line")], Instr("br", [self.pad]), True)
        b.caught = self.pad is not self.fault if self.inside is None else self.inside
        self.cold.append(b)
        return b

    def raiseif(self, c, exc, msg):
        self.emit("raiseif", [c, Const(exc, CSTR), Const(msg, CSTR)], err=self.err())

    def fail(self, name, *args):
        """In a block of its own: the runtime function sets an exception"""
        self.rt(name, *args)
        self.cur.term = Instr("unreachable", [])

    def unless(self, bad, name, *args):
        """If `bad`: the runtime function `name` raises."""
        no, ok = self.block("no", True), self.block("ok")
        self.cbr(bad, no, ok)
        self.cur = no
        self.fail(name, *args)
        self.cur = ok

    # ---- small methods in place of their calls
    def accessor(self, e):
        """For x[i] where __getitem__ only returns something inside of x: (the method, the `return`, {parameter: variable}).
        Its value is then computed here, as if that expression was written in place of x[i]; no reference has to be held, and loops can be versioned."""
        if not isinstance(e, ast.Subscript) or not isinstance(e.ctx, ast.Load) or not isinstance(e.value, ast.Name) or not isinstance(e.slice, ast.Name):
            return None
        c, ns = self.m.calls.get(id(e)), tuple(self.names.get(x.id, x.id) for x in (e.value, e.slice))
        if not c or c[0] != "op":
            return None
        if (id(e), ns) not in self.access:
            self.access[id(e), ns] = None            # (it may use itself)
            self.access[id(e), ns] = self.find_accessor(e, c[1], ns)
        return self.access[id(e), ns]

    def find_accessor(self, e, s, ns):
        if s.gen or s.static or s.cls is None or len(s.params) != 2 or any(self.vty.get(x) != t for x, (_, t) in zip(ns[1:], s.params[1:])) or s.params[1][1] not in SCALAR:
            return None
        t = self.vty.get(ns[0])
        if head(t) != "obj" or self.plain(self.ty(e.value)) != t or t[1] not in self.m.classes or self.sig is None:
            return None
        c, name = self.m.classes[t[1]], s.node.name
        if self.m.usual(c, s) and self.m.odd(c, s) or any(x.find(name) is not s for x in c.below()):
            return None
        if self.m.values is not None:
            from ..engine import overridden
            if overridden(name):
                return None
        body = s.node.body
        while True:
            body = [x for x in body if not (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant) or isinstance(x, ast.Pass))]
            if len(body) == 1 and isinstance(body[0], ast.If) and id(body[0]) in self.m.settled:
                body = body[0].body if self.m.settled[id(body[0])] else body[0].orelse
            else:
                break
        if len(body) != 1 or not isinstance(body[0], ast.Return) or body[0].value is None:
            return None
        env = dict(zip([p for p, _ in s.params], ns))
        old, self.names = self.names, env
        ok = self.reads(body[0].value, env) and self.ty_or_none(body[0].value) == s.ret
        self.names = old
        return (s, body[0], env) if ok else None

    def reads(self, e, env):
        """Does e only look at things that the parameters lead to?"""
        t = self.ty_or_none(e)
        if t is None or head(self.plain(t)) == "any" or self.is_dynamic(e):
            return False
        if isinstance(e, ast.Name):
            return e.id in env
        if isinstance(e, ast.Attribute):
            o = self.ty_or_none(e.value)
            return id(e) not in self.m.calls and head(o) == "obj" and o[1] in self.m.classes and e.attr in self.m.classes[o[1]].fields and self.reads(e.value, env)
        if isinstance(e, ast.Subscript) and not isinstance(e.slice, ast.Slice):
            if self.accessor(e):
                return True
            return id(e) not in self.m.calls and (is_list(self.ty_or_none(e.value)) or head(self.ty_or_none(e.value)) == "array") and self.reads(e.value, env) and self.reads(e.slice, env)
        return isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Sub, ast.Mult)) and t == INT and self.reads(e.left, env) and self.reads(e.right, env) or isinstance(e, ast.Constant) and t == INT

    def in_place_of(self, s, ret, env):
        """The value of the method s, whose body is `ret`"""
        err = self.err()
        old = self.names, self.line, self.pad, self.edges, self.inside
        frame = Block(f"in{self.n}_{len(self.cold)}", [], None, True)
        frame.ins = [Instr("load", [], t := self.f.temp(INT), "$line"), Instr("rt", [Const(plain_name(s.name), CSTR), Const(self.m.file, CSTR), t], mode="traceback")]
        self.home[t.n] = frame
        frame.term, frame.caught = Instr("br", [err]), err.caught
        self.names, self.line, self.pad, self.edges, self.inside = env, ret.lineno, frame, {}, err.caught
        v = self.expr(ret.value)
        if self.edges:
            self.cold.append(frame)
        self.names, self.line, self.pad, self.edges, self.inside = old
        return v

    # ---- references
    def base(self, v):
        while isinstance(v, Temp) and v.n in self.root:
            v = self.root[v.n]
        return v

    def cast(self, v, ty):
        """The same reference, seen as another type"""
        if v.ty == ty:
            return v
        if isinstance(v, Const):
            return Const(v.v, ty)
        r = self.emit("copy", [v], ty)
        self.root[r.n] = v
        return r

    def own(self, v):
        """v carries a reference: park it in a local until the statement ends or something takes it."""
        x = self.local(v.ty, "o", True)
        self.store(x, v)
        self.tmps.append((x, self.base(v)))
        return v

    def take(self, v):
        """Returns v with references that the caller must store."""
        if isinstance(v, Boxed):
            return Boxed(self.take(v.v), v.ty)
        if isinstance(v, Tup):
            return Tup([self.take(x) for x in v.items], v.ty)
        if not is_ref(v.ty) or isinstance(v, Const):
            return v
        b = self.base(v)
        for x, w in self.tmps:
            if w is b and x not in self.gone:
                self.store(x, Const(None, self.f.locals[x]))
                self.gone.add(x)                     # taken a second time, perhaps on another path: then it needs a reference of its own
                return v
        if b.n not in self.eternal:
            self.emit("retain", [v])
        return v

    def owned(self, v):
        b = self.base(v)
        return isinstance(b, Const) or any(w is b and x not in self.gone for x, w in self.tmps)

    def pin(self, v):
        """Keep v alive to the end of the statement, whatever happens to where it came from."""
        if isinstance(v, Boxed):
            self.pin(v.v)
        elif isinstance(v, Tup):
            for x in v.items:
                self.pin(x)
            v.kept = None                            # (the variable may have let go of it when it is needed)
        elif is_ref(v.ty) and not self.owned(v):
            self.emit("retain", [v])
            x = self.local(v.ty, "o", True)
            self.store(x, v)
            self.tmps.append((x, self.base(v)))
        return v

    @contextmanager
    def scope(self):
        """References made inside are dropped at the end, the last one first: so the items of a tuple go away as in Python."""
        old, self.tmps = self.tmps, []
        gone, self.gone = self.gone, set()
        yield
        for x, _ in reversed(self.tmps):
            self.drop(x)
        self.tmps, self.gone = old, gone

    def leave(self, c, stay, out):
        """If not c, goes to `out`, which is outside of the present scope."""
        if self.tmps:
            clean = self.block("leave")
            self.cbr(c, stay, clean)
            self.cur = clean
            for x, _ in reversed(self.tmps):
                self.drop(x)
            self.br(out)
        else:
            self.cbr(c, stay, out)
        self.cur = stay

    def drop(self, x):
        v = self.load(x)
        self.store(x, Const(None, v.ty))
        self.emit("release", [v])

    def assign(self, x, v):
        """Stores v, whose references the variable takes over."""
        if x in self.objects:
            return self.assign(f"{x}.=", v)
        if is_tuple(self.vty.get(x)):
            if x in self.kept:
                self.assign(self.kept[x], self.take(self.cast(v.v, OBJ)) if isinstance(v, Boxed) else Const(None, OBJ))
            v = self.split(v)
            old = [self.load(y) for y in self.parts(x) if is_ref(self.f.locals[y])]
            self.put_parts(x, v)
            for o in reversed(old):                  # (as Python does it for a tuple)
                self.emit("release", [o])
        elif self.vty.get(x) == NONE:
            pass
        elif is_ref(self.f.locals[x]):
            old = self.load(x)
            self.store(x, v)
            self.emit("release", [old])
        else:
            self.store(x, v)

    def put_parts(self, x, v):
        t = self.vty.get(x)
        if is_tuple(t):
            for k, w in enumerate(self.split(v).items):
                self.put_parts(f"{x}.{k}", w)
        elif t != NONE:
            self.store(x, v)

    def get(self, x):
        """The value of a variable"""
        t = self.vty.get(x)
        if x in self.objects:
            v = self.load(f"{x}.=")
            self.mine.add(v.n)
            return Boxed(v, t)
        if is_tuple(t):
            return Tup([self.get(f"{x}.{k}") for k in range(len(t) - 1)], t)
        if t == NONE:
            return NIL
        v = self.load(x)
        self.mine.add(v.n)
        return v

    def assign_new(self, x, v):
        """Stores v as the variable's type, with references of its own"""
        v = self.conv(v, self.vty[x])
        if x in self.objects:
            return self.assign(x, self.take(self.cast(self.box(v), OBJ)))
        if x in self.kept and isinstance(v, Boxed):
            p = self.take(self.split(v))
            o = self.take(self.cast(v.v, OBJ))
            self.assign(x, p)
            self.store(self.kept[x], o)
            return
        self.assign(x, self.take(self.split(v) if is_tuple(v.ty) else v))

    @contextmanager
    def over(self, v, *es):
        """es are evaluated meanwhile, and v is needed after that"""
        thin = False
        if self.effects(*es):
            thin = isinstance(v, Temp) and is_ref(v.ty) and not self.owned(v) and not self.effects(*es, leaf=True)
            if thin:
                self.thin.append(v)
            else:
                self.pin(v)
        yield
        if thin:
            self.thin.pop()

    def leaf(self, e, c):
        """Does the call e, of the compiled function c[1], certainly change nothing and call nobody else?  (Unless it is replaced: see `thin` in looked_up)"""
        s, virtual = c[1], c[3]
        if virtual and isinstance(e.func, ast.Attribute):
            t, name = self.plain(self.ty_or_none(e.func.value)), e.func.attr
            if head(t) != "obj" or s.static:
                return False
            k = self.m.classes[t[1]]
            if any(x.find(name) is not s for x in k.below()) or self.m.odd(k, s):
                return False
            if self.m.values is not None:
                from ..engine import overridden
                if overridden(name):
                    return False
        if s.name not in self.m.leaves:
            self.m.leaves[s.name] = s.gen is None and not s.rest and not s.more and self.harmless(s, s.node.body)
        return self.m.leaves[s.name]

    def harmless(self, s, body):
        own = {n.id for n in ast.walk(s.node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} - {x for n in ast.walk(s.node) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}
        mine = lambda t: isinstance(t, ast.Name) and t.id in own or isinstance(t, ast.Tuple) and all(map(mine, t.elts))
        for x in body:
            if isinstance(x, (ast.Raise, ast.Pass, ast.Break, ast.Continue)):
                continue
            if isinstance(x, ast.If):
                parts, inside = [x.test], [x.body, x.orelse]
            elif isinstance(x, ast.While):
                parts, inside = [x.test], [x.body, x.orelse]
            elif isinstance(x, ast.For) and mine(x.target) and (self.m.types.get(id(x.iter)) is None and isinstance(x.iter, ast.Call) and isinstance(x.iter.func, ast.Name) and x.iter.func.id == "range" or
                                                                is_list(self.plain(self.m.types.get(id(x.iter))))):
                parts, inside = [x.iter], [x.body, x.orelse]
            elif isinstance(x, ast.Assign) and all(map(mine, x.targets)) or isinstance(x, ast.AnnAssign) and mine(x.target) or \
                    isinstance(x, ast.AugAssign) and mine(x.target) and s.locals.get(x.target.id) in (*SCALAR, STR) or isinstance(x, (ast.Return, ast.Expr)):
                parts, inside = [x.value], []
            else:
                return False
            if any(isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.NamedExpr, ast.Yield, ast.YieldFrom)) for p in parts if p for n in ast.walk(p)) or self.effects(*parts) \
                    or not all(self.harmless(s, b) for b in inside):
                return False
        return True

    def effects(self, *es, leaf=False):
        """May evaluating es run code that changes a list, dict or object?  leaf: calls of compiled functions are looked at"""
        for e in es:
            for n in ast.walk(e) if isinstance(e, ast.AST) else ():
                c = self.m.calls.get(id(n))
                if leaf and c and c[0] == "func" and isinstance(n, ast.Call) and self.leaf(n, c):
                    continue
                if c and c[0] in ("op", "dynamic", "python", "spread", "chain") and not self.accessor(n):
                    return True
                if isinstance(n, ast.NamedExpr):     # (what the variable had goes away)
                    return True
                if isinstance(n, (ast.Attribute, ast.Subscript, ast.BinOp, ast.UnaryOp)) and head(self.plain(self.ty_or_none(n))) == "any":
                    return True
                if isinstance(n, ast.Call):
                    if not c or c[0] in ("func", "new", "super", "value", "extern", "heap") or c[0] == "method" and not (c[1] in ("get", "index", "count", "copy") or head(self.plain(self.ty(n.func.value))) in (STR, BYTES, CHAR)) \
                            or c[0] == "builtin" and (c[1] not in PURE or c[1] == "str" and n.args and self.ty(n.args[0]) not in (*SCALAR, STR)):
                        if c or not (isinstance(n.func, ast.Name) and n.func.id in PURE):
                            return True
                elif isinstance(n, ast.Compare):
                    if any(not self.simple(t) for t in map(self.ty_or_none, [n.left, *n.comparators])):
                        return True
                elif isinstance(n, ast.FormattedValue) and not self.simple(self.ty(n.value)):
                    return True
        return False

    def simple(self, t):
        """Can a t be compared or shown without running anything of the user's?"""
        return t is None or t in (*SCALAR, STR, BYTES, NONE) or isinstance(t, tuple) and t[0] in ("tuple", "list", "set", "frozenset", "dict", "opt") and all(map(self.simple, t[1:]))

    # ---- types
    def ty(self, e):
        return self.m.types[id(e)]

    def ty_or_none(self, e):
        return self.m.types.get(id(e))

    def plain(self, t):
        t = t[1] if is_opt(t) else t
        return ("list", t[2]) if is_sub(t) else t

    def split(self, v):
        """A tuple as separate values.  Those of a tuple object are borrowed from it."""
        if not isinstance(v, Boxed):
            return v
        n = len(v.ty) - 1
        o = self.tested([v.v, self.tuple_type(v.ty)], OBJ, self.tuple_shape(v.ty))
        self.root[o.n] = v.v
        items = []
        for k, t in enumerate(v.ty[1:]):
            items.append(NIL if t == NONE else self.item_as(self.emit("tget", [o, I(k)], OBJ), t))
        return Tup(items, v.ty)

    def item_as(self, o, t):
        """The object o out of a tuple as a t.  In an exact program an int is not taken for a float: Python would show 2 and not 2.0."""
        if t == FLOAT and self.m.strict_float and not self.is_sure and not self.later:
            self.loose = True
            self.must(self.emit("typeis", [o, self.konst(("type", FLOAT))], BOOL, FLOAT))
        return self.unbox(o, t)

    def tuple_type(self, t):
        """The class that the object for a tuple type has"""
        return self.konst(("global", t.name)) if is_named(t) else self.konst(("type", "tuple"))

    def tuple_shape(self, t):
        return ("tuple", len(t) - 1, t.name) if is_named(t) else ("tuple", len(t) - 1)

    def expected(self, t):
        """The object that a type test for t compares with, and more of them for `T | None`"""
        if is_opt(t):
            return [*self.expected(t[1]), self.none()]
        if is_tuple(t):                              # (what is in it: tested when it is taken apart, see split)
            return [self.tuple_type(t)]
        return [self.konst(("class", t[1]) if head(t) == "obj" else ("global", t[1]) if is_sub(t) else ("type", t if not isinstance(t, tuple) or t[0] == "array" else (t[0], "?") if is_set(t) else
                            (t[0], "O" if plain_list(t) else kind(t[1])) if t[0] == "list" else (t[0], dict_kinds(t))))]

    def checked(self, v, t):
        """The object v as a t: tested, because anything may have put it where it was."""
        if t == OBJ or head(t) in ("fn", "any") or is_opt(t) and not is_ref(t[1]) or isinstance(v, Const):
            return self.cast(v, t)
        if self.later and not self.is_sure:
            return Raw(v, t)
        r = self.tested([v, *self.expected(t)], t, self.shape(t))
        self.root[r.n] = v
        return r

    def tried(self, v):
        """v without a Raw in it"""
        return self.item_as(v.v, v.ty) if isinstance(v, Raw) else Tup([self.tried(x) for x in v.items], v.ty) if isinstance(v, Tup) else v

    def tested(self, args, t, shape):
        r = self.emit("chkty", args, t, shape, self.err())
        if self.m.exact and not self.is_sure:        # something else is no error, but Python's
            self.cur.ins[-1].other = True
        return r

    def shape(self, t):
        """What a type test looks at"""
        return ("obj", self.m.classes[t[1]].depth(), t[1]) if head(t) == "obj" else ("opt", self.shape(t[1])) if is_opt(t) else t if not isinstance(t, tuple) else (t[0], show(t))         # (an array is compared with an example)

    def unbox(self, o, t):
        """The object o (whoever holds it) as a value of type t"""
        if self.later and not self.is_sure:
            return Raw(o, t)
        if is_tuple(t):
            return Boxed(o, t)
        if t in (INT, FLOAT, BOOL):
            if t == FLOAT and self.m.strict_float and not self.is_sure:
                self.must(self.emit("typeis", [self.cast(o, OBJ), self.konst(("type", FLOAT))], BOOL, FLOAT))
            r = self.rt("unbox_" + t, self.cast(o, OBJ))
            if self.m.exact and not self.is_sure:    # as in tested() (an int in the place of a float becomes one)
                self.cur.ins[-1].other = True
            return r if t != BOOL else self.emit("icmp", [r, ZERO], BOOL, "ne")
        if t == NONE:
            self.tested([self.cast(o, OBJ), self.konst(("type", "NoneType"))], OBJ, "None")
            return NIL
        return self.checked(o, t)

    def box(self, v):
        """v as an object: borrowed, or a new one that goes at the end of the statement"""
        t = v.ty
        if isinstance(v, Boxed):
            return v.v
        if isinstance(v, Tup) and v.kept is not None:
            r, old, new, end = self.result(OBJ), self.block("kept"), self.block("make", True), self.block("whole")
            self.cbr(self.emit("isnull", [v.kept], BOOL), new, old)
            self.cur = old
            self.put(r, v.kept)
            self.br(end)
            self.cur = new
            with self.scope():
                self.put(r, self.box(Tup(v.items, v.ty)))
            self.br(end)
            self.cur = end
            return self.finish_result(r)
        if isinstance(v, Tup):
            return self.vrt("named", self.tuple_type(v.ty), v.items) if is_named(v.ty) else self.vrt("tuple", None, v.items)
        if t == NONE:
            return self.none()
        if t == CHAR:
            return self.text(v)
        if t in (INT, FLOAT):
            return self.make("box_" + t, v)
        if t == BOOL:
            return self.make("box_bool", self.conv(v, INT))
        return v

    def text(self, v):
        """A str object for a character"""
        if v.ty != CHAR:
            return v
        return self.konst(("const", chr(v.v)), STR) if isinstance(v, Const) else self.make("char", self.cast(v, INT))

    def flt(self, v):
        """The number v, to calculate with: there 1 is as good as 1.0"""
        return self.conv(v, FLOAT) if v.ty not in (INT, BOOL) else Const(float(v.v), FLOAT) if isinstance(v, Const) else self.emit("i2f", [self.conv(v, INT)], FLOAT)

    def conv(self, v, want):
        t = v.ty
        if t == want or want is None:
            return v
        if head(want) == "any":
            return self.cast(self.box(v), want)
        if head(t) == "any":
            return self.from_any(v, want)
        if is_opt(want):
            if t == NONE:
                return self.cast(self.none(), want)
            if is_opt(t):
                return self.cast(v, want) if is_ref(t[1]) or is_tuple(t[1]) or t[1] == want[1] else self.widen(v, want)
            return self.cast(self.box(self.conv(v, want[1])), want)
        if is_opt(t):
            v = self.present(v)
            return self.conv(v, want)
        if is_tuple(want):
            v = self.split(v)
            return Tup([self.conv(x, w) for x, w in zip(v.items, want[1:])], want)
        if want == STR and t == CHAR:
            return self.text(v)
        if want == OBJ or head(want) == "any":
            return self.cast(self.box(v), want)
        if is_ref(t):
            return self.cast(v, want)
        if want == FLOAT and self.m.strict_float and not self.is_sure and not self.later:
            self.loose = True                        # (also when Python has taken over, it can return an int then)
            self.must(Const(False, BOOL))            # (it would be shown as 2.0 from now on, and Python shows 2)
        if isinstance(v, Const) and t in (INT, BOOL):
            return Const({INT: int, FLOAT: float}[want](v.v), want)
        if t == BOOL:
            v = self.emit("b2i", [v], INT)
        return self.emit("i2f", [v], FLOAT) if want == FLOAT else v

    def from_any(self, v, t, sure=False):
        """The object v, of which nothing is known, as a t; sure: test it here, and not where it is used"""
        if t in (OBJ, ANY) or head(t) == "fn":       # (what is called is looked at when it is called)
            return self.cast(v, t)
        if not self.m.exact and not (sure and t == ("opt", FLOAT)):
            return self.unbox(self.text(v) if t == CHAR else v, t)
        if is_opt(t) and (t[1] in SCALAR or is_tuple(t[1])):
            r = self.result(t)
            a, b, end = (self.block(x, self.cur.cold) for x in ("none", "some", "either"))
            self.cbr(self.isnone(v), a, b)
            self.cur = a
            self.put(r, NIL)
            self.br(end)
            self.cur = b
            with self.scope():
                self.put(r, self.from_any(v, t[1]))
            self.br(end)
            self.cur = end
            return self.finish_result(r)
        self.loose = True
        o = self.cast(v, OBJ)                        # anything else is no error, but Python's
        if is_tuple(t):
            self.must(self.emit("typeis", [o, self.tuple_type(t)], BOOL, self.tuple_shape(t)))
            return Tup([NIL if u == NONE else self.from_any(self.cast(self.emit("tget", [o, I(k)], OBJ), ANY), u) for k, u in enumerate(t[1:])], t)
        self.must(self.emit("typeis", [o, *(self.expected(t) if t not in SCALAR else [self.konst(("type", t))])], BOOL, self.shape(t)))
        return self.surely(o, t) if t in SCALAR else self.cast(v, t)

    def must(self, c, msg="native int overflow"):
        """Unless c: Python has to do it"""
        self.raiseif(self.negate(c), "OverflowError", "native int overflow" if self.m.exact else msg)         # (that text means: gave up)

    def widen(self, v, want):
        """int | None -> float | None"""
        r = self.result(want)
        a, b, end = self.block("none"), self.block("some"), self.block("wide")
        self.cbr(self.isnone(v), a, b)
        self.cur = a
        self.put(r, NIL)
        self.br(end)
        self.cur = b
        with self.scope():
            self.put(r, self.unbox(v, v.ty[1]))
        self.br(end)
        self.cur = end
        return self.finish_result(r)

    def isnone(self, v):
        return self.emit("same", [v, self.none()], BOOL) if is_ref(v.ty) else Const(v.ty == NONE, BOOL)

    def present(self, v, exc="TypeError", msg="a value is None here"):
        """The T of a T | None, to be used: an object of a class that is list in all but the name is used as a list"""
        if is_sub(v.ty):
            return self.cast(v, ("list", v.ty[2]))
        if not is_opt(v.ty):
            return v
        t = v.ty[1]
        if self.m.exact:                             # Python says what is wrong with None
            self.loose = True
            self.raiseif(self.isnone(v), "OverflowError", "native int overflow")
            return self.unbox(v, t) if t in SCALAR or is_tuple(t) else self.cast(v, ("list", t[2]) if is_sub(t) else t)
        if t in SCALAR or is_tuple(t):               # the conversion tells
            return self.unbox(v, t)
        self.raiseif(self.isnone(v), exc, msg)
        return self.cast(v, ("list", t[2]) if is_sub(t) else t)

    def const(self, e):
        """The value of a constant int expression, or None."""
        if isinstance(e, ast.Constant) and type(e.value) is int:
            return e.value
        if isinstance(e, ast.Name) and e.id in self.m.consts and e.id not in self.sig.locals and e.id not in self.names and type(self.m.consts[e.id]) is int:
            return self.m.consts[e.id]
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
            v = self.const(e.operand)
            return None if v is None or not -2**63 <= -v < 2**63 else -v

    # ---- statements
    def emptied(self, s):
        """An item of a deque that has been taken out, see queues.py: numbers may stay."""
        t = s.body[0].targets[0]
        if plain_list(self.ty(t.value)):
            with self.scope():
                self.rt("list_gone", self.expr(t.value), self.to(t.slice, INT))

    def body(self, body):
        for s in body:
            self.line = s.lineno
            if getattr(s, "fp_gone", False):
                self.emptied(s)
                continue
            self.start(s)
            getattr(self, "s_" + type(s).__name__)(s)
            if isinstance(s, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr)):
                for x in self.stale:
                    self.drop(x)
                self.stale = []
        self.at = None

    def start(self, s, again=None):
        """Python can take over here.  again: where a loop gets its next item; this function tells how to get the present one again, and the rest"""
        for x in self.stale:
            self.drop(x)
        self.stale = []
        self.doubt = self.mark and stale.doubt(self, s)
        if self.mark:
            self.wanted = resume.wanted(s, self.runs, self.operator) if again is None else ()
            self.at = resume.Point(s, (*self.fors[:-1], (s, again)) if again else tuple(self.fors), again is not None)
            self.at.pad, self.at.caught = (self.pad, self.edges), tuple(self.caught)
            self.emit("mark", [], mode=self.at)
            if again is None and stale.statement(self, s):
                self.current()

    def out_of_date(self):
        """Asks now, before the arguments of a call are evaluated: that is when Python looks up the function."""
        return self.rt("stale") if self.doubt else None

    def looked_up(self, ty, known, name, flag=None):
        """known(), what this code takes for granted; or, if that may be out of date by now, name(): the object that Python finds"""
        if not self.doubt:
            return known()
        self.m.doubted.add(self.f.name)
        out, other, here, end = self.result(ty), self.block("other", True), self.block("same"), self.block("found")
        self.cbr(self.rt("stale") if flag is None else flag, other, here)
        self.cur = here
        with self.scope():
            self.put(out, known())
        self.br(end)
        self.cur = other
        for v in self.thin:                          # code that nobody knows runs now: v has to stay
            self.emit("retain", [v])
            x = self.local(v.ty, "kept", True)
            old = self.load(x)
            self.store(x, v)
            self.emit("release", [old])
        with self.scope():
            o = name()
            if ty != NONE:
                bad, old, soft = self.block("stuck", True), self.err, self.soft
                self.err, self.soft = lambda: bad, True
                v = self.unbox(self.cast(o, ANY) if ty == ANY else o, ty)
                v = self.split(v) if is_tuple(ty) else v
                self.err, self.soft = old, soft
                self.put(out, v)
                here, self.cur = self.cur, bad       # it is of another type, and it is too late for Python: an exception
                self.rt("stuck")
                self.br(self.err())
                bad.caught = self.err().caught
                self.cur = here
            else:
                self.put(out, NIL)
        self.goto(end)
        return self.finish_result(out)

    def variable(self, name):
        """What the module has under this name now"""
        return self.make("obj_item", self.konst(("module", "")), self.konst(("const", name)))

    def call_as(self, fn, shape, vals, near=False):
        """Calls the object fn with the arguments that were written, see as_written().  near: some were ints, and this is not the function that cannot tell"""
        if near:
            self.must(Const(False, BOOL))
        got = sorted([(k, v) for k, v in zip(shape, vals) if k is not None], key=lambda x: (0, 1, 3)[x[0]] if type(x[0]) is int else 2)
        return self.vrt("call_star", self.konst(("const", tuple(k for k, _ in got))), [fn, *(v for _, v in got)])

    def current(self):
        """A test: is this code still up to date?  stale.py removes those that are not needed."""
        self.emit("raiseif", [self.rt("stale"), Const("OverflowError", CSTR), Const("native int overflow", CSTR)], mode="stale", err=self.err())
        self.cur.ins[-1].soft = True

    def operator(self, e):
        """Is the value of e what a method like __getitem__ or __add__ returns?"""
        return self.m.exact and (isinstance(e, (ast.Subscript, ast.BinOp)) or isinstance(e, ast.Compare) and len(e.ops) == 1 and not isinstance(e.ops[0], (ast.In, ast.NotIn))) \
            and self.m.calls.get(id(e), ("",))[0] == "op"

    def runs(self, e):
        """Is e an operation, not a call, that is left to Python?  (Or, in exact mode, one that may be: that of a class which others may be based on)"""
        return self.operator(e) or isinstance(e, (ast.Yield, ast.YieldFrom)) or self.is_dynamic(e) or self.m.calls.get(id(e), ("",))[0] != "each" and isinstance(e, (ast.Attribute, ast.Subscript, ast.UnaryOp)) and isinstance(getattr(e, "ctx", ast.Load()), ast.Load) and self.ty_or_none(e) == ANY and \
            head(self.plain(self.ty_or_none(e.operand if isinstance(e, ast.UnaryOp) else e.value))) == "any"

    def again(self, e, known=False):
        """Can e be evaluated a second time (when its parts are)?  known: its value is put in its place"""
        if known and id(e) in self.decided:          # (True or False)
            return True
        if isinstance(e, ast.Attribute):             # a method
            if id(e) in self.sure:                   # one of a module that is what it was
                return True
            t = self.plain(self.ty_or_none(e.value)) if isinstance(e.value, (ast.Name, ast.Constant)) else None
            return t is not None and (t in (STR, BYTES, CHAR) or head(t) in ("list", "dict", "set", "frozenset") or head(t) == "obj" and any(c.find(e.attr) is not None for c in self.m.classes[t[1]].below()))
        return self.ty_or_none(e) in (INT, FLOAT, BOOL)

    def s_Pass(self, s):
        pass

    def s_Import(self, s):
        """As CPython does it: __import__ gives the first module, or, when names are taken from it, the last"""
        text = lambda x: self.konst(("const", x))
        whole = self.konst(("module", ""))
        if isinstance(s, ast.ImportFrom):
            with self.scope():
                m = self.pin(self.make("obj_import", text(s.module or ""), text(tuple(a.name for a in s.names)), I(s.level), whole))
                for x, a in imports(s):
                    self.assign_new(x, self.cast(self.make("obj_import_from", m, text(a.name)), ANY))
            return
        for x, a in imports(s):
            with self.scope():
                m = self.make("obj_import", text(a.name), text(None), I(0), whole)
                for y in a.name.split(".")[1:] if a.asname else ():
                    m = self.make("obj_import_from", self.pin(m), text(y))
                self.assign_new(x, self.cast(m, ANY))

    s_ImportFrom = s_Import

    def s_Expr(self, s):
        if not isinstance(s.value, ast.Constant):
            self.ignored.add(id(s.value))
            with self.scope():
                self.expr(s.value)

    def target_type(self, t):
        if isinstance(t, ast.Name):
            return self.vty[self.names.get(t.id, t.id)]
        if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Slice):
            return self.plain(self.ty(t.value))
        if isinstance(t, (ast.Tuple, ast.List)):
            return None
        return self.ty(t)

    def index_of(self, t):
        """The index of a subscript as an object"""
        if isinstance(t.slice, ast.Slice):
            vals = self.exprs([x or ast.Constant(None) for x in (t.slice.lower, t.slice.upper, t.slice.step)], keep=True)
            return self.make("obj_slice", *(self.cast(self.box(v), OBJ) for v in vals))
        return self.cast(self.pin(self.box(self.expr(t.slice))), OBJ)

    def apart(self, t, v):
        """[(target, its value)] of the tuple or list t of targets"""
        n = len(t.elts)
        star = next((k for k, e in enumerate(t.elts) if isinstance(e, ast.Starred)), None)
        if star is not None:
            return list(zip([e.value if isinstance(e, ast.Starred) else e for e in t.elts], self.with_rest(v, star, n - 1 - star, self.ty(t.elts[star]))))
        if head(v.ty) == "any" or self.m.exact and not is_sub(v.ty) and not is_list(v.ty) and not is_tuple(v.ty) and not (is_opt(v.ty) and (is_list(v.ty[1]) or is_tuple(v.ty[1]))):
            o = self.make("obj_unpack", self.cast(self.pin(self.box(self.text(v) if v.ty == CHAR else v)), OBJ), I(n))
            v = Tup([self.cast(self.emit("tget", [o, I(k)], OBJ), ANY) for k in range(n)])
        v = self.present(v) if is_sub(v.ty) else v
        if is_list(v.ty):
            have = self.emit("llen", [v], INT)
            same = self.emit("icmp", [have, I(n)], BOOL, "eq")
            if self.m.exact:                     # (Python's message has the number)
                self.must(same)
            else:
                self.raiseif(self.negate(same), "ValueError", f"the number of values to unpack is not {n}")
            v = Tup([self.pin(self.item(v, I(k))) for k in range(n)])
        v = self.split(v)
        if n > 1:
            self.pin(v)
        return list(zip(t.elts, v.items))

    def with_rest(self, v, k, after, ty):
        """The values for k targets, a list of type ty and `after` more"""
        if head(v.ty) == "any":
            o = self.make("obj_unpack_rest", self.cast(v, OBJ), I(k), I(after))
            vals = [self.emit("tget", [o, I(j)], OBJ) for j in range(k + 1 + after)]
            return [self.cast(x, ANY) if j != k else self.surely(x, ("list", ANY)) for j, x in enumerate(vals)]
        v = self.present(v) if is_sub(v.ty) else v
        if is_list(v.ty):
            self.pin(v)
            have = self.emit("llen", [v], INT)
            enough = self.emit("icmp", [have, I(k + after)], BOOL, "ge")
            if self.m.exact:                         # (Python's message has the number)
                self.must(enough)
            else:
                self.raiseif(self.negate(enough), "ValueError", f"not enough values to unpack (expected at least {k + after})")
            end = self.emit("isub", [have, I(after)], INT, "wrap")
            first = [self.pin(self.item(v, I(j))) for j in range(k)]
            last = [self.pin(self.item(v, self.emit("iadd", [end, I(j)], INT, "wrap"))) for j in range(after)]
            return [*first, self.make("slice", v, I(k), end, I(1), I(3), ty=v.ty), *last]
        v = self.pin(self.split(v))
        m = len(v.items) - after
        return [*v.items[:k], self.pin(self.list_of([self.conv(x, ty[1]) for x in v.items[k:m]], ty)), *v.items[m:]]

    def store_to(self, t, v):
        """target = v, for any v; references in v that the statement owns are given away."""
        if isinstance(t, ast.Name):
            self.assign_new(self.names.get(t.id, t.id), v)
        elif isinstance(t, (ast.Tuple, ast.List)):
            pairs = self.apart(t, v)
            if self.m.exact and all(isinstance(e, (ast.Name, ast.Tuple, ast.List, ast.Starred, ast.expr_context)) for e in ast.walk(t)):
                while any(not isinstance(e, ast.Name) for e, _ in pairs):          # all tests come first: Python can start again as long as no variable has changed
                    pairs = [p for e, x in pairs for p in ([(e, x)] if isinstance(e, ast.Name) else self.apart(e, self.pin(x)))]
            for e, x in pairs:
                self.store_to(e, x)
        elif isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id[-1] == "'" and t.attr == "cell_contents":
            self.rt("cell_set", self.cast(self.get(t.value.id), OBJ), self.cast(self.box(self.conv(v, ANY)), OBJ))
        elif isinstance(t, ast.Attribute):
            v = self.pin(self.conv(v, self.ty(t)))
            o = self.receiver(t)
            if head(o.ty) == "any" or is_list(o.ty):          # (or of a class below list)
                self.rt("obj_setattr", self.cast(o, OBJ), self.konst(("const", t.attr), STR), self.cast(v, OBJ))
            else:
                self.set_field(o, t, v)
        elif isinstance(t.slice, ast.Slice):
            v = self.pin(v)
            l = self.present(self.expr(t.value))
            if head(l.ty) in ("any", "array"):
                return self.rt("obj_setitem", self.cast(self.pin(l), OBJ), self.index_of(t), self.cast(self.box(v), OBJ))
            self.rt("set_slice", l, *self.bounds(t.slice), self.conv(v, l.ty))
        else:
            v = self.pin(self.conv(v, self.ty(t)))
            l = self.present(self.expr(t.value))
            with self.over(l, t.slice):
                if head(l.ty) == "any" or self.is_dynamic(t):
                    self.rt("obj_setitem", self.cast(self.pin(l), OBJ), self.index_of(t), self.cast(v, OBJ))
                elif head(l.ty) == "obj":
                    s = self.m.calls[id(t)][1]
                    self.invoke(s, [l, self.expr(t.slice), v], l.ty[1], "__setitem__")
                elif head(l.ty) == "dict":
                    self.dict_set(l, self.expr(t.slice), v)
                else:
                    self.set_item(l, self.place(l, t, None, "list assignment"), v)

    def s_Assign(self, s):
        with self.scope():
            t0 = s.targets[0]
            if isinstance(t0, ast.Tuple) and isinstance(s.value, ast.Attribute) and s.value.attr == "shape" and self.ty_or_none(s.value) is None:       # n, m = x.shape
                b = self.expr(s.value.value)
                for k, v in [(k, self.emit("blen", [b], INT, k)) for k in range(b.ty[2])]:
                    self.store_to(t0.elts[k], v)
                return
            if isinstance(t0, ast.Tuple) and isinstance(s.value, ast.Tuple) and len(s.targets) == 1 and not any(isinstance(e, ast.Starred) for e in t0.elts):
                vals = self.exprs(s.value.elts, [self.target_type(t) for t in t0.elts], True)
                for t, v in zip(t0.elts, vals):
                    self.store_to(t, v)
                for t, e in zip(t0.elts, s.value.elts):
                    self.was_int(e, [t])
                return
            if len(s.targets) == 1 and self.count_up(t0, s.value):
                return
            if len(s.targets) == 1 and self.set_parts(t0, s.value):
                return
            v = self.to(s.value, self.target_type(t0))
            if len(s.targets) > 1:
                self.pin(v)
            for k, t in enumerate(s.targets):
                if k < len(s.targets) - 1:
                    with self.scope():
                        self.store_to(t, self.borrow(v))
                else:
                    self.store_to(t, v)
            self.was_int(s.value, s.targets)

    def borrow(self, v):
        """v without the right to give its references away"""
        if isinstance(v, Tup):
            return Tup([self.borrow(x) for x in v.items], v.ty)
        if isinstance(v, Boxed):
            return Boxed(self.borrow(v.v), v.ty)
        return self.emit("copy", [v], v.ty) if is_ref(v.ty) and not isinstance(v, Const) else v

    def s_AnnAssign(self, s):
        if s.value is not None:
            with self.scope():
                self.store_to(s.target, self.to(s.value, self.target_type(s.target)))
                self.was_int(s.value, [s.target])

    def s_AugAssign(self, s):
        t = s.target
        with self.scope():
            if isinstance(t, ast.Name):
                x = self.names.get(t.id, t.id)
                self.chkset(x)
                v = self.present(self.narrowed(self.get(x), t))
                if self.is_dynamic(s):
                    return self.assign_new(x, self.in_place(s, v))
                if isinstance(s.op, ast.Add) and self.vty[x] == STR:
                    r = self.pin(self.conv(self.expr(s.value), STR))
                    v = self.load(x)                 # the variable gives up its reference: if it was the only one, the text grows in place
                    self.store(x, self.take(self.konst(("const", ""), STR)) if self.pad is not self.fault else Const(None, STR))        # (a handler may look at it)
                    self.store(x, self.rt("str_cat", v, r))
                    return
                r = self.augmented(s, v)
                if r is not None:
                    self.assign_new(x, r)
                return
            if isinstance(t, ast.Attribute):
                o = self.receiver(t)
                if self.effects(s.value):
                    self.pin(o)
                if head(o.ty) == "any":
                    self.pin(o)
                    r = self.in_place(s, self.make("obj_attr", self.cast(o, OBJ), self.konst(("const", t.attr), STR), ty=ANY))
                    self.rt("obj_setattr", self.cast(o, OBJ), self.konst(("const", t.attr), STR), self.cast(r, OBJ))
                    return
                r = self.augmented(s, self.present(self.get_field(o, t)))
                if r is not None:
                    self.set_field(o, t, self.conv(r, self.ty(t)))
                return
            l = self.present(self.expr(t.value))
            late = self.effects(s.value)
            if late or self.effects(t.slice):
                self.pin(l)
            if head(l.ty) == "any" or self.is_dynamic(t):
                l, k = self.cast(self.pin(l), OBJ), self.index_of(t)
                r = self.in_place(s, self.make("obj_item", l, k, ty=ANY))
                self.rt("obj_setitem", l, k, self.cast(r, OBJ))
                return
            if head(l.ty) == "dict":
                k = self.key(l, self.expr(t.slice))
                self.dict_change(l, k, None, lambda v: self.augmented(s, self.present(v)), late or not self.quiet(s.value))
                return
            if head(l.ty) == "obj":
                k = self.pin(self.expr(t.slice))
                get, set_ = self.m.classes[l.ty[1]].find("__getitem__"), self.m.classes[l.ty[1]].find("__setitem__")
                self.invoke(set_, [l, k, self.augmented(s, self.invoke(get, [l, k], l.ty[1], "__getitem__"))], l.ty[1], "__setitem__")
                return
            raw = []
            i = self.place(l, t, raw)
            r = self.augmented(s, self.present(self.item(l, i)))
            if r is None:
                return
            r = self.conv(r, self.ty(t))
            if late and not is_buf(l.ty):            # the list may have shrunk
                i = self.emit("index", [raw[0], self.emit("llen", [l], INT)], INT, "list", self.err())
            self.set_item(l, i, r)

    def is_dynamic(self, e):
        return self.m.calls.get(id(e), ("",))[0] == "dynamic"

    def in_place(self, s, v):
        self.pin(v)
        a = self.cast(self.box(v), OBJ)
        r = self.make("obj_op", I(DYNAMIC[type(s.op)] + 13), a, self.cast(self.box(self.expr(s.value)), OBJ), ty=ANY)
        return self.cast(r, v.ty) if head(v.ty) == "array" else r

    def quiet(self, e):
        """Can evaluating e neither fail nor change anything?"""
        return isinstance(e, ast.Constant) or isinstance(e, ast.Name) and e.id in self.params

    def augmented(self, s, v):
        """v op= s.value, or None if v itself was changed"""
        if self.is_dynamic(s):
            return self.in_place(s, v)
        if is_list(v.ty):
            self.pin(v)
            if isinstance(s.op, ast.Mult):           # the list itself gets other items
                n = self.conv(self.expr(s.value), INT)
                self.rt("set_slice", v, ZERO, ZERO, ZERO, ZERO, self.make("list_repeat", v, n, ty=v.ty))
            else:
                self.extend(v, s.value)
            return None
        if head(v.ty) == "set":
            b = self.expr(s.value)
            return self.make("binop", I(OBIN[type(s.op)] + 7), v, b, ty=v.ty)
        if is_ref(v.ty) and self.effects(s.value):
            self.pin(v)
        return self.binop(s.op, v, s.value, s)

    def give(self, y, how):
        """yield: the reference that the local y holds goes to the caller"""
        v = self.load(y)
        self.store(y, Const(None, OBJ))
        return self.vrt(how, None, [v])

    def e_Yield(self, e):
        y, raw = self.local(OBJ, "y", True), None
        with self.scope():
            if e.value is not None and self.ty(e.value) in (INT, FLOAT, BOOL):
                v = self.expr(e.value)
                x = self.local(v.ty, "raw")
                self.store(x, v)
                v = self.box(self.load(x))
                raw = x, next(i for i in reversed(self.cur.ins) if i.op == "rt" and i.mode[:4] == "box_")
            else:
                v = self.box(self.to(e.value, ANY) if e.value is not None else NIL)
            self.store(y, self.cast(self.take(self.cast(v, OBJ)), OBJ))
        r = self.give(y, "yield")
        if raw:
            self.f.raw[id(next(i for i in reversed(self.cur.ins) if i.op == "vrt" and i.mode == "yield"))] = raw
        return self.cast(r, ANY)

    def e_YieldFrom(self, e):
        it, y = self.local(OBJ, "yf", True), self.local(OBJ, "y", True)
        with self.scope():
            late = self.source(it, e.value, lambda: self.to(e.value, ANY) if self.generator_of(self.ty(e.value)) is None else self.present(self.expr(e.value)))
        self.made_late(it, late)
        self.f.returns |= id(e) not in self.ignored
        head_, do, end = self.block("from"), self.block("give"), self.block("got")
        self.goto(head_)
        self.store(y, self.rt("obj_yf", self.load(it)))
        self.asked(late)
        self.cbr(self.emit("isnull", [self.load(y)], BOOL), end, do)
        self.cur = do
        self.give(y, "yield_raw")
        self.br(head_)
        self.cur = end
        self.assign(it, Const(None, OBJ))
        return self.cast(self.own(self.rt("obj_yf_end")), ANY)

    def generator_of(self, t):
        """The __iter__ of the class of a t, if it is a generator that compiled code can make"""
        t = None if t is None else self.plain(t)
        s = self.m.classes[t[1]].find("__iter__") if isinstance(t, tuple) and t[0] == "obj" else None
        if s is None or not s.gen or s.static or len(s.params) != 1 or s.name not in self.m.funcs:
            return None
        if self.m.values is not None:
            from ..engine import overridden
            if overridden("__iter__"):
                return None
        return s

    def iterator(self, src, v):
        """src = iter(v).  The generator of an object whose class is known is made here, not by Python, and later: see made_late.  -> what that needs, or None"""
        s, o = self.generator_of(v.ty), self.cast(self.box(v), OBJ)
        if s is None:
            self.assign(src, self.cast(self.take(self.rt_new("obj_iter", o)), self.f.locals[src]))
            return None
        me, here, other, end = self.local(s.params[0][1], "of", True), self.block("mine"), self.block("other"), self.block("iter")
        self.cbr(self.emit("same", [self.emit("tyof", [o], OBJ), self.konst(("class", self.plain(v.ty)[1]))], BOOL), here, other)
        self.cur = here
        with self.scope():
            self.assign(me, self.take(self.cast(o, s.params[0][1])))
            self.assign(src, Const(None, self.f.locals[src]))
        self.br(end)
        self.cur = other
        with self.scope():
            self.assign(src, self.cast(self.take(self.rt_new("obj_iter", o)), self.f.locals[src]))
        self.goto(end)
        return s, [me], None

    def called_generator(self, e):
        """For a call of a generator function of this module with the types that it wants: (it, its arguments)"""
        if not isinstance(e, ast.Call) or not isinstance(e.func, ast.Name) or e.keywords or any(isinstance(a, ast.Starred) for a in e.args) or self.m.calls.get(id(e), ("",))[0] != "python":
            return None
        s = self.m.funcs.get(e.func.id)
        if s is None or not s.gen or e.func.id in self.sig.locals or e.func.id in self.names or s.kwonly or s.rest or s.more or len(e.args) != len(s.params):
            return None
        ok = all(t == u and (t in SCALAR or t in (STR, BYTES) or head(t) == "obj" or head(t) in ("list", "dict", "set") and not is_tuple(t[1])) for (_, t), u in zip(s.params, map(self.ty_or_none, e.args)))
        return (s, e.args) if ok else None

    def source(self, src, e, value):
        """src = iter(e); value(): the value of e.  -> what made_late needs"""
        c = self.called_generator(e)
        if c is None:
            return self.iterator(src, value())
        s, args = c
        xs = [self.local(t, "of", True) for _, t in s.params]
        with self.scope():
            vs = self.exprs(args, [t for _, t in s.params], True)
            for x, v, (_, t) in zip(xs, vs, s.params):
                self.assign_new(x, self.conv(v, t))
            self.assign(src, Const(None, self.f.locals[src]))
        return s, xs, e.func

    def made_late(self, src, late):
        """Makes the generator object, unless there is an iterator already.  Nobody can see that it is made only now; and perhaps it need not be made at all (push.py)."""
        if late:
            s, xs, name = late
            make, go, here, other = self.block("make"), self.block("go"), self.block("same"), self.block("changed", True)
            self.cbr(self.emit("isnull", [self.load(src)], BOOL), make, go)
            self.cur = make
            self.cbr(self.rt("stale"), other, here)
            self.cur = other                         # a function or method was replaced since this one began: it is looked up as Python does
            with self.scope():
                o = self.load(xs[0])
                if name is not None:
                    f = self.make("obj_item", self.konst(("module", "")), self.konst(("const", name.id)))
                    o = self.vrt("call", f, [self.load(x) for x in xs])
                self.assign(src, self.cast(self.take(self.rt_new("obj_iter", self.cast(o, OBJ))), self.f.locals[src]))
            for x in xs:
                if is_ref(self.f.locals[x]):
                    self.drop(x)
            self.br(go)
            self.cur = here
            o = self.emit("gencall", [self.load(x) for x in xs], OBJ, s.name, self.err())
            self.f.sites.append([self.cur.ins[-1], None, None])
            self.assign(src, self.cast(o, self.f.locals[src]))
            for x in xs:
                if is_ref(self.f.locals[x]):
                    self.drop(x)
            self.goto(go)

    def asked(self, late):
        """The last instruction is the one that gets the next item."""
        if late:
            self.f.sites[-1][1] = next(i for i in reversed(self.cur.ins) if i.op == "rt" and i.mode in ("obj_next", "obj_yf"))
            return self.f.sites[-1]

    def rt_new(self, name, *args):
        return self.own(self.rt(name, *args))

    def s_Return(self, s):
        keep = None
        if self.sig.gen and s.value is not None:
            with self.scope():
                self.rt("gen_end", self.cast(self.box(self.to(s.value, ANY)), OBJ))
            self.unwind(0, "nothing")
            return self.br(self.exit)
        if not self.m.exact and not self.tries and self.sig.node is not None and self.refuses(self.sig):
            if is_refusal(s.value):
                self.fail("refuse")
                self.cur = self.block("dead")
                return None
            self.other = "passed" if hands_on(s.value, self.sig.node) else None
        if s.value is not None:
            with self.scope():
                v = self.to(s.value, self.ret if self.ret != NONE else None)
                if self.ret != NONE and any(c.runs for c in self.tries):         # what comes now may fail, or return something else
                    keep = self.local(self.ret, "keep_ret", True)
                    self.assign_new(keep, v)
                elif self.ret != NONE:
                    v = self.conv(v, self.ret)
                    self.put_parts("$ret", self.take(self.split(v) if is_tuple(v.ty) else v))
            self.unwind(0, "return" if keep else "nothing", keep)
            if keep:
                self.put_parts("$ret", self.get(keep))
                for x in self.parts(keep):
                    if is_ref(self.f.locals[x]):
                        self.store(x, Const(None, self.f.locals[x]))
        elif self.ret != NONE:
            self.unwind(0, "nothing")
            self.put_parts("$ret", self.take(self.conv(NIL, self.ret)))
        else:
            self.unwind(0, "nothing")
        self.br(self.exit)
        self.cur = self.block("dead")

    def s_If(self, s):
        if id(s) in self.m.settled:
            return self.body(s.body if self.m.settled[id(s)] else s.orelse)
        a, b, end = self.block("then"), self.block("else"), self.block("endif")
        self.branch(s.test, a, b)
        self.given += [(a, s.fp_items)] if getattr(s, "fp_items", None) is not None else []
        for blk, body in ((a, s.body), (b, s.orelse)):
            self.cur = blk
            self.body(body)
            self.br(end)
        self.cur = end

    def s_Assert(self, s):
        ok, bad = self.block("ok"), self.block("bad", True)
        self.branch(s.test, ok, bad)
        self.cur = bad
        if self.m.calls.get(id(s)) == ("any",):
            with self.scope():
                x = self.pin(self.vrt("call", self.konst(("builtin", "AssertionError")), [self.pin(self.box(self.to(s.msg, ANY)))]))
                self.rt("exc_raise", x, Const(None, OBJ))
            self.cur.term = Instr("unreachable", [])
        else:
            self.throw("AssertionError", s.msg)
        self.given += [(ok, s.fp_items)] if getattr(s, "fp_items", None) else []
        self.cur = ok

    def s_Raise(self, s):
        if s.exc is None:
            self.emit("rt", [], mode="exc_same", err=self.way(-2 - self.line))
            self.cur.term = Instr("unreachable", [])
        elif id(s) in self.m.calls:                  # a builtin one
            self.throw(*self.m.calls[id(s)][1:])
        else:
            with self.scope():
                o = self.pin(self.cast(self.box(self.expr(s.exc)), OBJ))
                self.rt("exc_raise", o, self.cast(self.box(self.expr(s.cause)), OBJ) if s.cause else Const(None, OBJ))
            self.cur.term = Instr("unreachable", [])
        self.cur = self.block("dead")

    # ---- try
    @contextmanager
    def guard(self, pad):
        """What fails inside continues in `pad`."""
        old, self.pad, self.edges = (self.pad, self.edges), pad, {}
        yield
        self.pad, self.edges = old

    def clean(self, do, runs=False):
        return Clean(do, runs, self.pad, self.edges, list(self.tries), list(self.loops), dict(self.names), list(self.caught))

    def unwind(self, n, how, value=None):
        """how, value: see s_Try.  What has to be done when `return`, `break` or `continue` leaves all but the outermost n of self.tries"""
        old = self.clean(None)
        for c in reversed(self.tries[n:]):
            c.enter(self)
            c.do(how, value)
        old.enter(self)

    def s_Try(self, s):
        if not s.finalbody:
            return self.excepts(s)

        def last(how, value=None, h=None):
            """how: what comes after it: "pass", "raise" (value: the local with the exception), "return" (the local with the result), "nothing" (return), "break", "continue" """
            old, self.caught = self.caught, [*self.caught, (s, how, value, h)]
            self.body(s.finalbody)
            self.caught = old
        pad, first, end = self.block("finally", True), len(self.owning), self.block("endtry")
        self.tries.append(self.clean(last, True))
        with self.guard(pad):
            self.excepts(s)
        self.tries.pop()
        last("pass")
        self.br(end)
        self.cur = pad
        with self.handler(first) as (e, h, _, _, again):
            last("raise", e, h)
            again()
        self.cur = end

    @contextmanager
    def handler(self, first):
        """Code for an exception that is caught.  first: number of owning locals before the `try`: what the others hold is given up.
        -> the locals with the exception and with the one that was handled before; locals that are released at the end; what makes the code for the end, and for raising it again"""
        self.at = None
        if self.m.exact:                             # a number did not fit: Python starts again
            go = self.block("caught", True)
            self.cbr(self.rt("gave_up"), self.fault, go)
            self.cur = go
        self.emit("rt", [Const(plain_name(self.sig.name), CSTR), Const(self.m.file, CSTR), self.load("$line")], mode="traceback")
        made = self.owning[first:]
        e, h = self.local(OBJ, "exc", True), self.local(OBJ, "handled", True)
        self.handled.append(h)
        self.assign(e, self.rt("exc_catch"))
        for x in made:
            self.drop(x)
        self.assign(h, self.rt("exc_handled"))
        self.rt("exc_handle", self.load(e))
        def leave(how=None, value=None):
            self.rt("exc_handle", self.load(h))
            for x in mine:
                self.drop(x)

        def again():
            self.rt("exc_handle", self.load(h))
            self.drop(h)
            old, self.pad = self.pad, around
            self.emit("rt", [self.load(e)], mode="exc_again", err=self.way(-1))
            self.pad = old
            self.cur.term = Instr("unreachable", [])
        around, bad, mine = self.pad, self.block("bad", True), [h, e]
        self.tries.append(self.clean(leave))
        with self.guard(bad):
            yield e, h, mine, leave, again
        self.tries.pop()
        here, self.cur = self.cur, bad
        self.rt("exc_handle", self.load(h))
        self.drop(h)
        self.br(self.pad)
        self.cur = here

    def excepts(self, s):
        if not s.handlers:
            return self.body(s.body)
        pad, first, end = self.block("except", True), len(self.owning), self.block("endtry")
        with self.guard(pad):
            self.body(s.body)
        self.body(s.orelse)
        self.br(end)
        self.cur = pad
        with self.handler(first) as (e, h, mine, leave, again):
            for hd in s.handlers:
                self.line, nxt = hd.lineno, self.block("dead")
                if hd.type is not None:
                    yes, nxt = self.block("matches"), self.block("other", True)
                    for t in hd.type.elts if isinstance(hd.type, ast.Tuple) else [hd.type]:
                        with self.scope():
                            c = self.rt("exc_match", self.load(e), self.cast(self.box(self.expr(t)), OBJ))
                        no = self.block("no", True)
                        self.cbr(c, yes, no)
                        self.cur = no
                    self.br(nxt)
                    self.cur = yes
                names, caught = dict(self.names), list(self.caught)
                if hd.name:
                    x = self.names[hd.name] = self.local(ANY, "as_" + hd.name, True)
                    self.assign(x, self.take(self.cast(self.load(e), ANY)))
                    mine.append(x)
                self.caught.append((s, "except", e, h))
                self.body(hd.body)
                self.at, self.names, self.caught = None, names, caught
                leave()
                del mine[2:]
                self.br(end)
                self.cur = nxt
            again()
        self.cur = end

    def s_With(self, s, k=0):
        if k == len(s.items):
            return self.body(s.body)
        item, end, pad = s.items[k], self.block("endwith"), self.block("without", True)
        x, got = self.local(OBJ, "leave", True), self.local(ANY, "entered", True)
        first = len(self.owning)
        with self.scope():
            o = self.cast(self.pin(self.box(self.expr(item.context_expr))), OBJ)
            self.assign(x, self.rt("with_exit", o))
            self.assign(got, self.cast(self.rt("with_enter", o), ANY))
        self.at = None
        old, self.caught = self.caught, [*self.caught, (item, "with", x, None)]

        def last(how=None, value=None):
            self.at = None
            self.rt("with_leave", self.load(x), Const(None, OBJ))
            self.drop(x)
        self.tries.append(self.clean(last, True))
        with self.guard(pad):
            if item.optional_vars is not None:
                with self.scope():
                    self.store_to(item.optional_vars, self.load(got))
            self.drop(got)
            self.s_With(s, k + 1)
        self.tries.pop()
        self.caught = old
        last()
        self.br(end)
        self.cur = pad
        with self.handler(first) as (e, _, _, leave, again):
            yes, no = self.block("swallowed", True), self.block("on", True)
            c = self.rt("with_leave", self.load(x), self.load(e))
            self.drop(x)
            self.cbr(c, yes, no)
            self.cur = yes
            leave()
            self.br(end)
            self.cur = no
            again()
        self.cur = end

    def throw(self, exc, msg):
        if msg is None or isinstance(msg, ast.Constant) and type(msg.value) is str and msg.value and "\0" not in msg.value:
            self.raiseif(TRUE, exc, msg.value if msg else "")
        else:
            with self.scope():
                self.rt("raise_text", I(EXC.index(exc)), self.box(self.expr(msg)))
        self.cur.term = Instr("unreachable", [])

    def s_Delete(self, s):
        if getattr(s, "fp_front", False) and is_list(self.ty(s.targets[0].value)):           # see queues.py
            with self.scope():
                return self.rt("list_front", self.expr(s.targets[0].value), self.to(s.targets[0].slice.upper, INT)) and None
        for t in [x for t in s.targets for x in (t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t])]:
            if isinstance(t, ast.Name):
                self.chkset(t.id)
                if t.id in self.kept:
                    self.drop(self.kept[t.id])
                for y in reversed(self.parts(t.id)):
                    if is_ref(self.f.locals[y]):
                        self.drop(y)
                self.emit("unset", [], mode=self.parts(t.id)[0])
                continue
            with self.scope():
                l = self.present(self.expr(t.value))
                if head(l.ty) == "any":
                    l = self.cast(self.pin(l), OBJ)
                    if isinstance(t, ast.Attribute):
                        self.rt("obj_setattr", l, self.konst(("const", t.attr), STR), Const(None, OBJ))
                    else:
                        self.rt("obj_setitem", l, self.index_of(t), Const(None, OBJ))
                elif isinstance(t.slice, ast.Slice):
                    self.rt("set_slice", l, *self.bounds(t.slice), Const(None, OBJ))
                elif head(l.ty) == "dict":
                    self.dict_del(l, self.key(l, self.expr(t.slice)))
                else:
                    self.rt("list_del", l, self.place(l, t, None, "list assignment"))

    def loop_body(self, s, cont, brk):
        self.loops.append((cont, brk, len(self.tries)))
        self.body(s.body)
        self.loops.pop()

    def s_Break(self, s):
        self.unwind(self.loops[-1][2], "break")
        self.br(self.loops[-1][1])
        self.cur = self.block("dead")

    def s_Continue(self, s):
        self.unwind(self.loops[-1][2], "continue")
        self.br(self.loops[-1][0])
        self.cur = self.block("dead")

    def s_While(self, s):
        head, body, els, end = (self.block(n) for n in ("while", "do", "else", "endwhile"))
        self.goto(head)
        self.start(s)
        if self.const(s.test) or isinstance(s.test, ast.Constant) and s.test.value is True:
            self.br(body)
        else:
            self.branch(s.test, body, els)
        self.cur = body
        self.loop_body(s, head, end)
        self.br(head)
        self.cur = els
        self.body(s.orelse)
        self.br(end)
        self.cur = end

    def s_For(self, s):
        end = self.block("endfor")
        inner = not any(isinstance(n, (ast.For, ast.While, ast.Try, ast.With, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) for b in s.body for n in ast.walk(b))
        assigned = any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and isinstance(s.target, ast.Name) and n.id == s.target.id for b in s.body for n in ast.walk(b))
        var = self.names.get(s.target.id, s.target.id) if isinstance(s.target, ast.Name) else None

        def bind(v):
            with self.scope():
                self.store_to(s.target, v)
        self.fors.append([s, None])                  # iterate() tells how to go on

        broke = self.block("broke") if any(isinstance(n, ast.Break) for b in s.body for n in ast.walk(b)) else end

        def body(cont):
            self.fors[-1] = tuple(self.fors[-1])
            self.loop_body(s, cont, broke)

        def after():
            self.fors[-1] = s, lambda: (("zip",), [])         # nothing is left
            self.body(s.orelse)
        self.iterate(s.iter, bind, body, after, inner and not assigned, var, self.fors[-1])
        self.fors.pop()
        self.br(end)
        if broke is not end:
            self.cur = broke
            self.let_go(self.runs_over.get(id(s), ()))
            self.br(end)
        self.cur = end

    # ---- iteration
    def shape_of_loop(self, it):
        if isinstance(it, Slot):
            return it.loop
        if isinstance(it, ast.GeneratorExp):
            return "gen"
        if isinstance(it, ast.Call) and self.ty_or_none(it) is None:
            return it.func.id if isinstance(it.func, ast.Name) else "view"

    def iterate(self, it, bind, body, after=lambda: None, simple=False, var=None, loop=None):
        """Runs bind(item) and body(continue block) for each item, then after().  var: the local that bind only stores to.  loop: [the statement, None],
        where the second becomes a function that gives (how to make the rest of the items, the values for that), see resume.ITEMS"""
        how = self.shape_of_loop(it)
        if how == "gen":
            self.at = None if loop else self.at

            def inner(cont):
                here = self.names
                with self.scope():
                    v = self.expr(it.elt)
                    self.names = outside
                    bind(v)
                body(cont)
                self.names = here
            outside, g = self.names, it.generators[0]
            if len(it.generators) == 1 and isinstance(g.iter, ast.Subscript) and isinstance(g.iter.slice, ast.Slice) and self.ty(it.elt) in SCALAR and not self.effects(it.elt, *g.ifs):
                self.uncut.add(id(g.iter))           # nothing changes the list meanwhile
            old = set(self.f.locals)
            self.nest(it.generators, inner, does=(it.elt, *(loop[0].body if loop else ())))
            if loop:                                 # (for `break`)
                self.runs_over[id(loop[0])] = [x for x, t in self.f.locals.items() if x not in old and x.startswith(("$it", "$c_")) and is_ref(t)]
            return after()
        if how == "range":
            if var is None or self.vty[var] != INT:
                var = self.local(INT, "v")
                run, k = body, var

                def body(cont):
                    bind(self.load(k))
                    run(cont)
            return self.over_range(it, var, body, after, simple, loop)
        if how is None and is_buf(self.ty(it)):
            src = self.local(self.ty(it), "it")
            with self.scope():
                self.store(src, self.expr(it))
            return self.over_buffer(src, bind, body, after, simple)
        old = set(self.f.locals)
        step = self.cursor(it)
        held = [x for x, t in self.f.locals.items() if x not in old and x.startswith("$it") and is_ref(t)]
        if loop:
            self.runs_over[id(loop[0])] = held
            loop[1], self.at = getattr(step, "rest", None), None
            again = getattr(step, "again", None)
        head, cont, end = self.block("each"), self.block("next"), self.block("done")
        self.goto(head)
        if loop and again and not getattr(step, "nested", False):
            self.start(loop[0], again)
        with self.scope():
            nested = loop and again and getattr(step, "nested", False)
            self.later = nested and self.m.exact     # all loops have to be one item further before Python can start again
            v = step(end)
            self.later = False
            if nested:
                self.start(loop[0], again)
                v = self.tried(v)
            if self.item_type(it) != ANY:
                v = self.conv(v, self.item_type(it))
            number = getattr(step, "site", None) and var is not None and v.ty in (INT, FLOAT, BOOL) and self.local(v.ty, "number")
            if number:
                self.store(number, v)
            else:
                bind(v)
            self.at = None if loop else self.at
        if number:                                   # (push.py: a generator that is compiled can come here at once)
            self.goto(self.block("number"))
            step.site[2] = self.cur, number
            bind(self.load(number))
        body(cont)
        self.goto(cont)
        self.br(head)
        self.cur = end
        self.let_go(held)
        after()

    def let_go(self, held):
        """The end of a loop: what it ran over may go away"""
        for x in held:
            old = self.emit("load", [], self.f.locals[x], x)
            self.emit("store", [Const(None, self.f.locals[x])], None, x)
            self.emit("release", [old])

    def nest(self, gens, inner, simple=False, held=None, does=()):
        """The loops of a comprehension; its variables are new ones, which are gone at the end.  does: what is evaluated for each item"""
        g, rest, outer = gens[0], gens[1:], held is None
        if self.m.exact and self.effects(*does, *(x for h in gens for x in h.ifs), *(h.iter for h in rest), leaf=True):
            self.ahead = True                        # Python cannot go on in the middle of it
        held = [] if outer else held
        new = {}

        def make(t, ty):
            if isinstance(t, ast.Name):
                new[t.id] = self.local(ty, "c_" + t.id + "_", True)
            elif any(isinstance(e, ast.Starred) for e in t.elts):
                k = next(k for k, e in enumerate(t.elts) if isinstance(e, ast.Starred))
                for j, e in enumerate(t.elts):
                    make(e.value if j == k else e, self.ty(e) if j == k else ANY if ty == ANY else ty[1] if is_list(ty) else ty[1:][j if j < k else j - len(t.elts)])
            else:
                for e, x in zip(t.elts, ty[1:] if is_tuple(ty) else [ANY if ty == ANY else ty[1]] * len(t.elts)):
                    make(e, x)
        make(g.target, self.ty(g.target))
        for x in new.values():
            held += [y for y in (self.parts(x) if is_tuple(self.vty.get(x)) else [x]) if is_ref(self.f.locals.get(y, INT))]
        old = dict(self.names)

        def bind(v):
            self.names = {**old, **new}
            with self.scope():
                self.store_to(g.target, v)

        def body(cont):
            self.names = {**old, **new}
            for c in g.ifs:
                nxt = self.block("keep")
                self.branch(c, nxt, cont)
                self.cur = nxt
            if rest:
                self.nest(rest, inner, simple, held)
            else:
                inner(cont)
            self.names = dict(old)
        self.iterate(g.iter, bind, body, simple=simple and not rest, var=new[g.target.id] if isinstance(g.target, ast.Name) else None)
        self.names = old
        if outer:
            self.let_go(held)

    def cursor(self, it):
        """Evaluates `it`; -> step(end), which gives the next item or goes to `end`."""
        how = self.shape_of_loop(it)
        ahead, self.ahead = self.ahead, False

        def look(step, t, back):
            """If nobody can take over later: are all items what they should be?  t: what is in it; back(): starts at the first one again"""
            if not ahead or all(x in SCALAR or x in (ANY, OBJ, NONE) for x in t):
                return step

            def item(end):
                v = step(end)
                return self.split(v) if isinstance(v, Boxed) else Tup([self.split(x) if isinstance(x, Boxed) else x for x in v.items], v.ty) if isinstance(v, Tup) else v

            def certain(end):                        # (what is put in later is an error)
                old, self.is_sure = self.is_sure, True
                v = item(end)
                self.is_sure = old
                return v
            head, end = self.block("look"), self.block("looked")
            self.goto(head)
            with self.scope():
                item(end)
            self.br(head)
            self.cur = end
            back()
            return certain

        def more(c, end, own=0):
            """Goes on if c.  own: so many references of this step are none at the end"""
            do = self.block("do")
            if len(self.tmps) > own:                 # zip: what the others gave goes away
                return self.leave(c, do, end)
            self.cbr(c, do, end)
            self.cur = do

        def advance(k, by=1):
            v = self.load(k)
            self.store(k, self.emit("iadd", [v, I(by)], INT, "nowrap"))
            return v

        def hold(e, want=None):
            src = self.local(want or self.plain(self.ty(e)), "it", True)
            with self.scope():
                self.assign_new(src, self.present(self.expr(e)))
            return src
        if how == "enumerate":
            k = self.local(INT, "e")
            self.ahead = ahead
            first = self.cursor(it.args[0]) if len(it.args) == 1 else None
            if first is None:                        # the sequence comes first, but making the counter cannot be seen
                first = self.cursor(it.args[0])
                with self.scope():
                    self.store(k, self.conv(self.expr(it.args[1]), INT))
            else:
                self.store(k, ZERO)

            def step(end):
                v, n = first(end), self.load(k)
                self.store(k, self.emit("iadd", [n, I(1)], INT, *("nowrap",) if len(it.args) == 1 else ("trap", self.err())))
                return Tup([n, v])
            return self.goes_on(step, "enumerate", lambda: [self.load(k)], first)
        if how == "zip":
            steps = []
            for a in it.args:
                self.ahead = ahead
                steps.append(self.cursor(a))
            runs = [any(getattr(s, "runs", False) for s in steps[k + 1:]) for k in range(len(steps))]
            # (the next ones may be generators, and these can change anything: a list that lets its item go)
            return self.goes_on(lambda end: Tup([self.pin(s(end)) if r else s(end) for s, r in zip(steps, runs)]), "zip", lambda: [], *steps)
        back = how == "reversed"
        if back:
            it = it.args[0]
            how = self.shape_of_loop(it)
        if how == "range":
            with self.scope():
                lo, hi, step = self.range_args(it)
                i, left, by = self.local(INT, "i"), self.local(INT, "count"), self.local(INT, "step")
                n = self.emit("rangelen", [lo, hi, step], INT)
                self.store(left, n)
                if back:
                    self.store(i, self.emit("iadd", [lo, self.emit("imul", [self.emit("isub", [n, I(1)], INT, "wrap"), step], INT, "wrap")], INT, "wrap"))
                    step = self.emit("isub", [ZERO, step], INT, "wrap")
                else:
                    self.store(i, lo)
                self.store(by, step)

            def step(end):
                more(self.emit("icmp", [self.load(left), ZERO], BOOL, "ne"), end)
                v = self.load(i)
                self.store(i, self.emit("iadd", [v, self.load(by)], INT, "wrap"))
                self.store(left, self.emit("isub", [self.load(left), I(1)], INT, "wrap"))
                return v
            return self.goes_on(step, "range", lambda: [self.load(i), self.load(left), self.load(by)])
        k = self.local(INT, "k")
        if how == "view":
            src = hold(it.func.value)
            return look(self.over_dict(src, k, it.func.attr, more), self.vty[src][1:], lambda: self.store(k, ZERO))
        t = self.plain(self.ty(it))
        if head(t) in ("any", "obj"):
            src = self.local(ANY, "it", True)
            def value():
                x = self.present(self.expr(it))
                return self.cast(self.vrt("call", self.konst(("builtin", "reversed")), [self.pin(self.cast(x, OBJ))]), OBJ) if back else x
            with self.scope():
                late = self.iterator(src, value()) if back else self.source(src, it, value)
            self.made_late(src, late)
            late = [late]
            item = self.local(ANY, "item", True)

            def step(end):
                v = self.own(self.rt("obj_next", self.cast(self.load(src), OBJ)))
                if late:
                    step.site = self.asked(late.pop())
                more(self.emit("bnot", [self.emit("isnull", [v], BOOL)], BOOL), end, 1)
                if step.nested:
                    self.assign(item, self.take(self.cast(v, ANY)))
                    return self.load(item)
                return self.cast(v, ANY)
            step = self.goes_on(step, "iter", lambda: [self.load(src)])
            step.runs = True
            step.nested = self.m.soft and self.item_type(it) != ANY              # the item is tested, and may be no such thing: then Python goes on with it
            if step.nested:
                step.again = lambda: (("first", None, None), [self.load(item), self.load(src)])
            return step
        if head(t) == "dict":
            src = hold(it)
            return look(self.over_dict(src, k, "keys", more), self.vty[src][1:2], lambda: self.store(k, ZERO))
        if head(t) == "frozenset":
            src, n = hold(it), self.local(INT, "n")
            self.store(k, ZERO)
            self.store(n, self.rt("fs_len", self.load(src)))

            def step(end):
                p = self.rt("fs_next", self.load(src), self.load(k))
                self.store(k, p)
                more(self.emit("icmp", [p, ZERO], BOOL, "ge"), end)
                return self.unbox(self.rt("pd_key"), t[1])
            return self.goes_on(step, "set", lambda: [self.load(src), self.load(n), self.rt("rank", self.load(src), self.load(k))])
        if head(t) == "set":
            src, n = hold(it), self.local(INT, "n")
            self.store(k, ZERO)
            self.store(n, self.rt("set_len", self.load(src)))

            def step(end):
                s = self.load(src)
                self.raiseif(self.emit("icmp", [self.rt("set_len", s), self.load(n)], BOOL, "ne"), "RuntimeError", "Set changed size during iteration")
                p = self.rt("set_next", s, self.load(k))
                self.store(k, p)
                more(self.emit("icmp", [p, ZERO], BOOL, "ge"), end)
                return self.unbox(self.rt("pd_key"), t[1])
            return self.goes_on(step, "set", lambda: [self.load(src), self.load(n), self.rt("rank", self.load(src), self.load(k))])
        if is_buf(t):
            src = self.local(t, "it")
            with self.scope():
                self.store(src, self.expr(it))
            self.store(k, ZERO)

            def step(end):
                b, i = self.load(src), advance(k)
                more(self.emit("icmp", [i, self.emit("blen", [b], INT, 0)], BOOL, "lt"), end)
                return self.item(b, [i])
            return step
        if id(it) in self.uncut and is_list(t) and it.slice.step is None:           # for x in xs[a:b], without a new list
            src, stop = hold(it.value, t), self.local(INT, "stop")
            with self.scope():
                a, b, _, _ = self.bounds(it.slice)
                n = self.emit("llen", [self.load(src)], INT)

                def fix(v):
                    v = self.emit("select", [self.emit("icmp", [v, ZERO], BOOL, "lt"), self.emit("iadd", [v, n], INT, "wrap"), v], INT)
                    v = self.emit("select", [self.emit("icmp", [v, ZERO], BOOL, "lt"), ZERO, v], INT)
                    return self.emit("select", [self.emit("icmp", [v, n], BOOL, "gt"), n, v], INT)
                self.store(k, fix(a) if it.slice.lower is not None else ZERO)
                self.store(stop, fix(b) if it.slice.upper is not None else n)

            def step(end):
                i = self.load(k)
                more(self.emit("icmp", [i, self.load(stop)], BOOL, "lt"), end)
                self.store(k, self.emit("iadd", [self.load(k), I(1)], INT, "nowrap"))
                return self.item(self.load(src), i, t)
            return step
        if is_tuple(t):                              # items of one type
            t = "list", wide(t[1])
            src = self.local(t, "it", True)
            with self.scope():
                self.assign_new(src, self.list_of(self.split(self.present(self.expr(it))).items, t))
        else:
            src = hold(it, STR if t == CHAR else t)
        self.store(k, self.emit("llen", [self.load(src)], INT) if back else ZERO)

        def step(end):
            s = self.load(src)
            if back:
                i = self.emit("isub", [self.load(k), I(1)], INT, "nowrap")
                self.store(k, i)
                more(self.emit("icmp", [i, self.emit("llen", [s], INT)], BOOL, "ult"), end)
            else:
                i = self.load(k)
                more(self.emit("icmp", [i, self.emit("llen", [s], INT)], BOOL, "lt"), end)
                self.store(k, self.emit("iadd", [self.load(k), I(1)], INT, "nowrap"))
            old, self.is_sure = self.is_sure, self.is_sure or isinstance(it, (ast.List, ast.ListComp))          # (nobody else has that list)
            v = self.item(s, i, t)
            self.is_sure = old
            if is_list(t) and not back:
                self.f.takes.append((next(i for i in reversed(self.cur.ins) if i.op == "lget"), src))
            return v
        return look(self.goes_on(step, "back" if back else "list", lambda: [self.load(src), self.load(k)]), t[1:] if is_list(t) else (), lambda: self.store(k, self.emit("llen", [self.load(src)], INT) if back else ZERO))

    def item_type(self, it):
        """What a generator says about its items"""
        return self.m.items.get(id(it), ANY)

    def goes_on(self, step, kind, vals, *parts):
        """Tells how Python can go on with a loop"""
        rests = [getattr(p, "rest", None) for p in parts]

        def rest():
            mine, more = vals(), [r() for r in rests]
            return (kind, *[None] * len(mine), *[r for r, _ in more]), mine + [v for _, vs in more for v in vs]
        if None not in rests:
            step.rest = rest
            step.runs = any(getattr(p, "runs", False) for p in parts)
            step.nested = bool(parts)
            olds = [getattr(p, "again", None) for p in parts]

            def again():
                recipe, mine = rest() if not parts else (None, vals())
                if kind in ("list", "back", "dict", "set"):
                    n = 1 if kind in ("list", "back") else 2
                    mine[n] = self.emit("iadd", [mine[n], I(1 if kind == "back" else -1)], INT, "wrap")
                elif kind == "enumerate":
                    mine[0] = self.emit("iadd", [mine[0], I(-1)], INT, "wrap")
                more = [r() for r in olds]
                return recipe or (kind, *[None] * len(mine), *[r for r, _ in more]), mine + [v for _, vs in more for v in vs]
            if None not in olds and kind not in ("range", "iter"):
                step.again = again
        return step

    def over_dict(self, src, k, what, more):
        d, n = self.load(src), self.local(INT, "n")
        t = d.ty
        plain = dict_kinds(t) == "OO"
        self.store(k, ZERO)
        self.store(n, self.emit("llen", [d], INT))
        left = self.local(INT, "left")
        self.store(left, self.load(n))

        def expected():
            """An item was found.  Are there more than there were at first?"""
            m = self.load(left)
            self.raiseif(self.emit("icmp", [m, ZERO], BOOL, "le"), "RuntimeError", "dictionary keys changed during iteration")
            self.store(left, self.emit("isub", [m, I(1)], INT, "nowrap"))

        def step(end):
            if not plain:
                skip = self.block("entry")
                self.goto(skip)
            d = self.load(src)
            self.raiseif(self.emit("icmp", [self.emit("llen", [d], INT), self.load(n)], BOOL, "ne"), "RuntimeError", "dictionary changed size during iteration")
            if plain:
                p = self.rt("pd_next", d, self.load(k))
                self.store(k, p)
                more(self.emit("icmp", [p, ZERO], BOOL, "ge"), end)
                key, val = self.rt("pd_key"), self.rt("pd_val")
                expected()
            else:
                i = self.load(k)
                more(self.emit("icmp", [i, self.emit("ecount", [d], INT)], BOOL, "lt"), end)
                self.store(k, self.emit("iadd", [self.load(k), I(1)], INT, "nowrap"))
                e = self.emit("eat", [d, i], ENT)
                live = self.block("live")
                self.cbr(self.emit("elive", [e], BOOL), live, skip)
                self.cur = live
                expected()
                key = self.emit("ekey", [e], INT if t[1] == INT else OBJ) if what != "values" else None
                val = self.emit("eget", [e], stored(t[2])) if what != "keys" else None
            key = key if what == "values" or key.ty == t[1] else self.unbox(key, t[1])
            val = val if what == "keys" or val.ty in SCALAR else self.unbox(val, t[2])
            return key if what == "keys" else val if what == "values" else Tup([key, val])
        return self.goes_on(step, "dict", lambda: [self.load(src), self.load(n), self.rt("rank", self.cast(self.load(src), OBJ), self.load(k)), self.konst(("const", what), STR)])

    def over_buffer(self, src, bind, body, after, simple):
        """As `for k in range(len(src)): var = src[k]`: the length of a view does not change."""
        k, n = self.local(INT, "k"), self.local(INT, "a")
        self.store(n, self.emit("blen", [self.load(src)], INT, 0))

        def first(cont):
            b = self.load(src)
            i = self.emit("index", [self.load(k), self.emit("blen", [b], INT, 0)], INT, "buf", self.err())
            bind(self.item(b, [i]))
            body(cont)
        self.over_range(Slot(n, args=[Slot(n)]), k, first, after, simple)

    def range_args(self, c):
        a = self.exprs(c.args, [INT] * len(c.args))
        step = a[2] if len(a) > 2 else I(1)
        lo, hi = (ZERO, a[0]) if len(a) == 1 else a[:2]
        if not isinstance(step, Const):
            self.raiseif(self.emit("icmp", [step, ZERO], BOOL, "eq"), "ValueError", "range() arg 3 must not be zero")
        elif step.v == 0:
            self.raiseif(TRUE, "ValueError", "range() arg 3 must not be zero")
            step = I(1)
        return lo, hi, step

    def over_range(self, c, var, body, after, simple, loop=None):
        with self.scope():
            lo, hi, step = self.range_args(c)
            i, mn, mx = self.local(INT, "i"), self.local(INT, "mn"), self.local(INT, "mx")
            self.store(i, lo)
            unit = isinstance(step, Const) and step.v in (1, -1)
            if unit:
                lim = self.local(INT, "lim")
                self.store(lim, hi)
                up = step.v == 1
                self.store(mn, lo if up else self.emit("iadd", [hi, I(1)], INT, "wrap"))
                self.store(mx, self.emit("isub", [hi, I(1)], INT, "wrap") if up else lo)
            else:                                    # count the items; the variable itself could overflow
                lim, st = self.local(INT, "count"), self.local(INT, "step")
                n = self.emit("rangelen", [lo, hi, step], INT)
                self.store(lim, n)
                self.store(st, step)
                last = self.emit("iadd", [lo, self.emit("imul", [self.emit("isub", [n, I(1)], INT, "wrap"), step], INT, "wrap")], INT, "wrap")
                up = self.emit("icmp", [step, ZERO], BOOL, "gt")
                self.store(mn, self.emit("select", [up, lo, last], INT))
                self.store(mx, self.emit("select", [up, last, lo], INT))
        if loop:
            self.at = None
            loop[1] = lambda: (("until", None, None, step.v), [self.load(i), self.load(lim)]) if unit else (("after", None, None, None), [self.load(i), self.load(lim), self.load(st)])
        self.f.bound[i] = (mn, mx)
        pre = self.cur
        start = len(self.f.blocks)
        head, do, cont = self.block("for"), self.block("do"), self.block("next")
        done = Block(f"done{self.n}")
        self.goto(head)
        self.cbr(self.emit("icmp", [self.load(i), self.load(lim)], BOOL, "lt" if up else "gt") if unit else self.emit("icmp", [self.load(lim), ZERO], BOOL, "ne"), do, done)
        self.cur = do
        self.store(var, self.load(i))
        body(cont)
        self.goto(cont)
        if unit:
            self.store(i, self.emit("iadd", [self.load(i), step], INT, "nowrap"))
        else:
            self.store(i, self.emit("iadd", [self.load(i), self.load(st)], INT, "wrap"))
            self.store(lim, self.emit("isub", [self.load(lim), I(1)], INT, "wrap"))
        self.br(head)
        if simple:
            self.f.loops.append(Loop(pre, head, self.f.blocks[start:], var, mn, mx))
        self.f.blocks.append(done)
        self.cur = done
        after()

    # ---- conditions
    def branch(self, e, yes, no):
        """Jumps to yes or no; short circuits become control flow."""
        if isinstance(e, ast.Constant):
            return self.br(yes if e.value else no)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return self.branch(e.operand, no, yes)
        if isinstance(e, ast.BoolOp):
            both = isinstance(e.op, ast.And)
            for v in e.values[:-1]:
                nxt = self.block("and" if both else "or")
                self.branch(v, nxt if both else yes, no if both else nxt)
                self.cur = nxt
            return self.branch(e.values[-1], yes, no)
        if isinstance(e, ast.IfExp):                 # (as in Python: __bool__ of the side that is taken is called once)
            a, b = self.block("then"), self.block("else")
            self.branch(e.test, a, b)
            for x, v in (a, e.body), (b, e.orelse):
                self.cur = x
                self.branch(v, yes, no)
            return None
        with self.scope():
            if isinstance(e, ast.Compare) and id(e) in self.m.calls and len(e.ops) > 1:
                c = self.chain(e, no)
            elif isinstance(e, ast.Compare) and len(e.ops) > 1:
                a = self.expr(e.left)
                for k, (op, r) in enumerate(zip(e.ops, e.comparators)):
                    if self.effects(*e.comparators[k:]):
                        self.pin(a)
                    b = self.operand(op, r)
                    c = self.compare(op, a, b)
                    if k == len(e.ops) - 1:
                        break
                    self.leave(c, self.block("chain"), no)
                    a = self.expr(r) if isinstance(r, ast.Name) and b.ty == INT else b      # (so that the next test is one of the variable)
            elif isinstance(e, ast.Compare) and self.is_dynamic(e):
                c = self.decide(e, lambda: self.rt("rich", *self.both(e), I(RICH[PRED[type(e.ops[0])]])))
            else:
                c = self.decide(e, lambda: self.truth(self.expr(e)))
        self.cbr(c, yes, no)

    def decide(self, e, f):
        """f(): is e true?  That may have run any code (__eq__, __bool__): if something later in the statement fails, the answer stands for e"""
        if id(e) in self.decided:                       # (this code is made more than once)
            self.kept.pop(id(e))
            self.kept.update({k: x for k, x in [(id(e), self.decided[id(e)][0])] if x is not None})
        old, self.within = self.within, (*self.within, e)
        c = f()
        self.within = old
        if self.at and isinstance(c, Temp) and self.cur.ins and self.cur.ins[-1].dst is c and self.cur.ins[-1].mode in ("rich", "truth"):
            x = self.decided[id(e)][1] if id(e) in self.decided else self.local(BOOL, "keep")
            self.decided[id(e)] = self.kept.get(id(e)), x
            self.kept[id(e)] = x
            self.store(x, c)
        elif id(e) not in self.decided and not (id(e) in self.kept and self.operator(e)) and not (isinstance(c, Temp) and self.cur.ins and (last := self.cur.ins[-1]).op == "store" and last.args[0] is c and last.mode == self.kept.get(id(e))):       # (else expr() has kept it)
            self.open.add(id(e))
        return c

    def both(self, e):
        """The sides of a comparison as objects"""
        return [self.cast(self.box(v), OBJ) for v in self.exprs([e.left, e.comparators[0]])]

    def set_len(self, v):
        return self.rt("fs_len" if head(v.ty) == "frozenset" else "set_len", v)

    def truth(self, v):
        t = v.ty
        if t == BOOL:
            return v
        if t == INT:
            return self.emit("icmp", [v, ZERO], BOOL, "ne")
        if t == FLOAT:
            return self.emit("fcmp", [v, Const(0.0, FLOAT)], BOOL, "ne")
        if is_tuple(t) or t in (NONE, CHAR):
            return Const(t != NONE and (t == CHAR or len(t) > 1), BOOL)
        if is_set(t):
            return self.emit("icmp", [self.set_len(v), ZERO], BOOL, "ne")
        if head(t) == "obj" or is_opt(t) and head(t[1]) == "obj":
            c = self.m.classes[t[1] if head(t) == "obj" else t[1][1]]
            if any(x in b.methods for b in [*c.below(), *c.mro()] for x in ("__bool__", "__len__")):
                return self.rt("truth", v)
            return TRUE if head(t) == "obj" else self.emit("bnot", [self.isnone(v)], BOOL)
        if is_opt(t) or head(t) in ("any", "fn"):
            return self.rt("truth", v)
        return self.emit("icmp", [self.emit("llen", [v], INT), ZERO], BOOL, "ne")

    def small(self, v):
        """Does the int v convert to float exactly?"""
        if isinstance(v, Const):
            return Const(abs(v.v) <= 2**53, BOOL)
        return self.emit("icmp", [self.emit("iadd", [v, I(2**53)], INT, "wrap"), I(2**54 + 1)], BOOL, "ult")

    def merge(self, cond, ty, a, b, cold=False):
        """cond ? a() : b(), with control flow."""
        if isinstance(cond, Const):
            return a() if cond.v else b()
        r = self.local(ty, "r")
        x, y, end = self.block("fast" if cold else "a"), self.block("slow" if cold else "b", cold), self.block("join")
        self.cbr(cond, x, y)
        for blk, f in ((x, a), (y, b)):
            self.cur = blk
            with self.scope():
                self.store(r, f())
            self.br(end)
        self.cur = end
        return self.load(r)

    def negate(self, c):
        return Const(not c.v, BOOL) if isinstance(c, Const) else self.emit("bnot", [c], BOOL)

    def operand(self, op, e):
        """The right side of a comparison: a display after `in` is not made into an object"""
        if isinstance(op, (ast.In, ast.NotIn)) and isinstance(e, (ast.Tuple, ast.List, ast.Set)) and is_tuple(self.ty(e)):
            return Tup(self.exprs(e.elts), self.ty(e))
        return self.expr(e)

    def compare(self, op, a, b):
        if isinstance(op, (ast.Is, ast.IsNot)):
            if apart(a.ty, b.ty):                    # never the same object: so only None is None
                c = self.emit("band", [self.isnone(a), self.isnone(b)], BOOL) if is_opt(a.ty) and is_opt(b.ty) else Const(False, BOOL)
                return c if isinstance(op, ast.Is) else self.negate(c)
            if ANY in (a.ty, b.ty):
                a, b = (self.cast(self.box(x), OBJ) for x in (a, b))
            c = self.isnone(a) if b.ty == NONE else self.isnone(b) if a.ty == NONE else self.emit("same", [a, b], BOOL)
            return c if isinstance(op, ast.Is) else self.negate(c)
        if isinstance(op, (ast.In, ast.NotIn)):
            c = self.contains(a, self.present(b))
            return c if isinstance(op, ast.In) else self.negate(c)
        return self.relation(PRED[type(op)], a, b)

    def relation(self, p, a, b):
        x, y = a.ty, b.ty
        if x == y == FLOAT:
            return self.emit("fcmp", [a, b], BOOL, p)
        if x in (INT, BOOL) and y in (INT, BOOL):
            return self.emit("icmp", [self.conv(a, INT), self.conv(b, INT)], BOOL, p)
        if x == y == CHAR:
            return self.emit("icmp", [self.cast(a, INT), self.cast(b, INT)], BOOL, p)
        if x in (INT, BOOL, FLOAT) and y in (INT, BOOL, FLOAT):
            return self.mixed(p, a, b)
        text = (STR, CHAR)
        if x in text and y in text:
            if p in ("eq", "ne"):
                if CHAR in (x, y):
                    s, c = (a, b) if y == CHAR else (b, a)
                    one = self.emit("icmp", [self.emit("llen", [s], INT), I(1)], BOOL, "eq")
                    r = self.merge(one, BOOL, lambda: self.emit("icmp", [self.emit("cget", [s, ZERO], INT), self.cast(c, INT)], BOOL, "eq"), lambda: Const(False, BOOL))
                else:
                    r = self.rt("str_eq", a, b)
                return r if p == "eq" else self.negate(r)
            return self.emit("icmp", [self.rt("str_cmp", self.text(a), self.text(b)), ZERO], BOOL, p)
        if x == y == BYTES:
            return self.emit("icmp", [self.rt("bytes_cmp", a, b), ZERO], BOOL, p)
        if NONE in (x, y) and p in ("eq", "ne"):
            c = self.isnone(b if x == NONE else a)
            return c if p == "eq" else self.negate(c)
        if is_tuple(x) and is_tuple(y):
            if isinstance(a, Boxed) and isinstance(b, Boxed) and not all(t in SCALAR for t in x[1:]):
                return self.rt("rich", a.v, b.v, I(RICH[p]))
            return self.tuples(p, self.split(a), self.split(b))
        if head(x) == head(y) == "obj" and not any("__eq__" in c.methods for t in (x, y) for c in [*self.m.classes[t[1]].mro(), *self.m.classes[t[1]].below()]):
            return self.emit("same", [a, b], BOOL) if p == "eq" else self.negate(self.emit("same", [a, b], BOOL))
        if (is_opt(x) or is_opt(y)) and p not in ("eq", "ne"):
            return self.relation(p, self.present(a), self.present(b))
        return self.rt("fs_cmp" if x == y == FS else "rich", self.box(a), self.box(b), I(RICH[p]))

    def tuples(self, p, a, b):
        """Item by item; the first difference decides."""
        n = min(len(a.items), len(b.items))
        r, end = self.local(BOOL, "v"), self.block("endcmp")
        for k in range(n):
            last = k == n - 1 and len(a.items) == len(b.items)
            with self.scope():
                if last:
                    self.store(r, self.relation(p, a.items[k], b.items[k]))
                    continue
                c = self.relation("eq", a.items[k], b.items[k])
                self.store(r, Const(p == "ne", BOOL) if p in ("eq", "ne") else c)
            differ, nxt = self.block("differ"), self.block("equal")
            self.cbr(c, nxt, differ)
            self.cur = differ
            if p not in ("eq", "ne"):
                with self.scope():
                    self.store(r, self.relation(p, a.items[k], b.items[k]))
            self.br(end)
            self.cur = nxt
        if len(a.items) != len(b.items) or not n:
            d = len(a.items) - len(b.items)
            self.store(r, Const({"eq": d == 0, "ne": d != 0, "lt": d < 0, "le": d <= 0, "gt": d > 0, "ge": d >= 0}[p], BOOL))
        self.goto(end)
        return self.load(r)

    def contains(self, a, b):
        t = b.ty
        if is_tuple(t):
            b = self.split(b)
            c = Const(False, BOOL)
            if all(x.ty in (*SCALAR, NONE) for x in b.items) and a.ty in SCALAR:
                for x in b.items:
                    one = self.relation("eq", a, x)
                    c = one if isinstance(c, Const) else self.emit("bor", [c, one], BOOL)
                return c
            r, end = self.local(BOOL, "v"), self.block("found")
            for x in b.items:
                with self.scope():
                    self.store(r, self.relation("eq", a, x))
                nxt = self.block("or")
                self.cbr(self.load(r), end, nxt)
                self.cur = nxt
            self.store(r, c)
            self.goto(end)
            return self.load(r)
        if head(t) == "any":
            return self.rt("contains", self.cast(b, OBJ), self.cast(self.box(a), OBJ))
        if t == CHAR:
            return self.relation("eq", a, b) if a.ty == CHAR else self.rt("str_has", self.text(b), a)
        if t == STR:
            return self.rt("char_in", b, self.cast(a, INT)) if a.ty == CHAR else self.rt("str_has", b, a)
        if t == BYTES and a.ty in (BYTES, INT, BOOL):
            return self.rt("bytes_has", b, a) if a.ty == BYTES else self.rt("byte_in", b, self.conv(a, INT))
        if head(t) == "dict":
            return self.dict_find(b, self.key(b, a))[0]
        if t == FS:
            return self.rt("fs_has", b, self.conv(a, INT))
        if is_set(t):
            return self.rt("set_has", b, self.box(self.conv(a, t[1])))
        if is_list(t):
            return self.emit("icmp", [self.list_find(b, self.conv(a, t[1]), 0), ZERO], BOOL, "ge")
        return self.rt("contains", b, self.box(a))

    def list_find(self, l, v, how):
        """Position of v; how: 0 -1 if it is not there, else ValueError"""
        if plain_list(l.ty):
            return self.rt("list_find", l, self.box(v), I(how))
        k = self.rt("find_float", l, v) if v.ty == FLOAT else self.rt("find_int", l, self.conv(v, INT))
        if how:
            self.raiseif(self.emit("icmp", [k, ZERO], BOOL, "lt"), "ValueError", "list.index(x): x not in list" if how == 1 else "list.remove(x): x not in list")
        return k

    def mixed(self, p, a, b):
        if a.ty == FLOAT:
            a, b, p = b, a, {"lt": "gt", "gt": "lt", "le": "ge", "ge": "le"}.get(p, p)
        a = self.conv(a, INT)

        def slow():                                  # exact comparison of an int that a float cannot hold
            r = self.rt("cmp_if", a, b)
            if p in ("le", "ge"):
                return self.emit("icmp", [self.emit("iadd", [r, I(p == "le")], INT, "wrap"), I(2)], BOOL, "ult")
            return self.emit("icmp", [r, I({"lt": -1, "gt": 1}.get(p, 0))], BOOL, "ne" if p == "ne" else "eq")
        return self.merge(self.small(a), BOOL, lambda: self.emit("fcmp", [self.flt(a), b], BOOL, p), slow, True)

    # ---- expressions
    def by_theorem(self, e, u):
        """The faster side of a proved equation.  When it has no value, since a number does not fit, an exception is raised or it gives up, what is written is computed after all."""
        ty = self.ty(e)
        r, slow, end = self.local(ty, "th"), self.block("slow", True), self.block("proved")
        old = self.at, self.wanted, self.mark, self.soft, self.line, self.fors, self.answer
        self.at, self.wanted, self.mark, self.soft, self.fors = None, (), False, True, []
        first = len(self.owning)
        self.goto(self.block("fast"))                # (what has a value now, has one in `slow`)
        self.answer = r, end
        with self.guard(slow):
            self.body(u.body)
        self.at, self.wanted, self.mark, self.soft, self.line, self.fors, self.answer = old
        self.cur = slow
        self.rt("exc_clear")
        for x in self.owning[first:]:
            self.drop(x)
        with self.scope():
            self.store(r, self.conv(getattr(self, "e_" + type(e).__name__)(e), ty))
        self.goto(end)
        return self.load(r)

    def s_Answer(self, s):
        r, end = self.answer
        with self.scope():
            self.store(r, self.conv(self.expr(s.value), self.f.locals[r]))
        self.br(end)
        self.cur = self.block("dead")

    def s_GiveUp(self, s):
        self.br(self.pad)
        self.cur = self.block("dead")

    def expr(self, e):
        """The value of e.  Objects that were only needed on the way to it go away now, as in Python, if anybody can see that: f(D()) + g()"""
        n, k = len(self.tmps), len(self.stale)
        src, self.src = self.src, e
        v = self.evaluate(e)
        self.src = src
        if len(self.tmps) > n or len(self.stale) > k:
            self.done_with(e, v, n, k)
        return v

    def done_with(self, e, v, n, k):
        quiet = lambda x: stale.quiet(self.f.locals[x], self.m.classes, self.calm)
        mine = self.kept.get(id(e))
        old, kept = [x for x in self.tmps[n:] if x[0] not in self.gone and not quiet(x[0])], [x for x in self.stale[k:] if x != mine and not quiet(x)]
        if not old and not kept:
            return
        parts = [self.base(x) for x in self.pieces(v) if is_ref(x.ty)]
        if not all(isinstance(x, Const) or any(w is x and y not in self.gone for y, w in self.tmps) for x in parts):
            return                                   # it may be a part of one of them
        old = [x for x in old if not any(x[1] is w for w in parts)]
        if id(e) not in self.kept:
            self.keep(e, v, True)
            if id(e) not in self.kept:               # the items of a tuple that is not made: Python makes it, from what was kept
                kept = []
        within, self.within = self.within, (*self.within, e)            # it belongs to e, which is not done again
        for x in kept:
            self.drop(x)
        if kept:
            self.emit("mark", [], mode=tuple(kept))
        for x in reversed(old):
            self.drop(x[0])
        self.within = within
        self.tmps = [x for x in self.tmps if not any(x is y for y in old)]

    def pieces(self, v):
        return [x for w in v.items for x in self.pieces(w)] if isinstance(v, Tup) else self.pieces(v.v) if isinstance(v, Boxed) else [v]

    def evaluate(self, e):
        u = self.m.uses.get(id(e))
        if u and not self.effects(*u.values):
            self.used.append(u.rule.name)
            v = self.by_theorem(e, u)
            return self.keep(e, v) if id(e) in self.wanted and not isinstance(e, ast.Call) else v
        if self.at and self.runs(e):
            old, op = self.within, self.op
            self.within, self.op = (*old, e), e if self.operator(e) else None
            v = getattr(self, "e_" + type(e).__name__)(e)
            v = self.keep(e, v)
            self.within, self.op = old, op
            if isinstance(e, (ast.Yield, ast.YieldFrom)):       # what this code took as constant may have changed
                if self.m.exact:
                    self.must(self.emit("bnot", [self.rt("stale")], BOOL))
            if stale.later(self, e):
                self.current()
            return v
        op, self.op = self.op, None
        v = getattr(self, "e_" + type(e).__name__)(e)
        self.op = op
        return self.keep(e, v) if id(e) in self.wanted and not isinstance(e, ast.Call) else v

    def to(self, e, want):
        """e, where a `want` is needed"""
        if want is not None:
            self.settle(e, want)
            if want == FLOAT and (self.f.name, id(e)) in self.m.blind_values and self.ty_or_none(e) in (INT, BOOL):
                return self.near(self.expr(e))
        self.goal = e, want
        v = self.expr(e)
        if head(v.ty) == "any" and want != ANY and self.at and id(e) in self.kept:       # if it is something else, that is all that Python needs
            old, self.looking = self.looking, (e, self.kept[id(e)])
            v = self.conv(v, want)
            self.looking = old
            return v
        return self.conv(v, want)

    def settle(self, e, want):
        """An empty list or dict in e takes its type from where it goes."""
        t = self.ty_or_none(e)
        if t is None or not open_(t):
            return
        if is_opt(want) and not is_opt(t):
            want = want[1]
        if head(t) != head(want) or is_tuple(t) and len(t) != len(want):
            return
        self.m.types[id(e)] = want
        if isinstance(e, ast.Tuple):
            for x, w in zip(e.elts, want[1:]):
                self.settle(x, w)
        elif isinstance(e, ast.List):
            for x in e.elts:
                self.settle(x, want[1])
        elif isinstance(e, ast.Dict):
            for k, v in zip(e.keys, e.values):
                self.settle(k, want[1])
                self.settle(v, want[2])
        elif isinstance(e, ast.IfExp):
            self.settle(e.body, want)
            self.settle(e.orelse, want)
        elif isinstance(e, ast.BoolOp):
            for x in e.values:
                self.settle(x, want)
        elif isinstance(e, ast.BinOp):
            self.settle(e.left, want)
            self.settle(e.right, want)
        elif isinstance(e, (ast.ListComp, ast.SetComp)):
            self.settle(e.elt, want[1])
        elif isinstance(e, ast.DictComp):
            self.settle(e.value, want[2])

    def exprs(self, es, wants=None, keep=False):
        """Values of several expressions in order.  What a later one might make invalid (or what the caller keeps) is held."""
        out = []
        for k, e in enumerate(es):
            v = self.to(e, wants[k] if wants else None)
            if keep or not isinstance(e, ast.Name) and self.effects(*es[k + 1:]):
                self.pin(v)
            out.append(v)
        return out

    def literal(self, v):
        if type(v) is str:
            return Const(ord(v), CHAR) if len(v) == 1 else self.konst(("const", v), STR)
        if type(v) is bytes:
            return self.konst(("const", v), BYTES)
        return Const(v, {bool: BOOL, int: INT, float: FLOAT, type(None): NONE}[type(v)])

    def e_Constant(self, e):
        if self.ty_or_none(e) == ANY:
            return self.konst(("const", e.value), ANY)
        return self.literal(e.value)

    def chkset(self, x):
        if self.sig and x in self.sig.locals and self.parts(x):
            self.emit("chkset", [], mode=self.parts(x)[0], err=self.err())

    def narrowed(self, v, e):
        """The checker may know more about a variable here than its declared type."""
        t = self.ty_or_none(e)
        if t is None or t == v.ty:
            return v
        if is_opt(v.ty) and not is_opt(t):
            v = self.cast(v, v.ty[1]) if is_ref(v.ty[1]) else self.unbox(v, v.ty[1])
        return v if v.ty == t else self.cast(v, t) if is_ref(v.ty) and is_ref(t) else v

    def e_Name(self, e):
        x = self.names.get(e.id, e.id)
        if x[-1] == "'" and x in getattr(self.sig.node, "fp_helpers", ()):           # see inner.py
            return self.konst(("helper", self.sig.node.fp_helpers[x]), ANY)
        if x in self.vty:
            self.chkset(x)
            if x in self.half and (self.f.name, id(e)) in self.m.looked:
                self.loose = True
                self.must(self.negate(self.load(self.half[x])))
            v = self.narrowed(self.get(x), e)
            if x in self.kept and isinstance(v, Tup):
                v.kept = self.load(self.kept[x])
            return self.pin(v) if e.id in self.renewed else v         # x + (x := y)
        if e.id in self.m.held:
            return self.looked_up(self.m.held[e.id], lambda: self.held(e.id), lambda: self.variable(e.id))
        if e.id == MODULE:
            return self.konst(("module", ""), ("obj", MODULE))
        c = self.m.calls.get(id(e))
        if c and c[0] == "object" and c[1] == "late":
            return self.make("obj_global", self.konst(("module", "")), self.konst(("const", e.id), STR), ty=ANY)
        if c and c[0] == "object" and c[1] in ("global", "builtin"):
            return self.looked_up(ANY, lambda: self.konst((c[1], e.id), ANY), lambda: self.make("obj_global", self.konst(("module", "")), self.konst(("const", e.id), STR), ty=ANY))
        if c and c[0] == "object":
            return self.konst((c[1], e.id), ANY)
        if e.id in self.m.funcs:                     # a function as a value
            return self.konst(("global", e.id), self.ty(e))
        if e.id in self.m.consts:
            v = self.literal(self.m.consts[e.id])
            return self.looked_up(v.ty, lambda: v, lambda: self.variable(e.id)) if v.ty in (INT, FLOAT, BOOL, STR, BYTES) else v
        return self.literal(getattr(math, self.m.mathfn[e.id]))

    def held(self, x):
        """The object that a module variable holds.  It stays alive as long as this code."""
        t = self.m.held[x]
        v = self.konst(("global", x), t if is_ref(t) else OBJ)
        return v if is_ref(t) else self.unbox(v, t)

    def is_module(self, e):
        return isinstance(e, ast.Name) and e.id in self.m.math and e.id not in self.sig.locals

    def e_Attribute(self, e):
        if self.is_module(e.value):
            return Const(getattr(math, e.attr), FLOAT)
        if not self.is_dynamic(e) and isinstance(e.value, ast.Name) and e.value.id in self.m.classes and e.value.id != MODULE and e.value.id not in self.sig.locals and e.value.id not in self.names:
            return self.class_const(self.m.classes[e.value.id].const(e.attr), e.attr, lambda: self.variable(e.value.id))
        if self.is_dynamic(e) or head(self.plain(self.ty_or_none(e.value))) == "any":
            v = self.attribute(e)
            return v if self.ty_or_none(e) in (None, ANY) else self.from_any(v, self.ty(e))
        o = self.receiver(e)
        if is_named(o.ty):
            return self.part(o, o.ty.fields.index(e.attr))
        c = self.m.classes[o.ty[1]]
        return self.get_field(o, e) if e.attr in c.fields else self.class_const(c.const(e.attr), e.attr, lambda: self.box(o))

    def class_const(self, x, name, of):
        v = self.literal(x)
        return self.looked_up(v.ty, lambda: v, lambda: self.make("obj_attr", self.cast(of(), OBJ), self.konst(("const", name), STR), ty=OBJ)) if v.ty in (INT, FLOAT, BOOL, STR, BYTES) else v

    # ---- fields
    def attribute(self, e):
        """e, whatever it is"""
        c = isinstance(e.value, ast.Name) and e.value.id in self.m.classes and self.m.made_later(e.value.id, e.attr) and self.ty_or_none(e) not in (None, ANY)
        return self.make("class_attr" if c else "obj_attr", self.cast(self.box(self.receiver(e)), OBJ), self.konst(("const", e.attr), STR), ty=ANY)

    def receiver(self, e):
        """The object before the dot"""
        return self.present(self.expr(e.value), "AttributeError", f"'NoneType' object has no attribute '{e.attr}'")

    def get_field(self, o, e):
        from .driver import wide_type
        k, t = self.m.classes[o.ty[1]].fields[e.attr]
        if o.ty[1] == MODULE:
            v = self.rt("pd_get", self.cast(o, OBJ), self.konst(("const", e.attr), STR))
            self.raiseif(self.emit("isnull", [v], BOOL), "NameError", f"name '{e.attr}' is not defined")
            return self.unbox(v, t)
        varied = self.m.varied(self.m.classes[o.ty[1]], e.attr) if t != ANY else ()
        if self.m.exact:
            self.not_varied(o, e.attr, varied)
            varied = ()
        v = self.emit("fget", [o], stored(t), k)
        if stored(t) in SCALAR:
            return v
        self.raiseif(self.emit("isnull", [v], BOOL), "AttributeError", f"'{o.ty[1]}' object has no attribute '{e.attr}'")
        return (self.checked_tuple(Boxed(v, t)) if varied else Boxed(v, t)) if is_tuple(t) else self.checked(self.cast(v, OBJ), t) if varied or e.attr in self.m.loose or self.m.exact and wide_type(t) else v

    def set_field(self, o, e, v):
        k, t = self.m.classes[o.ty[1]].fields[e.attr]
        if o.ty[1] == MODULE:
            self.rt("pd_set", self.cast(o, OBJ), self.konst(("const", e.attr), STR), self.box(self.conv(v, t)))
            return
        self.not_varied(o, e.attr, self.m.varied(self.m.classes[o.ty[1]], e.attr))
        self.init_field(o, k, t, v)

    def not_varied(self, o, name, classes):
        """o must not be of one of these classes, where the field has another type"""
        for x in classes:
            if any(b in classes for b in list(x.mro())[1:]):
                continue
            is_ = self.emit("typeis", [o, *self.expected(("obj", x.name))], BOOL, self.shape(("obj", x.name)))
            if self.m.exact:
                self.must(self.negate(is_))
            else:
                self.raiseif(is_, "TypeError", f"{x.name}.{name}: expected {show(x.fields[name][1])}")

    def init_field(self, o, k, t, v, fresh=False):
        v = self.hold(v, t)
        old = self.emit("fget", [o], v.ty, k) if is_ref(v.ty) and not fresh else None
        self.emit("fset", [o, v], mode=k)
        if old:
            self.emit("release", [old])

    def hold(self, v, t):
        """v (a t) as a container stores it, with a reference to give away"""
        return self.take(self.cast(self.box(v), OBJ) if is_tuple(t) else self.conv(v, stored(t)))

    # ---- operators
    def e_UnaryOp(self, e):
        if isinstance(e.op, ast.Not):
            if isinstance(e.operand, ast.BoolOp):
                return self.negate(self.truth_of(e.operand))
            return self.negate(self.truth(self.expr(e.operand)))
        if least(e):
            return I(-2**63)
        v = self.present(self.expr(e.operand))
        c = self.m.calls.get(id(e))
        if head(v.ty) == "any" or c == ("dynamic",):
            return self.make("obj_un", I((ast.USub, ast.UAdd, ast.Invert).index(type(e.op))), self.cast(self.pin(self.box(v)), OBJ), ty=ANY)
        if c:
            return self.invoke(c[1], [v], v.ty[1], c[1].node.name)
        if v.ty == BOOL:
            v = self.conv(v, INT)
        if isinstance(e.op, ast.UAdd):
            return v
        if isinstance(e.op, ast.Invert):
            return self.emit("ixor", [v, I(-1)], INT)
        if isinstance(v, Const) and (v.ty != INT or v.v != -2**63):
            return Const(-v.v, v.ty)
        return self.emit("fneg", [v], FLOAT) if v.ty == FLOAT else self.emit("isub", [ZERO, v], INT, "trap", self.err())

    def e_BinOp(self, e):
        if getattr(e, "fp_fits", False) and self.ty(e.left) == self.ty(e.right) == INT:            # places in a deque, see queues.py
            return self.emit(IBIN[type(e.op)], [self.expr(e.left), self.expr(e.right)], INT, "nowrap")
        if self.ty(e) == INT:
            c, o = self.const(e.right), type(e.op)
            if o is ast.BitAnd and c is None and self.const(e.left) is not None and self.const(e.left) >= 0:
                return self.emit("iand", [self.wrapped(e.right), I(self.const(e.left))], INT)
            if c is not None and self.ty(e.left) in (INT, BOOL) and (o is ast.BitAnd and c >= 0 or o is ast.Mod and c > 0 and c & c - 1 == 0):
                return self.emit("iand", [self.wrapped(e.left), I(c if o is ast.BitAnd else c - 1)], INT)
        l, r = e.left, e.right
        if type(e.op) in (ast.Add, ast.Sub) and self.is_dynamic(e) and self.product(l) and (self.settled(r) or self.product(r) and self.settled(r.left) and self.settled(r.right)):
            a = self.present(self.expr(l.left))          # a*b + c*d in one go: see rt_big.c
            if not isinstance(l.left, ast.Name) and self.effects(l.right):
                self.pin(a)
            return self.binop(e.op, None, r, e, (a, self.present(self.expr(l.right))))
        if type(e.op) is ast.Add and (p := self.summands(e)):
            return self.make("slice_two", *self.each_part(p), ty=self.plain(self.ty(e)))
        a = self.present(self.expr(l))
        if not isinstance(l, ast.Name) and self.effects(r):
            self.pin(a)
        return self.binop(e.op, a, r, e)

    def summands(self, e):
        """x + y or x[a:b] + y[c:d], lists of numbers of the same type -> ((x, slice or None), (y, slice or None)); nothing that is evaluated may change one of them"""
        t = self.plain(self.ty_or_none(e))
        if not (isinstance(e, ast.BinOp) and isinstance(e.op, ast.Add) and is_list(t) and t[1] in SCALAR) or id(e) in self.m.calls or self.is_dynamic(e) or self.effects(e.left, e.right):
            return None
        out = []
        for x in (e.left, e.right):
            s = None
            if isinstance(x, ast.Subscript) and isinstance(x.slice, ast.Slice) and x.slice.step is None and not self.is_dynamic(x):
                x, s = x.value, x.slice
            if self.plain(self.ty_or_none(x)) != t or isinstance(x, (ast.List, ast.ListComp)):
                return None
            out.append((x, s))
        return out

    def each_part(self, parts):
        out = []
        for x, s in parts:
            l = self.present(self.expr(x), msg="'NoneType' object is not subscriptable") if s else self.present(self.expr(x))
            a, b, _, given = self.bounds(s) if s else (ZERO,) * 4
            out += [l, a, b, given]
        return out

    def set_parts(self, t, e):
        """z[i:j] = x[a:b] + y[c:d] or z[i:j] = x[a:b:c]: needs no new list"""
        if not (isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Slice) and t.slice.step is None) or self.is_dynamic(t) or self.effects(t.value, t.slice):
            return False
        ty = self.plain(self.ty_or_none(t.value))
        if isinstance(e, ast.Subscript) and isinstance(e.slice, ast.Slice) and is_list(ty) and ty[1] in SCALAR and not self.is_dynamic(e) and self.plain(self.ty_or_none(e.value)) == ty and not self.effects(e):
            x = self.present(self.expr(e.value), msg="'NoneType' object is not subscriptable")
            part = self.bounds(e.slice)
            if part[3].v & 4:                        # (a step of 0 is found before the target is looked at)
                self.raiseif(self.emit("icmp", [part[2], ZERO], BOOL, "eq"), "ValueError", "slice step cannot be zero")
            l = self.present(self.expr(t.value))
            a, b, _, given = self.bounds(t.slice)
            self.rt("set_part", l, a, b, given, x, *part)
            return True
        if not (p := self.summands(e)) or ty != self.plain(self.ty(e)):
            return False
        vals = self.each_part(p)
        l = self.present(self.expr(t.value))
        a, b, _, given = self.bounds(t.slice)
        self.rt("set_two", l, a, b, given, *vals)
        return True

    def wrapped(self, e):
        """e modulo 2^64: enough when only its low bits are used, so + - * cannot overflow."""
        if self.ty(e) in (INT, BOOL) and id(e) not in self.m.calls:
            if isinstance(e, ast.BinOp) and isinstance(e.op, WRAP) and self.ty(e.left) in (INT, BOOL) and self.ty(e.right) in (INT, BOOL):
                a = self.wrapped(e.left)
                return self.emit(IBIN[type(e.op)], [a, self.wrapped(e.right)], INT, "wrap")
            if isinstance(e, ast.BinOp) and isinstance(e.op, ast.LShift) and self.const(e.right) is not None and 0 <= self.const(e.right) < 64 and self.ty(e.left) in (INT, BOOL):
                return self.emit("ishl", [self.wrapped(e.left), I(self.const(e.right))], INT, "wrap")
            if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub) and not isinstance(e.operand, ast.Constant) and self.ty(e.operand) in (INT, BOOL):
                return self.emit("isub", [ZERO, self.wrapped(e.operand)], INT, "wrap")
        return self.conv(self.expr(e), INT)

    def settled(self, e):
        """Has the name or constant e its value for sure by now, so that it may be read early?"""
        return isinstance(e, ast.Constant) or isinstance(e, ast.Name) and (e.id in self.params or e.id in self.certain())

    def certain(self):
        """Names that statements of the function itself, above the present one, have given a value; none is ever deleted"""
        if self.sure_at != self.line:
            body, self.sure_at = self.sig.node.body, self.line
            gone = {n.id for n in ast.walk(self.sig.node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Del)} | {h.name for h in ast.walk(self.sig.node) if isinstance(h, ast.ExceptHandler)}
            self.sure_names = {n.id for s in body if isinstance(s, ast.Assign) and s.end_lineno < self.line for t in s.targets for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} - gone
        return self.sure_names

    def product(self, e):
        """Is it a product of objects?"""
        return isinstance(e, ast.BinOp) and isinstance(e.op, ast.Mult) and self.is_dynamic(e)

    def binop(self, op, a, right, e, product=None):
        """a op right; right is an expression, evaluated after a.  product: a is still the product of these two."""
        o = type(op)
        c = self.m.calls.get(id(e))
        if c and c[0] == "op":
            b = self.expr(right)
            self.other = ("i" * isinstance(e, ast.AugAssign) * (c[1].node.name[2] == "i" and c[1].node.name != "__invert__") + o.__name__, a, b)
            return self.invoke(c[1], [a, b], a.ty[1], c[1].node.name)
        if self.is_dynamic(e):
            if o in (ast.Add, ast.Sub) and self.product(right) and self.settled(right.left) and self.settled(right.right):
                c, d = (self.cast(self.box(self.expr(x)), OBJ) for x in (right.left, right.right))
                p, q = product or (a, Const(None, OBJ))
                return self.make("obj_lin", I(o is ast.Sub), self.cast(self.box(p), OBJ), self.cast(self.box(q), OBJ), c, d, ty=ANY)
            if product:
                return self.make("obj_lin", I(o is ast.Sub), *(self.cast(self.box(x), OBJ) for x in (*product, self.expr(right))), Const(None, OBJ), ty=ANY)
            a = self.cast(self.box(a), OBJ)
            r, t = self.make("obj_op", I(DYNAMIC[o]), a, self.cast(self.box(self.expr(right)), OBJ), ty=ANY), self.ty_or_none(e)
            return self.cast(r, t) if head(t) == "array" else r
        if a.ty not in (INT, FLOAT, BOOL) or self.plain(self.ty(right)) not in (INT, FLOAT, BOOL):
            return self.on_objects(o, a, right, self.ty_or_none(e))
        if o is ast.Pow and a.ty != FLOAT and isinstance(right, ast.Constant) and type(right.value) is int:
            a, n = self.conv(a, INT), right.value
            return self.emit("imul", [a, a], INT, "trap", self.err()) if n == 2 else self.rt("pow_i", a, I(n))
        b = self.present(self.expr(right))
        if a.ty == b.ty == BOOL and o in (ast.BitAnd, ast.BitOr, ast.BitXor):
            return self.emit({ast.BitAnd: "band", ast.BitOr: "bor", ast.BitXor: "bxor"}[o], [a, b], BOOL)
        if FLOAT in (a.ty, b.ty):
            return self.fbin(o, self.flt(a), self.flt(b))
        if o is ast.Pow:
            a, b = self.conv(a, INT), self.conv(b, INT)
            if self.m.exact:
                self.must(self.emit("icmp", [b, ZERO], BOOL, "ge"))        # 2 ** -1 is a float
            return self.rt("pow_i", a, b)
        return self.ibin(o, self.conv(a, INT), self.conv(b, INT))

    def on_objects(self, o, a, right, ty):
        """Operators on lists, strings, tuples and sets"""
        t = a.ty
        if ty is not None and is_list(ty):
            if is_list(self.ty(right)):
                self.settle(right, ty)
            if is_list(t) and t != ty:               # an empty list
                a = self.new_list(ty, ZERO)
                t = ty
        b = self.present(self.expr(right))
        if o is ast.Mult:
            s, n = (b, a) if a.ty in (INT, BOOL) else (a, b)
            n = self.conv(n, INT)
            if is_list(s.ty):
                return self.make("list_repeat", s, n, ty=s.ty)
            s = self.text(s)
            return self.make("binop", I(2), s, self.box(n), ty=s.ty)
        if o is ast.Add:
            if is_tuple(t):
                return Tup(self.split(a).items + self.split(b).items)
            if t in (STR, CHAR):
                return self.own(self.rt("str_cat", self.take(self.text(a)), self.text(b)))
            if is_list(t):
                r = self.make("slice", a, ZERO, ZERO, I(1), ZERO, ty=t)
                self.rt("extend", r, b)
                return r
        if o is ast.Mod:
            return self.make("binop", I(3), self.text(a), self.box(b), ty=STR)
        return self.make("fs_op" if t == b.ty == FS else "binop", I(OBIN[o]), a, b, ty=t)

    def ibin(self, o, a, b):
        if o in IBIN:
            trap = o in FBIN
            return self.emit(IBIN[o], [a, b], INT, "trap" if trap else None, self.err() if trap else None)
        k = b.v if isinstance(b, Const) else None
        if o in (ast.LShift, ast.RShift):
            if k is None or k < 0:
                self.raiseif(self.emit("icmp", [b, ZERO], BOOL, "lt"), "ValueError", "negative shift count")
            if o is ast.LShift:
                fits = self.emit("icmp", [b, I(64)], BOOL, "ult") if k is None or k < 0 else Const(k < 64, BOOL)
                return self.merge(fits, INT, lambda: self.emit("ishl", [a, b], INT, "trap", self.err()), lambda: self.rt("shl", a, b), True)
            b = I(min(k, 63)) if k is not None and k >= 0 else self.emit("select", [self.emit("icmp", [b, I(63)], BOOL, "gt"), I(63), b], INT)
            return self.emit("ishr", [a, b], INT)
        if o is ast.Div:
            self.zero(b)

            def fast():
                return self.emit("fdiv", [self.flt(a), self.flt(b)], FLOAT)
            x, y = self.small(a), self.small(b)
            both = (y if x.v else x) if isinstance(x, Const) else x if isinstance(y, Const) and y.v else self.emit("band", [x, y], BOOL)
            return self.merge(both, FLOAT, fast, lambda: self.rt("truediv", a, b), True)
        if k is not None and k > 0 and k & k - 1 == 0:
            return self.emit("ishr", [a, I(k.bit_length() - 1)], INT) if o is ast.FloorDiv else self.emit("iand", [a, I(k - 1)], INT)
        known = k is not None and k > 0
        return self.emit("idiv" if o is ast.FloorDiv else "imod", [a, b], INT, "nowrap" if known else "trap", None if known else self.err())

    def zero(self, b):
        """ZeroDivisionError unless b != 0."""
        if isinstance(b, Const) and b.v:
            return
        z = self.emit("icmp" if b.ty == INT else "fcmp", [b, Const(0 if b.ty == INT else 0.0, b.ty)], BOOL, "eq")
        self.raiseif(z, "ZeroDivisionError", "division by zero")

    def fbin(self, o, a, b):
        if o in FBIN:
            return self.emit(FBIN[o], [a, b], FLOAT)
        if o is ast.Pow:
            if isinstance(b, Const) and b.v == 2.0:
                r = self.emit("fmul", [a, a], FLOAT)        # pow() raises when a finite base gives inf
                inf = Const(float("inf"), FLOAT)
                over = self.emit("band", [self.emit("fcmp", [r, inf], BOOL, "eq"), self.emit("fcmp", [self.emit("fabs", [a], FLOAT), inf], BOOL, "ne")], BOOL)
                self.raiseif(over, "OverflowError", "(34, 'Numerical result out of range')")
                return r
            if self.m.exact and not (isinstance(b, Const) and b.v == int(b.v) if isinstance(b, Const) and abs(b.v) < 2**53 else False) and not (isinstance(a, Const) and a.v >= 0):
                self.must(self.emit("bnot", [self.emit("fcmp", [a, Const(0.0, FLOAT)], BOOL, "lt")], BOOL))         # it may be a complex number
            return self.rt("pow_f", a, b)
        self.zero(b)
        if o is ast.Div:
            return self.emit("fdiv", [a, b], FLOAT)
        return self.rt("fdiv_floor" if o is ast.FloorDiv else "fmod", a, b)

    # ---- values made in several branches
    def result(self, ty):
        """A variable for a value made in several branches."""
        return self.local(ty, "v", True)

    def finish_result(self, x):
        v = self.get(x)

        def add(x, v):
            if isinstance(v, Tup):
                for k, w in enumerate(v.items):
                    add(f"{x}.{k}", w)
            elif is_ref(v.ty):
                self.tmps.append((x, v))
        add(x, v)
        return v

    def put(self, x, v):
        self.assign_new(x, v)

    def e_BoolOp(self, e):
        ty = self.ty(e)
        for v in e.values:
            self.settle(v, ty)
        r, end = self.result(ty), self.block("endbool")

        def found(x):
            self.put(r, self.cast(x, x.ty[1]) if is_opt(x.ty) and not is_opt(ty) and is_ref(x.ty[1]) else x)
            return end
        self.shorts(e, found)
        with self.scope():
            self.put(r, self.expr(e.values[-1]))
        self.goto(end)
        return self.finish_result(r)

    def truth_of(self, e):
        """The truth of the value of an and/or.  Python asks once more for that of the value which ended it, where other code can see it."""
        r, yes, no, end = self.local(BOOL, "v"), self.block("yes"), self.block("no"), self.block("endcmp")

        def found(x):
            t = self.truth(x)
            if self.cur.ins and self.cur.ins[-1].dst is t and self.cur.ins[-1].op == "rt" and self.cur.ins[-1].mode == "truth":
                self.store(r, t)
                return end
            return no if isinstance(e.op, ast.And) else yes

        def last(v):
            if isinstance(v, ast.BoolOp):
                self.store(r, self.truth_of(v))
                self.br(end)
            elif isinstance(v, (ast.UnaryOp, ast.IfExp)) and any(isinstance(n, ast.BoolOp) for n in ast.walk(v)):
                with self.scope():                   # (computed as a value: an and/or inside is asked once more as well)
                    self.store(r, self.truth(self.expr(v)))
                self.br(end)
            else:
                self.branch(v, yes, no)
        self.shorts(e, found)
        last(e.values[-1])
        for b, k in (yes, True), (no, False):
            self.cur = b
            self.store(r, Const(k, BOOL))
            self.br(end)
        self.cur = end
        return self.load(r)

    def shorts(self, e, found):
        """All but the last value of an and/or, each asked once for its truth, as in Python.  found(x): it ends with the value x -> where to go"""
        c = self.local(BOOL, "c")

        def joined(v):
            """a if t else (b or c): CPython goes on from inside of the and/or after `else`, without asking its value again (but not after `if`, where a jump follows)"""
            return isinstance(v, ast.IfExp) and (isinstance(v.orelse, ast.BoolOp) or joined(v.orelse))

        def ask(v, stop, on, ty=None):
            """If the truth of v (as a ty) is `stop`, v is the result; else goes `on`"""
            if isinstance(v, ast.BoolOp):
                both = isinstance(v.op, ast.And)
                for w in v.values[:-1]:
                    nxt = self.block("and" if both else "or")
                    if both is stop:                 # it ends v, but not e: only its truth matters
                        only(w, *((nxt, on) if both else (on, nxt)))
                    else:
                        ask(w, stop, nxt, ty)
                    self.cur = nxt
                return ask(v.values[-1], stop, on, ty)
            if joined(v):
                a, b = self.block("then"), self.block("else")
                self.branch(v.test, a, b)
                self.cur = a
                ty = ty or self.ty(v)
                ask_value(v.body, stop, on, ty)
                self.cur = b
                return ask(v.orelse, stop, on, ty)
            ask_value(v, stop, on, ty)

        def ask_value(v, stop, on, ty):
            keep, go = self.block("keep"), self.block("go")
            with self.scope():
                x = self.to(v, ty) if ty else self.expr(v)
                t = self.truth(x)
                self.store(c, t)
                self.cbr(t, *((keep, go) if stop else (go, keep)))
                self.cur = keep
                end = found(x)
                self.br(go)
                self.cur = go
            self.cbr(self.load(c), *((end, on) if stop else (on, end)))

        def only(v, yes, no):
            if isinstance(v, ast.BoolOp):
                both = isinstance(v.op, ast.And)
                for w in v.values[:-1]:
                    nxt = self.block("and" if both else "or")
                    only(w, *((nxt, no) if both else (yes, nxt)))
                    self.cur = nxt
                return only(v.values[-1], yes, no)
            if joined(v):
                a, b = self.block("then"), self.block("else")
                self.branch(v.test, a, b)
                self.cur = a
                only_value(v.body, yes, no)
                self.cur = b
                return only(v.orelse, yes, no)
            only_value(v, yes, no)

        def only_value(v, yes, no):
            with self.scope():
                t = self.truth(self.expr(v))
            self.cbr(t, yes, no)
        both = isinstance(e.op, ast.And)
        for v in e.values[:-1]:
            nxt = self.block("and" if both else "or")
            ask(v, not both, nxt)
            self.cur = nxt

    def e_IfExp(self, e):
        ty = self.ty(e)
        r, a, b, end = self.result(ty), self.block("then"), self.block("else"), self.block("endif")
        self.branch(e.test, a, b)
        for blk, x in ((a, e.body), (b, e.orelse)):
            self.cur = blk
            with self.scope():
                self.put(r, self.to(x, ty))
            self.br(end)
        self.cur = end
        return self.finish_result(r)

    def chain(self, e, no, out=None):
        """a < b < c, where some part is a method or Python's: up to its last part, whose truth is returned.  no: where it goes as soon as one is false.
        out: a variable for the value, which is that of the part that ended it; then nobody asks for the truth of the last one"""
        def let_go(i, n):
            """As in Python: what was compared is gone before the answer is looked at"""
            gone, self.tmps[i:n] = self.tmps[i:n], []
            for x, _ in reversed(gone):
                self.drop(x)
        a = self.pin(self.expr(e.left))
        for k, (op, r, how) in enumerate(zip(e.ops, e.comparators, self.m.calls[id(e)][1:])):
            last, left = k == len(e.ops) - 1, len(self.tmps)
            b = self.operand(op, r)
            if not last:
                self.pin(b)
            both = len(self.tmps)
            if how == "dynamic":
                x, y = (self.cast(self.box(v), OBJ) for v in (a, b))
                c = self.make("obj_cmp", x, y, I(RICH[PRED[type(op)]]), ty=ANY)
            else:
                c = self.special(op, a, b, how) if how else self.compare(op, a, b)
            let_go(0, both if last else left)
            if out is not None:
                self.put(out, c)
                if last:
                    return None
            t = self.truth(c)
            if last:
                return t
            let_go(both - left, len(self.tmps))
            self.leave(t, self.block("chain"), no)
            a = b

    def special(self, op, a, b, s):
        """A comparison that is the method s of a compiled class"""
        if isinstance(op, (ast.In, ast.NotIn)):
            b = self.present(b)
            r = self.truth(self.invoke(s, [b, a], b.ty[1], "__contains__"))
        else:
            a = self.present(a)
            self.other = "NotEq" if s.node.name == "__ne__" else "Eq" if isinstance(op, ast.NotEq) else type(op).__name__, a, b, op
            r = self.invoke(s, [a, b], self.plain(a.ty)[1], s.node.name)
        return self.negate(r) if isinstance(op, ast.NotIn) or isinstance(op, ast.NotEq) and s.node.name == "__eq__" else r

    def e_Compare(self, e):
        if self.is_dynamic(e):
            return self.make("obj_cmp", *self.both(e), I(RICH[PRED[type(e.ops[0])]]), ty=ANY)
        if len(e.ops) == 1:
            op, right = e.ops[0], e.comparators[0]
            c = self.m.calls.get(id(e))
            for x, y in ((e.left, right), (right, e.left)):
                if self.ty_or_none(y) is not None:
                    self.settle(x, self.ty(y))
            a = self.expr(e.left)
            if not isinstance(e.left, ast.Name) and self.effects(right):
                self.pin(a)
            b = self.operand(op, right)
            e.fp_via = c[1].node.name if c else None
            return self.special(op, a, b, c[1]) if c else self.compare(op, a, b)
        if self.ty(e) == ANY:
            r, end = self.result(ANY), self.block("endchain")
            with self.scope():
                self.chain(e, end, r)
            self.goto(end)
            return self.finish_result(r)
        return self.as_bool(e)

    def as_bool(self, e):
        """The value of a condition, made with control flow."""
        r, a, b, end = self.local(BOOL, "v"), self.block("yes"), self.block("no"), self.block("endcmp")
        self.branch(e, a, b)
        for blk, v in ((a, True), (b, False)):
            self.cur = blk
            self.store(r, Const(v, BOOL))
            self.br(end)
        self.cur = end
        return self.load(r)

    def c_helper(self, e, x):
        """See inner.py"""
        args = [self.cast(self.box(v), OBJ) for v in self.exprs(e.args)]
        if x == "new'":
            return self.make("cell_new", *(args or [Const(None, OBJ)]), ty=ANY)
        if x == "get'":
            return self.make("cell_get", args[0], self.konst(("const", e.args[1].value), STR), ty=ANY)
        return self.cast(self.vrt("call", self.konst(("helper", self.sig.node.fp_helpers[x])), args), ANY)

    def e_NamedExpr(self, e):
        v = self.pin(self.to(e.value, self.ty(e.target)))
        with self.scope():
            self.store_to(e.target, self.borrow(v))
        return self.conv(v, self.ty(e))

    def e_JoinedStr(self, e):
        parts = []
        for v in e.values:
            if isinstance(v, ast.Constant):
                parts.append(self.konst(("const", v.value), STR))
                continue
            x = self.expr(v.value)
            if v.conversion in (114, 97):
                x = self.make("repr", self.box(x), ty=STR)
            elif v.conversion == 115:
                x = self.show(x)
            if v.format_spec:
                if is_ref(x.ty):
                    self.pin(x)
                x = self.make("format", self.box(x), self.text(self.expr(v.format_spec)), ty=STR)
            elif x.ty != INT:                        # ints are written as they are
                x = self.show(x)
            parts.append(self.pin(x))
        if not parts:
            return self.konst(("const", ""), STR)
        return parts[0] if len(parts) == 1 and parts[0].ty == STR else self.vrt("concat", None, parts, STR)

    def show(self, v):
        """str(v)"""
        t = v.ty
        if t in (STR, CHAR):
            return self.text(v)
        return self.make("str_" + t, v) if t in (INT, FLOAT) else self.make("str_obj", self.box(v), ty=STR)

    # ---- lists, strings, buffers
    def place(self, l, t, raw=None, name="list"):
        """The checked index of the subscript t of l"""
        if is_buf(l.ty):
            idx = [self.conv(self.expr(x), INT) for x in (t.slice.elts if isinstance(t.slice, ast.Tuple) else [t.slice])]
            return [self.emit("index", [i, self.emit("blen", [l], INT, k)], INT, "buf", self.err()) for k, i in enumerate(idx)]
        x = t.slice                                  # (-x is wrong only for -2**63, and then it is no index either way)
        i = self.emit("isub", [ZERO, self.conv(self.expr(x.operand), INT)], INT, "wrap") if isinstance(x, ast.UnaryOp) and isinstance(x.op, ast.USub) and isinstance(x.operand, ast.Name) and self.ty(x.operand) == INT else self.conv(self.expr(x), INT)
        if raw is not None:
            raw.append(i)
        what = {STR: "string", BYTES: "bytes"}.get(l.ty, ("array" if isinstance(t.ctx, ast.Load) else "array assignment") if head(l.ty) == "array" else name)
        return self.emit("index", [i, self.emit("llen", [l], INT)], INT, what, self.err())

    def item_of(self, e, t):
        """x[i], where x is said to be a tuple[t, ...]"""
        o = self.cast(self.present(self.expr(e.value), msg="'NoneType' object is not subscriptable"), OBJ)
        i = self.conv(self.expr(e.slice), INT)
        c = self.emit("typeis", [o, self.konst(("type", "tuple"))], BOOL, ("tuples", "tuple"))
        if self.m.exact:
            self.must(c)
        else:
            self.raiseif(self.negate(c), "TypeError", f"a tuple[{show(t)}, ...] is needed here")
        i = self.emit("index", [i, self.emit("llen", [o], INT)], INT, "tuple", self.err())
        return self.from_any(self.cast(self.emit("tget", [o, i], OBJ), ANY), t)

    def e_Subscript(self, e):
        c = self.m.calls.get(id(e), ("",))
        if c[0] == "each":
            return self.item_of(e, c[1])
        a = self.accessor(e)
        if a:
            return self.in_place_of(*a)
        if isinstance(e.value, ast.Attribute) and e.value.attr == "shape" and self.ty_or_none(e.value) is None:       # x.shape[k]
            return self.emit("blen", [self.expr(e.value.value)], INT, e.slice.value)
        l = self.present(self.expr(e.value), msg="'NoneType' object is not subscriptable")
        t = l.ty
        if head(t) == "any" or self.is_dynamic(e):
            if self.effects(e.slice):
                self.pin(l)
            r = self.make("obj_item", self.cast(self.pin(self.box(l)), OBJ), self.index_of(e), ty=ANY)
            return self.cast(r, t) if head(t) == "array" else r
        if isinstance(e.slice, ast.Slice):
            if is_buf(t):
                return self.view(e, l)
            if is_tuple(t):
                s = slice(*(None if x is None else self.const(x) for x in (e.slice.lower, e.slice.upper, e.slice.step)))
                return Tup(self.split(l).items[s])
            l = self.text(l)
            if self.effects(e.slice):
                self.pin(l)
            return self.make("slice", l, *self.bounds(e.slice), ty=l.ty)
        with self.over(l, e.slice):
            return self.indexed(e, l, t)

    def part(self, l, k):
        """Item k of a tuple"""
        if not isinstance(l, Boxed):
            return l.items[k]
        o = self.tested([l.v, self.tuple_type(l.ty)], OBJ, self.tuple_shape(l.ty))       # only this item is looked at
        self.root[o.n] = l.v
        return self.item_as(self.emit("tget", [o, I(k)], OBJ), l.ty[k + 1])

    def indexed(self, e, l, t):
        if is_tuple(t):
            k = self.const(e.slice)
            if k is not None:
                return self.part(l, k % (len(t) - 1))
            i = self.emit("index", [self.conv(self.expr(e.slice), INT), I(len(t) - 1)], INT, "tuple", self.err())
            if not isinstance(l, Boxed) and t[1] in SCALAR:
                v = l.items[0]
                for k, x in enumerate(l.items[1:], 1):
                    v = self.emit("select", [self.emit("icmp", [i, I(k)], BOOL, "eq"), x, v], t[1])
                return v
            return self.unbox(self.emit("tget", [self.box(Boxed(self.box(self.checked_tuple(l)), t)), i], OBJ), t[1])
        if head(t) == "obj":
            return self.invoke(self.m.calls[id(e)][1], [l, self.expr(e.slice)], t[1], "__getitem__")
        if head(t) == "dict":
            k = self.key(l, self.expr(e.slice))
            found, value = self.dict_find(l, k)
            self.unless(self.negate(found), "key_error_i" if k.ty == INT else "key_error", k)
            return value()
        l = self.text(l)
        return self.item(l, self.place(l, e))

    def checked_tuple(self, v):
        if isinstance(v, Boxed):
            o = self.tested([v.v, self.tuple_type(v.ty)], OBJ, self.tuple_shape(v.ty))
            self.root[o.n] = v.v
            return Boxed(o, v.ty)
        return v

    def bounds(self, s):
        """start, stop, step of a slice, and which of them are given"""
        out, given = [], 0
        for k, x in enumerate((s.lower, s.upper, s.step)):
            if x is None or isinstance(x, ast.Constant) and x.value is None:
                out.append(I(k == 2))
            else:
                v = self.expr(x)
                if self.m.exact and v.ty == ANY and s.step is None:
                    out.append(self.rt("slice_at", self.cast(v, OBJ), I(k and 2**63 - 1)))
                else:
                    out.append(self.conv(v, INT))
                given |= 1 << k
        return *out, I(given)

    def item(self, l, i, t=None):
        """Item number i, which exists"""
        t = t or l.ty
        if t in (STR, CHAR, BYTES):                  # (a CHAR: `for c in "a"`)
            return self.emit("cget", [l, i], INT if t == BYTES else CHAR)
        if is_buf(t):
            v = self.emit("bget", [l, *i], ELEM[t[1]][0])
            if t[1] == "u64":
                self.raiseif(self.emit("icmp", [v, ZERO], BOOL, "lt"), "OverflowError", "native int overflow")
            return v
        if head(t) == "array":
            v = self.emit("aget", [l, i], ELEM[ARRAY[t[1]]][0])
            if t[1] in "LQ":
                self.must(self.emit("icmp", [v, ZERO], BOOL, "ge"))
            return v
        v = self.emit("lget", [l, i], stored(t[1]))
        return v if v.ty in SCALAR else Boxed(v, t[1]) if is_tuple(t[1]) else self.checked(v, t[1])

    def set_item(self, l, i, v):
        if is_buf(l.ty):
            v = self.flt(v) if ELEM[l.ty[1]][0] == FLOAT else self.conv(v, ELEM[l.ty[1]][0])     # (a buffer makes floats of them in Python too)
            if v.ty == INT and l.ty[1] != "i64":
                v = self.emit("fits", [v], INT, l.ty[1], self.err())
            self.emit("bset", [l, *i, v])
            return
        if head(l.ty) == "array":
            t = ARRAY[l.ty[1]]
            v = self.flt(v) if ELEM[t][0] == FLOAT else self.conv(v, ELEM[t][0])     # (a buffer makes floats of them in Python too)
            if v.ty == INT and t != "i64":           # else Python says what is wrong with it
                lo, hi = LIMITS[t]
                self.must(self.emit("icmp", [v, ZERO], BOOL, "ge") if t == "u64" else self.emit("icmp", [self.emit("isub", [v, I(lo)], INT, "wrap"), I(hi - lo + 1)], BOOL, "ult"), f"the value does not fit {show(l.ty)}")
            self.emit("aset", [l, i, v])
            return
        v = self.hold(v, l.ty[1])
        old = self.emit("lget", [l, i], v.ty) if is_ref(v.ty) else None
        self.emit("lset", [l, i, v])
        if old:
            self.emit("release", [old])

    def view(self, e, b):
        """x[lo:hi] of a one-dimensional buffer: the same memory."""
        ends = [None if x is None else self.conv(self.expr(x), INT) for x in (e.slice.lower, e.slice.upper)]
        n = self.emit("blen", [b], INT, 0)

        def clip(v, default):
            if v is None:
                return default
            if not isinstance(v, Const) or v.v < 0:
                v = self.emit("select", [self.emit("icmp", [v, ZERO], BOOL, "lt"), self.emit("iadd", [v, n], INT, "wrap"), v], INT)
                v = self.emit("select", [self.emit("icmp", [v, ZERO], BOOL, "lt"), ZERO, v], INT)
            return self.emit("select", [self.emit("icmp", [v, n], BOOL, "gt"), n, v], INT)
        lo, hi = clip(ends[0], ZERO), clip(ends[1], n)
        size = self.emit("isub", [hi, lo], INT, "wrap")
        size = self.emit("select", [self.emit("icmp", [size, ZERO], BOOL, "lt"), ZERO, size], INT)
        return self.emit("bslice", [b, lo, size], b.ty)

    def push(self, l, v):
        """Append; v holds a reference to give away.  Callers make room first (it can fail)."""
        n = self.emit("llen", [l], INT)
        self.emit("lset", [l, n, v])
        self.emit("lsetlen", [l, self.emit("iadd", [n, I(1)], INT, "nowrap")])

    def room(self, l):
        full = self.emit("icmp", [self.emit("llen", [l], INT), self.emit("lcap", [l], INT)], BOOL, "eq")
        grow, end = self.block("grow", True), self.block("room")
        self.cbr(full, grow, end)
        self.cur = grow
        self.rt("list_grow", l)
        self.goto(end)

    def append(self, l, v):
        t = l.ty[1]
        v = self.cast(self.pin_ref(self.box(v)), OBJ) if is_tuple(t) else self.pin_ref(self.conv(v, stored(t)))
        self.room(l)
        self.push(l, self.take(v))

    def pin_ref(self, v):
        return self.pin(v) if is_ref(v.ty) else v

    def extend(self, l, e):
        """l += e"""
        how, t = self.shape_of_loop(e), self.ty_or_none(e)
        if how is None:
            self.settle(e, l.ty)
            t = self.plain(self.ty(e))
        if how is None and (t == l.ty or plain_list(l.ty) and is_list(t) and plain_list(t)):
            return self.rt("extend", l, self.present(self.expr(e)))
        out = self.local(l.ty, "l", True)
        self.assign(out, self.take(self.borrow(l)))
        self.iterate(e, lambda v: self.append(self.load(out), v), lambda cont: None)
        self.drop(out)

    def new_list(self, ty, cap):
        return self.make("list_new", I(ord(kind(ty[1]))), cap, ty=ty)

    def list_of(self, vals, ty):
        vals = [self.cast(self.pin_ref(self.box(v)), OBJ) if is_tuple(ty[1]) else self.pin_ref(self.conv(v, stored(ty[1]))) for v in vals]
        l = self.new_list(ty, I(len(vals)))
        for k, v in enumerate(vals):
            self.emit("lset", [l, I(k), self.take(v)])
        self.emit("lsetlen", [l, I(len(vals))])
        return l

    def e_List(self, e):
        ty = self.ty(e)
        if any(isinstance(x, ast.Starred) for x in e.elts):
            out = self.local(ty, "l", True)
            self.assign(out, self.take(self.new_list(ty, ZERO)))
            for x in e.elts:
                with self.scope():
                    if not isinstance(x, ast.Starred):
                        self.append(self.load(out), self.to(x, ty[1]))
                    elif head(self.plain(self.ty_or_none(x.value))) == "any" or not plain_list(ty):
                        self.iterate(x.value, lambda v: self.append(self.load(out), v), lambda cont: None)
                    else:
                        self.extend(self.load(out), x.value)
            return self.finish_result(out)
        return self.list_of(self.exprs(e.elts, [ty[1]] * len(e.elts)), ty)

    def e_Tuple(self, e):
        ty = self.ty(e)
        if ty == ANY:                                # its length is not known
            l = ast.copy_location(ast.List(e.elts, ast.Load()), e)
            self.m.types[id(l)] = "list", ANY
            self.m.keep.append(l)
            return self.cast(self.vrt("call", self.konst(("type", "tuple")), [self.pin(self.e_List(l))]), ANY)
        if any(isinstance(x, ast.Starred) for x in e.elts):
            vals = [self.pin(self.split(v) if is_tuple(v.ty) else v) for v in self.exprs([x.value if isinstance(x, ast.Starred) else x for x in e.elts], keep=True)]
            return Tup([y for x, v in zip(e.elts, vals) for y in (v.items if isinstance(x, ast.Starred) else [v])], ty)
        ty = ("tuple", *(FLOAT if (self.f.name, id(x)) in self.m.blind_values else t for x, t in zip(e.elts, ty[1:])))
        return Tup(self.exprs(e.elts, ty[1:]), ty)

    def e_Set(self, e):
        ty = self.ty(e)
        vals = self.exprs(e.elts, [ty[1]] * len(e.elts))
        s = self.make("set_new", Const(None, OBJ), ty=ty)
        for v in vals:
            self.rt("set_add", s, self.box(v))
        return s

    def e_Dict(self, e):
        ty = self.ty(e)
        vals = self.exprs([x for kv in zip(e.keys, e.values) for x in kv], [*ty[1:]] * len(e.keys))
        d = self.new_dict(ty)
        for k, v in zip(vals[::2], vals[1::2]):
            self.dict_set(d, k, v)
        return d

    def e_ListComp(self, e):
        g, ty = e.generators[0], self.ty(e)
        how = self.shape_of_loop(g.iter)
        t = self.plain(self.ty(g.iter)) if how is None else None
        exact = len(e.generators) == 1 and not g.ifs and not self.effects(e.elt) and ty[1] in SCALAR and (how == "range" or is_list(t) or is_buf(t) and t[2] == 1)
        out = self.local(ty, "list", True)
        self.assign(out, Const(None, ty))
        comps = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
        simple = not any(isinstance(n, comps) for x in (e.elt, *g.ifs) for n in ast.walk(x))
        if not exact:
            self.store(out, self.rt("list_new", I(ord(kind(ty[1]))), ZERO, ty=ty))
            new = self.cur.ins[-2]

            def inner(cont):
                with self.scope():
                    self.append(self.load(out), self.to(e.elt, ty[1]))
                    self.f.makes.append((new, next(i for i in reversed(self.cur.ins) if i.op == "lset"), out))
            self.nest(e.generators, inner, simple, does=(e.elt,))
            return self.finish_result(out)
        pos = self.local(INT, "p")
        self.store(pos, ZERO)
        if how == "range":                           # evaluated once, before the list exists
            with self.scope():
                lo, hi, step = self.range_args(g.iter)
                args = []
                for v in (lo, hi, step):
                    x = Slot(self.local(INT, "a"), v.v if isinstance(v, Const) else None)
                    self.store(x.name, v)
                    args.append(x)
                n = self.emit("rangelen", [lo, hi, step], INT)
            src = Slot(None, loop="range", args=args)
        else:
            src = Slot(self.local(t, "src", True))
            with self.scope():
                v = self.present(self.expr(g.iter))
                self.store(src.name, v) if is_buf(t) else self.assign_new(src.name, v)
            self.m.types[id(src)] = t
            self.m.keep.append(src)
            n = self.emit("blen", [self.load(src.name)], INT, 0) if is_buf(t) else self.emit("llen", [self.load(src.name)], INT)
        l = self.rt("list_new", I(ord(kind(ty[1]))), n, ty=ty)
        new = self.cur.ins[-1]
        self.store(out, l)
        self.emit("lsetlen", [l, n])

        def inner(cont):
            with self.scope():
                v = self.to(e.elt, ty[1])
                p = self.load(pos)
                self.emit("lset", [self.load(out), p, v])
                self.f.makes.append((new, self.cur.ins[-1], out))
                self.store(pos, self.emit("iadd", [p, I(1)], INT, "nowrap"))
        one = ast.comprehension(g.target, src, [], 0)
        self.nest([one], inner, simple, does=(e.elt,))
        if t and is_ref(t):
            self.drop(src.name)
        return self.finish_result(out)

    def collect(self, ty, new, generators, inner, does):
        """A set or dict made by loops"""
        out = self.local(ty, "s", True)
        self.assign(out, self.take(new))
        self.nest(generators, lambda cont: inner(self.load(out)), does=does)
        return self.finish_result(out)

    def e_SetComp(self, e):
        ty = self.ty(e)

        def inner(s):
            with self.scope():
                self.rt("set_add", s, self.box(self.to(e.elt, ty[1])))
        return self.collect(ty, self.make("set_new", Const(None, OBJ), ty=ty), e.generators, inner, (e.elt,))

    def e_DictComp(self, e):
        ty = self.ty(e)

        def inner(d):
            with self.scope():
                k, v = self.exprs([e.key, e.value], ty[1:])
                self.dict_set(d, k, v)
        return self.collect(ty, self.new_dict(ty), e.generators, inner, (e.key, e.value))

    def e_Item(self, e):
        """One item of the tuple in f(*t)"""
        if e.k == 0:
            self.items = self.pin(self.split(self.present(self.expr(e.value)))).items
        return self.items[e.k]

    def c_spread(self, e, new):
        return self.expr(new)

    def c_python(self, e, ret, sure=False):
        """A call that is left to Python"""
        f, kw, star = e.func, tuple(k.arg for k in e.keywords), any(isinstance(a, ast.Starred) for a in e.args) or any(k.arg is None for k in e.keywords)
        method = isinstance(f, ast.Attribute) and not star
        if isinstance(f, ast.Name) and f.id == "len" and ret == INT and len(e.args) == 1 and not star:
            a = e.args[0]
            if isinstance(a, ast.Name) and a.id == self.sig.rest and not any(isinstance(n, ast.Name) and n.id == a.id and not isinstance(n.ctx, ast.Load) for n in ast.walk(self.sig.node)):
                return self.rt("rest_len", self.cast(self.expr(a), OBJ))          # certainly a tuple: runs no other code
            return self.rt("obj_len", self.cast(self.box(self.expr(e.args[0])), OBJ))
        if isinstance(f, ast.Name) and f.id == "tuple" and self.m.calls.get(id(f)) == ("object", "builtin") and len(e.args) == 1 and not kw and isinstance(e.args[0], ast.GeneratorExp) and self.ty(e.args[0]) == ("list", INT):
            return self.make("tuple_of", self.gather(e.args[0], ("list", INT)), ty=ANY)
        goal, self.goal = self.goal, (None, None)
        o = self.receiver(f) if method else self.attribute(f) if isinstance(f, ast.Attribute) else self.expr(f)
        o = self.pin(self.text(o) if o.ty == CHAR else self.box(o) if not isinstance(o, Tup) else o)
        given = [a.value if isinstance(a, ast.Starred) else a for a in e.args] + [k.value for k in e.keywords]
        vals, raw, how = [], [], []
        if method and f.attr == "join" and head(o.ty) == "any" and any(isinstance(a, ast.GeneratorExp) for a in given):          # str.join and bytes.join make a list first
            t = self.emit("tyof", [self.cast(o, OBJ)], OBJ)
            fine, other = self.block("text"), self.block("bytes")
            self.cbr(self.emit("same", [t, self.konst(("type", STR))], BOOL), fine, other)
            self.cur = other
            self.must(self.emit("same", [t, self.konst(("type", BYTES))], BOOL))
            self.goto(fine)
        known = self.m.guess(e) if method and head(o.ty) in ("any", "obj") else ()
        first = None                                 # Python looks up the method before it evaluates the arguments, and these may give the object another one
        if method and any(stale.loud(self.m, n) for a in given for n in ast.walk(a) if isinstance(n, ast.expr)):
            if known:
                first = self.local(OBJ, "first", True)
            else:
                old, self.within = self.within, (*self.within, f)
                first = self.keep(f, self.pin(self.make("obj_attr", self.cast(o, OBJ), self.konst(("const", f.attr), STR), ty=ANY)), True)
                self.within = old
                if self.at and stale.later(self, f):
                    self.current()
        if method and self.effects(*given) and (known or first is None):          # without such a method, Python evaluates no argument
            x, have = self.cast(o, OBJ), self.block("have")
            if known:                                # (these have it)
                kind_ = self.emit("tyof", [o], OBJ)
                for c, _ in known:
                    no = self.block("not")
                    self.cbr(self.emit("same", [kind_, self.konst(("class", c.name))], BOOL), have, no)
                    self.cur = no
                self.cur.rare = True
            there = self.rt("has_attr", x, self.konst(("const", f.attr), STR), I(int(self.m.exact))) if first is None else None
            if first is not None:
                with self.scope():
                    self.store(first, self.take(self.rt("obj_attr", x, self.konst(("const", f.attr), STR))))
            elif self.m.exact:
                self.must(there)
            else:
                a, b = self.block("no"), self.block("there")
                self.cbr(there, b, a)
                self.cur = a
                with self.scope():
                    self.rt("obj_attr", x, self.konst(("const", f.attr), STR))
                self.goto(b)
            self.goto(have)
        for k, a in enumerate(given):
            v = self.gather(a, self.ty(a)) if isinstance(a, ast.GeneratorExp) else self.to(a, None)
            if method and not kw:                    # (boxed later, if at all)
                v = self.split(v) if is_tuple(v.ty) else v
                raw.append(v if isinstance(a, ast.Name) else self.pin(v))
                continue
            v = self.box(v)
            if not isinstance(a, ast.Name) or isinstance(v, Boxed):
                self.pin(v)
            vals.append(v)
            if star:
                how.append(k2 := int(isinstance(e.args[k], ast.Starred)) if k < len(e.args) else 2 if kw[k - len(e.args)] is None else kw[k - len(e.args)])
                if k2 in (1, 2) and (k2 == 2 or len(e.args) > 1) and self.effects(*given[k + 1:]):       # what is in it now, not when the call comes
                    n = sum(x in (0, 1) for x in how) if k2 == 2 else 0
                    vals[n:] = [self.pin(self.vrt("star_part", self.konst(("const", tuple(how[n:]))), [o, *vals[n:]]))]
                    how[n:] = [k2]
        if star:
            how = tuple(how)
            r = self.vrt("call_star", self.konst(("const", how)), [o, *vals])
        elif method:
            name = self.konst(("const", f.attr), STR)
            goal = goal[1] if goal[0] is e and ret == ANY and goal[1] not in (None, NONE) and known and all(s.ret == goal[1] for _, s in known) else ANY       # (then only what an unknown method gives is converted)
            if known:                                # most likely it is one of these: called directly
                sure = self.m.sure and all(s.ret == ret for _, s in known)
                out, end = self.result(ret if sure else goal), self.block("called")
                kind_ = self.emit("tyof", [o], OBJ)
                for c, s in known:
                    yes, no = self.block("is"), self.block("not")
                    self.cbr(self.emit("same", [kind_, self.konst(("class", c.name))], BOOL), yes, no)
                    self.cur = yes
                    with self.scope():
                        self.knode = e               # (if its result does not fit, Python goes on with that in the place of e)
                        r = self.call(s, [self.cast(o, ("obj", s.cls.name)), *raw])
                        self.knode = None
                        self.put(out, r)
                    self.br(end)
                    self.cur = no
                if sure:                             # Python goes on, and next time nothing is guessed
                    self.rt("unguess", self.konst(("unguess", "")))
                    self.throw("OverflowError", ast.Constant("native int overflow"))
                    self.cur = end
                    return self.finish_result(out) if ret != NONE else NIL
                self.cur.rare = True
                with self.scope():
                    r = self.cast(self.vrt("method", name, [o, *map(self.box, raw)]) if first is None else self.vrt("call", self.load(first), [self.box(v) for v in raw]), ANY)
                    self.put(out, r if goal == ANY else self.result_in(e, r, goal) if self.m.exact else self.from_any(r, goal, True))
                self.goto(end)
                return self.finish_result(out) if ret == ANY else self.conv(self.finish_result(out), ret)
            vals = vals if kw else [self.box(v) for v in raw]
            if first is not None:
                r = self.vrt("call_kw", self.konst(("const", kw)), [first, *vals]) if kw else self.vrt("call", self.cast(first, OBJ), vals)
            else:
                r = self.vrt("method_kw", self.konst(("const", kw)), [name, o, *vals]) if kw else self.vrt("method", name, [o, *vals])
        else:
            r = self.vrt("call_kw", self.konst(("const", kw)), [o, *vals]) if kw else self.vrt("call", self.cast(o, OBJ), vals)
        if ret == ANY:
            return self.cast(r, ANY)
        if sure:
            return self.cast(r, ret)
        return self.result_in(e, self.cast(r, ANY) if self.m.exact and ret != NONE else r, ret)

    def e_Slot(self, e):
        return I(e.const) if e.const is not None else self.load(e.name)

    # ---- dicts
    def new_dict(self, ty):
        k, v = dict_kinds(ty)
        return self.make("dict_new", I(ord(k)), I(ord(v)), ty=ty)

    def key(self, d, k):
        """k as the runtime wants it: an int, or an object"""
        k = self.conv(k, d.ty[1])
        return k if k.ty == INT else self.box(k)

    def dict_entry(self, d, k):
        """Entry of a native dict, or null"""
        return self.emit("nfind", [d, k], ENT) if k.ty == INT else self.rt("nd_find", d, k)

    def dict_find(self, d, k):
        """-> (is it there?, function that gives the value)"""
        t = d.ty[2]
        if dict_kinds(d.ty) == "OO":
            v = self.rt("pd_get", d, k)
            return self.emit("bnot", [self.emit("isnull", [v], BOOL)], BOOL), lambda: self.unbox(v, t)
        e = self.dict_entry(d, k)

        def value():
            v = self.emit("eget", [e], stored(t))
            return v if v.ty in SCALAR else self.unbox(v, t)
        return self.emit("bnot", [self.emit("isnull", [e], BOOL)], BOOL), value

    def dict_store(self, d, k, e, v):
        """v goes to the entry e; if that is null, to a new one."""
        v = self.pin_ref(self.cast(self.box(v), OBJ) if is_tuple(d.ty[2]) else self.conv(v, stored(d.ty[2])))
        x = self.local(ENT, "e")
        self.store(x, e)
        add, end = self.block("add"), self.block("have")
        self.cbr(self.emit("isnull", [e], BOOL), add, end)
        self.cur = add
        self.store(x, self.rt("nd_add_i" if k.ty == INT else "nd_add", d, k))
        self.goto(end)
        e = self.load(x)
        old = self.emit("eget", [e], v.ty) if is_ref(v.ty) else None
        self.emit("eset", [e, self.take(v)])
        if old:
            self.emit("release", [old])

    def dict_set(self, d, k, v):
        self.dict_put(d, self.key(d, k), v)

    def dict_put(self, d, k, v):
        """k: as key() gives it"""
        if dict_kinds(d.ty) == "OO":
            self.rt("pd_set", d, k, self.box(self.conv(v, d.ty[2])))
        else:
            self.dict_store(d, k, self.dict_entry(d, k), v)

    def dict_change(self, d, k, default, f, late):
        """d[k] = f(d[k]); default: the value to start from if k is not there.  late: f may change the dict, or fail."""
        if dict_kinds(d.ty) == "OO":
            found, value = self.dict_find(d, k)
            if default is None:
                self.unless(self.negate(found), "key_error", k)
                v = value()
                if late:
                    self.pin(v)
                r = f(v)
                if r is not None:
                    self.rt("pd_set", d, k, self.box(self.conv(r, d.ty[2])))
                return
        e = self.dict_entry(d, k) if dict_kinds(d.ty) != "OO" else None
        if default is None:
            self.unless(self.emit("isnull", [e], BOOL), "key_error_i" if k.ty == INT else "key_error", k)
            v = self.emit("eget", [e], stored(d.ty[2]))
            v = v if v.ty in SCALAR else self.unbox(v, d.ty[2])
            r = f(v)
            if r is not None:
                self.dict_store(d, k, self.dict_entry(d, k) if late else e, self.conv(r, d.ty[2]))
            return
        r = self.local(d.ty[2], "r")
        self.store(r, default)
        have, go = self.block("have"), self.block("go")
        self.cbr(self.emit("isnull", [e], BOOL), go, have)
        self.cur = have
        self.store(r, self.emit("eget", [e], d.ty[2]))
        self.goto(go)
        self.dict_store(d, k, e, self.conv(f(self.load(r)), d.ty[2]))

    def count_up(self, t, e):
        """d[k] = d.get(k, 0) + ...: looks for k once."""
        if not (isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and isinstance(e, ast.BinOp) and isinstance(e.left, ast.Call) and isinstance(e.left.func, ast.Attribute)
                and e.left.func.attr == "get" and len(e.left.args) == 2 and isinstance(e.left.func.value, ast.Name) and e.left.func.value.id == t.value.id):
            return False
        d, (k, default) = self.ty(t.value), e.left.args
        if head(d) != "dict" or d[2] not in (INT, FLOAT) or ast.dump(k) != ast.dump(t.slice).replace("Store()", "Load()") or self.effects(k, e.right) or self.ty(default) not in (INT, FLOAT) or self.ty(e.left) != d[2]:
            return False
        d = self.expr(t.value)
        k = self.key(d, self.expr(k))
        self.dict_change(d, k, self.conv(self.expr(default), d.ty[2]), lambda v: self.binop(e.op, v, e.right, e), False)
        return True

    def dict_del(self, d, k):
        self.rt("nd_del_i" if k.ty == INT else "dict_del", d, k)

    # ---- calls
    def call(self, s, vals):
        """Calls a compiled function; vals: one for each parameter."""
        args, name = [], self.version(self.knode, s).view or s.name

        def flat(v):
            if isinstance(v, (Tup, Boxed)):
                for x in self.split(v).items:
                    flat(x)
            elif v.ty != NONE:
                args.append(v)
        for v, (_, t) in zip(vals, s.params):
            flat(self.conv(v, t))
        ret = results(s.ret)
        other, self.other = self.other, None
        if not self.m.exact and self.refuses(s) and other != "passed":
            return self.refusal(s, args, ret, other)
        r = self.emit("call", args, None if ret == NONE else ret, name, self.err())
        self.cur.ins[-1].node = self.knode
        if s.node is not None and s.fixed == len(s.params) and not is_tuple(s.ret) and not any(is_tuple(t) or head(t) == "fn" or is_buf(t) for _, t in s.params):
            self.cur.ins[-1].sig = s
        if r is None:
            return Tup([], s.ret) if is_tuple(s.ret) else NIL
        return self.built(r, s.ret, ret)

    def version(self, e, s):
        """What the call e of the function s goes to: to its second version, if nobody can tell whether an int is returned (blind.py)"""
        return self.m.views.get(s.name + blind.VIEW, s) if (self.f.name, id(e)) in self.m.near_calls else s

    def built(self, r, t, ret):
        """The result r of a call, which has the type t"""
        vals = iter([self.emit("part", [r], t, k) for k, t in enumerate(ret[1:])] if head(ret) == "rec" else [r])

        def build(t):
            if is_tuple(t):
                return Tup([build(x) for x in t[1:]], t)
            if t == NONE:
                return NIL
            refs.append(next(vals))
            return refs[-1]
        refs = []
        out = build(t)
        for v in refs:
            if is_ref(v.ty):
                self.own(v)
        return out

    def reflects(self, other, vals, cls):
        """May the right side of an operator belong to a class below the one of the left side?  Python asks its method first then."""
        from ..engine import overridden
        k = type(other[3]) if len(other) > 3 else getattr(ast, other[0])
        back = "compares" if k in PRED else f"__{resume.Other.BACK[other[0]]}__"
        below = self.m.classes[cls].below()[1:]      # (a comparison is there in every class)
        if not (any(k in PRED or back in y.methods for y in below) or self.m.values is not None and overridden(back)):
            return False
        t = vals[1].ty
        t = self.plain(t) if is_opt(t) else t
        if head(t) != "obj":
            return t == OBJ or head(t) == "any"
        a, b = self.m.classes[cls], self.m.classes[t[1]]
        return a in b.mro() or b in a.mro()

    def operate(self, other, boxed, out, ret, e):
        """Python does the operator; the result goes to out"""
        op, k = other[0], type(other[3]) if len(other) > 3 else getattr(ast, other[0])
        r = self.make("obj_cmp", *boxed, I(RICH[PRED[k]]), ty=ANY) if k in PRED else self.make("obj_op", I(DYNAMIC[k]), *boxed, ty=ANY)
        if k is ast.NotEq and op == "Eq":            # (this is the answer already, and the caller turns it round)
            self.put(out, self.conv(self.negate(self.truth(r)), ret))
        else:
            self.put(out, self.unbox(r, ret) if e is None or not self.m.exact else self.result_in(e, r, ret))

    def reflected(self, other, vals, straight, ret):
        """An operator for which the types of both sides are compared first: if they differ, Python finds out what to do"""
        op = other[0]
        e, boxed = self.knode, [self.cast(self.box(x), OBJ) for x in vals]
        out, yes, no, end = self.result(ret), self.block("alike"), self.block("mixed"), self.block("either")
        self.cbr(self.emit("same", [self.emit("tyof", [x], OBJ) for x in boxed], BOOL), yes, no)
        self.cur = yes
        with self.scope():
            self.other = "straight", other
            self.put(out, straight())
        self.br(end)
        self.cur = no
        no.rare = True
        with self.scope():
            self.operate(other, boxed, out, ret, e)
        self.goto(end)
        return self.finish_result(out)

    def refuses(self, s):
        """May the method s return NotImplemented, although it announces something else?"""
        if s.node is None or s.cls is None or s.gen or s.ret == NONE or head(s.ret) == "any":
            return False
        if not hasattr(s.node, "fp_refuses"):
            s.node.fp_refuses = any(isinstance(n, ast.Return) and (is_refusal(n.value) or hands_on(n.value, s.node)) for n in ast.walk(s.node))
        return s.node.fp_refuses

    def refusal(self, s, args, ret, other):
        """Such a call.  other: (operator, left, right), for which Python tries something else then"""
        out, bad, end = self.result(s.ret), self.block("refused", True), self.block("answered")
        self.goto(self.block("asked"))               # (what has a value now, has one in `bad`)
        with self.scope():
            with self.guard(bad):
                r = self.emit("call", args, ret, s.name, self.err())
            self.put(out, self.built(r, s.ret, ret))
        self.br(end)
        self.cur = bad
        with self.scope():
            self.put(out, self.unbox(self.finished(self.make("refused", ty=OBJ), other), s.ret))
        self.goto(end)
        return self.finish_result(out)

    def finished(self, r, other):
        """What an operator gives, whose method has returned r"""
        if other is None or other == "passed":
            return r
        op, a, b = other[:3]
        return self.make("finish_op", r, self.konst(("const", op)), *(self.cast(self.box(x), OBJ) for x in (a, b)), ty=OBJ)

    def near(self, v):
        """The int v for a variable with which nobody can tell 1 from 1.0 (blind.py)"""
        self.loose = True                            # (if Python does the rest, it is an int there, and may be returned)
        if isinstance(v, Const):
            if abs(v.v) <= 2**53:
                return Const(float(v.v), FLOAT)
        elif v.ty == INT:
            self.must(self.small(v))
        return self.flt(v)

    def arguments(self, given, params, s=None):
        """Values for parameters, evaluated in the order in which they are written; whatever the function does, they stay alive."""
        out, near = [None] * len(given), False
        blind = lambda k: params[k][1] == FLOAT and self.m.strict_float and (s is FIELDS or s is not None and (s.view or s.name, params[k][0]) in self.m.blind)
        order = sorted((k for k, a in enumerate(given) if not isinstance(a, Default)), key=lambda k: (given[k].lineno, given[k].col_offset))
        for n, k in enumerate(order):
            if blind(k) and self.ty_or_none(given[k]) in (INT, BOOL):
                v, near = self.near(self.expr(given[k])), True
            else:
                v = self.to(given[k], params[k][1])
            out[k] = v if isinstance(given[k], ast.Name) and not isinstance(v, Boxed) else self.pin(self.split(v) if is_tuple(v.ty) else v)
        self.nearly = near                           # (did an int become a float, where nobody can tell?)
        return [self.cast(self.konst(("default", str(a.value))), ANY) if isinstance(a, Default) and type(a.value) is Given else self.conv(self.held(a.value.id) if isinstance(a.value, ast.Name) else self.literal(a.value), t) if isinstance(a, Default) and not (type(a.value) in (int, bool) and blind(k)) else self.near(self.literal(a.value)) if isinstance(a, Default) else v for k, (a, v, (_, t)) in enumerate(zip(given, out, params))]

    def invoke(self, s, vals, cls, name, ty=None, shape=(), near=False):
        """Calls the method `name` of vals[0], which is a `cls` or something below it.  near: see call_as"""
        if self.op is not None and self.knode is None:
            e, self.op = self.op, None
            return self.value_of(e, self.invoke, s, vals, cls, name, ty, shape, near)
        for v in vals:                               # nothing assigns to our own variables during the call
            if (is_ref(v.ty) or is_tuple(v.ty)) and not (isinstance(v, Temp) and self.base(v).n in self.mine):
                self.pin(v)
        other_, self.other = self.other, None
        if other_ is not None and other_[0] == "straight":
            other_ = other_[1]
        elif other_ is not None and other_ != "passed" and other_[0][0] != "i" and self.reflects(other_, vals, cls):
            return self.reflected(other_, vals, lambda: self.invoke(s, vals, cls, name, ty, shape, near), s.ret if ty is None else ty)
        c, e = self.m.classes[cls], self.knode       # (e: the call that this is the value of)
        odd = self.m.odd(c, s) if self.m.usual(c, s) else ()
        for x in odd if self.m.exact else ():        # before anything is done
            if not any(b in odd for b in list(x.mro())[1:]):
                self.must(self.negate(self.emit("typeis", [vals[0], *self.expected(("obj", x.name))], BOOL, self.shape(("obj", x.name)))))
        other = [(x, x.find(name)) for x in c.below() if x.find(name) is not s and x not in odd]
        if self.m.values is not None:
            from ..engine import overridden
        if not other and not (odd and not self.m.exact) and not (self.m.values is not None and (overridden(name) or name == "__eq__" and other_ and isinstance(other_[-1], ast.NotEq) and overridden("compares"))):
            self.other = other_
            r = self.call(s, vals)
            return r if ty is None else self.conv(r, ty)
        ret = s.ret if ty is None else ty
        out, end = self.result(ret), self.block("called")
        kind_ = self.emit("tyof", [vals[0]], OBJ)
        for x, g in [(x, x.find(name)) for x in c.below() if x not in odd]:
            if self.m.values is not None and x.name in self.m.values:
                have = next((k for k in getattr(self.m.values[x.name], "__mro__", ()) if name in k.__dict__), None)
                if have is not None and have.__name__ != (g.cls or x).name:                # it got another one later
                    continue
            yes, no = self.block("is"), self.block("not")
            self.cbr(self.emit("same", [kind_, self.konst(("class", x.name))], BOOL), yes, no)
            self.cur = yes
            with self.scope():
                self.other = other_
                self.put(out, self.call(g, [self.cast(vals[0], ("obj", (g.cls or x).name)), *vals[1:]] if not g.static else vals[1:]))
            self.br(end)
            self.cur = no
        self.cur.rare = self.cur.name[:3] == "not"    # (behind the tests for those that are known)
        if near:                                     # (it may tell 1 from 1.0)
            self.must(Const(False, BOOL))
        with self.scope():                           # a class that is not known here
            whole = other_ is not None and other_ != "passed" and other_[0][0] != "i"
            if whole:
                self.operate(other_, [self.cast(self.box(x), OBJ) for x in vals], out, ret, e)
            elif not any(x != 0 for x in shape):
                r = self.vrt("method", self.konst(("const", name), STR), vals)
            else:
                fn = self.make("obj_attr", self.cast(self.box(vals[0]), OBJ), self.konst(("const", name), STR), ty=OBJ)        # (its defaults may be others)
                r = self.call_as(fn, shape, vals[1:])
            if not whole:
                r = r if self.m.exact else self.finished(r, other_)
                self.put(out, NIL if ret == NONE else self.unbox(r, ret) if e is None or not self.m.exact else self.result_in(e, self.cast(r, ANY), ret))
        self.goto(end)
        return self.finish_result(out)

    def e_Call(self, e):
        c = self.m.calls.get(id(e))
        if c is None:
            raise AssertionError(f"line {self.line}: {ast.unparse(e)}")
        old, self.within = self.within, (*self.within, e)
        r = getattr(self, "c_" + c[0])(e, *c[1:])
        r = self.keep(e, r)
        self.within = old
        if self.at and stale.later(self, e):
            self.current()
        return r

    def keep(self, e, v, always=False):
        """If something later in the statement fails, e is not done again: here is its value."""
        if self.at and isinstance(v, Temp) and (v.ty == ANY or is_ref(v.ty) and (always or id(e) in self.wanted or isinstance(e, ast.Call))):
            x = self.kept.get(id(e))
            if x is None:
                x = self.kept[id(e)] = self.local(v.ty, "keep", True)
                self.stale.append(x)
            y = self.cast(v, self.f.locals[x])       # (ANY, if it was kept before its type was tested)
            self.emit("retain", [y], mode=x)         # (exact.unused() removes this if nobody needs it)
            self.assign(x, y)
        if self.at and isinstance(v, Const) and isinstance(e, ast.Attribute):
            self.sure.add(id(e))
        if self.at and isinstance(v, Temp) and v.ty in SCALAR:
            if id(e) not in self.kept:
                self.kept[id(e)] = self.local(v.ty, "keep")
            self.store(self.kept[id(e)], v)
        return v

    def c_made(self, e, _):
        """defaultdict(int, d) out of the dict that stood for it, see defaults.py"""
        *how, d = e.args
        d = self.cast(self.expr(d), OBJ)
        r = self.make("made", self.konst(("collections", "defaultdict" if how else "Counter")), self.box(self.to(how[0], ANY)) if how else Const(None, OBJ), d, ty=ANY)
        if how:
            self.f.locals["$made"] = OBJ             # (see finish)
            self.store("$made", self.take(self.cast(r, OBJ)))
        return r

    def c_nothing(self, e):
        for a in e.args:
            self.expr(a)
        return NIL

    def c_func(self, e, s, given, virtual):
        skip = len(s.params) - len(given)
        if not skip:
            if virtual and isinstance(e.func, ast.Attribute):        # a static method, through an object
                self.expr(e.func.value)
            flag, vals = self.out_of_date(), self.arguments(given, s.params, self.version(e, s))
            near = self.nearly
            find = lambda: self.make("obj_attr", self.cast(self.variable(s.cls.name), OBJ), self.konst(("const", s.name.rpartition(".")[2]), STR), ty=OBJ) if s.cls else self.variable(s.name)
            return self.looked_up(s.ret, lambda: self.value_of(e, self.call, s, vals), lambda: self.call_as(find(), self.as_written(e, s, given, 0), vals, near), flag)
        o = self.receiver(e.func)
        if not isinstance(e.func.value, ast.Name):
            self.pin(o)
        flag, vals = self.out_of_date(), [o, *self.arguments(given, s.params[1:], self.version(e, s))]
        near = self.nearly
        t = self.ty_or_none(e)
        t, shape = t if t is not None else NONE, self.as_written(e, s, given)
        return self.looked_up(t, lambda: self.value_of(e, self.invoke, s, vals, o.ty[1], e.func.attr, t, shape, near), lambda: self.call_as(
            self.make("obj_attr", self.cast(self.box(o), OBJ), self.konst(("const", e.func.attr), STR), ty=OBJ), shape, vals[1:], near), flag)

    def value_of(self, e, how, *args):
        """how(*args), in which every call gives the value of the expression e"""
        self.knode = e
        r = how(*args)
        self.knode = None
        return r

    def c_value(self, e, t, *known):
        """Calls what a variable holds: one of the compiled functions, or anything else through Python."""
        f = self.pin(self.get(self.names.get(e.func.id, e.func.id)))
        vals = self.arguments(e.args, [(None, x) for x in t[1]])
        out, end = self.result(t[2]), self.block("called")
        for s in (s for s in known if "-" not in s.name):         # (the others are not what the name stands for now, see units.candidates)
            yes, no = self.block("is"), self.block("not")
            self.cbr(self.emit("same", [f, self.konst(("global", s.name))], BOOL), yes, no)
            self.cur = yes
            with self.scope():
                self.put(out, self.value_of(e, self.call, s, vals))
            self.br(end)
            self.cur = no
        if known and self.m.exact:                   # another function: that is Python's
            self.throw("OverflowError", ast.Constant("native int overflow"))
            self.cur = end
            return self.finish_result(out)
        with self.scope():
            r = self.vrt("call", f, vals)
            self.put(out, self.result_in(e, r, t[2]))
        self.goto(end)
        return self.finish_result(out)

    def c_super(self, e, s, given, virtual):
        return self.value_of(e, self.call, s, [self.get(self.sig.params[0][0]), *self.arguments(given, s.params[1:], s)])

    def c_list_sub(self, e, t):
        return self.make("list_sub", self.konst(("global", t[1])), ty=t)

    def c_new(self, e, c, init, given):
        if init is None:
            fields = list(c.fields.values()) if given else []
            vals = self.arguments(given, [(None, t) for _, t in fields], FIELDS)
            o = self.make("new", self.konst(("class", c.name)), ty=("obj", c.name))
            for (k, t), v in zip(fields, vals):
                self.init_field(o, k, t, v, True)
            return o
        vals = self.arguments(given, init.params[1:], init)
        o = self.make("new", self.konst(("class", c.name)), ty=("obj", c.name))
        self.call(init, [o, *vals])
        return o

    def c_named(self, e, t, given):
        return Tup([self.conv(v, u) for v, u in zip(self.arguments(given, [(None, u) for u in t[1:]]), t[1:])], t)

    def c_op(self, e, s):                            # len(x)
        v = self.present(self.expr(e.args[0]))
        n = self.invoke(s, [v], v.ty[1], "__len__")
        self.raiseif(self.emit("icmp", [n, ZERO], BOOL, "lt"), "ValueError", "__len__() should return >= 0")
        return n

    # ---- methods of builtin types
    def c_method(self, e, name, spec, ret):
        l = self.expr(e.func.value)
        own = is_sub(l.ty) or is_opt(l.ty) and is_sub(l.ty[1])
        l = self.present(l, "AttributeError", f"'NoneType' object has no attribute '{name}'")
        if own:                                      # x.append = f
            self.must(self.negate(self.rt("own_attr", self.cast(l, OBJ), self.konst(("const", name), STR))), f"'{name}' of this list was replaced")
        t = l.ty
        l = self.text(l)
        if self.effects(*e.args):
            self.pin(l)
        f = getattr(self, f"m_{head(l.ty)}_{name}", None)
        if f:
            r = f(e, l)
            return r if r is not None else NIL
        t = l.ty
        if spec == "S" and self.ty_or_none(e.args[0]) == ANY and not isinstance(e.args[0], ast.GeneratorExp):         # str.join knows what to do with it
            a = [self.box(self.to(e.args[0], ANY))]
        elif spec == "S" and isinstance(e.args[0], ast.GeneratorExp) and self.ty(e.args[0].elt) == ANY:
            a = [self.gather(e.args[0], ("list", ANY))]
        elif spec == "S" and id(e.args[0]) in self.m.loose_joins:
            a = [self.sequence(e.args[0], ("list", ANY))]
        elif spec in ("S", "J"):
            a = [self.sequence(e.args[0], ("list", STR if spec == "S" else BYTES))]
        elif spec and not spec.strip("*"):
            a = []
            for k, x in enumerate(e.args):
                o = self.table(x) if is_set(t) else None
                a.append(self.sequence(x, ("list", t[1])) if o is None else o)
                if self.effects(*e.args[k + 1:]):
                    self.pin(a[-1])
        else:
            wants = dict(zip("TKV", [t[1] if len(t) > 1 else None, t[1] if len(t) > 1 else None, t[2] if len(t) > 2 else None])) if isinstance(t, tuple) else {}
            a = self.exprs(e.args, [wants.get(x) for x in spec.replace("|", "")][:len(e.args)] if spec not in ("self", "") else [t] * len(e.args) if spec == "self" else None)
        for k in e.keywords:                         # only sort(reverse=...)
            a.append(self.conv(self.expr(k.value), BOOL))
        r = self.vrt("method", self.konst(("const", name), STR), [l, *a])
        return NIL if ret == NONE else self.result_of(r, ret, l, head(t) not in ("str", "bytes", "char") and METHODS.get(head(t), {}).get(name, ("", "T"))[1] in ("T", "V"))         # (what was in it can be anything)

    def surely(self, o, t):
        """The object o, which is a t: it comes from a method or function of Python that gives nothing else"""
        old, self.is_sure = self.is_sure, True
        r = self.unbox(o, t)
        self.is_sure = old
        return r

    def result_of(self, r, ret, l, item=False):
        """What a runtime call returned, as a value; lists in the storage that their type has"""
        if is_list(ret) and kind(ret[1]) != "O" and ret != l.ty:
            return self.make("to_list", r, I(ord(kind(ret[1]))), ty=ret)
        if item:
            return self.unbox(r, ret)
        old, self.is_sure = self.is_sure, True
        v = self.split(self.unbox(r, ret))
        self.is_sure = old
        if ret == INT:                               # (a place or a number of items)
            self.cur.ins[-1].soft = True
        return v

    def sequence(self, e, want):
        """The items of e, as some object that the runtime can loop over"""
        if self.shape_of_loop(e) is None and head(self.plain(self.ty(e))) in ("list", "set", "frozenset"):
            v = self.present(self.to(e, None))
            return v
        return self.gather(e, want)

    def gather(self, e, ty):
        """list(e)"""
        out = self.local(ty, "l", True)
        self.assign(out, self.rt("list_new", I(ord(kind(ty[1]))), ZERO, ty=ty))
        if isinstance(e, ast.GeneratorExp):
            self.settle(e.elt, ty[1])
        self.iterate(e, lambda v: self.append(self.load(out), v), lambda cont: None)
        return self.finish_result(out)

    def m_list_append(self, e, l):
        self.append(l, self.to(e.args[0], l.ty[1]))

    def m_list_pop(self, e, l):
        t = l.ty[1]
        if e.args:
            i = self.conv(self.expr(e.args[0]), INT)
            n = self.emit("llen", [l], INT)
            self.raiseif(self.emit("icmp", [n, ZERO], BOOL, "eq"), "IndexError", "pop from empty list")
            i = self.emit("index", [i, n], INT, "pop", self.err())
            raw = self.emit("lget", [l, i], stored(t)) if self.m.exact and t not in SCALAR else None
            v = self.item(l, i) if raw is None else raw
            if t not in SCALAR:
                self.pin(v)
            self.rt("list_del", l, i)
            return v if raw is None else self.taken_out(e, raw, t)
        return self.take_last(e, l)

    def take_last(self, e, l):
        t = l.ty[1]
        i = self.rt("pop", l)
        v = self.emit("lget", [l, i], stored(t))
        if v.ty in SCALAR:
            return v
        self.own(v)
        return self.taken_out(e, v, t) if self.m.exact else self.unbox(v, t)

    def taken_out(self, e, v, t):
        """v, which e has taken out of a list, as a t.  If it is none, Python needs v: it cannot be taken out again."""
        if not self.at:
            return self.unbox(v, t)
        self.keep(e, self.cast(v, ANY))
        old, self.looking = self.looking, (e, self.kept[id(e)])
        r = self.unbox(v, t)
        self.looking = old
        return r

    def m_list_extend(self, e, l):
        self.pin(l)
        self.extend(l, e.args[0])

    def m_list_insert(self, e, l):
        i, v = self.exprs(e.args, [INT, l.ty[1]])
        v = self.pin_ref(self.cast(self.box(v), OBJ) if is_tuple(l.ty[1]) else self.conv(v, stored(l.ty[1])))
        i = self.rt("list_insert", l, i)
        self.emit("lset", [l, i, self.take(v)])

    def m_list_index(self, e, l):
        return self.list_find(l, self.to(e.args[0], l.ty[1]), 1)

    def m_list_remove(self, e, l):
        self.rt("list_del", l, self.list_find(l, self.to(e.args[0], l.ty[1]), 2))

    def by_key(self, e, l, xs):
        """Sorts the list l, which has the items of xs, by the key of the call e"""
        g, t = e.args[0], self.ty(e.args[0])
        r = next((self.conv(self.truth(self.expr(k.value)), INT) for k in e.keywords if k.arg == "reverse"), ZERO)
        gen = ast.copy_location(ast.GeneratorExp(g.elt, [ast.comprehension(g.generators[0].target, xs, [], 0)]), g)
        self.m.keep.append(gen)
        self.rt("sort_by", l, self.gather(gen, t), r)

    def m_list_sort(self, e, l):
        if keyed(e):
            l = self.pin_ref(l)
            src = Slot(self.local(l.ty, "src", True))
            self.assign_new(src.name, l)
            self.m.types[id(src)] = l.ty
            self.m.keep.append(src)
            return self.by_key(e, l, src)
        r = self.conv(self.truth(self.expr(e.keywords[0].value)), INT) if e.keywords else ZERO
        self.rt("sort", l, r)

    def m_list_reverse(self, e, l):
        self.rt("reverse", l)

    def m_list_copy(self, e, l):
        return self.make("slice", l, ZERO, ZERO, I(1), ZERO, ty=l.ty)

    def m_list_clear(self, e, l):
        self.rt("set_slice", l, ZERO, ZERO, I(1), ZERO, Const(None, OBJ))

    def m_dict_get(self, e, l):
        ty = self.ty(e)
        k = self.expr(e.args[0])
        if len(e.args) > 1 and self.effects(e.args[1]):
            self.pin(k)
        d = self.to(e.args[1], ty) if len(e.args) > 1 else NIL
        found, value = self.dict_find(l, self.key(l, k))
        r, a, b, end = self.result(ty), self.block("found"), self.block("default"), self.block("got")
        self.cbr(found, a, b)
        for blk, f in ((a, value), (b, lambda: d)):
            self.cur = blk
            with self.scope():
                self.put(r, f())
            self.br(end)
        self.cur = end
        return self.finish_result(r)

    def m_dict_pop(self, e, l):
        ty = self.ty(e)
        k = self.expr(e.args[0])
        d = None
        if len(e.args) > 1:
            if self.effects(e.args[1]):
                self.pin(k)
            d = self.to(e.args[1], ty)
        k = self.key(l, k)
        found, value = self.dict_find(l, k)
        if d is None:
            self.unless(self.negate(found), "key_error_i" if k.ty == INT else "key_error", k)
            v = self.pin(value())
            self.dict_del(l, k)
            return v
        r, a, b, end = self.result(ty), self.block("found"), self.block("default"), self.block("got")
        self.cbr(found, a, b)
        self.cur = a
        with self.scope():
            self.put(r, value())
            self.dict_del(l, k)
        self.br(end)
        self.cur = b
        with self.scope():
            self.put(r, d)
        self.goto(end)
        return self.finish_result(r)

    def m_dict_setdefault(self, e, l):
        new = e.args[1]                              # [], {}, set(): made when it is needed, nobody sees the others
        late = isinstance(new, ast.List) and not new.elts or isinstance(new, ast.Dict) and not new.values \
            or isinstance(new, ast.Call) and not new.args and not new.keywords and self.m.calls.get(id(new)) == ("builtin", "set")
        k, d = (self.to(e.args[0], l.ty[1]), None) if late else self.exprs(e.args, l.ty[1:])
        k = self.key(l, k)
        found, value = self.dict_find(l, k)
        r, a, b, end = self.result(l.ty[2]), self.block("found"), self.block("default"), self.block("got")
        self.cbr(found, a, b)
        self.cur = a
        with self.scope():
            self.put(r, value())
        self.br(end)
        self.cur = b
        with self.scope():
            d = self.pin(self.to(new, l.ty[2])) if late else d
            v = Boxed(self.box(d), d.ty) if is_tuple(d.ty) else d
            self.dict_put(l, k, self.borrow(v))
            self.put(r, v)
        self.goto(end)
        return self.finish_result(r)

    def m_dict_clear(self, e, l):
        self.rt("dict_clear", l)

    def m_dict_copy(self, e, l):
        return self.make("dict_copy", l, ty=l.ty)

    def m_dict_update(self, e, l):
        self.rt("dict_update", l, self.to(e.args[0], l.ty))

    def m_set_add(self, e, l):
        self.rt("set_add", l, self.box(self.to(e.args[0], l.ty[1])))

    def m_set_discard(self, e, l, must=0):
        self.rt("set_del", l, self.box(self.to(e.args[0], l.ty[1])), I(must))

    def m_set_remove(self, e, l):
        self.m_set_discard(e, l, 1)

    def m_set_pop(self, e, l):
        return self.unbox(self.make("set_pop", l), l.ty[1])

    # ---- builtin functions
    def c_math(self, e, name):
        spec = MATH2.get(name) or (FLOAT, FLOAT)
        vs = [self.flt(v) if t == FLOAT else self.conv(v, t) for v, t in zip([self.present(v) for v in self.exprs(e.args)], spec)]
        v = vs[0]
        if name == "sqrt":
            self.raiseif(self.emit("fcmp", [v, Const(0.0, FLOAT)], BOOL, "lt"), "ValueError", "expected a nonnegative input")
            return self.emit("fsqrt", [v], FLOAT)
        if name in MATH:
            return self.rt("math", I(MATH.index(name)), v)
        if name == "fabs":
            return self.emit("fabs", [v], FLOAT)
        if name in ("isnan", "isinf", "isfinite"):
            inf = Const(float("inf"), FLOAT)
            return self.emit("fcmp", [v, v], BOOL, "ne") if name == "isnan" else self.emit("fcmp", [self.emit("fabs", [v], FLOAT), inf], BOOL, "eq" if name == "isinf" else "lt")
        if name in ("floor", "ceil", "trunc"):
            return self.rt("round_to", I(("floor", "ceil", "trunc").index(name)), v)
        if name in ("atan2", "hypot", "copysign"):
            return self.rt("math2", I(("atan2", "hypot", "copysign").index(name)), *vs)
        return self.unbox(self.vrt("call", self.konst(("math", name)), vs), spec[-1])

    def c_builtin(self, e, name):
        f = getattr(self, "b_" + name, None)
        if f:
            return f(e)
        if name in ("sum", "any", "all", "min", "max") and (len(e.args) == 1 or name == "sum"):
            return self.fold(e, name)
        if name in ("min", "max"):
            return self.least([self.present(v) for v in self.exprs(e.args, keep=not all(self.ty(a) in SCALAR for a in e.args))], name, self.ty(e))
        vs = [self.present(v) if name not in ("str", "repr", "bool") else v for v in self.exprs(e.args)]
        v = vs[0] if vs else None
        if name == "len":
            if is_set(v.ty):
                return self.set_len(v)
            return I(len(v.ty) - 1) if is_tuple(v.ty) else I(1) if v.ty == CHAR else self.emit("blen", [v], INT, 0) if is_buf(v.ty) else self.emit("llen", [v], INT)
        if name == "bool":
            return self.truth(v)
        if name == "str":
            return self.show(v) if vs else self.konst(("const", ""), STR)
        if name == "repr":
            return self.make("repr", self.box(v), ty=STR)
        if name == "ord":
            return self.cast(v, INT) if v.ty == CHAR else self.rt("ord", v)
        if name == "chr":
            v = self.conv(v, INT)
            self.raiseif(self.negate(self.emit("icmp", [v, I(0x110000)], BOOL, "ult")), "ValueError", "chr() arg not in range(0x110000)")
            return self.cast(v, CHAR)
        if name == "float":
            return self.rt("str_float_", self.text(v)) if v.ty in (STR, CHAR) else self.flt(v)
        if name == "int":
            if v.ty in (STR, CHAR):
                return self.rt("str_int_", self.text(v), vs[1] if len(vs) > 1 else I(10))
            if v.ty != FLOAT:
                return self.conv(v, INT)
            ok = self.emit("fcmp", [self.emit("fabs", [v], FLOAT), Const(2.0**62, FLOAT)], BOOL, "lt")
            return self.merge(ok, INT, lambda: self.emit("f2i", [v], INT), lambda: self.rt("f2i", v), True)
        if name == "round":
            if len(vs) == 1:
                return self.rt("round", v) if v.ty == FLOAT else self.conv(v, INT)
            return self.unbox(self.vrt("method", self.konst(("const", "__round__"), STR), vs), self.ty(e))
        if name == "divmod":
            if FLOAT in (v.ty, vs[1].ty):
                a, b = (self.flt(x) for x in vs)
                return Tup([self.fbin(ast.FloorDiv, a, b), self.fbin(ast.Mod, a, b)])
            a, b = (self.conv(x, INT) for x in vs)
            return Tup([self.ibin(ast.FloorDiv, a, b), self.ibin(ast.Mod, a, b)])
        assert name == "abs", name
        if v.ty == FLOAT:
            return self.emit("fabs", [v], FLOAT)
        v = self.conv(v, INT)
        neg = self.emit("icmp", [v, ZERO], BOOL, "lt")
        return self.emit("select", [neg, self.emit("isub", [ZERO, v], INT, "trap", self.err()), v], INT)          # (as -v, so that exact.py knows that it may be too big)

    def least(self, vs, name, ty):
        """min, max: the first of equal values wins"""
        p = "lt" if name == "min" else "gt"
        v = vs[0]
        if ty in SCALAR:
            vs = [self.flt(v) for v in vs] if ty == FLOAT else vs
            v = vs[0]
            for w in vs[1:]:
                v = self.emit("select", [self.relation(p, w, v), w, v], v.ty)
            return v
        r = self.result(ty)
        self.put(r, v)
        for w in vs[1:]:
            better, end = self.block("better"), self.block("least")
            with self.scope():
                c = self.relation(p, w, self.get(r))
            self.cbr(c, better, end)
            self.cur = better
            self.put(r, self.borrow(w))
            self.goto(end)
        return self.finish_result(r)

    def best(self, e, name):
        """min, max with a key"""
        gen, ty = e.args[0], self.ty(e)
        g, kt = gen.generators[0], self.ty(gen)[1]
        r, k, x, y, some = self.local(ty, "m", True), self.local(kt, "k", True), self.local(ty, "x", True), self.local(kt, "y", True), self.local(BOOL, "some")
        self.store(some, Const(False, BOOL))
        outer = self.names

        def bind(v):
            self.put(x, v)

        def body(cont):
            with self.scope():
                self.names = {**outer, g.target.id: x}
                self.put(y, self.to(gen.elt, kt))
                self.names = outer
            test, better = self.block("test"), self.block("better")
            self.cbr(self.load(some), test, better)
            self.cur = test
            with self.scope():
                c = self.relation("lt" if name == "min" else "gt", self.get(y), self.get(k))
            self.cbr(c, better, cont)
            self.cur = better
            self.store(some, Const(True, BOOL))
            self.put(r, self.get(x))
            self.put(k, self.get(y))
        self.iterate(g.iter, bind, body)
        self.raiseif(self.negate(self.load(some)), "ValueError", f"{name}() iterable argument is empty")
        return self.finish_result(r)

    def fold(self, e, name):
        a, ty = e.args[0], self.ty(e)
        if name in ("min", "max") and self.shape_of_loop(a) is None and self.plain(self.ty(a)) == FS:
            return self.rt("fs_least", self.present(self.expr(a)), I(name == "max"))
        end = self.block("folded")
        if keyed(e):
            return self.best(e, name)
        if name in ("any", "all"):
            r = self.local(BOOL, "v")
            hit = self.local(BOOL, "c")
            self.store(r, Const(name == "all", BOOL))

            def bind(v):
                self.store(hit, self.truth(v))

            def body(cont):
                out = self.block("out")
                self.cbr(self.load(hit), *((out, cont) if name == "any" else (cont, out)))
                self.cur = out
                self.store(r, Const(name == "any", BOOL))
                self.br(end)
                self.cur = self.block("dead")
            self.iterate(a, bind, body)
            self.goto(end)
            return self.load(r)
        if name == "sum":
            r, low = self.local(ty, "v"), self.local(FLOAT, "low")
            with self.scope():
                start = self.expr(e.args[1]) if len(e.args) > 1 else ZERO
                self.store(r, self.flt(start) if ty == FLOAT else self.conv(start, ty))
                early = self.local(BOOL, "early") if start.ty == INT and len(e.args) > 1 and ty == FLOAT else None
                if early:                            # an int plus the first float is an ordinary addition
                    self.store(early, Const(True, BOOL))
            self.store(low, Const(0.0, FLOAT))
            none = self.local(BOOL, "none") if self.m.exact and ty == FLOAT and start.ty != FLOAT else None
            if none:                                 # the sum of nothing is not a float
                self.store(none, Const(True, BOOL))

            def bind(v):
                if none:
                    self.store(none, Const(False, BOOL))
                if ty == INT:
                    self.store(r, self.emit("iadd", [self.load(r), self.conv(v, INT)], INT, "trap", self.err()))
                elif v.ty != FLOAT:
                    self.store(r, self.emit("fadd", [self.load(r), self.flt(v)], FLOAT))
                else:                                # Python adds the rounding errors up and corrects the result
                    s = self.load(r)
                    t = self.emit("fadd", [s, v], FLOAT)
                    big = self.emit("fcmp", [self.emit("fabs", [s], FLOAT), self.emit("fabs", [v], FLOAT)], BOOL, "ge")
                    x, y = self.emit("select", [big, s, v], FLOAT), self.emit("select", [big, v, s], FLOAT)
                    lost = self.emit("fadd", [self.emit("fsub", [x, t], FLOAT), y], FLOAT)
                    if early:
                        lost = self.emit("select", [self.load(early), Const(0.0, FLOAT), lost], FLOAT)
                        self.store(early, Const(False, BOOL))
                    self.store(low, self.emit("fadd", [self.load(low), lost], FLOAT))
                    self.store(r, t)
            self.iterate(a, bind, lambda cont: None, simple=ty == INT and not isinstance(a, ast.GeneratorExp))
            self.goto(end)
            if ty == INT:
                return self.load(r)
            if none:
                self.must(self.negate(self.load(none)))
            c = self.load(low)
            ok = self.emit("fcmp", [self.emit("fabs", [c], FLOAT), Const(float("inf"), FLOAT)], BOOL, "lt")
            return self.emit("select", [ok, self.emit("fadd", [self.load(r), c], FLOAT), self.load(r)], FLOAT)
        r, some = self.local(ty, "m", True), self.local(BOOL, "some")
        self.store(some, Const(False, BOOL))
        x = self.local(ty, "x", True)

        def body(cont):
            test, better = self.block("test"), self.block("better")
            self.cbr(self.load(some), test, better)
            self.cur = test
            with self.scope():
                c = self.relation("lt" if name == "min" else "gt", self.get(x), self.get(r))
            self.cbr(c, better, cont)
            self.cur = better
            self.store(some, Const(True, BOOL))
            self.put(r, self.get(x))
        self.iterate(a, lambda v: self.put(x, v), body)
        self.goto(end)
        self.raiseif(self.negate(self.load(some)), "ValueError", f"{name}() iterable argument is empty")
        return self.finish_result(r)

    def b_print(self, e):
        if e.keywords:
            names = self.konst(("const", tuple(k.arg for k in e.keywords)))
            self.vrt("print_kw", names, self.exprs([*e.args, *(k.value for k in e.keywords)]))
        else:
            self.vrt("print", None, self.exprs(e.args))
        return NIL

    def c_strtype(self, e, a):
        """str(type(a))"""
        t = self.vrt("call", self.konst(("builtin", "type")), [self.expr(a)])
        return self.surely(self.vrt("call", self.konst(("type", "str")), [t]), STR)

    def c_array(self, e, code):
        """array(typecode, items)"""
        vals = [self.gather(a, self.ty(a)) if isinstance(a, ast.GeneratorExp) else self.expr(a) for a in e.args[1:]]
        if len(vals) == 1 and vals[0].ty in (("list", INT), ("list", FLOAT)):
            return self.cast(self.make("arr_make", self.konst(("type", "array")), self.konst(("const", code)), self.cast(vals[0], OBJ), ty=OBJ), ("array", code))
        vals = [self.box(v) for v in vals]
        return self.cast(self.vrt("call", self.konst(("type", "array")), [self.konst(("const", code)), *vals]), ("array", code))

    def c_extern(self, e, ref, ret):
        """A function of another module: found by name at each call, as Python does"""
        vals = self.exprs(e.args)
        module, name = (self.m.ext.get(ref[0]), ref[1]) if len(ref) == 2 else self.m.extfn.get(ref[0], (None, None))     # (or a Python function)
        kind = rand.KINDS.get(name) if module == "random" else None
        if kind is not None and len(vals) in ((1, 2), (2,), (0,), (2,))[kind] and all(v.ty == INT if kind < 2 else v.ty == FLOAT or isinstance(v, Const) and v.ty == INT and abs(v.v) < 2**50 for v in vals):
            return self.draw(e, ref, vals, kind, name, ret)
        return self.foreign(e, ref, vals, ret)

    def c_heap(self, e, how, put, ret):
        """A function of heapq, see Checker.heap"""
        l = self.expr(e.args[0])
        if put:
            if self.effects(e.args[1]):
                self.pin(l)
            v = self.to(e.args[1], l.ty[1])
        if how & 7 in (1, 4):
            self.raiseif(self.emit("icmp", [self.emit("llen", [l], INT), ZERO], BOOL, "eq"), "IndexError", "index out of range")
        if put:
            self.append(l, v)
        self.rt("heap", l, I(how))
        return NIL if ret == NONE else self.take_last(e, l)

    def foreign(self, e, ref, vals, ret):
        if len(ref) == 2:
            r = self.vrt("method", self.konst(("const", ref[1]), STR), [self.konst(("global", ref[0])), *vals])
        else:
            r = self.vrt("call", self.konst(("global", ref[0])), vals)
        return self.result_in(e, r, ret)

    def draw(self, e, ref, vals, kind, name, ret):
        """As random.py does it, if that is what the name still means, see rand.py"""
        what = self.konst(("random", name)), self.konst(("global", ref[0])), I(kind)
        a, b = [ZERO] * (2 - len(vals)) + vals if kind < 2 else (ZERO, ZERO)
        if kind == 1:                                # (b + 1 may not fit)
            b = self.emit("iadd", [b, I(1)], INT, "wrap")
        out, yes, no, end = self.result(ret), self.block("known"), self.block("unknown"), self.block("drawn")
        self.cbr(self.rt("rand_ok", *what, a, b), yes, no)
        self.cur = yes
        with self.scope():
            r = self.rt("obj_rand", *what, a, b) if kind < 2 else self.rt("obj_randf", *what)
            if kind == 3:
                x, y = vals
                d = self.emit("fsub", [self.flt(y), self.flt(x)], FLOAT)
                r = self.emit("fadd", [self.flt(x), self.emit("fmul", [d, r], FLOAT)], FLOAT)
            self.put(out, r)
        self.br(end)
        self.cur = no
        no.rare = True
        with self.scope():
            self.put(out, self.foreign(e, ref, vals, ret))
        self.goto(end)
        return self.finish_result(out)

    def never_other(self, e, ret):
        """Does Python's own function give nothing but a bool, or an int that fits (a size, a hash, an address)?  The checker has made sure that it is that function."""
        f = e.func if isinstance(e, ast.Call) else None
        return isinstance(f, ast.Name) and f.id in EXACT_RESULTS and ret == EXACT_RESULTS[f.id] and f.id not in self.m.top and f.id not in self.sig.locals \
            and type(getattr(builtins, f.id)) is type(len) and getattr(builtins, f.id).__self__ is builtins

    def result_in(self, e, r, ret):
        """The value of the call e, which gave the object r"""
        if ret == NONE:
            return NIL
        if self.never_other(e, ret):
            v = self.surely(self.cast(r, OBJ), ret)
            next(i for i in reversed(self.cur.ins) if i.mode == "unbox_" + ret).soft = True          # (it cannot fail)
            return v if ret != INT or e.func.id == "hash" else self.emit("iand", [v, I(2**63 - 1)], INT)            # (so that the ranges tell: not below 0)
        self.looking = e, self.tmps[-1][0]
        v = self.conv(r, ret) if head(r.ty) == "any" else self.unbox(r, ret)
        self.looking = None
        return v

    def b_isinstance(self, e):
        v = self.expr(e.args[0])
        cs = e.args[1].elts if isinstance(e.args[1], ast.Tuple) else [e.args[1]]
        if head(v.ty) == "any":
            return self.emit("typeis", [v, *self.expected(("obj", cs[0].id))], BOOL, self.shape(("obj", cs[0].id)))
        t = self.plain(v.ty)
        r = Const(False, BOOL)
        if any(self.m.sub(t[1], c.id) for c in cs):
            return self.negate(self.isnone(v)) if is_opt(v.ty) else TRUE
        for c in cs:
            if self.m.sub(c.id, t[1]):
                one = self.emit("typeis", [v, *self.expected(("obj", c.id))], BOOL, self.shape(("obj", c.id)))
                r = one if isinstance(r, Const) else self.emit("bor", [r, one], BOOL)
        return r

    def b_list(self, e):
        ty = self.ty(e)
        return self.gather(e.args[0], ty) if e.args else self.new_list(ty, ZERO)

    def b_sorted(self, e):
        if keyed(e):
            out = self.gather(e.args[0].generators[0].iter, self.ty(e))
            src = Slot(self.local(out.ty, "src", True))
            self.assign_new(src.name, out)
            self.m.types[id(src)] = out.ty
            self.m.keep.append(src)
            out = self.load(src.name)
            self.by_key(e, out, src)
            return self.finish_result(src.name)
        l = self.gather(e.args[0], self.ty(e))
        self.m_list_sort(e, l)
        return l

    def b_frozenset(self, e):
        return self.b_set(e, "frozen_new", "frozen_new")

    def table(self, e, keys=True):
        """The set or dict e for a function of Python that makes a set of it, or None if e is something else.  (Python copies a set as it is, and for a dict makes room for all
        keys at once: both give another order than adding them one after the other.)"""
        if self.shape_of_loop(e) is not None:
            return None
        t = self.plain(self.ty(e))
        if is_set(t):
            return self.present(self.expr(e))
        if head(t) != "dict":
            return None
        d = self.present(self.expr(e))
        return self.make("dict_keys", d, ty=("set", t[1])) if keys else d      # (said to be a set, as whoever gets it only looks at the keys)

    def b_set(self, e, new="set_new", of="set_copy"):
        ty = self.ty(e)
        if e.args and (o := self.table(e.args[0], False)) is not None:
            return self.make(of, o, ty=ty)
        s = self.make(new, Const(None, OBJ), ty=ty)
        if e.args:
            out = self.local(ty, "s", True)
            self.assign(out, self.take(s))
            self.iterate(e.args[0], lambda v: self.rt("set_add", self.load(out), self.box(self.conv(v, ty[1]))), lambda cont: None)
            return self.finish_result(out)
        return s

    def b_dict(self, e):
        return self.make("dict_copy", self.present(self.expr(e.args[0])), ty=self.ty(e)) if e.args else self.new_dict(self.ty(e))

    def b_bytes(self, e):
        return self.make("bytes_of", self.gather(e.args[0], ("list", INT)), ty=BYTES)


def pattern(t):
    """Where a t has native storage, for the runtime function `plain`"""
    if is_opt(t):
        return pattern(t[1])
    if is_tuple(t) and len(t) < 11:
        return f"t{len(t) - 1}" + "".join(map(pattern, t[1:]))
    if is_list(t):
        return "l" + pattern(t[1]) if plain_list(t) else "n"
    return ("d" + pattern(t[2]) if dict_kinds(t) == "OO" else "n") if head(t) == "dict" else "x"


class Slot(ast.expr):
    """A value the lowering has already put into a local; or, with `loop`, a range() of such values."""
    def __init__(self, name, const=None, loop=None, args=()):
        super().__init__()
        self.name, self.const, self.loop, self.args = name, const, loop, args


class Entry(Lower):
    """The function CPython calls: unbox, call, box."""

    def __init__(self, m, sig, alone=False):
        """alone: only when no other compiled function waits for this call to end, see rt_obj.c, resume"""
        s = f"{sig.name}() argument "
        self.setup(m, sig.name + "$entry", OBJ, 0)
        self.f.entry = "jit" if m.soft else True
        self.f.locals.pop("$line")
        bad = self.fault                             # where a failure ends
        wrong = Block("wrong", cold=True)            # an argument of another type: the caller may know what to do
        self.edges[0] = wrong if m.soft else bad
        self.edges[1] = bad
        self.line = 1
        skip = int(sig.bound is not None)            # the class
        self.rt("argc", Const(sig.name, CSTR), self.emit("nargs", [], INT), I(len(sig.params) + skip))
        self.line = 0
        if alone:
            self.cbr(self.emit("icmp", [self.rt("nested"), ZERO], BOOL, "ne"), wrong, ok := self.block("alone"))
            self.cur = ok
        if sig.bound:                                # a class below: Python does it
            self.cbr(self.emit("same", [self.emit("arg", [I(0)], OBJ), self.konst(("class", sig.cls.name))], BOOL), ok := self.block("class"), wrong)
            self.cur = ok
        vals, views = [], []
        for k, (p, t) in enumerate(sig.params, skip):
            o = self.emit("arg", [I(k)], OBJ)
            if is_buf(t):                            # held until the call is over
                x = self.local(OBJ, "b")
                views.append(x)
                r = self.rt("buf_get", o, I(ELEMS.index(t[1]) | t[2] << 8 | (p in sig.writes) << 16 | t[3] << 17), Const(f"{s}'{p}'", CSTR))
                self.store(x, r)
                vals.append(self.emit("bufval", [r], t))
            else:
                v = self.near_object(o) if (sig.name, p) in m.blind else self.unbox(o, t)
                if m.soft and "n" in pattern(t)[1:]:
                    self.cbr(self.rt("plain", o, Const(pattern(t), CSTR)), wrong, ok := self.block("typed"))
                    self.cur = ok
                vals.append(self.whole(v) if is_tuple(t) else v)
        self.line = 1
        with self.scope() if m.exact and not sig.gen and native_storage(sig.ret) else nullcontext():
            self.other = "passed"                    # (settle gives NotImplemented to Python)
            r = self.call(sig, vals)
            if not sig.gen:                          # (else generators.py puts it there)
                r = self.conv(r, sig.ret)
                self.store("$ret", self.take(self.cast(self.box(r), OBJ)))
        if m.exact and not sig.gen and native_storage(sig.ret):           # ordinary lists and dicts, now that nothing here holds them any more
            old = self.load("$ret")
            self.store("$ret", self.rt("ordinary", old, I(1)))
            self.emit("release", [old])
        self.br(self.exit)
        for b in (self.exit, bad, wrong):
            self.f.blocks.append(b)
            self.cur = b
            for x in self.owning:
                self.emit("release", [self.load(x)])
            for x in views:
                self.rt("buf_put", self.load(x))
            if b is wrong:
                self.store("$ret", self.rt("mismatch"))
            b.term = Instr("ret", [self.rt("settle", I(m.soft and m.exact))] if b is bad else [self.load("$ret")])
        self.close()

    def near_object(self, o):
        """The object o for a parameter with which nobody can tell 1 from 1.0 (blind.py)"""
        r, yes, no, end = self.result(FLOAT), self.block("float"), self.block("int", True), self.block("number")
        self.cbr(self.emit("typeis", [o, self.konst(("type", FLOAT))], BOOL, FLOAT), yes, no)
        self.cur = yes
        self.put(r, self.unbox(o, FLOAT))
        self.br(end)
        self.cur = no
        self.must(self.emit("typeis", [o, self.konst(("type", INT))], BOOL, INT))
        self.put(r, self.near(self.unbox(o, INT)))
        self.br(end)
        self.cur = end
        return self.finish_result(r)

    def whole(self, v):
        """Tests everything in the tuple, before the function starts."""
        v = self.split(v)
        return Tup([self.whole(x) if is_tuple(x.ty) else x for x in v.items], v.ty)
