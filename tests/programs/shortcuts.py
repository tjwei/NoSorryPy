"""Shortcuts of the compiler: small methods in place of their calls, methods of unknown objects, tuple[T, ...], len(set(...)), slices that are not copied"""
__fastpy_exact__ = True
import traceback
from collections import namedtuple
from fastpy import native


def show(f, *a):
    try:
        r = f(*a)
        print(f.__name__, type(r).__name__, r)
    except Exception as e:
        print(f.__name__, type(e).__name__, e, [(t.name, t.line) for t in traceback.extract_tb(e.__traceback__)[1:] if t.filename == __file__])


# ---- x[i] with a small __getitem__
@native
class Matrix:
    w: int
    data: list[float]

    def __init__(self, w: int, data: list[float]) -> None:
        self.w = w
        self.data = data

    def __getitem__(self, at: tuple[int, int]) -> float:
        return self.data[at[0] * self.w + at[1]]

    def __setitem__(self, at: tuple[int, int], v: float) -> None:
        self.data[at[0] * self.w + at[1]] = v


@native
def trace(m: Matrix, n: int) -> float:
    s = 0.0
    for i in range(n):
        s += m[i, i]
        m[i, i] = s
    return s


@native
def row(m: Matrix, y: int, xs: list[float]) -> float:
    s = 0.0
    for x in range(len(xs)):
        s += m[y, x] * xs[x]
    return s


m = Matrix(3, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0])
show(trace, m, 3)
show(trace, m, 4)                       # IndexError inside __getitem__
show(row, m, 1, [1.0, 2.0, 3.0])
show(row, m, -1, [1.0, 2.0, 3.0])
show(row, m, 2, [1.0] * 5)
show(row, m, 2**62, [1.0] * 5)


class Loud(Matrix):
    def __getitem__(self, at):
        return 100.0 + at[1]


show(row, Loud(3, [1.0] * 9), 1, [1.0, 2.0])
show(row, m, 1, [1.0, 2.0, 3.0])
old = Matrix.__getitem__
Matrix.__getitem__ = lambda self, at: 7.0
show(row, m, 1, [1.0, 2.0, 3.0])
Matrix.__getitem__ = old
show(row, m, 1, [1.0, 2.0, 3.0])


# ---- the list of a field changes in the loop
@native
class Bag:
    xs: list[int]
    k: int

    def __init__(self, xs: list[int]) -> None:
        self.xs = xs
        self.k = 0


@native
def swap(b: Bag, ys: list[int], n: int) -> int:
    s = 0
    for i in range(n):
        s += b.xs[i]
        if i == 2:
            b.xs = ys
    return s


@native
def shrink(b: Bag, n: int) -> int:
    s = 0
    for i in range(n):
        s += b.xs[i]
        if i == 1:
            b.xs.pop()
    return s


@native
def fill(b: Bag, n: int) -> int:
    for i in range(n):
        b.xs[i] = b.xs[i - 1] + i
        b.k = b.k + 1
    return b.k


show(swap, Bag([1, 2, 3, 4, 5]), [10, 20, 30, 40, 50], 5)
show(swap, Bag([1, 2, 3, 4, 5]), [10], 5)
show(shrink, Bag([1, 2, 3, 4, 5]), 4)
show(shrink, Bag([1, 2, 3, 4, 5]), 5)
b = Bag([5, 6, 7])
show(fill, b, 3)
show(fill, b, 4)
print(b.xs, b.k)
b = Bag([5, 2**63 - 2, 7])
show(fill, b, 3)
print(b.xs, b.k)


# ---- tuple[T, ...]
@native
def total(t: tuple[int, ...]) -> int:
    s = 0
    for x in t:
        s += x
    for i in range(len(t)):
        s += t[i] * i
    return s


@native
def at(t: tuple[int, ...], i: int) -> int:
    return t[i] + 1


P = namedtuple("P", "a b")
for t in ((), (1,), (1, 2, 3), (2**62, 2**62, 2**62), (2**70, 1), (1, 2.5), (1, "a"), (True, 2), (1, None), P(3, 4), [1, 2], "ab", None, 5):
    show(total, t)
    show(at, t, 0)
    show(at, t, -1)
    show(at, t, 9)


# ---- how many different numbers
@native
def different(xs: list[int], k: int) -> int:
    return len(set(x * k for x in xs)) * 1000000 + len({x + k for x in xs}) * 1000 + len(frozenset(x - k for x in xs))


@native
def queens(cols: tuple[int, ...], n: int) -> bool:
    r = range(n)
    return n == len(set(cols[i] + i for i in r)) == len(set(cols[i] - i for i in r))


@native
def bad_one(xs: list[int], k: int) -> int:
    return len(set(k // x for x in xs))


for xs in ([], [0], [1, 1, 1], list(range(64)), list(range(65)), list(range(-40, 40)), [5, -5, 5, 1000, -1000, 1000], [2**62, -2**62, 0], [63, 64, 0, 127, 128], [10**6, 10**6 + 63, 10**6 + 64, 10**6 - 1], [2**63 - 1, -2**63]):
    for k in (0, 1, -1, 3):
        show(different, xs, k)
for t in ((0, 1, 2, 3), (1, 3, 0, 2), (0, 4, 7, 5, 2, 6, 1, 3), (1, 3), ()):
    show(queens, t, len(t))
    show(queens, t, len(t) + 1)
show(bad_one, [1, 2, 3], 10)
show(bad_one, [1, 0, 3], 10)


# ---- slices
@native
def twice(xs: list[int], a: int, b: int) -> list[int]:
    return [x * 2 for x in xs[a:b]]


@native
def turned(xs: list[int], a: int, b: int) -> tuple[list[int], int]:
    return [x + 1 for x in xs[a:]] + [-x for x in xs[:b]], sum(x for x in xs[a:b])


@native
def own(xs: list[int]) -> list[int]:
    xs[1:] = [x + 1 for x in xs[1:]]
    return xs


for a in (0, 1, -1, -2, 3, 9, -9, 2**62):
    for b in (0, 1, -1, 3, 9, -9, -2**62):
        show(twice, [1, 2, 3, 4], a, b)
        show(turned, [1, 2, 3, 4], a, b)
show(own, [1, 2, 3])
show(own, [])
show(own, [1, 2**63 - 1, 5])


# ---- methods of objects of unknown type
@native
class Sphere:
    r: float

    def __init__(self, r: float) -> None:
        self.r = r

    def hit(self, x: float) -> float | None:
        if x > self.r:
            return None
        return self.r - x

    def size(self) -> int:
        return 1


@native
class Plane:
    y: float

    def __init__(self, y: float) -> None:
        self.y = y

    def hit(self, x: float) -> float | None:
        return self.y / x

    def size(self) -> int:
        return 2


@native
def hits(xs: list[object], x: float) -> list[object]:
    out: list[object] = []
    for o in xs:
        out.append(o.hit(x))
    return out


@native
def sizes(xs: list[object]) -> int:
    n = 0
    for o in xs:
        n = n * 10 + o.size()
    return n


class Odd:
    def hit(self, x):
        return "odd", x

    def size(self):
        return 2**70


class Small(Sphere):
    def hit(self, x):
        return "small"

    def size(self):
        return 5


class Same(Plane):
    pass


both = [Sphere(1.0), Plane(4.0), Sphere(9.5)]
show(hits, both, 2.0)
show(sizes, both)
show(hits, both, 0.0)                   # ZeroDivisionError in Plane.hit
show(hits, [*both, Odd()], 2.0)
show(sizes, [*both, Odd(), Plane(1.0)])
show(sizes, both)
show(hits, [Same(3.0), Small(1.0), *both], 2.0)
show(sizes, [Same(3.0), Small(1.0), *both])
show(hits, [Sphere(1.0), 5], 2.0)
show(sizes, [Sphere(1.0), None])
o = Sphere(3.0)
show(sizes, [o])
Plane.hit = lambda self, x: "new"
Sphere.size = lambda self: 8
show(hits, both, 2.0)
show(sizes, both)


# ---- tests that are always true, until somebody changes the method
@native
class Shape:
    n: int

    def __init__(self, n: int) -> None:
        self.n = n

    def is_shape(self) -> bool:
        return True

    def is_point(self) -> bool:
        return False


@native
def kind(s: Shape) -> str:
    if s.is_point():
        return "point"
    if not s.is_shape():
        return "nothing"
    return "shape"


class Dot(Shape):
    def is_point(self):
        return True


show(kind, Shape(1))
show(kind, Dot(1))
show(kind, Shape(1))
Shape.is_shape = lambda self: False
show(kind, Shape(1))
show(kind, Dot(1))


# ---- an object of the class in the class
@native
class V:
    x: float

    def __init__(self, x: float) -> None:
        self.x = x

    def plus(self, o: "V") -> float:
        return self.x + o.x


V.ONE = V(1.0)


@native
def up(v: V) -> float:
    return v.plus(V.ONE) + V.ONE.x


show(up, V(2.0))
V.ONE = V(5.0)
show(up, V(2.0))
V.ONE.x = 6.0
show(up, V(2.0))
V.ONE = 3
show(up, V(2.0))
V.ONE = V(1.0)
show(up, V(2.0))
del V.ONE
show(up, V(2.0))
