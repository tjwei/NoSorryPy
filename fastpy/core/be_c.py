"""IR -> C -> shared object.  The same instructions as be_llvm, for comparison and debugging."""
import ctypes
import hashlib
import os
import subprocess

from .ir import ARRAY, BOOL, BYTES, CHAR, EXC, FLOAT, INT, NONE, RT, CSTR, VRT, Block, Const, ELEM, LIMITS, head, is_buf, plain_list, stored

from .stack import BIAS

HEAD = """typedef long i64; typedef unsigned long u64; typedef double f64; typedef unsigned char u8;
typedef long long ei; /* list items: another type than the list header, so the compiler knows they do not overlap */
typedef struct { unsigned rc, rc2; void *type; i64 n, cap; void *data; char dt; } *L;
typedef struct { unsigned rc, rc2; void *type; i64 n; void *data; i64 cap; } *P;   /* an ordinary list */
typedef void *O; typedef const char *S;
typedef union { i64 i; f64 f; u8 b; O o; } cell; typedef struct { u64 h; cell k, v; } Ent;
typedef struct { unsigned rc, rc2; void *type; i64 used, nent, cap; Ent *ent; int *idx; u64 mask; } *D;
typedef struct { i64 e; i64 v; } Ri; typedef struct { i64 e; f64 v; } Rf; typedef struct { i64 e; u8 v; } Rb; typedef struct { i64 e; void *v; } Ro; typedef struct { i64 e; } Rn;
#define COLD(x) __builtin_expect(!!(x),0)
#define INL static inline __attribute__((always_inline,unused))
typedef struct { char*p; i64 n[1],s[1]; } B1; typedef struct { char*p; i64 n[2],s[2]; } B2; typedef struct { char*p; i64 n[3],s[3]; } B3; typedef struct { char*p; i64 n[4],s[4]; } B4;
#define ITEM(T,p,o) (*(T __attribute__((may_alias,aligned(1)))*)((p)+(o)*(i64)sizeof(T)))
INL i64 fmod_(i64 a,i64 b){ i64 r=a%b; return r&&(r^b)<0?r+b:r; }
INL i64 fdiv_(i64 a,i64 b){ i64 q=a/b,r=a%b; return q-(r&&(r^b)<0); }
INL u64 rangelen(i64 lo,i64 hi,i64 s){ i64 a=s>0?lo:hi,b=s>0?hi:lo; u64 t=s>0?(u64)s:-(u64)s; return a<b?((u64)b-(u64)a-1)/t+1:0; }
"""
HELPERS = """
#define TYPE(o) (((L)(o))->type)
INL void retain(O o){ int*r=o; if(*r>=0) ++*r; }
INL i64 char_at(O s,i64 i){ unsigned st=*(unsigned*)((char*)s+%(str_state)d); char*d=(char*)s+(st&%(str_ascii)du?%(str_data1)d:%(str_data)d); int k=(st>>%(str_kind)d)&7; return k==1?((u8*)d)[i]:k==2?((unsigned short*)d)[i]:((unsigned*)d)[i]; }
INL i64 byte_at(O s,i64 i){ return ((u8*)s+%(bytes_data)d)[i]; }
INL O item_of(O s,i64 i){ return ((O*)((char*)s+%(tuple_items)d))[i]; }
INL O field(O o,i64 k){ return (char*)o+16+8*k; }
static O find_int(D d,i64 k){ if(!d->idx) return 0; u64 h=(u64)k*0x9E3779B97F4A7C15ul; h=(h^(h>>32))&0x7fffffffffffffffl; u64 i=h&d->mask;
  for(;;){ int e=d->idx[i]; if(e==-1) return 0; if(e>=0&&d->ent[e].h==h&&d->ent[e].k.i==k) return &d->ent[e]; i=(i+1)&d->mask; } }
"""
CT = {INT: "i64", CHAR: "i64", FLOAT: "f64", BOOL: "u8", CSTR: "S", NONE: "void"}
ITEM = {INT: "ei", FLOAT: "f64", BOOL: "u8"}
BIN = dict(fadd="+", fsub="-", fmul="*", fdiv="/", iand="&", ior="|", ixor="^", band="&", bor="|", bxor="^")
SYM = dict(iadd="+", isub="-", imul="*")
CMP = dict(lt="<", le="<=", eq="==", ne="!=", gt=">", ge=">=", ult="<")


def ct(t):
    if is_buf(t):
        return f"B{t[2]}"
    if head(t) == "rec":
        return rs(t)
    return CT.get(t, "O") if type(t) is str else "O"


def rs(t):
    if head(t) == "rec":
        return "T" + "".join(LETTER.get(x, "o") for x in t[1:])
    return {INT: "Ri", FLOAT: "Rf", BOOL: "Rb", NONE: "Rn"}.get(t, "Ro")


LETTER = {INT: "i", FLOAT: "f", BOOL: "b"}
CELL = {INT: "i", FLOAT: "f", BOOL: "b"}


def quote(s):
    return '"' + "".join(chr(c) if 32 <= c < 127 and c not in b'"\\?' else f"\\{c:03o}" for c in s.encode()) + '"'


class Emit:
    def __init__(self, funcs):
        self.funcs = funcs

    def head(self, f):
        if f.entry:
            return f"O fp_{f.name.replace('$', '_').replace('.', '_')}({'' if f.entry == 'jit' else 'O self,'}O*args,i64 nargs)"
        return f"static {rs(f.ret)} fp_{f.name.replace('.', '__')}({', '.join(f'{ct(t)} {self.x(n)}' for n, t in f.params) or 'void'})"

    def x(self, name):
        return "v_" + "".join(c if c.isalnum() and c.isascii() else f"_{ord(c):x}_" for c in name)

    def func(self, f):
        self.f, self.out = f, [self.head(f) + "{"]
        ps = {n for n, _ in f.params}
        self.out += [f"{ct(t)} {self.x(n)}={'{0}' if is_buf(t) else 0};" for n, t in f.locals.items() if n not in ps]
        self.places, at = {}, len(self.out)          # number -> fields, of the objects on the stack
        for b in f.blocks:
            self.out.append(f"{b.name}:;")
            for i in [*b.ins, b.term]:
                getattr(self, "o_" + i.op, self.generic)(i)
        self.out[at:at] = [f"_Alignas(16) i64 place{n}[{k + 2}];" for n, k in self.places.items()]
        self.out.append("}")
        return "\n".join(self.out)

    def v(self, a):
        if isinstance(a, Const):
            if a.v is None:
                return f"({ct(a.ty)}){{0}}" if is_buf(a.ty) else "((O)0)"
            if a.ty == CSTR:
                return quote(a.v)
            if a.ty == FLOAT:
                return "__builtin_nan(\"\")" if a.v != a.v else "(-__builtin_inf())" if a.v == float("-inf") else "__builtin_inf()" if a.v == float("inf") else f"({a.v.hex()})"
            return str(int(a.v)) if a.ty == BOOL else "(-9223372036854775807l-1)" if a.v == -2**63 else f"({a.v}l)"
        return f"t{a.n}"

    def w(self, s):
        self.out.append(s)

    def set(self, i, code):
        self.w(f"{ct(i.dst.ty)} t{i.dst.n}={code};")

    def fail(self, cond, i, exc, msg):
        if i.err is None:
            return
        self.w(f"if(COLD({cond})){{ rt_raise({EXC.index(exc)},{quote(msg)}); goto {i.err.name}; }}")

    def generic(self, i):
        self.set(i, f"{self.v(i.args[0])}{BIN[i.op]}{self.v(i.args[1])}")

    def o_load(self, i):
        self.set(i, self.x(i.mode))

    def o_store(self, i):
        self.w(f"{self.x(i.mode)}={self.v(i.args[0])};")

    def o_copy(self, i):
        self.set(i, self.v(i.args[0]))

    def arith(self, i):
        a, b = map(self.v, i.args)
        if i.mode == "trap":
            self.w(f"i64 t{i.dst.n}; if(COLD(__builtin_s{dict(iadd='add', isub='sub', imul='mul')[i.op]}l_overflow({a},{b},&t{i.dst.n}))){{ rt_raise(0,\"native int overflow\"); goto {i.err.name}; }}")
        elif i.mode == "wrap":
            self.set(i, f"(i64)((u64){a}{SYM[i.op]}(u64){b})")
        else:
            self.set(i, f"{a}{SYM[i.op]}{b}")

    o_iadd = o_isub = o_imul = arith

    def divide(self, i):
        a, b = map(self.v, i.args)
        if i.mode == "trap":
            self.fail(f"{b}==0", i, "ZeroDivisionError", "division by zero")
            if i.op == "idiv":
                self.fail(f"{b}==-1&&{a}==-9223372036854775807l-1", i, "OverflowError", "native int overflow")
            else:
                b = f"({b}==-1?1:{b})"
        self.set(i, f"f{i.op[1:]}_({a},{b})")

    o_idiv = o_imod = divide

    def o_ishl(self, i):
        a, b = map(self.v, i.args)
        self.set(i, f"(i64)((u64){a}<<{b})")
        if i.mode == "trap":
            self.fail(f"(t{i.dst.n}>>{b})!={a}", i, "OverflowError", "native int overflow")

    def o_ishr(self, i):
        self.set(i, f"{self.v(i.args[0])}>>{self.v(i.args[1])}")

    def o_fneg(self, i):
        self.set(i, f"-{self.v(i.args[0])}")

    def o_fabs(self, i):
        self.set(i, f"__builtin_{i.op}({self.v(i.args[0])})")

    def o_fsqrt(self, i):
        self.set(i, f"__builtin_sqrt({self.v(i.args[0])})")

    def o_icmp(self, i):
        u = "(u64)" if i.mode == "ult" else ""
        self.set(i, f"{u}{self.v(i.args[0])}{CMP[i.mode]}{u}{self.v(i.args[1])}")

    o_fcmp = o_icmp

    def o_bnot(self, i):
        self.set(i, f"!{self.v(i.args[0])}")

    def o_select(self, i):
        self.set(i, "{}?{}:{}".format(*map(self.v, i.args)))

    def o_i2f(self, i):
        self.set(i, f"(f64){self.v(i.args[0])}")

    def o_f2i(self, i):
        self.set(i, f"(i64){self.v(i.args[0])}")

    def o_b2i(self, i):
        self.set(i, self.v(i.args[0]))

    def o_rangelen(self, i):
        self.set(i, "(i64)rangelen({},{},{})".format(*map(self.v, i.args)))

    def o_llen(self, i):
        l = self.v(i.args[0])
        self.set(i, f"{l}?((L){l})->n:0" if i.mode == "null" else f"((L){l})->n")

    def o_lcap(self, i):
        self.set(i, f"(({'P' if plain_list(i.args[0].ty) else 'L'}){self.v(i.args[0])})->cap")

    def o_lsetlen(self, i):
        self.w(f"((L){self.v(i.args[0])})->n={self.v(i.args[1])};")

    def item(self, i):
        return f"(({ITEM.get(stored(i.args[0].ty[1]), 'O')}*)(({'P' if plain_list(i.args[0].ty) else 'L'}){self.v(i.args[0])})->data)[{self.v(i.args[1])}]"

    def o_lget(self, i):
        self.set(i, self.item(i))

    def o_lset(self, i):
        self.w(f"{self.item(i)}={self.v(i.args[2])};")

    def element(self, i):
        return f"(({ELEM[ARRAY[i.args[0].ty[1]]][2]}*)((P){self.v(i.args[0])})->data)[{self.v(i.args[1])}]"

    def o_aget(self, i):
        self.set(i, self.element(i))

    def o_aset(self, i):
        self.w(f"{self.element(i)}={self.v(i.args[2])};")

    def o_index(self, i):
        a, n = map(self.v, i.args)
        self.set(i, f"{a}<0?{a}+{n}:{a}")
        self.fail(f"(u64)t{i.dst.n}>=(u64){n}", i, "IndexError", {"buf": "buffer index", "string": "string index", "bytes": "index", "tuple": "tuple index", "pop": "pop index", "array": "array index", "array assignment": "array assignment index", "list assignment": "list assignment index"}.get(i.mode, "list index") + " out of range")

    def o_blen(self, i):
        self.set(i, f"{self.v(i.args[0])}.n[{i.mode}]")

    def cell(self, i):
        b, (_, e, nd, strided) = self.v(i.args[0]), i.args[0].ty
        o = ""
        for k, x in enumerate(map(self.v, i.args[1:1 + nd])):
            o = (o and o + "+") + f"{x}*{b}.s[{k}]" if strided else f"({o})*{b}.n[{k}]+{x}" if o else x
        return f"ITEM({ELEM[e][2]},{b}.p,{o})"

    def o_bget(self, i):
        self.set(i, self.cell(i) + ("!=0" if i.args[0].ty[1] == "bool" else ""))

    def o_bset(self, i):
        self.w(f"{self.cell(i)}={self.v(i.args[-1])};")

    def o_bslice(self, i):
        b, lo, n = map(self.v, i.args)
        t = i.args[0].ty
        self.set(i, b)
        self.w(f"t{i.dst.n}.p+={lo}*{ELEM[t[1]][3]}{f'*{b}.s[0]' if t[3] else ''}; t{i.dst.n}.n[0]={n};")

    def o_bufval(self, i):
        self.set(i, f"*({ct(i.dst.ty)}*){self.v(i.args[0])}")

    def o_fits(self, i):
        v, (lo, hi) = self.v(i.args[0]), LIMITS[i.mode]
        self.fail(f"(u64){v}-(u64)({lo}l)>{hi - lo}ul", i, "ValueError", f"value does not fit {i.mode}")
        self.set(i, v)

    def o_inrange(self, i):
        d, n = f"t{i.dst.n}", self.v(i.args[2])
        self.w(f"u8 {d}; {{ i64 a={self.v(i.args[0])},b={self.v(i.args[1])}; u8 bad=0;")
        for s, off in i.args[3:]:
            f = "add" if s.v > 0 else "sub"
            self.w(f"bad|=__builtin_s{f}l_overflow(a,{self.v(off)},&a); bad|=__builtin_s{f}l_overflow(b,{self.v(off)},&b);")
        self.w(f"{d}=!bad&(a>=0)&(b<{n}); }}")

    def o_retain(self, i):
        self.w((f"if({self.v(i.args[0])}) " if i.mode == "null" else "") + f"retain({self.v(i.args[0])});")

    def o_release(self, i):
        l = self.v(i.args[0])
        if i.mode:                                   # perhaps the last one for an object on the stack (stack.py)
            self.w(f"if({l}&&*(int*){l}>=0){{ int c=--*(int*){l}; if(c==0) rt_dealloc({l}); else if(c=={BIAS}) rt_unstack({l}); }}")
            return
        self.w(f"if({l}&&*(int*){l}>=0&&--*(int*){l}==0) rt_dealloc({l});")

    def o_place(self, i):
        self.places[i.mode[0]] = i.mode[1]
        self.set(i, f"(O)place{i.mode[0]}")

    def o_at(self, i):
        self.w(f"*(i64 *)({self.v(i.args[0])} + 56) = {self.v(i.args[1])} + {2 * i.mode};")       # (as in be_llvm.py)

    def o_moves(self, i):
        self.set(i, "*rt_moves")

    def o_ticks(self, i):
        self.set(i, "*rt_ticks")

    def o_tick(self, i):
        self.w("++*rt_ticks;")

    def o_lapse(self, i):
        p = self.v(i.args[0])
        self.w(f"if({p}&&*(int*){p}==1) ++*rt_ticks;")

    def o_vacant(self, i):
        if i.mode:
            self.w(f"rt_expect(*(int*){self.v(i.args[0])});")
            return
        self.w(f"*(int*){self.v(i.args[0])}={BIAS};")

    def o_fresh(self, i):
        p = self.v(i.args[0])
        self.w(f"*(int*){p}={BIAS + 1}; *(O*)((char*){p}+8)={self.v(i.args[1])}; __builtin_memset((char*){p}+16,0,{8 * len(i.mode)});")

    def o_number(self, i):
        p, t, v = map(self.v, i.args)
        self.w(f"*(int*){p}={BIAS + 1}; *(O*)((char*){p}+8)={t}; *({ct(i.mode)}*)((char*){p}+16)={v};")

    def o_peek(self, i):
        o = self.v(i.args[0])
        self.finish_call(i, f"*(int*){o}>={BIAS}?({rs(i.mode)}){{0,*({ct(i.mode)}*)((char*){o}+16)}}:rt_unbox_{i.mode}({o})", i.mode, True)

    def o_moved(self, i):
        v, p = map(self.v, i.args)
        self.set(i, f"(O){v}==(O){p}?*(O*)((char*){p}+16):(O){v}")

    # ---- objects
    def o_konst(self, i):
        self.set(i, f"K[{i.mode}]")

    def o_cget(self, i):
        self.set(i, f"{'byte' if i.args[0].ty == BYTES else 'char'}_at({self.v(i.args[0])},{self.v(i.args[1])})")

    def o_tget(self, i):
        self.set(i, f"item_of({self.v(i.args[0])},{self.v(i.args[1])})")

    def get(self, i, p):
        self.set(i, f"((cell*)({p}))->{CELL.get(i.dst.ty, 'o')}")

    def put(self, p, v):
        self.w(f"((cell*)({p}))->{'i' if v.ty == BOOL else CELL.get(v.ty, 'o')}={self.v(v)};")

    def o_fget(self, i):
        self.get(i, f"field({self.v(i.args[0])},{i.mode})")

    def o_fset(self, i):
        self.put(f"field({self.v(i.args[0])},{i.mode})", i.args[1])

    def o_same(self, i):
        self.set(i, f"(O){self.v(i.args[0])}==(O){self.v(i.args[1])}")

    def o_sole(self, i):
        self.set(i, f"(*(int *){self.v(i.args[0])}&~{BIAS}) == 1")

    def o_isnull(self, i):
        self.set(i, f"!{self.v(i.args[0])}")

    def o_tyof(self, i):
        self.set(i, f"TYPE({self.v(i.args[0])})")

    def is_a(self, i):
        o, t = self.v(i.args[0]), self.v(i.args[1])
        how = i.mode[1] if head(i.mode) == "opt" else i.mode
        c = f"TYPE({o})==TYPE({t})&&((void**){o})[5]==((void**){t})[5]" if head(how) == "array" else f"TYPE({o})=={t}"
        c += f"&&((L){o})->n=={how[1]}" if head(how) == "tuple" else f"||rt_isa({o},{t},{how[1]})" if head(how) == "obj" else ""
        return f"({o}=={self.v(i.args[-1])}||{c})" if head(i.mode) == "opt" else f"({c})"

    def o_typeis(self, i):
        self.set(i, self.is_a(i))

    def o_chkty(self, i):
        how = i.mode[1] if head(i.mode) == "opt" else i.mode
        name = how[2] if head(how) == "tuple" and len(how) == 3 else f"a tuple of {how[1]}" if head(how) == "tuple" else how[-1] if isinstance(how, tuple) else how
        o = self.v(i.args[0])
        say = 'rt_raise(0,"native int overflow")' if i.other else f"rt_bad_type({o},{quote(name + (' or None' if head(i.mode) == 'opt' else ''))})"
        self.w(f"if(COLD(!{self.is_a(i)})){{ {say}; goto {i.err.name}; }}")
        self.set(i, o)

    def o_nfind(self, i):
        self.set(i, f"find_int({self.v(i.args[0])},{self.v(i.args[1])})")

    def o_eat(self, i):
        self.set(i, f"&((D){self.v(i.args[0])})->ent[{self.v(i.args[1])}]")

    def o_ecount(self, i):
        self.set(i, f"((D){self.v(i.args[0])})->nent")

    def o_elive(self, i):
        self.set(i, f"((Ent*){self.v(i.args[0])})->h!=~0ul")

    def o_ekey(self, i):
        self.get(i, f"&((Ent*){self.v(i.args[0])})->k")

    def o_eget(self, i):
        self.get(i, f"&((Ent*){self.v(i.args[0])})->v")

    def o_eset(self, i):
        self.put(f"&((Ent*){self.v(i.args[0])})->v", i.args[1])

    def o_vrt(self, i):
        first, t, raises = VRT[i.mode]
        args = i.args[1:] if first else i.args
        self.finish_call(i, f"rt_{i.mode}({self.v(i.args[0]) + ',' if first else ''}{len(args)},(O[]){{{','.join(map(self.v, args)) or '0'}}})", t, raises)

    def o_part(self, i):
        self.set(i, f"{self.v(i.args[0])}.v{i.mode}")

    def finish_call(self, i, code, t, raises):
        if not raises:
            self.w(code + ";") if t == NONE else self.set(i, code)
            return
        n = i.dst.n if i.dst else f"_{id(i)}"
        self.w(f"{rs(t)} r{n}={code};" + (f" if(COLD(r{n}.e)) goto {i.err.name};" if i.err else ""))
        if i.dst:
            self.set(i, f"r{n}" if head(t) == "rec" else f"r{n}.v")

    def o_call(self, i):
        self.finish_call(i, f"fp_{i.mode.replace('.', '__')}({','.join(map(self.v, i.args))})", self.funcs[i.mode].ret, True)

    def o_rt(self, i):
        if i.mode == "stale":                        # (nothing is replaced: this back end is for comparisons)
            self.set(i, "0")
            return
        _, t, raises = RT[i.mode]
        self.finish_call(i, f"rt_{i.mode.replace('unbox', 'want') if i.other else i.mode}({','.join(map(self.v, i.args))})", t, raises)

    def o_arg(self, i):
        self.set(i, f"args[{self.v(i.args[0])}]")

    def o_nargs(self, i):
        self.set(i, "nargs")

    def o_raiseif(self, i):
        self.fail(self.v(i.args[0]), i, i.args[1].v, i.args[2].v)

    def o_stackcheck(self, i):
        self.fail("(u64)__builtin_frame_address(0)-rt_stack_lo[0]>=rt_stack_lo[1]&&rt_too_deep((i64)__builtin_frame_address(0))", i, "RecursionError", "maximum recursion depth exceeded")

    def o_br(self, i):
        self.w(f"goto {i.args[0].name};")

    def o_cbr(self, i):
        c, a, b = i.args
        c = self.v(c)
        self.w(f"if({f'COLD({c})' if a.cold > b.cold else f'__builtin_expect({c},1)' if b.cold > a.cold else c}) goto {a.name}; else goto {b.name};")

    def o_ret(self, i):
        t = self.f.ret
        self.w(f"return {self.v(i.args[0])};" if self.f.entry else "return (Rn){0};" if t == NONE else f"return ({rs(t)}){{0,{','.join(map(self.v, i.args))}}};")

    def o_reterr(self, i):
        self.w("return 0;" if self.f.entry else f"return ({rs(self.f.ret)}){{1}};")

    def o_unreachable(self, i):
        self.w("__builtin_unreachable();")


def text(funcs):
    from .be_llvm import layout
    out, bind = [HEAD, HELPERS % layout()], []
    recs = {rs(f.ret): f.ret for f in funcs.values() if head(f.ret) == "rec"}
    out += [f"typedef struct {{ i64 e; {' '.join(f'{ct(x)} v{k};' for k, x in enumerate(t[1:]))} }} {n};" for n, t in recs.items()]
    every = [*RT.items(), ("dealloc", (["obj"], NONE, False)), ("unstack", (["obj"], NONE, False)), ("expect", ([INT], NONE, False)), ("raise", ([INT, CSTR], NONE, False)), *((n, ([*(["obj"] if a else []), INT, "obj"], r, e)) for n, (a, r, e) in VRT.items() if n not in ("yield", "yield_raw"))]
    for n, (a, r, raises) in every:
        cold = "__attribute__((cold)) " if n == "raise" else ""
        out.append(f"static {cold}{rs(r) if raises else ct(r)} (*rt_{n})({','.join(map(ct, a)) or 'void'});")
        bind.append(n)
    out.append(f"static u64*rt_stack_lo; static i64*rt_moves,*rt_ticks; O K[{max(1, len(funcs.table))}];")
    bind += ["stack_lo", "moves", "ticks"]
    out.append("void fp_bind(void**t){" + "".join(f"*(void**)&rt_{n}=t[{k}];" for k, n in enumerate(bind)) + "}")
    e = Emit(funcs)
    out += [e.head(f) + ";" for f in funcs.values()] + [e.func(f) for f in funcs.values()]
    return "\n".join(out), bind


def compile_(funcs, addresses, opt=2, cpu=None, cc="gcc"):
    from ..engine import CACHE
    src, bind = text(funcs)
    cmd = [cc, f"-O{opt}", *(["-march=native"] if cpu == "native" else []), "-shared", "-fPIC", "-DNDEBUG", "-ffp-contract=off", "-fno-math-errno", "-fwrapv", "-w", "-x", "c", "-"]
    d = os.path.join(CACHE, "core")
    so = os.path.join(d, hashlib.sha256("\0".join([src, *cmd]).encode()).hexdigest()[:20] + ".so")
    if not os.path.exists(so):
        os.makedirs(d, exist_ok=True)
        tmp = f"{so}.{os.urandom(6).hex()}"
        r = subprocess.run([*cmd, "-o", tmp], input=src, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"C compiler failed:\n{r.stderr[:3000]}")
        os.replace(tmp, so)
    lib = ctypes.CDLL(so)
    lib.fp_bind((ctypes.c_void_p * len(bind))(*(addresses[n] for n in bind)))
    return {n: ctypes.cast(getattr(lib, "fp_" + n.replace("$", "_").replace(".", "_")), ctypes.c_void_p).value for n, f in funcs.items() if f.entry}, ctypes.addressof(ctypes.c_void_p.in_dll(lib, "K")), lib
