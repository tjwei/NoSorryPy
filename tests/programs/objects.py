__fastpy_exact__ = True
from fastpy import native
import sys, collections, math, functools

Point = collections.namedtuple("Point", "x y")
class Box:
    ONE = 1
    def __init__(self, v): self.v = v; self.d = {}
    def __add__(self, o): return Box(self.v + (o.v if isinstance(o, Box) else o))
    def __radd__(self, o): return Box(o - self.v)
    def __iadd__(self, o): self.v += 100; return self
    def __lt__(self, o): return self.v < o.v
    def __getitem__(self, k): return self.d[k]
    def __setitem__(self, k, v): self.d[k] = v
    def __repr__(self): return f"Box({self.v},{sorted(self.d.items(), key=repr)})"
    def m(self, *a, **k): return a, sorted(k.items())
    def __call__(self, x=3): return self.v * x

@native
class V:
    x: float
    y: float
    def __init__(self, x: float, y: float) -> None:
        self.x = x; self.y = y
    def __eq__(self, o: object) -> bool:
        return isinstance(o, V) and self.x == o.x and self.y == o.y
    def dot(self, o: "V") -> float:
        return self.x * o.x + self.y * o.y
V.ZERO = V(0.0, 0.0)

def plain(a, b=2, *c, k=5, **kw): return (a, b, c, k, sorted(kw))

@native
def g1(b: object, n: int) -> object:
    c = b + n
    d = n + b
    c.v -= 3
    c.d["a"] = d.v
    c["k"] = n
    c["k"] += 2.5
    c += 1
    if c < b or not (d < c):
        c["lt"] = b < d
    del c.d["a"]
    return c

@native
def g2(xs: object) -> list[object]:
    out: list[object] = []
    for x in xs:
        out.append(x)
    for i, x in enumerate(xs):
        out.append((i, x))
    a, b = xs
    out.append(b); out.append(a)
    out.append([a, 1, "x"]); out.append({"a": b, 2: a})
    out.append(xs[0]); out.append(xs[-1:]); out.append(xs[::-1])
    out.append(a in xs); out.append(len(xs)); out.append(a is b); out.append(a == b); out.append(-a)
    return out

@native
def g3(t: tuple[int, int, int], f: object, n: int) -> object:
    r = [plain(*t), plain(n, *t, k=n), plain(*[1, 2], **{"z": 1}), f(*t), three(*t), three(n, *(5, 6)), f(n, w=4), Point(1, y=2).x, Point(*(3, 4)).y]
    return r

@native
def three(a: int, b: int, c: int) -> int:
    return a * 100 + b * 10 + c

@native
def g4(o: object, k: int) -> float:
    s = 0.0
    if isinstance(o, V):
        s += o.x + o.dot(V(1.0, 2.0))
    if o == V.ZERO:
        s += 1000.0
    if isinstance(o, (int, float)):
        s += float(o) + k
    if isinstance(o, str): s += len(o)
    return s

@native
def g5(n: int, m: int) -> object:
    x = 2 ** n
    y = math.gcd(n, m)
    z = tuple([n, m, y])
    w = frozenset(i % 3 for i in range(n))
    u = sorted([n, m, 5, 1], key=neg)
    q = hash(n) + len(hex(m))
    return x, y, z, w, u, q, x + 1, x * n, x // 3, x % 7, x > m, max(x, 5), abs(x), [*z, *u, n], sum([y, x])

def neg(x): return -x

@native
def g6(o: object, n: int) -> int:
    k: int = o.v
    t = 0
    for i in range(n):
        o.v = i
        t += o.v * k
    return t

@native
def g7(o: object, n: int) -> int:
    s = 1
    it = iter(o)
    for x in it:
        s = s * n + x
        o.append(x) if len(o) < 40 else None
    return s

@native
def g8(d: dict[str, int], s: str) -> object:
    try:
        r = s.format(*[1, 2], a=d)
    except (KeyError, IndexError) as e:
        r = e.args
    return r, "%s" % (r,), [k for k in sorted(d, key=len)], (1j * 2), 2**70

@native
def g9(o: object) -> tuple[int, float]:
    a, b = o
    return a, b

def show(f, *a):
    try: r = f(*a)
    except Exception as e: r = type(e).__name__, str(e)
    print(f.__name__, repr(r))

for n in (1, 5): show(g1, Box(3), n)
show(g1, 3, 4); show(g1, "a", 4)
for xs in ([1, 2], (3, 3), [1, 2, 3], (1,), 5, range(2), {1: 2, 3: 4}, "ab", iter([1, 2])): show(g2, xs)
show(g3, (1, 2, 3), plain, 7); show(g3, (1, 2, 3), Box, 7)
for o in (V(1.0, 2.0), V(0.0, 0.0), 3, 2.5, "abc", None, 2**80, True): show(g4, o, 2)
for n in (0, 3, 70, -2): show(g5, n, 42)
for v in (3, 2**62, 2**70, 2.5, "ab", True): show(g6, Box(v), 9)
for l in ([1, 2, 3], [2**65, 1], [], [1.5], ["a"]): show(g7, list(l), 10); show(g7, list(l), 1)
for s in ("{}{a}", "{b}", "{}{}{}", "{a[x]}"): show(g8, {"x": 1, "abc": 3, "ab": 9}, s)
for o in ((1, 2.0), (1, 2), (2**70, 1.0), [1, 2.0], (1.0, 1.0), (1,), 5, (True, 1.0)): show(g9, o)
