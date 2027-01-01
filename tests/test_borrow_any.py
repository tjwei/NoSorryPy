"""Objects of classes that nobody knows, and with a __del__, are borrowed too (core/borrow.py: `strict`, `before`, $own_x): they must go away just when they do in Python.

python tests/test_borrow_any.py"""
import gc
import os
import sys
import tempfile
import types

os.environ.setdefault("PYTHONMALLOC", "debug")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = '''
@native
class T:
    n: int
    def __init__(self, n: int) -> None:
        self.n = n
    def meet(self, k: int) -> int:
        return self.n + k
@native
class Z:
    items: list[object]
    pairs: list[tuple[object, T]]
    def __init__(self) -> None:
        self.items = []
        self.pairs = []
    def lose(self) -> None:
        self.items = []
@native
def plain(z: Z) -> int:
    s = 0
    for o in z.items:
        n: int = o.meet(1)
        s += n
    return s
@native
def unsaid(z: Z) -> int:
    s = 0
    for o in z.items:
        s += o.meet(1)
    return s
@native
def tuples(z: Z) -> int:
    s = 0
    for o, t in z.pairs:
        n: int = o.meet(1)
        s += n + t.n
    return s
@native
def list_goes(z: Z) -> int:
    s = 0
    for o in z.items:
        n: int = o.meet(1)
        s += n
        if s > 9:
            z.items = []
    say()
    s += 1
    say()
    return s
@native
def list_goes_there(z: Z) -> int:
    s = 0
    for o in z.items:
        n: int = o.meet(1)
        s += n
        if s > 9:
            z.lose()
    say()
    return s
@native
def item_goes(z: Z) -> int:
    s = 0
    k = 0
    for o in z.items:
        n: int = o.meet(1)
        s += n
        z.items[k] = T(5)
        say()
        k += 1
    say()
    return s
@native
def item_goes_quietly(z: Z) -> int:
    s = 0
    k = 0
    o: object = None
    for o in z.items:
        n: int = o.meet(1)
        z.items[k] = T(5)
        s = (s * 2 + n + len(gone)) % 1000003
        k += 1
    return s + len(gone)
@native
def popped(z: Z) -> int:
    s = 0
    for o, t in z.pairs:
        z.pairs.pop(0)
        n: int = o.meet(1)
        s = (s * 2 + n + t.n + len(gone)) % 1000003
    return s
@native
def popped_only(z: Z) -> int:
    s = 0
    for o, t in z.pairs:
        z.pairs.pop(0)
        n: int = o.meet(1)
        s += n
    return s
@native
def fails_on(z: Z) -> int:
    s = 0
    try:
        for o in z.items:
            n: int = o.meet(1)
            s += n
    except ValueError:
        z.items = []
        say()
        raise KeyError("x")
    return s
@native
def goes_on(z: Z) -> int:
    s = 0
    try:
        for o in z.items:
            n: int = o.meet(1)
            s += n
    except ValueError:
        z.items = []
        say()
    say()
    return s
@native
def used_after(z: Z) -> int:
    o: object = None
    s = 0
    for o in z.items:
        n: int = o.meet(1)
        s += n
    z.items = []
    say()
    if o is not None:
        n = o.meet(2)
        s += n
    o = None
    say()
    return s
@native
def two(z: Z) -> int:
    s = 0
    for o in z.items:
        for p in z.items:
            a: int = o.meet(1)
            b: int = p.meet(2)
            s = (s * 2 + a - b) % 1000003
    return s
'''
MORE = '''
@native
class Base:
    kid: T
    def __init__(self, n: int) -> None:
        self.kid = T(n)
@native
class Sub(Base):
    def __init__(self, n: int) -> None:
        super().__init__(n)
@native
def by_base(b: Base, c: Sub, k: int) -> int:
    s = 0
    for i in range(k):
        t = c.kid
        b.kid = T(i + 100)
        u = T(i + 5000)
        s += t.n * 10 + u.n
    return s
@native
def by_sub(b: Base, c: Sub, k: int) -> int:
    s = 0
    for i in range(k):
        t = b.kid
        c.kid = T(i + 100)
        u = T(i + 5000)
        s += t.n * 10 + u.n
    return s
@native
class Keep:
    last: float | None
    kid: T | None
    def __init__(self) -> None:
        self.last = None
        self.kid = None
    def hit(self, x: float) -> float | None:
        old = self.last
        self.last = x if x > 0.25 else None
        return old
    def swap(self, x: float) -> T | None:
        old = self.kid
        self.kid = T(int(x))
        return old
@native
def aside(z: Z, k: Keep, o: object, n: int) -> object:
    q: object = None
    s = 0
    for t in z.items:
        try:
            if n > 0:
                raise ValueError(s)
            s += 1
        except ValueError:
            q = o.hit(n * 1.5)
            q = o.swap(n * 1.5)
            s += 10
    return q if n > 1 else s
@native
class V:
    x: float
    y: float
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y
    def scale(self, k: float) -> V:
        return V(self.x * k, self.y * k)
    def pick(self, o: V) -> V:
        return self
    def touch(self, v: V) -> float:
        return v.x - self.y
@native
def lent(v: V, o: object, n: int) -> float:
    if n > 0:
        return lent(v, o, n - 1) + v.x
    return o.touch(v)
@native
def moves(a: V, o: object, u: float) -> object:
    v = a
    g = 0.5
    w = V(lent(v.pick(v).scale(g), o, 2), -0.5 - u)
    return w.x
'''
AFTER = '''
import sys
kept = []
class Keeps:
    def __init__(self, r): self.r = r
    def touch(self, v):
        kept.append(v)
        return self.r
gone = []
seen = []
def say():
    seen.append(len(gone))
class D:
    """A class that the compiler does not know; what: what its method does to the list"""
    def __init__(self, n, z=None, what=""):
        self.n, self.z, self.what = n, z, what
    def __del__(self):
        gone.append(self.n)
    def meet(self, k):
        z = self.z
        if self.what == "clear": z.items.clear(); z.pairs.clear()
        if self.what == "new": z.items = [T(7), D(8)]; z.pairs = [(D(9), T(3))]
        if self.what == "first": del z.items[:1], z.pairs[:1]
        if self.what == "more" and len(z.items) < 9: z.items.append(D(20)); z.pairs.append((D(21), T(4)))
        if self.what == "fail": raise ValueError("no")
        seen.append((self.n, len(gone)))
        return self.n
'''
NAMES = [x.split("(")[0] for x in SRC.split("@native\ndef ")[1:]]
WANT = {"plain": "o", "tuples": "o", "used_after": "o", "two": "o"}


def load(way):
    m = sys.modules["b_" + way] = types.ModuleType("b_" + way)
    src = f"from __future__ import annotations\n__fastpy_exact__ = {way == 'exact'}\n" + ("native = lambda f: f\n" if way == "python" else "from fastpy import native\n") + SRC + MORE + AFTER
    m.__file__ = os.path.join(D.name, f"b_{way}.py")
    with open(m.__file__, "w") as f:
        f.write(src)
    exec(compile(src, m.__file__, "exec"), m.__dict__)
    return m


D = tempfile.TemporaryDirectory()


def play(m):
    out = []
    gc.collect()
    gc.disable()                                     # (z and its objects refer to each other: when that is found out is no matter of this test)
    kinds = ["", "clear", "new", "first", "more", "fail"]
    for name in NAMES:
        for what in kinds:
            for at in range(4):
                for know in (0, 1):                  # (T: a class that is known)
                    m.gone.clear()
                    m.seen.clear()
                    z = m.Z()
                    make = lambda i: m.D(i, z, what if i == at else "") if i % 2 == 0 or not know else m.T(i)
                    z.items = [make(i) for i in range(4)]
                    z.pairs = [(make(i), m.T(i * 3)) for i in range(4)]
                    try:
                        r = getattr(m, name)(z)
                    except Exception as e:
                        r = type(e).__name__, str(e)
                        del e
                    out.append((name, what, at, know, r, list(m.gone), list(m.seen), [x.n for x in z.items], [(x.n, y.n) for x, y in z.pairs]))
                    z.items, z.pairs = [], []
                    del z, make
    gc.enable()
    for n in range(4):                               # (what is put in where the function hardly ever goes: its variables are not to be given up twice)
        for i in range(5):
            z, k = m.Z(), m.Keep()
            z.items = [m.T(j) for j in range(i)]
            r = m.aside(z, k, k, n)
            out.append(("aside", n, i, r if isinstance(r, int) else getattr(r, "n", r), k.last, getattr(k.kid, "n", None)))
    for r in 1.5, None:                              # (on the stack until somebody keeps it, in a call that then fails or not: how often is it referred to?)
        a = m.V(1.0, 2.0)
        for o in m.V(2.0, 1.0), m.Keeps(r), m.Keeps(r):
            try:
                x = m.moves(a, o, 0.25)
            except TypeError:
                x = "TypeError"
            out.append(("moves", x, [(v.x, v.y, m.sys.getrefcount(v)) for v in m.kept], m.sys.getrefcount(a)))
        m.kept.clear()
    for name in "by_base", "by_sub":
        for k in range(4):
            c = m.Sub(1)
            out += [(name, k, getattr(m, name)(c, c, k), c.kid.n), (name, k, getattr(m, name)(m.Base(2), c, k), c.kid.n)]
    return out


def main():
    from fastpy.core import borrow
    got, old = {}, borrow.borrow

    def watched(*a):
        r = old(*a)
        for k, v in r.items():
            got.setdefault(k, set()).update(v)
        return r
    borrow.borrow = watched
    want, bad = play(load("python")), 0
    for way in "default", "exact":
        got.clear()
        for a, b in zip(want, play(load(way)), strict=True):
            if a != b:
                bad += 1
                print(f"FAILED {way}\n  python {str(a)[:400]}\n  here   {str(b)[:400]}")
        left = {f: x for f, x in WANT.items() if x not in got.get(f, ())}
        if left:
            bad += 1
            print("FAILED: not borrowed in", way, left, {f: got.get(f) for f in left})
    print(f"test_borrow_any: {'FAILED' if bad else 'all passed'} ({len(want)} calls)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
