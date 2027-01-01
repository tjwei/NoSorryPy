"""Objects that are the same in every round of a loop are made once (core/once.py): the same programs in plain Python, in the default mode and in exact mode, with everything that could
make that wrong: what they are made of changes, somebody keeps them or a part of them, asks which object it is, throws, replaces a function ...

python tests/test_once.py"""
import ast
import os
import subprocess
import sys
import tempfile
import types
import warnings

os.environ.setdefault("PYTHONMALLOC", "debug")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.simplefilter("ignore", RuntimeWarning)
SRC = '''
@native
class V:
    x: float
    y: float
    def __init__(self, x: float, y: float) -> None:
        if x > 1e6:
            raise ValueError("large")
        self.x = x
        self.y = y
    def minus(self, o: V) -> V:
        return V(self.x - o.x, self.y - o.y)
    def half(self) -> V:
        return V(self.x / 2, self.y / 2)
@native
class R:
    p: V
    v: V
    n: int
    def __init__(self, p: V, v: V) -> None:
        self.p = p
        self.v = v.half()
        self.n = 0
@native
class S:
    c: V
    last: R | None
    def __init__(self, c: V) -> None:
        self.c = c
        self.last = None
    def t(self, r: R) -> float:
        return self.c.x * r.v.x + self.c.y * r.v.y + r.p.x + r.n
    def hold(self, r: R) -> float:
        self.last = r
        return r.v.x
    def spoil(self, r: R) -> float:
        r.n += 1
        return r.v.x + r.n
    def part(self, r: R) -> V:
        return r.v
    def push(self, a: V) -> float:
        a.x += 1.0
        return a.x

@native
def plain(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        z += s.t(R(a, b.minus(a)))
    return z
@native
def nested(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for k in range(3):
        for s in ss:
            z = z * 0.5 + s.t(R(a, b.minus(a)))
        a = b.minus(a)
    return z
@native
def inner(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for k in range(3):
        for s in ss:
            z = z * 0.5 + s.t(R(a, b.minus(a)))
            if s.c.x == 2.0:
                a = b
    return z
@native
def field(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        z += s.t(R(a, b.minus(a)))
        a.x += 1.0
    return z
@native
def below(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        z += s.t(R(a, b.minus(a))) + s.push(a)
    return z
@native
def held(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        z += s.hold(R(a, b.minus(a)))
    return z
@native
def spoiled(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        z += s.spoil(R(a, b.minus(a)))
    return z
@native
def parts(ss: list[S], a: V, b: V) -> list[V]:
    out: list[V] = []
    for s in ss:
        out.append(s.part(R(a, b.minus(a))))
    return out
@native
def whole(ss: list[S], a: V, b: V) -> list[R]:
    out: list[R] = []
    for s in ss:
        r = R(a, b.minus(a))
        if s.c.x > 2.0:
            out.append(r)
    return out
@native
def some(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        if s.c.x > 1.0:
            z += s.t(R(a, b.minus(a)))
    return z
@native
def early(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        z += s.t(R(a, b.minus(a)))
        if z > 9.0:
            return z
    return -z
@native
def caught(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        try:
            z += s.t(R(a, b.minus(a)))
        except ValueError:
            z += 100.0
    return z
@native
def foreign(ss: list[S], a: V, b: V, f: object) -> float:
    z = 0.0
    for s in ss:
        z += s.t(R(a, b.minus(a)))
        if s.c.x == 2.0:
            f(a, b)
    return z
@native
def objects(ss: list[object], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        z += s.t(R(a, b.minus(a)))
    return z
@native
def dropped(ss: list[object], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        o = s.make()
        z += s.t(R(a, b.minus(a)))
        o = None
    return z
@native
def appended(ss: list[S], a: V, b: V) -> list[float]:
    out: list[float] = []
    for s in ss:
        out.append(s.t(R(a, b.minus(a))))
    return out
@native
def dies(ss: list[S], xs: list[object], a: V, b: V) -> float:
    z = 0.0
    k = 0
    for s in ss:
        z += s.t(R(a, b.minus(a)))
        xs[k] = None
        k += 1
    return z
@native
def twice(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    for s in ss:
        z += s.t(R(a, b.minus(a))) * s.t(R(b, a.minus(b)))
    return z
@native
def same(r: R) -> R:
    return r
@native
def remembered(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    last: R | None = None
    for s in ss:
        r = R(a, b.minus(a))
        if last is not None and last is r:
            z += 1000.0
        z += s.t(r)
        last = r
    return z
@native
def same_after(r: R, k: int) -> R:
    s = 0
    for i in range(k):
        for j in range(i):
            if (i * j + s) % 7 == 3:
                s += i ^ j
            elif s % 5 == 2:
                s -= i & j
            else:
                s = s * 3 % 1000 + j
    if s < 0:
        raise ValueError("below")
    return r
@native
def handed_back(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    last: R | None = None
    for s in ss:
        r = R(a, b.minus(a))
        if last is not None and last is r:
            z += 1000.0
        z += s.t(r)
        last = same_after(r, 3)
    return z
@native
def returned(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    last: R | None = None
    for s in ss:
        r = same(R(a, b.minus(a)))
        if last is not None and last is r:
            z += 1000.0
        z += s.t(r)
        last = r
    return z
@native
def vector(ss: list[S], a: V, b: V) -> float:
    z = 0.0
    last: V | None = None
    for s in ss:
        v = R(a, b.minus(a)).v
        if last is not None and last is v:
            z += 1000.0
        z += v.x
        last = v
    return z
'''
AFTER = '''
class Odd:
    """Not compiled: does something with what it gets"""
    kept = []
    def __init__(self, k, c): self.k, self.c = k, c
    def t(self, r):
        if self.k == "keep": self.kept.append(r)
        if self.k == "vector": self.kept.append(r.v)
        if self.k == "write": r.n = 7
        if self.k == "point": r.p.x += 2.0
        if self.k == "seen": self.kept.append(r.n)
        return r.v.x + r.n + r.p.x
    def make(self):
        return Dies(self.c)
class Below(S):
    """An S that is not compiled"""
    def t(self, r):
        r.p.x += 2.0
        return r.v.x
class Below2(S):
    def t(self, r):
        r.v.y += 2.0
        Odd.kept.append(r.v)
        return r.v.y
class Dies:
    def __init__(self, c): self.c = c
    def __del__(self): self.c.x += 1.0
def bump(a, b): a.x += 3.0
def other(a, b):
    S.t = lambda self, r: r.v.x * 1000
def swap(a, b):
    V.minus = lambda self, o: V(1.0, 2.0)
'''


def look(x, seen):
    """x with everything in it, and which objects are the same"""
    t = type(x).__name__
    if t in ("V", "R", "S", "Odd", "Below", "Below2"):
        if id(x) in seen:
            return f"#{seen[id(x)][0]}"
        seen[id(x)] = len(seen), x
        return t, *(look(getattr(x, f), seen) for f in {"V": "xy", "R": ("p", "v", "n"), "S": ("c", "last"), "Below": ("c",), "Below2": ("c",), "Odd": ("c",)}[t])
    return [look(y, seen) for y in x] if isinstance(x, (list, tuple)) else x


def play(m):
    S, V, Odd, out = m.S, m.V, m.Odd, []
    own = {c: dict(c.__dict__) for c in (S, V)}

    def go(name, ss, a, b, *more):
        Odd.kept.clear()
        try:
            r = getattr(m, name)(ss, a, b, *more)
        except Exception as e:
            r = type(e).__name__, str(e)
        out.append((name, look([r, a, b, list(ss), Odd.kept], {})))
        for c, x in (S, "t"), (V, "minus"):
            if c.__dict__[x] is not own[c][x]:
                setattr(c, x, own[c][x])
    ss = lambda n=5: [S(V(float(i), 1.0)) for i in range(n)]
    for n in 0, 1, 5:
        for f in "plain", "nested", "inner", "field", "below", "held", "spoiled", "parts", "whole", "some", "early", "caught", "appended", "twice", "remembered", "returned", "handed_back", "vector":
            go(f, ss(n), V(1.0, 2.0), V(3.0, 5.0))
            big = V(3.0, 5.0)
            big.x = 3e6                              # (making something of it raises an exception)
            go(f, ss(n), V(1.0, 2.0), big)
        same = V(1.5, 2.0)
        go("plain", ss(n), same, same)
        go("parts", ss(n), same, same)
    for cs in (S, m.Below, S, S), (m.Below2, S, S, m.Below, S), (m.Below, m.Below, S), (S, S, m.Below2, m.Below2, S):
        for f in "plain", "nested", "some", "early", "caught", "appended", "twice", "whole":
            go(f, [c(V(k + 2.0, 1.0)) for k, c in enumerate(cs)], V(1.0, 2.0), V(3.0, 5.0))
    for ks in (0, 1, 0, 0), (1, 1, 1, 1), (0, 0, 1, 0):
        a = V(1.0, 2.0)
        r = m.dies(ss(4), [m.Dies(a) if k else 1.5 for k in ks], a, V(3.0, 5.0))
        out.append(("dies", r, a.x))
    for kinds in ("keep",), ("vector",), ("write", "seen"), ("point",), ("seen",), ("keep", "write", "seen", "point", "vector"):
        c = V(4.0, 4.0)
        xs = [x for k in kinds for x in (S(V(1.0, 1.0)), Odd(k, c), Odd(k, c), S(V(2.0, 1.0)))]
        go("objects", xs, V(1.0, 2.0), V(3.0, 5.0))
        a = V(1.0, 2.0)
        go("dropped", [Odd(k, a) for k in kinds for _ in range(3)], a, V(3.0, 5.0))
    for n in 0, 1, 5:                                # (last: once a method was replaced, less is taken for granted)
        for f in m.bump, m.other, m.swap:
            go("foreign", ss(n), V(1.0, 2.0), V(3.0, 5.0), f)
    return out


def one(way):
    """One way, in a process of its own: a method that was replaced is remembered by its name"""
    from fastpy.core import once
    made, old = set(), once.once

    def watched(*a):
        r = old(*a)
        made.update(f for f, line in r[0])
        return r
    once.once = watched
    with tempfile.TemporaryDirectory() as d:
        m = sys.modules["n" + way] = types.ModuleType("n" + way)
        m.__file__ = os.path.join(d, way + ".py")
        src = "from __future__ import annotations\nfrom fastpy import native\n" + f"__fastpy_exact__ = {way == 'exact'}\n" + (SRC if way != "python" else SRC.replace("@native\n", "")) + AFTER
        with open(m.__file__, "w") as f:
            f.write(src)
        exec(compile(src, m.__file__, "exec"), m.__dict__)
        print(repr((play(m), made)))


def main():
    got, bad = {}, 0
    ps = {way: subprocess.Popen([sys.executable, __file__, way], stdout=subprocess.PIPE, text=True) for way in ("python", "default", "exact")}
    for way, p in ps.items():
        out = p.communicate()[0]
        if p.returncode:
            print("FAILED", way, p.returncode)
            return 1
        got[way] = ast.literal_eval(out.replace("set()", "()"))
    for way in "default", "exact":
        for a, b in zip(got["python"][0], got[way][0], strict=True):
            if a != b:
                bad += 1
                print(f"FAILED {way}\n  python {str(a)[:500]}\n  here   {str(b)[:500]}")
        made = got[way][1]
        lost, wrong = {"plain", "nested", "some", "early", "caught", "parts", "whole", "held", "appended", "twice", "dies"} - set(made), {"field", "below", "spoiled", "inner"} & set(made)
        if lost or wrong:
            bad += 1
            print("FAILED", way, "not made once:", lost, "made once:", wrong)
    print(f"test_once: {'FAILED' if bad else 'all passed'} ({len(got['python'][0])} calls; made once in {len(got['default'][1])} and {len(got['exact'][1])} functions)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(one(sys.argv[1]) if sys.argv[1:] else main()))
