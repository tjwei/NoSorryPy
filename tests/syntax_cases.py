"""Programs for test_syntax.py: every case_* function is run compiled and interpreted, and the results are compared."""
import asyncio
import functools
import sys

from typing import Optional
from fastpy import jit, native

LOG = []


def log(x):
    LOG.append(x)
    return x


# ------------------------------------------------------------ parameters
@native
def va(a: int, *rest: int) -> int:
    t = a
    for x in rest:
        t += x * 2
    return t


@native
def va_obj(*args):
    return args, len(args)


@native
def kwo(a: int, *, b: int = 5, c: float = 1.5) -> float:
    return a * b + c


@native
def kwreq(a, *, need):
    return a, need


@native
def posonly(a: int, b: int = 3, /, c: int = 4) -> int:
    return a * 100 + b * 10 + c


@native
def kwargs_(a, **kw):
    return a, sorted(kw.items()), len(kw)


@native
def everything(a, b=2, /, c=3, *args, d=4, e, **kw):
    return a, b, c, args, d, e, sorted(kw.items())


@native
def passes_on(*args, **kw):
    return everything(*args, **kw)


@native
def pos_kw_same(a, /, **kw):
    return a, kw


@native
def call_all(n: int):
    r = [va(n), va(n, 1), va(n, 1, 2, 3), kwo(n), kwo(n, b=7), kwo(n, c=0.5, b=2), posonly(n), posonly(n, 1), posonly(n, 1, c=9), kwargs_(n), kwargs_(n, x=1, y=n)]
    r.append(everything(1, e=5))
    r.append(everything(1, 2, 3, 4, 5, e=6, z=7))
    r.append(everything(1, c=8, e=6, a=9))
    t = (n, n + 1)
    r.append(va(*t))
    xs = [1, 2, 3]
    r.append(va(*xs, *t))
    d = {"e": 1, "q": 2}
    r.append(everything(0, **d))
    r.append(everything(0, d=10, **d, w=3))
    r.append(passes_on(1, 2, 3, 4, e=5, f=6))
    r.append(pos_kw_same(1, a=2))
    return r


def case_params():
    r = [va(1), va(1, 2, 3), va_obj(), va_obj(1, "x"), kwo(2), kwo(2, b=3), kwo(a=4, c=2.5), kwreq(1, need=2), posonly(1), posonly(1, 2, 3), posonly(1, c=7), kwargs_(1), kwargs_(1, z=2, y=3),
         everything(1, e=2), everything(1, 2, 3, 4, 5, d=6, e=7, f=8), everything(1, e=2, a=3), passes_on(1, e=2), pos_kw_same(1, a=2)]
    return r + call_all(3) + call_all(4)


def case_param_errors():
    r = []
    for f, a, k in [(va, (), {}), (kwreq, (1,), {}), (kwreq, (1, 2), {}), (kwo, (1,), {"zz": 1}), (posonly, (), {"a": 1}), (kwo, (1,), {"a": 1}), (everything, (1,), {}), (lambdas(1)[0], (), {}), (lambdas(1)[0], (1, 2), {})]:
        try:
            r.append(f(*a, **k))
        except TypeError as e:
            r.append("TypeError")
    return r


@native
def bad_star(x):
    return va_obj(*x)


@native
def bad_dstar(x):
    return kwargs_(1, **x)


def case_star_errors():
    r = []
    for f, x in [(bad_star, 5), (bad_dstar, 5), (bad_dstar, {1: 2}), (bad_dstar, {"a": 2}), (bad_star, "ab"), (bad_star, {1: 2})]:
        try:
            r.append(f(x))
        except TypeError:
            r.append("TypeError")
    return r


# ------------------------------------------------------------ nested functions
@native
def helper(n: int) -> int:
    total = 0

    def add(k: int):
        nonlocal total
        total += k
    for i in range(n):
        add(i)
    return total


@native
def by_value(n: int) -> int:
    scale = n * 3

    def f(x: int, y: int = 2) -> int:
        return x * scale + y
    return f(1) + f(2, 5) + f(y=1, x=7)


@native
def recursive(n: int) -> int:
    memo = {}

    def fib(k: int) -> int:
        if k < 2:
            return k
        if k in memo:
            return memo[k]
        r = fib(k - 1) + fib(k - 2)
        memo[k] = r
        return r
    return fib(n)


@native
def mutual(n: int) -> bool:
    def even(k: int) -> bool:
        return True if k == 0 else odd(k - 1)

    def odd(k: int) -> bool:
        return False if k == 0 else even(k - 1)
    return even(n)


@native
def queens(n: int) -> int:
    cols = [0] * n
    count = 0

    def ok(r: int, c: int) -> bool:
        for i in range(r):
            if cols[i] == c or abs(cols[i] - c) == r - i:
                return False
        return True

    def place(r: int):
        nonlocal count
        if r == n:
            count += 1
            return
        for c in range(n):
            if ok(r, c):
                cols[r] = c
                place(r + 1)
    place(0)
    return count


@native
def make_counter(start: int):
    n = start

    def inc(by: int = 1):
        nonlocal n
        n += by
        return n

    def get():
        return n
    return inc, get


@native
def make_adder(k):
    return lambda x: x + k


@native
def late_binding():
    fs = []
    for i in range(4):
        fs.append(lambda: i)
    gs = [lambda j=i: j * 10 for i in range(4)]
    hs = [lambda: i * 100 for i in range(3)]
    return [f() for f in fs], [g() for g in gs], [h() for h in hs], i


@native
def lambdas(k: int):
    f = lambda x: x * k
    g = lambda *a, **kw: (a, kw, k)
    h = lambda x, *, y=k: (x, y)
    return f, g, h, f(3), g(1, 2, z=3), h(1), h(1, y=2)


@native
def self_ref(n):
    def outer(m):
        def inner(z):
            return outer(z - 1) + 1 if z > 0 else m
        return inner(m)
    return outer(n)


@native
def shadow(x):
    def f(y):
        x = y * 2

        def g():
            return x + y
        return g()

    def h(x):
        return x + 1
    return f(x), h(x + 5), x


@native
def three_levels(a: int):
    b = a + 1

    def one():
        c = b + 1

        def two():
            nonlocal b, c
            b += 10
            c += 100
            return a, b, c
        two()
        return two(), c
    return one(), b


def deco(tag):
    def d(f):
        @functools.wraps(f)
        def w(*a, **k):
            return (tag, f(*a, **k))
        return w
    return d


@native
def decorated(n):
    @deco("A")
    @deco("B")
    def f(x, y=1):
        """doc"""
        return x + y + n
    return f(1), f(2, y=3), f.__name__, f.__doc__


@native
def native_deco(f, *extra):
    @functools.wraps(f)
    def w(*a, **k):
        return f(*a, *extra, **k)
    return w


@native_deco
def decorated_plain(a, b=2, *c):
    """hello"""
    return a, b, c


@native
def unbound(flag):
    if flag:
        x = 1

    def f():
        return x
    try:
        return f()
    except NameError:
        return "unbound"


@native
def rebinding(xs: list[int]):
    best = -1

    def look(ys: list[int]):
        nonlocal best
        for y in ys:
            if y > best:
                best = y
    look(xs)
    look(xs[::-1])
    return best


@native
def keyed(names, k: int):
    words = sorted(names, key=lambda w: (len(w), w[::-1]))
    d = {w: i * k for i, w in enumerate(words)}
    m = max(names, key=lambda w: d[w])
    names = list(names)
    names.sort(key=lambda w: -d[w])
    return words, m, names, list(map(lambda w: d[w] + k, names)), list(filter(lambda w: d[w] > k, names))


@native
def types_shared():
    s, f, o, t, b = "a", 1.5, None, (1, 2.5), False

    def change(i: int):
        nonlocal s, f, o, t, b
        s += "b"
        f *= 2
        o = [i]
        t = (i, f)
        b = not b
    change(1)
    change(2)
    return s, f, o, t, b


@jit
def bigs(n):
    x = 1

    def mul(k):
        nonlocal x
        x *= k
    for i in range(1, n):
        mul(i)
    return x


def case_nested():
    r = [helper(10), by_value(4), recursive(50), mutual(10), mutual(7), queens(6), self_ref(3), shadow(4), three_levels(1), decorated(5), unbound(True), unbound(False), rebinding([3, 9, 2]),
         keyed(["pear", "fig", "apple", "kiwi"], 3), types_shared(), bigs(30), late_binding()]
    inc, get = make_counter(5)
    inc2, get2 = make_counter(100)
    r += [inc(), inc(3), get(), inc2(by=2), get2(), get()]
    a = make_adder(2.5)
    r += [a(1), make_adder("x")("y"), make_adder(10**30)(1)]
    f, g, h, *rest = lambdas(7)
    r += [f("ab"), f(3), g(), g(1, q=2), h(5), h(5, y=6), rest]
    r += [decorated_plain(1), decorated_plain(1, 3, 4, 5), decorated_plain.__name__, decorated_plain.__doc__, inc.__name__, inc.__qualname__, f.__name__, make_counter(1)[0].__defaults__]
    return r


class Acc:
    def __init__(self):
        self.v = 1

    @native
    def run(self, n: int):
        def step(k: int):
            self.v += k
            return self.v
        return [step(i) for i in range(n)], (lambda: self.v)()


def case_method_closure():
    return Acc().run(4)


# ------------------------------------------------------------ generator expressions
@native
def genexps(n: int):
    k = 3
    g = (x * k for x in range(n) if x % 2)
    k = 5                                              # seen by the generator: it runs later
    a = list(g)
    xs = [4, 5, 6]
    h = (x + y for x in xs for y in range(x - 3))
    first = next(h)
    pairs = dict((c, i) for i, c in enumerate("abc"))
    s = sum((x for x in xs), 10)
    m = max((x for x in xs if x > 100), default=-1)
    z = sorted((x for x in xs), reverse=True)
    e = list(zip((i for i in range(3)), "xyz"))
    w = [y for x in xs if (y := x * 2) > 8]
    return a, first, list(h), pairs, s, m, z, e, w, y, any(x > 5 for x in xs), ",".join(str(x) for x in xs)


@native
def comp_closure():
    fs = {k: (lambda v: v * k) for k in range(3)}
    gs = [(lambda: (a, b)) for a in range(2) for b in "xy"]
    t = 0
    q = [f(10) for f in fs.values()]
    last = [(lambda: (t := x))() for x in range(3)]
    return q, [g() for g in gs], t, last


def case_genexps():
    return genexps(8), comp_closure()


# ------------------------------------------------------------ match
class Pt:
    __match_args__ = ("x", "y")

    def __init__(self, x, y):
        self.x, self.y = x, y


@native
class NPt:
    __match_args__ = ("x", "y")
    x: int
    y: int


@native
class Num:
    __match_args__ = ("v",)
    v: int


@native
class Add:
    __match_args__ = ("l", "r")
    l: object
    r: object


@native
class Mul:
    __match_args__ = ("l", "r")
    l: object
    r: object


@native
def ev(e) -> int:
    match e:
        case Num(v):
            return v
        case Add(Num(0), r) | Add(r, Num(0)):
            return ev(r)
        case Add(l, r):
            return ev(l) + ev(r)
        case Mul(l=a, r=b):
            return ev(a) * ev(b)
        case _:
            raise TypeError(e)


@native
def kind(x):
    match x:
        case 0:
            return "zero"
        case -1 | 1:
            return "unit"
        case "a" | "b" as s:
            return "ab", s
        case None | True | False:
            return "single", x
        case int(n) if n > 100:
            return "big", n
        case int() | float():
            return "number", x
        case str(s):
            return "str", s
        case []:
            return "empty"
        case [a]:
            return "one", a
        case [1, *rest]:
            return "starts with 1", rest
        case (a, (b, c)):
            return "nested", a, b, c
        case [a, *mid, z] if a == z:
            return "same ends", mid
        case [_, _, *_]:
            return "two or more"
        case {"op": "add", "args": [a, b]}:
            return "add", a, b
        case {"k": v, **rest}:
            return "k", v, rest
        case {}:
            return "dict"
        case Pt(x=0, y=0):
            return "origin"
        case Pt(0, y) | Pt(y, 0):
            return "axis", y
        case Pt(x, y):
            return "pt", x, y
        case NPt(x, 7):
            return "npt7", x
        case NPt(x=x) if x > 3:
            return "npt>3", x
        case sys.maxsize:
            return "never"
        case _:
            return "other"


@native
def match_int(n: int) -> int:
    t = 0
    for i in range(n):
        match i % 5:
            case 0:
                t += 1
            case 1 | 2:
                t += 10
                continue
            case k if k == 3:
                t += k
            case _:
                if i > 20:
                    break
        t += 1000
    return t


@native
def match_tuple(p: tuple[int, int]):
    match p:
        case (0, 0):
            return "o"
        case (0, y):
            return y
        case (x, y) if x == y:
            return x * 2
        case (x, _):
            return -x


@native
def no_match(x):
    r = "start"
    match x:
        case [a, b]:
            r = a
        case {"q": q}:
            r = q
    return r


def case_match():
    r = [kind(x) for x in (0, 1, -1, 0.0, "a", "b", "c", None, True, False, 5, 500, 2.5, [], [9], (9,), [1, 2, 3], [5, [6, 7]], [4, 5, 6, 4], [4, 5, 6], {"op": "add", "args": (1, 2)}, {"k": 1, "z": 2}, {"zz": 1}, {},
                           Pt(0, 0), Pt(0, 5), Pt(6, 0), Pt(1, 2), NPt(1, 7), NPt(9, 8), NPt(1, 8), {1}, b"ab", 10**30, range(2), "xy")]
    e = Add(Mul(Num(3), Num(4)), Add(Num(0), Num(5)))
    r += [ev(e), match_int(30), [match_tuple(p) for p in ((0, 0), (0, 4), (3, 3), (5, 1))], no_match([1, 2]), no_match({"q": 7}), no_match(3)]
    try:
        ev(3)
    except TypeError as x:
        r.append(str(x))
    return r


# ------------------------------------------------------------ yield inside expressions
@native
def echo():
    got = []
    x = 1 + (yield 1) * 2
    got.append(x)
    got.append((yield 2) + (yield 3))
    y = [(yield 4), log("mid"), (yield 5)]
    got.append(y)
    if (yield 6) > 3 and (yield 7):
        got.append("both")
    z = (yield 8) if (yield 9) else (yield 10)
    got.append(z)
    n = 5
    n += yield 11
    d = {}
    d[(yield 12)] = yield 13
    got.append((n, d))
    while (v := (yield 14)) < 3:
        got.append(v)
    for q in (yield 15):
        got.append(q)
    got.append(f"{(yield 16)}!")
    log((yield 17))
    got.append(1 < (yield 18) < (yield 19))
    return got, (yield 20)


@native
def sub(n: int):
    r = yield n
    for i in range(n):
        yield i
    return r, n


def pysub():
    a = yield "p"
    return a


@native
def delegate():
    a = yield from sub(2)
    b = [(yield from pysub()), 1]
    c = yield from [7, 8]
    return a, b, c


def drive(g, send):
    out = []
    try:
        x = next(g)
        for s in send:
            out.append(x)
            x = g.send(s)
        out.append(x)
        while True:
            out.append(next(g))
    except StopIteration as e:
        out.append(("ret", e.value))
    except Exception as e:
        out.append((type(e).__name__, str(e)))
    return out


def case_yield():
    LOG.clear()
    r = [drive(echo(), [10, 1, 2, "p", "q", 5, 1, 0, "else", 6, "val", "key", 1, 2, 9, [1, 2], "f", "logged", 5, 9, "last"]), drive(echo(), [10, 1, 2, "p", "q", 1, 1, "then", 6, "val", "key", 9, [], "f", "logged", 0, "last"]),
         drive(delegate(), ["s", None, None, "t"]), list(LOG)]
    return r


@native
def capturing_gen(n: int):
    def each(k: int):
        nonlocal n
        for i in range(k):
            n += 1
            yield i * n
    r = []
    for v in each(3):
        r.append(v)
    g = each(2)
    n = 100
    r.append(list(g))
    return r, n


def case_capturing_gen():
    return capturing_gen(5)


# ------------------------------------------------------------ the rest
@native
def stars(xs, n: int):
    a, *b = xs
    *c, d = xs
    e, *f, g = xs
    (h, *i), j = [xs, n]
    k = [0, *xs, *"ab", n]
    m = (*xs, 1)
    o = {*xs, 5}
    p = {"x": 1, **{"y": 2, "x": 3}, "z": n}
    for q, *r in [(1, 2, 3), (4,)]:
        k.append((q, r))
    return a, b, c, d, e, f, g, h, i, j, k, m, sorted(o, key=str), p


@native
def raises(k: int):
    try:
        try:
            raise KeyError("a")
        except KeyError as e:
            if k == 0:
                raise ValueError("b") from e
            elif k == 1:
                raise ValueError("b") from None
            elif k == 2:
                raise ValueError from TypeError
            raise RuntimeError("c") from TypeError("d")
    except Exception as x:
        return type(x).__name__, repr(x.__cause__), x.__suppress_context__


class Box:
    pass


@native
def dels(flag, n: int):
    x = [1]
    y = n
    b = Box()
    b.a = 1
    del b.a, x
    r = [hasattr(b, "a")]
    if flag:
        del y
    try:
        r.append(y)
    except UnboundLocalError as e:
        r.append(str(e))
    for i in range(3):
        try:
            z = z + 1
        except UnboundLocalError:
            z = 0
        if i == 1:
            del z
    x = 5
    r += [z, x]
    d = {1: 2, 3: 4}
    q = [1, 2, 3]
    del d[1], (q[0], q[0])
    return r, d, q


@native
def imports(x: float):
    import math
    import os.path as p
    import collections.abc
    from math import floor, ceil as up
    return math.sqrt(x), p.join("a", "b"), floor(x), up(x), isinstance([], collections.abc.Sequence)


@native
def zips(a, b, c):
    return [x for x in zip(a, b)], list(zip(a, b, c)), [(i, x) for i, x in enumerate(zip(a, c))]


@native
def local_class(n):
    k = n * 2

    class C:
        size = k

        def get(self):
            return self.size + k + self.off()

        def off(self):
            return n

    class D(C):
        def off(self):
            return super().off() + 1
    return C().get(), D().get(), C.__name__, C.size


@native
def walrus(xs):
    if xs and (n := len(xs)) > 2 or (n := -1) < -5:
        return n
    try:
        return ("no", n, m) if (len(xs) > 9 and (m := 3)) else ("no", n, m)
    except UnboundLocalError as e:
        return str(e)


@native
def with_yield_lambda(xs):
    out = []
    with open("/dev/null") as f:
        g = lambda: f.closed
        out.append(g())
    out.append(g())
    return out


def case_rest():
    r = [stars([1, 2, 3], 4), stars("xy", 5), [raises(k) for k in range(4)], dels(False, 3), dels(True, 3), imports(2.5), zips([1, 2], "ab", (3, 4)), local_class(3), walrus([1, 2, 3]), walrus([]), walrus([1]), with_yield_lambda([])]
    for bad in ((), 5, "x"):
        try:
            r.append(stars(bad, 1))
        except (ValueError, TypeError) as e:
            r.append((type(e).__name__, str(e)))
    return r


# ------------------------------------------------------------ async
class Ctx:
    async def __aenter__(self):
        log("enter")
        await asyncio.sleep(0)
        return 5

    async def __aexit__(self, t, v, tb):
        log(("exit", t and t.__name__))
        return t is KeyError


class Ticker:
    def __init__(self, n):
        self.n = n

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.n:
            raise StopAsyncIteration
        self.n -= 1
        await asyncio.sleep(0)
        return self.n


@native
async def work(n: int):
    t = 0
    for i in range(n):
        t += i
        if i % 3 == 0:
            await asyncio.sleep(0)
    return t


@native
async def nothing():
    return 7


@native
async def amain(n: int):
    a = await work(n) + await nothing()
    b = await asyncio.gather(work(3), work(5), nothing())
    async with Ctx() as c:
        a += c
    async with Ctx():
        raise KeyError("swallowed")
    s = 0
    async for x in Ticker(4):
        if x == 1:
            continue
        s += x

    async def inner(q: int):
        nonlocal s
        await asyncio.sleep(0)
        s += q
        return s
    await inner(10)
    try:
        await asyncio.wait_for(asyncio.sleep(10), 0.001)
    except asyncio.TimeoutError:
        s += 1000
    task = asyncio.ensure_future(work(4))
    return a, b, s, await task


def case_async():
    LOG.clear()
    return asyncio.run(amain(10)), list(LOG)


@native
def generic[T](n: T, xs: list[T] | None = None) -> T:
    def pick[U](a: U, b: T) -> U:
        return a
    return pick(n, n) if xs is None else xs[0]


def case_generic():
    return generic(5), generic("a"), generic(1.5, [2.5]), generic(1, ["z"])


@native
def opt_first(n: int, xs: list[object] | None = None):
    return n if xs is None else xs[0]


@native
def opt_ints(n: int, xs: list[int] | None = None) -> int:
    if xs is None:
        xs = []
    xs.append(n)
    s: int = 0
    for i in range(len(xs)):
        s += xs[i] * (i + 1)
    return s


@native
def opt_floats(n: int, xs: Optional[list[float]] = None) -> float:
    if not xs:
        return -1.0
    for i in range(len(xs)):
        xs[i] *= n
    return sum(xs)


@native
def opt_str(s: str | None, b: bytes | None = None) -> int:
    c: int = 0
    if s is not None:
        for i in range(len(s)):
            c += ord(s[i])
    return c + (len(b) if b is not None and b[0] == 65 else 0)


@native
def opt_dict(k: int, d: dict[int, int] | None = None) -> int:
    if d is None:
        d = {}
    d[k] = d.get(k, 0) + 1
    return len(d) * 10 + d[k]


@native
def opt_caller(n: int) -> int:
    a: list[int] = [n, 2]
    return opt_ints(n, a) + opt_ints(n) + len(a)


def case_optional():
    a, b, d = [1, 2, 3], [0.5, 1.5], {5: 1}
    r = [opt_first(5), opt_first(5, [2.5]), opt_first(5, ["z", 1]), opt_ints(4), opt_ints(4, a), opt_ints(4, a), a, opt_floats(3), opt_floats(3, None), opt_floats(3, []), opt_floats(3, b), b,
         opt_str("abc"), opt_str(None), opt_str(None, b"AB"), opt_str("x", b"B"), opt_dict(5), opt_dict(5, d), opt_dict(6, d), sorted(d.items()), opt_caller(3)]
    for bad in (([1],), (1, ["a", "b"])):
        try:
            r.append(opt_ints(*bad))
        except TypeError:
            r.append("TypeError")
    return r


@native
def list_times(a: list[int], b: list[str], c: list[list[int]], n: int) -> int:
    alias = a
    a *= n
    a.append(n)
    b *= n + 1
    if c:
        c[0] *= 2
    c *= n
    q = [1, 2, 3]
    q *= True
    q *= len(q) - 1
    return len(alias) * 100 + len(q)


def case_list_times():
    out = []
    for n in -1, 0, 1, 3:
        x = [1, 2], ["a", "b"], [[1], [2, 3]]
        out.append((list_times(*x, n), x))
    return out
