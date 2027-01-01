"""CPython bytecode -> IR, for functions without native types.

CPython's own compiler has already decided what `with`, `match`, comprehensions
and exception handling mean; here each bytecode becomes the runtime call that
does it.  What is saved over interpreting: decoding, the value stack, most
reference counting, and keeping comparison results as machine booleans.

The function's variables stay in a real interpreter frame, so `locals()`,
tracebacks and `sys._getframe()` see what they expect.  Only the value stack is
turned into temporaries.
"""
import dis
import opcode

from .runtime import RT
from .ir import BOOL, INT, NONE, OBJ, Block, Const, Func, Instr

OPNAME = {v: k for k, v in opcode.opmap.items() if v < 200}
CACHES = {opcode.opmap[k]: v for k, v in opcode._inline_cache_entries.items() if k in opcode.opmap}
CO_OPTIMIZED, SUSPENDS = 1, 0x20 | 0x80 | 0x200       # generator, coroutine, async generator

NULL = Const(None, OBJ)


class Unsupported(Exception):
    pass


def I(n):
    return Const(int(n), INT)


class Ent:
    """One entry of the value stack.
    kind: o object | l the place of an exception | n a null known now | z object or null | m callable from `method` (tagged when it takes the object) | b machine boolean
    own:  the entry holds a reference; otherwise something else keeps the object alive"""
    __slots__ = ("v", "kind", "own", "home", "local")

    def __init__(self, v, kind="o", own=True, home=None, local=None):
        self.v, self.kind, self.own, self.home, self.local = v, kind, own, home, local


class Tables:
    """What compiled code refers to by number; filled in when the code is loaded."""

    def __init__(self):
        self.consts, self.cells, self.caches = {}, {}, 0

    def const(self, *recipe):
        return self.consts.setdefault(recipe, len(self.consts))

    def cell(self, name):
        return self.cells.setdefault(name, len(self.cells))


def decode(code):
    """[(offset, name, argument, offset of the next instruction)]"""
    b, out, i, ext = code.co_code, [], 0, 0
    start = None
    while i < len(b):
        op, arg = b[i], b[i + 1] | ext
        start = i if start is None else start
        if op == opcode.EXTENDED_ARG:
            ext, i = arg << 8, i + 2
            continue
        n = i + 2 + 2 * CACHES.get(op, 0)
        out.append((i, OPNAME[op], arg, n, start))
        i, ext, start = n, 0, None
    return out


JUMPS = {"JUMP_FORWARD", "JUMP_BACKWARD", "JUMP_BACKWARD_NO_INTERRUPT", "POP_JUMP_IF_TRUE", "POP_JUMP_IF_FALSE", "POP_JUMP_IF_NONE", "POP_JUMP_IF_NOT_NONE", "FOR_ITER"}
BINOPS = [n for n, _ in opcode._nb_ops]


class Lower:
    def __init__(self, code, number, tables):
        if not code.co_flags & CO_OPTIMIZED or code.co_flags & SUSPENDS:
            raise Unsupported("generator or class body")
        self.code, self.no, self.t = code, number, tables
        self.f = Func(f"fn_{number}", [], OBJ)
        self.f.argv = 0
        self.ins = decode(code)
        for _, op, _, _, _ in self.ins:
            if not hasattr(self, "x_" + op) and op not in JUMPS:
                raise Unsupported(op)
        self.names = code._varname_from_oparg
        self.nfree = code.co_nlocals + len([c for c in code.co_cellvars if c not in code.co_varnames])
        self.table = dis._parse_exception_table(code)
        self.at = {s: k for k, (_, _, _, _, s) in enumerate(self.ins)}
        self.at |= {o: k for k, (o, *_) in enumerate(self.ins)}
        leaders = {0} | {e.target for e in self.table}
        for o, op, arg, n, _ in self.ins:
            if op in JUMPS:
                leaders |= {self.target(op, arg, n), n}
        self.leaders = {self.ins[self.at[x]][0] for x in leaders if x in self.at}
        self.bb, self.todo, self.shared, self.nb, self.again = {}, [], {}, 0, False
        self.goto(0, [], first=True)
        while self.todo:
            self.block(self.todo.pop())

    def target(self, op, arg, n):
        t = n - 2 * arg if "BACKWARD" in op else n + 2 * arg
        return t + 2 if op == "FOR_ITER" else t       # past END_FOR

    # ---- emitting
    def emit(self, op, *args, ty=None, mode=None, err=None):
        d = self.f.temp(ty) if ty and ty != NONE else None
        self.b.ins.append(Instr(op, list(args), d, mode, err, -1 if self.again else self.off))
        return d

    def rt(self, name, *args, err=None):
        ts, r, raises = RT[name]
        if raises:
            self.setip()
            err = err or self.err()
        d = self.emit("rt", *args, ty=r, mode=name, err=err if raises else None)
        return self.emit("nonzero", d, ty=BOOL) if r == INT else d

    def setip(self):
        if self.ip != self.off:
            self.ip = self.off
            self.emit("setip", I(self.off))

    def new_block(self, cold=False):
        self.nb += 1
        b = Block(f"b{self.nb}", cold=cold)
        self.f.blocks.append(b)
        return b

    def term(self, op, *args):
        self.b.term = Instr(op, list(args))

    def k(self, *recipe):
        return self.emit("const", I(self.t.const(*recipe)), ty=OBJ)

    def name(self, i):
        return self.k("n", self.no, i)

    # ---- the value stack
    def slot(self, k):
        self.f.locals.setdefault(f"s{k}", OBJ)
        return f"s{k}"

    def val(self, e):
        if e.v is None:
            e.v = self.emit("load", ty=OBJ, mode=self.slot(e.home))
        if e.kind == "b":
            return self.emit("select", e.v, self.k("v", True), self.k("v", False), ty=OBJ)
        return e.v

    def push(self, v, kind="o", own=True, **kw):
        self.stack.append(Ent(v, kind, own, **kw))

    def other(self, e):
        """Another entry for the same object that relies on e's reference."""
        if e.v is not None and not isinstance(e.v, Const):
            for x in self.stack:
                if x is not e and x.v is e.v and not x.own and x.local is None and x.kind in "omzl":
                    return x

    def release(self, e):
        if not e.own or e.kind in "nb":
            return
        x = self.other(e)
        if x:
            x.own = True
        else:
            self.emit("decref", self.val(e)) if e.kind == "o" else self.rt("drop", self.val(e))

    def steal(self, e):
        """The value with a reference that the caller now owns; e is no longer on the stack."""
        v = self.val(e)
        if e.kind == "b":
            return v
        if not e.own or self.other(e):
            self.emit("incref", v) if e.kind == "o" else self.emit("incref0", v)
        return v

    def pop(self):
        return self.stack.pop()

    def take(self, n):
        """The top n entries, still on the stack (an error must find them there)."""
        return self.stack[len(self.stack) - n:]

    def done(self, n):
        es = self.take(n)
        del self.stack[len(self.stack) - n:]
        for e in es:
            self.release(e)

    def op(self, name, n, *args, before=(), push="o"):
        """Pop n objects, give them to a runtime function, push the result."""
        r = self.rt(name, *before, *(self.val(e) for e in self.take(n)), *args)
        self.done(n)
        if r is not None and push:
            self.push(r, "b" if r.ty == BOOL else push)

    # ---- control flow
    def flush(self, stack, upto):
        """Everything into its slot, owned."""
        w = []
        for k, e in enumerate(stack[:upto]):
            if e.kind == "n" or e.home == k and e.v is None or e.home == k and e.own and e.kind != "b":
                continue
            v = self.val(e)
            if not e.own and e.kind != "b":
                self.emit("incref" if e.kind == "o" else "incref0", v)
            w.append((k, v))
        for k, v in w:
            self.emit("store", v, mode=self.slot(k))

    def goto(self, off, kinds, first=False):
        off = self.ins[self.at[off]][0]
        if off not in self.bb:
            self.bb[off] = self.new_block(), kinds
            self.todo.append(off)
        b, old = self.bb[off]
        if old != kinds:
            raise Unsupported(f"stack differs at {off}: {old} {kinds}")
        return b

    def jump(self, off):
        self.flush(self.stack, len(self.stack))
        self.term("br", self.goto(off, self.kinds(self.stack)))

    def kinds(self, st):
        return ["o" if e.kind == "b" else e.kind for e in st]

    def handler(self):
        for e in self.table:
            if e.start <= self.off < e.end:
                return e

    def common(self, h, trace):
        """The tail of every error path with the same handler."""
        key = (h.target, h.depth, h.lasti, trace) if h else trace
        if key not in self.shared:
            save, self.b = self.b, self.new_block(True)
            self.shared[key] = self.b
            if trace:
                c, on, rest = self.rt("error"), self.new_block(True), self.new_block(True)
                self.term("cbr", c, on, rest)
                self.b = on
                n = h.depth if h else 0
                self.hand([Ent(None, e.kind, True, home=i) if e.kind != "n" else Ent(NULL, "n", False) for i, e in enumerate(self.stack[:n])], n, 0)
                self.b = rest
            if h:
                d = h.depth
                if h.lasti:
                    self.emit("store", self.rt("lasti"), mode=self.slot(d))
                    d += 1
                self.emit("store", self.rt("catch"), mode=self.slot(d))
                self.term("br", self.goto(h.target, self.kinds(self.stack[:h.depth]) + ["l"] * h.lasti + ["o"]))
            else:
                self.rt("leave")
                self.term("reterr")
            self.b = save
        elif h:
            self.goto(h.target, self.kinds(self.stack[:h.depth]) + ["l"] * h.lasti + ["o"])
        return self.shared[key]

    def err(self, trace=True, extra=()):
        """Where an instruction goes when it fails with the stack as it is now."""
        h = self.handler()
        depth = h.depth if h else 0
        tail = self.common(h, trace)
        save, saved = self.b, [(e, e.v) for e in self.stack]
        self.b = Block("x", cold=True)
        self.flush(self.stack, depth)
        for e in self.stack[depth:]:
            if e.own and e.kind not in "nb":
                self.emit("decref", self.val(e)) if e.kind == "o" else self.rt("drop", self.val(e))
        for v in extra:
            self.emit("decref", v)
        b, self.b = self.b, save
        for e, v in saved:
            e.v = v
        if not b.ins:
            return tail
        self.nb += 1
        b.name = f"b{self.nb}"
        b.term = Instr("br", [tail])
        self.f.blocks.append(b)
        return b

    def watch(self, at, n=0):
        """As err(), for a call (n entries are its operands) and a place where signals are handled: when someone has begun to watch the program,
        the interpreter does the rest of the function, from the instruction at `at`."""
        normal, save, saved = self.err(), self.b, [(e, e.v) for e in self.stack]
        kept = len(self.stack) - n
        es = self.stack[:kept] + [e for e in self.stack[kept:] if e.own and e.kind not in "nb"]
        self.b = first = self.new_block(True)
        c, on = self.rt("handed"), self.new_block(True)
        self.term("cbr", c, on, normal)
        self.b = on
        self.hand(es, kept, at)
        self.b = save
        for e, v in saved:
            e.v = v
        return first

    def hand(self, es, kept, at):
        """The interpreter goes on with this value stack; what comes after `kept` are operands, to be released."""
        if len(es) > 40:
            raise Unsupported("a very deep stack")
        what = [6 if k >= kept else e.own | (e.kind == "m") << 1 | (e.kind == "l") << 2 for k, e in enumerate(es)]
        what = [sum(w << 3 * k for k, w in enumerate(x)) for x in (what[:20], what[20:])]
        self.f.argv = max(self.f.argv, len(es))
        self.term("ret", self.rt("resume", tuple(self.val(e) for e in es), *map(I, what), I(at // 2)))

    def block(self, off):
        self.b, kinds = self.bb[off]
        self.stack = [Ent(None, k, k != "n", home=i) if k != "n" else Ent(NULL, "n", False) for i, k in enumerate(kinds)]
        self.ip, self.again = None, False
        k = self.at[off]
        while True:
            self.off, op, arg, nxt, self.start = self.ins[k]
            self.next = nxt
            if op in JUMPS:
                self.jumping(op, arg, nxt)
            else:
                getattr(self, "x_" + op)(arg)
            if self.b.term:
                return
            k += 1
            if nxt in self.leaders or self.ins[k][0] in self.leaders:
                return self.jump(nxt)

    def jumping(self, op, arg, nxt):
        t = self.target(op, arg, nxt)
        if op == "JUMP_BACKWARD":
            self.setip()
            self.emit("poll", err=self.watch(self.start))
        if op.startswith("JUMP"):
            return self.jump(t)
        if op == "FOR_ITER":
            v = self.rt("next", self.val(self.stack[-1]))
            self.flush(self.stack, len(self.stack))
            kinds = self.kinds(self.stack)
            self.emit("store", v, mode=self.slot(len(self.stack)))
            self.term("cbr", self.emit("isnull", v, ty=BOOL), self.goto(t, kinds), self.goto(nxt, kinds + ["o"]))
            return
        e = self.pop()
        if op.endswith("NONE"):
            c = self.emit("same", self.val(e), self.k("v", None), ty=BOOL)
            yes = op == "POP_JUMP_IF_NONE"
        else:
            c = e.v if e.kind == "b" else self.emit("same", self.val(e), self.k("v", True), ty=BOOL)
            yes = op == "POP_JUMP_IF_TRUE"
        self.release(e)
        self.flush(self.stack, len(self.stack))
        kinds = self.kinds(self.stack)
        a, b = self.goto(t, kinds), self.goto(nxt, kinds)
        self.term("cbr", c, a if yes else b, b if yes else a)

    # ---- instructions
    def nothing(self, a):
        pass

    x_NOP = x_NOT_TAKEN = x_CACHE = nothing

    def x_RESUME(self, a):
        self.setip()
        self.emit("poll", err=self.watch(self.next))

    def x_LOAD_CONST(self, a):
        self.push(self.k("c", self.no, a), own=False)

    def x_LOAD_SMALL_INT(self, a):
        self.push(self.k("i", a), own=False)

    def x_LOAD_COMMON_CONSTANT(self, a):
        self.push(self.k("common", a), own=False)

    def x_LOAD_FAST(self, a):
        v = self.emit("getlocal", I(a), ty=OBJ)
        self.emit("incref", v)
        self.push(v)

    def x_LOAD_FAST_BORROW(self, a):
        self.push(self.emit("getlocal", I(a), ty=OBJ), own=False, local=a)

    def x_LOAD_FAST_CHECK(self, a):
        v = self.emit("getlocal", I(a), ty=OBJ)
        self.missing(v, a)
        self.emit("incref", v)
        self.push(v)

    def missing(self, v, a):
        self.setip()
        c = self.emit("isnull", v, ty=BOOL)
        bad, ok = self.new_block(True), self.new_block()
        e = self.err()
        self.term("cbr", c, bad, ok)
        self.b = bad
        self.rt("unbound", self.k("l", self.no, a))
        self.term("br", e)
        self.b = ok

    def x_LOAD_FAST_AND_CLEAR(self, a):
        self.push(self.emit("takelocal", I(a), ty=OBJ), "z")

    def x_STORE_FAST(self, a):
        e = self.pop()
        self.emit("setlocal", I(a), self.steal(e), mode="null" if e.kind in "zn" else None)

    def x_DELETE_FAST(self, a):
        self.missing(self.emit("getlocal", I(a), ty=OBJ), a)
        self.emit("setlocal", I(a), NULL, mode="null")

    def x_LOAD_FAST_LOAD_FAST(self, a):
        self.x_LOAD_FAST(a >> 4)
        self.x_LOAD_FAST(a & 15)

    def x_LOAD_FAST_BORROW_LOAD_FAST_BORROW(self, a):
        self.x_LOAD_FAST_BORROW(a >> 4)
        self.x_LOAD_FAST_BORROW(a & 15)

    def x_STORE_FAST_LOAD_FAST(self, a):
        self.x_STORE_FAST(a >> 4)
        self.x_LOAD_FAST(a & 15)

    def x_STORE_FAST_STORE_FAST(self, a):
        self.x_STORE_FAST(a >> 4)
        self.x_STORE_FAST(a & 15)

    def x_MAKE_CELL(self, a):
        v = self.emit("getlocal", I(a), ty=OBJ)
        c = self.rt("cell_new", v)
        self.emit("setlocal", I(a), c)

    def x_COPY_FREE_VARS(self, a):
        self.rt("copy_free")

    def cell(self, a):
        return self.emit("getlocal", I(a), ty=OBJ), self.k("l", self.no, a), I(a >= self.nfree)

    def x_LOAD_DEREF(self, a):
        self.push(self.rt("cell_load", *self.cell(a)))

    def x_STORE_DEREF(self, a):
        e = self.stack[-1]
        self.rt("cell_store", self.cell(a)[0], NULL if e.kind == "n" else self.val(e))
        self.done(1)

    def x_DELETE_DEREF(self, a):
        self.rt("cell_del", *self.cell(a))

    def x_LOAD_GLOBAL(self, a):
        n = self.code.co_names[a >> 1]
        self.setip()
        self.push(self.emit("global", I(self.t.cell(n)), self.name(a >> 1), ty=OBJ, err=self.err()))
        if a & 1:
            self.x_PUSH_NULL(0)

    def x_STORE_GLOBAL(self, a):
        self.rt("set_global", self.name(a), self.val(self.stack[-1]))
        self.done(1)

    def x_DELETE_GLOBAL(self, a):
        self.rt("del_global", self.name(a))

    def x_LOAD_FROM_DICT_OR_GLOBALS(self, a):
        self.op("dict_or_global", 1, self.name(a))

    def x_LOAD_FROM_DICT_OR_DEREF(self, a):
        c, n, _ = self.cell(a)
        self.op("dict_or_cell", 1, c, n)

    def cache(self):
        self.t.caches += 1
        return I(self.t.caches - 1)

    def x_LOAD_ATTR(self, a):
        if not a & 1:
            return self.op("getattr", 1, self.name(a >> 1), before=[self.cache()])
        o = self.stack[-1]
        m = self.rt("method", self.cache(), self.val(o), self.name(a >> 1))
        self.stack.insert(-1, Ent(m, "m"))
        o.home = None

    def x_LOAD_SUPER_ATTR(self, a):
        f, c, s = self.take(3)
        r = self.rt("super", self.val(f), self.val(c), self.val(s), self.name(a >> 2), I(a & 1), I(a >> 1 & 1))
        if a & 1:
            del self.stack[-3:]
            self.release(f)
            self.release(c)
            s.home = None
            self.stack += [Ent(r, "m"), s]
        else:
            self.done(3)
            self.push(r)

    def x_STORE_ATTR(self, a):
        v, o = self.take(2)
        self.rt("setattr", self.cache(), self.val(o), self.name(a), self.val(v))
        self.done(2)

    def x_DELETE_ATTR(self, a):
        self.op("delattr", 1, self.name(a))

    def x_PUSH_NULL(self, a):
        self.push(NULL, "n", False)

    def x_POP_TOP(self, a):
        self.release(self.pop())

    x_POP_ITER = x_POP_TOP

    def x_COPY(self, a):
        e = self.stack[-a]
        if e.kind == "b":
            return self.push(e.v, "b", False)
        self.val(e)
        self.push(e.v, e.kind, False, local=e.local)

    def x_SWAP(self, a):
        s = self.stack
        s[-1], s[-a] = s[-a], s[-1]
        for e in (s[-1], s[-a]):
            if e.home is not None:
                self.val(e)
                e.home = None

    # operators
    def x_BINARY_OP(self, a):
        n = BINOPS[a]
        if n == "NB_SUBSCR":
            return self.op("getitem", 2)
        x, y = self.take(2)
        k = self.at[self.off] + 1
        if a in (0, 13) and x.local is not None and x.local >= 0 and k < len(self.ins) and self.ins[k][1] == "STORE_FAST" and self.ins[k][2] == x.local and self.ins[k][0] not in self.leaders:
            r = self.rt("concat", I(x.local), I(a == 13), self.val(x), self.val(y))
            self.done(2)
            return self.push(r)
        self.op(f"op{a}" if a < 13 else f"iop{a - 13}", 2)

    def x_UNARY_NEGATIVE(self, a):
        self.op("unary", 1, before=[I(0)])

    def x_UNARY_INVERT(self, a):
        self.op("unary", 1, before=[I(2)])

    def x_UNARY_NOT(self, a):
        e = self.pop()
        c = e.v if e.kind == "b" else self.emit("same", self.val(e), self.k("v", True), ty=BOOL)
        self.release(e)
        self.push(self.emit("bnot", c, ty=BOOL), "b", False)

    def x_TO_BOOL(self, a):
        if self.stack[-1].kind != "b":
            self.op("truth", 1)

    def x_COMPARE_OP(self, a):
        self.op(f"test{a >> 5}", 2) if a & 16 else self.op("compare", 2, before=[I(a >> 5)])

    def negate(self, a):
        if a:
            e = self.stack[-1]
            e.v = self.emit("bnot", e.v, ty=BOOL)

    def x_CONTAINS_OP(self, a):
        self.op("contains", 2)
        self.negate(a)

    def x_IS_OP(self, a):
        x, y = self.take(2)
        r = self.emit("same", self.val(x), self.val(y), ty=BOOL)
        self.done(2)
        self.push(r, "b", False)
        self.negate(a)

    def x_BINARY_SLICE(self, a):
        self.op("get_slice", 3)

    def x_STORE_SLICE(self, a):
        v, c, i, j = map(self.val, self.take(4))
        self.rt("set_slice", c, i, j, v)
        self.done(4)

    def x_BUILD_SLICE(self, a):
        self.op("slice", a, *([NULL] if a == 2 else []))

    def x_STORE_SUBSCR(self, a):
        v, c, i = map(self.val, self.take(3))
        self.rt("setitem", c, i, v)
        self.done(3)

    def x_DELETE_SUBSCR(self, a):
        self.op("delitem", 2)

    def x_GET_LEN(self, a):
        self.push(self.rt("len", self.val(self.stack[-1])))

    # containers
    def array(self, n):
        self.f.argv = max(self.f.argv, n)
        return tuple(self.val(e) for e in self.take(n))

    def build(self, name, n):
        r = self.rt(name, self.array(n))
        self.done(n)
        self.push(r)

    def x_BUILD_TUPLE(self, a):
        self.build("tuple", a)

    def x_BUILD_LIST(self, a):
        self.build("list", a)

    def x_BUILD_SET(self, a):
        self.build("set", a)

    def x_BUILD_STRING(self, a):
        self.build("join", a)

    def x_BUILD_MAP(self, a):
        self.build("dict", 2 * a)

    def into(self, name, a, n=1):
        self.rt(name, self.val(self.stack[-a - n]), *map(self.val, self.take(n)))
        self.done(n)

    def x_LIST_APPEND(self, a):
        self.into("list_append", a)

    def x_SET_ADD(self, a):
        self.into("set_add", a)

    def x_MAP_ADD(self, a):
        self.into("dict_set", a, 2)

    def x_LIST_EXTEND(self, a):
        self.into("list_extend", a)

    def x_SET_UPDATE(self, a):
        self.into("set_update", a)

    def x_DICT_UPDATE(self, a):
        self.into("dict_update", a)

    def x_DICT_MERGE(self, a):
        s = self.stack
        self.rt("kw_merge", self.val(s[-a - 1]), self.val(s[-1]), self.val(s[-a - 4]))
        self.done(1)

    def x_CALL_INTRINSIC_1(self, a):
        if a == 5:
            self.op("unary", 1, before=[I(1)])
        elif a == 6:
            self.op("list_to_tuple", 1)
        else:
            raise Unsupported(f"intrinsic {a}")

    def x_CONVERT_VALUE(self, a):
        self.op("convert", 1, I(a))

    def x_FORMAT_SIMPLE(self, a):
        self.op("format", 1, NULL)

    def x_FORMAT_WITH_SPEC(self, a):
        self.op("format", 2)

    def x_GET_ITER(self, a):
        self.op("iter", 1)

    def x_END_FOR(self, a):
        self.x_POP_TOP(a)

    def unpacked(self, n):
        vs = [self.emit("out", I(k), ty=OBJ) for k in range(n)]
        self.done(1)
        for v in reversed(vs):
            self.push(v)

    def x_UNPACK_SEQUENCE(self, a):
        self.f.argv = max(self.f.argv, a)
        self.rt("unpack", I(a), self.val(self.stack[-1]))
        self.unpacked(a)

    def x_UNPACK_EX(self, a):
        n = (a & 255) + 1 + (a >> 8)
        self.f.argv = max(self.f.argv, n)
        self.rt("unpack_ex", I(a & 255), I(a >> 8), self.val(self.stack[-1]))
        self.unpacked(n)

    # calls
    def x_CALL(self, a, kw=NULL):
        n = a + 2 + (kw is not NULL)
        f, s = self.stack[-n], self.stack[1 - n]
        args = tuple(self.val(e) for e in self.stack[len(self.stack) - n + 2:][:a])
        if s.kind == "n":
            f = self.val(f)
            self.setip()
            r = self.rt("call", (f, *args), kw, err=self.watch(self.next, n))
        elif f.kind == "m":
            f, s = self.val(f), self.val(s)
            self.setip()
            r = self.rt("mcall", (f, s, *args), kw, err=self.watch(self.next, n))
        else:
            raise Unsupported("call with an unknown receiver")
        self.f.argv = max(self.f.argv, n)
        self.done(n)
        self.push(r)

    def x_CALL_KW(self, a):
        self.x_CALL(a, self.val(self.stack[-1]))

    def x_CALL_FUNCTION_EX(self, a):
        f, _, args, kw = self.take(4)
        f, args, kw = self.val(f), self.val(args), self.val(kw)
        self.setip()
        r = self.rt("call_ex", f, args, kw, err=self.watch(self.next, 4))
        self.done(4)
        self.push(r)

    def x_MAKE_FUNCTION(self, a):
        self.op("function", 1)

    def x_SET_FUNCTION_ATTRIBUTE(self, a):
        v, f = self.take(2)
        self.rt("func_attr", self.val(v), self.val(f), I(a))
        self.stack.remove(v)
        self.release(v)
        f.home = None

    def x_LOAD_BUILD_CLASS(self, a):
        self.push(self.rt("build_class"))

    def x_IMPORT_NAME(self, a):
        level, names = map(self.val, self.take(2))
        r = self.rt("import", self.name(a), names, level)
        self.done(2)
        self.push(r)

    def x_IMPORT_FROM(self, a):
        self.push(self.rt("import_from", self.val(self.stack[-1]), self.name(a)))

    # leaving, exceptions
    def x_RETURN_VALUE(self, a):
        self.setip()
        v = self.steal(self.pop())
        self.rt("leave")
        self.term("ret", v)

    def x_RAISE_VARARGS(self, a):
        vs = [self.val(e) for e in self.take(a)]
        self.setip()
        e = self.err()
        again = None
        if a == 0:
            self.rt("look", err=self.watch(self.start))
            again = self.err(trace=False)
        r = self.rt("raise_exc", *vs, *[NULL] * (2 - a))
        self.term("cbr", r, again, e) if again else self.term("br", e)

    def x_RERAISE(self, a):
        self.setip()
        self.rt("look", err=self.watch(self.start))
        e = self.pop()
        self.rt("reraise", self.val(e))
        self.again = True                              # the place of the exception stays that of the first time
        if a:
            self.rt("setlasti", self.val(self.stack[-a]))
        self.release(e)
        self.term("br", self.err(trace=False))

    def x_PUSH_EXC_INFO(self, a):
        e = self.stack[-1]
        old = self.rt("handle", self.val(e))
        e.home = None
        self.stack.insert(-1, Ent(old))

    def x_POP_EXCEPT(self, a):
        self.rt("unhandle", self.val(self.stack[-1]))
        self.done(1)

    def x_CHECK_EXC_MATCH(self, a):
        e, t = self.take(2)
        r = self.rt("match", self.val(e), self.val(t))
        self.done(1)
        self.push(r, "b", False)

    def x_LOAD_SPECIAL(self, a):
        if a > 1:
            raise Unsupported("async with")
        self.op("special", 1, self.k("v", ("__enter__", "__exit__")[a]), I(a))
        self.x_PUSH_NULL(0)

    def x_WITH_EXCEPT_START(self, a):
        s = self.stack
        self.push(self.rt("exit_error", self.val(s[-5]), self.val(s[-1]), err=self.watch(self.next)))

    # match
    def x_MATCH_MAPPING(self, a, seq=0):
        self.push(self.rt("has_flag", self.val(self.stack[-1]), I(seq)), "b", False)

    def x_MATCH_SEQUENCE(self, a):
        self.x_MATCH_MAPPING(a, 1)

    def x_MATCH_CLASS(self, a):
        o, t, names = map(self.val, self.take(3))
        r = self.rt("match_class", o, t, I(a), names)
        self.done(3)
        self.push(r)

    def x_MATCH_KEYS(self, a):
        self.push(self.rt("match_keys", *map(self.val, self.take(2))))
