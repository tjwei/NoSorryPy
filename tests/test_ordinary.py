"""Ordinary Python in the exact mode, with nothing but objects as parameters: the answers, exceptions and reference counts are Python's.  python tests/test_ordinary.py"""
import os
import re
import subprocess
import sys
import tempfile

BODY = '''
import sys
class O:
    def __init__(self, **k): self.__dict__.update(k)
    def __eq__(self, o): return isinstance(o, O) and self.__dict__ == o.__dict__
    def __hash__(self): return 7
    def __repr__(self): return "O" + repr(sorted(self.__dict__.items(), key=lambda p: p[0]))
    def f(self, x=None): return x
class S(str): pass
class F(str):
    def __format__(self, s): return "F!"
@native
def empty(o: object, k: object):
    o.a = []
    o.b = {}
    o.c = set()
    x = []
    o.d = x
    x.append(k)
    y = k or []
    z = o.f(k) if k else {}
    return y, z, x, o.d is x
@native
def later(o: object, k: object):
    x = {}
    if k: x = o.f(k)
    return x
@native
def fresh(o: object, k: object):
    o.d[k] = {}
    o.d[k][1] = []
    o.d[k][1].append(k)
    return o.d
@native
def keys(o: object, **kw):
    if kw.get("a") is None: kw["a"] = 1
    if kw.get("b", 5) == 5: kw["c"] = kw.pop("zz", ())
    return o.f(kw), kw
@native
def joined(o: object, xs: object):
    o.n = 1
    s = "/".join(xs)
    o.n = 2
    return s
@native
def text(o: object, x: object):
    o.n = "{!r} is {} {k}".format(x, x, k=o.f(1))
    return o.n, "%s" % x, str(x), type(o.n) is str
@native
def coded(o: object, x: object):
    o.n = 5
    return str(x, "ascii"), str(x, "ascii", errors="replace")
@native
def count(o: object, xs: object):
    o.n = len(xs)
    o.h = hash(tuple(xs)) == hash(tuple(xs)), id(o) == id(o), id(xs) != id(o)
    o.i = isinstance(xs, (list, tuple)), callable(o.f), hasattr(o, "zzz"), any(xs), all(xs), issubclass(type(xs), list)
    return o.n + 1
@native
def ranges(o: object, n: object):
    o.n = n
    a = [i * 2 for i in range(o.n)]
    o.m = 0
    b = {i: a for i in range(o.f(n), 0, -1)}
    return a, len(b)
@native
def all_text(o: object, xs: object):
    o.n = 0
    if all(isinstance(c, str) for c in xs): o.n = 1
    return o.n
@native
def finds(o: object, s: object):                   # (this one stays in Python)
    o.n = 0
    return s.find("a") >= 0 and s.find(o.w) >= 0
@native
def size(o: object, x: object):
    o.n = len(x)
    o.k = hash(x)
    return o
CASES = [(empty, 0), (empty, 5), (empty, "x"), (empty, []), (later, 0), (later, [1]), (fresh, 1), (fresh, "a"), (fresh, []), (joined, "abc"), (joined, ["a", "b"]), (joined, ["a", 1]), (joined, 5), (joined, (x for x in "ab")),
    (joined, (1 // x for x in (1, 0))), (joined, [S("a")]), (text, 1), (text, S("q")), (text, F("q")), (text, None), (coded, b"abc"), (coded, b"\\xff"), (coded, "abc"), (coded, 1), (count, [1]), (count, ()), (count, 5), (count, [[]]),
    (ranges, 3), (ranges, 0), (ranges, "a"), (ranges, 2.0), (ranges, True), (all_text, "abc"), (all_text, [1]), (all_text, 1), (all_text, (1 // x for x in (1, 0))), (finds, "abc"), (finds, "b"), (finds, b"a"), (finds, 1), (size, "a"), (size, []), (size, ())]
for rounds in range(3):
    for f, x in CASES:
        o = O(d={}, w="c")
        try: r = f(o, x)
        except Exception as e: r = type(e).__name__, str(e)
        print(f.__name__, r, o, sys.getrefcount(o))
    print(keys(O()), keys(O(), a=2, b=5, zz=3), keys(O(), b=1))
'''

# (what a chain compares lives until the whole chain is done, so no __del__ here)
CHAINS = '''
log=[]
class B:
    def __init__(s,n,v): s.n,s.v=n,v
    def __bool__(s): log.append(("bool",s.n)); return s.v
    def __repr__(s): return f"B{s.n}"
class C:
    def __init__(s,x,how=0): s.x,s.how=x,how
    def __lt__(s,o):
        log.append(("lt",s.x,getattr(o,"x",o)))
        if s.how==2: raise ValueError(s.x)
        r=s.x<getattr(o,"x",o)
        return B(s.x,r) if s.how else r
    def __contains__(s,o): log.append(("in",s.x)); return True
    def m(s,x,how=0): log.append(("m",x)); return C(x,how)
@native
def val(o: object, a: object, b: object, c: object): return o.m(a, 1) < o.m(b, 1) < o.m(c, 1)
@native
def cond(o: object, a: object, b: object, c: object):
    if o.m(a, 1) < o.m(b, 1) < o.m(c, 1): return "yes"
    return "no"
@native
def mixed(o: object, a: object, b: object, c: object):
    r = (0 < a <= b < 10, a in (1, 2) == b, "a" <= str(b) != c, a < b < c and o.m(1), not a < b < c, [x for x in (a, b, c) if 0 < x < c])
    return r, 5 if a < b < c else 6
@native
def bad(o: object, a: object, b: object, c: object): return o.m(a, 1) < o.m(b, 2) < o.m(c)
@native
def nums(o: object, a: int, b: int, c: object): return a < b < c, 0 <= a <= b < c, a == b == c, a is not None is not c, a < c > b
@native
def wh(o: object, a: object, b: object, c: object):
    n = 0
    while a <= n < c < 100: n += 1
    return n
fs=[val,cond,mixed,bad,nums,wh]
V=[0,1,2,3,5.5,-1]
for f in fs:
    for a in V:
        for b in V:
            for c in [*V,"x",None]:
                try: r=repr(f(C(9),a,b,c))
                except Exception as e: r=repr(e)
                print(f.__name__,a,b,c,r,log); log.clear()
'''

WALRUS = '''
import re
log=[]
class C:
    def __init__(s,x): s.x=x
    def __del__(s): log.append(("dc",s.x))
    def __add__(s,o): return s.x+getattr(o,"x",o)
    def m(s,x): log.append(("m",x)); return C(x)
    def g(s,x=None): log.append(("g",x)); return x
@native
def a1(o: object, a: object, b: int): 
    if (m := re.match("a+", str(a))) is not None and (n := len(m.group())) > 1: return m.group(), n
    return m
@native
def a2(o: object, a: object, b: int):
    n = 0
    while (n := n + 1) < b: o.g(n)
    return n
@native
def a3(o: object, a: object, b: int):
    x = b
    return x + (x := 5), x, (x := x + 1) + x, x
@native
def a4(o: object, a: object, b: int):
    c = o.m(1)
    return c + (c := o.m(2)), c.x
@native
def a5(o: object, a: object, b: int):
    if a and (y := o.g(a)): return y
    return y
@native
def a6(o: object, a: object, b: int):
    r = [z for q in range(b) if (z := q * 2) > 1]
    return r, z
@native
def a7(o: object, a: object, b: int):
    o.g(1)
    return (k := o.g(b)) + o.g(b) + b * 4611686018427387904, k
@native
def a8(o: object, a: object, b: int):
    o.g(1)
    k = 4611686018427387904
    return o.g(2), (k := k * b), k
@native
def a9(o: object, a: object, b: int):
    o.g(1)
    x = b
    return (x := x + 1) * 4611686018427387904 + o.g(0), x
@native
def b1(o: object, a: object, b: int):
    s = 0
    while chunk := a[s:s + 2]: s += len(chunk)
    return s, any((hit := c) == "b" for c in a), hit
@native
def b2(o: object, a: object, b: int):
    if (d := {}) is not None: d[1] = a
    if not (e := []): e.append(a)
    print(f"{(w := b)} {w}", (u := "x"), (v := "xyz"), (t := (1, a)), (h := 1.5) * 2)
    return d, e, u, v, t, h, w
fs=[a1,a2,a3,a4,a5,a6,a7,a8,a9,b1,b2]
for f in fs:
    for a in ["aab","b","",None,[1,"b"]]:
        for b in [0,1,2,3,7,2**62]:
            if b>9 and f in (a2,a6): continue
            try: r=repr(f(C(9),a,b))
            except Exception as e: r=repr(e)
            print(f.__name__,a,b,re.sub(" at 0x\\\\w+","",r),log); log.clear()
'''

INNER = '''
import sys
import traceback, functools
log=[]
def deco(k=None):
    def d(f): log.append(("deco",k,f.__name__,f.__qualname__)); return f
    return d
def boom(f): raise ValueError("boom")
class O:
    def __init__(s,v): s.v=v
    def __del__(s): log.append(("gone",s.v))
    def g(s,x=None): log.append(("g",x)); return x
@native
def n1(o: object, a: object, b: int):
    k = 0
    def add(x, *, by=b):
        "doc"
        nonlocal k
        k += x + by
        return k
    r = [add(i) for i in range(3)]
    k += 1
    return r, k, add.__doc__, add.__kwdefaults__, add.__name__, add.__qualname__
@native
def n2(o: object, a: object, b: int):
    return sorted([a, b, 3], key=lambda x: (str(type(x)), str(x))), list(map(lambda x, y=b: x + y, range(b % 5))), (lambda: a)()
@native
def n3(o: object, a: object, b: int):
    @deco(b)
    @deco(a)
    def f(x: int, y: "str" = a) -> a: return x, y, a
    class C(O):
        z = b
        def __init__(self): self.q = a
        def m(self): return self.q, self.z, b
    c = C(); r = c.m(), C.__qualname__, C.m.__qualname__, f(1), f.__annotations__; c.v = 1
    return r
@native
def n4(o: object, a: object, b: int):
    o.g(1)
    x = b
    get = lambda: x
    x = x * 4611686018427387904 + get()
    o.g(2)
    x += 1
    return get() == x, x
@native
def n5(o: object, a: object, b: int):
    if b > 2: late = 5
    def f(): return late
    try: r = late
    except UnboundLocalError as e: r = str(e)
    try: r = r, f()
    except NameError as e: r = r, type(e).__name__, str(e)
    if b > 2:
        del late
        try: late += 1
        except NameError as e: r = r, str(e)
        try: del late
        except NameError as e: r = r, str(e)
    return r
@native
def n6(o: object, a: object, b: int):
    g = (x * b for x in range(b % 7) if x != a)
    h = o.g(y for y in [1, a])
    b = 2
    return next(g, None), list(g), list(h), type(g).__name__, g.__qualname__
@native
def n7(o: object, a: object, b: int):
    @boom
    def f(): pass
    return f
@native
def n8(o: object, a: object, b: int):
    def fact(n): return 1 if n < 2 else n * fact(n - 1)
    async def co(): return fact(b % 9)
    c = co()
    try: c.send(None)
    except StopIteration as e: return e.value
@native
def n9(o: object, a: object, b: int):
    s = 0
    for i in range(b % 6):
        def f(): return i, s
        s += f()[0]
        o.last = f
    i = 9
    return s, o.last(), [lambda k=k: k for k in range(2)][1]()
@native
def m1(o: object, a: object, b: int):
    import math as mm
    x, (y, *z) = a, (b, 1, 2)
    with open("/dev/null") as fh:
        q = lambda: (x, y, z, fh.name, mm.pi)
    return q()
@native
def m2(o: object, a: object, b: int):
    while True:
        try:
            t = o.g(b)
            f = lambda: t
            t = t + 1
            if t: break
        finally: o.g(f())
    return f()
@native
def m3(o: object, a: object, b: int):
    d = {}
    def put(k, v=None): d[k] = v; return d
    put(a if b else 1); put("x", d.get(1)); d["y"] = len(d)
    return d
@native
def m4(o: object, a: object, b: int):
    w = O(b)
    f = lambda: w.v
    r = f()
    w = None
    log.append("after")
    return r
@native
def m5(o: object, a: object, b: int):
    f = lambda: 1 // b
    return f()
@native
def gen(o: object, a: object, b: int):
    n = b
    def more():
        nonlocal n
        n += 1
        return n
    for _ in range(3):
        yield more()
        n += 10
    yield n
class M:
    def __init__(s): s.x=3
def gens(o,a,b): return list(gen(o,a,b))
def tb(f,*a):
    try: return repr(f(*a))
    except Exception as e: return repr(e), [(t.name, t.lineno - f.__code__.co_firstlineno if hasattr(f,"__code__") else 0) for t in traceback.extract_tb(e.__traceback__)][1:]
@native
def gone(o: object, a: object, b: int):
    del o
    log.append("del")
    return a
fs=[gone,n1,n2,n3,n4,n5,n6,n7,n8,n9,m1,m2,m3,m4,m5,gens]
for f in fs:
    for a in [1,"x",None,2.5]:
        for b in [0,1,2,3,13,2**62]:
            if f is m2 and b < 0: continue
            print(f.__name__,a,b,tb(f,O(-1),a,b),log); log.clear()
'''

METHODS = '''
import sys
import traceback
log=[]
K = 5
class A:
    k = 1
    def __init__(self, v, *more, w=K): self.v, self.more, self.w = v, more, w
    def f(self, x): return "A", x, self.v
    @classmethod
    def c(cls, x): return cls.__name__, x
    @staticmethod
    def s(x): return "s", x
    def __eq__(self, o): return isinstance(o, A) and self.v == o.v
    __hash__ = None
class B(A):
    __y = 3
    @native
    def __init__(self, v, *more, w=K, **kw):
        super().__init__(v, *more, w=w)
        self.kw = kw
        self.__z = [v]
    @native
    def f(self, x=K, y: int = 4):
        r = super().f(x), self.__y, __class__ is B, super(B, self).f(y)
        self.__z += [x]
        return r, self.__z, [super(B, self).f(i) for i in range(2)]
    @classmethod
    @native
    def c(cls, x): return super().c(x), cls.k
    @staticmethod
    @native
    def s(x: object, n: int): return A.s(x), n * n
    @property
    @native
    def p(self): return self.v
    @p.setter
    @native
    def p(self, v): self.v = v, self.__y
    @native
    def g(self, xs):
        def one(q, *, u=self.__y): return super(B, self).f(q), u, self.__y, __class__.__name__
        me = lambda: self
        t = [one(x) for x in xs]
        self = t
        return me() is t, t, sorted(xs, key=lambda x: (str(x), self is t))
    @native
    def big(self, n: int):
        self.v = 1
        r = n * 4611686018427387904
        return super().f(r), r
    @native
    def bad(self, a):
        return super().nothing(a)
    @native
    def __eq__(self, o):
        return super().__eq__(o) and 1 <= self.w <= o.w
    __hash__ = None
    @native
    def walk(self, xs):
        for x in xs:
            yield x, super().f(x)
    class In:
        @native
        def m(self, a): return a, self.__class__.__qualname__
def tb(f,*a,**k):
    try: return repr(f(*a,**k))
    except Exception as e: return repr(e), [(t.name, t.lineno) for t in traceback.extract_tb(e.__traceback__) if t.name != 'hook'][1:]          # (that is ours)
for v in [1,"x",None,2**70,0,2.5,(),"abc",-1,True,[1],{},b"",2**62,1j]:
    b=B(v,1,2,w=3,z=9); d=B(v)
    print(b.kw,b.more,b.w,d.kw,d.more,d.w,b.__dict__)
    print(tb(b.f),tb(b.f,v,7),tb(b.f,1,"a"),tb(b.f,y=2),tb(b.f,1,2,3))
    print(tb(B.c,v),tb(b.c,v),tb(B.s,v,3),tb(b.s,v,2**40))
    print(b.p,b.v); b.p=v; print(b.p)
    print(tb(b.g,[1,v]),tb(b.g,5),tb(b.big,1),tb(b.big,4),tb(b.big,v),tb(b.bad,v),b==d,d==b,b==1)
    g=b.walk([v,2]); print(g.__name__,g.__qualname__,list(g),B.In().m(v),tb(B.f,3,1),B.f.__qualname__)
'''

GLOBALS = '''
import sys
import traceback
state = None
count = [0]
total = 0
typed: int = 0
@native
def put(x: object):
    global state, total
    old, state = state, x
    total += 1
    return old, state, total
@native
def lazy():
    global made
    try: return made
    except NameError as e: made = str(e); return made
@native
def drop(x: object):
    global made, mod, Cls, fun, it, rest
    r = made
    del made
    import os.path as mod
    class Cls: pass
    def fun(): return total
    for it in x: pass
    a, *rest = x
    return r, mod is not None, Cls.__name__, fun(), it, rest
@native
def shout(s: object): return later(s), nothing(s)
@native
def three(x: object): return sorted(dir(x))[:2], vars(A(x)), eval("x+1", {"x": 2}), exec("y=1", d := {}), d["y"], __import__("math").pi
@native
def inn(x: object):
    global total
    total = x
    def g():
        global total
        total += 1
        return total
    return g(), total, state
@native
def tp(n: int):
    global typed, total
    typed += n
    total = typed
    return typed
@native
def hide(x: object):
    r = len(x)
    return r
class A:
    def __init__(s,x): s.x=x
    @native
    def m(s, v):
        global state
        state = v
        return state, s.x
def tb(f,*a,**k):
    try: return repr(f(*a,**k))
    except Exception as e: return repr(e), [(t.name, t.lineno) for t in traceback.extract_tb(e.__traceback__) if t.name != 'hook'][1:]
for x in [*range(100)[:93], 1,"ab",[1,2],None,2**70,(3,4,5)]:
    print(tb(put,x),state,total,tb(lazy),tb(lazy),tb(drop,x),tb(shout,x),tb(three,x),tb(inn,x),tb(tp,3),tb(tp,x),typed,A(1).m(x),state,tb(hide,x))
    if x==[1,2]:
        def later(s): return s,"later"
    if x is None:
        def len(x): return "mine"
        def nothing(s): return 7
        def dir(x): return ["d"]
        state="set"; total=total and 2**64
print(tb(lazy))
'''

CASES = '''
import sys, traceback
class P:
    __match_args__=("x","y")
    def __init__(s,x,y): s.x=x; s.y=y
class Loud:
    def __eq__(s,o): log.append(("eq",o if type(o) is not Loud else 0)); return o=="hit"
    def __hash__(s): return 1
class Bad:
    def __eq__(s,o): raise KeyError("bad")
class M:
    A=1; B="b"
log=[]
@native
def one(v: object, n: object):
    match v:
        case [a, 1] if a > n: r = "guard", a
        case [a, *rest] if len(rest) == 3: return a, rest
        case {"k": k, **more}: r = k, more
        case P(1, y=q) | P(q, 1): r = "P", q
        case M.A | M.B: r = "const"
        case str() as t: r = t, "str"
        case (1.5 | None | True) as z: r = "or", z
        case [[p, q], {"d": [_, w]}]: r = p, q, w
        case P(): r = "bare"
        case _: r = "none"
    try: x = a
    except NameError as e: x = str(e)
    return r, x
@native
def loops(xs: object):
    import collections as C
    out = []
    for v in xs:
        match v:
            case []: continue
            case ["stop", *_]: break
            case C.OrderedDict(): out.append("od")
            case dict(d): out.append(sorted(d))
            case int(i) if i % 2:
                match i:
                    case 1: out.append("one")
                    case [_]: out.append("never")
                out.append(i)
            case float(f): out.append(f + 1)
    else: out.append("end")
    return out
@native
def pair(a: object, b: object):
    match a, b:
        case x, [y, *_]: return x, y
        case "u", _: return "u"
        case _, y if (z := y): return z
@native
def merge(a: object, b: object, *c: object, **k: object):
    s = {a, *c} if c else None
    return {**k, "a": a, **b, "z": log.append("z")}, {"q": 1, **{"q": 2}, "w": 3}, s, {*"ab", a}, type(b)(**b), (lambda *x, **y: (x, y))(*c, a, **k, **b)
@native
def kinds(a: object):
    if a: return b"x"
    if a is None: return 2.5
    if a == 0 and type(a) is int: return 7
    return "s"
@native
def cls(v: object):
    def f(c): return c.__class__.__name__, __name__
    class K:
        def g(s): return super().__repr__()[:3]
    return f(v), K().g(), None.__class__, "a".__eq__("a"), (1).__add__(v)
@native
def capt(v: object):
    match v:
        case [m, *n]: return (lambda: (m, n))()
        case m: pass
    def h(): return m
    return h()
def tb(f,*a,**k):
    log.clear()
    try: r = repr(f(*a,**k))
    except Exception as e: r = repr(e), [(t.name, t.lineno) for t in traceback.extract_tb(e.__traceback__) if t.name != 'hook'][1:]
    return r, list(log)
import collections
V=[[5,1],[0,1],[1,2,3,4],(1,2,3,4),"abcd",{"k":1,"m":2},{"m":2},P(1,2),P(2,1),P(3,3),1,"b","zz",1.5,None,True,[[1,2],{"d":(3,4)}],[],b"ab",range(3),2**70,collections.deque([1,1]),{1,2}]
for v in V * 4:
    for n in (2,"s"): print(tb(one,v,n))
    print(tb(pair,v,[1,2]),tb(pair,"u",v),tb(kinds,v),tb(cls,v),tb(capt,v))
    if not isinstance(v, (P, Bad)): print(tb(merge,v,{"a":2,"e":3}),tb(merge,1,v,2,2**70,j=1),tb(merge,2,{},*[v]*2,l=2))
print(tb(one, Bad(), 1)[0][0])               # (Python says the line of the pattern, compiled code that of the match)
print(tb(loops,V),tb(loops,[1,3,2,2.5,{},{"a":1},collections.OrderedDict()]),tb(loops,[1,["stop",2],3]),tb(loops,5), tb(kinds,0), tb(kinds,""))
'''

MIXED = '''
import sys
@native
def a(n: int):
    x = 0
    if n > 1: x = 1.5
    return x, type(x)
@native
def b(n: int):
    x = 1.5
    if n > 1: x = 1
    return x
@native
def c(n: int):
    if n: return 1
    return 2.5
@native
def d(n: int): return [1, 2.5, n], 1 if n else 2.5, {1: 2, 2: 2.5}, [n, "a"], n if n else "z"
@native
def e(xs: object):
    s = 0
    for x in xs: s += x
    return s
@native
def f(xs: list[float]):
    s = 0
    for x in xs: s += x
    return s
@native
def g(n: int):
    r = "a"
    for i in range(n): r = i if i % 2 else (r, i) if i % 3 else [r] if i % 5 else {r: 1}
    return r
@native
def h(n: int):
    x = None; y = []; z = {}
    for i in range(n):
        if i == 3: x = 5
        if i == 4: x = "s"; y = (1, 2); z = {1}
        y = y or None
    return x, y, z
for k in range(120): print(a(k),b(k),c(k),d(k),g(k),h(k))
print(e([1,2]),e([1.5,2]),f([]),f([1.0]),e([]))
@native
def p(n: int):
    a = [1]; a.append("x"); a[0] = 2.5
    d = {}; d["a"] = 1; d[2] = "b"
    q = {}; q[1] = 1; q[1] = None
    s = set(); s.add(1); s.add("b"); s.add((1, 2))
    e = []; f = {}
    z = [None, None]; z[0] = n
    w = [{1: 2}, ["a"]]; w.append(w[0])
    m = {"a": 1}.setdefault("b", 7)
    l = [1.5]; l.append(n); l.append(2**70)
    k = [[]]; k[0].append(1)
    if n: a = (1, 2)
    return a, d, q, sorted(map(str, s)), e, f, len(e), z, w, m, l, k
print(p(0), p(3))
'''

CAUGHT = '''
import sys, traceback
log=[]
class J:
    def join(s, g): return type(g).__name__, list(g)
class S(str):
    def join(s, g): return type(g).__name__, list(g)
class Ex(Exception):
    def __del__(s): log.append("gone")
@native
def a(n: object):
    e = "before"
    out = []
    try:
        if n: raise Ex(n)
    except KeyError as e: out.append("no")
    except Ex as e:
        out.append(repr(e)); log.append("in")
        if n == 2: e = 5
        if n == 3: del e
        if n == 4: return e.args, out
        if n == 5: raise ValueError(n)
        if n == 6: raise
    log.append("after")
    try: out.append(e)
    except NameError as x: out.append(str(x))
    return out
@native
def b(n: object):
    for i in range(3):
        try: int(n)
        except (ValueError, TypeError) as e:
            f = lambda: type(e).__name__
            r = f()
            try: 1 / 0
            except ZeroDivisionError as e: r += str(e)
            if i == 1: break
            continue
        r = "ok"
    try: f()
    except Exception as e: return r, str(e)
    return r
@native
def c(sep: object, xs: object):
    log.append("x")
    return sep.join(str(x) for x in xs if x)
@native
def d(sep: bytes, xs: object): return sep.join(x for x in xs)
@native
def g(x: object): return x in globals(), len(globals()) > 5, -len(str(x)), [(-len(str(i)), i) for i in range(3)]
def tb(f,*a,**k):
    log.clear()
    try: r = repr(f(*a,**k))
    except Exception as e: r = repr(e), repr(e.__context__), [(t.name, t.lineno) for t in traceback.extract_tb(e.__traceback__) if t.name != 'hook'][1:]
    return r, list(log)
for n in [*range(8), "x", None, "7", 2**70]*8: print(tb(a,n), tb(b,n), tb(g,n))
for s in ["-", b"-", J(), S("+"), None, 5, "é"]:
    for xs in ([1,2,0,3], "ab", 5, [b"x", b"y"], ["a", None], []): print(tb(c,s,xs), tb(d,s if type(s) is bytes else b"/",xs))
print(tb(g,"a"), tb(g,"zz"))
'''

ESCAPES = '''
import sys, copy
def T(x):
    """types all the way down"""
    t = type(x).__name__ if type(x).__module__ == "builtins" else str(type(x))
    if isinstance(x, dict) or "ict" in t: return t, [(T(k), T(v)) for k, v in x.items()]
    if isinstance(x, (list, tuple, set, frozenset)) or t not in ("int","float","str","bool","NoneType","bytes") and hasattr(x,"__iter__"): return t, [T(i) for i in x]
    return t, x
class K:
    pass
KEEP = []
@native
def ret(n):
    xs = []
    for i in range(3): xs.append(i)
    return xs
@native
def ret2(n: int):
    d = {}
    for i in range(n): d[i] = i * 2
    return d, [i for i in range(n)], {i for i in range(n)}, [1.5] * n
@native
def lit(n: int): return [n, n + 1]
@native
def lits(n: int): return ["a"] * n, {"a": n}, {n}, (n, [n])
@native
def arg(n: int):
    xs = [n]; xs.append(2)
    return T(xs)
@native
def ty(n: int):
    xs = [n]; d = {n: 1}; s = {n}
    return type(xs) is list, isinstance(xs, list), type(d) is dict, type(s) is set, xs.__class__, isinstance(d, dict)
@native
def store(n: int, k: object):
    xs = [n]; k.xs = xs; k.d = {n: n}
    xs.append(5)
    return k.xs is xs
@native
def keep(n: int):
    xs = [n]; KEEP.append(xs); xs.append(7)
    return len(KEEP)
@native
def inside(n: int):
    xs = [n]; a = [xs, "x", None]; d = {"a": xs, "b": 1}; t = (xs, 1, "s")
    xs.append(9)
    return a, d, t
@native
def param(xs, n: int):
    ys = xs + [n]
    zs = [n] + xs
    return ys, zs
@native
def callee(x): return T(x)
@native
def caller(n: int):
    xs = [n]
    return callee(xs), callee({n: n}), callee([[n]])
@native
def closure(n: int):
    xs = [n]
    f = lambda: xs
    xs.append(1)
    return f() is xs, T(f())
@native
def gen(n: int):
    for i in range(n): yield [i]
@native
def gx(n: int):
    xs = [n]
    yield xs
    yield T(xs)
@native
def tupl(n: int):
    a, b = [n], [n, 1]
    b[0] = 3
    return a, b
@native
def glob(n: int):
    global G
    G = [n]
    return T(G)
@native
def exc(n: int): raise ValueError([n])
@native
def fstr(n: int):
    xs = [n]; return f"{xs}", str(xs), repr(xs), "%s" % xs, "{}".format(xs), str([xs])
@native
def cond(n: int): return [n] if n > 1 else None
@native
def nested(n: int):
    g = [[0] * n for _ in range(n)]
    g[0][1] = 5
    return g
@native
def copyit(n: int):
    xs = [n]; return copy.copy(xs), sorted(xs), list(xs), xs[:], xs * 2, xs + xs, list(range(n)), dict.fromkeys(xs)
@native
def comb(n: int):
    xs = [n]; ys = xs; ys.append(1)
    return xs, ys, xs is ys
@native
def decl(n: int) -> int:
    xs: list = [n]
    KEEP.append(xs)
    return len(xs)
def tb(f,*a):
    try: return T(f(*a))
    except Exception as e: return type(e), T(e.args)
for n in (3, 1, 2):
    k = K()
    for f, a in [(ret,()),(ret2,()),(lit,()),(lits,()),(arg,()),(ty,()),(keep,()),(inside,()),(caller,()),(closure,()),(tupl,()),(glob,()),(exc,()),(fstr,()),(cond,()),(nested,()),(copyit,()),(comb,()),(decl,())]:
        print(f.__name__, tb(f,n,*a))
    print(tb(store,n,k), T(k.xs), T(k.d)); print(tb(param,[1],n)); print(tb(param,["a"],n)); print([T(x) for x in gen(n)], [T(x) for x in gx(n)])
print(T(KEEP), T(G))
'''

UNTYPED = '''
import sys, functools
def tb(f,*a,**k):
    try: return repr(f(*a,**k))
    except Exception as e: return repr(e)
D=[1]
@native
def a(x, y=2, *r, k=3, **o): return x, y, r, k, o
@native
def b(x, /, y=D, *, z: int = 4): return x, y, z
@native
def c(x, y): return x * y + 1
@native
def d(n):
    if n < 2: return n
    return d(n - 1) + d(n - 2)
@native
def e(n: int, x): return [n + x, c(n, x), c(x, n)]
@native
def f(x, xs=None):
    if xs is None: xs = []
    xs.append(x); return xs
@native
def g(x):
    for i in x: yield i, c(i, 2)
@native
def h(x, y: str) -> str: return x + y
@native
class P:
    v: int
    def __init__(self, v: int): self.v = v
    def m(self, x): return self.v * x
    @staticmethod
    def s(x, y): return x, y
    @classmethod
    def c(cls, x): return cls.__name__, x
@functools.lru_cache
@native
def l(x): return [x]
V=[1,"a",2.5,None,2**70,[1],-3,True]
for x in V:
    print(tb(a,x),tb(a,x,1,2,3,k=9,z=1),tb(a),tb(b,x),tb(b,x=x),tb(b,x,y=x),tb(b,x,z=x),tb(b,1,2,3),tb(f,x),tb(f,x,[0]),tb(l,x))
    for y in V: print(tb(c,x,y),tb(e,x,y),tb(h,x,y),tb(lambda q:list(g(q)),[x,y]),tb(P(3).m,x),tb(P.s,x,y),tb(P.c,y), tb(P(3).m,2**63))
print([tb(d,n) for n in (5,20,2.5,"a")])
'''

WRAPPED = '''
import sys, functools, contextlib, traceback
def deco(f):
    @functools.wraps(f)
    def w(*a, **k): return ("w", f(*a, **k))
    return w
@functools.lru_cache(maxsize=None)
@native
def fib(n): return n if n < 2 else fib(n-1) + fib(n-2)
@contextlib.contextmanager
@native
def cm(x):
    print("in", x)
    try: yield x * 2
    except ValueError as e: print("caught", e)
    finally: print("out")
@deco
@native
def g(x, y=[1], *, z=(2,)): return x, y, z, g.__name__
@native
def h(x): return "first", x
old = h
@native
def h(x): return "second", old(x)
@deco
@native
def bad(x): return x.nothing
@functools.singledispatch
@native
def sd(x): return "any", x
@sd.register
@native
def _(x: int): return "int", x + 1
@sd.register
@native
def _(x: str): return "str", x + "1"
print(fib(200), fib.cache_info())
for e in (None, ValueError(3), KeyError(1)):
    try:
        with cm(4) as q:
            print(q)
            if e: raise e
    except KeyError as x: print(repr(x))
print(g(1), g(1,2,z=3), h(5), old(5), sd(1), sd("a"), sd(2.5), sd(2**70))
g(1)[1][1].append(9); print(g(1))
try: bad(3)
except AttributeError as e: print([(t.name,t.lineno) for t in traceback.extract_tb(e.__traceback__)], e)
'''

RESULTS = '''
import sys
def T(x):
    t = type(x).__name__
    if isinstance(x, dict) or "ict" in t: return t, [(T(k), T(v)) for k, v in x.items()]
    if t not in ("int","float","str","bool","NoneType","bytes") and hasattr(x,"__iter__"): return t, [T(i) for i in x]
    return t, x
@native
def r1(n: int) -> list[int]: return [n, 1]
@native
def r2(n: int) -> dict[int, float]: return {n: 1.5, 1: 2.0, -5: 3.5}
@native
def r3(n: int) -> list[list[float]]: return [[0.0] * n for i in range(n)]
@native
def r4(n: int) -> tuple[list[int], dict[str, int], int]: return [n], {"b": n, "a": 1}, n
@native
def r5(n: int) -> list[int] | None: return [n] if n > 2 else None
@native
def r6(xs: list[int]) -> list[int]: xs.append(1); return xs
@native
def r7(n: int) -> dict[str, list[int]]: return {"x": [n], "y": []}
@native
def r8(n: int) -> list[tuple[int, list[int]]]: return [(i, [i]) for i in range(n)]
@native
def r9(n: int) -> list[bool]: return [i > 1 for i in range(n)]
@native
def r10(n: int) -> list[int]:
    try: return r1(n)
    finally: n = 3
@native
def r11(n: int) -> list[list[int]]:
    a = [n]; return [a, [n]]
for n in (0,1,3,4):
    for f in (r1,r2,r3,r4,r5,r7,r8,r9,r10,r11): print(f.__name__, T(f(n)))
l=[5]; print(r6(l) is l, l)
x=r1(3); x.append("a"); x.append(2**70); print(x, r1(3)); d=r2(4); d["q"]=None; print(d, isinstance(d,dict))
'''

SAME = '''
import sys
OTHER = "".join(["==SUP", "PRESS=="]); sys.intern(OTHER)
S1 = "==SUPPRESS=="
S2 = "a b c"
class K:
    X = "x y z"
@native
def a(x): return x is S1, x is S2, x == S1, x is OTHER
@native
def b(x=S1, *, y=S2): return x is S1, y is S2, (x, y)
@native
def c(): return b(), S1, S2, K.X
@native
def d(x: str = S1) -> bool: return x is S1
for q in (S1,S2,OTHER,"q",None): print(a(q))
print(b(), c()[0], c()[1] is S1, c()[2] is S2, c()[3] is K.X, d(), d(S2), b(S1) , len({id(S1), id(c()[1])}))
for n in range(20): print(n)
'''

FORMS = '''
import sys
K=[]
def T(x):
    t = type(x).__name__
    if t in ("dict",) or "ict" in t: return t, [(T(k), T(v)) for k, v in x.items()]
    if t not in ("int","float","str","bool","NoneType","bytes") and hasattr(x,"__iter__"): return t, [T(i) for i in x]
    return t, x
def f0(): return
forms = {
 "a": "[len(s) for s in ss]", "b": "[n] + [1]", "c": "sorted([n, 1])", "d": "list(range(n))", "e": "[0] * n", "f": "[n, 2][:1]", "g": "{len(s): n for s in ss}", "h": "dict([(1, n)])",
 "i": "[[n] * 2 for _ in range(2)]", "j": "[n] if n else [2.5]", "k": "list(map(len, ss))", "l": "[n].copy()", "m": "[*range(n)]", "n": "([n], {n: 1.5})", "o": "{'a': [n], 'b': 2}", "p": "[x for x in [1, 2, n] if x]",
 "q": "list([n])", "r": "[(i, [i]) for i in range(n)]", "s": "dict.fromkeys([n], 1)", "t": "[1.5, n][::-1]", "u": "list(enumerate([n]))", "v": "[ord(c) for c in 'abc']", "w": "list({n})", "x": "[bool(n), True]", "y": "[n] or [1]", "z": "[1, 2, 3]", "A": "sorted(len(s) for s in ss)", "B": "list(len(s) * 1.5 for s in ss)", "C": "set(len(s) for s in ss)", "D": "sorted(map(len, ss), reverse=True)", "E": "sorted((len(s) for s in ss), key=lambda x: -x)"}
src = ""
for k, x in forms.items():
    src += f"@native\\ndef r_{k}(n: int, ss):\\n    return {x}\\n@native\\ndef v_{k}(n: int, ss):\\n    r = {x}\\n    K.append(r)\\n    return r\\n@native\\ndef w_{k}(n: int, ss):\\n    for i in range(2):\\n        r = {x}\\n        if i: break\\n    r2 = r\\n    return (r2, r)\\n"
import os
p = __file__ + "_forms.py"; open(p, "w").write(src)
exec(compile(src, p, "exec"))
for k in forms:
    for w in "rvw":
        for n in (1, 3): print(w, k, T(globals()[f"{w}_{k}"](n, ["a", "bcd"])))
print(T(K))
'''

BUILTINS = r'''
import sys, builtins, io
from unittest import mock
@native
def a(p): return open(p)
@native
def b(x): return abs(x), len(x) if type(x) is str else None, max(x, x), [ord(c) for c in "ab"]
@native
def c(x):
    print("one", x); x(); print("two"); return sorted([3, 1]), input
@native
def d(x: int, f) -> int:
    s = 0
    for i in range(5):
        s += abs(i - 3) * 10
        if i == 2: f()
    return s
@native
def e(x): return isinstance(x, int), repr(x), str(x), int("5"), sum([1, 2]), min(3, 4), round(2.5), any([0]), list("ab"), dict(a=1), zip([1],[2])
def tb(f, *a):
    try: r = f(*a)
    except Exception as e: r = e
    return repr(r)
def go():
    print(tb(a, "/nonexistent"), tb(b, -3), tb(b, "xy"), tb(e, 5)[:90])
go()
with mock.patch("builtins.open", lambda p: ("fake", p)): go()
go()
for name in ("abs", "len", "max", "ord", "isinstance", "repr", "str", "sum", "min", "round", "any", "list", "dict", "zip", "sorted"):
    old = getattr(builtins, name)
    f = a.func if hasattr(a, "func") else a
    def fake(*a, **k): return "fake " + name
    rs = []
    try:
        setattr(builtins, name, fake)
        for q in (b, e):
            try: rs.append(q(-3))
            except Exception as x: rs.append(x)
    finally: setattr(builtins, name, old)
    print(name, rs[0] if type(rs[0]) is tuple else rs[0].__class__, rs[1][:10] if type(rs[1]) is tuple else rs[1].__class__)
keep = builtins.abs
print(d(1, lambda: setattr(builtins, "abs", lambda x: 1000)), builtins.abs(5)); builtins.abs = keep; print(d(1, id.__class__ and (lambda: 0)))
out = []
def swap(): builtins.print = lambda *a: out.append(a)
real = print
r = c(swap); builtins.print = real; print(out, r[0], r[1] is input)
go()

'''

ATTRIBUTES = r'''
import inspect, functools, pickle, copy, types, typing, weakref, sys
@native
def f(a, b: int = 2, *c, d=3, **e) -> str:
    "doc"
    return (a, b, d)
def show(n, x):
    try: r=x(f)
    except Exception as e: r=repr(e)
    print(n, "|", r)
import re
S=lambda x: re.sub("0x[0-9a-f]+","",repr(x))
show("dict", lambda x: x.__dict__)
for n in dir(f): show(n, lambda x: "callable" if callable(getattr(x,n)) and n!="__type_params__" else S(getattr(x,n))[:300] if n not in ("__globals__","__builtins__") else 0)
for n in ("signature","getdoc","isfunction","isroutine","iscode","getsource","getmodule","getfile","isgeneratorfunction","iscoroutinefunction","getfullargspec","ismethod","unwrap","isbuiltin","ismethoddescriptor","isdatadescriptor","ismemberdescriptor"): show("inspect."+n, lambda x: S(getattr(inspect,n)(x)))
show("isinstance", lambda x: isinstance(x, types.FunctionType)); show("hints", typing.get_type_hints)
show("pickle", lambda x: pickle.loads(pickle.dumps(x)) is x); show("copy", lambda x: copy.copy(x) is x); show("deepcopy", lambda x: copy.deepcopy(x) is x)
show("weak", lambda x: weakref.ref(x)() is x); show("repr", S)
show("partial", lambda x: str(inspect.signature(functools.partial(x,1)))); show("wraps", lambda x: functools.wraps(x)(lambda:0).__name__)
show("eq", lambda x: (x==x, hash(x)==hash(x), bool(x), {x: 1}[x]))
class A: m = f
show("bound", lambda x: (S(A().m), A().m.__func__ is x, x.__get__(None,A) is x, S(A().m()), inspect.ismethod(A().m), str(inspect.signature(A().m))))
def setattrs(x): 
    x.foo=1; x.__name__="q"; x.__doc__="z"; x.__defaults__=(5,6); x.__kwdefaults__={"d":9}; r=x.foo,x.__name__,x.__doc__,x.__dict__,vars(x),x(), str(inspect.signature(x)); x.__qualname__="k.l"; x.__module__="mm"
    x.__annotations__={"a":int}; del x.foo
    return r, x.__qualname__, x.__module__, S(x), x.__annotations__, x.__dict__, hasattr(x,"foo"), dir(x)
show("setattrs", setattrs); show("bad", lambda x: setattr(x,"__name__",3)); show("bad2", lambda x: x.nothing)
show("setcode", lambda x: setattr(x,"__code__",(lambda *a, **k: 5).__code__) or x())
'''

NOTHING = '''
class A:
    last = ''
    @native
    def one(self, x):
        if x == "": return self.empty()
        print("one", x)
    @native
    def empty(self):
        if self.last:
            return self.one(self.last)
    @native
    def t(self, f):
        try: return f()
        except ZeroDivisionError: pass
        finally: self.last = "q"
    @native
    def u(self, f):
        try: return f()
        finally: self.last = "q"
def bad(): 1/0
a=A()
print(a.empty()); a.last="z"; print(a.empty(), a.one(""), a.t(int), a.t(bad), a.u(int))
for n in range(20): print(n)
'''

VARIED = '''
import sys, types
LIMIT = 10
NAME = "abc"
RATE = 1.5
ITEMS = [1, 2]
MOD = types
FLAG = True
UNSET = None
@native
def f(x):
    if x > LIMIT: return NAME, x - LIMIT
    return NAME[0], x * RATE, len(ITEMS), MOD.__name__, FLAG and LIMIT
@native
def h(x):
    return UNSET is None, UNSET
@native
def loop(n, change):
    out = []
    for i in range(n):
        if i == n // 2: change()
        out.append((LIMIT, NAME, RATE, FLAG))
    return out
@native
def g(n):
    s = 0
    for i in range(n): s += LIMIT * i
    return s
def step(k):
    G = vars(sys.modules[__name__])
    G['LIMIT'] = [10, 5, 2**70, 2.5, -1][k % 5]
    G['NAME'] = ["abc", "xy", "z"][k % 3]
    G['RATE'] = [1.5, 2, 1j][k % 3]
    G['ITEMS'] = [[1, 2], (3,), "four"][k % 3]
    G['MOD'] = [types, sys][k % 2]
    G['FLAG'] = [True, 0, "yes", None][k % 4]
    G['UNSET'] = [None, 7][k % 2]
for k in range(18):
    step(k); print(k, f(3), f(20), h(1), g(10), loop(4, lambda: step(k + 1)))
del vars(sys.modules[__name__])['LIMIT']
try: print(f(3))
except NameError as e: print(e)
vars(sys.modules[__name__])['LIMIT'] = 3
print(f(3), g(4))
'''

# Functions of the module are replaced for a moment, again and again
SWAPPED = '''\
import sys
@native
def update(name):
    return [name]
@native
def lines(name):
    try:
        return update(name)
    except MemoryError:
        return []
@native
def lines2(name):
    return update(name)
def bad(name): raise MemoryError
def swapped(f):
    global update
    old=update; update=bad
    try: return f("a")
    except MemoryError: return "raised"
    finally: update=old
for i in range(8): print(lines("a"), swapped(lines), lines2("a"), swapped(lines2))

cache = {}
@native
def cached(name):
    e = cache.get(name, None)
    if e is not None:
        return e[1]
    cache[name] = 1, update(name)
    return cache[name][1]
for i in range(8):
    print(cached("a"), swapped(cached))
    cache.clear()
    print(swapped(cached), cached("b"))
'''

# What the interpreter tells about the stack
FRAMES = r'''\
import sys, warnings, inspect, traceback, logging, io, timeit
def stack(k=1):
    out=[]; f=sys._getframe(k)
    while f: out.append((f.f_code.co_name, f.f_lineno, f.f_globals is globals())); f=f.f_back
    return out
G = globals
@native
def a(x):
    y = x + 1
    r = stack()
    return y, r, stack(0)
@native
def b(n):
    if n: return b(n - 1)
    return a(n)
@native
def w(m):
    warnings.warn(m, stacklevel=2)
    warnings.warn(m + "1",
        stacklevel=1)
@native
def gen(n):
    for i in range(n):
        yield i, stack()
@native
def bad(n, k):
    try:
        if n: return bad(n - 1, k)
        return [1, 2][k] / 0
    finally:
        print("end", n, stack())
@native
def keep():
    return sys._getframe(), sys._getframe(0).f_lineno
@native
def g(): return G() is globals()
@native
def l(log): log.warning("hello")
class C:
    @native
    def m(self): return stack()
    @native
    def __del__(self): print("del", stack())
@native
def use():
    c = C()
    r = c.m()
    c = None
    return r
@native
def lam(xs):
    return sorted(xs, key=lambda x: (print(stack()), -x)[1])
@native
def deep(n): return 0 if n == 0 else 1 + deep_(n - 1)
def deep_(n): return deep(n)
print(a(1)); print(b(3))
with warnings.catch_warnings(record=True) as ws:
    warnings.simplefilter("always"); w("x")
print([(str(x.message), x.lineno, x.filename == __file__) for x in ws])
print([x for x in gen(3)])
it = gen(2); print(next(it)); print((lambda: next(it))())
for k in (0, 1, 5):
    try: bad(2, k)
    except Exception as e:
        print(traceback.format_exc()); print([(f.name, f.line, f.colno, f.end_colno) for f in traceback.extract_tb(e.__traceback__)])
f, n = keep(); print(f.f_code.co_name, f.f_lineno, n, f.f_back is None or f.f_back.f_code.co_name, f.f_code is keep.__code__)
print(g())
s = io.StringIO(); h = logging.StreamHandler(s); h.setFormatter(logging.Formatter("%(funcName)s:%(lineno)d %(message)s")); lg = logging.getLogger("q"); lg.addHandler(h); lg.propagate = False
l(lg); print(s.getvalue())
print(use()); print(lam([3, 1, 2]))
print(deep(300))
try: deep(10**6)
except RecursionError as e: print("RecursionError", e)
print(a(5))
for k in (50, 200, 400): print(len(b(k)[1]))
def names(k=1):
    f=sys._getframe(k); o=[]
    while f: o.append((f.f_code.co_name,f.f_lineno)); f=f.f_back
    return o
class A:
    @native
    def __init__(self, container, *args, **kwargs):
        if 'p' in kwargs:
            print(names())
        self.c = container
        self.d = args
class B(A):
    @native
    def __init__(self, c, title=None, description=None, **kwargs):
        if 'p' in kwargs:
            print(names())
        update = kwargs.setdefault
        update('q', 1)
        super_init = super(B, self).__init__
        super_init(description=description, container=c, **kwargs)
        self.title = title
class P:
    @native
    def group(self, *args, **kwargs):
        g = B(self, *args, **kwargs)
        return g
    @native
    def one(self, x):
        return A(self, x, p=2)
@native
def calls(f, x): return f(x)
@native
def called(x):
    print(names())
    return x
@native
def star(*a): return called(*a)
@native
def top(): return P().group("t", p=1)
P().group("a", p=1); P().one(3); calls(called, 1); star(2); top()
'''

# Functions that end without `return`, variables of the module, methods made twice (patterns of uuid.py)
ENDS = '''\
_node = None
_GETTERS = [lambda: None, lambda: 5]
_last = None
RFC = 'x'
@native
def getnode():
    global _node
    if _node is not None:
        return _node
    for getter in _GETTERS + [lambda: 7]:
        try:
            _node = getter()
        except:
            continue
        if (_node is not None) and (0 <= _node < (1 << 48)):
            return _node
    assert False, 'invalid {}'.format(_node)
@native
def seven(ms):
    global _last
    if _last is None or ms > _last:
        a = 1
    else:
        a = 2
        ms = _last + 1
    _last = ms
    return a, ms
class U:
    def __init__(self, i): self.int = i
    @property
    @native
    def variant(self):
        if not self.int & 8: return 'n'
        elif not self.int & 4: return RFC
        else: return 'm'
    @property
    @native
    def version(self):
        # The version bits are only meaningful for RFC UUIDs.
        if self.variant == RFC:
            return int((self.int >> 2) & 0xf)
print(getnode(), _node); print(getnode(), _node)
for k in 5, 6, 6, 3, 9: print(seven(k), _last)
for k in range(16): print(U(k).variant, U(k).version)
_node = None; print(getnode(), _node); _node=None; _last=None
for i in range(3): print(getnode(), _node); _node = None; print(seven(i), _last); _last=None
def make(k):
    class A:
        @native
        def f(self, x): return x + k
        @native
        def g(self): return __class__, k, super().__repr__()[:3]
    return A
A,B=make(1),make(10)
print(A().f(1),B().f(1),A().f(2),B().f(2),[c is t.g(t())[0] for c,t in((A,A),(B,B))],A().g()[1:],B().g()[1:])
C=make(100); print(C().f(1),A().f(1),B().f(1),C().g()[1])
'''

# None where a number is needed
NONES = '''@native
def f(k, op):
    x = None
    if k: x = 3
    y = 5
    if op == 0: return x + y
    if op == 1: return y - x
    if op == 2: return -x
    if op == 3: return x < y
    if op == 4: return 1 < y < x
    if op == 5: return [1, 2, 3][x]
    if op == 6: return x in [3]
    if op == 7: return range(x)
    if op == 8: return abs(x)
    if op == 9: return x * 1.5
    if op == 10: return "ab" * x
    if op == 11: return "ab"[x:]
    if op == 12: return max(x, y)
    if op == 13: return x & y
    if op == 14: return y // x
    if op == 15:
        x += 1
        return x
    return None
@native
def g(n):
    m = None
    if n is None: return n
    if m is not None:
        if n > m: return 1
    return n > 2
def t(h, *a):
    try: return h(*a)
    except Exception as e: return type(e).__name__, str(e)
for op in range(17): print(op, [t(f, k, op) for k in (0, 1)])
print(t(g, 5), t(g, None))
'''

# a tuple display with an index that is not constant
PLACES = '''class P:
    def __init__(self): self.a, self.b, self.c = 1, "x", [2]
    @native
    def __getitem__(self, pos): return (self.a, self.b, self.c)[pos]
@native
def fmt(z):
    return '%d %s' % (1, ('', 'Jan', 'Feb')[z])
@native
def pick(z, a, b): return (a, b, 1)[z]
@native
def pick2(z): return (1, 2, 3)[z], (1.5, 2)[z]
def t(h, *a):
    try: return h(*a)
    except Exception as e: return type(e).__name__, str(e)
p=P()
for z in (0, 1, 2, 3, -1, -4, slice(1, 3), "k", 2**70, True): print(t(p.__getitem__, z), t(fmt, z), t(pick, z, "q", None), t(pick2, z))
'''

# the same with attributes
ITEMS = '''class P:
    def __init__(self): self.a, self.b, self.c = "p", "x", [2]
class Q: pass
@native
def g(s, pos: int): return (s.a, s.b, s.c)[pos]
@native
def h(s, pos): return (s.a, s.b, s.c)[pos]
@native
def g2(s, pos: int): return [s.a, s.b, s.c][pos]
@native
def g3(s, pos: int): return (s.a.upper(), [s.b, s.c])[pos]
def t(f, *a):
    try: return f(*a)
    except Exception as e: return type(e).__name__, str(e)
p=P()
for z in (0,1,True,-1,slice(0,2),None): print(t(g,p,z),t(h,p,z),t(g2,p,z),t(g3,p,z))
'''

# Python takes over in the middle of a statement
MIDDLE = '''log=[]
def note(x): log.append(x); return x
class P:
    def __init__(s): s.a, s.b, s.c = "p", "x", [2]
    def no(s): log.append("no")
@native
def f1(s, k): return (note(s.a), s.no(), note(s.c))[k]
@native
def f2(s, k): return ((s.a, s.b), (s.c, s.a))[0][k]
@native
def f3(s, k): return note((s.a, note(1)))[k] == (s.b, s.no())[k]
@native
def f4(s, k): x, y = (s.a, note(s.b)), (s.c, k + 1); return x, y
@native
def f5(s, k): return [s.a, s.b][k], {"q": s.a, "r": note(s.c)}["q"], (s.a, s.b)[k], k + 1
@native
def f6(s, k): return (s.a, s.b) + (note(s.c), k)[k:]
@native
def f7(s, k): return note(s.a) in (s.a, s.b), (s.b, note(s.a))[k:], k * 2
@native
def f8(s, k):
    for q in (note(s.a), s.b)[k:], (s.c, s.a)[k]: log.append(q)
    return max((s.a, note(s.b))[k], s.b)
def t(f, *a):
    log.clear()
    try: r = f(*a)
    except Exception as e: r = type(e).__name__, str(e)
    return r, list(log)
p=P()
for z in (0,1,True,-1,slice(0,2),None,2**64,"s",1.5):
    for f in (f1,f2,f3,f4,f5,f6,f7,f8): print(f.__name__, z, t(f,p,z))
'''

# functions as values
VALUES = '''@native
def ap(f: Callable[[float], float], x: float) -> float:
    return f(x) + 1.0
@native
def dbl(x: float) -> float: return x * 2
def bad(x): return "no"
def big(x): return 2**70
@native
def go(k: int) -> object:
    f = [dbl, bad, big, len, None, 3][k]
    return ap(f, 1.5)
@native
def two(): return ap(dbl, 2.0)
for k in range(6):
    try: print(go(k))
    except Exception as e: print(type(e).__name__, e)
    try: print(ap([dbl, bad, big, len, None, 3][k], 1.5))
    except Exception as e: print(type(e).__name__, e)
print(two())
@native
def many(fs, x: float):
    out = []
    for f in fs: out.append(f(x))
    return out
for x in (0.5, "a", None):
    try: print(many([dbl, bad, big, str], x))
    except Exception as e: print(type(e).__name__, e)
def twice(f):
    global dbl
    old = dbl; dbl = f
    try: print(two())
    except Exception as e: print(type(e).__name__, e)
    dbl = old
for f in (bad, big, len, dbl, lambda x: 1): twice(f)
'''

# results of another type than announced
ANNOUNCED = '''@native
def a() -> int: pass
@native
def b(k) -> str:
    if k: return "x"
@native
def c(k: int) -> list[int]:
    if k > 1: return [k]
@native
def d(k) -> bool:
    if k: return "no"
    return True
@native
def e(k): return a(), b(k), c(2 if k else 0), d(k)
for k in (0,1):
    for x in (a(),b(k),c(k),c(k+2),d(k),e(k)): print(x)
'''

# the smallest int of 64 bits, which is written as minus a number that is too large, and bytes
LEAST = '''@native
def a(x: int) -> int: return x ^ -9223372036854775808
@native
def b(x: int) -> bool: return x == -9223372036854775808 or -9223372036854775808 < x
@native
def c(xs: list[int]) -> int: return xs[-9223372036854775808]
@native
def d(x): return x + -9223372036854775808
@native
def e(x: int) -> int: return -9223372036854775808 // x
@native
def f(x: int) -> int: return - -9223372036854775808 + x
@native
def g(x): return -9223372036854775809, -9223372036854775808, 9223372036854775808, [-9223372036854775808], x
@native
def h(x: int) -> list[int]: return [1, 2, 3][-9223372036854775808:x]
@native
def i(x: int): return x & - -9223372036854775808, x % - -9223372036854775808, x + - -9223372036854775808, x * -9223372036854775808
@native
def j(b: bytes, c: object): return c in b
@native
def k(xs: list[int]) -> bytes: return bytes(xs)
@native
def l(b: bytes, n: int) -> bool: return n in b
@native
def m(b: bytes, c: bytes) -> tuple[bytes, bool, bytes]: return b + c, b in c, c.join([b, c])
@native
def n(b: bytes, xs: object): return b.join(xs)
@native
def o(xs: list[int]) -> bytes: return b"-".join([bytes([x & 255]) for x in xs if x])
def t(f, *a):
    try: print(f.__name__, f(*a))
    except Exception as e: print(f.__name__, type(e).__name__, e)
for x in (0, 1, -1, 5, -5, 2**63 - 1, -2**63, 2**63):
    for u in (a, b, d, e, f, g, h, i): t(u, x)
t(c, [1])
for x in (b"", b"a", b"abc", 97, 300, -1, "a", None, bytearray(b"b")): t(j, b"abc", x); t(l, b"abc", x); t(m, b"ab", x)
for x in ([], [1], [1, 255], [256], [-1], [2**70], [0, 97, 98]): t(k, x); t(o, x)
for x in ([], [b"a"], [b"a", b"b"], ["a"], [1], None, (b"x", b"y"), (y for y in (b"1", b"2")), [b"a", bytearray(b"c")]): t(n, b", ", x)
'''

PROGRAMS = [("least", LEAST, 0), ("ordinary", BODY, 1), ("chains", CHAINS, 0), ("walrus", WALRUS, 0), ("inner", INNER, 0), ("methods", METHODS, 0), ("globals", GLOBALS, 0), ("cases", CASES, 0), ("mixed", MIXED, 0), ("caught", CAUGHT, 0), ("escapes", ESCAPES, 0), ("untyped", UNTYPED, -3), ("wrapped", WRAPPED, 0), ("results", RESULTS, 0), ("same", SAME, 0), ("forms", FORMS, -90), ("builtins", BUILTINS, 0), ("attributes", ATTRIBUTES, 0), ("nothing", NOTHING, 0), ("varied", VARIED, 0), ("swapped", SWAPPED, 0), ("frames", FRAMES, 0), ("ends", ENDS, 2), ("nones", NONES, 0), ("places", PLACES, 0), ("items", ITEMS, 0), ("middle", MIDDLE, 0), ("values", VALUES, 0), ("announced", ANNOUNCED, 0)]           # (name, text, how many of the functions stay in Python)


def run(title, text, stay):
    root, answers, bad = os.path.dirname(os.path.dirname(os.path.abspath(__file__))), {}, 0
    env = {**os.environ, "PYTHONPATH": root + ":" + os.environ.get("PYTHONPATH", ""), "PYTHONHASHSEED": "0"}
    for name, head in (("python", "native = lambda f: f\n\n"), ("exact", "from fastpy import native\n__fastpy_exact__ = True\n")):
        with tempfile.TemporaryDirectory() as d:
            with open(f"{d}/p.py", "w") as f:
                f.write(head + text + ("" if name == "python" else '\nimport sys\nfrom fastpy import engine\nprint([].__class__.__len__(list(engine.Unit.of(globals()).core)), file=sys.stderr)\nfrom fastpy.core import units\nprint(units.why, [(i.name, i.bad) for i in engine.Unit.of(globals()).fns.values() if i.jf not in engine.Unit.of(globals()).core], file=sys.stderr)\n'))
            r = subprocess.run([sys.executable, f"{d}/p.py"], capture_output=True, text=True, env=env, timeout=300)
        answers[name] = re.sub(r" at 0x\w+", "", r.stdout).replace(d, "")
        if r.returncode or name == "exact" and r.stderr.strip().splitlines()[-2:-1] != [str(text.count("@native") - stay)]:
            bad += 1
            print(title, name, r.returncode, r.stderr[-1500:])
    a, b = (answers[x].splitlines() for x in ("python", "exact"))
    wrong = [(x, y) for x, y in zip(a, b) if x != y]
    for x, y in wrong[:10]:
        print(f"python {x}\nexact  {y}")
    return bad + len(wrong) + (len(a) != len(b) or len(a) < 5), len(a)


def main():
    done = [run(*p) for p in PROGRAMS]
    bad = sum(b for b, _ in done)
    print(f"test_ordinary: {'FAILED' if bad else 'all passed'}, {sum(n for _, n in done)} answers")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
