"""IR -> LLVM IR (text) -> machine code, in this process, through llvmlite."""
from io import open  # (a program may have put something else in builtins)
import os
import platform
import threading
import re

from .ir import ARRAY, BOOL, BYTES, CHAR, ENT, EXC, FLOAT, INT, NONE, OBJ, RT, STR, CSTR, VRT, Block, Const, ELEM, LIMITS, head, is_buf, is_opt, is_ref, plain_list, stored
from .llvm import ll
from .stack import BIAS

TY = {INT: "i64", CHAR: "i64", FLOAT: "double", BOOL: "i1", NONE: "void"}
BIN = dict(fadd="fadd", fsub="fsub", fmul="fmul", fdiv="fdiv", iand="and", ior="or", ixor="xor", band="and", bor="or", bxor="xor")
OVF = dict(iadd="sadd", isub="ssub", imul="smul")
ICMP = dict(lt="slt", le="sle", eq="eq", ne="ne", gt="sgt", ge="sge", ult="ult")
FCMP = dict(lt="olt", le="ole", eq="oeq", ne="une", gt="ogt", ge="oge")
OFF_N = 16                                            # where the length is in lists, tuples, dicts, str and bytes; the other places depend on the kind of list
TAGS = ["refcnt", "len", "cap", "data", "int", "float", "bool", "ref", "buf", "type", "str", "fint", "ffloat", "fbool", "fref", "entry", "dict", "tuple", "cell", "number"]


def ty(t):
    if is_buf(t):                                    # address, lengths, distances between items (counted in items)
        return f"{{ ptr, [{t[2]} x i64], [{t[2]} x i64] }}"
    if head(t) == "rec":                             # results of a call, after the error flag
        return res(t, True)
    return TY.get(t, "ptr") if type(t) is str else "ptr"


def mortal(t):
    """Is an object of this type certainly not one of those that live forever (and whose count must stay)?"""
    return not (t in (STR, BYTES, OBJ) or is_opt(t))


def res(t, raises):
    """Functions that can raise return an error flag next to their value."""
    return ("i64" if t == NONE else f"{{ i64, {', '.join(map(mem, t[1:])) if head(t) == 'rec' else mem(t)} }}") if raises else ty(t)


def mem(t):
    return "i8" if t == BOOL else ty(t)


def cells(t):
    """How many words a value of type t needs"""
    return 1 + 2 * t[2] if is_buf(t) else 1


def const(c):
    if c.v is None:
        return "zeroinitializer" if is_buf(c.ty) else "null"
    if c.ty == FLOAT:
        import struct
        return f"0x{struct.unpack('<Q', struct.pack('<d', c.v))[0]:016X}"
    return str(c.v).lower() if c.ty == BOOL else str(c.v)


class Emit:
    def __init__(self, funcs, strings):
        self.funcs, self.strings, self.drops = funcs, strings, {}

    def recursive(self, f):
        """f, and if it is small and calls itself, copies that call each other in turn: the inliner then unrolls the recursion."""
        n = sum(len(b.ins) for b in f.blocks if not b.cold)
        k = sum(i.op == "call" and i.mode == f.name for b in f.blocks for i in b.ins)
        copies = 0 if f.entry or not 0 < k <= 2 or n > 80 else 2 if n < 40 else 1
        return [self.func(f, c, (c + 1) % (copies + 1)) for c in range(copies + 1)]

    def func(self, f, copy=0, next_=0):
        """copy: which copy of a recursive function this is; next_: the one it calls instead of itself"""
        self.copy, self.next = copy, next_
        self.f, self.out, self.n, self.colds, self.raises = f, [], 0, [], {}
        self.room = []                               # the `cells`
        self.places = {}                             # number -> fields, of the objects on the stack
        self.shared = []                             # room for what the threads get: [(name, how much)]
        self.most = 0                                # objects given to a runtime function in an array
        w = self.w
        ps = ", ".join(f"{ty(t)} %in.{k}" for k, (_, t) in enumerate(f.params))
        if f.entry:
            w(f"define ptr @fp_{f.name.replace('$', '_').replace('.', '_')}({'' if f.entry == 'jit' else 'ptr %self, '}ptr %args, i64 %nargs) #0 {{")
        else:
            w(f"define internal {res(f.ret, True)} @fp_{f.name}{f'$r{copy}' if copy else ''}({ps}) #{3 if f.maybe else 0} {{")
        w("start:")
        w("")
        array = len(self.out) - 1
        for x, t in f.locals.items():
            w(f"  %{self.q('v_' + x)} = alloca {ty(t)}")
        for k, t in enumerate(["i64", *map(mem, self.parts())] if self.parts() else ()):
            w(f"  %ret.{k} = alloca {t}")
        for k, (x, t) in enumerate(f.params):
            w(f"  store {ty(t)} %in.{k}, ptr %{self.q('v_' + x)}")
        w(f"  br label %{f.blocks[0].name}")
        for b in f.blocks:
            w(f"{b.name}:")
            self.rare = b.cold
            for i in [*b.ins, b.term]:
                getattr(self, "o_" + i.op, self.generic)(i)
        if self.parts():
            self.way_out()
        self.out[array] = "\n".join([f"  %array = alloca [{self.most} x ptr]"] * (self.most > 0) + [f"  %cells{n} = alloca [{k} x i64]" for n, k in self.room] + [f"  %cells_{x} = alloca [{k} x i64]" for x, k in self.shared] + [f"  %place{n} = alloca [{k + 2} x i64], align 16" for n, k in self.places.items()])
        self.out += self.colds
        w("}")
        return "\n".join(self.out)

    def q(self, x):
        return f'"{x}"' if not x.isidentifier() or not x.isascii() else x

    def w(self, s):
        self.out.append(s)

    def new(self, code):
        self.n += 1
        self.w(f"  %x{self.n} = {code}")
        return f"%x{self.n}"

    def v(self, a):
        if isinstance(a, Const):
            if a.ty == CSTR:
                return "@str" + str(self.strings.setdefault(a.v, len(self.strings)))
            return const(a)
        return f"%t{a.n}"

    def tv(self, a):
        return f"{ty(a.ty)} {self.v(a)}"

    def set(self, i, code):
        self.w(f"  %t{i.dst.n} = {code}")

    def fail(self, cond, i, raise_=None):
        """If cond (an i1): set the exception and go to the error block (none: it was shown not to happen)."""
        if i.err is None:
            return
        self.n += 1
        ok = f"k{self.n}"
        if raise_ and not self.f.quiet:
            bad = self.raises.get((raise_, i.err.name))      # one block per kind of error and line
            if bad is None:
                bad = self.raises[raise_, i.err.name] = f"c{self.n}"
                self.colds += [f"{bad}:", f"  call void @rt_raise(i64 {EXC.index(raise_[0])}, ptr {self.v(Const(raise_[1], CSTR))}) #1", f"  br label %{i.err.name}"]
        else:
            bad = i.err.name
        self.w(f"  br i1 {cond}, label %{bad}, label %{ok}, !prof !1")
        self.w(f"{ok}:")

    def tag(self, name):
        return f"!tbaa !{10 + 2 * TAGS.index(name)}"

    def field(self, l, off, t, tag):
        return self.new(f"load {t}, ptr {self.new(f'getelementptr i8, ptr {l}, i64 {off}')}, {self.tag(tag)}")

    # ---- instructions
    def generic(self, i):
        self.set(i, f"{BIN[i.op]} {self.tv(i.args[0])}, {self.v(i.args[1])}")

    def o_load(self, i):
        self.set(i, f"load {ty(i.dst.ty)}, ptr %{self.q('v_' + i.mode)}")

    def o_store(self, i):
        self.w(f"  store {self.tv(i.args[0])}, ptr %{self.q('v_' + i.mode)}")

    def o_copy(self, i):
        self.set(i, f"select i1 true, {self.tv(i.args[0])}, {self.tv(i.args[0])}")

    def arith(self, i):
        a, b = map(self.v, i.args)
        if i.mode != "trap":
            self.set(i, f"{i.op[1:]}{' nsw' if i.mode == 'nowrap' else ''} i64 {a}, {b}")
            return
        r = self.new(f"call {{ i64, i1 }} @llvm.{OVF[i.op]}.with.overflow.i64(i64 {a}, i64 {b})")
        self.fail(self.new(f"extractvalue {{ i64, i1 }} {r}, 1"), i, ("OverflowError", "native int overflow"))
        self.set(i, f"extractvalue {{ i64, i1 }} {r}, 0")

    o_iadd = o_isub = o_imul = arith

    def divide(self, i):
        a, b = map(self.v, i.args)
        if i.mode == "trap":
            self.fail(self.new(f"icmp eq i64 {b}, 0"), i, ("ZeroDivisionError", "division by zero"))
            if i.op == "idiv":
                x = self.new(f"and i1 {self.new(f'icmp eq i64 {a}, {-2**63}')}, {self.new(f'icmp eq i64 {b}, -1')}")
                self.fail(x, i, ("OverflowError", "native int overflow"))
            else:                                    # srem of the least int by -1 is undefined; the answer for -1 is 0, as for 1
                b = self.new(f"select i1 {self.new(f'icmp eq i64 {b}, -1')}, i64 1, i64 {b}")
        r = self.new(f"srem i64 {a}, {b}")
        off = self.new(f"icmp slt i64 {self.new(f'xor i64 {r}, {b}')}, 0")
        off = self.new(f"and i1 {off}, {self.new(f'icmp ne i64 {r}, 0')}")
        if i.op == "imod":
            self.set(i, f"add i64 {r}, {self.new(f'select i1 {off}, i64 {b}, i64 0')}")
        else:
            q = self.new(f"sdiv i64 {a}, {b}")
            self.set(i, f"add i64 {q}, {self.new(f'sext i1 {off} to i64')}")

    o_idiv = o_imod = divide

    def o_ishl(self, i):
        a, b = map(self.v, i.args)
        self.set(i, f"shl i64 {a}, {b}")
        if i.mode == "trap":
            r = f"%t{i.dst.n}"
            self.fail(self.new(f"icmp ne i64 {self.new(f'ashr i64 {r}, {b}')}, {a}"), i, ("OverflowError", "native int overflow"))

    def o_ishr(self, i):
        self.set(i, f"ashr i64 {self.v(i.args[0])}, {self.v(i.args[1])}")

    def o_fneg(self, i):
        self.set(i, f"fneg double {self.v(i.args[0])}")

    def o_fabs(self, i):
        self.set(i, f"call double @llvm.{dict(fabs='fabs', fsqrt='sqrt')[i.op]}.f64(double {self.v(i.args[0])})")

    o_fsqrt = o_fabs

    def o_icmp(self, i):
        self.set(i, f"icmp {ICMP[i.mode]} i64 {self.v(i.args[0])}, {self.v(i.args[1])}")

    def o_fcmp(self, i):
        self.set(i, f"fcmp {FCMP[i.mode]} double {self.v(i.args[0])}, {self.v(i.args[1])}")

    def o_bnot(self, i):
        self.set(i, f"xor i1 {self.v(i.args[0])}, true")

    def o_select(self, i):
        self.set(i, f"select {self.tv(i.args[0])}, {self.tv(i.args[1])}, {self.tv(i.args[2])}")

    def o_i2f(self, i):
        self.set(i, f"sitofp i64 {self.v(i.args[0])} to double")

    def o_f2i(self, i):
        self.set(i, f"fptosi double {self.v(i.args[0])} to i64")

    def o_b2i(self, i):
        self.set(i, f"zext i1 {self.v(i.args[0])} to i64")

    def o_rangelen(self, i):
        lo, hi, st = map(self.v, i.args)
        n = self.new
        up = n(f"icmp sgt i64 {st}, 0")
        a, b = n(f"select i1 {up}, i64 {lo}, i64 {hi}"), n(f"select i1 {up}, i64 {hi}, i64 {lo}")
        s = n(f"select i1 {up}, i64 {st}, i64 {n(f'sub i64 0, {st}')}")
        q = n(f"udiv i64 {n(f'sub i64 {n(f'sub i64 {b}, {a}')}, 1')}, {s}")
        self.set(i, f"select i1 {n(f'icmp slt i64 {a}, {b}')}, i64 {n(f'add i64 {q}, 1')}, i64 0")

    # ---- lists
    def o_llen(self, i):
        l = self.v(i.args[0])
        if i.mode == "null":                         # read a length of 0 from a static dummy
            l = self.new(f"select i1 {self.new(f'icmp eq ptr {l}, null')}, ptr @empty, ptr {l}")
        self.set(i, f"load i64, ptr {self.new(f'getelementptr i8, ptr {l}, i64 {OFF_N}')}, {self.tag('len')}")

    def o_lcap(self, i):
        self.set(i, f"load i64, ptr {self.new(f'getelementptr i8, ptr {self.v(i.args[0])}, i64 {32 if plain_list(i.args[0].ty) else 24}')}, {self.tag('cap')}")

    def o_lsetlen(self, i):
        self.w(f"  store i64 {self.v(i.args[1])}, ptr {self.new(f'getelementptr i8, ptr {self.v(i.args[0])}, i64 {OFF_N}')}, {self.tag('len')}")

    def slot(self, i):
        t = stored(i.args[0].ty[1])
        d = self.field(self.v(i.args[0]), 24 if plain_list(i.args[0].ty) else 32, "ptr", "data")
        return t, self.new(f"getelementptr inbounds {mem(t)}, ptr {d}, i64 {self.v(i.args[1])}"), self.tag("ref" if is_ref(t) else t)

    def o_lget(self, i):
        t, p, tag = self.slot(i)
        if t == BOOL:
            self.set(i, f"trunc i8 {self.new(f'load i8, ptr {p}, {tag}')} to i1")
        else:
            self.set(i, f"load {mem(t)}, ptr {p}, {tag}")

    def o_lset(self, i):
        t, p, tag = self.slot(i)
        v = self.v(i.args[2])
        if t == BOOL:
            v = self.new(f"zext i1 {v} to i8")
        self.w(f"  store {mem(t)} {v}, ptr {p}, {tag}")

    def element(self, i):
        t = ELEM[ARRAY[i.args[0].ty[1]]][1]
        return t, self.new(f"getelementptr inbounds {t}, ptr {self.field(self.v(i.args[0]), 24, 'ptr', 'data')}, i64 {self.v(i.args[1])}")

    def o_aget(self, i):
        t, p = self.element(i)
        self.widen(i, ARRAY[i.args[0].ty[1]], t, self.new(f"load {t}, ptr {p}, {self.tag('buf')}"))

    def o_aset(self, i):
        t, p = self.element(i)
        self.w(f"  store {t} {self.narrow(ARRAY[i.args[0].ty[1]], t, self.v(i.args[2]))}, ptr {p}, {self.tag('buf')}")

    def widen(self, i, e, t, v):
        self.set(i, f"icmp ne i8 {v}, 0" if e == "bool" else f"fpext float {v} to double" if e == "f32" else f"bitcast {t} {v} to {t}" if t in ("i64", "double")
                 else f"{'zext' if e[0] == 'u' else 'sext'} {t} {v} to i64")

    def narrow(self, e, t, v):
        return v if t in ("i64", "double") else self.new(f"zext i1 {v} to i8" if e == "bool" else f"fptrunc double {v} to float" if e == "f32" else f"trunc i64 {v} to {t}")

    def o_index(self, i):
        a, n = map(self.v, i.args)
        w = self.new(f"add i64 {a}, {n}")
        self.set(i, f"select i1 {self.new(f'icmp slt i64 {a}, 0')}, i64 {w}, i64 {a}")
        self.fail(self.new(f"icmp uge i64 %t{i.dst.n}, {n}"), i, ("IndexError", {"buf": "buffer index", "string": "string index", "bytes": "index", "tuple": "tuple index", "pop": "pop index", "array": "array index", "array assignment": "array assignment index", "list assignment": "list assignment index"}.get(i.mode, "list index") + " out of range"))

    # ---- buffers: views of memory that belongs to others, so nothing is known about alignment or overlap
    def side(self, b, k, d):
        return self.new(f"extractvalue {self.tv(b)}, {k}, {d}")

    def o_blen(self, i):
        self.set(i, f"extractvalue {self.tv(i.args[0])}, 1, {i.mode}")

    def at(self, i):
        b, (_, _, nd, strided) = i.args[0], i.args[0].ty
        o = None
        for k, x in enumerate(map(self.v, i.args[1:1 + nd])):
            if strided:
                x = self.new(f"mul nsw i64 {x}, {self.side(b, 2, k)}")
            elif o:
                o = self.new(f"mul nsw i64 {o}, {self.side(b, 1, k)}")
            o = self.new(f"add nsw i64 {o}, {x}") if o else x
        return self.new(f"getelementptr inbounds {ELEM[b.ty[1]][1]}, ptr {self.new(f'extractvalue {self.tv(b)}, 0')}, i64 {o}")

    def o_bget(self, i):
        e = i.args[0].ty[1]
        t = ELEM[e][1]
        p = self.at(i)
        self.widen(i, e, t, self.new(f"load {t}, ptr {p}, align 1, {self.tag('buf')}"))

    def o_bset(self, i):
        e, v = i.args[0].ty[1], self.v(i.args[-1])
        t = ELEM[e][1]
        p = self.at(i)
        self.w(f"  store {t} {self.narrow(e, t, v)}, ptr {p}, align 1, {self.tag('buf')}")

    def o_bslice(self, i):
        b, lo, n = i.args
        t = ty(b.ty)
        o = self.new(f"mul nsw i64 {self.v(lo)}, {self.side(b, 2, 0)}") if b.ty[3] else self.v(lo)
        p = self.new(f"getelementptr inbounds {ELEM[b.ty[1]][1]}, ptr {self.new(f'extractvalue {self.tv(b)}, 0')}, i64 {o}")
        r = self.new(f"insertvalue {self.tv(b)}, ptr {p}, 0")
        self.set(i, f"insertvalue {t} {r}, i64 {self.v(n)}, 1, 0")

    def o_bufval(self, i):
        t = ty(i.dst.ty)
        self.set(i, f"load {t}, ptr {self.v(i.args[0])}")

    def o_fits(self, i):
        v, (lo, hi) = self.v(i.args[0]), LIMITS[i.mode]
        self.fail(self.new(f"icmp ugt i64 {self.new(f'sub i64 {v}, {lo}')}, {hi - lo}"), i, ("ValueError", f"value does not fit {i.mode}"))
        self.set(i, f"add i64 {v}, 0")

    def o_inrange(self, i):
        n, bad = self.v(i.args[2]), []
        ends = []
        for x in i.args[:2]:
            x = self.v(x)
            for sign, off in i.args[3:]:
                r = self.new(f"call {{ i64, i1 }} @llvm.{'sadd' if sign.v > 0 else 'ssub'}.with.overflow.i64(i64 {x}, i64 {self.v(off)})")
                bad.append(self.new(f"extractvalue {{ i64, i1 }} {r}, 1"))
                x = self.new(f"extractvalue {{ i64, i1 }} {r}, 0")
            ends.append(x)
        bad += [self.new(f"icmp slt i64 {ends[0]}, 0"), self.new(f"icmp sge i64 {ends[1]}, {n}")]
        c = bad[0]
        for b in bad[1:]:
            c = self.new(f"or i1 {c}, {b}")
        self.set(i, f"xor i1 {c}, true")

    def o_retain(self, i):
        p = self.v(i.args[0])
        if i.mode == "null":                         # may be null (borrow.py)
            p = self.new(f"select i1 {self.new(f'icmp eq ptr {p}, null')}, ptr @nobody, ptr {p}")
        r = self.new(f"load i32, ptr {p}, {self.tag('refcnt')}")
        n = self.new(f"add i32 {r}, 1")
        if not mortal(i.args[0].ty):
            n = self.new(f"select i1 {self.new(f'icmp slt i32 {r}, 0')}, i32 {r}, i32 {n}")
        self.w(f"  store i32 {n}, ptr {p}, {self.tag('refcnt')}")

    def o_release(self, i):
        if i.mode:                                   # perhaps the last one for an object on the stack
            cs = i.mode[1:]
            self.w(f"  call void @{self.drop(cs[0]) if len(cs) == 1 else 'drop_any'}(ptr {self.v(i.args[0])})")
            return
        if self.rare:                                # where a function is left early, or Python goes on: written out, this would be most of the code
            self.w(f"  call void @let_go(ptr {self.v(i.args[0])}) #1")
            return
        self.w(f"  call void @release{'' if mortal(i.args[0].ty) else '_any'}(ptr {self.v(i.args[0])})")

    def drop(self, c):
        """The function that gives up a reference to an object of this class, which may be on the stack"""
        name = f'"drop_{c[0]}"'
        if name not in self.drops:
            t = f"!tbaa !{10 + 2 * TAGS.index('fref')}"
            out = [DROP % name]
            for k, u in c[1]:
                out.append(f"  %a{k} = getelementptr i8, ptr %p, i64 {16 + 8 * k}\n  %v{k} = load ptr, ptr %a{k}, {t}\n  call void @drop_{'item' if mortal(u) else 'any'}(ptr %v{k})")
            self.drops[name] = "\n".join([*out, "  br label %done", "done:", "  ret void", "}"])
        return name

    # ---- objects on the stack (stack.py)
    def o_place(self, i):
        self.places[i.mode[0]] = i.mode[1]
        self.set(i, f"getelementptr i8, ptr %place{i.mode[0]}, i64 0")

    def o_at(self, i):                               # frames.py: the frame is at instruction i.mode of the code
        p = self.new(f"add i64 {self.v(i.args[0])}, {FRAME_AT}")
        q = self.new(f"add i64 {self.v(i.args[1])}, {2 * i.mode}")
        self.w(f"  store i64 {q}, ptr {self.new(f'inttoptr i64 {p} to ptr')}")

    def o_moves(self, i):
        self.set(i, "load i64, ptr @rt_moves")

    def o_ticks(self, i):
        self.set(i, "load i64, ptr @rt_ticks")

    def o_tick(self, i):
        n = self.new(f"add i64 {self.new('load i64, ptr @rt_ticks')}, 1")
        self.w(f"  store i64 {n}, ptr @rt_ticks")

    def o_lapse(self, i):
        self.w(f"  call void @lapse(ptr {self.v(i.args[0])})")

    def o_vacant(self, i):
        if i.mode:                                   # (only for tests)
            c = self.new(f"load i32, ptr {self.v(i.args[0])}, {self.tag('refcnt')}")
            self.w(f"  call void @rt_expect(i32 {c})")
            return
        self.w(f"  store i32 {BIAS}, ptr {self.v(i.args[0])}, {self.tag('refcnt')}")

    def o_fresh(self, i):
        p = self.v(i.args[0])
        self.w(f"  store i32 {BIAS + 1}, ptr {p}, {self.tag('refcnt')}")
        self.w(f"  store ptr {self.v(i.args[1])}, ptr {self.gep(p, 8)}, {self.tag('type')}")
        for k, t in enumerate(i.mode):
            self.w(f"  store i64 0, ptr {self.gep(p, 16 + 8 * k)}, {self.tag('f' + t if t in (INT, FLOAT, BOOL) else 'fref')}")

    def o_number(self, i):
        p, t = map(self.v, i.args[:2])
        self.w(f"  store i32 {BIAS + 1}, ptr {p}, {self.tag('refcnt')}\n  store ptr {t}, ptr {self.gep(p, 8)}, {self.tag('type')}\n  store {self.tv(i.args[2])}, ptr {self.gep(p, 16)}, {self.tag('f' + i.mode)}")

    def o_peek(self, i):
        o, t = self.v(i.args[0]), ty(i.mode)
        self.n += 1
        a, b, end = f"y{self.n}", f"n{self.n}", f"j{self.n}"
        c = self.new(f"load i32, ptr {o}, {self.tag('refcnt')}")
        self.w(f"  br i1 {self.new(f'icmp sge i32 {c}, {BIAS}')}, label %{a}, label %{b}\n{a}:")
        x = self.new(f"load {t}, ptr {self.gep(o, 16)}, {self.tag('f' + i.mode)}")
        self.w(f"  br label %{end}\n{b}:")
        r = self.new(f"call {{ i64, {t} }} @rt_unbox_{i.mode}(ptr {o})")
        e, y = self.new(f"extractvalue {{ i64, {t} }} {r}, 0"), self.new(f"extractvalue {{ i64, {t} }} {r}, 1")
        self.w(f"  br label %{end}\n{end}:")
        self.set(i, f"phi {t} [ {x}, %{a} ], [ {y}, %{b} ]")
        e = self.new(f"phi i64 [ 0, %{a} ], [ {e}, %{b} ]")
        self.fail(self.new(f"icmp ne i64 {e}, 0"), i)

    def o_moved(self, i):
        v, p = map(self.v, i.args)
        q = self.new(f"load ptr, ptr {self.gep(p, 16)}")
        self.set(i, f"select i1 {self.new(f'icmp eq ptr {v}, {p}')}, ptr {q}, ptr {v}")

    # ---- objects
    def gep(self, p, off, i=None):
        return self.new(f"getelementptr i8, ptr {p}, i64 {off}")

    def o_konst(self, i):
        self.set(i, f"load ptr, ptr getelementptr (ptr, ptr @K, i64 {i.mode}), !invariant.load !3")

    def o_cget(self, i):
        s, k = i.args
        if s.ty == BYTES:
            b = self.new(f"load i8, ptr {self.gep(self.gep(self.v(s), layout()['bytes_data']), self.v(k))}, {self.tag('str')}")
            self.set(i, f"zext i8 {b} to i64")
        else:
            self.set(i, f"call i64 @char_at(ptr {self.v(s)}, i64 {self.v(k)})")

    def o_tget(self, i):
        p = self.new(f"getelementptr ptr, ptr {self.gep(self.v(i.args[0]), layout()['tuple_items'])}, i64 {self.v(i.args[1])}")
        self.set(i, f"load ptr, ptr {p}, {self.tag('tuple')}")

    def cell(self, i, p, t, tag, v=None):
        """Reads or writes one of the 8-byte places of objects and dict entries."""
        tag = self.tag(tag)
        if v is None:
            self.set(i, f"trunc i8 {self.new(f'load i8, ptr {p}, {tag}')} to i1" if t == BOOL else f"load {ty(t)}, ptr {p}, {tag}")
        else:
            v = self.v(v)
            self.w(f"  store i64 {self.new(f'zext i1 {v} to i64')}, ptr {p}, {tag}" if t == BOOL else f"  store {ty(t)} {v}, ptr {p}, {tag}")

    def o_frame(self, i):                            # of a generator: what its body is called with
        self.set(i, "getelementptr i8, ptr %args, i64 0")

    def o_cells(self, i):                            # (fget and fset skip the head that an object has)
        self.room.append((i.dst.n, i.mode))
        self.set(i, f"getelementptr i8, ptr %cells{i.dst.n}, i64 -16")

    # ---- a loop that is shared among threads
    def o_par(self, i):
        """mode: (name of the function, how many of the arguments are what it gets, what to do with the sums, [(kind, write, size)] of the spans).  args: these, the first and
        the last+1 iteration, what the sums start with, and for each span the object and the distance"""
        name, k, op, spans = i.mode
        env, lo, hi, outs, rest = i.args[:k], i.args[k], i.args[k + 1], i.args[k + 2:k + 2 + len(op)], i.args[k + 2 + len(op):]
        x = name.replace("$", "_").replace(".", "_")
        at = 0
        self.w(f"  %env_{x} = getelementptr i8, ptr %cells_{x}, i64 0")
        for a in env:
            v = self.new(f"zext i1 {self.v(a)} to i8") if a.ty == BOOL else self.v(a)
            self.w(f"  store {mem(a.ty)} {v}, ptr {self.new(f'getelementptr i64, ptr %env_{x}, i64 {at}')}")
            at += cells(a.ty)
        out = self.new(f"getelementptr i64, ptr %env_{x}, i64 {at}")
        for n, a in enumerate(outs):
            self.w(f"  store i64 {self.v(a)}, ptr {self.new(f'getelementptr i64, ptr {out}, i64 {n}')}")
        self.w(f"  %out_{x} = getelementptr i8, ptr {out}, i64 0")
        at += len(outs)
        first = self.new(f"getelementptr i64, ptr %env_{x}, i64 {at}")
        for n, (kind, write, size) in enumerate(spans):
            o, off = rest[2 * n:2 * n + 2]
            if is_buf(o.ty):
                base, count = self.new(f"extractvalue {self.tv(o)}, 0"), self.side(o, 1, 0)
                size = ELEM[o.ty[1]][3]
                for d in range(1, o.ty[2]):
                    size = self.new(f"mul i64 {size}, {self.side(o, 1, d)}")
            else:
                base = self.v(o) if kind else self.field(self.v(o), 24 if head(o.ty) == "array" or plain_list(o.ty) else 32, "ptr", "data")
                count = self.field(self.v(o), OFF_N, "i64", "len")
            for m, v in enumerate((kind, write, self.new(f"ptrtoint ptr {base} to i64"), count, size, self.v(off))):
                self.w(f"  store i64 {v}, ptr {self.new(f'getelementptr i64, ptr {first}, i64 {6 * n + m}')}")
        at += 6 * len(spans)
        self.shared.append((x, max(at, 1)))
        r = self.new(f"call i64 @rt_par(ptr @share_{x}, ptr %env_{x}, i64 {self.v(lo)}, i64 {self.v(hi)}, ptr {first}, i64 {len(spans)}, ptr %out_{x}, i64 {len(op)}, ptr {self.v(Const(op, CSTR))}, ptr @site_{x})")
        self.set(i, f"icmp ne i64 {r}, 0")

    def o_parout(self, i):
        x = i.mode[0].replace("$", "_").replace(".", "_")
        self.set(i, f"load i64, ptr {self.new(f'getelementptr i64, ptr %out_{x}, i64 {i.mode[1]}')}")

    def share(self, f):
        """What a thread calls: takes the arguments of the function f out of memory"""
        x = f.name.replace("$", "_").replace(".", "_")
        out, args, at = [f"@site_{x} = internal global [3 x i64] zeroinitializer", f"define internal i64 @share_{x}(ptr %env, i64 %lo, i64 %hi, ptr %out) {{"], [], 0
        for n, (_, t) in enumerate(f.params[:-2]):
            out.append(f"  %p{n} = getelementptr i64, ptr %env, i64 {at}\n  %a{n} = load {mem(t)}, ptr %p{n}")
            if t == BOOL:
                out.append(f"  %b{n} = trunc i8 %a{n} to i1")
            args.append(f"{ty(t)} %{'b' if t == BOOL else 'a'}{n}")
            at += cells(t)
        whole = res(f.ret, True)
        out.append(f"  %r = call {whole} @fp_{f.name}({', '.join([*args, 'i64 %lo', 'i64 %hi'])})")
        if f.ret == NONE:
            out.append("  ret i64 %r")
        else:
            for n in range(len(f.ret) - 1 if head(f.ret) == "rec" else 1):
                out.append(f"  %v{n} = extractvalue {whole} %r, {n + 1}\n  %o{n} = getelementptr i64, ptr %out, i64 {n}\n  store i64 %v{n}, ptr %o{n}")
            out.append(f"  %e = extractvalue {whole} %r, 0\n  ret i64 %e")
        return "\n".join([*out, "}"])

    def o_faddr(self, i):
        self.set(i, f"ptrtoint ptr @fp_{i.mode.replace('$', '_').replace('.', '_')} to i64")

    def o_fget(self, i):
        t = i.dst.ty
        self.cell(i, self.gep(self.v(i.args[0]), 16 + 8 * i.mode), t, "f" + t if t in (INT, FLOAT, BOOL) else "fref")

    def o_fset(self, i):
        t = i.args[1].ty
        self.cell(i, self.gep(self.v(i.args[0]), 16 + 8 * i.mode), t, "f" + t if t in (INT, FLOAT, BOOL) else "fref", i.args[1])

    def o_same(self, i):
        self.set(i, f"icmp eq ptr {self.v(i.args[0])}, {self.v(i.args[1])}")

    def o_sole(self, i):
        r = self.new(f"load i32, ptr {self.v(i.args[0])}, {self.tag('refcnt')}")
        self.set(i, f"icmp eq i32 {self.new(f'and i32 {r}, {~BIAS}')}, 1")        # (it may be on the stack)

    def o_isnull(self, i):
        self.set(i, f"icmp eq ptr {self.v(i.args[0])}, null")

    def type_of(self, o):
        return self.new(f"load ptr, ptr {self.gep(o, 8)}, {self.tag('type')}")

    def o_tyof(self, i):
        self.set(i, f"load ptr, ptr {self.gep(self.v(i.args[0]), 8)}, {self.tag('type')}")

    def is_a(self, i):
        """The quick test, and the call that decides if it fails (or None)"""
        o, t = self.v(i.args[0]), self.v(i.args[1])
        how = i.mode[1] if head(i.mode) == "opt" else i.mode
        c = self.new(f"icmp eq ptr {self.type_of(o)}, {self.type_of(t) if head(how) == 'array' else t}")
        if head(how) == "array":                     # t is an array with the same typecode: they share the description of the items
            a = self.new(f"select i1 {c}, ptr {o}, ptr @empty")
            c = self.new(f"icmp eq ptr {self.field(a, 40, 'ptr', 'type')}, {self.field(t, 40, 'ptr', 'type')}")
        if head(how) == "tuple":
            c = self.new(f"and i1 {c}, {self.new(f'icmp eq i64 {self.field(o, OFF_N, 'i64', 'tuple')}, {how[1]}')}")
        if head(i.mode) == "opt":
            c = self.new(f"or i1 {c}, {self.new(f'icmp eq ptr {o}, {self.v(i.args[-1])}')}")
        return c, f"call i1 @{'below' if how[1] < 8 else 'rt_isa'}(ptr {o}, ptr {t}, i64 {how[1]})" if head(how) == "obj" else None

    def o_typeis(self, i):
        c, slow = self.is_a(i)
        if slow:
            self.n += 1
            a, b, end = f"y{self.n}", f"n{self.n}", f"j{self.n}"
            self.w(f"  br i1 {c}, label %{a}, label %{b}")
            self.w(f"{b}:")
            d = self.new(slow)
            self.w(f"  br label %{end}")
            self.w(f"{a}:\n  br label %{end}\n{end}:")
            c = self.new(f"phi i1 [ true, %{a} ], [ {d}, %{b} ]")
        self.set(i, f"select i1 true, i1 {c}, i1 {c}")

    def o_chkty(self, i):
        c, slow = self.is_a(i)
        how = i.mode[1] if head(i.mode) == "opt" else i.mode
        self.n += 1
        ok, bad = f"k{self.n}", f"w{self.n}"
        self.w(f"  br i1 {c}, label %{ok}, label %{bad}, !prof !2")
        o, old = self.v(i.args[0]), self.out
        self.out = self.colds
        self.w(f"{bad}:")
        if slow:
            self.w(f"  br i1 {self.new(slow)}, label %{ok}, label %{bad}_")
            self.w(f"{bad}_:")
        name = how[2] if head(how) == "tuple" and len(how) == 3 else f"a tuple of {how[1]}" if head(how) == "tuple" else how[-1] if isinstance(how, tuple) else how
        if not self.f.quiet and i.other:
            self.w(f"  call void @rt_raise(i64 {EXC.index('OverflowError')}, ptr {self.v(Const('native int overflow', CSTR))}) #1")
        elif not self.f.quiet:
            self.new(f"call i64 @rt_bad_type(ptr {o}, ptr {self.v(Const(name + (' or None' if head(i.mode) == 'opt' else ''), CSTR))})")
        self.w(f"  br label %{i.err.name}")
        self.out = old
        self.w(f"{ok}:")
        self.set(i, f"select i1 true, ptr {o}, ptr {o}")

    # native dicts: see NDict in rt.h
    def o_nfind(self, i):
        self.set(i, f"call ptr @find_int(ptr {self.v(i.args[0])}, i64 {self.v(i.args[1])})")

    def o_eat(self, i):
        p = self.field(self.v(i.args[0]), 40, "ptr", "dict")
        self.set(i, f"getelementptr [3 x i64], ptr {p}, i64 {self.v(i.args[1])}")

    def o_ecount(self, i):
        self.set(i, f"load i64, ptr {self.gep(self.v(i.args[0]), 24)}, {self.tag('dict')}")

    def o_elive(self, i):
        self.set(i, f"icmp ne i64 {self.new(f'load i64, ptr {self.v(i.args[0])}, {self.tag('entry')}')}, -1")

    def o_ekey(self, i):
        self.cell(i, self.gep(self.v(i.args[0]), 8), i.dst.ty, "entry")

    def o_eget(self, i):
        self.cell(i, self.gep(self.v(i.args[0]), 16), i.dst.ty, "entry")

    def o_eset(self, i):
        self.cell(i, self.gep(self.v(i.args[0]), 16), i.args[1].ty, "entry", i.args[1])

    def o_vrt(self, i):
        first, t, raises = VRT[i.mode]
        args = i.args[1:] if first else i.args
        self.most = max(self.most, len(args), 1)
        for k, a in enumerate(args):
            self.w(f"  store ptr {self.v(a)}, ptr {self.new(f'getelementptr ptr, ptr %array, i64 {k}')}")
        self.finish_call(i, f"{res(t, raises)} @rt_{i.mode}({f'ptr {self.v(i.args[0])}, ' if first else ''}i64 {len(args)}, ptr %array)", t, raises)

    def o_part(self, i):
        r, t = i.args[0], i.dst.ty
        if t == BOOL:
            self.set(i, f"trunc i8 {self.new(f'extractvalue {self.tv(r)}, {i.mode + 1}')} to i1")
        else:
            self.set(i, f"extractvalue {self.tv(r)}, {i.mode + 1}")

    # ---- calls and errors
    def finish_call(self, i, code, t, raises):
        if not raises:
            self.w(f"  call {code}") if t == NONE else self.set(i, f"call {code}")
            return
        r = self.new(f"call {code}")
        e = r if t == NONE else self.new(f"extractvalue {res(t, True)} {r}, 0")
        self.fail(self.new(f"icmp ne i64 {e}, 0"), i)
        if t != NONE and i.dst:
            if head(t) == "rec":
                self.set(i, f"select i1 true, {ty(t)} {r}, {ty(t)} {r}")
            elif t == BOOL:
                self.set(i, f"trunc i8 {self.new(f'extractvalue {res(t, True)} {r}, 1')} to i1")
            else:
                self.set(i, f"extractvalue {res(t, True)} {r}, 1")

    def o_call(self, i):
        t = self.funcs[i.mode].ret
        name = i.mode + (f"$r{self.next}" if self.next and i.mode == self.f.name else "")
        self.finish_call(i, f"{res(t, True)} @fp_{name}({', '.join(map(self.tv, i.args))})", t, True)

    def o_rt(self, i):
        if i.mode == "epoch":                        # (often, and only to compare it)
            self.set(i, "load i64, ptr @rt_epoch_at")
            return
        if i.mode == "stale":
            self.set(i, f"icmp ne i64 {self.new('load i64, ptr @stale')}, 0")
            return
        if i.mode == "unbox_int" and i.dst is not None:                      # most ints have one digit: no call for these
            o = self.v(i.args[0])
            self.n += 1
            a, m, b, end = (f"{x}{self.n}" for x in "ymnj")
            self.w(f"  br i1 {self.new(f'icmp eq ptr {self.type_of(o)}, @rt_int')}, label %{a}, label %{b}, !prof !2\n{a}:")
            g = self.new(f"load i64, ptr {self.gep(o, 16)}")
            self.w(f"  br i1 {self.new(f'icmp ult i64 {g}, 16')}, label %{m}, label %{b}, !prof !2\n{m}:")
            d = self.new(f"zext i32 {self.new(f'load i32, ptr {self.gep(o, 24)}')} to i64")
            x = self.new(f"mul nsw i64 {self.new(f'sub nsw i64 1, {self.new(f'and i64 {g}, 3')}')}, {d}")
            self.w(f"  br label %{end}\n{b}:")
            r = self.new(f"call {{ i64, i64 }} @rt_{"want" if i.other else "unbox"}_int(ptr {o})")
            e, y = self.new(f"extractvalue {{ i64, i64 }} {r}, 0"), self.new(f"extractvalue {{ i64, i64 }} {r}, 1")
            self.w(f"  br label %{end}\n{end}:")
            self.set(i, f"phi i64 [ {x}, %{m} ], [ {y}, %{b} ]")
            e = self.new(f"phi i64 [ 0, %{m} ], [ {e}, %{b} ]")
            self.fail(self.new(f"icmp ne i64 {e}, 0"), i)
            return
        if i.mode == "unbox_float" and i.dst is not None:                    # most are floats
            o = self.v(i.args[0])
            self.n += 1
            m, b, end = (f"{x}{self.n}" for x in "mnj")
            self.w(f"  br i1 {self.new(f'icmp eq ptr {self.type_of(o)}, @rt_float')}, label %{m}, label %{b}, !prof !2\n{m}:")
            x = self.new(f"load double, ptr {self.gep(o, 16)}")
            self.w(f"  br label %{end}\n{b}:")
            r = self.new(f"call {{ i64, double }} @rt_{"want" if i.other else "unbox"}_float(ptr {o})")
            e, y = self.new(f"extractvalue {{ i64, double }} {r}, 0"), self.new(f"extractvalue {{ i64, double }} {r}, 1")
            self.w(f"  br label %{end}\n{end}:")
            self.set(i, f"phi double [ {x}, %{m} ], [ {y}, %{b} ]")
            e = self.new(f"phi i64 [ 0, %{m} ], [ {e}, %{b} ]")
            self.fail(self.new(f"icmp ne i64 {e}, 0"), i)
            return
        if i.mode == "maybe_float" and i.dst is not None:                    # a branch here, that LLVM can join with the one that decided it
            c, x = map(self.v, i.args)
            self.n += 1
            a, b, end = f"y{self.n}", f"n{self.n}", f"j{self.n}"
            self.w(f"  br i1 {self.new(f'icmp sgt i64 {c}, 0')}, label %{a}, label %{b}\n{a}:")
            r = self.new(f"call {{ i64, ptr }} @rt_box_float(double {x})")
            e, o = self.new(f"extractvalue {{ i64, ptr }} {r}, 0"), self.new(f"extractvalue {{ i64, ptr }} {r}, 1")
            self.w(f"  br label %{end}\n{b}:")
            y = self.new(f"select i1 {self.new(f'icmp eq i64 {c}, 0')}, ptr @rt_none, ptr null")
            self.w(f"  br label %{end}\n{end}:")
            self.set(i, f"phi ptr [ {o}, %{a} ], [ {y}, %{b} ]")
            e = self.new(f"phi i64 [ {e}, %{a} ], [ 0, %{b} ]")
            self.fail(self.new(f"icmp ne i64 {e}, 0"), i)
            return
        if i.mode == "gv_get":                       # (GCell in rt.h)
            c = self.v(i.args[0])
            self.n += 1
            a, m, end = f"y{self.n}", f"n{self.n}", f"j{self.n}"
            o = self.field(c, 16, "ptr", "cell")
            self.w(f"  br label %{a}\n{a}:\n  br i1 {self.new(f'icmp ne ptr {o}, null')}, label %{end}, label %{m}, !prof !2\n{m}:")
            r = self.new(f"call {{ i64, ptr }} @rt_gv_get(ptr {c})")
            e, x = self.new(f"extractvalue {{ i64, ptr }} {r}, 0"), self.new(f"extractvalue {{ i64, ptr }} {r}, 1")
            self.w(f"  br label %{end}\n{end}:")
            self.set(i, f"phi ptr [ {o}, %{a} ], [ {x}, %{m} ]")
            self.fail(self.new(f"icmp ne i64 {self.new(f'phi i64 [ 0, %{a} ], [ {e}, %{m} ]')}, 0"), i)
            return
        if i.mode in ("gv_set_i", "gv_set_f"):       # the object is ours, and only the dictionary has it: in place
            c, x = map(self.v, i.args)
            self.n += 1
            a, b, m, slow, end = (f"{x_}{self.n}" for x_ in "yzmnj")
            o = self.field(c, 24, "ptr", "cell")
            self.w(f"  br i1 {self.new(f'icmp ne ptr {o}, null')}, label %{a}, label %{slow}, !prof !2\n{a}:")
            one = self.new(f"icmp eq i32 {self.field(o, 0, 'i32', 'refcnt')}, 1")
            if i.mode == "gv_set_i":
                small = self.new(f"icmp ult i64 {self.new(f'add i64 {x}, 1073741823')}, 2147483647")
                one = self.new(f"and i1 {one}, {small}")
            self.w(f"  br i1 {one}, label %{m}, label %{slow}, !prof !2\n{m}:")
            if i.mode == "gv_set_i":
                neg = self.new(f"icmp slt i64 {x}, 0")
                d = self.new(f"trunc i64 {self.new(f'select i1 {neg}, i64 {self.new(f"sub i64 0, {x}")}, i64 {x}')} to i32")
                t = self.new(f"select i1 {neg}, i64 10, i64 {self.new(f'select i1 {self.new(f"icmp eq i64 {x}, 0")}, i64 1, i64 8')}")
                self.w(f"  store i64 {t}, ptr {self.gep(o, 16)}, {self.tag('number')}\n  store i32 {d}, ptr {self.gep(o, 24)}, {self.tag('number')}")
            else:
                self.w(f"  store double {x}, ptr {self.gep(o, 16)}, {self.tag('number')}")
            self.w(f"  br label %{end}\n{slow}:")
            e = self.new(f"call i64 @rt_{i.mode}(ptr {c}, {self.tv(i.args[1])})")
            self.w(f"  br label %{end}\n{end}:")
            self.fail(self.new(f"icmp ne i64 {self.new(f'phi i64 [ 0, %{m} ], [ {e}, %{slow} ]')}, 0"), i)
            return
        if i.mode == "o_deep" and FS:                # (`cells` in rt_own.c)
            a = self.new(f"ptrtoint ptr {self.new('call ptr @llvm.frameaddress.p0(i32 0)')} to i64")
            far = self.new(f"icmp uge i64 {self.new(f'sub i64 {a}, {self.cells(16)}')}, {self.cells(24)}")
            self.n += 1
            ok, look = f"k{self.n}", f"c{self.n}"
            self.w(f"  br i1 {far}, label %{look}, label %{ok}, !prof !1\n{look}:")
            bad = self.new(f"icmp ne i64 {self.new('call i64 @rt_o_deep()')}, 0")
            self.w(f"  br i1 {bad}, label %{i.err.name}, label %{ok}, !prof !1\n{ok}:")
            return
        if i.mode == "o_drop":
            self.w(f"  call void @own_drop(ptr {self.v(i.args[0])})")
            return
        if i.mode == "o_new" and FS and i.dst is not None and 0 < i.args[1].v < 30:
            self.cell_new(i)
            return
        _, t, raises = RT[i.mode]
        self.finish_call(i, f"{res(t, raises)} @rt_{i.mode.replace('unbox', 'want') if i.other else i.mode}({', '.join(map(self.tv, i.args))})", t, raises)

    def cells(self, at, t="i64"):
        """What the thread has there in `cells` (rt_own.c)"""
        return self.new(f"load {t}, ptr addrspace(257) {self.cells_to(at)}")

    def cells_to(self, at):
        return self.new(f"inttoptr i64 {self.new(f'add i64 {self.new("load i64, ptr @rt_cells_at")}, {at}')} to ptr addrspace(257)")

    def cell_new(self, i):
        """An object in memory of the call itself: own_cell in rt_own.c, without a call"""
        t, words = self.v(i.args[0]), i.args[1].v
        z = (16 + 8 * words + 15) // 16
        spare = 40 + 8 * z
        self.n += 1
        fit, old, new, bump, slow, made, end = (f"{x}{self.n}" for x in ("f", "o", "b", "u", "s", "m", "e"))
        self.w(f"  br i1 {self.new(f'icmp eq i64 {self.new(f"load i64, ptr {self.gep(t, 32)}")}, {16 + 8 * words}')}, label %{fit}, label %{slow}, !prof !2\n{fit}:")
        p = self.cells(spare, "ptr")
        self.w(f"  br i1 {self.new(f'icmp ne ptr {p}, null')}, label %{old}, label %{new}\n{old}:")
        self.w(f"  store ptr {self.new(f'load ptr, ptr {p}')}, ptr addrspace(257) {self.cells_to(spare)}\n  br label %{made}\n{new}:")
        q = self.cells(0, "ptr")
        room = self.new(f"sub i64 {self.cells(8)}, {self.new(f'ptrtoint ptr {q} to i64')}")
        self.w(f"  br i1 {self.new(f'icmp ult i64 {room}, {16 * z}')}, label %{slow}, label %{bump}, !prof !1\n{bump}:")
        self.w(f"  store ptr {self.gep(q, 16 * z)}, ptr addrspace(257) {self.cells_to(0)}\n  br label %{made}\n{made}:")
        o = self.new(f"phi ptr [ {p}, %{old} ], [ {q}, %{bump} ]")
        self.w(f"  store i64 1, ptr {o}\n  store ptr {t}, ptr {self.gep(o, 8)}")
        for k in range(words):
            self.w(f"  store i64 0, ptr {self.gep(o, 16 + 8 * k)}")
        self.w(f"  br label %{end}\n{slow}:")
        r = self.new(f"call {{ i64, ptr }} @rt_o_new(ptr {t}, i64 {words})")
        e, x = self.new(f"extractvalue {{ i64, ptr }} {r}, 0"), self.new(f"extractvalue {{ i64, ptr }} {r}, 1")
        self.w(f"  br label %{end}\n{end}:")
        self.set(i, f"phi ptr [ {o}, %{made} ], [ {x}, %{slow} ]")
        self.fail(self.new(f"icmp ne i64 {self.new(f'phi i64 [ 0, %{made} ], [ {e}, %{slow} ]')}, 0"), i)

    def o_arg(self, i):
        self.set(i, f"load ptr, ptr {self.new(f'getelementptr ptr, ptr %args, i64 {self.v(i.args[0])}')}")

    def o_nargs(self, i):
        self.set(i, "add i64 %nargs, 0")

    def o_raiseif(self, i):
        self.fail(self.v(i.args[0]), i, (i.args[1].v, i.args[2].v))

    def o_stackcheck(self, i):
        if self.copy:                                # the caller has tested it
            return
        a = self.new(f"ptrtoint ptr {self.new('call ptr @llvm.frameaddress.p0(i32 0)')} to i64")
        if i.err is None:
            return
        far = self.new(f"sub i64 {a}, {self.new('load i64, ptr @rt_stack_lo')}")
        out = self.new(f"icmp uge i64 {far}, {self.new('load i64, ptr getelementptr (i64, ptr @rt_stack_lo, i64 1)')}")
        self.n += 1
        ok, look = f"k{self.n}", f"c{self.n}"
        self.w(f"  br i1 {out}, label %{look}, label %{ok}, !prof !1")
        old, self.out = self.out, self.colds
        self.w(f"{look}:")
        bad = self.new(f"icmp ne i64 {self.new(f'call i64 @rt_too_deep(i64 {a})')}, 0")
        self.w(f"  br i1 {bad}, label %{look}_, label %{ok}\n{look}_:")
        self.w(f"  call void @rt_raise(i64 {EXC.index('RecursionError')}, ptr {self.v(Const('maximum recursion depth exceeded', CSTR))}) #1\n  br label %{i.err.name}")
        self.out = old
        self.w(f"{ok}:")

    def o_br(self, i):
        self.w(f"  br label %{i.args[0].name}")

    def o_cbr(self, i):
        c, a, b = i.args
        prof = "" if a.cold == b.cold else ", !prof !1" if a.cold else ", !prof !2"
        self.w(f"  br i1 {self.v(c)}, label %{a.name}, label %{b.name}{prof}")

    def o_ret(self, i):
        t = self.f.ret
        if self.f.entry:
            self.w(f"  ret ptr {self.v(i.args[0])}")
        elif t == NONE:
            self.w("  ret i64 0")
        else:
            self.w("  store i64 0, ptr %ret.0")
            for k, a in enumerate(i.args):
                x = self.new(f"zext i1 {self.v(a)} to i8") if a.ty == BOOL else self.v(a)
                self.w(f"  store {mem(a.ty)} {x}, ptr %ret.{k + 1}")
            self.w("  br label %ret.out")

    def o_reterr(self, i):
        t = self.f.ret
        if self.f.entry or t == NONE:
            self.w("  ret ptr null" if self.f.entry else "  ret i64 1")
        else:
            self.w("  store i64 1, ptr %ret.0")
            for k, x in enumerate(self.parts()):
                self.w(f"  store {mem(x)} zeroinitializer, ptr %ret.{k + 1}")
            self.w("  br label %ret.out")

    def parts(self):
        t = self.f.ret
        return [] if self.f.entry or t == NONE else t[1:] if head(t) == "rec" else [t]

    def way_out(self):
        """One way out for what is returned and for a failure, which puts the parts together: in a caller that gets a copy, LLVM can take them apart again, and sees
        that nothing comes back to it from a failure"""
        whole, r = res(self.f.ret, True), "undef"
        self.w("ret.out:")
        for k, x in enumerate(["i64", *map(mem, self.parts())]):
            r = self.new(f"insertvalue {whole} {r}, {x} {self.new(f'load {x}, ptr %ret.{k}')}, {k}")
        self.w(f"  ret {whole} {r}")

    def o_unreachable(self, i):
        self.w("  unreachable")


_layout = None


def layout():
    """Where things are inside str, bytes and tuple objects of this Python"""
    global _layout
    if _layout is None:
        from .runtime import runtime
        _layout = runtime().layout
    return _layout


# release_any: for objects that may live forever (a negative count)
RELEASE = """
define internal void @let_go(ptr %p) #1 {
  call void @release_any(ptr %p)
  ret void
}
define internal void @release(ptr %p) #2 {
  %z = icmp eq ptr %p, null
  br i1 %z, label %done, label %some
some:
  %r = load i32, ptr %p, !tbaa !10
  %n = add i32 %r, -1
  store i32 %n, ptr %p, !tbaa !10
  %d = icmp eq i32 %n, 0
  br i1 %d, label %free, label %done
free:
  call void @rt_dealloc(ptr %p)
  br label %done
done:
  ret void
}
define internal void @lapse(ptr %p) #2 {
  %z = icmp eq ptr %p, null
  br i1 %z, label %done, label %some
some:
  %r = load i32, ptr %p, !tbaa !10
  %d = icmp eq i32 %r, 1
  br i1 %d, label %last, label %done
last:
  %t = load i64, ptr @rt_ticks
  %n = add i64 %t, 1
  store i64 %n, ptr @rt_ticks
  br label %done
done:
  ret void
}
define internal void @own_drop(ptr %p) #2 {
  %z = icmp eq ptr %p, null
  br i1 %z, label %done, label %some
some:
  %r = load i32, ptr %p, !tbaa !10
  %f = icmp slt i32 %r, 0
  br i1 %f, label %done, label %counted
counted:
  %a = and i32 %r, 268435455
  %l = icmp eq i32 %a, 1
  br i1 %l, label %last, label %more
last:
  call void @rt_o_drop(ptr %p)
  br label %done
more:
  %n = add i32 %r, -1
  store i32 %n, ptr %p, !tbaa !10
  br label %done
done:
  ret void
}
define internal void @release_any(ptr %p) #2 {
  %z = icmp eq ptr %p, null
  br i1 %z, label %done, label %some
some:
  %r = load i32, ptr %p, !tbaa !10
  %f = icmp slt i32 %r, 0
  br i1 %f, label %done, label %counted
counted:
  %n = add i32 %r, -1
  store i32 %n, ptr %p, !tbaa !10
  %d = icmp eq i32 %n, 0
  br i1 %d, label %free, label %done
free:
  call void @rt_dealloc(ptr %p)
  br label %done
done:
  ret void
}"""


# objects that may be on the stack (stack.py): a count of BIAS is what is left after their last reference
DROP = f"""
define internal void @%s(ptr %%p) #2 {{
  %%z = icmp eq ptr %%p, null
  br i1 %%z, label %%done, label %%some
some:
  %%r = load i32, ptr %%p, !tbaa !10
  %%n = add i32 %%r, -1
  store i32 %%n, ptr %%p, !tbaa !10
  %%l = icmp eq i32 %%n, {BIAS}
  br i1 %%l, label %%last, label %%heap
heap:
  %%d = icmp eq i32 %%n, 0
  br i1 %%d, label %%free, label %%done, !prof !1
free:
  call void @rt_dealloc(ptr %%p)
  br label %%done
last:"""
DROP_ANY = """
declare void @rt_unstack(ptr)
declare void @rt_expect(i32)""" + "".join(DROP % n + """
  call void @rt_unstack(ptr %p)
  br label %done
done:
  ret void
}""" for n in ("drop_item", "drop_mortal")) + """
define internal void @drop_any(ptr %p) #2 {
  %z = icmp eq ptr %p, null
  br i1 %z, label %done, label %some
some:
  %r = load i32, ptr %p, !tbaa !10
  %f = icmp slt i32 %r, 0
  br i1 %f, label %done, label %counted
counted:
  call void @drop_mortal(ptr %p)
  br label %done
done:
  ret void
}"""


def helpers():
    """Code for hot operations on str and native dicts, which is always inlined"""
    l, tag = layout(), lambda n: f"!tbaa !{10 + 2 * TAGS.index(n)}"
    return f"""
define internal i64 @char_at(ptr %s, i64 %i) #2 {{
  %q = getelementptr i8, ptr %s, i64 {l['str_state']}
  %st = load i32, ptr %q, {tag('str')}
  %a = and i32 %st, {l['str_ascii']}
  %z = icmp eq i32 %a, 0
  %off = select i1 %z, i64 {l['str_data']}, i64 {l['str_data1']}
  %d = getelementptr i8, ptr %s, i64 %off
  %k0 = lshr i32 %st, {l['str_kind']}
  %k = and i32 %k0, 7
  switch i32 %k, label %four [ i32 1, label %one
    i32 2, label %two ]
one:
  %p1 = getelementptr i8, ptr %d, i64 %i
  %c1 = load i8, ptr %p1, {tag('str')}
  %r1 = zext i8 %c1 to i64
  ret i64 %r1
two:
  %p2 = getelementptr i16, ptr %d, i64 %i
  %c2 = load i16, ptr %p2, {tag('str')}
  %r2 = zext i16 %c2 to i64
  ret i64 %r2
four:
  %p4 = getelementptr i32, ptr %d, i64 %i
  %c4 = load i32, ptr %p4, {tag('str')}
  %r4 = zext i32 %c4 to i64
  ret i64 %r4
}}
define internal i1 @below(ptr %o, ptr %t, i64 %d) #2 {{
  %p = getelementptr i8, ptr %o, i64 8
  %c = load ptr, ptr %p, {tag('type')}
  %q = getelementptr i8, ptr %c, i64 8
  %m = load ptr, ptr %q, {tag('type')}
  %s = icmp eq ptr %m, @rt_structmeta
  br i1 %s, label %look, label %no
look:
  %a0 = getelementptr i8, ptr %c, i64 {l['anc']}
  %a = getelementptr ptr, ptr %a0, i64 %d
  %x = load ptr, ptr %a, {tag('type')}
  %y = icmp eq ptr %x, %t
  ret i1 %y
no:
  ret i1 false
}}
define internal ptr @find_int(ptr %d, i64 %key) #0 {{
  %pi = getelementptr i8, ptr %d, i64 48
  %idx = load ptr, ptr %pi, {tag('dict')}
  %none = icmp eq ptr %idx, null
  br i1 %none, label %no, label %begin
begin:
  %m = mul i64 %key, -7046029254386353131
  %s = lshr i64 %m, 32
  %x = xor i64 %m, %s
  %h = and i64 %x, 9223372036854775807
  %pm = getelementptr i8, ptr %d, i64 56
  %mask = load i64, ptr %pm, {tag('dict')}
  %pe = getelementptr i8, ptr %d, i64 40
  %ents = load ptr, ptr %pe, {tag('dict')}
  %i0 = and i64 %h, %mask
  br label %probe
probe:
  %i = phi i64 [ %i0, %begin ], [ %i2, %next ]
  %pn = getelementptr i32, ptr %idx, i64 %i
  %n = load i32, ptr %pn, {tag('dict')}
  %empty = icmp eq i32 %n, -1
  br i1 %empty, label %no, label %used
used:
  %dead = icmp slt i32 %n, 0
  br i1 %dead, label %next, label %look
look:
  %w = zext i32 %n to i64
  %e = getelementptr [3 x i64], ptr %ents, i64 %w
  %eh = load i64, ptr %e, {tag('entry')}
  %same = icmp eq i64 %eh, %h
  br i1 %same, label %maybe, label %next
maybe:
  %pk = getelementptr i8, ptr %e, i64 8
  %k = load i64, ptr %pk, {tag('entry')}
  %eq = icmp eq i64 %k, %key
  br i1 %eq, label %yes, label %next
next:
  %i1 = add i64 %i, 1
  %i2 = and i64 %i1, %mask
  br label %probe
yes:
  ret ptr %e
no:
  ret ptr null
}}"""


def cstr(s):
    b = s.encode() + b"\0"
    return f'[{len(b)} x i8] c"' + "".join(chr(c) if 32 <= c < 127 and c not in b'"\\' else f"\\{c:02X}" for c in b) + '"'


FS = platform.machine() in ("x86_64", "AMD64")       # where the variables of a thread are found by the register fs
SHIFT = os.environ.get("FASTPY_SHIFT")               # for measuring: every function starts so many bytes behind a multiple of 64.  Where its code lies can make a loop faster or slower, whatever is in it


def text(funcs):
    strings = {}
    e = Emit(funcs, strings)
    code = [x for f in funcs.values() for x in e.recursive(f)]
    code += [e.share(funcs[i.mode[0]]) for f in funcs.values() for b in f.blocks for i in b.ins if i.op == "par"]
    out = [f"@str{k} = private unnamed_addr constant {cstr(s)}" for s, k in strings.items()]
    out.append("@nobody = private global i64 0\n@empty = private constant [6 x i64] zeroinitializer\n@rt_stack_lo = external global i64\n@rt_moves = external global i64\n@rt_cells_at = external global i64\n@rt_ticks = external global i64\n@rt_structmeta = external global i64\n@rt_none = external global i64\n@rt_int = external global i64\n@rt_float = external global i64\n@rt_epoch_at = external global i64\n@stale = global i64 0")
    for n, (a, r, raises) in RT.items():
        out.append(f"declare {res(r, raises)} @rt_{n}({', '.join(map(ty, a))})")
    for n, (a, r, raises) in VRT.items():
        out.append(f"declare {res(r, raises)} @rt_{n}({'ptr, ' if a else ''}i64, ptr)")
    out.append("declare i64 @rt_par(ptr, ptr, i64, i64, ptr, i64, ptr, i64, ptr, ptr)")
    out.append("@K = global [%d x ptr] zeroinitializer" % max(1, len(funcs.table)))
    out.append("declare void @rt_raise(i64, ptr) #1\ndeclare void @rt_dealloc(ptr)\ndeclare ptr @llvm.frameaddress.p0(i32)")
    out += [f"declare {{ i64, i1 }} @llvm.{o}.with.overflow.i64(i64, i64)" for o in OVF.values()]
    out += [f"declare double @llvm.{o}.f64(double)" for o in ("fabs", "sqrt")]
    out += [RELEASE, DROP_ANY, helpers(), *e.drops.values(), *code, "attributes #0 = { nounwind inlinehint }\nattributes #1 = { cold noinline nounwind }\nattributes #2 = { alwaysinline nounwind }\nattributes #3 = { nounwind inlinehint \"function-inline-threshold\"=\"1000\" }"]
    out.append('!1 = !{!"branch_weights", i32 1, i32 1048575}\n!2 = !{!"branch_weights", i32 1048575, i32 1}\n!3 = !{}\n!5 = !{!"fastpy"}')
    for k, t in enumerate(TAGS):
        out.append(f'!{10 + 2 * k} = !{{!{11 + 2 * k}, !{11 + 2 * k}, i64 0}}\n!{11 + 2 * k} = !{{!"{t}", !5, i64 0}}')
    src = "\n".join(out)
    if SHIFT:
        src = src.replace(" #0 {\n", " #0 align 64 {\n").replace("attributes #0 = {", f'attributes #0 = {{ "patchable-function-prefix"="{int(SHIFT)}"')
    return src


_ready = False


def machine(opt, cpu):
    global _ready
    if not _ready:
        if platform.machine() in ("x86_64", "AMD64"):    # it turns conditional moves back into branches, which costs far more than it gains when they are hard to predict
            ll.set_option("fastpy", "-x86-cmov-converter=false")
        ll.set_option("fastpy", "-inlinehint-threshold=800")                  # (much of a small function are the ways out, which are hardly ever taken)
        ll.initialize_native_target()
        ll.initialize_native_asmprinter()
        _ready = True
    t = ll.Target.from_default_triple()
    kw = dict(cpu=ll.get_host_cpu_name(), features=ll.get_host_cpu_features().flatten()) if cpu == "native" else {}
    return t.create_target_machine(opt=opt, reloc="pic", codemodel="default", **kw)


def optimize(src, opt=2, cpu=None):
    m = ll.parse_assembly(src)
    m.verify()
    tm = machine(opt, cpu)
    m.triple, m.data_layout = tm.triple, str(tm.target_data)
    if opt:
        pto = ll.create_pipeline_tuning_options(speed_level=opt)
        pto.loop_vectorization = pto.slp_vectorization = pto.loop_unrolling = opt > 1
        pb = ll.create_pass_builder(tm, pto)
        pb.getModulePassManager().run(m, pb)
    return m, tm


FRAME_AT = 56                                        # _PyInterpreterFrame.instr_ptr (rt_py.c tests it)


class Loaded:
    """Machine code in memory, all of it and its data in one block: LLVM's older loader (MCJIT) asks for the parts one by one, and ends the process if a large program
    leaves no room for them within 2 GB of each other (tests/test_far.py)."""
    jit, number = None, 0

    def __init__(self, data, known, src, names):
        if Loaded.jit is None:
            Loaded.jit = ll.create_lljit_compiler(machine(2, None), use_jit_link=True)
        lib = ll.JITLibraryBuilder().add_object_img(data)
        lib.add_current_process()                    # (memcpy, floor ...)
        for x in {*re.findall(r"@([\w.]+)", re.sub(r"(?m)^declare .*", "", src))} & known.keys():
            lib.import_symbol(x, known[x])
        if re.search(r"^@stale = ", src, re.M):
            names = [*names, "stale"]
        for x in names:
            lib.export_symbol(x)
        Loaded.number += 1
        self.code = lib.link(Loaded.jit, f"fastpy{Loaded.number}")

    def get_function_address(self, name):
        return self.code[name]
    get_global_value_address = get_function_address


def compile_(funcs, addresses, opt=2, cpu=None, cache=None):
    """-> {entry name: address}, address of the table of objects, object that keeps the code alive.
    cache: directory in which machine code is kept for the next run."""
    known = {"rt_" + n: a for n, a in addresses.items()}
    from .driver import runtime
    known.update(runtime().helpers)
    from .._build import added, base, used
    known["rt_unstack"] = runtime().objects["unstack"]
    known["rt_expect"] = runtime().objects["expect"]
    known["rt_none"] = id(None)
    known["rt_int"] = id(int)
    known["rt_float"] = id(float)
    known["rt_structmeta"] = id(base().StructMeta)
    known["rt_epoch_at"] = base().api + layout()["epoch"]
    src, file, data = text(funcs), None, None
    if cache:
        import hashlib
        import os
        tm = machine(opt, cpu)
        key = hashlib.sha256(f"{src}\0{opt} {ll.get_host_cpu_name()} {ll.get_host_cpu_features().flatten()} {cpu} {ll.llvm_version_info} cmov inline800 int1".encode()).hexdigest()[:32]
        file = os.path.join(cache, f"n{key}.o")
        try:
            with open(file, "rb") as f:
                data = f.read()
            data = data if data[:4] == b"\x7fELF" else None              # (a disk was full)
            used(file)
        except FileNotFoundError:
            pass
    if data is None:
        m, tm = optimize(src, opt, cpu)
        if file:
            data = tm.emit_object(m)
            os.makedirs(cache, exist_ok=True)
            with open(f"{file}.{os.getpid()}.{threading.get_ident()}", "wb") as f:
                f.write(data)
            os.replace(f.name, file)
            added()
    if data is None:
        data = tm.emit_object(m)
    names = {n: "fp_" + n.replace("$", "_").replace(".", "_") for n, f in funcs.items() if f.entry}
    code = Loaded(data, known, src, [*names.values(), "K"])
    return {n: code.get_function_address(x) for n, x in names.items()}, code.get_global_value_address("K"), code
