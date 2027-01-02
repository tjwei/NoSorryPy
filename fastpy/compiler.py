"""AST -> typed C.  Type inference and code generation are the same pass, repeated
over the whole unit until no variable, parameter or return type changes."""
import ast
import collections.abc
import builtins
import copy
import math
import os
import re
import types as pytypes
import typing

from . import MODE, i64, i32, u64, u8

_rt = None                      # set by engine
LEVEL = ("off", "boxed", "guarded", "tagged", "scalar", "native", "wrap").index("tagged" if MODE == "plain" else MODE)
PLAIN = MODE == "plain"
CHECK = os.environ.get("FASTPY_CHECK") == "1"      # debugging: re-verify accesses whose checks were hoisted out of loops
UNBOX_FLOAT = LEVEL >= 3
TAGGED = LEVEL >= 3             # unannotated/bigint-capable ints are tagged words
NATIVE_INT = LEVEL >= 4 and os.environ.get("FASTPY_INT") != "python"      # ablation: native containers, but every int (and loop index) keeps Python semantics
NATIVE_CONTAINERS = LEVEL >= 5
CFLAGS = (["-DFP_INLINE_OBJ"] if LEVEL >= 2 else []) + (["-DFP_WRAP"] if MODE == "wrap" else [])


from . import _match
from .lower import Bind, Closure, Lifted, Unsupported, all_args, lower


class Bottom(Exception):
    """A type is not known yet in this inference round."""


class Opt:                      # marker used by nlist[...] | None
    def __class_getitem__(cls, t):
        return pytypes.GenericAlias(cls, (t,))


# ---------------------------------------------------------------- types
I64, U64, F64, BOOL, INT, OBJ, NONE, LIT, STR, BYTES = [(k,) for k in "i64 u64 f64 bool int obj none lit str bytes".split()]
NATIVE = {I64, U64, F64, BOOL, INT}
INTS = {I64, U64, BOOL, INT, LIT}
CTY = {I64: "i64", U64: "u64", F64: "f64", BOOL: "int", INT: "tint"}
ERRV = {I64: "ERR_I64", U64: "(u64)ERR_I64", F64: "ERR_F64", BOOL: "2", INT: "ERR_TINT"}


VTS = {}                        # C struct types of all-scalar tuples, which are passed around by value


CELL = ("cell",)                 # parameter: a variable shared with the function around this one


def cty(t):
    if t[0] == "vt":
        n = "tup_" + "".join(STORE[x] if x != BOOL else "b" for x in t[1:])
        VTS[n] = "typedef struct{ " + " ".join(f"{CTY[x]} f{i};" for i, x in enumerate(t[1:])) + f" }} {n};"
        return n
    return CTY.get(t, "PyObject*")


def errv(t):
    if t[0] == "vt":
        return f"(({cty(t)}){{{ERRV[t[1]]}}})"
    return ERRV.get(t, "NULL")


STORE = {I64: "i", U64: "u", F64: "d", BOOL: "?", INT: "t"}      # struct field codes


def isref(t):
    return t not in NATIVE and t != LIT and t[0] != "vt"


def norm(t):
    """Weaken a type to what the current mode may specialise on."""
    if t in (I64, U64, INT, BOOL, LIT):
        if not TAGGED:
            return OBJ
        if t in (I64, U64) and not NATIVE_INT:
            return INT
    elif t == F64 and not UNBOX_FLOAT:
        return OBJ
    elif t[0] in ("list", "tuple", "opt", "dict", "gen", "vtup"):
        r = (t[0], *(x and norm(x) for x in t[1:]))
        if t[0] == "tuple" and NATIVE_CONTAINERS and NATIVE_INT and 1 < len(r) <= 9 and all(x in (I64, F64, BOOL) for x in r[1:]):
            return ("vt", *r[1:])
        return r
    elif t[0] == "nlist" and not NATIVE_CONTAINERS:
        return ("list", norm(t[2]))
    elif t[0] == "ndict" and not NATIVE_CONTAINERS:
        return ("dict", norm(t[3]), norm(t[4]))
    return t


VARIED = set()                  # field names that have another type in a class below
LOOSE = set()                   # field names that were assigned before their type could be resolved


def show(t):
    return t[1].__name__ if t[0] == "struct" else f"native {t[0][1:]}" if t[0] in ("nlist", "ndict") else t[0]


def isa(c, cls, k):
    """C test: is object c an instance of struct class cls (constant k)?"""
    d = sum(is_struct(b) for b in cls.__mro__) - 1
    return f"fp_isa({c},(PyTypeObject*){k},{d})" if d < 8 else f"PyObject_TypeCheck({c},(PyTypeObject*){k})"


def subclasses(c):
    return [c] + [x for s in type.__subclasses__(c) for x in subclasses(s)]


def is_struct(c):
    return isinstance(c, type) and hasattr(c, "__fp_fields__")


def below(cls):
    """All classes that inherit from cls"""
    for s in type.__subclasses__(cls):
        if "__fp_temp__" not in s.__dict__:
            yield s
        yield from below(s)


def of_ann(a, g, nat=False):
    """Annotation object -> type (before norm); unknown annotations mean OBJ."""
    if isinstance(a, str):
        try:
            a = eval(a, g)
        except Exception:
            return OBJ
    if isinstance(a, typing.ForwardRef):
        return of_ann(a.__forward_arg__, g, nat)
    if a in (i64, i32, u8) if isinstance(a, type) else False:
        return I64
    if a is u64:
        return U64
    if a is float:
        return F64
    if a is int:
        return I64 if nat else INT
    if a is bool:
        return BOOL
    if a is str:
        return STR
    if a is bytes:
        return BYTES
    if a is None or a is type(None):
        return NONE
    if a is list:
        return ("list", OBJ)
    if a is dict:
        return ("dict", OBJ, OBJ)
    if is_struct(a):
        return ("struct", a, False)
    if nat and NATIVE_CONTAINERS and typing.get_origin(a) in (list, dict):      # @native: standard hints mean native storage
        x = typing.get_args(a)
        if typing.get_origin(a) is list:
            c = storage(x[0], g=g, nat=True)             # a list of objects is an ordinary Python list
            return ("nlist", c, of_ann(x[0], g, True)) if c != "O" else ("list", of_ann(x[0], g, True))
        kc, vc = storage(x[0], key=True, g=g, nat=True), storage(x[1], cell=True, g=g, nat=True)
        return ("ndict", kc, vc, of_ann(x[0], g, True), of_ann(x[1], g, True)) if kc + vc != "OO" else ("dict", of_ann(x[0], g, True), of_ann(x[1], g, True))
    k = getattr(a, "kind", None)
    if k == "nlist":
        return ("nlist", storage(a.args[0], g=g), of_ann(a.args[0], g))
    if k == "ndict":
        return ("ndict", storage(a.args[0], key=True, g=g), storage(a.args[1], cell=True, g=g), of_ann(a.args[0], g), of_ann(a.args[1], g))
    o = typing.get_origin(a)
    if o is list:
        return ("list", of_ann(typing.get_args(a)[0], g, nat))
    if o is dict:
        return ("dict", *(of_ann(x, g, nat) for x in typing.get_args(a)))
    if o is tuple and len(typing.get_args(a)) == 2 and typing.get_args(a)[1] is Ellipsis:
        return ("vtup", of_ann(typing.get_args(a)[0], g, nat))
    if o is tuple and Ellipsis not in typing.get_args(a):
        return ("tuple", *(of_ann(x, g, nat) for x in typing.get_args(a)))
    if o in (collections.abc.Iterator, collections.abc.Iterable, collections.abc.Generator) and typing.get_args(a):
        return ("gen", of_ann(typing.get_args(a)[0], g, nat))
    if o is typing.Final:
        return of_ann(typing.get_args(a)[0], g, nat)
    if o is typing.Union or o is pytypes.UnionType or o is Opt:
        ts = [of_ann(x, g, nat) for x in typing.get_args(a)]
        rest = [t for t in ts if t != NONE]
        if len(rest) == 1 and rest[0][0] == "struct":
            return ("struct", rest[0][1], True)
        if len(rest) == 1 and len(ts) == 2 and rest[0] != OBJ:
            return ("opt", rest[0])                      # "opt" and "uni" are objects with a hint about what to expect; uses check it
        if len(rest) > 1 and all(t[0] == "struct" for t in rest):
            return ("uni", *(t[1] for t in rest))
    return OBJ


def storage(a, key=False, cell=False, field=False, g=None, nat=False):
    """dtype code of a container element, dict cell or struct field."""
    t = of_ann(a, g or {}, nat)
    if field:
        t = norm(t)
        return STORE.get(t, "O")
    if key:
        return {I64: "i", U64: "u"}.get(t, "O")
    if cell:
        return {I64: "i", U64: "u", F64: "d", BOOL: "?"}.get(t, "O")
    if a is i32:
        return "w"
    if a is u8:
        return "B"
    return {I64: "i", U64: "u", F64: "d", BOOL: "?"}.get(t, "O")


def join(a, b):
    if a == b or b is None:
        return a
    if a is None:
        return b
    if a == LIT and b in (I64, U64, INT):
        return b
    if b == LIT and a in (I64, U64, INT):
        return a
    if {a, b} == {INT, I64}:
        return INT
    if a == NONE and b[0] == "struct":
        return ("struct", b[1], True)
    if b == NONE and a[0] == "struct":
        return ("struct", a[1], True)
    if a[0] == b[0] == "struct":
        for c in a[1].__mro__:
            if is_struct(c) and issubclass(b[1], c):
                return ("struct", c, a[2] or b[2])
    if a[0] == b[0] == "list":
        return ("list", OBJ if a[1] != b[1] else a[1])
    if a[0] == b[0] == "vt" and len(a) == len(b):
        j = [join(x, y) for x, y in zip(a[1:], b[1:])]
        return ("vt", *j) if all(x in (I64, F64, BOOL) for x in j) else OBJ
    if a[0] in ("struct", "uni") and b[0] in ("struct", "uni"):
        cs = list(dict.fromkeys(c for t in (a, b) for c in (t[1:2] if t[0] == "struct" else t[1:])))
        if len(cs) <= 4 and not any(t[0] == "struct" and t[2] for t in (a, b)):
            return ("uni", *cs)
    for x, y in ((a, b), (b, a)):
        if x[0] == "opt" and (y == NONE or y == x[1]) or x[0] == "uni" and y[0] == "struct" and y[1] in x[1:] and not y[2]:
            return x
    return OBJ


def typeof(v, nat):
    """Observed type of an argument whose parameter has no annotation."""
    t = type(v)
    if t is int:
        return norm(I64 if nat and -2**63 <= v < 2**63 else INT)
    r = {float: F64, bool: BOOL, str: STR, bytes: BYTES, list: ("list", OBJ), dict: ("dict", OBJ, OBJ)}.get(t)
    if r:
        return norm(r)
    if is_struct(t):
        return ("struct", t, False)
    for c, nt in _rt.nlist_types.items():
        if t is nt:
            return ("nlist", c, {"i": I64, "w": I64, "B": I64, "u": U64, "d": F64, "?": BOOL, "O": OBJ}[c])
    return OBJ


class V:
    """A C rvalue. `tmp` names the owning temporary, if any; everything else is borrowed."""
    __slots__ = ("c", "t", "tmp", "lit", "rng")

    def __init__(self, c, t, tmp=None, lit=None, rng=None):
        self.c, self.t, self.tmp, self.lit = c, t, tmp, lit
        self.rng = rng                   # proven (min, max) of an int, when known


BINOPS = {ast.Add: ("add", "+"), ast.Sub: ("sub", "-"), ast.Mult: ("mul", "*"), ast.FloorDiv: ("fdiv", "//"), ast.Mod: ("mod", "%"),
          ast.BitAnd: ("and", "&"), ast.BitOr: ("or", "|"), ast.BitXor: ("xor", "^"), ast.LShift: ("shl", "<<"), ast.RShift: ("shr", ">>"),
          ast.Div: ("div", "/"), ast.Pow: ("pow", "**"), ast.MatMult: ("matmul", "@")}
OSLOW = {"add": "o_add", "sub": "o_sub", "mul": "o_mul", "fdiv": "PyNumber_FloorDivide", "mod": "PyNumber_Remainder", "and": "PyNumber_And",
         "or": "PyNumber_Or", "xor": "PyNumber_Xor", "shl": "PyNumber_Lshift", "shr": "PyNumber_Rshift", "div": "PyNumber_TrueDivide", "matmul": "PyNumber_MatrixMultiply"}
CMPS = {ast.Lt: ("lt", "<"), ast.LtE: ("le", "<="), ast.Eq: ("eq", "=="), ast.NotEq: ("ne", "!="), ast.Gt: ("gt", ">"), ast.GtE: ("ge", ">=")}
ELEM_C = {"i": "i64", "u": "u64", "d": "f64", "w": "int32_t", "B": "uint8_t", "?": "uint8_t", "O": "PyObject*"}
CELL_F = {"i": "i", "u": "u", "d": "d", "?": "i", "O": "o"}
MATH1 = {"sin": "sin", "cos": "cos", "tan": "tan", "atan": "atan", "exp": "exp", "log": "log", "asin": "asin", "acos": "acos", "sqrt": "sqrt", "fabs": "fabs"}


# Shadows: the length and data pointer of a list live in C locals (x_n, x_d) so loops need not reload
# them. Any emitted code that could run arbitrary Python, or change a list's length, is followed by a
# /*S*/ mark, which becomes a reload of every shadow in use.
_SAFE = r"Py_NewRef|Py_XNewRef|PyErr_\w+|Py_TYPE|PyUnicode_(?:READ_CHAR|GET_LENGTH|FromOrdinal|Equal)|PyBytes_\w+|PyList_GET_\w+|PyTuple_GET_\w+|PyDict_GET_SIZE|PyFloat_FromDouble|PyLong_From\w+|Py(?:Long|List|Dict|Float|Tuple|Unicode|Bytes|Bool)_Check(?:Exact)?|PyDict_GetItemWithError"
UNSAFE = re.compile(rf"\b(?!(?:{_SAFE})\()_?Py\w*\(|\bT_CLEAR\(|\bRT->(?!nlist\b)\w+|\b(?:o_|unbox_f64|tint_(?!i64)|truediv|str_ord)\w*\(|\b(f\d+_\w+)\(")
R30 = 2**30
# A reference borrowed from a field, list item or module variable stays valid across code that neither runs
# Python nor takes an object out of a container. Decrefs of temporaries only undo references the function took itself.
BUNSAFE = re.compile(rf"\b(?!(?:{_SAFE}|Py_CLEAR|Py_X?DECREF|Py_XSETREF\([tp]\d+,|PyTuple_New|PyTuple_SET_ITEM|PyList_New|PyList_SET_ITEM|PyList_Append)(?:\(|(?<=,)))_?Py\w*\("
                     r"|\bRT->(?!(?:nlist|ndict|struct_alloc|nlist_grow)\b)\w+|\b(?:o_|unbox_f64|str_ord|nd_find_s)\w*\(|/\*F\*/|\b(f\d+_\w+)\(")
NEWREF = re.compile(r"(t\d+)=Py_X?NewRef\((.*)\);(?:/\*S\*/)?")
ALLOC = re.compile(r"(\w+)=RT->struct_alloc\(\(PyTypeObject\*\)(K\[\d+\])\);(?:/\*S\*/)?")
INLINE = os.environ.get("FASTPY_NO_INLINE") != "1"         # ablations
BORROW = os.environ.get("FASTPY_NO_BORROW") != "1"
UNBOX_OBJ = os.environ.get("FASTPY_NO_SCALAR_REPLACE") != "1"


def safe_free(t):
    """Dropping a reference to such an object cannot run Python code."""
    return t in (STR, BYTES) or t[0] == "nlist" and (t[1] != "O" or safe_free(norm(t[2])))


def cid(s):
    return re.sub(r"\W", "_", s)


def mangle(name, owner):
    return name


class Fn:
    """Generates one C function (or the entry wrapper) for the current types."""

    def __init__(self, unit, info):
        self.u, self.info = unit, info
        self.g = unit.py.globals
        self.nat = bool(info and info.nat and NATIVE_INT)
        self.natc = bool(info and info.nat and NATIVE_CONTAINERS)      # list[...] hints mean native storage

    def reset(self):
        self.out, self.decls, self.live, self.free = [], [], [], {}
        self.nt = 0
        self.untyped = set()             # variables read whose type is still unknown
        self.nyield = 0
        self.scratch = set()             # permanent slots that never hold anything across a yield
        self.unused = None
        self.refs = []                   # ref temps needing cleanup on error
        self.perms = []                  # ref slots living across statements
        self.err = "error"
        self.loops = []
        self.defined = set()
        self.bottoms = 0
        self.exc = None
        self.shadow = {}                 # C variable -> type, for variables whose length/data are cached
        self.safe = set()                # temporaries holding objects that are safe to free
        self.small, self.proven, self.sticky = {}, {}, None      # facts inside a loop whose ranges were checked up front
        self.rtargets = {}               # targets of enclosing range loops -> known not to be negative
        self.checks = {}
        self.narrow = {}                 # variable -> struct type established by  assert isinstance(...)
        self.finals = []                 # enclosing try/finally blocks: (finalbody, err label outside, loop depth)
        self.args = None                 # parameter values while a callee is expanded in place
        self.stack = []                  # callees being expanded
        self.budget = 6000               # syntax nodes that may still be expanded into this function
        self.fresh = None                # (C name, fields stored so far) of an object under construction
        self.born = {}                   # temporary -> line that loaded or allocated it
        self.cell_refs = []              # shared variables on this function's stack that hold references
        self.objs = {}                   # uniquely named new objects -> class
        self.was_inlined = False

    # ---- small emit helpers
    def e(self, s):
        if s.endswith("/*NS*/"):                         # already contains its own mark
            self.out.append(s[:-6])
            return
        m = UNSAFE.search(s)
        while m and m[1] in self.u.pure:
            m = UNSAFE.search(s, m.end())
        self.out.append(s + "/*S*/" if m else s)

    def sh(self, o):
        """(length, data) C expressions of a list, str or bytes value; cached in locals when it is a variable."""
        if LEVEL >= 3 and not self.walrus and re.fullmatch(r"v_\w+|p\d+|h\d+", o.c) and o.t[0] in ("nlist", "str", "bytes", "list"):
            self.shadow[o.c] = o.t[0]
            return o.c + "_n", o.c + "_d"
        if o.t[0] == "nlist":
            return f"((NList*){o.c})->n", f"((NList*){o.c})->data"
        if o.t[0] == "list":
            return f"PyList_GET_SIZE({o.c})", f"((PyListObject*){o.c})->ob_item"
        return (f"PyUnicode_GET_LENGTH({o.c})", None) if o.t[0] == "str" else (f"PyBytes_GET_SIZE({o.c})", f"PyBytes_AS_STRING({o.c})")

    def sync(self, c):
        k = self.shadow.get(c)
        if k is None:
            return ""
        body = {"nlist": f"{c}_n=((NList*){c})->n;{c}_d=((NList*){c})->data;", "list": f"{c}_n=PyList_GET_SIZE({c});{c}_d=((PyListObject*){c})->ob_item;", "bytes": f"{c}_n=PyBytes_GET_SIZE({c});{c}_d=PyBytes_AS_STRING({c});",
                "str": f"{c}_n=PyUnicode_GET_LENGTH({c});{c}_d=PyUnicode_DATA({c});{c}_k=PyUnicode_KIND({c});"}[k]
        t = c.startswith("v_") and (self.declared.get(c[2:]) or self.vars.get(c[2:])) or None
        if t and self.rt_(t)[0] != k:                    # list | None: may hold something else at this point
            t = self.rt_(t)
            et = t[1][1] if t[0] == "opt" and t[1][0] == "nlist" else None
            ok = {"nlist": f"Py_TYPE({c})==RT->nlist['{et}']" if et else f"RT_IS_NLIST({c})", "list": f"PyList_CheckExact({c})", "bytes": f"PyBytes_CheckExact({c})", "str": f"PyUnicode_CheckExact({c})"}[k]
            return f"if({c}&&{ok}){{{body}}}"
        return f"if({c}){{{body}}}"

    def fail(self, cond):
        self.e(f"if(UNLIKELY({cond})) goto {self.err};")

    def raise_(self, cond, call):
        self.e(f"if(UNLIKELY({cond})){{ {call}; goto {self.err}; }}")

    def tmp(self, t):
        c = cty(t)
        pool = self.free.setdefault((c), [])
        if pool:
            n = pool.pop()
        else:
            n = f"t{self.nt}"
            self.nt += 1
            self.decls.append(f"{c} {n}={{0}};")
            if isref(t) or t == INT:
                self.refs.append((n, t == INT))
        self.safe.discard(n)
        self.live.append((n, c, isref(t) or t == INT))
        return n

    def perm(self, t):
        n = f"p{self.nt}"
        self.nt += 1
        self.decls.append(f"{cty(t)} {n}={{0}};")
        if isref(t) or t == INT:
            self.refs.append((n, t == INT))
            self.perms.append((n, t == INT))
        return n

    def bad_line(self, x):
        """Could running this line free an object that somebody else holds?"""
        m = BUNSAFE.search(x)
        while m and m[1] in self.u.nofree:
            m = BUNSAFE.search(x, m.end())
        return m is not None

    def rename(self, a, n, new):
        """Give the temporary n another name from line a on."""
        rx = re.compile(rf'"(?:[^"\\]|\\.)*"|\b{n}\b')       # not inside error messages
        for i in range(a, len(self.out)):
            if n in self.out[i]:
                self.out[i] = rx.sub(lambda m: new if m[0] == n else m[0], self.out[i])

    def borrow(self, n, a):
        """Turn the temporary loaded on line a into a borrowed reference if nothing can free the object while it is in use."""
        m = NEWREF.fullmatch(self.out[a])
        if self.bad_line(self.out[a]) or not m:
            return False
        kinds = {}
        names, last, loop = {n}, a, False
        i = a + 1
        while i < len(self.out):
            x = self.out[i]
            if "for(" in x or "while(" in x:
                loop = True
            if any(re.search(rf"\b{q}(?:_[ndk])?\b", x) for q in names if q in x):
                if f"{n}=NULL" in x:                     # handed over: a reference is needed after all
                    return False
                last = i
                for k in re.finditer(r"\b([hbe]\d+)=(?!=)(?!Py_X?NewRef)", x):       # pointers derived from it
                    names.add(k[1])
            i += 1
        if loop:
            last = len(self.out) - 1
        for i in range(a + 1, last + 1):
            x = self.out[i]
            if self.bad_line(x) or i < last and ("old=" in x or "Py_CLEAR(" in x):
                return False
        b = f"b{self.nt}"
        self.nt += 1
        self.decls.append(f"PyObject*{b}=0;")
        self.out[a] = f"{n}=({m[2]});"
        self.rename(a, n, b)
        return True

    def optimise(self):
        """At the end of a statement: name new objects uniquely and drop reference counts that are not needed."""
        if self.is_gen or self.walrus or LEVEL < 5:
            return {}
        done, loads = {}, []
        for n, c, r in self.live:
            a = self.born.get(n)
            if not r or c == "tint" or a is None or a >= len(self.out):
                continue
            x = self.out[a]
            m = ALLOC.fullmatch(x)
            if m and m[1] == n and UNBOX_OBJ:
                q = f"o{self.nt}"
                self.nt += 1
                self.decls.append(f"PyObject*{q}=0;")
                self.refs.append((q, False))
                self.rename(a, n, q)
                self.objs[q] = self.born_cls[n]
                done[n] = q
            elif BORROW and x.startswith(n + "=Py_") and not self.u.has_del:
                loads.append((a, n))
        for a, n in sorted(loads, reverse=True):
            if self.borrow(n, a):
                done[n] = None
        return done

    def release(self):
        done = self.optimise() if self.live and self.born else {}
        for n in done:
            self.born.pop(n, None)
        for n, c, r in self.live:
            if n in done:
                if done[n]:
                    self.e(f"Py_CLEAR({done[n]});")
            elif r:
                self.e(f"T_CLEAR({n});" if c == "tint" else f"Q_CLEAR({n});" if n in self.safe else f"Py_CLEAR({n});")
            self.free.setdefault(c, []).append(n)
        self.live = []

    def new(self, t, c):
        """Owned result of a C expression that cannot fail."""
        n = self.tmp(t)
        self.born.pop(n, None)
        if c.startswith(("Py_NewRef(", "Py_XNewRef(")):
            self.born[n] = len(self.out)
        self.e(f"{n}={c};")
        return V(n, t, n if isref(t) or t == INT else None)

    def chk(self, t, c):
        """Owned result of a C expression that signals errors in-band."""
        v = self.new(t, c)
        if isref(t):
            self.fail(f"!{v.c}")
        elif t == INT:
            self.e(f"if(UNLIKELY({v.c}==ERR_TINT)){{ {v.c}=0; goto {self.err}; }}")
        elif t == BOOL:
            self.fail(f"{v.c}&2")
        else:
            f, e = (v.c, ERRV[t]) if t[0] != "vt" else (v.c + ".f0", ERRV[t[1]])
            self.fail(f"{f}=={e}&&PyErr_Occurred()")
        return v

    def k(self, o):
        return self.u.const(o)

    def lit(self, n):
        return V(None, LIT, lit=n)

    def rt_(self, t):
        """Default type for a value whose int type is still open."""
        if t == LIT:
            return norm(I64 if self.nat else INT)
        return norm(t)

    # ---- conversions
    def box(self, v):
        t = v.t
        if t == LIT:
            return V(self.k(v.lit), OBJ)
        if t == NONE:
            return V("Py_None", OBJ)
        if isref(t):
            return V(v.c, OBJ, v.tmp)
        if t[0] == "vt":
            r = self.chk(OBJ, f"PyTuple_New({len(t) - 1})")
            for i in range(len(t) - 1):
                x, after = self.own(self.box(self.item(v, i)))
                self.e(f"PyTuple_SET_ITEM({r.c},{i},{x}); {after}")
            return r
        f = {I64: "box_i64", U64: "box_u64", F64: "box_f64", INT: "box_tint"}.get(t)
        if t == BOOL:
            return V(f"(({v.c})?Py_True:Py_False)", OBJ)
        return self.chk(OBJ, f"{f}({v.c})")

    def un(self, v):
        """Use an `X | None` value as an X; None raises TypeError."""
        return self.coerce(v, norm(v.t[1])) if v.t[0] == "opt" else v

    def coerce(self, v, t, last=False):
        s = v.t
        if s == t:
            return v
        if t == CELL:
            return V(v.c, CELL)
        if t == OBJ:
            return self.box(v)
        if t[0] in ("opt", "uni", "cls", "gen", "vtup"):
            b = self.box(v if t[0] != "opt" or t[1] not in (I64, F64) or s == NONE or isref(s) else self.coerce(v, t[1]))
            return V(b.c, t, b.tmp)
        if s[0] in ("opt", "uni", "cls", "gen", "vtup"):
            v = V(v.c, OBJ, v.tmp)
            s = OBJ
        if t[0] == "vt":
            if s[0] == "vt":
                if len(s) != len(t):
                    raise Unsupported("tuple length mismatch")
                xs = [self.coerce(self.item(v, i), x).c for i, x in enumerate(t[1:])]
            else:
                if not isref(s):
                    raise Unsupported(f"cannot use {s[0]} as a tuple")
                b = v
                self.raise_(f"!PyTuple_CheckExact({b.c})||PyTuple_GET_SIZE({b.c})!={len(t) - 1}", f'raise_type("tuple of length {len(t) - 1}",{b.c})')
                xs = [self.coerce(V(f"PyTuple_GET_ITEM({b.c},{i})", OBJ), x).c for i, x in enumerate(t[1:])]
            return self.new(t, f"({cty(t)}){{{','.join(xs)}}}")
        if s[0] == "vt" and t in NATIVE:
            raise Unsupported(f"cannot use a tuple as {t[0]}")
        if t == LIT:
            t = self.rt_(LIT)
            return self.coerce(v, t)
        if s == LIT:
            n = v.lit
            if t == I64 and -2**63 <= n < 2**63:
                return V(f"((i64){n}LL)" if n != -2**63 else "INT64_MIN", I64)
            if t == U64 and 0 <= n < 2**64:
                return V(f"((u64){n}ULL)", U64)
            if t == F64:
                return V(self.fconst(float(n)), F64)
            if t == INT:
                if -2**62 <= n < 2**62:
                    return V(f"TSH({n}LL)", INT)
                return V(f"((tint)({self.k(n)})+1)", INT)
            if t in (I64, U64):
                raise Unsupported(f"literal {n} does not fit {t[0]}")
            return self.coerce(self.box(v), t)
        if s == BOOL and t in (I64, U64, F64, INT):
            return V(f"TSH({v.c})" if t == INT else f"(({cty(t)})({v.c}))", t)
        if t == INT:
            if s == I64:
                return self.new(INT, f"tint_i64({v.c})")
            if s == U64:
                return self.new(INT, f"tint_u64({v.c})")
            if not isref(s):
                raise Unsupported(f"cannot use {s[0]} as int")
            return self.chk(INT, f"tint_obj({v.c})")
        if t == I64:
            if s == INT:
                return self.chk(I64, f"i64_tint({v.c})")
            if s == U64:
                self.raise_(f"(i64)({v.c})<0", 'ovf_i64("value")')
                return V(f"((i64)({v.c}))", I64)
            if not isref(s):
                raise Unsupported(f"cannot use {s[0]} as i64")
            return self.chk(I64, f"unbox_i64({v.c})")
        if t == U64:
            if s == I64:
                self.raise_(f"({v.c})<0", 'ovf_i64("negative value")')
                return V(f"((u64)({v.c}))", U64)
            if s == INT:
                return self.chk(U64, f"u64_tint({v.c})")
            if not isref(s):
                raise Unsupported(f"cannot use {s[0]} as u64")
            return self.chk(U64, f"unbox_u64({v.c})")
        if t == F64:
            if s in (I64, U64):
                return V(f"((f64)({v.c}))", F64)
            if s == INT:
                return self.chk(F64, f"f64_tint({v.c})")
            return self.unbox_f(v.c)
        if t == BOOL:
            if not isref(s):
                raise Unsupported(f"cannot use {s[0]} as bool")
            return self.chk(BOOL, f"unbox_bool({v.c})")
        # reference targets
        if t == NONE:
            return v
        if s == NONE:
            if t[0] == "struct" and t[2]:
                return V("Py_None", t)
            v = V("Py_None", OBJ)
        if not isref(s):
            v = self.box(v)
        if t[0] == "struct":
            if s[0] == "struct" and issubclass(s[1], t[1]) and (t[2] or not s[2]):
                return V(v.c, t, v.tmp)
            ty = f"(PyTypeObject*){self.k(t[1])}"
            none = f"&&{v.c}!=Py_None" if t[2] else ""
            self.raise_(f"Py_TYPE({v.c})!={ty}{none}&&!{isa(v.c, t[1], self.k(t[1]))}", f'raise_type("{t[1].__name__}",{v.c})')
        elif t[0] == "nlist":
            if s[0] in ("obj", "list") and t[1] in "id?" and self.sole(v, last):   # an ordinary list nobody else can see: move its elements
                r = self.chk(OBJ, f"as_nlist({v.c},RT->nlist['{t[1]}'],'{t[1]}')")
                return V(r.c, t, r.tmp)
            if s[0] == "nlist" and s[1] != t[1] or s[0] == "list":
                raise Unsupported(f"a {s[0]} of {(s[2] if s[0] == 'nlist' else s[1] or OBJ)[0]} is used where a native list[{t[2][0]}] is expected")
            if not (s[0] == "nlist" and s[1] == t[1]):
                self.raise_(f"Py_TYPE({v.c})!=RT->nlist['{t[1]}']", f'raise_type("nlist[{t[2][0]}]",{v.c})')
        elif t[0] == "ndict":
            if not (s[0] == "ndict" and s[1:3] == t[1:3]):
                self.raise_(f"Py_TYPE({v.c})!=RT->ndict['{t[1]}']['{t[2]}']", f'raise_type("ndict",{v.c})')
        else:
            chk, n = {"list": ("PyList_CheckExact", "list"), "tuple": ("PyTuple_CheckExact", "tuple"), "dict": ("PyDict_CheckExact", "dict"),
                      "str": ("PyUnicode_CheckExact", "str"), "bytes": ("PyBytes_CheckExact", "bytes")}[t[0]]
            if s[0] != t[0]:
                self.raise_(f"!{chk}({v.c})", f'raise_type("{n}",{v.c})')
            if t[0] == "tuple" and s != t:
                self.raise_(f"PyTuple_GET_SIZE({v.c})!={len(t)-1}", f'raise_type("tuple of length {len(t)-1}",{v.c})')
        return V(v.c, t, v.tmp)

    def sole(self, v, last):
        """Can `v` be known to have no other reader if its reference count is one?"""
        return bool(v.tmp) or last and v.c.startswith("v_") and v.c[2:] not in {n for n, _ in self.info.params} \
            and not any(isinstance(n, (ast.Try, ast.With)) for n in ast.walk(self.info.node))

    def unbox_f(self, c):
        r = self.tmp(F64)
        self.e(f"{{ PyObject*fo={c}; if(LIKELY(PyFloat_CheckExact(fo))) {r}=PyFloat_AS_DOUBLE(fo); else {{ {r}=unbox_f64(fo); /*S*/ if(UNLIKELY({r}==ERR_F64&&PyErr_Occurred())) goto {self.err}; }} }}/*NS*/")
        return V(r, F64)

    def item(self, v, i):
        """Component of an all-scalar tuple."""
        return V(f"{v.c}.f{i}", v.t[1 + i])

    def fconst(self, x):
        if math.isinf(x):
            return "INFINITY" if x > 0 else "(-INFINITY)"
        if math.isnan(x):
            return "NAN"
        return f"({x.hex()})"

    def own(self, v):
        """C expression yielding a new reference (steals from the owning temp)."""
        if v.t == INT:
            if v.tmp:
                self.steal = v.tmp
                return f"({v.c})", f"{v.tmp}=0;"
            return f"T_INC({v.c})", ""
        if isref(v.t):
            if v.tmp:
                return v.c, f"{v.tmp}=NULL;"
            return f"Py_NewRef({v.c})", ""
        return v.c, ""

    def truth(self, v):
        t = v.t
        if t == LIT:
            return str(int(bool(v.lit)))
        if t == NONE:
            return "0"
        if t[0] == "vt":
            return "1"
        if t in (BOOL, I64, U64, F64, INT):
            return f"({v.c})" if t == BOOL else f"(({v.c})!=0)"
        if t[0] == "struct" and not any(hasattr(c, m) for m in ("__bool__", "__len__") for c in subclasses(t[1])):
            return f"({v.c}!=Py_None)" if t[2] else "1"
        if t[0] in ("nlist",):
            return f"({self.sh(v)[0]}!=0)"
        if t[0] == "list":
            return f"(PyList_GET_SIZE({v.c})!=0)"
        return self.new(BOOL, f"PyObject_IsTrue({v.c})").c if False else self.chk_int(f"PyObject_IsTrue({v.c})")

    def chk_int(self, c):
        n = self.tmp(BOOL)
        self.e(f"{n}={c};")
        self.fail(f"{n}<0")
        return n

    # ---- variables
    def cell(self, n):
        """C lvalue of a shared variable."""
        t = self.vtype(n)
        c = f"&s_{n}" if self.info.cells[n] == "stack" else f"v_{n}__cell"
        return f"CELLV({cty(t)},{c})", f"CELLSET({c})"

    def vtype(self, n):
        if n in self.info.cells:
            t = self.u.cellt.get((self.info.root, n))
            if t is None:
                self.untyped.add(n)
                raise Bottom
            return self.rt_(t[1])
        t = self.declared.get(n) or self.vars.get(n)
        if t is None:
            self.untyped.add(n)
            raise Bottom
        return self.rt_(t)

    def store(self, n, v):
        if n in self.global_names:
            b = self.box(v)
            self.fail(f"PyDict_SetItem({self.k(self.g)},{self.k(n)},{b.c})<0")
            return
        if n in self.accu and v.t not in (F64, LIT):
            self.info.demoted.add(n)
            raise _Retry
        if n in self.info.cells:
            key = (self.info.root, n)
            d, old = self.u.cellt.get(key, (False, None))
            t = old if d else join(old, v.t)
            if t != old:
                self.u.cellt[key] = (False, t)
                self.u.changed = True
            c, st = self.cell(n)
            t = self.vtype(n)
            v = self.coerce(v, t)
            if isref(t) or t == INT:
                o, after = self.own(v)
                self.e(f"{{ {cty(t)} old={c}; {c}={o}; {after} {'T_CLEAR' if t == INT else 'Py_XDECREF'}(old); }}/*S*/")
            else:
                self.e(f"{c}={v.c};")
            self.e(f"{st}=1;")
            self.defined.add(n)
            return
        if n not in self.declared:
            old = self.vars.get(n)
            t = F64 if n in self.accu and {old, v.t} == {LIT, F64} else join(old, v.t)
            if t != old:
                self.vars[n] = t
                self.u.changed = True
        self.narrow.pop(n, None)
        t = self.vtype(n)
        v = self.coerce(v, t)
        c = "v_" + n
        if isref(t) or t == INT:
            o, after = self.own(v)
            self.e(f"{{ {cty(t)} old={c}; {c}={o}; {after} {'T_CLEAR' if t == INT else 'Q_XDECREF' if safe_free(t) else 'Py_XDECREF'}(old); }}")
            if t[0] in ("nlist", "list", "str", "bytes"):
                self.e(f"/*S:{c}*/")
        else:
            self.e(f"{c}={v.c};")
        if n in self.flagged:
            self.e(f"{c}_set=1;")
        self.defined.add(n)

    def unbound(self, n):
        q = re.sub(r"__[lcs]\d+$", "", n)                # names made unique by lower.py and split_vars
        if self.info.cells.get(n) == "param":
            return f'PyErr_SetString(PyExc_NameError,"cannot access free variable \'{q}\' where it is not associated with a value in enclosing scope")'
        return f'raise_unbound("{q}")'

    def load(self, n):
        t = self.vtype(n)
        if n in self.info.cells:                         # others may change it at any time: take a copy
            c, st = self.cell(n)
            if n not in self.defined or n in self.deleted:
                self.raise_(f"!{st}", self.unbound(n))
            return self.new(t, c if t != INT and not isref(t) else f"T_INC({c})" if t == INT else f"Py_NewRef({c})")
        c = "v_" + n
        if n not in self.defined or n in self.deleted:
            if n not in self.flagged:
                self.flagged.add(n)
                self.u.changed = True
            self.raise_(f"!{c}_set", self.unbound(n))
        if self.walrus:
            if isref(t) or t == INT:
                return self.new(t, f"T_INC({c})" if t == INT else f"Py_NewRef({c})")
            return self.new(t, c)
        return V(c, self.narrow.get(n, t), rng=self.small.get(n))

    # ---- entry point of one round
    def generate(self):
        info = self.info
        node = info.node
        self.reset()
        if not hasattr(self, "vars"):
            self.vars, self.flagged = {}, set()
            expand_with(node)
            shared = info.cells.keys()
            method_aliases(node, shared)
            split_vars(node, shared)
            self.ranges = range_aliases(node, shared)
            check_supported(node)            # also renames comprehension variables
            self.locals = local_names(node)
            self.global_names = {n for s in ast.walk(node) if isinstance(s, ast.Global) for n in s.names}
            self.walrus = any(isinstance(s, ast.NamedExpr) for s in ast.walk(node))
            self.declared = {}
            for s in ast.walk(node):
                if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name):
                    if not PLAIN:
                        self.declared[s.target.id] = self.ann(s.annotation)
            self.cand = set() if not self.natc else local_lists(node, self) - self.info.demoted
            self.accu = float_accumulators(node, info.ret_declared and info.ret == F64, info.ret_declared and info.ret or None) - self.info.demoted if self.nat and NATIVE_INT else set()
            self.elts = {}
            self.assigned = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))}
            self.deleted = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Del)}
            self.flagged |= self.deleted - info.cells.keys()
            self.cand -= info.cells.keys()
            self.accu -= info.cells.keys()
            self.conditional = any(isinstance(s, (ast.NamedExpr, Bind)) for s in ast.walk(node))
            for n in info.cells.keys() & self.declared.keys():
                self.u.cellt[info.root, n] = (True, self.declared.pop(n))
            self.locals += [n for n in info.cells if n not in self.locals]
        self.params = info.params
        self.is_gen = info.is_gen = is_generator(node)
        info.coro = isinstance(node, ast.AsyncFunctionDef)
        params_in_cells = []
        if self.is_gen and info.ret_declared:
            info.yt = self.rt_(info.ret[1]) if info.ret[0] == "gen" and not info.coro else OBJ
        own = self.own_params = []
        for n, t in self.params:
            if t is None:
                raise Bottom
            if n in info.cells:
                params_in_cells.append((n, t))
                continue
            self.declared.setdefault(n, None)
            if self.declared[n] is None:
                del self.declared[n]
                if self.vars.get(n) is None:
                    self.vars[n] = t
                elif join(self.vars[n], t) != self.vars[n]:
                    self.vars[n] = join(self.vars[n], t)
                    self.u.changed = True
            self.defined.add(n)
            vt = self.vtype(n)
            if n in self.assigned and (isref(vt) or vt == INT) or vt != self.rt_(t):
                v = self.coerce(V("a_" + n, self.rt_(t)), vt)
                if isref(vt) or vt == INT:
                    o, after = self.own(v)
                    self.e(f"v_{n}={o}; {after}")
                    own.append(n)
                else:
                    self.e(f"v_{n}={v.c};")
                self.release()
            else:
                self.e(f"v_{n}=a_{n};")
        for n, m in info.cells.items():
            if m == "param":
                continue
            t = self.u.cellt.get((info.root, n), (0, None))[1]
            t = self.rt_(t) if t else OBJ
            k = "116" if t == INT else "79" if isref(t) else "0"
            if m == "heap":
                self.vars[n + "__cell"] = CELL
                self.e(f"v_{n}__cell=RT->cell_new({k});")
                self.fail(f"!v_{n}__cell")
            else:
                self.decls.append(f"FpCell s_{n}={{0}};")
                if k != "0":
                    self.cell_refs.append(f"T_CLEAR(CELLV(tint,&s_{n}));" if t == INT else f"Py_CLEAR(CELLV(PyObject*,&s_{n}));")
        for n, t in params_in_cells:
            self.store(n, V("a_" + n, self.rt_(t)))
            self.release()
        self.e("".join(f"/*S:v_{n}*/" for n, _ in self.params if n not in info.cells))
        self.e("if(fp_stack_bad()){ raise_rec(); goto error; }") if info.recursive else None
        self.body(node.body)
        if self.is_gen:
            t = ("gen", self.rt_(info.yt or OBJ)) if not info.coro else OBJ
            if info.ret != t:
                info.ret = t
                self.u.changed = True
        else:
            if not self.dead_end(node.body):
                self.set_ret(NONE)
                if info.ret_declared and self.rt_(info.ret) != NONE:         # falls off the end: returns None, whatever was declared
                    t = self.rt_(info.ret)
                    if t[0] == "vt":
                        self.e(f'raise_type("tuple",Py_None); goto {self.err};')
                    else:
                        self.e(f"ret={self.own(self.coerce(V('Py_None', NONE), t))[0]};")
        rt = self.rt_(info.ret) if info.ret else NONE
        self.ret_t = rt
        self.scalars = {}
        gone = self.scalar_replace() if UNBOX_OBJ else {}
        ref_locals = [(n, self.rt_(self.declared.get(n) or self.vars[n])) for n in self.locals + [n + "__cell" for n, m in info.cells.items() if m == "heap"] if (self.declared.get(n) or self.vars.get(n)) and "v_" + n not in gone]
        owned = [(n, t) for n, t in ref_locals if (isref(t) or t == INT) and (n in own or n not in dict(self.params))]
        sig = f"static {cty(rt)} {info.cname}({', '.join(f'{cty(self.rt_(t))} a_{n}' for n, t in self.params) or 'void'})"
        o = [] if self.is_gen else [sig + "{"]
        for n, t in ref_locals:
            o.append(f"{cty(t)} v_{n}={{0}};" + (f" int v_{n}_set={int(n in dict(self.params))};" if n in self.flagged else ""))
        o += self.decls
        clr = " ".join(f"T_CLEAR({n});" if isint else f"Py_CLEAR({n});" for n, isint in self.refs if (n, isint) not in self.perms)
        for c, k in self.shadow.items():
            o.append(f"i64 {c}_n=0; void*{c}_d=0;" + (f" int {c}_k=0;" if k == "str" else ""))
        o.append(f"{cty(rt)} ret={'Py_None' if rt == NONE else '{0}'};" if not self.is_gen else "int ret=0;")
        text = "\n".join(self.out)
        pure = not self.is_gen and not any("/*S*/" in x for x in self.out[len(self.params) + 1:]) and "RT->nlist_grow" not in text and "--((NList*)" not in text
        if pure != (info.cname in self.u.pure):
            (self.u.pure.add if pure else self.u.pure.discard)(info.cname)
            self.u.changed = True
        nofree = not self.is_gen and not any(self.bad_line(x) or "old=" in x and not re.search(r"\bold=v_", x) for x in self.out)
        if nofree != (info.cname in self.u.nofree):
            (self.u.nofree.add if nofree else self.u.nofree.discard)(info.cname)
            self.u.changed = True
        text = text.replace("/*SYNCALL*/", "".join(self.sync(c) for c in self.shadow if c[0] != "h"))
        text = re.sub(r"/\*S:(\w+)\*/", lambda m: self.sync(m[1]), text).replace("/*CLEARTEMPS*/", clr + "/*S*/")
        o.append(text.replace("/*S*/", "".join(self.sync(c) for c, k in self.shadow.items() if c[0] != "h" and k in ("nlist", "list"))))
        o.append("goto done;")
        o.append("error: __attribute__((unused));")
        o.append(f"ret={errv(rt)};" if not self.is_gen else "ret=-1;")
        for n, isint in self.refs:
            if (n, isint) not in self.perms:
                o.append(f"T_CLEAR({n});" if isint else f"Py_XDECREF({n});")
        o.append("done: __attribute__((unused));")
        for n, isint in self.perms:
            o.append(f"T_CLEAR({n});" if isint else f"Py_XDECREF({n});")
        for n, t in reversed(owned):                 # (as Python 3.14 does it)
            o.append(f"T_CLEAR(v_{n});" if t == INT else f"Py_XDECREF(v_{n});")
        o += [c for q, c in self.scalars.items() if c] + self.cell_refs
        if self.is_gen:
            self.assemble_gen(sig, o, ref_locals)
            return
        o.append("return ret; }")
        self.sig, self.code = sig + ";", "\n".join(o)

    def scalar_replace(self):
        """Objects that never leave this function and are only accessed by field become one C variable per field.
        Returns {name: slot codes}; variables holding only such objects are included."""
        if not self.objs or self.is_gen or self.walrus:
            return {}
        text = self.out
        rx = re.compile(r"\b(?:o\d+|v_\w+)\b")
        codes = {}
        for q, c in self.objs.items():
            k = {f[0]: c.__fp_codes__[n] for n, f in c.__fp_fields__.items()}
            if not hasattr(c, "__del__") and sorted(k) == list(range(len(k))):
                codes[q] = "".join(k[i] for i in range(len(k)))
        move = re.compile(r"\{ PyObject\* old=(v_\w+); \1=(o\d+); \2=NULL; Py_XDECREF\(old\); \}(?:/\*S\*/)?")
        ps = {"v_" + n for n, _ in self.params}
        into, uses = {}, {}
        for i, x in enumerate(text):
            m = move.fullmatch(x)
            if m:
                into.setdefault(m[1], set()).add(m[2])
                uses.setdefault(m[1], []).append(i)
                uses.setdefault(m[2], []).append(i)
                continue
            for q in set(rx.findall(x)):
                if q[0] == "v" or q in codes:
                    uses.setdefault(q, []).append(i)
        for v, src in into.items():
            ks = {codes.get(q) for q in src}
            if len(ks) == 1 and None not in ks and v not in ps and v[2:] not in self.flagged:
                codes[v] = ks.pop()
        for q in list(codes):                            # every mention must be a field access or bookkeeping
            e = re.escape(q)
            ok = re.compile(rf"\(\(StructObj\*\){e}\)->f\[|^{e}=RT->struct_alloc\(|^if\(UNLIKELY\(!{e}\)\) goto |^Py_CLEAR\({e}\);")
            bare = re.compile(rf"\b{e}\b")
            for i in uses.get(q, ()):
                if move.fullmatch(text[i]):
                    continue
                if bare.search(ok.sub("", text[i])):
                    del codes[q]
                    break
        while True:
            drop = {v for v, src in into.items() if v in codes and any(q not in codes for q in src)}
            drop |= {q for v, src in into.items() if v not in codes for q in src if q in codes}
            if not drop:
                break
            for q in drop:
                del codes[q]
        if not codes:
            return {}
        refs = {q: [j for j, k in enumerate(c) if k in "Ot"] for q, c in codes.items()}
        clear = lambda q: "".join(f"T_CLEAR(s{j}_{q});" if codes[q][j] == "t" else f"Py_CLEAR(s{j}_{q});" for j in refs[q])
        fld = re.compile(r"(\*\(char\*\)&)?\(\(StructObj\*\)(\w+)\)->f\[(\d+)\](\.[iudo])?")
        out = []
        for x in text:
            m = move.fullmatch(x)
            if m and m[1] in codes:
                v, q = m[1], m[2]
                ty = {"O": "PyObject*", "t": "tint"}
                x = "{ " + "".join(f"{ty[codes[v][j]]} x{j}=s{j}_{v};" for j in refs[v]) + "".join(f"s{j}_{v}=s{j}_{q};" for j in range(len(codes[v]))) \
                    + "".join(f"s{j}_{q}=0;" for j in refs[v]) + "".join(f"T_CLEAR(x{j});" if codes[v][j] == "t" else f"Py_XDECREF(x{j});" for j in refs[v]) + " }" + ("/*S*/" if refs[v] else "")
                out.append(x)
                continue
            m = ALLOC.fullmatch(x)
            if m and m[1] in codes:
                out.append(clear(m[1]) + "".join(f"s{j}_{m[1]}=0;" for j, k in enumerate(codes[m[1]]) if k not in "Ot"))
                continue
            m = re.match(r"(?:if\(UNLIKELY\(!(\w+)\)\) goto |Py_CLEAR\((\w+)\);)", x)
            if m and (m[1] or m[2]) in codes:
                if m[2] and refs[m[2]]:
                    out.append(clear(m[2]) + "/*S*/")
                continue
            if "(StructObj*)" in x:
                x = fld.sub(lambda m: f"s{m[3]}_{m[2]}" if m[2] in codes else m[0], x)
            out.append(x)
        self.out = out
        ct = {"i": "i64", "u": "u64", "d": "f64", "?": "char", "O": "PyObject*", "t": "tint"}
        self.decls += [f"{ct[k]} s{j}_{q}=0;" for q, c in codes.items() for j, k in enumerate(c)]
        self.refs = [r for r in self.refs if r[0] not in codes]
        self.scalars = {q: clear(q) for q in codes}
        return codes

    def assemble_gen(self, sig, o, ref_locals):
        """A generator is a state machine: its variables are C locals while it runs and are kept in the object while it is suspended."""
        info = self.info
        cn, pure = info.cname, self.u.pure
        pure.discard(cn)
        keep = [(cty(t), "v_" + n, t == INT, isref(t)) for n, t in ref_locals]
        keep += [("int", f"v_{n}_set", False, False) for n, _ in ref_locals if n in self.flagged]
        for d in self.decls:
            m = re.fullmatch(r"(.+?) ?\b(p\d+)=\{0\};", d)
            if m:
                keep.append((m[1], m[2], (m[2], True) in self.perms, (m[2], False) in self.perms))
        borrowed = {"v_" + n for n, t in self.params if n not in self.own_params}
        args = [(cty(self.rt_(t)), "a_" + n, self.rt_(t)) for n, t in self.params]
        F = "G_" + cn
        st = f"typedef struct{{ Gen h; {' '.join(f'{c} {n};' for c, n, *_ in keep)} {' '.join(f'{c} {n};' for c, n, _ in args)} }} {F};"
        resident = {n for _, n, i, r in keep if r}
        save = " ".join(f"F_->{n}={n};" for _, n, *_ in keep if n not in resident and n not in self.scratch)
        load = " ".join(f"{n}=F_->{n};" for _, n, *_ in keep if n not in resident and n not in self.scratch)
        if len(resident) < 200:
            mine = re.compile(r"PyObject\* ?(\w+)=\{?0\}?;")          # these live in the object
            o = [x[m.end():] if (m := mine.match(x)) and m[1] in resident else x for x in o]
        drop = " ".join(f"T_CLEAR(a_{n});" if self.rt_(t) == INT else f"Py_XDECREF(a_{n});" for n, t in self.params if self.rt_(t) == INT or isref(self.rt_(t)))
        body = "\n".join(o).replace("/*GSAVE*/", save)
        sync = "".join(self.sync(c) for c in self.shadow if c[0] != "h")
        head, body = body.split("int ret=0;", 1)
        nxt = [f"#define {n} (F_->{n})" for n in sorted(resident)] + [f"static int n_{cn}(Gen*g_,void*out){{ {F}*F_=({F}*)g_; int st_=g_->state; if(UNLIKELY(st_<0)) return st_==-1?(PyErr_SetString(PyExc_ValueError,\"generator already executing\"),-1):0;",
               "g_->state=-1;", *[f"{c} {n}=F_->{n};" for c, n, _ in args], head, "int ret=0;", "if(fp_stack_bad()){ raise_rec(); goto error; }",
               f"if(st_){{ {load} {sync} switch(st_){{ {' '.join(f'case {i}: goto R{i};' for i in range(1, self.nyield + 1))} }} }}", body,
               drop, "g_->state=-2; if(ret<0) RT->gen_failed(); return ret; }"] + [f"#undef {n}" for n in sorted(resident)]
        refs = [(n, i) for _, n, i, r in keep if (i or r) and n not in borrowed]
        ar = [(n, t == INT) for _, n, t in args if t == INT or isref(t)]
        clr = lambda xs: " ".join(f"T_CLEAR(F_->{n});" if i else f"Py_CLEAR(F_->{n});" for n, i in xs)
        vis = lambda xs: " ".join(f"Py_VISIT(F_->{n});" for n, i in xs if not i)
        aux = [f"static void c_{cn}(Gen*g_){{ {F}*F_=({F}*)g_; int s=g_->state; g_->state=-2; if(s>0){{ {clr(refs)} }} if(s>=0){{ {clr(ar)} }} }}",
               f"static int t_{cn}(Gen*g_,visitproc visit,void*arg){{ {F}*F_=({F}*)g_; if(g_->state>0){{ {vis(refs)} }} if(g_->state>=0){{ {vis(ar)} }} return 0; }}"]
        fin = any(isinstance(n, ast.Try) for n in ast.walk(info.node)) or any(isinstance(n, ast.YieldFrom) for n in ast.walk(info.node))
        mk = [sig + "{", f"{F}*F_=({F}*)RT->gen_new(sizeof({F}),{int(info.coro)}); if(!F_) return NULL;",
              f"F_->h.next=n_{cn}; F_->h.boxed=b_{cn}; F_->h.clear=c_{cn}; F_->h.trav=t_{cn}; F_->h.tc={gen_code(self.rt_(info.yt or OBJ))}u; F_->h.fin={int(fin)}; F_->h.name={self.k(info.fn.__qualname__)};",
              *[f"F_->{n}={f'T_INC({n})' if t == INT else f'Py_NewRef({n})' if isref(t) else n};" for _, n, t in args], "return (PyObject*)F_; }"]
        b = Fn(self.u, info)
        b.reset()
        b.vars, b.declared, b.locals, b.flagged, b.walrus = {}, {}, set(), set(), False
        yt = self.rt_(info.yt or OBJ)
        if isref(yt):
            bx = f"return yv;"
        else:
            v = b.box(V("yv", yt))
            x, after = b.own(v)
            bx = " ".join(b.decls) + " PyObject*ret=NULL; " + " ".join(b.out) + f" ret={x}; {after} error: __attribute__((unused)); " + \
                " ".join(f"T_CLEAR({n});" if i else f"Py_XDECREF({n});" for n, i in b.refs) + " return ret;"
        boxed = f"static PyObject*b_{cn}(Gen*g_){{ {cty(yt)} yv; if(g_->next(g_,&yv)<=0) return NULL; {bx} }}".replace("/*S*/", "")
        self.sig = sig + ";"
        self.code = "\n".join([st, *nxt, *aux, boxed, *mk])

    def x_Yield(self, n):
        self.gen_yield(self.x(n.value) if n.value else V("Py_None", NONE))
        if self.unused is n:
            self.out.append("Py_CLEAR(g_->sent);")
            return V("Py_None", NONE)
        r = self.new(OBJ, "g_->sent?g_->sent:Py_NewRef(Py_None)")
        self.e("g_->sent=NULL;")
        return r

    def yield_type(self, t):
        i = self.info
        if not i.ret_declared:
            n = join(i.yt, t)
            if n != i.yt:
                i.yt = n
                self.u.changed = True
        return self.rt_(i.yt)

    def gen_yield(self, v, resume=None):
        t = self.yield_type(v.t)
        v = self.coerce(v, t)
        o, after = self.own(v)
        self.e(f"*({cty(t)}*)out={o}; {after}")
        self.release()
        self.nyield += 1
        k = self.nyield
        self.out.append(f"/*GSAVE*/ g_->state={k}; return 1; R{k}:; /*S*/")
        if resume:
            resume()
        else:
            self.out.append(f"if(UNLIKELY(g_->thrown!=NULL)){{ PyErr_SetRaisedException(g_->thrown); g_->thrown=NULL; goto {self.err}; }}")

    def yield_from_object(self, n, v):
        """The general protocol: any iterator, its return value included."""
        it, val = self.perm(OBJ), self.perm(OBJ)
        b = self.box(v)
        self.e(f"Py_XSETREF({it},{'RT->await_iter' if getattr(n, 'awaited', False) else 'PyObject_GetIter'}({b.c}));")
        self.fail(f"!{it}")
        self.release()
        k = self.nt
        self.nt += 1
        self.e(f"yl{k}: {{ int rc=RT->yf_step(g_,{it},&{val}); if(rc<0) goto {self.err}; if(!rc) goto yfe{k}; }}/*S*/")
        self.gen_yield(self.coerce(V(val, OBJ), self.rt_(v.t[1] if v.t[0] == "gen" and v.t[1] else OBJ)), lambda: self.out.append(f"goto yl{k};"))
        self.e(f"yfe{k}: __attribute__((unused));/*S*/")
        if self.unused is n:
            return V("Py_None", NONE)
        return self.new(OBJ, f"Py_NewRef({val})")

    def x_YieldFrom(self, n):
        v = self.x(n.value)
        if v.t[0] != "struct" and (getattr(n, "awaited", False) or v.t[0] != "gen" or self.unused is not n):
            return self.yield_from_object(n, v)
        if v.t[0] == "struct":
            v = self.operator(v, "__iter__", []) or v
        n_ = self.nt
        self.nt += 1
        box = {}

        def bind(x):
            def resume():                                # send() and throw() go to the inner iterator
                self.out.append(f"if(UNLIKELY(g_->thrown||(g_->sent&&g_->sent!=Py_None))){{ int rc=RT->gen_delegate(g_,{box['it']},&{box['obj']}); if(rc<0) goto {self.err}; if(!rc) goto yfe{n_}; }} else {{ Py_CLEAR(g_->sent); goto cont{n_}; }}")
                self.gen_yield(self.coerce(V(box["obj"], OBJ), self.rt_(x.t)), resume2)

            def resume2():
                self.out.append(f"goto yfr{n_};")
            self.gen_yield(x, lambda: (self.out.append(f"yfr{n_}:;"), resume()))

        def run(open_):
            open_()
            self.release()
            self.e(f"cont{n_}: __attribute__((unused)); }}")
        box["obj"] = self.perm(OBJ)
        self.iter_obj(v, (v.t[1] if v.t[0] in ("gen", "list") else v.t[2] if v.t[0] == "nlist" else OBJ) or OBJ, bind, run, box)
        self.e(f"yfe{n_}: __attribute__((unused));")
        if self.unused is n:
            return V("Py_None", NONE)
        return self.chk(OBJ, f"RT->gen_result({box['it']})")

    def dead_end(self, body):
        if not body:
            return False
        s = body[-1]
        if isinstance(s, ast.If):
            return self.dead_end(s.body) and self.dead_end(s.orelse)
        if isinstance(s, ast.While):
            return isinstance(s.test, ast.Constant) and bool(s.test.value) and not any(isinstance(n, ast.Break) for n in ast.walk(s))
        if isinstance(s, ast.Try):
            return self.dead_end(s.finalbody) or self.dead_end(s.orelse or s.body) and all(self.dead_end(h.body) for h in s.handlers)
        return isinstance(s, (ast.Return, ast.Raise))

    def ann_value(self, node):
        """The Python object an annotation stands for."""
        try:
            i, own = self.info, {}                           # def f[T](...): a type parameter says nothing about the value
            while i:
                own = {**{t.name: object for t in getattr(i.node, "type_params", ())}, **own}
                i = i.parent
            a = eval(compile(ast.Expression(node), "<annotation>", "eval"), self.g, own)
            return eval(a, self.g, own) if isinstance(a, str) and own else a
        except Exception as ex:
            raise Unsupported(f"annotation: {ex}")

    def ann(self, node):
        a = self.ann_value(node)
        t = norm(of_ann(a, self.g, self.nat or self.natc))
        return (t[0], *[OBJ] * (len(t) - 1)) if PLAIN and t[0] in ("list", "dict") else t

    def set_ret(self, t):
        i = self.info
        if i.ret_declared:
            return
        n = join(i.ret, t)
        if n != i.ret:
            i.ret = n
            self.u.changed = True

    # ---- unannotated local lists of numbers that never leave compiled code
    def infer_list(self, s):
        if not (self.natc and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name)):
            return None
        n = s.targets[0].id
        if n not in self.cand or n in self.declared or not is_display(s.value):
            return None
        t = self.elt_type(s.value)
        if t is None:
            t = self.elts.get(n)
        if t == INT and not NATIVE_INT:
            t = I64
        elif t == LIT:                                  # e.g. [0]: later stores decide between int and float
            t = I64
        if t is None:
            raise Bottom                                # an empty list: wait for the first append
        code = {I64: "i", F64: "d", BOOL: "?"}.get(t)
        return ("nlist", code, t) if code else None

    def elt_type(self, n):
        """Element type of a display; None when it has no elements."""
        if isinstance(n, ast.BinOp):
            if isinstance(n.op, ast.Mult):
                return self.elt_type(n.left if is_display(n.left) else n.right)
            if not (is_display(n.left) and is_display(n.right)):
                return OBJ
            return join(self.elt_type(n.left), self.elt_type(n.right))
        if is_list_range(n):
            return I64
        if isinstance(n, ast.List):
            t = None
            for e in n.elts:
                t = join(t, OBJ if isinstance(e, ast.Starred) else self.probe(e))
            return t
        return self.probe_elt(n)

    def widen_check(self, o, v):
        """A store the inferred element type cannot represent exactly: use a Python list instead."""
        n = o.c[2:] if o.c and o.c.startswith("v_") else None
        if n in self.cand and n not in self.declared and o.t[0] == "nlist":
            t = o.t[2]
            if not (v.t == t or t == I64 and v.t in ((LIT,) if NATIVE_INT else (LIT, INT))):
                self.info.demoted |= self.cand           # aliases and slices share the element type
                raise _Retry

    # ================================================================ statements
    def body(self, stmts):
        before = dict(self.narrow)
        try:
            self.body_(stmts)
        finally:
            self.narrow = {k: v for k, v in before.items() if self.narrow.get(k) == v}

    def body_(self, stmts):
        for s in stmts:
            if self.narrow and isinstance(s, (ast.For, ast.While)):
                for n in ast.walk(s):
                    if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
                        self.narrow.pop(n.id, None)
            m = getattr(self, "s_" + type(s).__name__, None)
            if m is None:
                raise Unsupported(f"{type(s).__name__} (line {s.lineno})")
            try:
                m(s)
            except Bottom:
                self.bottoms += 1
                self.live = []
                if isinstance(s, (ast.While, ast.For, ast.If, ast.Try)):
                    for part in ("body", "orelse"):
                        self.body(getattr(s, part))
            self.release()

    def s_Pass(self, s): pass
    def s_Global(self, s): pass

    def s_Expr(self, s):
        if not isinstance(s.value, ast.Constant):
            self.unused = s.value
            self.x(s.value)

    def s_Return(self, s):
        if self.is_gen:
            if s.value and not (isinstance(s.value, ast.Constant) and s.value.value is None):
                o, after = self.own(self.box(self.x(s.value)))
                self.e(f"Py_XSETREF(g_->retval,{o}); {after}")
            self.release()
            self.run_finals(0)
            self.e("goto done;")
            return
        v = self.x(s.value, self.info.ret if self.info.ret_declared else None) if s.value else V("Py_None", NONE)
        self.set_ret(v.t)
        if self.info.ret is None:
            raise Bottom
        t = self.rt_(self.info.ret)
        v = self.coerce(v, t, True)
        if t != NONE:
            o, after = self.own(v)
            self.e(f"ret={o}; {after}")
        self.release()
        self.run_finals(0)
        self.e("goto done;")

    def s_Assign(self, s):
        if len(s.targets) == 1 and isinstance(s.targets[0], ast.Tuple) and isinstance(s.value, ast.Tuple) \
                and len(s.targets[0].elts) == len(s.value.elts) and not any(isinstance(e, ast.Starred) for e in s.value.elts + s.targets[0].elts):
            vals = []
            for e in s.value.elts:
                v = self.x(e)
                if v.t not in (LIT, NONE) and v.tmp is None:      # snapshot: targets may alias sources
                    v = self.new(v.t, f"T_INC({v.c})" if v.t == INT else f"Py_NewRef({v.c})" if isref(v.t) else v.c)
                vals.append(v)
            for t, v in zip(s.targets[0].elts, vals):
                self.assign(t, v)
            return
        t, w = s.targets[0], s.value
        if len(s.targets) == 1 and all(isinstance(q, ast.Subscript) and isinstance(q.slice, ast.Slice) and isinstance(q.value, ast.Name) and q.value.id in self.locals for q in (t, w)) \
                and t.slice.step is None and NATIVE_INT and not self.walrus:
            mark = len(self.out)                         # xs[a:b] = ys[c:d:e]
            y, x = self.x(w.value), self.x(t.value)
            if x.t == y.t and x.t[0] == "nlist" and x.t[1] != "O":
                q, p = self.bounds(w.slice), self.bounds(t.slice)
                if p and q:
                    self.fail(f"RT->nl_copyslice((NList*){x.c},{p[0]},{p[1]},{p[3]},(NList*){y.c},{q[0]},{q[1]},{q[2]},{q[3]})<0")
                    return
            del self.out[mark:]
        v = self.x(s.value, want=self.want_of(s.targets[0]) or self.target_type(s.targets[0], s.value) or self.infer_list(s))
        if len(s.targets) > 1 and v.tmp:
            v = V(v.c, v.t)
        for t in s.targets:
            self.assign(t, v)
        old = getattr(s, "fp_split", None)           # the variable had another value, which goes now (see split_vars)
        if old is not None and (old in self.vars or old in self.declared) and isref(self.vtype(old)):
            self.e(f"{{ {cty(self.vtype(old))} old=v_{old}; v_{old}=0; Py_XDECREF(old); }}/*S*/")

    def want_of(self, target):
        if isinstance(target, ast.Name):
            t = self.declared.get(target.id)
            return dict(self.info.params).get(target.id) if t is None and target.id in self.info.auto_params else t
        return None

    def target_type(self, target, value):
        """Container type expected by an attribute or subscript target, for displays only."""
        if isinstance(value, ast.IfExp):
            return self.target_type(target, value.body) or self.target_type(target, value.orelse)
        if is_display(value) or isinstance(value, (ast.Dict, ast.DictComp)) or isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in ("list", "dict", "sorted"):
            if isinstance(target, ast.Attribute):
                t = self.probe(ast.copy_location(ast.Attribute(target.value, target.attr, ast.Load()), target))
                return t[1] if t[0] == "opt" else t
            if isinstance(target, ast.Subscript) and not isinstance(target.slice, ast.Slice):
                o = self.probe(target.value)
                if o[0] == "opt":
                    o = o[1]
                return o[2] if o[0] == "nlist" else o[1] if o[0] == "list" else o[2] if o[0] == "dict" else o[4] if o[0] == "ndict" else None
        return None

    def s_AnnAssign(self, s):
        if s.value is None:
            return
        if isinstance(s.target, ast.Name):
            self.assign(s.target, self.x(s.value, want=self.declared.get(s.target.id)))
        else:
            self.assign(s.target, self.x(s.value))

    def s_AugAssign(self, s):
        op = BINOPS[type(s.op)][0]
        t = s.target
        if isinstance(t, ast.Name):
            a = self.x(ast.copy_location(ast.Name(t.id, ast.Load()), t))
            b = self.x(s.value)
            if t.id in self.accu and a.t == F64 and b.t != F64:      # an int may have to stay an int
                self.info.demoted.add(t.id)
                raise _Retry
            self.assign(t, self.binop(op, a, b, inplace=True))
        elif isinstance(t, ast.Attribute):
            o = self.hold(self.x(t.value))
            a = self.getattr(o, t.attr)
            self.setattr(o, t.attr, self.binop(op, a, self.x(s.value), inplace=True))
        elif isinstance(t, ast.Subscript):
            def update(o, i, inb):
                a = self.getitem(o, i, inb)
                self.setitem(o, i, self.binop(op, a, self.x(s.value), inplace=True), inb)
            if id(t) in self.proven:
                update(*self.proven[id(t)], True)
            elif self.with_row(t, lambda o: self.at_index(o, t.slice, update)) is None:
                self.at_index(self.x(t.value), t.slice, update)
        else:
            raise Unsupported("augmented assignment target")

    def at_index(self, o, node, use):
        i = self.x(node)
        if o.t[0] == "nlist" and i.t in INTS and o.t[1] != "O":
            mark = len(self.out)
            use(o, V(self.index(o, i), I64), True)      # one bounds check for the load and the store...
            if not any("/*S*/" in x for x in self.out[mark:]):
                return
            del self.out[mark:]                         # ...unless the value expression could resize the list
        use(o, i, False)

    def hold(self, v):
        return v

    def assign(self, t, v):
        if isinstance(t, ast.Name):
            self.store(t.id, v)
        elif isinstance(t, ast.Attribute):
            self.setattr(self.x(t.value), t.attr, v)
        elif isinstance(t, ast.Subscript):
            if id(t) in self.proven:
                self.setitem(*self.proven[id(t)], v, True)
            elif self.with_row(t, lambda o: self.setitem(o, self.x(t.slice), v)) is None:
                o = self.un(self.x(t.value))
                if isinstance(t.slice, ast.Slice) and t.slice.step is None and o.t[0] == v.t[0] == "nlist" and o.t[1] == v.t[1] != "O" and NATIVE_INT:
                    mark = len(self.out)
                    b = self.bounds(t.slice)
                    if b is not None:
                        self.fail(f"RT->nl_setslice((NList*){o.c},(NList*){v.c},{b[0]},{b[1]},{b[3]})<0")
                        return
                    del self.out[mark:]
                self.setitem(o, self.x(t.slice), v)
        elif isinstance(t, (ast.Tuple, ast.List)):
            if any(isinstance(e, ast.Starred) for e in t.elts):
                k = next(i for i, e in enumerate(t.elts) if isinstance(e, ast.Starred))
                n = len(t.elts)
                b = self.box(self.un(v))
                tmps = [self.tmp(OBJ) for _ in range(n)]
                self.e(f"{{ PyObject*un[{n}]; if(RT->unpack_ex({b.c},{k},{n - 1 - k},un)<0) goto {self.err}; {' '.join(f'{x}=un[{i}];' for i, x in enumerate(tmps))} }}")
                et = v.t[1] or OBJ if v.t[0] in ("list", "vtup") else v.t[2] if v.t[0] == "nlist" and v.t[1] != "O" else OBJ
                for i, (e, x) in enumerate(zip(t.elts, tmps)):
                    self.assign(e.value if i == k else e, V(x, ("list", OBJ), x) if i == k else self.coerce(V(x, OBJ, x), self.rt_(et)))
                return
            n = len(t.elts)
            if v.t[0] == "vt":
                if len(v.t) != n + 1:
                    raise Unsupported("unpacking a tuple of another length")
                w = self.new(v.t, v.c)
                for i, e in enumerate(t.elts):
                    self.assign(e, self.item(w, i))
                return
            v = self.un(v)
            ts = v.t[1:] if v.t[0] == "tuple" and len(v.t) == n + 1 else [v.t[1] or OBJ] * n if v.t[0] == "list" else [OBJ] * n
            b = self.box(v)
            if v.t[0] == "nlist":
                for i, e in enumerate(t.elts):
                    self.assign(e, self.getitem(v, self.lit(i)))
                return
            if v.t[0] == "tuple" and len(v.t) == n + 1:      # immutable, so its items live as long as it does
                if not v.tmp and v.c[:2] == "v_":
                    b = self.new(OBJ, f"Py_NewRef({v.c})")
                for i, (e, et) in enumerate(zip(t.elts, ts)):
                    self.assign(e, self.coerce(V(f"PyTuple_GET_ITEM({b.c},{i})", OBJ), self.rt_(et)))
                return
            tmps = [self.tmp(OBJ) for _ in range(n)]
            self.e(f"{{ PyObject*un[{n}]; if(o_unpack({b.c},{n},un)<0) goto {self.err}; {' '.join(f'{x}=un[{i}];' for i, x in enumerate(tmps))} }}")
            for e, x, et in zip(t.elts, tmps, ts):
                self.assign(e, self.coerce(V(x, OBJ, x), self.rt_(et)))
        else:
            raise Unsupported(type(t).__name__)

    def s_Delete(self, s):
        for t in s.targets:
            if isinstance(t, (ast.Tuple, ast.List)):
                self.s_Delete(ast.Delete(t.elts))
                continue
            if isinstance(t, ast.Attribute):
                self.fail(f"PyObject_DelAttr({self.box(self.x(t.value)).c},{self.k(t.attr)})<0")
                continue
            if isinstance(t, ast.Name):
                self.delete(t.id)
                continue
            o, i = self.box(self.x(t.value)), self.box(self.x(t.slice))
            self.fail(f"PyObject_DelItem({o.c},{i.c})<0")

    def delete(self, n):
        if n in self.global_names:
            self.raise_(f"PyDict_DelItem({self.k(self.g)},{self.k(n)})<0", f'if(PyErr_ExceptionMatches(PyExc_KeyError)) PyErr_Format(PyExc_NameError,"name \'{n}\' is not defined")')
            return
        t = self.vtype(n)
        c, st = self.cell(n) if n in self.info.cells else (f"v_{n}", f"v_{n}_set")
        self.raise_(f"!{st}", self.unbound(n))
        self.e(f"{st}=0;")
        if isref(t) or t == INT:
            self.e(f"{{ {cty(t)} old={c}; {c}=0; {'T_CLEAR' if t == INT else 'Py_XDECREF'}(old); }}/*S*/")
        self.narrow.pop(n, None)
        self.defined.discard(n)

    def static_test(self, e):
        """isinstance() whose answer follows from the types: "0" or "1", else None."""
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            r = self.static_test(e.operand)
            return r and str(1 - int(r))
        if isinstance(e, ast.BoolOp) and isinstance(e.op, ast.And) and isinstance(e.values[0], ast.Call) and any(isinstance(x, Bind) for x in e.values):
            return "0" if self.static_test(e.values[0]) == "0" else None         # a pattern of another type
        if isinstance(e, ast.Call) and (self.is_builtin(e.func, "isinstance") and len(e.args) == 2 or isinstance(e.func, ast.Constant) and e.func.value in (_match.is_sequence, _match.is_mapping)):
            mark = len(self.out)
            c = self.x(e).c
            del self.out[mark:]
            return c if c in ("0", "1") else None
        if self.args is not None and isinstance(e, (ast.Call, ast.Compare, ast.Name)):
            mark, live = len(self.out), len(self.live)
            c = self.truth(self.x(e)).strip("()")
            n = len(self.out) - mark
            del self.out[mark:]
            for q, k, _ in self.live[live:]:
                self.free.setdefault(k, []).append(q)
            del self.live[live:]
            return c if not n and c in ("0", "1") else None
        return None

    def s_Assert(self, s):
        self.assert_(s)
        e = s.test
        if isinstance(e, ast.Call) and self.is_builtin(e.func, "isinstance") and isinstance(e.args[0], ast.Name) and e.args[0].id in self.locals and isinstance(e.args[1], ast.Name):
            c = self.g.get(e.args[1].id)
            if is_struct(c) and isref(self.vtype(e.args[0].id)):
                self.narrow[e.args[0].id] = ("struct", c, False)

    def assert_(self, s):
        c = self.cond(s.test)
        self.e(f"if(!({c})){{")
        if s.msg:
            m = self.box(self.x(s.msg))
            self.e(f"PyErr_SetObject(PyExc_AssertionError,{m.c});")
        else:
            self.e("PyErr_SetNone(PyExc_AssertionError);")
        self.e(f"goto {self.err}; }}")

    def s_Raise(self, s):
        if s.cause:
            x, c = self.box(self.x(s.exc)), self.box(self.x(s.cause))
            self.e(f"RT->raise_from({x.c},{c.c}); goto {self.err};")
            return
        if s.exc is None:
            if not self.exc:
                raise Unsupported("bare raise outside except")
            self.e(f"PyErr_SetRaisedException(Py_NewRef({self.exc})); goto {self.err};")
            return
        v = self.box(self.x(s.exc))
        self.e(f"if(PyExceptionClass_Check({v.c})) PyErr_SetNone({v.c}); else if(PyExceptionInstance_Check({v.c})) PyErr_SetObject((PyObject*)Py_TYPE({v.c}),{v.c});"
               f' else PyErr_SetString(PyExc_TypeError,"exceptions must derive from BaseException"); goto {self.err};')

    def test(self, node):
        """Truth value of an expression as a C int; and/or/not are evaluated as conditions, not as values."""
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return f"(!{self.test(node.operand)})"
        if not isinstance(node, ast.BoolOp):
            return self.truth(self.x(node))
        isand = isinstance(node.op, ast.And)
        r = self.tmp(BOOL)
        d0 = d = set(self.defined)
        self.e(f"{r}={self.test(node.values[0])};")
        depth = 0
        for prev, v in zip(node.values, node.values[1:]):
            mark, live = len(self.out), len(self.live)
            self.settle(d, prev, isand)
            d = set(self.defined)
            c = self.test(v)
            if self.speculable(mark):
                self.e(f"{r}{'&' if isand else '|'}={c};")
                continue
            code = self.out[mark:]
            del self.out[mark:]
            self.out += [f"if({'' if isand else '!'}{r}){{", *code, f"{r}={c};"]
            depth += 1
        self.e("}" * depth) if depth else None
        self.settle(d0, node)
        return r

    def cond(self, node):
        """Evaluate as a condition into a plain int that survives release()."""
        c = self.test(node)
        n = f"c{self.nt}"
        self.nt += 1
        self.decls.append(f"int {n};")
        self.e(f"{n}={c};")
        self.release()
        return n

    def s_If(self, s):
        k = self.static_test(s.test)
        if k is not None:
            for x in s.body if k == "1" else s.orelse:
                self.body_([x])
            return
        b = s.body[0]
        if self.nat and len(s.body) == 1 and not s.orelse and isinstance(b, ast.AugAssign) and isinstance(b.op, ast.Add) and isinstance(b.target, ast.Name) \
                and isinstance(b.value, ast.Constant) and type(b.value.value) is int and b.target.id in self.defined and b.target.id not in self.flagged \
                and self.vars.get(b.target.id, self.declared.get(b.target.id)) in (I64, LIT) and NATIVE_INT:
            c = self.cond(s.test)                       # counting: add 0 or k instead of branching
            self.store(b.target.id, self.binop("add", self.load(b.target.id), V(f"((i64)({c}?{b.value.value}LL:0))", I64)))
            return
        d0 = set(self.defined)
        c = self.cond(s.test)
        d = set(self.defined)
        self.settle(d0, s.test, True)
        self.e(f"if({c}){{")
        self.body(s.body)
        d1, self.defined = self.defined, set(d)
        self.settle(d0, s.test, False)
        self.e("} else {")
        self.body(s.orelse)
        self.e("}")
        if self.leaves(s.body):
            pass
        elif self.leaves(s.orelse):
            self.defined = d1
        else:
            self.defined &= d1

    def leaves(self, b):
        return bool(b) and isinstance(b[-1], (ast.Return, ast.Raise, ast.Break, ast.Continue))

    def loop(self, s, body, defined_after):
        """Shared tail of loops: body, continue label, else clause, break label."""
        n = self.nt
        self.nt += 1
        self.loops.append(n)
        body()
        self.loops.pop()
        self.e(f"cont{n}: __attribute__((unused)); }}")
        self.defined = set(defined_after)
        self.body(s.orelse)
        if s.orelse:
            self.defined = set(defined_after)
        self.e(f"brk{n}: __attribute__((unused));")

    def s_While(self, s):
        self.e("for(;;){")
        forever = isinstance(s.test, ast.Constant) and s.test.value
        d0 = d = set(self.defined)
        if not forever:
            c = self.cond(s.test)
            self.e(f"if(!{c}) break;")
            d = set(self.defined)
            self.settle(d0, s.test, True)
        self.loop(s, lambda: self.body(s.body), d)

    def s_Break(self, s):
        self.run_finals(len(self.loops))
        self.e(f"goto brk{self.loops[-1]};")

    def s_Continue(self, s):
        self.run_finals(len(self.loops))
        self.e(f"goto cont{self.loops[-1]};")

    def nonneg(self, v, args, step):
        """Is the smallest value of range(*args) known to be >= 0?"""
        if len(args) == 1:
            return True
        e = args[0] if step > 0 else args[1]

        def ok(e):
            if isinstance(e, ast.Constant):
                return type(e.value) is int and e.value >= 0
            if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Mult)):
                return ok(e.left) and ok(e.right)
            return isinstance(e, ast.Name) and self.rtargets.get(e.id, False)
        return ok(e) or step < 0 and isinstance(e, ast.UnaryOp) and ast.unparse(e) == "-1"

    def fast_for(self, s):
        """Innermost  for t in range(...)  over native lists.  Because the index is a machine int with known limits,
        one test before the loop can prove every  a[t+c]  in range and all index arithmetic free of overflow;
        the loop then runs without checks. If the test fails, the ordinary checked loop runs."""
        it = s.iter
        if not (NATIVE_CONTAINERS and self.nat and not self.walrus and isinstance(it, ast.Call) and self.is_builtin(it.func, "range", "irange")
                and not self.is_gen and not it.keywords and isinstance(s.target, ast.Name) and not s.orelse and s.target.id not in self.global_names):
            return False
        t = s.target.id
        inner = [n for b in s.body for n in ast.walk(b)]
        if any(isinstance(n, (ast.For, ast.Try, ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp)) for n in inner):
            return False
        stored = {n.id for n in inner if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
        if t in stored or self.rt_(self.declared.get(t) or self.vars.get(t) or I64) != I64:
            return False
        step = 1
        if len(it.args) == 3:
            try:
                step = ast.literal_eval(it.args[2])
            except ValueError:
                return False
            if step not in (1, -1):
                return False
        a = [self.x(x) for x in it.args[:2]]
        if any(v.t not in (I64, LIT, BOOL) for v in a):
            return False
        ends = ([self.lit(0)] + a)[-2:]
        pos = self.nonneg(ends[0] if step > 0 else ends[1], it.args, step)
        lo, hi = [self.keep(self.coerce(v, I64)) for v in ends]
        cur = self.perm(I64)
        self.release()
        d = set(self.defined)

        def emit():
            mark = len(self.out)
            self.defined = set(d)
            self.e(f"for({cur}={lo.c};{cur}{'<' if step > 0 else '>'}{hi.c};{cur}+={step}){{")
            self.rtargets[t] = pos
            self.store(t, V(cur, I64))
            self.loop(s, lambda: self.body(s.body), d)
            self.rtargets.pop(t)
            r = self.out[mark:]
            del self.out[mark:]
            return r
        checked = emit()
        if any("/*S*/" in x for x in checked) or self.bottoms:
            self.out += checked
            return True
        # ---- which accesses does the loop range prove?
        names, pre, conds, rows, proven = {}, [], [], {}, {}

        def inv(e):
            """C expression of a loop-invariant index offset."""
            if isinstance(e, ast.Constant) and type(e.value) is int and abs(e.value) < R30:
                return str(e.value)
            if isinstance(e, ast.Name) and e.id != t and e.id not in stored and e.id in self.defined and e.id not in self.flagged and e.id in self.locals \
                    and self.vtype(e.id) == I64:
                names[e.id] = 1
                return "v_" + e.id
            if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Sub)):
                x, y = inv(e.left), inv(e.right)
                return x and y and f"({x}{'+' if isinstance(e.op, ast.Add) else '-'}{y})"
            return None

        def affine(e):
            """(k, offset) with e == k*t + offset, k in -1, 0, 1."""
            if isinstance(e, ast.Name) and e.id == t:
                return 1, "0"
            c = inv(e)
            if c:
                return 0, c
            if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Sub)):
                x, y = affine(e.left), affine(e.right)
                if x and y:
                    add = isinstance(e.op, ast.Add)
                    k = x[0] + (y[0] if add else -y[0])
                    if k in (-1, 0, 1):
                        return k, f"({x[1]}{'+' if add else '-'}{y[1]})"
            return None

        def var(e):
            """An unchanging list/str/bytes variable."""
            if isinstance(e, ast.Name) and e.id in self.locals and e.id not in stored and e.id in self.defined and e.id not in self.flagged:
                ty = self.vtype(e.id)
                if ty[0] in ("nlist", "str", "bytes") or ty[0] == "list" and ty[1] and ty[1][0] == "nlist":
                    return V("v_" + e.id, ty)
            return None
        moves_rows = any(isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Load) and not (var(n.value) and var(n.value).t[1:2] != ("O",) and var(n.value).t[0] != "list" or isinstance(n.value, ast.Subscript)) for n in inner)
        ords = {id(n.args[0]) for n in inner if isinstance(n, ast.Call) and self.is_builtin(n.func, "ord") and len(n.args) == 1}
        for n in inner:
            if not isinstance(n, ast.Subscript) or isinstance(n.slice, ast.Slice):
                continue
            o = var(n.value)
            if o is None and isinstance(n.value, ast.Subscript) and not isinstance(n.value.slice, ast.Slice) and not moves_rows:
                m = var(n.value.value)
                rt = None if not m else norm(m.t[2]) if m.t[0] == "nlist" and m.t[1] == "O" else norm(m.t[1]) if m.t[0] == "list" else None
                if rt and rt[0] == "nlist" and rt[1] != "O":
                    c = inv(n.value.slice)
                    if c:
                        key = (m.c, c)
                        if key not in rows:              # fetch the row speculatively; a bad row just selects the checked loop
                            h = rows[key] = f"h{self.nt}"
                            self.nt += 1
                            self.decls.append(f"PyObject*{h}=0;")
                            mn, md = self.sh(m)
                            self.shadow[h] = "nlist"
                            conds.append((1, f"({h}=(u64)({c})<(u64){mn}?((PyObject**){md})[{c}]:NULL)&&Py_TYPE({h})==RT->nlist['{rt[1]}']&&({self.sync(h)[3 + len(h) + 2:-1].replace(';', ',').rstrip(',')},1)"))
                        o = V(rows[key], rt)
            if o is None or o.t[0] == "list" or o.t[0] == "str" and id(n) not in ords or o.t[0] == "nlist" and o.t[1] == "O":
                continue
            af = affine(n.slice)
            if af is None:
                continue
            k, c = af
            nn = self.sh(o)[0]
            ends = [f"{c}+{x}" if k == 1 else f"{c}-{x}" for x in (lo.c, f"({hi.c}{-step:+d})")] if k else [c]
            conds += [(2, f"(u64)({x})<(u64){nn}") for x in ends]
            if o.t[0] == "str":
                conds.append((2, f"{o.c}_k==1"))
            idx = f"({c}{'+' if k > 0 else '-'}v_{t})" if k else f"({c})"
            idx = idx if (k, c) != (1, "0") else f"v_{t}"
            self.checks[idx] = nn                        # FASTPY_CHECK=1 verifies every "proven" access
            proven[id(n)] = (o, V(idx, I64))
        calls = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and self.g.get(n.func.id) in self.u.byjf for n in inner if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                    and type(self.g.get(n.func.id)) is _rt.JitFunc)
        if not proven and not calls:
            self.out += checked
            return True
        used = {n.id for n in inner if isinstance(n, ast.Name)}
        for n in self.rtargets:
            if n in used and n not in stored and n in self.defined and n not in self.flagged and self.vtype(n) == I64:
                names[n] = 1
        ranges = {n: (0 if self.rtargets.get(n) else -R30, R30) for n in names}
        first = [f"(u64)({x}+{R30}LL)<={2 * R30}ULL" for x in [lo.c, hi.c]] + [f"(u64)(v_{n}+{-a}LL)<={b - a}ULL" for n, (a, b) in ranges.items()]
        cond = "&&".join(first + [c for _, c in sorted(dict.fromkeys(conds), key=lambda x: x[0])])
        saved = self.small, self.proven, self.sticky
        self.small, self.proven = {**ranges, t: (0 if pos else -R30, R30)}, proven
        exits = any(isinstance(n, (ast.Break, ast.Return, ast.While, ast.Raise, ast.Assert)) for n in inner)
        written = {}                                     # a[t] = ... a[t-1] ...: a chain that cannot be vectorised anyway
        for n in inner:
            if id(n) in proven:
                o, i = proven[id(n)]
                written.setdefault(o.c, [False, set()])[1].add(i.c)
                written[o.c][0] |= not isinstance(n.ctx, ast.Load)
        exits = exits or any(w and len(ix) > 1 for w, ix in written.values())
        self.sticky = None if exits else f"o{self.nt}"
        self.nt += 1
        st = self.sticky
        fast = emit()
        if st and any(f"goto {self.err}" in x for x in fast):      # other exits remain, so deferring the overflow test buys nothing
            self.sticky = st = None
            fast = emit()
        self.small, self.proven, self.sticky = saved
        if st and any(st in x for x in fast):
            self.decls.append(f"i64 {st}=0;")
            fast = [f"{st}=0;", *fast, f"if(UNLIKELY({st}<0)){{ raise_ovf(); goto {self.err}; }}"]
        self.out += [f"if({cond}){{", *fast, "} else {", *checked, "}"]
        return True

    def s_For(self, s):
        if self.fast_for(s):
            return
        d = set(self.defined)

        def bind(v):
            self.assign(s.target, v)
            self.release()
        nested = isinstance(s.target, ast.Name) and isinstance(s.iter, ast.Call) and self.is_builtin(s.iter.func, "range", "irange") \
            and not any(isinstance(n, ast.Name) and n.id == s.target.id and not isinstance(n.ctx, ast.Load) for b in s.body for n in ast.walk(b))
        if nested:
            k = s.iter.args
            self.rtargets[s.target.id] = len(k) == 1 or len(k) == 2 and self.nonneg(None, k, 1)
        self.iterate(s.iter, bind, lambda open_: self.loop(s, lambda: (open_(), self.body(s.body)), d))
        if nested:
            self.rtargets.pop(s.target.id, None)

    def keep(self, v):
        """Move a value into a slot that survives release()."""
        p = self.perm(v.t)
        o, after = self.own(v)
        if isref(v.t) or v.t == INT:
            self.e(f"{'T_CLEAR' if v.t == INT else 'Py_XDECREF'}({p}); {p}={o}; {after}")
            self.e(f"/*S:{p}*/")
        else:
            self.e(f"{p}={v.c};")
        return V(p, v.t)

    def is_builtin(self, node, *names):
        return isinstance(node, ast.Name) and node.id in names and node.id not in self.locals and \
            self.g.get(node.id, getattr(builtins, node.id, None)) in (getattr(builtins, node.id, 0), range)

    def iterate(self, it, bind, run):
        """Open a C loop over `it`; run(open_) must call open_() first inside the body and close the brace."""
        rev = False
        if isinstance(it, ast.Name) and it.id in self.ranges and self.is_builtin(ast.Name("range", ast.Load()), "range") and self.g.get("range", range) is range:
            it = self.ranges[it.id]
        if isinstance(it, ast.Name) and it.id not in self.locals and type(self.g.get(it.id)) is range and self.u.is_const(it.id) and self.is_builtin(ast.Name("range", ast.Load()), "range"):
            r = self.g[it.id]
            it = ast.copy_location(ast.Call(ast.Name("range", ast.Load()), [ast.Constant(x) for x in (r.start, r.stop, r.step)], []), it)
        if isinstance(it, ast.Call) and self.is_builtin(it.func, "reversed") and isinstance(it.args[0], ast.Call) \
                and self.is_builtin(it.args[0].func, "range", "irange"):
            it, rev = it.args[0], True
        if isinstance(it, ast.Call) and self.is_builtin(it.func, "range", "irange") and not it.keywords:
            native = it.func.id == "irange"
            a = [self.x(x) for x in it.args]
            if len(a) == 1:
                a = [self.lit(0)] + a
            if len(a) == 2:
                a.append(self.lit(1))
            native = native or self.nat or any(v.t == I64 for v in a)
            conv = [self.coerce(v if v.t in INTS else self.coerce(v, INT if TAGGED else OBJ), I64) for v in a]
            st = a[2].lit if a[2].t == LIT else None
            if st == 0:
                raise Unsupported("range step 0")
            lo, hi, step = [V(v.c, I64) if w.t == LIT else self.keep(V(v.c, I64)) for v, w in zip(conv, a)]
            if st is None:
                self.raise_(f"{step.c}==0", 'PyErr_SetString(PyExc_ValueError,"range() arg 3 must not be zero")')
            cur = self.perm(I64)
            self.release()
            vt = norm(I64 if native else INT)
            val = V(cur, I64) if vt != INT or not TAGGED else None

            def open_():
                if vt == INT:
                    bind(self.new(INT, f"tint_i64({cur})"))
                elif vt == OBJ:
                    bind(self.box(V(cur, I64)))
                else:
                    bind(val)
            if rev:
                if st != 1:
                    raise Unsupported("reversed(range) with a step")
                self.e(f"for({cur}={hi.c}-1;{cur}>={lo.c};{cur}--){{")
            elif st in (1, -1):
                self.e(f"for({cur}={lo.c};{cur}{'<' if st > 0 else '>'}{hi.c};{cur}+={st}){{")
            else:
                test = f"{cur}{'<' if st > 0 else '>'}{hi.c}" if st else f"({step.c}>0?{cur}<{hi.c}:{cur}>{hi.c})"
                go = self.perm(BOOL)
                self.e(f"for({cur}={lo.c},{go}=1;{go}&&({test});{go}=!__builtin_add_overflow({cur},{step.c},&{cur})){{")
            run(open_)
            return
        if isinstance(it, ast.Call) and self.is_builtin(it.func, "enumerate") and len(it.args) == 1:
            i = self.perm(I64)
            self.e(f"{i}=-1;")

            def bind2(v):
                nv = V(i, I64)
                t = norm(I64 if self.nat else INT)
                pair = [self.coerce(nv, t), v]
                self.pending_pair = pair
                bind_pair(pair)

            def bind_pair(pair):
                bind(("pair", pair))
            tgt_bind = bind

            def outer(v):
                self.e(f"{i}++;")
                t = norm(I64 if self.nat else INT)
                tgt_bind(Pair([self.coerce(V(i, I64), t), v]))
            self.iterate(it.args[0], outer, run)
            return
        if isinstance(it, ast.Call) and self.is_builtin(it.func, "zip") and len(it.args) == 2:
            a, b = [self.x(x) for x in it.args]
            if a.t[0] in ("list", "nlist") and b.t[0] in ("list", "nlist"):
                a, b = self.keep(a), self.keep(b)
                self.release()
                i = self.perm(I64)
                self.e(f"for({i}=0;{i}<{self.len_c(a)}&&{i}<{self.len_c(b)};{i}++){{")
                run(lambda: bind(Pair([self.getitem(a, V(i, I64), True), self.getitem(b, V(i, I64), True)])))
                return
            z = self.vcall(V(self.k(zip), OBJ), [a, b], {})
            self.iter_obj(z, OBJ, bind, run)
            return
        if isinstance(it, ast.Call) and isinstance(it.func, ast.Attribute) and it.func.attr in ("items", "keys", "values") and not it.args:
            o = self.x(it.func.value)
            if o.t[0] == "ndict":
                self.iter_ndict(o, it.func.attr, bind, run)
                return
            v = self.call_method(o, it.func.attr, [], {})
            if o.t[0] == "dict" and it.func.attr == "items":
                self.iter_obj(v, ("tuple", *o.t[1:]), bind, run)
                return
        else:
            v = self.un(self.x(it))
        if v.t[0] in ("struct", "uni"):
            v = self.operator(v, "__iter__", []) or v
        if v.t[0] in ("list", "nlist"):
            v = self.keep(v)
            self.release()
            i = self.perm(I64)
            self.e(f"for({i}=0;{i}<{self.len_c(v)};{i}++){{")
            run(lambda: bind(self.getitem(v, V(i, I64), True)))
            return
        if v.t[0] == "vt" and len(v.t) > 1 and v.t[1] in (I64, F64, BOOL) and len(set(v.t[1:])) == 1:      # for x in (a, b): no tuple is made
            v = self.keep(v)
            self.release()
            i = self.perm(I64)
            self.e(f"for({i}=0;{i}<{len(v.t) - 1};{i}++){{")
            run(lambda: bind(V(f"((({cty(v.t[1])}*)&{v.c})[{i}])", v.t[1])))
            return
        if v.t[0] == "ndict":
            self.iter_ndict(v, "keys", bind, run)
            return
        if v.t == BYTES and LEVEL >= 3 or v.t == STR and LEVEL >= 2:
            v = self.keep(v)
            self.release()
            i = self.perm(I64)
            self.e(f"for({i}=0;{i}<{self.len_c(v)};{i}++){{")
            run(lambda: bind(self.getitem(v, V(i, I64), True)))
            return
        self.iter_obj(v, STR if v.t == STR else v.t[1] if v.t[0] in ("dict", "gen", "vtup") else OBJ, bind, run)

    def iter_obj(self, v, et, bind, run, box=None):
        t = norm(et or OBJ)
        gen = v.t[0] == "gen"
        o = self.box(v)
        p = self.perm(OBJ)
        self.e(f"Py_XSETREF({p},PyObject_GetIter({o.c}));")
        self.fail(f"!{p}")
        self.release()
        if box is not None:
            box["it"] = p
        cur = self.perm(OBJ)
        if gen:                                          # one of our own generators hands over its values unboxed
            cv, fg = self.perm(t), self.perm(BOOL)
            self.scratch.add(cv)
            self.e(f"{fg}=Py_TYPE({p})==RT->gentype&&((Gen*){p})->tc=={gen_code(t)}u;")
            self.e(f"for(;;){{ if({fg}){{ {cty(t)} nv; int r=((Gen*){p})->next((Gen*){p},&nv); if(r<=0){{ if(UNLIKELY(r<0)) goto {self.err}; /*S*/ break; }}")
            if isref(t) and t != OBJ:
                self.e(f"Py_XSETREF({cur},(PyObject*)nv);")
                self.put(cv, self.coerce(V(cur, OBJ), t), t)
                self.release()
            else:
                self.e(f"Py_XSETREF({cv},nv);" if isref(t) else f"T_CLEAR({cv}); {cv}=nv;" if t == INT else f"{cv}=nv;")
            self.e("} else {")
        else:
            self.e("for(;;){")
        self.e(f"Py_XSETREF({cur},PyIter_Next({p})); if(!{cur}){{ if(UNLIKELY(PyErr_Occurred()!=NULL)) goto {self.err}; /*S*/ break; }}")
        if gen:
            self.put(cv, self.coerce(V(cur, OBJ), t), t)
            self.release()
            self.e("} /*S*/")
            run(lambda: bind(V(cv, t)))
        else:
            run(lambda: bind(self.coerce(V(cur, OBJ), t)))

    def iter_ndict(self, v, what, bind, run):
        v = self.keep(v)
        self.release()
        i = self.perm(I64)
        d = f"((NDict*){v.c})"
        _, kt, vt, K, VV = v.t
        self.e(f"for({i}=0;{i}<{d}->nent;{i}++){{ if({d}->ent[{i}].h==NDEAD) continue;")

        def item(which, code, t):
            return self.from_cell(f"{d}->ent[{i}].{which}", code, t)

        def open_():
            if what == "items":
                bind(Pair([item("k", kt, K), item("v", vt, VV)]))
            else:
                bind(item("k", kt, K) if what == "keys" else item("v", vt, VV))
        run(open_)

    def from_cell(self, c, code, t):
        c = f"{c}.{CELL_F[code]}"
        if code == "O":
            return self.coerce(self.new(OBJ, f"Py_NewRef({c})"), norm(t))
        return self.new(norm(t), c if code != "?" else f"({c}!=0)")

    def try_finally(self, s):
        n = self.nt
        self.nt += 1
        saved, d = self.err, set(self.defined)
        self.finals.append((s.finalbody, saved, len(self.loops)))
        self.err = f"fin{n}"
        self.e("{")
        self.body([ast.copy_location(ast.Try(s.body, s.handlers, s.orelse, []), s)] if s.handlers else s.body)
        self.release()
        self.finals.pop()
        self.err = saved
        gone = self.leaves(s.body) and not s.handlers
        self.body(s.finalbody)
        after = self.defined
        self.e(f"}} goto endfin{n};")
        self.e(f"fin{n}: __attribute__((unused));")
        self.e("/*CLEARTEMPS*/")
        ex = self.perm(OBJ)
        self.e(f"Py_XSETREF({ex},PyErr_GetRaisedException());")
        self.defined = set(d)
        old, self.exc = self.exc, ex
        self.body(s.finalbody)
        self.exc = old
        self.e(f"PyErr_SetRaisedException(Py_NewRef({ex})); goto {saved};")
        self.e(f"endfin{n}: __attribute__((unused));")
        self.defined = after if not gone else after | d

    def run_finals(self, depth):
        """Code of the finally blocks left by a return, break or continue."""
        fs, err = self.finals, self.err
        while self.finals and self.finals[-1][2] >= depth:
            b, self.err, _ = self.finals[-1]
            self.finals = self.finals[:-1]
            d = set(self.defined)
            self.body(b)
            self.defined = d
        self.finals, self.err = fs, err

    def s_Try(self, s):
        if s.finalbody:
            self.try_finally(s)
            return
        n = self.nt
        self.nt += 1
        saved, d = self.err, set(self.defined)
        self.err = f"exc{n}"
        self.e("{")
        nrefs_live = list(self.live)
        self.body(s.body)
        self.err = saved
        d_after = set(self.defined)
        self.body(s.orelse)
        d_else = set(self.defined)
        self.e(f"}} goto endtry{n};")
        self.e(f"exc{n}: __attribute__((unused));")
        self.e(f"/*CLEARTEMPS*/")
        ex = self.perm(OBJ)
        self.e(f"Py_XSETREF({ex},PyErr_GetRaisedException());")
        ends = d_else
        for h in s.handlers:
            self.defined = set(d)
            if h.type is not None:
                ty = self.box(self.x(h.type))
                c = self.chk_int(f"PyErr_GivenExceptionMatches({ex},{ty.c})")
                self.e(f"if({c}){{")
            else:
                self.e("{")
            self.release()
            if h.name:
                self.store(h.name, V(ex, OBJ))
            old, self.exc = self.exc, ex
            self.body(h.body)
            self.exc = old
            if not self.leaves(h.body):
                ends = ends & self.defined
            self.e(f"goto endtry{n}; }}")
        self.e(f"PyErr_SetRaisedException(Py_NewRef({ex})); goto {self.err};")
        self.e(f"endtry{n}: __attribute__((unused));")
        self.defined = ends

    # ================================================================ expressions
    def x(self, node, want=None):
        if isinstance(node, V):
            return node
        if want is not None and want[0] == "opt":
            want = want[1]
        if want is not None and want[0] in ("nlist", "ndict", "list", "dict"):
            r = self.native_display(node, want)
            if r is not None:
                return r
        m = getattr(self, "x_" + type(node).__name__, None)
        if m is None:
            raise Unsupported(f"{type(node).__name__} (line {getattr(node, 'lineno', '?')})")
        if want is not None and type(node) in (ast.List, ast.ListComp, ast.IfExp):
            return m(node, want)
        if want is not None and want[0] == "nlist" and isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            return self.x_Subscript(node, want)          # list(range(n))[::-1]
        return m(node)

    def x_Constant(self, n):
        v = n.value
        if v is None:
            return V("Py_None", NONE)
        if v is True or v is False:
            return V(str(int(v)), BOOL) if TAGGED else V("Py_True" if v else "Py_False", OBJ)
        if type(v) is int:
            return self.lit(v)
        if type(v) is float:
            return V(self.fconst(v), F64) if UNBOX_FLOAT else V(self.k(v), OBJ)
        if type(v) in (str, bytes):
            return V(self.k(v), STR if type(v) is str else BYTES)
        return V(self.k(v), OBJ)

    def x_Name(self, n):
        name = n.id
        if self.args is not None and name in self.locals:
            if name not in self.args:
                raise Unsupported("local used before assignment")
            return self.args[name]
        if name in self.locals and name not in self.global_names:
            return self.load(name)
        g = self.g
        if name in g:
            val = g[name]
            if type(val) in (int, float, bool) and self.u.is_const(name):
                return self.x_Constant(ast.Constant(val))
            if callable(val) and (is_struct(val) or val in self.u.byjf if type(val) is _rt.JitFunc else is_struct(val)):
                return V(self.k(val), OBJ)
            t = self.u.module_ann(name, self.nat)
            v = self.new(OBJ, f"Py_XNewRef({self.u.glob(self.k(g), self.k(name))})")
            self.raise_(f"!{v.c}", f'PyErr_Format(PyExc_NameError,"name \'{name}\' is not defined")')
            return self.coerce(v, norm(t)) if t else v
        if hasattr(builtins, name):
            return V(self.k(getattr(builtins, name)), OBJ)
        v = self.new(OBJ, f"Py_XNewRef({self.u.glob(self.k(g), self.k(name))})")
        self.raise_(f"!{v.c}", f'PyErr_Format(PyExc_NameError,"name \'{name}\' is not defined")')
        return v

    def x_NamedExpr(self, n):
        v = self.x(n.value)
        self.store(n.target.id, V(v.c, v.t, None, v.lit))
        self.e("/*bind*/")
        return self.load(n.target.id)

    def x_BinOp(self, n):
        op, sym = BINOPS[type(n.op)]
        if op == "mod" and isinstance(n.left, ast.Constant) and type(n.left.value) is str and LEVEL >= 5:
            r = self.percent(n.left.value, n.right.elts if isinstance(n.right, ast.Tuple) else [n.right])
            if r is not None:
                return r
        # Only the low bits of  (a*b + c) & mask  are demanded, so the arithmetic may wrap
        # and still give exactly CPython's answer: no overflow trap, no bigint.
        if op == "and" and NATIVE_INT:
            for e, m in ((n.left, n.right), (n.right, n.left)):
                mv = self.const_int(m)
                if mv is not None and 0 <= mv < 2**64 and isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Sub, ast.Mult, ast.LShift)):
                    mark = len(self.out)
                    try:
                        c = self.wrapping(e)
                    except NotWrapping:
                        del self.out[mark:]
                        continue
                    r = f"({c}&{mv}ULL)"
                    return self.new(I64, f"(i64){r}") if mv < 2**63 else self.new(U64, r)
        return self.binop(op, self.x(n.left), self.x(n.right))

    def const_int(self, n):
        if isinstance(n, ast.Constant) and type(n.value) is int:
            return n.value
        if isinstance(n, ast.Name) and n.id not in self.locals and type(self.g.get(n.id)) is int and self.u.is_const(n.id):
            return self.g[n.id]
        return None

    def wrapping(self, n):
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult)):
            return f"({self.wrapping(n.left)}{BINOPS[type(n.op)][1]}{self.wrapping(n.right)})"
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.LShift):
            s = self.const_int(n.right)
            if s is not None and 0 <= s < 64:
                return f"({self.wrapping(n.left)}<<{s})"
        v = self.x(n)
        if v.t == LIT:
            return f"{v.lit % 2**64}ULL"
        if v.t not in (I64, U64, BOOL):
            raise NotWrapping
        return f"((u64)({v.c}))"

    def binop(self, op, a, b, inplace=False):
        if a.t == LIT and b.t == LIT:
            try:
                if op in ("shl", "pow") and b.lit > 4096:
                    raise Unsupported("huge constant")
                r = {"add": lambda x, y: x + y, "sub": lambda x, y: x - y, "mul": lambda x, y: x * y, "fdiv": lambda x, y: x // y, "mod": lambda x, y: x % y,
                     "and": lambda x, y: x & y, "or": lambda x, y: x | y, "xor": lambda x, y: x ^ y, "shl": lambda x, y: x << y, "shr": lambda x, y: x >> y,
                     "div": lambda x, y: x / y, "pow": lambda x, y: x ** y}[op](a.lit, b.lit)
                return self.x_Constant(ast.Constant(r))
            except (ArithmeticError, ValueError):
                pass
            a, b = self.coerce(a, self.rt_(LIT)), self.coerce(b, self.rt_(LIT))
        a, b = self.un(a), self.un(b)
        if a.t in NATIVE | {LIT} and b.t in NATIVE | {LIT}:
            if F64 in (a.t, b.t):
                return self.fbin(op, self.coerce(a, F64), self.coerce(b, F64), b)
            if a.t == b.t == BOOL and op in ("and", "or", "xor"):
                return V(f"(({a.c}){dict(zip(('and', 'or', 'xor'), '&|^'))[op]}({b.c}))", BOOL)
            if I64 in (a.t, b.t) or U64 in (a.t, b.t):
                return self.ibin(op, a, b)
            if a.t == b.t == BOOL and self.nat:
                return self.ibin(op, self.coerce(a, I64), self.coerce(b, I64))
            return self.tbin(op, self.coerce(a, INT), self.coerce(b, INT), b)
        dunder = {"div": "truediv", "fdiv": "floordiv", "shl": "lshift", "shr": "rshift"}.get(op, op)
        if a.t[0] in ("struct", "uni") and not (inplace and any(hasattr(c, f"__i{dunder}__") for c in a.t[1:] if isinstance(c, type))):
            r = self.operator(a, f"__{dunder}__", [b])
            if r is not None:
                return r
        elif b.t[0] == "struct" and a.t in NATIVE | {LIT}:
            r = self.operator(b, f"__r{dunder}__", [a])
            if r is not None:
                return r
        # container arithmetic that keeps a useful static type
        rt = OBJ
        if op == "mul" and a.t[0] in ("list", "nlist"):
            rt = a.t
        elif op == "add" and inplace and a.t[0] == "nlist":
            rt = a.t
            if b.t[0] == "nlist" and b.t[1] == a.t[1]:
                pass
            elif a.c.startswith("v_") and a.c[2:] in self.cand:       # the element type may have to widen
                self.widen_check(a, V("", b.t[1] or OBJ if b.t[0] == "list" else OBJ))
        elif op == "add" and a.t[0] == "nlist" and a.t == b.t:
            rt = a.t
        elif op == "add" and a.t[0] == "list" and b.t[0] == "list":
            rt = ("list", join(a.t[1], b.t[1]))
        elif op == "add" and a.t == b.t and a.t in (STR, BYTES):
            rt = a.t
        elif op == "mod" and a.t == STR:
            rt = STR
        x, y = self.box(a), self.box(b)
        if op == "pow":
            return self.chk(OBJ, f"PyNumber_Power({x.c},{y.c},Py_None)")
        fn = OSLOW[op]
        if inplace and not (a.t in NATIVE or b.t in NATIVE) and op in ("add", "mul", "or", "and", "sub", "xor") and a.t not in (STR, BYTES):
            fn = {"add": "PyNumber_InPlaceAdd", "mul": "PyNumber_InPlaceMultiply", "or": "PyNumber_InPlaceOr", "and": "PyNumber_InPlaceAnd",
                  "sub": "PyNumber_InPlaceSubtract", "xor": "PyNumber_InPlaceXor"}[op]
            if LEVEL >= 2 and op in ("add", "sub", "mul"):
                r = self.tmp(OBJ)
                self.e(f"{r}=(PyFloat_CheckExact({x.c})||PyLong_CheckExact({x.c}))?{OSLOW[op]}({x.c},{y.c}):{fn}({x.c},{y.c});")
                self.fail(f"!{r}")
                return V(r, rt, r)
        r = self.chk(OBJ, f"{fn}({x.c},{y.c})")
        return V(r.c, rt, r.tmp)

    def fbin(self, op, a, b, braw):
        if op in ("add", "sub", "mul"):
            return self.new(F64, f"({a.c}){dict(add='+', sub='-', mul='*')[op]}({b.c})")
        if op in ("div", "fdiv", "mod"):
            if not (braw.t == LIT and braw.lit) and not re.fullmatch(r"\(-?0x1\.[0-9a-f]+p[-+]\d+\)", b.c) and not (braw.rng and braw.rng[0] > 0):
                self.raise_(f"({b.c})==0.0", "raise_zdiv()")
            return self.new(F64, {"div": f"({a.c})/({b.c})", "fdiv": f"ffloordiv_py({a.c},{b.c})", "mod": f"fmod_py({a.c},{b.c})"}[op])
        if op == "pow":
            r = self.new(F64, f"pow({a.c},{b.c})")
            self.raise_(f"({a.c})==0.0&&({b.c})<0", 'PyErr_SetString(PyExc_ZeroDivisionError,"zero to a negative power")')
            self.raise_(f"isnan({r.c})&&!isnan({a.c})&&!isnan({b.c})", 'PyErr_SetString(PyExc_ValueError,"fastpy: complex result of float power")')
            self.raise_(f"isinf({r.c})&&isfinite({a.c})&&isfinite({b.c})", 'PyErr_SetString(PyExc_OverflowError,"Numerical result out of range")')
            return r
        raise Unsupported(f"float {op}")

    def ibin(self, op, a, b):
        shift = op in ("shl", "shr")
        t = a.t if shift and a.t in (I64, U64) else U64 if U64 in (a.t, b.t) else I64
        if t == U64 and (a.t == LIT and a.lit < 0 or b.t == LIT and b.lit < 0):
            raise Unsupported("u64 with a negative literal")
        nz = b.t == LIT and b.lit not in (0, -1)
        ra, rb = self.rng(a), self.rng(b)
        blit = b.lit if b.t == LIT else None
        a = self.coerce(a, t)
        b = self.coerce(b, I64 if shift else t)
        c = cty(t)
        if op in ("add", "sub", "mul"):
            r = self.tmp(t)
            sym = dict(add="+", sub="-", mul="*")[op]
            rng = None
            if ra and rb and t == I64:
                q = [ra[0] + rb[0], ra[1] + rb[1]] if op == "add" else [ra[0] - rb[1], ra[1] - rb[0]] if op == "sub" else [x * y for x in ra for y in rb]
                rng = (min(q), max(q)) if min(q) >= -2**63 and max(q) < 2**63 else None
            if rng:
                self.e(f"{r}=({a.c}){sym}({b.c});")
                return V(r, t, rng=rng)
            if MODE == "wrap":
                self.e(f"{r}=({c})((u64)({a.c}){sym}(u64)({b.c}));")
            elif self.sticky and op != "mul" and t == I64:
                self.e(f"{r}=(i64)((u64)({a.c}){sym}(u64)({b.c})); {self.sticky}|=(({a.c})^{'(' + b.c + ')' if op == 'sub' else r})&(({a.c if op == 'sub' else b.c})^{r});")
            else:
                self.e(f"if(UNLIKELY(__builtin_{op}_overflow({a.c},{b.c},&{r}))){{ raise_ovf(); goto {self.err}; }}")
            return V(r, t)
        if op in ("fdiv", "mod"):
            if ra and rb and t == I64 and ra[0] >= 0 and rb[0] > 0:
                v = self.new(t, f"({a.c}){'/' if op == 'fdiv' else '%'}({b.c})" if not (blit and blit & (blit - 1) == 0) else
                             f"({a.c})>>{blit.bit_length()-1}" if op == "fdiv" else f"({a.c})&{blit-1}LL")
                v.rng = (0, ra[1] // rb[0]) if op == "fdiv" else (0, min(ra[1], rb[1] - 1))
                return v
            if not nz:
                self.raise_(f"({b.c})==0", "raise_zdiv()")
                if t == I64 and MODE != "wrap":
                    self.raise_(f"({b.c})==-1&&({a.c})==INT64_MIN", "raise_ovf()")
            if t == U64:
                return self.new(t, f"({a.c}){'/' if op == 'fdiv' else '%'}({b.c})")
            if blit and blit > 0 and blit & (blit - 1) == 0:
                return self.new(t, f"({a.c})>>{blit.bit_length()-1}" if op == "fdiv" else f"({a.c})&{blit-1}LL")
            return self.new(t, f"{'fdiv_raw' if op == 'fdiv' else 'fmod_raw'}({a.c},{b.c})")
        if op in ("and", "or", "xor"):
            return self.new(t, f"({a.c}){dict(zip(('and', 'or', 'xor'), '&|^'))[op]}({b.c})")
        if op == "shr":
            if blit is None or blit < 0:
                self.raise_(f"({b.c})<0", 'PyErr_SetString(PyExc_ValueError,"negative shift count")')
                return self.new(t, f"({b.c})>63?({'0' if t == U64 else f'({a.c})<0?-1:0'}):({a.c})>>({b.c})")
            return self.new(t, f"({a.c})>>{blit}" if blit < 64 else ("0" if t == U64 else f"({a.c})<0?-1:0"))
        if op == "shl":
            if blit is None or blit < 0:
                self.raise_(f"({b.c})<0", 'PyErr_SetString(PyExc_ValueError,"negative shift count")')
            if MODE != "wrap":
                self.raise_(f"({a.c})!=0&&(({b.c})>63||(({c})((u64)({a.c})<<({b.c}))>>({b.c}))!=({a.c}))", "raise_ovf()")
            return self.new(t, f"({b.c})>63?0:({c})((u64)({a.c})<<({b.c}))")
        if op == "div":
            if t == U64:
                x, y = self.box(a), self.box(b)
                return self.coerce(self.chk(OBJ, f"PyNumber_TrueDivide({x.c},{y.c})"), F64)
            if not nz:
                self.raise_(f"({b.c})==0", "raise_zdiv()")
            return self.chk(F64, f"truediv_i64({a.c},{b.c})")
        if op == "pow":
            if blit is None or blit < 0:
                self.raise_(f"({b.c})<0", 'PyErr_SetString(PyExc_ValueError,"native int to a negative power")')
            if t == U64:
                raise Unsupported("u64 power")
            r = self.tmp(I64)
            self.raise_(f"powi_i64({a.c},{b.c},&{r})", "raise_ovf()")
            return V(r, I64)
        raise Unsupported(op)

    def rng(self, v):
        return v.rng or ((v.lit, v.lit) if v.t == LIT else (0, 1) if v.t == BOOL else None)

    def tbin(self, op, a, b, braw):
        if op == "div":
            x, y = self.box(a), self.box(b)
            return self.coerce(self.chk(OBJ, f"PyNumber_TrueDivide({x.c},{y.c})"), F64)
        if op == "pow":
            x, y = self.box(a), self.box(b)
            r = self.chk(OBJ, f"PyNumber_Power({x.c},{y.c},Py_None)")
            return self.coerce(r, INT) if braw.t == LIT and braw.lit >= 0 else r
        return self.chk(INT, f"tint_{op}({a.c},{b.c})")

    def x_UnaryOp(self, n):
        if isinstance(n.op, ast.Not):
            return self.boolv(f"!{self.truth(self.x(n.operand))}")
        v = self.x(n.operand)
        if v.t == LIT:
            return self.lit(-v.lit if isinstance(n.op, ast.USub) else ~v.lit if isinstance(n.op, ast.Invert) else v.lit)
        if isinstance(n.op, ast.USub):
            if v.t == F64:
                return self.new(F64, f"-({v.c})")
            if v.t in INTS:
                return self.binop("sub", self.lit(0), v)
            return self.chk(OBJ, f"PyNumber_Negative({self.box(v).c})")
        if isinstance(n.op, ast.Invert):
            if v.t == I64:
                return V(f"(~({v.c}))", I64)
            if v.t == INT:
                return self.binop("sub", self.lit(-1), v)
            return self.chk(OBJ, f"PyNumber_Invert({self.box(v).c})")
        return v if v.t in (I64, U64, F64, INT) else self.chk(OBJ, f"PyNumber_Positive({self.box(v).c})")

    def boolv(self, c):
        """Conditions stay native in every mode; storing one boxes it when required."""
        return self.new(BOOL, c)

    def merge(self, branches):
        """Evaluate alternatives [(prologue, node, epilogue)] into one slot of the joined type."""

    def x_BoolOp(self, n):
        d = set(self.defined)
        r = self.boolop(n)
        self.settle(d, n)
        return r

    def boolop(self, n):
        # result type: probe each operand, then evaluate with short circuit
        isand = isinstance(n.op, ast.And)
        ts = [self.probe(e) for e in n.values]
        t = None
        for q in ts:
            t = join(t, q)
        t = self.rt_(t) if t != BOOL else BOOL
        if t == NONE:
            t = OBJ
        r = self.tmp(t)
        self.boolchain(n.values, isand, t, r)
        return V(r, t, r if isref(t) or t == INT else None)

    def speculable(self, mark):
        """Emitted code since `mark` is a few plain computations that may run even when the program would skip them."""
        code = self.out[mark:]
        return len(code) <= 5 and all(re.fullmatch(r"\w+=[^;]*;", x) and not re.search(r"[A-Za-z_]\w*\(|/|%|->", x) for x in code)

    def boolchain(self, vals, isand, t, r):
        if vals[0] is not None:
            before = set(self.defined)
            v = self.x(vals[0])
            self.put(r, v, t)
            self.settle(before, vals[0], isand)
        if len(vals) > 1:
            c = self.truth(V(r, t))
            mark = len(self.out)
            if t == BOOL:                                # cheap, effect-free right side: no branch
                w = self.x(vals[1])
                if w.t == BOOL and self.speculable(mark):
                    self.e(f"{r}={r}{'&' if isand else '|'}({w.c});")
                    if len(vals) > 2:
                        self.boolchain([None, *vals[2:]], isand, t, r)
                    return
                del self.out[mark:]
            self.e(f"if({'' if isand else '!'}{c}){{")
            self.boolchain(vals[1:], isand, t, r)
            self.e("}")

    def put(self, r, v, t):
        v = self.coerce(v, t)
        o, after = self.own(v)
        if isref(t):
            self.e(f"Py_XSETREF({r},{o}); {after}")
        elif t == INT:
            self.e(f"{{ tint nv={o}; {after} T_CLEAR({r}); {r}=nv; }}")
        else:
            self.e(f"{r}={v.c};")

    def probe(self, node, want=None):
        """Type of an expression, discarding the emitted code."""
        mark, live = len(self.out), len(self.live)
        t = self.x(node, want).t
        del self.out[mark:]
        for n, c, r in self.live[live:]:
            self.free.setdefault(c, []).append(n)
        del self.live[live:]
        return t

    def x_IfExp(self, n, want=None):
        k = self.static_test(n.test)
        if k is not None:
            return self.x(n.body if k == "1" else n.orelse, want)
        d0 = set(self.defined)
        c = self.test(n.test)
        try:
            return self.ifexp(n, want, c, d0)
        finally:
            self.settle(d0, n)

    def ifexp(self, n, want, c, d0):
        def side(e, val):
            self.settle(d0, n.test, val)
            return e
        t = self.rt_(join(self.probe(side(n.body, True), want), self.probe(side(n.orelse, False), want)))
        if want is not None and want[0] == "opt" and t == OBJ:
            t = norm(want)
        r = self.tmp(t)
        if t in (I64, F64, U64, BOOL):
            mark = len(self.out)
            x, y = self.coerce(self.x(side(n.body, True), want), t), self.coerce(self.x(side(n.orelse, False), want), t)
            if self.speculable(mark):
                self.e(f"{r}={c}?{x.c}:{y.c};")
                return V(r, t)
            del self.out[mark:]
        self.e(f"if({c}){{")
        self.put(r, self.x(side(n.body, True), want), t)
        self.e("} else {")
        self.put(r, self.x(side(n.orelse, False), want), t)
        self.e("}")
        return V(r, t, r if isref(t) or t == INT else None)

    def x_Compare(self, n):
        if len(n.ops) == 1:
            return self.boolv(self.cmp(n.ops[0], self.x(n.left), self.x(n.comparators[0])))
        r = self.tmp(BOOL)
        left = self.x(n.left)
        depth = 0
        for i, (op, cn) in enumerate(zip(n.ops, n.comparators)):
            right = self.x(cn)
            self.e(f"{r}={self.cmp(op, left, right)};")
            if i < len(n.ops) - 1:
                self.e(f"if({r}){{")
                depth += 1
            left = right
        self.e("}" * depth)
        return V(r, BOOL)

    def cmp(self, op, a, b):
        if isinstance(op, (ast.Is, ast.IsNot)):
            s = "==" if isinstance(op, ast.Is) else "!="
            if (a.t in NATIVE or a.t[0] == "vt") and b.t == NONE:
                return "0" if s == "==" else "1"
            return f"({self.box(a).c}{s}{self.box(b).c})"
        if isinstance(op, (ast.In, ast.NotIn)):
            neg = "!" if isinstance(op, ast.NotIn) else ""
            b = self.un(b)
            if b.t[0] == "nlist" and b.t[1] == "i" and a.t in (I64, LIT, BOOL) and NATIVE_INT and (a.t != LIT or -2**63 <= a.lit < 2**63):
                return f"{neg}(nl_index_i((NList*){b.c},{self.coerce(a, I64).c})>=0)"
            if b.t[0] == "ndict":
                return f"{neg}({self.nd_find(b, a)}!=NULL)"
            if b.t[0] == "dict":
                return f"{neg}{self.chk_int(f'PyDict_Contains({b.c},{self.box(a).c})')}"
            return f"{neg}{self.chk_int(f'PySequence_Contains({b.c},{self.box(a).c})')}"
        name, sym = CMPS[type(op)]
        if name not in ("eq", "ne"):
            a, b = self.un(a), self.un(b)
        if a.t[0] == b.t[0] == "vt" and len(a.t) == len(b.t) and name in ("eq", "ne"):
            c = "&&".join(self.cmp(ast.Eq(), self.item(a, i), self.item(b, i)) for i in range(len(a.t) - 1))
            return f"({'!' if name == 'ne' else ''}({c}))"
        if a.t == LIT and b.t == LIT:
            return str(int(eval(f"{a.lit}{sym}{b.lit}")))
        num = NATIVE | {LIT}
        if a.t in num and b.t in num:
            if F64 in (a.t, b.t):
                o = b if a.t == F64 else a
                if o.t in (F64, BOOL) or o.t == LIT and abs(o.lit) < 2**53:
                    return f"(({self.coerce(a, F64).c}){sym}({self.coerce(b, F64).c}))"
                if o.t == I64:
                    r = self.tmp(BOOL)
                    x, y = [v.c if v.t == F64 else f"((f64)({v.c}))" for v in (a, b)]
                    p, q = [("box_f64" if v.t == F64 else "box_i64") + f"({v.c})" for v in (a, b)]
                    self.e(f"if(LIKELY(EXACT53({o.c}))) {r}={x}{sym}{y}; else {{ PyObject*x_={p},*y_={q}; {r}=x_&&y_?o_{name}(x_,y_):-1; Py_XDECREF(x_); Py_XDECREF(y_); if(UNLIKELY({r}<0)) goto {self.err}; }}/*NS*/")
                    return f"({r})"
                x, y = self.box(a), self.box(b)          # exact int/float comparison
                return self.chk_int(f"o_{name}({x.c},{y.c})")
            if a.t == b.t and a.t != INT:
                return f"(({a.c}){sym}({b.c}))"
            if INT not in (a.t, b.t):
                for t in (I64, U64):
                    if {a.t, b.t} <= {t, LIT, BOOL} and all(v.t != LIT or (-2**63 <= v.lit < 2**63 if t == I64 else 0 <= v.lit < 2**64) for v in (a, b)):
                        return f"(({self.coerce(a, t).c}){sym}({self.coerce(b, t).c}))"
            x, y = self.coerce(a, INT), self.coerce(b, INT)
            return self.chk_int(f"tint_{name}({x.c},{y.c})")
        if name in ("eq", "ne") and a.t[0] == "struct" and not a.t[2] and b.t[0] == "struct" and (issubclass(a.t[1], b.t[1]) or a.t[1].__eq__ is b.t[1].__eq__) \
                and a.t[1].__eq__ is not object.__eq__ and a.t[1].__ne__ is object.__ne__:
            r = self.operator(a, "__eq__", [b])
            if r is not None:
                return f"{'!' if name == 'ne' else ''}({self.truth(r)})"
        if name in ("eq", "ne") and a.t[0] == b.t[0] == "struct" and a.t[1].__eq__ is object.__eq__:
            return f"({a.c}{sym}{b.c})"
        if a.t == b.t == STR and name in ("eq", "ne"):
            return f"({'!' if name == 'ne' else ''}PyUnicode_Equal({a.c},{b.c}))"
        x, y = self.box(a), self.box(b)
        return self.chk_int(f"o_{name}({x.c},{y.c})")

    # ---- attributes
    def field(self, t, name):
        f = t[1].__fp_fields__.get(name) if t[0] == "struct" else None
        if f is None:
            return None
        ty = norm(of_ann(f[1], self.g_of(t[1]), getattr(t[1], "__fp_nat__", False)))
        if STORE.get(ty, "O") != t[1].__fp_codes__[name]:     # annotation resolved differently when the class was laid out
            raise Unsupported(f"field {name}: annotation not resolvable when the struct was defined")
        return f[0], ty

    def g_of(self, cls):
        import sys
        return sys.modules[cls.__module__].__dict__

    def x_Attribute(self, n):
        if isinstance(n.value, ast.Name) and n.value.id not in self.locals and self.g.get(n.value.id) is math and type(getattr(math, n.attr, None)) is float:
            return self.x_Constant(ast.Constant(getattr(math, n.attr)))
        if isinstance(n.value, ast.Name) and n.value.id not in self.locals:
            c = self.g.get(n.value.id)
            if isinstance(c, type) and c.__module__ == self.g.get("__name__"):
                r = self.class_const(c, n.attr)
                if r is not None:
                    return r
        return self.getattr(self.x(n.value), n.attr)

    def slot(self, o, name, f):
        if o.t[2]:
            self.raise_(f"{o.c}==Py_None", f'raise_none("{name}")')
        return f"((StructObj*){o.c})->f[{f[0]}]"

    def getattr(self, o, name):
        o = self.un(o)
        f = self.field(o.t, name)
        if f is None and o.t[0] == "struct":
            r = self.class_const(o.t[1], name)
            if r is not None:
                return r
        if o.t[0] == "uni":                              # the same slot in every member class
            fs = {self.field(("struct", c, False), name) for c in o.t[1:]}
            if len(fs) == 1 and None not in fs and not any(c.__subclasses__() for c in o.t[1:]):
                ok = "&&".join(f"Py_TYPE({o.c})!=(PyTypeObject*){self.k(c)}" for c in o.t[1:])
                self.raise_(ok, f'raise_type("{" | ".join(c.__name__ for c in o.t[1:])}",{o.c})')
                o = V(o.c, ("struct", o.t[1], False))
                f = fs.pop()
        if f is None:
            return self.chk(OBJ, f"PyObject_GetAttr({self.box(o).c},{self.k(name)})")
        c, t = self.slot(o, name, f), f[1]
        if t in (I64, U64, F64):
            return self.new(t, f"{c}.{ {I64: 'i', U64: 'u', F64: 'd'}[t]}")
        if t == BOOL:
            return self.new(t, f"*(char*)&{c}")
        if t == INT:
            return self.new(t, f"T_INC({c}.i)")
        if t[0] == "vt":
            self.raise_(f"!{c}.o", f'PyErr_SetString(PyExc_AttributeError,"{name}")')
            return self.coerce(V(f"{c}.o", OBJ), t)
        v = self.new(OBJ, f"Py_XNewRef({c}.o)")
        self.raise_(f"!{v.c}", f'PyErr_SetString(PyExc_AttributeError,"{name}")')
        if t[0] in ("struct", "nlist", "ndict", "list", "dict", "str", "bytes", "tuple") and name not in LOOSE and name not in VARIED and o.t[1].__fp_fields__[name][1] is not object:
            return V(v.c, t, v.tmp)                      # every store to the field has been checked
        return self.coerce(v, t)

    def setattr(self, o, name, v):
        o = self.un(o)
        f = self.field(o.t, name)
        if f is None:
            self.fail(f"PyObject_SetAttr({self.box(o).c},{self.k(name)},{self.box(v).c})<0")
            return
        t = f[1]
        v = self.coerce(v, t)
        c = self.slot(o, name, f)
        if t in (I64, U64, F64):
            self.e(f"{c}.{ {I64: 'i', U64: 'u', F64: 'd'}[t]}={v.c};")
        elif t == BOOL:
            self.e(f"*(char*)&{c}=(char){v.c};")
        else:
            if t[0] == "vt":
                v = self.box(v)
                t = OBJ
            x, after = self.own(v)
            m = "i" if t == INT else "o"
            if self.fresh and self.fresh[0] == o.c and name not in self.fresh[1]:      # the slot is still empty
                self.fresh[1].add(name)
                self.e(f"{c}.{m}={x}; {after}")
                return
            self.e(f"{{ {cty(t)} old={c}.{m}; {c}.{m}={x}; {after} {'T_CLEAR' if t == INT else 'Py_XDECREF'}(old); }}")

    # ---- subscripts
    def x_Slice(self, n):
        p = [self.box(self.x(e)).c if e else "Py_None" for e in (n.lower, n.upper, n.step)]
        return self.chk(OBJ, f"PySlice_New({','.join(p)})")

    def x_Subscript(self, n, want=None):
        if id(n) in self.proven:
            return self.getitem(*self.proven[id(n)], True)
        r = self.with_row(n, lambda o: self.getitem(o, self.x(n.slice)))
        if r is not None:
            return r
        o = self.un(self.x(n.value, want))
        if isinstance(n.slice, ast.Slice):
            r = self.slice_of(o, n.slice)
            if r is not None:
                return r
            r = self.chk(OBJ, f"PyObject_GetItem({self.box(o).c},{self.x(n.slice).c})")
            return V(r.c, o.t if o.t[0] in ("list", "nlist", "str", "bytes") else OBJ, r.tmp)
        return self.getitem(o, self.x(n.slice))

    def with_row(self, n, use):
        """For  m[i][j]  with m a list of lists: borrow the row instead of counting a reference, provided nothing
        that `use` emits can run Python code. Returns None if that does not apply."""
        v = n.value
        if not (NATIVE_CONTAINERS and isinstance(v, ast.Subscript) and not isinstance(v.slice, ast.Slice) and not isinstance(n.slice, ast.Slice)):
            return None
        mark = len(self.out)
        o = self.x(v.value)
        et = norm(o.t[2]) if o.t[0] == "nlist" and o.t[1] == "O" else norm(o.t[1] or OBJ) if o.t[0] == "list" else OBJ
        if et[0] != "nlist":
            del self.out[mark:]
            return None
        c = self.index(o, self.x(v.slice))
        b = f"h{self.nt}"
        self.nt += 1
        self.decls.append(f"PyObject*{b}=0;")
        self.e(f"{b}=((PyObject**){self.sh(o)[1]})[{c}];")
        row = self.coerce(V(b, OBJ), et)
        self.e(f"/*S:{b}*/")
        m2 = len(self.out)
        r = use(row)
        if any("/*S*/" in x for x in self.out[m2:]):
            del self.out[mark:]
            return None
        return r if r is not None else True

    def len_c(self, v):
        if v.t[0] in ("nlist", "list", "str", "bytes"):
            return self.sh(v)[0]
        if v.t[0] == "vt":
            return str(len(v.t) - 1)
        return {"ndict": f"((NDict*){v.c})->used", "tuple": f"PyTuple_GET_SIZE({v.c})", "dict": f"PyDict_GET_SIZE({v.c})"}.get(v.t[0])

    def index(self, o, i, inb=False, what="list index out of range"):
        """Bounds-checked, wrapped-around index as a C expression."""
        if i.t == LIT and i.lit >= 0:
            c = f"{i.lit}LL"
            if inb:
                return c
        elif inb and CHECK and i.c in self.checks:
            self.e(f"if((u64){i.c}>=(u64){self.len_c(o)}) __builtin_trap();")
            return i.c
        else:
            v = self.coerce(i, I64)
            if inb:
                return v.c
            c, n = self.tmp(I64), self.len_c(o)
            self.e(f"{c}={v.c}; if(UNLIKELY((u64){c}>=(u64){n})){{ {c}+={n};")       # negative index, or out of range
            self.raise_(f"(u64){c}>=(u64){n}", f'PyErr_SetString(PyExc_IndexError,"{what}")')
            self.e("}")
            return c
        if not inb:
            self.raise_(f"(u64){c}>=(u64){self.len_c(o)}", f'PyErr_SetString(PyExc_IndexError,"{what}")')
        return c

    # ---- methods of compiled classes
    def method(self, cls, name):
        """(kind, JitFunc) of a compiled method: m, s(tatic) or c(lass); (None, None) if it is anything else."""
        for b in cls.__mro__:
            if name in b.__dict__:
                v = b.__dict__[name]
                kind = "m"
                if isinstance(v, (staticmethod, classmethod)):
                    kind, v = "s" if isinstance(v, staticmethod) else "c", v.__func__
                return (kind, v) if type(v) is _rt.JitFunc and v in self.u.byjf else (None, None)
        return None, None

    def class_call(self, cls, name, args, kw):
        """C.name(...), or None if that is not a direct call."""
        kind, jf = self.method(cls, name)
        if kind is None or self.u.byjf[jf].bad:
            return None
        info = self.u.byjf[jf]
        if kind == "c":
            return self.direct(info, [V(self.k(cls), ("cls", cls))] + self.args_for(info, args, 1), kw)
        return self.direct(info, self.args_for(info, args), kw)

    def super_call(self, f, args, kw):
        sup, owner = f.value, self.info.owner
        cls = owner if not sup.args else self.g.get(getattr(sup.args[0], "id", None))
        if owner is None or not is_struct(cls) or not issubclass(owner, cls):
            raise Unsupported("super() outside a compiled method")
        base = cls.__mro__[1]
        kind, jf = self.method(base, f.attr)
        me = self.x(ast.Name(all_args(self.info.node)[0].arg, ast.Load()))
        if kind == "m":
            info = self.u.byjf[jf]
            if not info.bad:
                return self.direct(info, [me] + self.args_for(info, args, 1), kw)
        elif f.attr == "__init__" and base is object and not args and not kw:
            return V("Py_None", NONE)
        fn = getattr(base, f.attr, None)
        if fn is None or kind in ("s", "c"):
            raise Unsupported(f"super().{f.attr}")
        return self.vcall(V(self.k(fn), OBJ), [me, *args], kw)

    def operator(self, o, name, vals):
        """Call a special method that is compiled; None if the operation has to go through Python."""
        roots = [o.t[1]] if o.t[0] == "struct" else o.t[1:] if o.t[0] == "uni" else ()
        for c in roots:
            kind, jf = self.method(c, name)
            if kind != "m":
                return None
            info = self.u.byjf[jf]
            if info.bad or any(isinstance(n, ast.Name) and n.id == "NotImplemented" for n in ast.walk(info.node)):
                return None
        return self.dispatch(o, name, list(vals), {}) if roots else None

    def class_const(self, cls, name):
        """A number or string in a class body that no code in the module ever assigns."""
        if name not in self.u.stored_attrs() and not any(name in s.__dict__ for s in below(cls)):
            for b in cls.__mro__:
                if name in b.__dict__:
                    v = b.__dict__[name]
                    self.u.py.class_consts.add(name)
                    return self.x_Constant(ast.Constant(v)) if type(v) in (int, float, bool, str) else None
        return None

    def getitem(self, o, i, inb=False):
        o = self.un(o)
        k = o.t[0]
        if k == "vt" and i.t == LIT and -len(o.t) < i.lit < len(o.t) - 1:
            x = self.item(o, i.lit % (len(o.t) - 1))
            return self.new(x.t, x.c)
        r = self.operator(o, "__getitem__", [i])
        if r is not None:
            return r
        if k in ("nlist", "list", "tuple", "str", "bytes") and i.t in INTS:
            if k == "nlist":
                c = self.index(o, i, inb)
                el = f"(({ELEM_C[o.t[1]]}*){self.sh(o)[1]})[{c}]"
                if o.t[1] == "O":
                    r = self.coerce(self.new(OBJ, f"Py_NewRef({el})"), norm(o.t[2]))
                    if r.tmp and safe_free(r.t):
                        self.safe.add(r.tmp)
                    return r
                return self.new(o.t[2], el) if NATIVE_INT else self.coerce(self.new(o.t[2], el), norm(o.t[2]))
            if k == "list":
                c = self.index(o, i, inb)
                return self.elem(f"((PyObject**){self.sh(o)[1]})[{c}]", o.t[1])
            if k == "tuple" and i.t == LIT and -len(o.t) < i.lit < len(o.t) - 1:
                j = i.lit % (len(o.t) - 1)
                return self.elem(f"PyTuple_GET_ITEM({o.c},{j})", o.t[1 + j])
            if k == "str":
                c = self.index(o, i, inb, "string index out of range")
                r = self.chk(OBJ, f"PyUnicode_FromOrdinal(PyUnicode_READ_CHAR({o.c},{c}))")
                return V(r.c, STR, r.tmp)
            if k == "bytes":
                c = self.index(o, i, inb, "index out of range")
                return self.coerce(V(f"((i64)((unsigned char*){self.sh(o)[1]})[{c}])", I64), norm(I64 if self.nat else INT))
        if k == "vtup" and i.t in (I64, LIT, BOOL) and norm(o.t[1]) in (I64, F64, BOOL) and (i.t != LIT or abs(i.lit) < 2**31):
            t, c = norm(o.t[1]), self.coerce(i, I64).c
            r, j = self.tmp(t), self.tmp(I64)
            slow = {I64: "unbox_i64", F64: "unbox_f64", BOOL: "unbox_bool"}[t]
            self.e(f"{j}={c}; if(LIKELY(PyTuple_CheckExact({o.c}))){{ if({j}<0) {j}+=PyTuple_GET_SIZE({o.c}); if(UNLIKELY((u64){j}>=(u64)PyTuple_GET_SIZE({o.c}))){{ PyErr_SetString(PyExc_IndexError,\"tuple index out of range\"); goto {self.err}; }}"
                   f" {r}={slow}(PyTuple_GET_ITEM({o.c},{j})); }} else {{ PyObject*x=o_getitem_i({o.c},{c}); if(!x) goto {self.err}; {r}={slow}(x); Py_DECREF(x); }}")
            self.fail(f"{r}&2" if t == BOOL else f"{r}=={ERRV[t]}&&PyErr_Occurred()")
            return V(r, t)
        if k == "ndict":
            e = self.nd_find(o, i)
            self.raise_(f"!{e}", f"{{ PyObject*kk={self.box_c(i)}; if(kk){{ PyErr_SetObject(PyExc_KeyError,kk); Py_DECREF(kk);}} }}")
            return self.from_cell(f"{e}->v", o.t[2], o.t[4])
        if i.t in (I64, INT, LIT) and LEVEL >= 3 and not (i.t == LIT and not -2**63 <= i.lit < 2**63):
            if i.t == INT:
                b = self.box(o)
                ib = self.tmp(OBJ)
                r = self.tmp(OBJ)
                self.e(f"if(LIKELY(!T_ISPTR({i.c}))) {r}=o_getitem_i({b.c},{i.c}>>1); else {r}=PyObject_GetItem({b.c},T_PTR({i.c}));")
                self.fail(f"!{r}")
                v = V(r, OBJ, r)
            else:
                v = self.chk(OBJ, f"o_getitem_i({self.box(o).c},{self.coerce(i, I64).c})")
        elif k == "dict":
            b = self.box(i)
            r = self.tmp(OBJ)
            self.e(f"{r}=Py_XNewRef(PyDict_GetItemWithError({o.c},{b.c}));")
            self.e(f"if(UNLIKELY(!{r})){{ if(!PyErr_Occurred()) PyErr_SetObject(PyExc_KeyError,{b.c}); goto {self.err}; }}")
            v = V(r, OBJ, r)
        else:
            v = self.chk(OBJ, f"o_getitem({self.box(o).c},{self.box(i).c})")
        if k == "dict":
            return self.coerce(v, norm(o.t[2] or OBJ))
        if k == "vtup" and i.t in INTS:
            return self.coerce(v, norm(o.t[1]))
        return v

    def box_c(self, v):
        if v.t == LIT:
            return f"Py_NewRef({self.k(v.lit)})"
        if v.t == NONE:
            return "Py_None"
        if isref(v.t):
            return f"Py_NewRef({v.c})"
        return f"{ {I64: 'box_i64', U64: 'box_u64', F64: 'box_f64', INT: 'box_tint', BOOL: 'box_bool'}[v.t]}({v.c})"

    def elem(self, c, t):
        """Load a guarded element from object storage."""
        t = norm(t or OBJ)
        if t == F64:
            return self.unbox_f(c)
        if t == I64:
            return self.chk(I64, f"unbox_i64({c})")
        if t == INT:
            return self.chk(INT, f"tint_obj({c})")
        return self.coerce(self.new(OBJ, f"Py_NewRef({c})"), t)

    def setitem(self, o, i, v, inb=False):
        o = self.un(o)
        k = o.t[0]
        if self.operator(o, "__setitem__", [i, v]) is not None:
            return
        if k == "nlist" and i.t in INTS:
            dt, t = o.t[1], norm(o.t[2])
            self.widen_check(o, v)
            v = self.coerce(v, t if NATIVE_INT else o.t[2] if dt != "O" else t)
            if dt in "wB":
                ct = ELEM_C[dt]
                self.raise_(f"({v.c})!=(i64)({ct})({v.c})", 'ovf_i64("value")') if MODE != "wrap" else None
            c = self.index(o, i, inb, "list assignment index out of range")
            el = f"(({ELEM_C[dt]}*){self.sh(o)[1]})[{c}]"
            if dt == "O":
                x, after = self.own(self.box(v))
                self.e(f"{{ PyObject*old={el}; {el}={x}; {after} Py_DECREF(old); }}")
            else:
                self.e(f"{el}={v.c};")
            return
        if k == "list" and i.t in INTS:
            t = norm(o.t[1] or OBJ)
            b = self.box(self.coerce(v, t) if v.t != NONE else v)
            c = self.index(o, i, what="list assignment index out of range")
            x, after = self.own(b)
            el = f"((PyObject**){self.sh(o)[1]})[{c}]"
            self.e(f"{{ PyObject*old={el}; {el}={x}; {after} Py_DECREF(old); }}")
            return
        if k == "ndict":
            _, kt, vt, K, VV = o.t
            v = self.coerce(v, norm(VV))
            ky = self.nd_key(o, i)
            e = self.nd_find(o, ky, ky)
            h = f"{e}_h"
            d = f"(NDict*){o.c}"
            if vt == "O":
                v = self.box(v)
            self.e(f"if(!{e}){{ {e}=nd_insert(RT,{d},{h}); if(!{e}){{ PyErr_NoMemory(); goto {self.err}; }} {e}->k.{CELL_F[kt]}={'Py_NewRef(' + ky.c + ')' if kt == 'O' else ky.c}; {e}->v.u=0; }}")
            if vt == "O":
                self.e(f"Py_XSETREF({e}->v.o,Py_NewRef({v.c}));")
            else:
                self.e(f"{e}->v.{CELL_F[vt]}={v.c};")
            return
        if k == "dict":
            self.fail(f"PyDict_SetItem({o.c},{self.box(i).c},{self.box(v).c})<0")
            return
        b = self.box(v)
        if i.t in (I64, LIT) and LEVEL >= 3 and not (i.t == LIT and not -2**63 <= i.lit < 2**63):
            self.fail(f"o_setitem_i({self.box(o).c},{self.coerce(i, I64).c},{b.c})<0")
        elif i.t == INT:
            self.fail(f"(T_ISPTR({i.c})?PyObject_SetItem({self.box(o).c},T_PTR({i.c}),{b.c}):o_setitem_i({self.box(o).c},{i.c}>>1,{b.c}))<0")
        else:
            self.fail(f"o_setitem({self.box(o).c},{self.box(i).c},{b.c})<0")

    def nd_key(self, d, k):
        kt, K = d.t[1], norm(d.t[3])
        k = self.coerce(k, K)
        return self.box(k) if kt == "O" else k

    def nd_find(self, d, k, ready=None):
        kt = d.t[1]
        k = ready or self.nd_key(d, k)
        n = f"e{self.nt}"
        self.nt += 1
        self.decls.append(f"NEnt*{n}=NULL; u64 {n}_h=0;")
        if kt == "O" and norm(d.t[3]) == STR:
            self.e(f"{{ int er=0; {n}=nd_find_s(RT,(NDict*){d.c},{k.c},&{n}_h,&er); if(UNLIKELY(er)) goto {self.err}; }}/*S*/")
        elif kt == "O":
            self.e(f"{{ int er; {n}=RT->ndict_find_obj((NDict*){d.c},{k.c},&{n}_h,&er); if(UNLIKELY(er)) goto {self.err}; }}")
        else:
            self.e(f"{n}_h=hash_i64({k.c}); {n}=nd_find_i((NDict*){d.c},{k.c},{n}_h);")
        return n

    # ---- displays
    def native_display(self, n, t):
        """Build a list/dict display directly in native storage of type t; None if n is something else."""
        call = n.func.id if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("list", "dict", "sorted") \
            and n.func.id not in self.locals and n.func.id not in self.g and not n.keywords else None
        if t[0] == "nlist":
            if isinstance(n, (ast.List, ast.ListComp)):
                return self.new_container(t, [n])
            if call == "list":
                return self.new_container(t, n.args)
            if call == "sorted" and len(n.args) == 1:
                r = self.new_container(t, n.args)
                self.sort(r)
                return r
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mult):
                for a, b in ((n.left, n.right), (n.right, n.left)):
                    if is_display(a):
                        l = self.x(a, t)
                        k = self.coerce(self.x(b), I64)
                        r = self.chk(OBJ, f"PySequence_Repeat({l.c},{k.c})")
                        return V(r.c, t, r.tmp)
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and (is_display(n.left) or is_display(n.right)):
                a, b = self.coerce(self.x(n.left, t), t), self.coerce(self.x(n.right, t), t)
                r = self.chk(OBJ, f"PySequence_Concat({a.c},{b.c})")
                return V(r.c, t, r.tmp)
            return None
        if t[0] == "list":
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mult):
                for a, b in ((n.left, n.right), (n.right, n.left)):
                    if is_display(a):
                        l = self.x(a, t)
                        r = self.chk(OBJ, f"PySequence_Repeat({l.c},{self.coerce(self.x(b), I64).c})")
                        return V(r.c, t, r.tmp)
            return None
        if t[0] == "dict":
            x = norm(t[2]) if len(t) > 2 and t[2] else OBJ
            if x[0] not in ("nlist", "ndict") or not isinstance(n, (ast.Dict, ast.DictComp)) or isinstance(n, ast.Dict) and None in n.keys:
                return None
            value = lambda v: self.box(self.native_display(v, x) or self.coerce(self.x(v, x), x))         # the values have to be native as well: {"a": [1]}
            r = self.perm(OBJ)
            self.e(f"Py_XSETREF({r},PyDict_New());")
            self.fail(f"!{r}")

            def put(k, v):
                a, b = self.box(self.x(k)), value(v)
                self.fail(f"PyDict_SetItem({r},{a.c},{b.c})<0")
            if isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    put(k, v)
            else:
                self.comp(n.generators, lambda: put(n.key, n.value))
            x = self.tmp(OBJ)
            self.e(f"{x}={r}; {r}=NULL;")
            return V(x, t, x)
        if isinstance(n, ast.Dict) and None not in n.keys:
            d = self.new_container(t, [])
            for k, v in zip(n.keys, n.values):
                self.setitem(d, self.x(k), self.x(v, t[4]))
            return d
        if call == "dict":
            return self.new_container(t, n.args)
        if isinstance(n, ast.DictComp):
            r = self.perm(OBJ)
            self.e(f"Py_XSETREF({r},PyObject_CallNoArgs({self.k(_rt.ndict_types[t[1] + t[2]])}));")
            self.fail(f"!{r}")
            self.comp(n.generators, lambda: self.setitem(V(r, t), self.x(n.key), self.x(n.value, t[4])))
            x = self.tmp(OBJ)
            self.e(f"{x}={r}; {r}=NULL;")
            return V(x, t, x)
        return None

    def sort(self, l):
        r = self.chk(OBJ, f"PyObject_CallMethodNoArgs({l.c},{self.k('sort')})")

    def x_List(self, n, want=None):
        if any(isinstance(e, ast.Starred) for e in n.elts):
            t = want[1] or OBJ if want and want[0] == "list" else OBJ
            l = self.list_of([(isinstance(e, ast.Starred), self.x(e.value if isinstance(e, ast.Starred) else e)) for e in n.elts])
            return V(l.c, ("list", t), l.tmp)
        # a list is mutable from anywhere: element types are only expectations, checked at every load
        t = want[1] or OBJ if want and want[0] == "list" else OBJ
        vs = [self.x(e, t) for e in n.elts]
        r = self.chk(OBJ, f"PyList_New({len(vs)})")
        for i, v in enumerate(vs):
            x, after = self.own(self.box(self.coerce(v, norm(t)) if t != OBJ and v.t != NONE else v))
            self.e(f"PyList_SET_ITEM({r.c},{i},{x}); {after}")
        return V(r.c, ("list", t), r.tmp)

    def x_Tuple(self, n):
        if any(isinstance(e, ast.Starred) for e in n.elts):
            return self.chk(OBJ, f"PyList_AsTuple({self.list_of([(isinstance(e, ast.Starred), self.x(e.value if isinstance(e, ast.Starred) else e)) for e in n.elts]).c})")
        vs = [self.x(e) for e in n.elts]
        t = norm(("tuple", *(self.rt_(v.t) for v in vs)))
        if t[0] == "vt" and all(v.t != LIT or -2**63 <= v.lit < 2**63 for v in vs):
            xs = [self.coerce(v, x).c for v, x in zip(vs, t[1:])]
            return self.new(t, f"({cty(t)}){{{','.join(xs)}}}")
        r = self.chk(OBJ, f"PyTuple_New({len(vs)})")
        for i, v in enumerate(vs):
            x, after = self.own(self.box(v))
            self.e(f"PyTuple_SET_ITEM({r.c},{i},{x}); {after}")
        return V(r.c, ("tuple", *(OBJ if v.t == NONE else self.rt_(v.t) for v in vs)), r.tmp)

    def x_Dict(self, n):
        r = self.chk(OBJ, "PyDict_New()")
        for k, v in zip(n.keys, n.values):
            if k is None:
                self.fail(f"RT->dict_update({r.c},{self.box(self.x(v)).c})<0")
                continue
            a, b = self.box(self.x(k)), self.box(self.x(v))
            self.fail(f"PyDict_SetItem({r.c},{a.c},{b.c})<0")
        return V(r.c, ("dict", OBJ, OBJ), r.tmp)

    def x_Set(self, n):
        r = self.chk(OBJ, "PySet_New(NULL)")
        for e in n.elts:
            if isinstance(e, ast.Starred):
                self.fail(f"RT->set_update({r.c},{self.box(self.x(e.value)).c})<0")
                continue
            self.fail(f"PySet_Add({r.c},{self.box(self.x(e)).c})<0")
        return r

    def percent(self, f, args):
        """"text %d %s" % (...) with machine ints and strings; None if anything else is involved."""
        ps = re.split(r"%(.)", f, flags=re.S)
        if any(k not in "dis%" for k in ps[1::2]) or f.endswith("%") and len(ps) % 2 == 0 or "%" in "".join(ps[::2]) or sum(k != "%" for k in ps[1::2]) != len(args) or any(isinstance(a, ast.Starred) for a in args):
            return None
        it = iter(args)
        spec = [ps[0]]
        for k, lit in zip(ps[1::2], ps[2::2]):
            spec += ["%" if k == "%" else (next(it), k), lit]
        return self.format_parts(spec)

    def format_parts(self, spec):
        """Join constant strings and (node, conversion) items."""
        if not NATIVE_INT:
            return None
        mark, live = len(self.out), len(self.live)
        parts, text = [], ""
        for p in spec:
            if isinstance(p, str):
                text += p
                continue
            v = self.x(p[0])
            if not (v.t in (I64, LIT) or v.t == STR and p[1] == "s") or v.t == LIT and not -2**63 <= v.lit < 2**63:
                del self.out[mark:]
                for n, c, _ in self.live[live:]:
                    self.free.setdefault(c, []).append(n)
                del self.live[live:]
                return None
            if v.t == LIT:
                text += str(v.lit)
                continue
            if text:
                parts.append(f"{{{self.k(text)},0}}")
                text = ""
            parts.append(f"{{{v.c},0}}" if v.t == STR else f"{{NULL,{v.c}}}")
        if text or not parts:
            parts.append(f"{{{self.k(text)},0}}")
        r = self.chk(OBJ, f"fp_format({len(parts)},(FmtPart[]){{{','.join(parts)}}})")
        return V(r.c, STR, r.tmp)

    def x_JoinedStr(self, n):
        if LEVEL >= 5 and all(isinstance(p, ast.Constant) or p.conversion in (-1, 115) and p.format_spec is None for p in n.values):
            r = self.format_parts([p.value if isinstance(p, ast.Constant) else (p.value, "s") for p in n.values])
            if r is not None:
                return r
        parts = []
        for p in n.values:
            if isinstance(p, ast.Constant):
                parts.append(self.k(p.value))
                continue
            v = self.box(self.x(p.value))
            if p.conversion == 114:
                v = self.chk(OBJ, f"PyObject_Repr({v.c})")
            elif p.conversion == 115:
                v = self.chk(OBJ, f"PyObject_Str({v.c})")
            spec = self.x(p.format_spec).c if p.format_spec else "NULL"
            parts.append(self.chk(OBJ, f"PyObject_Format({v.c},{spec})").c)
        r = self.chk(OBJ, f"PyTuple_Pack({len(parts)}{''.join(',' + p for p in parts)})")
        s = self.chk(OBJ, f"PyUnicode_Join({self.k('')},{r.c})")
        return V(s.c, STR, s.tmp)

    # ---- comprehensions are inlined loops writing to a slot
    def comp(self, gens, emit):
        """Run nested generators, renaming their targets; emit() evaluates the element."""
        ren = {}
        self.ncomp = getattr(self, "ncomp", 0)
        for g in gens:
            if g.is_async:
                raise Unsupported("async comprehension")
        saved_live, self.live = self.live, []

        def go(i):
            if i == len(gens):
                emit()
                self.release()
                return
            g = gens[i]

            def run(open_):
                n = self.nt
                self.nt += 1
                open_()
                for c in g.ifs:
                    self.e(f"if(!{self.cond(c)}) goto cont{n};")
                go(i + 1)
                self.e(f"cont{n}: __attribute__((unused)); }}")

            def bind(v):
                self.assign(g.target, v)
                self.release()
            self.iterate(g.iter, bind, run)
        go(0)
        self.live = saved_live + self.live

    def x_ListComp(self, n, want=None):
        r = self.perm(OBJ)
        self.e(f"Py_XSETREF({r},PyList_New(0));")
        self.fail(f"!{r}")
        box = {}

        def emit():
            box["t"] = want[1] or OBJ if want and want[0] == "list" else OBJ
            v = self.x(n.elt, box["t"])
            b = self.box(self.coerce(v, norm(box["t"])) if v.t != NONE else v)
            self.fail(f"PyList_Append({r},{b.c})<0")
        self.comp(n.generators, emit)
        if "t" not in box:
            raise Bottom
        t = self.tmp(OBJ)
        self.e(f"{t}={r}; {r}=NULL;")
        return V(t, ("list", box["t"]), t)

    def collect(self, n, new, add, t):
        r = self.perm(OBJ)
        self.e(f"Py_XSETREF({r},{new});")
        self.fail(f"!{r}")
        self.comp(n.generators, lambda: add(r))
        x = self.tmp(OBJ)
        self.e(f"{x}={r}; {r}=NULL;")
        return V(x, t, x)

    def x_SetComp(self, n):
        return self.collect(n, "PySet_New(NULL)", lambda r: self.fail(f"PySet_Add({r},{self.box(self.x(n.elt)).c})<0"), OBJ)

    def x_DictComp(self, n):
        def add(r):
            k = self.box(self.x(n.key))
            self.fail(f"PyDict_SetItem({r},{k.c},{self.box(self.x(n.value)).c})<0")
        return self.collect(n, "PyDict_New()", add, ("dict", OBJ, OBJ))

    def x_GeneratorExp(self, n):
        raise Unsupported("generator expression")

    # ================================================================ calls
    def x_Call(self, n):
        if any(isinstance(a, ast.Starred) for a in n.args) or any(k.arg is None for k in n.keywords):
            return self.star_call(n)
        f = n.func
        if isinstance(f, ast.Constant) and f.value in (_match.is_sequence, _match.is_mapping):
            v = self.x(n.args[0])
            seq = f.value is _match.is_sequence
            if v.t in NATIVE or v.t in (LIT, NONE, STR, BYTES) or v.t[0] in ("struct", "vt", "tuple", "vtup", "list", "nlist", "dict", "ndict"):
                return V(str(int(v.t[0] in (("vt", "tuple", "vtup", "list", "nlist") if seq else ("dict", "ndict")))), BOOL)
            return self.new(BOOL, f"(Py_TYPE({v.c})->tp_flags&Py_TPFLAGS_{'SEQUENCE' if seq else 'MAPPING'})!=0")
        if len(n.args) == 1 and isinstance(n.args[0], ast.GeneratorExp) and not n.keywords and (
                self.is_builtin(f, "tuple", "set", "frozenset", "sorted", "dict", "min", "max") or isinstance(f, ast.Attribute) and f.attr in ("join", "extend", "update")):
            g = n.args[0]                                # consumed completely at once, so a list does as well
            n = ast.copy_location(ast.Call(f, [ast.copy_location(ast.ListComp(g.elt, g.generators), g)], []), n)
        kw = {k.arg: k.value for k in n.keywords}
        if isinstance(f, ast.Name) and f.id not in self.locals:
            target = self.g.get(f.id, getattr(builtins, f.id, None))
            r = self.special(target, f.id, n.args, kw)
            if r is not None:
                return r
            info = self.u.byjf.get(target) if type(target) is _rt.JitFunc else None
            if info and not info.bad:
                return self.direct(info, self.args_for(info, n.args), kw)
            if info and info.node is not None and info.node.returns is not None and self.returns_native(info):
                raise Unsupported(f"{info.name} is interpreted ({info.bad}) and returns ordinary lists or dicts")
            if is_struct(target):
                return self.construct(target, n.args, kw)
        elif isinstance(f, ast.Attribute):
            if isinstance(f.value, ast.Call) and self.is_builtin(f.value.func, "super"):
                return self.super_call(f, n.args, kw)
            if isinstance(f.value, ast.Name) and f.value.id not in self.locals:
                base = self.g.get(f.value.id)
                if base is math and not kw:
                    r = self.mathcall(f.attr, n.args)
                    if r is not None:
                        return r
                if is_struct(base):                      # Base.method(self, ...)
                    r = self.class_call(base, f.attr, n.args, kw)
                    if r is not None:
                        return r
            if f.attr == "append" and isinstance(f.value, ast.Name) and f.value.id in self.cand and f.value.id not in self.vars and len(n.args) == 1:
                t = join(self.elts.get(f.value.id), self.rt_(self.probe(n.args[0])))
                if t != self.elts.get(f.value.id):
                    self.elts[f.value.id] = t
                    self.u.changed = True
                raise Bottom
            return self.call_method(self.x(f.value), f.attr, n.args, kw)
        elif isinstance(f, ast.Subscript) and isinstance(f.value, ast.Name) and f.value.id in ("nlist", "ndict") and f.value.id not in self.locals:
            return self.new_container(self.ann(f), n.args)
        fn = self.x(f)
        if fn.t[0] == "struct" and self.method(fn.t[1], "__call__")[0] == "m":
            return self.dispatch(fn, "__call__", n.args, kw)
        return self.vcall(self.box(fn), n.args, kw)

    def returns_native(self, info):
        """Interpreted code returns ordinary lists where compiled code would have native ones."""
        try:
            return norm(of_ann(info.node.returns, self.g, info.nat))[0] in ("nlist", "ndict")
        except Exception:
            return False

    def args_array(self, args, kw):
        vs = [self.box(self.x(a)) for a in args] + [self.box(self.x(v)) for v in kw.values()]
        return [v.c for v in vs], (self.k(tuple(kw)) if kw else "NULL")

    def vcall(self, fn, args, kw):
        a, k = self.args_array(args, kw)
        r = self.tmp(OBJ)
        self.e(f"{{ PyObject*av[]={{NULL{''.join(',' + x for x in a)}}}; {r}=PyObject_Vectorcall({fn.c},av+1,{len(args)}|PY_VECTORCALL_ARGUMENTS_OFFSET,{k}); }}")
        self.fail(f"!{r}")
        return V(r, OBJ, r)

    def bind_args(self, info, vals, kw):
        """Match call arguments to parameters; returns the value of every parameter in order."""
        a = info.node.args
        pos = a.posonlyargs + a.args
        names = [getattr(p, "fp_name", p.arg) for p in pos]
        if len(vals) > len(names) and not a.vararg:
            raise Unsupported(f"too many arguments for {info.name}")
        d, kd = info.fn.__defaults__ or (), info.fn.__kwdefaults__ or {}
        out, rest = list(vals[:len(names)]), vals[len(names):]
        want = {k: t for k, t in info.params if k in info.declared_params}
        ev = {k: self.x(v, want.get(k)) for k, v in kw.items()}
        value = lambda dv: self.x_Constant(ast.Constant(dv)) if type(dv) in (int, float, bool, str, type(None)) else V(self.k(dv), OBJ)
        for i, nm in enumerate(names[len(vals):], len(vals)):
            if nm in ev and i >= len(a.posonlyargs):
                out.append(ev.pop(nm))
            elif i >= len(names) - len(d):
                out.append(value(d[i - (len(names) - len(d))]))
            else:
                raise Unsupported(f"missing argument for {info.name}")
        for p in a.kwonlyargs:
            nm = getattr(p, "fp_name", p.arg)
            if nm in ev:
                out.append(ev.pop(nm))
            elif p.arg in kd:
                out.append(value(kd[p.arg]))
            else:
                raise Unsupported(f"missing argument for {info.name}")
        if ev and (not a.kwarg or any(k in names[len(a.posonlyargs):] for k in ev)):
            raise Unsupported("unexpected keyword")
        if a.vararg:
            out.append(self.tuple_of(rest))
        if a.kwarg:
            r = self.chk(OBJ, "PyDict_New()")
            for k, v in ev.items():
                self.fail(f"PyDict_SetItem({r.c},{self.k(k)},{self.box(v).c})<0")
            out.append(V(r.c, OBJ, r.tmp))
        return out

    def tuple_of(self, vs):
        r = self.chk(OBJ, f"PyTuple_New({len(vs)})")
        for i, v in enumerate(vs):
            x, after = self.own(self.box(v))
            self.e(f"PyTuple_SET_ITEM({r.c},{i},{x}); {after}")
        return r

    def x_Lifted(self, n):
        info = n.info
        kw = {k.arg: k.value for k in n.keywords}
        vals = [self.x(c) for c in n.caps]
        return self.direct(info, vals + self.args_for(info, n.args, len(vals)), kw)

    def x_CellRef(self, n):
        return V(f"((PyObject*)&s_{n.id})" if self.info.cells[n.id] == "stack" else f"v_{n.id}__cell", CELL)

    def x_Closure(self, n):
        info = n.info
        cs = []
        for i, c in enumerate(n.caps):
            v = self.x(c)
            nm, t = info.params[i]
            if t != CELL:
                nt = join(t, v.t)
                if nt != t:
                    info.params[i] = (nm, nt)
                    self.u.changed = True
                v = self.coerce(v, self.rt_i(info, nt))
            cs.append(self.box(v).c if t != CELL else v.c)
        d = self.tuple_of([self.x(e) for e in n.defaults]).c if n.defaults else "NULL"
        kd = "NULL"
        if n.kwdefaults:
            kd = self.chk(OBJ, "PyDict_New()").c
            for e in n.kwdefaults:
                self.fail(f"PyDict_SetItem({kd},{self.k(e.elts[0].value)},{self.box(self.x(e.elts[1])).c})<0")
        if not hasattr(info, "sig"):
            from .engine import signature_of
            info.sig = signature_of(info.saved, info.ncaps, (info.fn.__code__, self.g, info.name))
        caps = f"(PyObject*[]){{{','.join(cs)}}}" if cs else "NULL"
        self.u.calls.setdefault(self.info, set())
        return self.chk(OBJ, f"RT->closure_new({self.k(info.sig)},w_{info.cname},{len(cs)},{caps},{d},{kd})")

    def x_Bind(self, n):
        for t, v in zip(n.targets, n.values):
            v = self.x(v)
            if getattr(n, "cls", None):                  # just tested with isinstance()
                b = self.box(v)
                v = V(b.c, ("struct", n.cls, False), b.tmp)
            self.store(t.id, v)
        self.e("/*bind*/")
        return V("1", BOOL)

    # ---- which names has a condition assigned?
    def when(self, e, val=None):
        """Names assigned by := for sure when e has been evaluated (and was true / false)."""
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return self.when(e.operand, None if val is None else not val)
        if isinstance(e, ast.BoolOp):
            if val is not None and val == isinstance(e.op, ast.And):
                return set().union(*(self.when(v, val) for v in e.values))
            return self.when(e.values[0])
        if isinstance(e, ast.IfExp):
            return self.when(e.test) | self.when(e.body) & self.when(e.orelse)
        if isinstance(e, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return self.when(e.generators[0].iter)
        out = set()
        if isinstance(e, ast.NamedExpr):
            out.add(e.target.id)
        elif isinstance(e, Bind):
            out |= {t.id for t in e.targets}
        for i, c in enumerate(ast.iter_child_nodes(e)):
            if not isinstance(e, ast.Compare) or i < 3:
                out |= self.when(c)
        return out

    def settle(self, before, e, val=None):
        """After (part of) an expression: only names that were assigned on every path count as defined."""
        if self.conditional:
            self.defined = before | self.when(e, val)

    def direct(self, info, vals, kw):
        vals = self.bind_args(info, vals, kw)
        cs = []
        ok = True
        from . import engine
        r = self.inline_call(info, vals)
        if r is not None:
            return r
        self.was_inlined = False
        for i, v in enumerate(vals):
            n, t = info.params[i]
            if n not in info.declared_params:
                nt = join(t, v.t)
                if nt != t:
                    info.params[i] = (n, nt)
                    self.u.changed = True
                t = nt
            cs.append(self.coerce(v, self.rt_i(info, t)).c)
        self.u.calls.setdefault(self.info, set()).add(info)
        if info.ret is None:
            raise Bottom
        t = self.rt_i(info, info.ret)
        if engine.NO_DIRECT and info.jf is not None and not (info.node.args.vararg or info.node.args.kwarg or info.node.args.kwonlyargs):
            bs = [self.box(v) for v in vals]
            r = self.tmp(OBJ)
            self.e(f"{{ PyObject*av[]={{NULL{''.join(',' + x.c for x in bs)}}}; {r}=PyObject_Vectorcall({self.k(info.jf)},av+1,{len(vals)}|PY_VECTORCALL_ARGUMENTS_OFFSET,NULL); }}")
            self.fail(f"!{r}")
            return self.coerce(V(r, OBJ, r), t) if t != NONE else V("Py_None", NONE)
        c = f"{info.cname}({','.join(cs)})"
        if t == NONE:
            self.fail(f"!{c}")
            return V("Py_None", NONE)
        return self.chk(t, c)

    def args_for(self, info, args, skip=0):
        ps = info.params[skip:]
        return [self.x(a, ps[i][1] if i < len(ps) and ps[i][0] in info.declared_params else None) for i, a in enumerate(args)]

    def arg_value(self, v, t, declared):
        """An argument as the expanded body sees it; a type more precise than the annotation is kept."""
        rng = self.rng(v) if v.t in INTS else None
        if declared:
            t = self.rt_(t)
            c = v.t[1] if v.t[0] == "struct" and not v.t[2] else None
            ok = [t[1]] if t[0] == "struct" else t[1:] if t[0] == "uni" else [t[1][1]] if t[0] == "opt" and t[1][0] == "struct" else ()
            if not (c and any(issubclass(c, q) for q in ok)):
                v = self.coerce(v, t)
        if v.t == LIT:
            return V(v.c, LIT, lit=v.lit)
        if (isref(v.t) or v.t == INT) and not re.fullmatch(r"\(?\w+\)?|K\[\d+\]", v.c):       # still in memory that the body may change
            return self.new(v.t, f"T_INC({v.c})" if v.t == INT else f"Py_NewRef({v.c})")
        if isref(v.t) or v.t in (INT, NONE) or re.fullmatch(r"[01]|\(\(i64\)-?\d+LL\)|\(-?0x[^()]*\)", v.c):
            return V(v.c, v.t, rng=rng)                  # borrowed: the caller's temporary keeps it alive
        r = self.new(v.t, v.c)
        r.rng = rng
        return r

    def inline_call(self, info, vals):
        """Expand a small callee in place, so that argument types, constants and index ranges flow into it. None if it is not suitable."""
        from . import engine
        self.was_inlined = False
        if not INLINE or LEVEL < 5 or engine.NO_DIRECT or info.nat != self.info.nat or info is self.info or info in self.stack or len(self.stack) >= 5 \
                or self.walrus or self.is_gen or info in getattr(self.info, "noinline", ()):
            return None
        form = inline_form(info)
        if form is None or form[3] > self.budget:
            return None
        prefix, tail, names, size = form
        self.budget -= size
        keep = {k: getattr(self, k) for k in ("locals", "cand", "global_names", "rtargets", "args", "narrow", "accu", "fresh")}
        mark, nlive, live = len(self.out), len(self.live), self.live
        try:
            args = {n: self.arg_value(v, t, n in info.declared_params) for v, (n, t) in zip(vals, info.params)}
            self.stack.append(info)
            self.args, self.locals = args, names
            self.cand, self.global_names, self.rtargets, self.narrow, self.accu = set(), set(), {}, {}, set()
            for s in prefix:
                self.inline_stmt(s)
            if tail is None:
                r = V("Py_None", NONE)
            else:
                want = info.ret if info.ret_declared else None
                r = self.x(tail, want)
                if info.ret_declared and not (r.t[0] == "struct" and not r.t[2] and info.ret[0] == "struct" and issubclass(r.t[1], info.ret[1])):
                    r = self.coerce(r, self.rt_(info.ret))
        except Unsupported:                              # some types only occur in place: call it instead
            del self.out[mark:]
            self.live = live
            for n, c, _ in self.live[nlive:]:
                self.free.setdefault(c, []).append(n)
            del self.live[nlive:]
            self.info.noinline = getattr(self.info, "noinline", set()) | {info}
            return None
        finally:
            if self.stack and self.stack[-1] is info:
                self.stack.pop()
            for k, v in keep.items():
                setattr(self, k, v)
        self.was_inlined = True
        return r

    def inline_stmt(self, s):
        t = s.targets[0] if isinstance(s, ast.Assign) else None
        if isinstance(t, (ast.Name, ast.Tuple)):         # a local that is assigned once is just a name for the value
            v = self.x(s.value)
            if isinstance(t, ast.Tuple):
                if v.t[0] != "vt" or len(v.t) != len(t.elts) + 1:
                    raise Unsupported("unpacking")
                for i, e in enumerate(t.elts):
                    self.args[e.id] = self.arg_value(self.item(v, i), None, False)
            else:
                self.args[t.id] = self.arg_value(v, None, False)
            return
        saved, self.live = self.live, []
        try:
            getattr(self, "s_" + type(s).__name__)(s)
            self.release()
        finally:
            self.live = saved

    def rt_i(self, info, t):
        if t == LIT:
            return norm(I64 if info.nat else INT)
        return norm(t)

    def construct(self, cls, args, kw):
        init = self.u.byjf.get(getattr(cls, "__init__", None)) if type(getattr(cls, "__init__", None)) is _rt.JitFunc else None
        if init is None or init.bad:
            return self.coerce(self.vcall(V(self.k(cls), OBJ), args, kw), ("struct", cls, False))
        vals = self.args_for(init, args, 1)
        r = self.chk(OBJ, f"RT->struct_alloc((PyTypeObject*){self.k(cls)})")
        v = V(r.c, ("struct", cls, False), r.tmp)
        self.born[r.c] = len(self.out) - 2
        self.born_cls = {**getattr(self, "born_cls", {}), r.c: cls}
        saved, self.fresh = self.fresh, (r.c, set()) if only_fields(init) else None
        try:
            self.direct(init, [V(r.c, v.t)] + vals, kw)
        finally:
            self.fresh = saved
        return v

    def new_container(self, t, args):
        if t[0] in ("list", "dict"):                     # container ablation: same program on object storage
            if t[0] == "dict":
                if args:
                    raise Unsupported("dict(x)")
                r = self.chk(OBJ, "PyDict_New()")
                return V(r.c, t, r.tmp)
            if not args:
                r = self.chk(OBJ, "PyList_New(0)")
                return V(r.c, t, r.tmp)
            if isinstance(args[0], (ast.List, ast.ListComp)):
                return self.x(args[0], want=t)
            if isinstance(args[0], ast.GeneratorExp):
                return self.x_ListComp(ast.ListComp(args[0].elt, args[0].generators), want=t)
            r = self.chk(OBJ, f"PySequence_List({self.box(self.x(args[0])).c})")
            return V(r.c, t, r.tmp)
        ty = self.k(_rt.nlist_types[t[1]] if t[0] == "nlist" else _rt.ndict_types[t[1] + t[2]])
        if t[0] == "nlist" and args and isinstance(args[0], (ast.List, ast.ListComp, ast.GeneratorExp)):
            r = self.perm(OBJ)
            self.e(f"Py_XSETREF({r},PyObject_CallNoArgs({ty}));")
            self.fail(f"!{r}")
            lst = V(r, t)
            if isinstance(args[0], ast.List):
                for e in args[0].elts:
                    if isinstance(e, ast.Starred):
                        i = self.chk(OBJ, f"PySequence_InPlaceConcat({r},{self.box(self.x(e.value, t)).c})")
                        self.e(f"Py_CLEAR({i.c});")
                    else:
                        self.append(lst, self.x(e, t[2]))
            else:
                done = [False]

                def emit():
                    self.append(lst, self.x(args[0].elt, t[2]))
                self.comp(args[0].generators, emit)
            x = self.tmp(OBJ)
            self.e(f"{x}={r}; {r}=NULL;")
            return V(x, t, x)
        if args:
            r = self.chk(OBJ, f"PyObject_CallOneArg({ty},{self.box(self.x(args[0])).c})")
        else:
            r = self.chk(OBJ, f"PyObject_CallNoArgs({ty})")
        return V(r.c, t, r.tmp)

    def append(self, l, v):
        if l.t[0] == "nlist":
            self.widen_check(l, v)
            dt = l.t[1]
            v = self.coerce(v, norm(l.t[2]) if NATIVE_INT or dt == "O" else l.t[2])
            if dt in "wB":
                self.raise_(f"({v.c})!=(i64)({ELEM_C[dt]})({v.c})", 'ovf_i64("value")')
            if dt == "O":
                v = self.box(v)
            L = f"((NList*){l.c})"
            self.fail(f"{L}->n=={L}->cap&&RT->nlist_grow({L})")
            self.e(f"(({ELEM_C[dt]}*){L}->data)[{L}->n++]={'Py_NewRef(' + v.c + ')' if dt == 'O' else v.c};/*S*/")
        else:
            self.fail(f"PyList_Append({l.c},{self.box(self.coerce(v, norm(l.t[1] or OBJ)) if v.t != NONE else v).c})<0")

    def nl_method(self, o, name, args):
        """insert, pop(i), remove and index on scalar storage."""
        dt, l = o.t[1], f"((NList*){o.c})"
        if name == "insert" and len(args) == 2:
            i, v = self.coerce(self.x(args[0]), I64), self.x(args[1])
            self.widen_check(o, v)
            v = self.coerce(v, norm(o.t[2]))
            if dt in "wB":
                return None
            j = self.new(I64, f"RT->nl_gap({l},{i.c})")
            self.fail(f"{j.c}<0")
            self.e(f"(({ELEM_C[dt]}*){l}->data)[{j.c}]={v.c};")
            return V("Py_None", NONE)
        if name == "pop" and len(args) == 1:
            i = self.coerce(self.x(args[0]), I64)
            self.raise_(f"!{l}->n", 'PyErr_SetString(PyExc_IndexError,"pop from empty list")')
            j = self.index(o, V(i.c, I64), what="pop index out of range")
            r = self.new(o.t[2], f"(({ELEM_C[dt]}*){l}->data)[{j}]")
            self.e(f"RT->nl_close({l},{j});")
            return r
        if name in ("remove", "index") and dt == "i" and len(args) == 1:
            v = self.x(args[0])
            if v.t not in (I64, BOOL, LIT) or v.t == LIT and not -2**63 <= v.lit < 2**63:
                return None
            j = self.new(I64, f"nl_index_i({l},{self.coerce(v, I64).c})")
            self.raise_(f"{j.c}<0", 'PyErr_SetString(PyExc_ValueError,"%s")' % ("list.remove(x): x not in list" if name == "remove" else "list.index(x): x not in list"))
            if name == "index":
                return j
            self.e(f"RT->nl_close({l},{j.c});")
            return V("Py_None", NONE)
        return None

    def bounds(self, s):
        """Slice bounds as native ints: (lo, hi, step, mask of those present), or None."""
        out, mask = [], 0
        for i, e in enumerate((s.lower, s.upper, s.step)):
            if e is None or isinstance(e, ast.Constant) and e.value is None:
                out.append("0")
                continue
            v = self.x(e)
            if v.t not in (I64, LIT, BOOL) or v.t == LIT and not -2**62 < v.lit < 2**62:
                return None
            out.append(self.coerce(v, I64).c)
            mask |= 1 << i
        return (*out, mask)

    def slice_of(self, o, s):
        """o[a:b:c] on a list without building a slice object; None if not applicable."""
        if o.t[0] == "nlist" and o.t[1] != "O" or o.t[0] == "list" and s.step is None:
            mark = len(self.out)
            b = self.bounds(s)
            if b is None or not NATIVE_INT:
                del self.out[mark:]
                return None
            r = self.chk(OBJ, f"RT->nl_slice((NList*){o.c},{b[0]},{b[1]},{b[2]},{b[3]})" if o.t[0] == "nlist" else f"o_list_slice({o.c},{b[0]},{b[1]},{b[3]})")
            return V(r.c, o.t, r.tmp)
        return None

    def star_call(self, n):
        """f(a, *b): unpack tuples of known length, else build the argument tuple at run time."""
        mapping = any(k.arg is None for k in n.keywords)
        parts, known = [], not mapping
        for a in n.args:
            if not isinstance(a, ast.Starred):
                parts.append((False, self.x(a)))
                continue
            v = self.un(self.x(a.value))
            if v.t[0] in ("vt", "tuple"):
                parts += [(False, self.getitem(v, self.lit(i))) for i in range(len(v.t) - 1)]
            else:
                parts.append((True, v))
                known = False
        if known:
            return self.x_Call(ast.copy_location(ast.Call(n.func, [v for _, v in parts], n.keywords), n))
        fn = self.box(self.x(n.func))
        t = self.box(parts[0][1]) if len(parts) == 1 and parts[0][1].t[0] == "vtup" else self.chk(OBJ, f"PyList_AsTuple({self.list_of(parts, 1).c})")
        self.raise_(f"!PyTuple_CheckExact({t.c})", f'raise_type("tuple",{t.c})') if len(parts) == 1 and parts[0][1].t[0] == "vtup" else None
        d = "NULL"
        if n.keywords:
            d = self.chk(OBJ, "PyDict_New()").c
            for k in n.keywords:
                v = self.box(self.x(k.value))
                if k.arg is None:
                    self.fail(f"RT->kw_merge({d},{v.c})<0")
                elif mapping:
                    one = self.chk(OBJ, "PyDict_New()").c
                    self.fail(f"PyDict_SetItem({one},{self.k(k.arg)},{v.c})<0||RT->kw_merge({d},{one})<0")
                else:
                    self.fail(f"PyDict_SetItem({d},{self.k(k.arg)},{v.c})<0")
        return self.chk(OBJ, f"PyObject_Call({fn.c},{t.c},{d})")

    def list_of(self, parts, call=0):
        """[a, *b, ...] from (starred?, value) pairs."""
        l = self.chk(OBJ, "PyList_New(0)")
        for star, v in parts:
            b = self.box(v)
            self.fail(f"RT->list_extend({l.c},{b.c},{call})<0" if star else f"PyList_Append({l.c},{b.c})<0")
        return l

    def call_method(self, o, name, args, kw):
        o = self.un(o)
        k = o.t[0]
        if k in ("nlist", "list") and name == "append" and len(args) == 1:
            v = self.x(args[0], o.t[2] if k == "nlist" else o.t[1])
            if k == "list" and o.t[1] is None:
                o = V(o.c, ("list", OBJ))
            self.append(o, v)
            return V("Py_None", NONE)
        if k == "nlist" and name == "pop" and not args:
            L = f"((NList*){o.c})"
            self.raise_(f"!{L}->n", 'PyErr_SetString(PyExc_IndexError,"pop from empty list")')
            el = f"(({ELEM_C[o.t[1]]}*){L}->data)[--{L}->n]"
            r = self.new(OBJ if o.t[1] == "O" else o.t[2], el)
            self.e("/*F*//*S*/")
            return self.coerce(r, norm(o.t[2])) if o.t[1] == "O" else r
        if k == "list" and name == "pop" and len(args) <= 1 and not kw:
            i = self.x(args[0]) if args else self.lit(-1)
            if i.t in (I64, LIT) and (i.t != LIT or abs(i.lit) < 2**62):
                r = self.chk(OBJ, f"o_list_pop({o.c},{self.coerce(i, I64).c})")
                return self.coerce(r, norm(o.t[1] or OBJ))
        if k == "ndict" and name == "get" and len(args) == 2:
            t = norm(o.t[4])
            key = self.x(args[0])
            df = self.coerce(self.x(args[1]), t)
            e = self.nd_find(o, key)
            r = self.tmp(t)
            self.e(f"if({e}){{")
            self.put(r, self.from_cell(f"{e}->v", o.t[2], o.t[4]), t)
            self.e("} else {")
            self.put(r, V(df.c, t), t)
            self.e("}")
            return V(r, t, r if isref(t) or t == INT else None)
        if k == "struct":
            kind, m = self.method(o.t[1], name)
            if kind == "m" or kind is None and not hasattr(o.t[1], name) and any(self.method(c, name)[0] == "m" for c in subclasses(o.t[1])):
                return self.dispatch(o, name, args, kw)
            if kind == "s" or kind == "c" and not o.t[1].__subclasses__():
                r = self.class_call(o.t[1], name, args, kw)
                if r is not None:
                    return r
        if k == "uni":
            return self.dispatch(o, name, args, kw)
        if k == "cls":
            r = self.class_call(o.t[1], name, args, kw)
            if r is not None:
                return r
        if k == "nlist" and o.t[1] != "O" and not kw and NATIVE_INT:
            r = self.nl_method(o, name, args)
            if r is not None:
                return r
        b = self.box(o)
        a, kn = self.args_array(args, kw)
        r = self.tmp(OBJ)
        self.e(f"{{ PyObject*av[]={{NULL,{b.c}{''.join(',' + x for x in a)}}}; {r}=PyObject_VectorcallMethod({self.k(name)},av+1,{len(args) + 1}|PY_VECTORCALL_ARGUMENTS_OFFSET,{kn}); }}")
        self.fail(f"!{r}")
        rt = OBJ
        if name == "copy" and k in ("list", "nlist", "dict", "ndict"):
            rt = o.t
        elif name == "pop" and k == "list":
            return self.coerce(V(r, OBJ, r), norm(o.t[1] or OBJ))
        elif name == "get" and k == "dict" and len(args) == 2 and o.t[2] not in (OBJ, None):
            return self.coerce(V(r, OBJ, r), norm(o.t[2]))
        return V(r, rt, r)

    def dispatch(self, o, name, args, kw):
        """Closed-world virtual call: a type switch over the known struct subclasses."""
        roots = [o.t[1]] if o.t[0] == "struct" else list(o.t[1:])
        if o.t[0] == "struct" and o.t[2]:
            self.raise_(f"{o.c}==Py_None", f'raise_none("{name}")')
        subs, todo = [], list(roots)
        while todo:
            c = todo.pop()
            if is_struct(c) and c not in subs:
                subs.append(c)
                todo += [s for s in c.__subclasses__() if "__fp_fields__" in s.__dict__]
        impls = {}
        for c in subs:
            kind, j = self.method(c, name)
            if kind is None and len(subs) > 1 and not hasattr(c, name):
                continue                                 # an abstract base without this method
            if kind != "m" or self.u.byjf[j].bad:
                return self.generic_method(o, name, args, kw)
            impls.setdefault(j, []).append(c)
        if not impls:
            return self.generic_method(o, name, args, kw)
        i0 = self.u.byjf[next(iter(impls))]
        from . import engine
        if len(impls) == 1 and o.t[0] == "struct" and len(next(iter(impls.values()))) == len(subs) and not engine.overridden(name):
            return self.direct(i0, [V(o.c, ("struct", roots[0], False))] + self.args_for(i0, args, 1), kw)
        vals = self.args_for(i0, args, 1)
        kw = {k: self.x(v) for k, v in kw.items()}
        t, missing = None, False
        for j in impls:                                  # propagate parameter types everywhere first
            i = self.u.byjf[j]
            mark = len(self.out)
            try:
                rt = self.direct(i, [V(o.c, ("struct", impls[j][0], False))] + vals, kw).t
                t = join(t, rt if self.was_inlined else i.ret)
            except Bottom:
                missing = True
                if i.ret is not None:
                    t = join(t, i.ret)
            del self.out[mark:]
        if missing or t is None:
            raise Bottom
        t = self.rt_(t)
        r = self.tmp(t) if t != NONE else None
        first = True
        # most common shape: concrete subclasses tested by exact type
        items = list(impls.items())
        for n, (j, cs) in enumerate(items):
            test = "||".join(f"Py_TYPE({o.c})==(PyTypeObject*){self.k(c)}" for c in cs)
            self.e(f"{'' if first else 'else '}if({test}){{")
            first = False
            v = self.direct(self.u.byjf[j], [V(o.c, ("struct", cs[0], False))] + vals, kw)
            if r:
                self.put(r, v, t)
            self.e("}")
        self.e("else {")
        a = [self.box(v).c for v in [*vals, *kw.values()]]
        x = self.tmp(OBJ)
        self.e(f"{{ PyObject*av[]={{NULL,{o.c}{''.join(',' + q for q in a)}}}; {x}=PyObject_VectorcallMethod({self.k(name)},av+1,{len(vals) + 1}|PY_VECTORCALL_ARGUMENTS_OFFSET,{self.k(tuple(kw)) if kw else 'NULL'}); }}")
        self.fail(f"!{x}")
        if r:
            self.put(r, V(x, OBJ, x), t)
        self.e("}")
        return V(r, t, r if isref(t) or t == INT else None) if r else V("Py_None", NONE)

    def generic_method(self, o, name, args, kw):
        return self.call_method(V(o.c, OBJ), name, args, kw)

    def mathcall(self, name, args):
        if not UNBOX_FLOAT:
            return None
        if name in MATH1 and len(args) == 1:
            v = self.coerce(self.x(args[0]), F64)
            if name == "fabs":
                return self.new(F64, f"fabs({v.c})")
            if name == "sqrt":
                self.raise_(f"({v.c})<0", 'PyErr_SetString(PyExc_ValueError,"math domain error")')
                return self.new(F64, f"__builtin_sqrt({v.c})")
            if name == "log":
                self.raise_(f"({v.c})<=0", 'PyErr_SetString(PyExc_ValueError,"math domain error")')
            r = self.new(F64, f"{MATH1[name]}({v.c})")
            self.raise_(f"isnan({r.c})&&!isnan({v.c})", 'PyErr_SetString(PyExc_ValueError,"math domain error")')
            self.raise_(f"isinf({r.c})&&isfinite({v.c})", 'PyErr_SetString(PyExc_OverflowError,"math range error")')
            return r
        if name == "atan2" and len(args) == 2:
            a, b = [self.coerce(self.x(x), F64) for x in args]
            return self.new(F64, f"atan2({a.c},{b.c})")
        if name in ("floor", "ceil") and len(args) == 1 and self.nat:
            return self.f2i(self.coerce(self.x(args[0]), F64), name)
        return None

    def f2i(self, v, fn):
        r = self.new(F64, f"{fn}({v.c})")
        self.raise_(f"!({r.c}>=-0x1p63&&{r.c}<0x1p63)", 'ovf_i64("float")')
        return self.new(I64, f"(i64){r.c}")

    def special(self, fn, name, args, kw):
        """Builtins and fastpy type constructors with a typed implementation."""
        if kw:
            return None
        na = len(args)
        if type(fn) is type(math.sin) and fn.__module__ == "math":
            return self.mathcall(fn.__name__, args)
        if fn is isinstance and na == 2 and isinstance(args[1], ast.Name) and args[1].id not in self.locals:
            c, v = self.g.get(args[1].id, getattr(builtins, args[1].id, None)), self.x(args[0])
            if is_struct(c):
                if v.t[0] == "struct" and not v.t[2] and issubclass(v.t[1], c):
                    return V("1", BOOL)
                if v.t[0] == "struct" and not issubclass(c, v.t[1]) and not issubclass(v.t[1], c) or not isref(v.t):
                    return V("0", BOOL)
                return self.boolv(isa(self.box(v).c, c, self.k(c)))
            known = {I64: int, INT: int, LIT: int, U64: int, BOOL: bool, F64: float, STR: str, BYTES: bytes, NONE: type(None)}.get(v.t) or {"vt": tuple, "tuple": tuple, "struct": object}.get(v.t[0])
            if c in (int, float, bool, str, bytes, tuple, list, dict, set) and known and not (v.t[0] == "struct" and v.t[2]):
                return V(str(int(issubclass(known, c))), BOOL)
            return self.vcall_v(V(self.k(isinstance), OBJ), [v, self.x(args[1])])
        if fn is len and na == 1 and self.nat and NATIVE_CONTAINERS:
            g = args[0]
            if isinstance(g, ast.Call) and self.is_builtin(g.func, "set") and len(g.args) == 1 and not g.keywords:
                g = g.args[0]
            if isinstance(g, (ast.SetComp, ast.ListComp, ast.GeneratorExp)) and g is not args[0] or isinstance(g, ast.SetComp):
                if self.probe_elt(g) == I64:             # counting distinct machine ints needs no Python set
                    d = self.perm(OBJ)
                    self.e(f"Py_XSETREF({d},PyObject_CallNoArgs({self.k(_rt.ndict_types['i?'])}));")
                    self.fail(f"!{d}")

                    def emit():
                        v = self.x(g.elt)
                        self.e(f"{{ i64 kk={v.c}; u64 hh=hash_i64(kk); NDict*dd=(NDict*){d}; if(!nd_find_i(dd,kk,hh)){{ NEnt*en=nd_insert(RT,dd,hh); if(UNLIKELY(!en)) goto {self.err}; en->k.i=kk; en->v.i=1; }} }}")
                    self.comp(g.generators, emit)
                    return self.new(I64, f"((NDict*){d})->used")
        if fn is len and na == 1:
            v = self.un(self.x(args[0]))
            r = self.operator(v, "__len__", [])
            if r is not None:
                return r
            c = self.len_c(v)
            if c is None:
                r = self.tmp(I64)
                self.e(f"{r}=PyObject_Size({self.box(v).c});")
                self.fail(f"{r}<0")
                c = r
            c = V(f"((i64){c})", I64) if c.isdigit() else self.new(I64, f"((i64){c})")      # the rest of the expression may change it
            return self.coerce(c, norm(I64 if self.nat else INT))
        if fn in (i64, i32, u8, u64) and na == 1 and not PLAIN:
            v = self.x(args[0])
            t = norm(U64 if fn is u64 else I64)
            if v.t == F64:
                v = self.f2i(v, "trunc")
            elif isref(v.t):
                v = self.chk(OBJ, f"PyNumber_Long({self.box(v).c})")
            r = self.coerce(v, t)
            if fn in (i32, u8) and NATIVE_INT:
                self.raise_(f"({r.c})!=(i64)({'int32_t' if fn is i32 else 'uint8_t'})({r.c})", 'ovf_i64("value")')
            return r
        if fn is float and na == 1:
            v = self.x(args[0])
            if v.t in NATIVE | {LIT} and UNBOX_FLOAT:
                return self.coerce(v, F64)
            r = self.chk(OBJ, f"PyNumber_Float({self.box(v).c})")
            return self.coerce(r, norm(F64))
        if fn is int and na == 1:
            v = self.x(args[0])
            if v.t in (I64, U64, INT, LIT):
                return v
            if v.t == F64 and self.nat:
                return self.f2i(v, "trunc")
            r = self.chk(OBJ, f"PyNumber_Long({self.box(v).c})")
            return self.coerce(r, norm(I64 if self.nat else INT))
        if fn is bool and na == 1:
            return self.boolv(self.truth(self.x(args[0])))
        if fn is abs and na == 1:
            v = self.x(args[0])
            if v.t == F64:
                return self.new(F64, f"fabs({v.c})")
            if v.t == I64:
                self.raise_(f"({v.c})==INT64_MIN", "raise_ovf()")
                return self.new(I64, f"({v.c})<0?-({v.c}):({v.c})")
            if v.t == INT:
                r = self.tmp(INT)
                neg = self.chk_int(f"tint_lt({v.c},0)")
                self.e(f"{r}={neg}?tint_sub(0,{v.c}):T_INC({v.c});")
                return V(r, INT, r)
            return self.chk(OBJ, f"PyNumber_Absolute({self.box(v).c})")
        if fn in (min, max) and na >= 2:
            vs = [self.x(a) for a in args]
            t = None
            for v in vs:
                t = join(t, v.t)
            t = self.rt_(t)
            if t not in (I64, U64, F64, INT):
                return self.vcall_v(V(self.k(fn), OBJ), vs)
            r = self.tmp(t)
            self.put(r, vs[0] if not vs[0].tmp else V(vs[0].c, vs[0].t), t)
            for v in vs[1:]:
                v = self.coerce(v, t)
                if t != INT:
                    self.e(f"{r}={self.cmp(ast.Lt() if fn is min else ast.Gt(), v, V(r, t))}?{v.c}:{r};")
                    continue
                self.e(f"if({self.cmp(ast.Lt() if fn is min else ast.Gt(), v, V(r, t))}){{")
                self.put(r, V(v.c, t), t)
                self.e("}")
            return V(r, t, r if t == INT else None)
        if fn is ord and na == 1:
            a = args[0]
            if isinstance(a, ast.Subscript) and not isinstance(a.slice, ast.Slice):
                o = self.x(a.value)
                if o.t == STR:
                    if id(a) in self.proven:
                        o, c = self.proven[id(a)]
                        c = self.index(o, c, True)
                        return self.new(I64, f"(i64)((uint8_t*){self.sh(o)[1]})[{c}]")
                    c = self.index(o, self.x(a.slice), what="string index out of range")
                    d = self.sh(o)[1]
                    return self.coerce(self.new(I64, f"(i64)PyUnicode_READ({o.c}_k,{d},{c})" if d else f"(i64)PyUnicode_READ_CHAR({o.c},{c})"), norm(I64 if self.nat else INT))
                r = self.vcall_v(V(self.k(ord), OBJ), [self.getitem(o, self.x(a.slice))])
            else:
                r = self.vcall_v(V(self.k(ord), OBJ), [self.x(a)])
            return self.coerce(r, norm(I64 if self.nat else INT))
        if fn is sum and na == 1 and isinstance(args[0], (ast.GeneratorExp, ast.ListComp)):
            return self.sum_(args[0])
        if fn in (any, all) and na == 1 and isinstance(args[0], ast.GeneratorExp):
            r = self.perm(BOOL)
            self.e(f"{r}={int(fn is all)};")
            lab = f"q{self.nt}"
            self.nt += 1

            def emit():
                c = self.truth(self.x(args[0].elt))
                n = f"c{self.nt}"
                self.nt += 1
                self.decls.append(f"int {n};")
                self.e(f"{n}={c};")
                self.release()
                self.e(f"if({'!' if fn is all else ''}{n}){{ {r}={int(fn is any)}; goto {lab}; }}")
            self.comp(args[0].generators, emit)
            self.e(f"{lab}: __attribute__((unused));")
            return V(r, BOOL)
        if fn is list and na == 1:
            v = self.x(args[0]) if not isinstance(args[0], ast.GeneratorExp) else self.x_ListComp(ast.ListComp(args[0].elt, args[0].generators))
            if isinstance(args[0], ast.GeneratorExp):
                return v
            r = self.chk(OBJ, f"PySequence_List({self.box(v).c})")
            return V(r.c, v.t if v.t[0] == "list" else ("list", v.t[2]) if v.t[0] == "nlist" else ("list", OBJ), r.tmp)
        return None

    def sum_(self, g):
        t = self.probe_elt(g)
        if t in (F64,):
            s, c = self.perm(F64), self.perm(F64)         # Neumaier compensation, as CPython's sum()
            self.e(f"{s}=0.0; {c}=0.0;")

            def emit():
                v = self.x(g.elt)
                self.e(f"{{ f64 x={v.c}, t={s}+x; if(fabs({s})>=fabs(x)) {c}+=({s}-t)+x; else {c}+=(x-t)+{s}; {s}=t; }}")
            self.comp(g.generators, emit)
            return self.new(F64, f"({c}&&isfinite({c}))?{s}+{c}:{s}")
        t = self.rt_(t if t != BOOL else LIT)
        s = self.perm(t)
        self.put(s, self.coerce(self.lit(0), t), t)

        def emit():
            self.put(s, self.binop("add", V(s, t), self.x(g.elt)), t)
        self.comp(g.generators, emit)
        r = self.tmp(t)
        self.e(f"{r}={s}; {s}=0;")
        return V(r, t, r if isref(t) or t == INT else None)

    def probe_elt(self, g):
        mark, box = len(self.out), {}

        def emit():
            box["t"] = self.x(g.elt).t
        self.comp(g.generators, emit)
        del self.out[mark:]
        if "t" not in box:
            raise Bottom
        return box["t"]

    def vcall_v(self, fn, vals):
        a = [self.box(v).c for v in vals]
        r = self.tmp(OBJ)
        self.e(f"{{ PyObject*av[]={{NULL{''.join(',' + x for x in a)}}}; {r}=PyObject_Vectorcall({fn.c},av+1,{len(a)}|PY_VECTORCALL_ARGUMENTS_OFFSET,NULL); }}")
        self.fail(f"!{r}")
        return V(r, OBJ, r)

    # ================================================================ Python -> C entry
    def wrapper(self):
        self.reset()
        self.vars, self.declared, self.locals, self.flagged, self.walrus = {}, {}, set(), set(), False
        info = self.info
        cs = []
        for i, (n, t) in enumerate(info.params):
            a = f"args[{i}]"
            t = self.rt_i(info, t)
            if n in info.auto_params:                             # a plain list/dict: let the hook bridge it
                bail = "return Py_NewRef(RT->mismatch);" if i == 0 else "{ ret=Py_NewRef(RT->mismatch); goto error; }"
                self.e(f"if(UNLIKELY({plain_c(a, t[1] if t[0] == 'opt' else t)})) {bail}")
            if n not in info.declared_params and t != OBJ and t[0] not in ("opt", "uni", "gen", "vtup"):       # unannotated: guard, never convert
                g = {I64: "!PyLong_CheckExact(%s)", U64: "!PyLong_CheckExact(%s)", INT: "!PyLong_CheckExact(%s)", F64: "!PyFloat_CheckExact(%s)", BOOL: "!PyBool_Check(%s)",
                     STR: "!PyUnicode_CheckExact(%s)", BYTES: "!PyBytes_CheckExact(%s)", NONE: "%s!=Py_None"}.get(t)
                if g is None:
                    ty = f"(PyTypeObject*){self.k(t[1])}" if t[0] == "struct" else f"RT->nlist['{t[1]}']" if t[0] == "nlist" else None
                    if t[0] == "struct":
                        g = f"!PyObject_TypeCheck(%s,{ty})" + ("&&%s!=Py_None" if t[2] else "")
                    elif t[0] == "nlist":
                        g = f"Py_TYPE(%s)!={ty}"
                    elif t[0] == "ndict":
                        g = f"Py_TYPE(%s)!=RT->ndict['{t[1]}']['{t[2]}']"
                    else:
                        g = f"%s!={self.k(t[1])}" if t[0] == "cls" else "!(PyTuple_CheckExact(%s)&&" + "&&".join([f"PyTuple_GET_SIZE(%s)=={len(t) - 1}"] + [
                            f"{ {I64: 'PyLong_CheckExact', F64: 'PyFloat_CheckExact', BOOL: 'PyBool_Check'}[x]}(PyTuple_GET_ITEM(%s,{j}))" for j, x in enumerate(t[1:])]) + ")" if t[0] == "vt" else {"list": "!PyList_CheckExact(%s)", "dict": "!PyDict_CheckExact(%s)", "tuple": "!PyTuple_CheckExact(%s)"}[t[0]]
                self.e(f"if(UNLIKELY({g.replace('%s', a)})) return Py_NewRef(RT->mismatch);" if i == 0 else
                       f"if(UNLIKELY({g.replace('%s', a)})){{ ret=Py_NewRef(RT->mismatch); goto error; }}")
            cs.append(self.coerce(V(a, OBJ), t).c)
        rt = self.rt_i(info, info.ret)
        call = f"{info.cname}({','.join(cs)})"
        self.e("if(UNLIKELY(!fp_stack_lo)) fp_stack_init();")
        if rt == NONE:
            self.fail(f"!{call}")
            self.e("ret=Py_None;")
        else:
            v = self.chk(rt, call)
            b = self.box(v)
            o, after = self.own(b)
            self.e(f"ret={o}; {after}")
        o = [f"static PyObject*w_{info.cname}(PyObject*const*args,Py_ssize_t nargs){{", *self.decls, "PyObject*ret=NULL;", *self.out,
             "error: __attribute__((unused));"]
        for n, isint in self.refs:
            o.append(f"T_CLEAR({n});" if isint else f"Py_XDECREF({n});")
        o.append("return ret; }")
        return "\n".join(o).replace("/*S*/", "")


def is_display(n):
    """An expression that always yields a fresh list."""
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Mult, ast.Add)):
        return is_display(n.left) or is_display(n.right)
    return isinstance(n, (ast.List, ast.ListComp)) or is_list_range(n)


def is_list_range(n):
    return isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "list" and len(n.args) == 1 and not n.keywords \
        and isinstance(n.args[0], ast.Call) and isinstance(n.args[0].func, ast.Name) and n.args[0].func.id == "range"


def split_vars(node, shared=()):
    """`x = f(); ...; x = int(x); ...` in one block, with x used nowhere else: the second x becomes a variable (and type) of its own."""
    skip = {a.arg for a in all_args(node)} | set(shared)
    total = {}
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            total[n.id] = total.get(n.id, 0) + 1
            if isinstance(n.ctx, ast.Del):
                skip.add(n.id)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            skip |= set(n.names)
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            skip.add(n.target.id)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            skip.add(n.name)
        elif isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef, ast.NamedExpr)) and n is not node:
            return
    count = 0
    for b in ast.walk(node):
        for f in ("body", "orelse", "finalbody"):
            block = getattr(b, f, None)
            if not isinstance(block, list):
                continue
            defs = {}
            for i, s in enumerate(block):
                if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and s.targets[0].id not in skip:
                    defs.setdefault(s.targets[0].id, []).append(i)
            for x, ds in defs.items():
                if len(ds) < 2:
                    continue
                names = [[n for n in ast.walk(s) if isinstance(n, ast.Name) and n.id == x] for s in block]
                if sum(map(len, names)) != total.get(x) or any(names[:ds[0]]) or len(names[ds[0]]) != 1:
                    continue
                if any(isinstance(n, ast.comprehension) and any(isinstance(m, ast.Name) and m.id == x for m in ast.walk(n.target)) for s in block for n in ast.walk(s)):
                    continue
                for k, d in enumerate(ds[1:]):
                    count += 1
                    new = f"{x}__s{count}"
                    end = ds[k + 2] if k + 2 < len(ds) else len(block)
                    block[d].fp_split = f"{x}__s{count - 1}" if k else x
                    block[d].targets[0].id = new
                    for j in range(d + 1, end):
                        for n in names[j]:
                            n.id = new
                    if end < len(block):                 # the right-hand side of the next definition still sees this one
                        for n in names[end]:
                            if n is not block[end].targets[0]:
                                n.id = new
                block[ds[0]].fp_split = new              # (of the round before, in a loop)


def float_accumulators(node, float_ret, ret=None):
    """Variables that start as a small int literal, then only take  v += x  etc., and are otherwise only returned as a float:
    if every x is a float, the variable can be a float from the start without a visible difference."""
    ok, bad = {}, {a.arg for a in all_args(node)}
    parent = {id(c): p for p in ast.walk(node) for c in ast.iter_child_nodes(p)}
    for n in ast.walk(node):
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            bad.add(n.target.id)
        elif isinstance(n, ast.Name):
            p = parent[id(n)]
            q = parent.get(id(p))
            if isinstance(p, ast.Tuple):                         # x, y = 0, 0   and   return x, y
                i = p.elts.index(n)
                if isinstance(q, ast.Assign) and q.targets == [p] and isinstance(q.value, ast.Tuple) and len(q.value.elts) == len(p.elts) \
                        and isinstance(q.value.elts[i], ast.Constant) and type(q.value.elts[i].value) is int and abs(q.value.elts[i].value) < 2**53:
                    ok[n.id] = 1
                elif not (isinstance(q, ast.Return) and ret and ret[0] == "vt" and len(ret) == len(p.elts) + 1 and ret[1 + i] == F64):
                    bad.add(n.id)
            elif isinstance(p, ast.Assign) and n in p.targets:
                if isinstance(p.value, ast.Constant) and type(p.value.value) is int and abs(p.value.value) < 2**53:
                    ok[n.id] = 1                             # any other value has to be a float, see store()
            elif not (isinstance(p, ast.AugAssign) and p.target is n and isinstance(p.op, (ast.Add, ast.Sub)) or isinstance(p, ast.Return) and float_ret):
                bad.add(n.id)
    return ok.keys() - bad


LIST_METHODS = {"append", "insert", "pop", "extend", "remove"}


def values_used(node):
    """Names read anywhere in a function except in annotations."""
    out, todo = set(), list(node.body) + node.args.defaults + [d for d in node.args.kw_defaults if d]
    while todo:
        n = todo.pop()
        if isinstance(n, ast.Name):
            out.add(n.id)
        for f, v in ast.iter_fields(n):
            if f not in ("annotation", "returns", "type_params"):
                todo += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, ast.AST)]
    return out


def range_aliases(node, shared=()):
    """`cols = range(n)` at the top of a function, neither name rebound: loops over `cols` count directly."""
    stores = {}
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            stores[n.id] = stores.get(n.id, 0) + 1
    params = {a.arg for a in all_args(node)} | set(shared)
    out, before, used = {}, set(), set()
    for s in node.body:
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
            x, v = s.targets[0].id, s.value
            fixed = lambda a: isinstance(a, ast.Constant) and type(a.value) is int or isinstance(a, ast.Name) and a.id not in shared and (a.id in params and a.id not in stores or a.id in before and stores.get(a.id) == 1)
            if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "range" and not v.keywords and 1 <= len(v.args) <= 2 and all(map(fixed, v.args)) \
                    and x not in params and stores[x] == 1 and x not in used:
                out[x] = v
            if x not in params:
                before.add(x)
        used |= {n.id for n in ast.walk(s) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    return out


def method_aliases(node, shared=()):
    """`push = xs.append` ... `push(x)`  ->  `xs.append(x)`, when neither name is ever rebound."""
    stores, uses, calls = {}, {}, {}
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            (uses if isinstance(n.ctx, ast.Load) else stores).setdefault(n.id, []).append(n)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            calls.setdefault(n.func.id, []).append(n)
    params = {a.arg for a in all_args(node)}
    for i, s in enumerate(node.body):
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Attribute) and s.value.attr in LIST_METHODS \
                and isinstance(s.value.value, ast.Name):
            f, x = s.targets[0].id, s.value.value.id
            if f not in params and f not in shared and x not in shared and len(stores[f]) == 1 and len(stores.get(x, ())) + (x in params) == 1 and len(uses.get(f, ())) == len(calls.get(f, ())):
                for c in calls.get(f, ()):
                    c.func = ast.copy_location(ast.Attribute(ast.copy_location(ast.Name(x, ast.Load()), c), s.value.attr, ast.Load()), c)
                node.body[i] = ast.copy_location(ast.Pass(), s)


class NotWrapping(Exception):
    pass


class Pair(V):
    """Several values bound to a tuple target without building a tuple."""

    def __init__(self, items):
        super().__init__(None, ("pair",))
        self.items = items


_assign = Fn.assign


def _assign_pair(self, t, v):
    if isinstance(v, Pair):
        if isinstance(t, (ast.Tuple, ast.List)) and len(t.elts) == len(v.items):
            for e, x in zip(t.elts, v.items):
                self.assign(e, x)
            return
        a, b = [self.box(x) for x in v.items]
        r = self.chk(OBJ, f"PyTuple_Pack(2,{a.c},{b.c})")
        v = V(r.c, OBJ, r.tmp)
    return _assign(self, t, v)


Fn.assign = _assign_pair


def local_names(node):
    names = [a.arg for a in all_args(node)]
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            names.append(n.id)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            names.append(n.name)
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            names.append(n.target.id)
    gl = {x for s in ast.walk(node) if isinstance(s, ast.Global) for x in s.names}
    return list(dict.fromkeys(x for x in names if x not in gl))


def _nested(a):
    """Annotation list[list[...]]"""
    def lst(x):
        return isinstance(x, ast.Subscript) and isinstance(x.value, ast.Name) and x.value.id == "list"
    return lst(a) and lst(a.slice)


def local_lists(node, fn):
    """Local names that are only ever used as lists inside compiled code, so their storage is unobservable."""
    params = {a.arg for a in all_args(node)}
    ok, uses, deps = set(), {}, {}
    good = set()                                        # ids of Name nodes in harmless positions
    of = lambda a, what: isinstance(a, ast.Subscript) and isinstance(a.value, ast.Name) and a.value.id == what
    ret_list = of(node.returns, "list")
    ret_items = node.returns.slice.elts if of(node.returns, "tuple") and isinstance(node.returns.slice, ast.Tuple) else []
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            uses.setdefault(n.id, []).append(n)
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    if is_display(n.value):
                        ok.add(t.id)
                    elif isinstance(n.value, ast.Name):
                        deps.setdefault(n.value.id, set()).add(t.id)
                        good.add(id(n.value))
                    elif isinstance(n.value, ast.Subscript) and isinstance(n.value.slice, ast.Slice) and isinstance(n.value.value, ast.Name):
                        deps.setdefault(n.value.value.id, set()).add(t.id)       # a copy with the same element type
                        good.add(id(n.value.value))
                elif isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Slice) and isinstance(t.value, ast.Name) and len(n.targets) == 1:
                    good.add(id(t.value))
                    if isinstance(n.value, ast.Subscript) and isinstance(n.value.slice, ast.Slice) and isinstance(n.value.value, ast.Name):
                        good.add(id(n.value.value))
                        deps.setdefault(n.value.value.id, set()).add(t.value.id)
                elif isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(t.elts) == len(n.value.elts):
                    for a, b in zip(t.elts, n.value.elts):
                        if isinstance(a, ast.Name) and isinstance(b, ast.Name):
                            deps.setdefault(b.id, set()).add(a.id)
                            good.add(id(b))
        elif isinstance(n, ast.Subscript) and not isinstance(n.slice, ast.Slice):
            good.add(id(n.value))
        elif isinstance(n, ast.For):
            good.add(id(n.iter))
        elif isinstance(n, ast.comprehension):
            good.add(id(n.iter))
        elif isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Attribute) and f.attr in ("append", "pop", "sort", "reverse", "clear", "insert") and not n.keywords:
                good.add(id(f.value))
            elif isinstance(f, ast.Name) and f.id not in fn.locals:
                target = fn.g.get(f.id, getattr(builtins, f.id, None))
                if target in (len, enumerate, zip, min, max):
                    good |= {id(a) for a in n.args if len(n.args) == 1 or target is zip}
                info = fn.u.byjf.get(target) if type(target) is _rt.JitFunc else None
                if info and not info.bad and info.nat and info.node:
                    for a, p in zip(n.args, info.node.args.posonlyargs + info.node.args.args):
                        if isinstance(p.annotation, ast.Subscript) and isinstance(p.annotation.value, ast.Name) and p.annotation.value.id in ("list", "nlist"):
                            good.add(id(a))
        elif isinstance(n, ast.Return) and ret_list and n.value is not None:
            good.add(id(n.value))
        elif isinstance(n, ast.Return) and isinstance(n.value, ast.Tuple) and len(n.value.elts) == len(ret_items):      # return xs, n
            good |= {id(x) for x, a in zip(n.value.elts, ret_items) if of(a, "list")}
    # names bound any other way (loop targets, with declared types, ...) are out
    nested = {t.target.id for t in ast.walk(node) if isinstance(t, ast.AnnAssign) and isinstance(t.target, ast.Name) and _nested(t.annotation)}
    nested |= {a.arg for a in all_args(node) if _nested(a.annotation)}
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "append" and isinstance(n.func.value, ast.Name) and n.func.value.id in nested:
            good |= {id(a) for a in n.args}
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript) and isinstance(n.targets[0].value, ast.Name) and n.targets[0].value.id in nested:
            good.add(id(n.value))
    out = {n for n in ok if n not in params and all(id(u) in good or isinstance(u.ctx, ast.Store) for u in uses[n])}
    while True:                                         # an alias must be a candidate too
        bad = {n for n in out if not deps.get(n, set()) <= out}
        if not bad:
            return out
        out -= bad


def check_supported(node):
    for n in ast.walk(node):
        if isinstance(n, (ast.Await, ast.AsyncWith, ast.AsyncFor)):
            raise Unsupported(f"{type(n).__name__} (line {getattr(n, 'lineno', '?')})")


class Functions:
    """The compiled functions of a module by function object. A function is analysed, and joins the compilation, when it is first looked up."""

    def __init__(self, u):
        self.u, self.seen = u, set()

    def __contains__(self, jf):
        return jf in self.u.py.fns

    def __getitem__(self, jf):
        info = self.u.py.fns[jf]
        if info not in self.seen:
            self.seen.add(info)
            self.u.start(info)
        return info

    def get(self, jf, default=None):
        return self[jf] if jf in self.u.py.fns else default


class CUnit:
    """One compilation of a Unit, or of some of its functions."""

    def __init__(self, py):
        self.infos = []
        self.py = py
        self.consts, self.cidx = [], {}
        self.gidx = {}                   # module variable -> cache slot
        self.changed = False
        self.cellt = {}                  # (outermost function, shared variable) -> (declared?, type)
        self.calls = {}
        self.pure = set()                # C functions that never run Python code or change a list's length
        self.nofree = set()              # C functions that never release an object they did not take a reference to
        self.byjf = Functions(self)
        self.has_del = any(i.name.endswith(".__del__") for i in py.fns.values())
        self.assign_count = None

    def start(self, info):
        if info.bad:
            return
        todo, new = [info], []
        while todo:
            i = todo.pop(0)
            try:
                if i.saved is None:
                    tree = copy.deepcopy(i.node)
                    i.children = lower(i, tree, i.child)
                    i.saved = tree
                todo[:0] = i.children                    # the function around comes first
                i.node = copy.deepcopy(i.saved)
                _init_info(self, i, len(self.infos) + len(new))
                new.append(i)
            except Unsupported as e:
                info.bad = str(e)
                return
        self.infos += new
        self.changed = True

    def const(self, o):
        key = (type(o), o) if type(o) in (int, str, bytes) else (type(o), repr(o)) if type(o) in (float, tuple) else id(o)
        if key not in self.cidx:
            self.cidx[key] = len(self.consts)
            self.consts.append(o)
        return f"K[{self.cidx[key]}]"

    def glob(self, g, k):
        return f"fp_glob(RT,&GC[{self.gidx.setdefault(k, len(self.gidx))}],{g},{k})"

    def stored_attrs(self):
        """Attribute names assigned or deleted anywhere in the module."""
        if not hasattr(self, "_stored"):
            f = self.py.globals.get("__file__")
            from .engine import _module_ast
            self._stored = {n.attr for n in ast.walk(_module_ast(f)[0]) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)} if f else set()
        return self._stored

    def is_const(self, name):
        """Module-level ALL_CAPS names bound exactly once are treated as constants."""
        if not name.isupper():
            return False
        if self.assign_count is None:
            self.assign_count = {}
            f = self.py.globals.get("__file__")
            if f:
                from .engine import _module_ast
                for n in ast.walk(_module_ast(f)[0]):
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                        self.assign_count[n.id] = self.assign_count.get(n.id, 0) + 1
        return self.assign_count.get(name) == 1

    def module_ann(self, name, nat):
        import sys
        if PLAIN:
            return None
        m = sys.modules.get(self.py.globals.get("__name__"))
        try:
            a = getattr(m, "__annotations__", {}).get(name)
        except Exception:
            a = None
        t = of_ann(a, self.py.globals, nat) if a is not None else None
        if t is not None and hinted(t) and type(self.py.globals.get(name)) in (list, dict, tuple):
            return None                              # an ordinary one: its items are Python's
        return t


def hinted(t):
    """Does an ordinary list or dict have to be converted for this hint?"""
    return t[0] in ("nlist", "ndict") or t[0] == "list" and t[1] is not None and hinted(t[1]) or t[0] == "tuple" and any(hinted(x) for x in t[1:])


def plain_c(a, t):
    """C test: does argument `a` contain an ordinary container where native storage is expected?"""
    if t[0] == "nlist":
        return f"PyList_CheckExact({a})||Py_TYPE({a})==RT->arraytype"
    if t[0] == "ndict":
        return f"PyDict_CheckExact({a})"
    if t[0] == "tuple":
        return f"PyTuple_CheckExact({a})&&PyTuple_GET_SIZE({a})=={len(t) - 1}&&(" + "||".join(plain_c(f"PyTuple_GET_ITEM({a},{i})", x) for i, x in enumerate(t[1:]) if hinted(x)) + ")"
    d, q = 1, t
    while q[0] == "list":
        d, q = d + 1, q[1]
    if q[0] == "tuple":
        return "||".join([f"PyList_CheckExact({a})&&PyList_GET_SIZE({a})&&({plain_c(f'PyList_GET_ITEM({a},0)', q)})"]) if d == 2 else "0"
    return f"fp_plain({a},{d})"


def gen_code(t):
    """Identifies the C type a generator delivers its values in."""
    import zlib
    return ord("O") if isref(t) else zlib.crc32(cty(t).encode())


INLINE_EXPR = (ast.Constant, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Attribute, ast.Subscript, ast.Name, ast.Call, ast.Tuple, ast.keyword,
               ast.operator, ast.unaryop, ast.cmpop, ast.boolop, ast.expr_context)


def inline_form(info):
    """A small straight-line function as (statements, result expression or None, local names, size), or None if it is not one.
    Locals must be assigned once; branches may only choose the result, raise, or store into objects."""
    if hasattr(info, "inl"):
        return info.inl
    info.inl = None
    node = info.saved
    a = node.args
    size = sum(1 for _ in ast.walk(node))
    if size > 160 or a.vararg or a.kwarg or is_generator(node) or info.cells or info.children:
        return None
    names = {p.arg for p in all_args(node)}
    returns = lambda s: any(isinstance(x, ast.Return) for x in ast.walk(s))
    ok_expr = lambda e: all(isinstance(x, INLINE_EXPR) and not (isinstance(x, ast.Name) and x.id in ("super", "__class__", "locals", "globals", "vars", "eval", "exec")) for x in ast.walk(e))

    def effect(s):
        """A statement that binds no name."""
        if isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and (isinstance(s.value, ast.Constant) or isinstance(s.value, ast.Call) and ok_expr(s.value)):
            return True
        if isinstance(s, ast.Assign):
            return len(s.targets) == 1 and isinstance(s.targets[0], (ast.Attribute, ast.Subscript)) and ok_expr(s.targets[0]) and ok_expr(s.value)
        if isinstance(s, ast.AugAssign):
            return isinstance(s.target, (ast.Attribute, ast.Subscript)) and ok_expr(s.target) and ok_expr(s.value)
        if isinstance(s, ast.Raise):
            return s.exc is not None and s.cause is None and ok_expr(s.exc)
        return isinstance(s, ast.If) and ok_expr(s.test) and all(effect(x) for x in s.body + s.orelse)

    def tail(ss):
        """Statements that only choose a result, as one expression."""
        if not ss:
            return ast.Constant(None)
        s = ss[0]
        if isinstance(s, ast.Return):
            return s.value if s.value is not None else ast.Constant(None)
        if isinstance(s, ast.If):
            x = tail(s.body if s.body and isinstance(s.body[-1], ast.Return) else s.body + ss[1:])
            y = tail(s.orelse if s.orelse and isinstance(s.orelse[-1], ast.Return) else s.orelse + ss[1:])
            return x and y and ast.copy_location(ast.IfExp(s.test, x, y), s)
        return None

    body = list(node.body)
    if len(body) >= 2 and isinstance(body[-1], ast.Raise) and isinstance(body[-2], ast.If) and not body[-2].orelse and len(body[-2].body) == 1 and isinstance(body[-2].body[0], ast.Return):
        s, r = body[-2:]                                 # if ok: return x; raise e
        body[-2:] = [ast.copy_location(ast.If(ast.copy_location(ast.UnaryOp(ast.Not(), s.test), s), [r], []), s), s.body[0]]
    prefix = []
    while body and not returns(body[0]):
        s = body.pop(0)
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], (ast.Name, ast.Tuple)):
            t = s.targets[0]
            for e in t.elts if isinstance(t, ast.Tuple) else [t]:
                if not isinstance(e, ast.Name) or e.id in names:
                    return None
                names.add(e.id)
            if not ok_expr(s.value):
                return None
        elif not effect(s):
            return None
        prefix.append(s)
    e = None
    if body:
        e = tail(body)
        if e is None or not ok_expr(e):
            return None
    elif prefix and isinstance(prefix[-1], ast.Raise):
        return None
    info.inl = (prefix, e, names, size)
    return info.inl


def only_fields(init):
    """Does this __init__ use self for nothing but reading and storing fields?"""
    if not init.saved or not all_args(init.saved):
        return False
    me, node = all_args(init.saved)[0].arg, init.saved
    calls = {id(x.func) for x in ast.walk(node) if isinstance(x, ast.Call)}
    fields = {id(x.value) for x in ast.walk(node) if isinstance(x, ast.Attribute) and id(x) not in calls}
    return all(id(x) in fields for x in ast.walk(node) if isinstance(x, ast.Name) and x.id == me)


def is_generator(node):
    if isinstance(node, ast.AsyncFunctionDef):
        return True
    todo = list(node.body)
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.Yield, ast.YieldFrom)):
            return True
        if not isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef)):
            todo += ast.iter_child_nodes(n)
    return False


def expand_with(node):
    """Rewrite `with` in terms of try/except/finally."""
    count = [0]

    class W(ast.NodeTransformer):
        def visit_FunctionDef(self, n):
            return self.generic_visit(n) if n is node else n

        def visit_With(self, n):
            self.generic_visit(n)
            body = n.body
            for it in reversed(n.items):
                count[0] += 1
                m, v, ok, e = (f"with_{x}{count[0]}" for x in "mvoe")
                src = f"{m} = 0\n{v} = {m}.__enter__()\n{ok} = True\ntry:\n    try:\n        pass\n    except BaseException as {e}:\n        {ok} = False\n" \
                      f"        if not {m}.__exit__(type({e}), {e}, {e}.__traceback__):\n            raise\nfinally:\n    if {ok}:\n        {m}.__exit__(None, None, None)\n"
                b = ast.parse(src).body
                for x in b:
                    for y in ast.walk(x):
                        if hasattr(y, "lineno"):
                            ast.copy_location(y, n)
                b[0].value = it.context_expr
                b[3].body[0].body = ([ast.copy_location(ast.Assign([it.optional_vars], ast.copy_location(ast.Name(v, ast.Load()), n)), n)] if it.optional_vars else []) + body
                body = b
            return body
    W().visit(node)


def _init_info(u, info, idx):
    node, g = info.node, u.py.globals
    fn = Fn(u, info)
    info.cname = f"f{idx}_{cid(info.name)}"
    info.declared_params = set()
    info.auto_params = set()
    info.params = []
    fld = info.owner.__fp_fields__ if getattr(node, "fp_field_params", False) else None
    va, vk = node.args.vararg, node.args.kwarg
    for i, a in enumerate(all_args(node)):
        if info.cells and a.arg.endswith("__cell"):
            t = CELL
            info.declared_params.add(a.arg)
        elif a is va or a is vk:                         # the elements are checked when they are used
            t = fn.ann(a.annotation) if a.annotation is not None and not PLAIN else OBJ
            t = norm(("vtup", t) if a is va else ("dict", STR, t))
            info.declared_params.add(a.arg)
        elif i == 0 and info.owner is not None:
            t = ("struct", info.owner, False)
            info.declared_params.add(a.arg)
        elif a.annotation is not None and not PLAIN:
            t = fn.ann(a.annotation)
            t = OBJ if t == NONE else t                      # nothing to gain from trusting it
            q = fn.ann_value(a.annotation) if hinted(t[1] if t[0] == "opt" else t) else None
            if t[0] == "opt" and q is not None:              # list[int] | None
                q = next((x for x in typing.get_args(q) if x is not type(None)), None)
            if typing.get_origin(q) in (list, dict, tuple):
                info.auto_params.add(a.arg)
            if t == OBJ and TAGGED and isinstance(a.annotation, ast.Name) and a.annotation.id not in ("object", "Any"):
                pass
            if info.closure and hinted(t[1] if t[0] == "opt" else t):               # callers may well pass an ordinary list
                t = OBJ
                info.auto_params.discard(a.arg)
            info.declared_params.add(a.arg)
        elif fld:
            t = norm(of_ann(fld[a.arg][1], fn.g_of(info.owner), getattr(info.owner, "__fp_nat__", False)))
            info.declared_params.add(a.arg)
        else:
            t = info.observed[i] if info.observed else OBJ if info.closure and i >= info.ncaps else None
        info.params.append((a.arg, t))
    coro = isinstance(node, ast.AsyncFunctionDef)
    info.ret_declared = node.returns is not None and not PLAIN and not coro
    info.ret = fn.ann(node.returns) if info.ret_declared else OBJ if coro else None
    info.yt = None
    info.recursive = False
    info.gen = fn


def compile_unit(py, only):
    """Compile the functions `only` of a unit, with those they use. Returns (C source, constants, entry infos)."""
    while True:
        u = CUnit(py)
        for jf in only:
            u.byjf[jf]
        try:
            ready = _infer(u)
        except _Retry:
            continue
        break
    if not ready:
        return "", [], []
    body = []
    for i in ready:
        i.gen.wrap = i.gen.__class__(u, i).wrapper()
    n = len(u.consts)
    src = ['#include "rt.h"', "static RTApi*RT;", f"static PyObject*K[{max(n, 1)}]; static PyObject*GC[{len(u.gidx) + 1}];"]
    src += VTS.values()
    src += [f"static PyObject*w_{i.cname}(PyObject*const*args,Py_ssize_t nargs);" for i in ready if i.closure]
    src += [i.gen.sig for i in ready] + [i.gen.code for i in ready] + [i.gen.wrap for i in ready]
    src.append("static void*entries[]={" + ",".join(f"(void*)w_{i.cname}" for i in ready) + "};")
    name = "PLACEHOLDER"
    src.append(r'''
static PyObject*init(PyObject*m,PyObject*a){ PyObject*api,*k; if(!PyArg_ParseTuple(a,"OO!",&api,&PyList_Type,&k)) return NULL;
  RT=PyLong_AsVoidPtr(api); for(Py_ssize_t i=0;i<PyList_GET_SIZE(k);i++) K[i]=Py_NewRef(PyList_GET_ITEM(k,i));
  Py_ssize_t n=sizeof entries/sizeof*entries; PyObject*l=PyList_New(n); if(!l) return NULL; for(Py_ssize_t i=0;i<n;i++) PyList_SET_ITEM(l,i,PyLong_FromVoidPtr(entries[i])); return l; }
static PyMethodDef mm[]={{"init",init,METH_VARARGS},{0}};
static struct PyModuleDef md={PyModuleDef_HEAD_INIT,"unit",NULL,-1,mm};
#ifndef FP_NAME
#define FP_NAME PyInit_unit
#endif
PyMODINIT_FUNC FP_NAME(void){ return PyModule_Create(&md); }''')
    return "\n".join(src), u.consts, ready


class _Retry(Exception):
    pass


def _infer(u):
    rounds = 0
    closed = False
    while True:
        rounds += 1
        if rounds > 60:
            raise RuntimeError("fastpy: type inference did not converge")
        u.changed = False
        ready, waiting = [], []
        for i in u.infos:                                # grows when a function is looked up for the first time
            if any(t is None for _, t in i.params) or i.parent and i.root not in ready:
                waiting.append(i)
                continue
            try:
                i.gen.generate()
            except Unsupported as e:
                i.root.bad = str(e)
                raise _Retry
            ready.append(i)
        rec = _recursive(u.calls)
        for i in ready:
            r = i in rec or bool(i.closure)              # a function object may call itself in ways we cannot see
            if r != i.recursive:
                i.recursive = r
                u.changed = True
        if u.changed:
            continue
        stuck = [i for i in ready if i.gen.bottoms or i.ret is None]
        if not stuck:
            unused = [i for i in waiting if i.parent and i.root in ready]
            for i in unused:                             # nested functions that are never called with known types
                i.params = [(n, OBJ if t is None else t) for n, t in i.params]
            if unused:
                continue
            return ready
        if not closed:                                   # e.g. recursion whose base type never surfaced
            closed = True
            for i in ready:
                if i.ret is None:
                    i.ret = ("gen", OBJ) if getattr(i, "is_gen", False) else NONE
            continue
        for i in stuck:
            if i.gen.cand:
                i.demoted |= {n for n in i.gen.cand if n not in i.gen.vars} or i.gen.cand
                raise _Retry
        fixed = False
        for i in stuck:                                  # variables that are only read, or assigned in a branch that never runs
            for n in i.gen.untyped:
                fixed = True
                if n in i.cells:
                    u.cellt[i.root, n] = (False, OBJ)
                else:
                    i.gen.vars[n] = OBJ
        if fixed:
            continue
        stuck[0].root.bad = "type inference stuck"
        raise _Retry


def _recursive(calls):
    out = set()
    for f in calls:
        seen, todo = set(), list(calls.get(f, ()))
        while todo:
            x = todo.pop()
            if x is f:
                out.add(f)
                break
            if x not in seen:
                seen.add(x)
                todo += calls.get(x, ())
    return out
