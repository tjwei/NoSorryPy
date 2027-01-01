__fastpy_exact__ = True
from typing import Iterator
from fastpy import native
@native
def count(n: int, step: int) -> Iterator[int]:
    i = 0
    while i < n:
        yield i
        i += step
@native
def grow(x: int, n: int) -> Iterator[int]:
    for k in range(n):
        yield x
        x = x * x + k
    return x
@native
def both(a: int, xs: list[object]) -> Iterator[object]:
    s = 0
    got = yield "start"
    for x in xs:
        s += a
        got = yield (x, s, got)
    try:
        while True:
            got = yield got
            a = a * 1000003
    except ValueError as e:
        yield repr(e), a
    finally:
        xs.append("closed")
    return a, s
@native
class Tree:
    left: Tree | None
    value: int
    right: Tree | None
    def __init__(self, left: Tree | None, value: int, right: Tree | None) -> None:
        self.left = left
        self.value = value
        self.right = right
    def __iter__(self) -> Iterator[int]:
        if self.left is not None: yield from self.left
        yield self.value
        if self.right is not None: yield from self.right
    def walk(self, depth: int = 0) -> Iterator[tuple[int, int]]:
        if self.left is not None:
            for v, d in self.left.walk(depth + 1): yield v, d
        yield self.value, depth
        if self.right is not None:
            for v, d in self.right.walk(depth + 1): yield v, d
@native
def make(lo: int, hi: int) -> Tree | None:
    if lo >= hi: return None
    m = (lo + hi) // 2
    return Tree(make(lo, m), m, make(m + 1, hi))
@native
def use(n: int, t: Tree, log: list[object]) -> int:
    s = 0
    for i in count(n, 3): s += i
    for x in grow(n, 5): log.append(x)
    for v in t: s += v
    for v, d in t.walk(): s += v * d
    for k, i in enumerate(count(n, 2)): s += k * i
    log.append(list(count(5, 2)))
    log.append(sum(count(n, 7)))
    for i in count(100, 1):
        if i == 7: break
    else: s = -1
    return s
@native
def after(n: int, log: list[object]) -> Iterator[int]:
    r = yield from grow(n, 3)
    log.append(r)
    q = yield from [1, 2]
    log.append(q)
    s = 0
    for x in grow(n, 4):
        s += x
        yield s
@native
def nested(n: int) -> Iterator[object]:
    for i in range(n):
        for c in "ab":
            for k, v in {"x": i, "y": n}.items():
                if v == 1: continue
                yield i, c, k, v
    yield [j * j for j in range(n)]
@native
def fails(n: int) -> Iterator[int]:
    for i in range(3, -2, -1): yield n // i
@native
def nothing(n: int) -> Iterator[int]:
    if n < 0: yield n
@native
def early(n: int) -> Iterator[int]:
    x = yield 1
    return n * n * n
def show(f):
    try: r = f()
    except BaseException as e: r = type(e).__name__, str(e)[:60], getattr(e, "value", None)
    print(repr(r))
def run(g, n=40):
    out = []
    try:
        for _ in range(n): out.append(next(g))
    except BaseException as e: out.append((type(e).__name__, str(e)[:60], getattr(e, "value", None)))
    return out
for n in (0, 1, 5, 2**31, 2**62): print(run(grow(n, 7))); print(run(early(n)))
show(lambda: list(count(2**63 - 10, 2**61)))
show(lambda: run(count(2**63, 2**61 + 5)))
show(lambda: list(count(10, 3)))
t = make(0, 30)
show(lambda: list(t)); show(lambda: list(t.walk())); show(lambda: sum(v for v in t))
for n in (3, 10, 2**12):
    log = []; show(lambda: use(n, t, log)); print(log)
for n in (2, 3000, 2**33):
    log = []; print(run(after(n, log)), log)
show(lambda: list(nested(3))); show(lambda: run(fails(7))); show(lambda: list(nothing(3)))
def talk(a):
    xs = [1, 2]
    g = both(a, xs); out = []
    def do(f):
        try: out.append(f())
        except BaseException as e: out.append((type(e).__name__, str(e)[:60], getattr(e, "value", None)))
    do(lambda: g.send(1)); do(lambda: next(g))
    for k in range(5): do(lambda: g.send(k))
    do(lambda: g.throw(ValueError("no"))); do(lambda: g.send(3)); do(lambda: next(g)); do(g.close)
    return out, xs
for a in (1, 2**61, 2**62, 10**11): print(talk(a))
def closing():
    xs = []
    g = both(1, xs); next(g); g.close(); print(xs)
    g = both(1, xs); next(g); next(g); g.close(); print(xs); g.close()
    g = both(1, xs); next(g); next(g); del g; print(xs)
    g = both(1, xs); g.close(); print(xs, run(g)); del g; print(xs)
    g = both(1, xs); show(lambda: g.throw(KeyError("k"))); print(run(g), xs)
    g = both(2**62, xs); next(g); next(g); [g.send(5) for _ in range(5)]; del g; print(xs)
    g = both(2**62, xs); next(g); next(g); [g.send(5) for _ in range(5)]; g.close(); print(xs, run(g))
closing()
class Self:
    def __iter__(self): return self
    def __next__(self): return next(me)
@native
def again(x: object) -> Iterator[object]:
    yield from x
me = again(Self()); show(lambda: next(me)); show(lambda: next(me))
@native
def stops(n: int) -> Iterator[int]:
    yield n
    raise StopIteration(n)
print(run(stops(3)))
@native
def deep(n: int) -> Iterator[int]:
    yield n
    if n: yield from deep(n - 1)
show(lambda: sum(deep(200)))
try: sum(deep(10**6))
except RecursionError: print("too deep")
def other(n, step): yield -1
g = count(9, 2); a = next(g); h = use(4, t, []); count = other; print(a, list(g), h, use(4, t, []), list(count(1, 1)))


@native
class Log:
    seen: list[int]

    def __init__(self) -> None:
        self.seen = []

    def much(self, n: int, *more: object, k: int = 3, **kw: object) -> int:
        self.seen.append(len(more) + len(kw))
        return n * k * 65537


writer = Log()
print(writer.much(4, 5, 6), writer.much(2**50, 1, k=2**40, z=4), writer.seen)


@native
def at_once(o: Tree, n: int):
    """The first number does not fit, before anything was done"""
    k = n * 255 + 3
    yield k
    o.value = 5
    yield k * n


print([list(at_once(Tree(None, 1, None), n)) for n in (3, 2**60, 2**62, -2**63)])
