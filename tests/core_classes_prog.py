"""Run by test_core_classes.py with FASTPY_MODE=off and native: both must print the same."""
import gc, sys, weakref
from fastpy import native, MODE

@native
class Point:
    x: float
    y: float
    LIMIT = 3
    def norm2(self) -> float: return self.x * self.x + self.y * self.y
    def __add__(self, o: Point) -> Point: return Point(self.x + o.x, self.y + o.y)
    def __eq__(self, o: Point) -> bool: return self.x == o.x and self.y == o.y
    def __lt__(self, o: Point) -> bool: return self.norm2() < o.norm2()
    def __neg__(self) -> Point: return Point(-self.x, -self.y)
    def move(self, dx: float, dy: float = 0.5) -> None: self.x += dx; self.y += dy
    @staticmethod
    def zero() -> Point: return Point(0.0, 0.0)
@native
class Node:
    val: int
    left: Node | None
    right: Node | None
    def __init__(self, val: int):
        self.val = val; self.left = None; self.right = None
    def insert(self, v: int) -> bool:
        n = self
        while True:
            if v == n.val: return False
            if v < n.val:
                if n.left is None: n.left = Node(v); return True
                n = n.left
            else:
                if n.right is None: n.right = Node(v); return True
                n = n.right
    def walk(self, out: list[int]) -> None:
        if self.left: self.left.walk(out)
        out.append(self.val)
        if self.right is not None: self.right.walk(out)
@native
class Shape:
    name: str
    tags: list[str]
    def __init__(self, name: str):
        self.name = name; self.tags = [name]
    def area(self) -> float: return 0.0
    def describe(self) -> str: return f"{self.name}:{self.area():.2f}:{len(self.tags)}"
    def __len__(self) -> int: return len(self.tags)
@native
class Circle(Shape):
    r: float
    def __init__(self, r: float):
        super().__init__("circle"); self.r = r
    def area(self) -> float: return 3.14159 * self.r ** 2
@native
class Square(Shape):
    a: int
    b: int
    def __init__(self, a: int):
        Shape.__init__(self, "square"); self.a = self.b = a
    def area(self) -> float: return self.a * self.b
    def describe(self) -> str: return "[" + super().describe() + "]"
@native
class Bag:
    n: int
    f: float
    b: bool
    s: str
    raw: bytes
    xs: list[int]
    rows: list[list[float]]
    names: dict[str, int]
    ids: dict[int, str]
    seen: set[str]
    pair: tuple[int, str]
    o: Point | None
    maybe: int | None
    pts: list[Point]
    def __init__(self, n: int):
        self.n = n; self.f = n / 2; self.b = n > 2; self.s = "s" * n; self.raw = b"ab"
        self.xs = [n] * n; self.rows = [[1.0], [2.0, 3.0]]; self.names = {"a": n}; self.ids = {n: "n"}
        self.seen = {"q"}; self.pair = (n, "p"); self.o = None; self.maybe = None; self.pts = []
    def work(self) -> str:
        self.n += 1; self.f *= 2; self.b = not self.b; self.s += "!"; self.raw += b"c"
        self.xs.append(self.n); self.xs[0] += 5; self.rows[1][0] += 1; self.rows.append([self.f])
        self.names["b"] = self.names.get("b", 0) + 1; self.names["a"] += 1; self.ids[7] = self.s; self.seen.add(self.s)
        a, b = self.pair; self.pair = (a + 1, b + "p")
        self.maybe = self.n if self.maybe is None else self.maybe + 1
        self.pts.append(Point(1.0, self.f))
        if self.o is None: self.o = self.pts[0]
        self.o.x += 1.5
        return f"{self.n} {self.f} {self.b} {self.s} {self.raw} {self.xs} {self.rows} {self.names} {self.ids} {len(self.seen)} {self.pair} {self.maybe} {self.o.x}"
@native
class Vec:
    d: list[float]
    def __init__(self, n: int): self.d = [0.0] * n
    def __getitem__(self, i: int) -> float: return self.d[i]
    def __setitem__(self, i: int, v: float) -> None: self.d[i] = v
    def __len__(self) -> int: return len(self.d)
    def __contains__(self, v: float) -> bool: return v in self.d
    def __mul__(self, k: float) -> Vec:
        r = Vec(len(self.d))
        for i in range(len(self.d)): r[i] = self[i] * k
        return r
    def __iadd__(self, k: float) -> Vec:
        for i in range(len(self)): self[i] += k
        return self
@native
class Late:
    a: list[int]
    b: Point
    c: int
    def __init__(self, k: int):
        if k > 0: self.a = [k]
        if k > 1: self.b = Point(1.0, 2.0)
        if k > 2: raise ValueError("k " + str(k))
    def both(self) -> float: return self.a[0] + self.b.x
@native
class Empty:
    def hi(self) -> str: return "hi"

@native
def points(n: int) -> float:
    p = Point.zero(); q = Point(x=1.0, y=2.0); s = 0.0
    for i in range(n):
        p = p + q; p.move(0.25); p.move(0.0, dy=0.25)
        if p == q or q < p: s += p.norm2()
        s += (-p).x
    return s + Point.LIMIT + p.LIMIT
@native
def tree(vals: list[int]) -> list[int]:
    t = Node(vals[0]); n = 0
    for v in vals[1:]: n += t.insert(v)
    out: list[int] = []
    t.walk(out); out.append(n)
    return out
@native
def shapes(xs: list[Shape]) -> list[str]:
    r = []; t = 0.0
    for s in xs:
        r.append(s.describe()); t += s.area()
        if isinstance(s, Circle): r.append(f"r={s.r}")
        elif isinstance(s, Square): r.append(f"a={s.a}")
        if s: s.tags.append("seen")
    r.append(str(t)); return r
@native
def mixed(k: int) -> str:
    s: Shape = Circle(1.5) if k else Shape("x")
    if k == 2: s = Square(4)
    return s.describe() + str(len(s))
@native
def vecs(n: int) -> float:
    v = Vec(n)
    for i in range(n): v[i] = i * 1.5
    w = v * 2.0; w += 1.0
    s = 0.0
    for i in range(len(w)): s += w[i]
    return s + (4.0 in w) + v[-1]
@native
def table(ps: list[Point]) -> int:
    ids = {}; k = 0
    for p in ps: ids[int(p.x)] = p
    for a, p in ids.items(): p.x += a; k += a
    best = ps[0]
    for p in ps:
        if p.x > best.x: best = p
        if p is best: k += 100
    return k + ids[int(ps[0].y)].LIMIT
@native
def late(k: int) -> float: return Late(k).both()
@native
def swap(p: Point, q: Point) -> tuple[Point, Point]:
    p.x, q.x = q.x, p.x
    return q, p
@native
def none_field(n: Node) -> int: return n.left.val
@native
def cycle(n: int) -> Node:
    a = Node(1); b = Node(2)
    for i in range(n): a = Node(i); b = Node(-i); a.left = b; b.left = a; a.right = a
    return a
@native
def lastly(ps: list[Point | None], k: int) -> Point | None:
    p = ps[k]
    if p: return p
    return None
@native
def chain(n: int) -> int:
    h: Node | None = None
    for i in range(n):
        x = Node(i); x.left = h; h = x
    s = 0
    while h:
        s = s * 3 + h.val & 0xffffff; h = h.left
    return s
@native
def same(a: Point | None, b: Point | None) -> bool: return a is b
@native
def objs(p: Point) -> str: return Empty().hi() + str(p is p) + str(p is not None)

def t(f, *a):
    try: r = f(*a)
    except Exception as e: r = (type(e).__name__, "" if isinstance(e, (TypeError, AttributeError)) else str(e))
    return r
def show(*a): print(*a)

class PyShape(Shape):                                # an ordinary class below a compiled one
    def area(self): return 42.0
def main():
    show(points(20), t(points, 0)); p, q = Point(1.0, 2.0), Point(3.0, 4.0)
    show(p.norm2(), (p + q).x, p == q, p == Point(1.0, 2.0), p < q, (-p).y, Point.zero().x); p.move(1.0); p.move(dy=2.0, dx=3.0); show(p.x, p.y)
    show(tree([5, 2, 8, 1, 9, 3, 5, 7])); show(tree([1])); show(t(tree, []))
    show(shapes([Circle(1.0), Square(3), Shape("plain"), PyShape("py")]), [mixed(k) for k in range(3)])
    show(len(Square(2)), Square(2).describe(), Circle(2.0).area(), Square(3).b)
    b = Bag(3); show(b.work()); show(b.work()); b.xs = b.xs; b.o = None; b.maybe = 100; b.s = "new"; show(b.work())
    show(b.n, b.f, b.b, b.s, b.raw, list(b.xs), dict(b.names), b.pair, b.maybe, sorted(b.seen))
    show(vecs(10), t(vecs, 0)); v = Vec(3); v[1] = 2.5; show(v[1], len(v), 2.5 in v, t(v.__getitem__, 5), (v * 2.0)[1])
    ps = [Point(1.0, 1.0), Point(2.0, 5.0), Point(1.0, 9.0)]; show(table(ps), [a.x for a in ps])
    show([t(late, k) for k in range(4)])
    a, c = swap(p, q); show(a is q, c is p, a.x, c.x)
    show(t(none_field, Node(3)))
    show(lastly([p, None], 0) is p, lastly([p, None], 1), t(lastly, [p], 5))
    show(chain(1000), chain(0), same(p, p), same(p, q), same(None, None), same(p, None), objs(p))
    gc.collect(); r = []
    for i in range(3): n = cycle(50); r.append(n.left.left is n); del n
    gc.collect(); show(r, sum(type(o) is Node for o in gc.get_objects()) if gc.is_tracked(Node(1)) else 0)
    show(t(points, "a")[0], t(tree, 5)[0], t(swap, p, 3)[0])
def work():
    points(3); tree([3, 1, 2, 5]); shapes([Circle(1.0), Square(3), PyShape("py")]); Bag(3).work(); vecs(4); table([Point(1.0, 1.0), Point(2.0, 5.0)])
    for k in range(4): t(late, k); mixed(k % 3)
    t(none_field, Node(3)); chain(20); swap(Point(1.0, 2.0), Point(3.0, 4.0)); lastly([None], 0); t(lastly, [None], 3); t(tree, []); cycle(2)
main()
if MODE == "native":
    from fastpy import engine
    from fastpy.core import units
    u = engine.Unit.of(globals())
    out = [i.name for jf, i in u.fns.items() if jf not in u.core]
    if out: print("not compiled by fastpy.core:", out, units.why)
    for _ in range(300): work()                      # collected objects wait in free lists
    gc.collect(); a = sys.getallocatedblocks()
    for _ in range(300): work()
    gc.collect(); d = sys.getallocatedblocks() - a
    if d > 60: print("leak:", d)
