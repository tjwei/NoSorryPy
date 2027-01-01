"""`match` in compiled code (core/match.py): the same as in Python, and compiled by the new way.

python tests/test_match.py"""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = '''
LOG = []
class Odd:
    def __init__(self, n): self.n = n
    def __eq__(self, x):
        LOG.append((self.n, x))
        return self.n == x
@native
class Circle:
    __match_args__ = ("r",)
    r: float
    name: str
    def __init__(self, r: float, name: str):
        self.r = r
        self.name = name
@native
class Box:
    __match_args__ = ("w", "h")
    w: int
    h: int
    inner: object
    def __init__(self, w: int, h: int, inner: object):
        self.w, self.h = w, h
        self.inner = inner
@native
class Small(Box):
    pass
@native
def area(s: object) -> float:
    match s:
        case Circle(r=r) if r > 10.0:
            return -1.0
        case Circle(r):
            return r * r * 3.0
        case Small(1, 1):
            return 0.5
        case Box(w, h, inner=None):
            return w * h * 1.0
        case Box(inner=Circle(r=0.0) | None):
            return -2.0
        case Box(inner=Box(w=w)):
            return w + 100.0
        case None:
            return 0.0
        case _:
            raise TypeError("shape")
@native
def number(n: int) -> str:
    match n:
        case 0:
            return "zero"
        case 1 | 2 | 3:
            return "few"
        case -1:
            return "minus"
        case k if k > 100:
            return "many"
        case k:
            return str(k)
@native
def pair(a: int, b: int) -> int:
    match a, b:
        case 0, 0:
            return 0
        case 0, y:
            return y
        case (1 | 2) as x, y if y > x:
            return x * 100 + y
        case (x, 7):
            return -x
        case (1, 2, 3):
            return 99
    return a * b
@native
def loop(xs: list[int]) -> int:
    t = 0
    for x in xs:
        match x % 5:
            case 0:
                t += 1
            case 1 | 2:
                t += 10
                continue
            case 3 if x > 20:
                break
            case _:
                pass
        t += 1000
    return t
@native
def text(s: str) -> int:
    match s:
        case "add" | "plus": return 1
        case "sub": return 2
        case "": return 3
    return 4
@native
def kind(x: object) -> object:
    match x:
        case None: return "none"
        case True | False: return "bool"
        case int(n) if n > 5: return ("big", n)
        case int(): return "int"
        case float(f): return ("float", f)
        case str() as s: return ("str", s)
        case 3: return "three"
        case _: return "other"
@native
def twice(o: object) -> int:
    match f(o):
        case 1: return 1
        case 2: return 2
    return 3
def f(o):
    LOG.append("f")
    return o
@native
def grow(n: int, k: int, seen: list[int]) -> int:
    t = 1
    for i in range(n):
        seen.append(i)
        match i % 3:
            case 0 if t > 0:
                t = t * k
            case 1:
                t = t + 1
            case _:
                t = t * 2 - i
    return t
def main():
    C, B, S = Circle, Box, Small
    out = []
    def put(g, *a):
        LOG.clear()
        try:
            v = repr(g(*a))
        except Exception as e:
            v = type(e).__name__ + str(e)
        out.append((g.__name__, v, repr(LOG)))
    for s in C(2.0, "a"), C(11.0, "b"), B(2, 3, None), S(1, 1, None), S(2, 2, None), B(1, 1, C(0.0, "")), B(1, 1, C(1.0, "")), B(1, 1, B(7, 1, None)), None, 5, "x":
        put(area, s)
    for n in (0, 1, 3, -1, -2, 50, 100, 101): put(number, n)
    for a in range(4):
        for b in (0, 1, 2, 5, 7): put(pair, a, b)
    put(loop, list(range(19))); put(loop, list(range(40))); put(loop, [])
    for s in ("add", "plus", "sub", "", "x"): put(text, s)
    for x in (None, True, 3, 6, 2.5, "s", [], Odd(3), Odd(4)): put(kind, x)
    for x in (1, 2, 3, 2.0, Odd(2), None): put(twice, x)
    for n, k in ((5, 3), (12, 7), (EXACT, 2**20)): seen = []; put(grow, n, k, seen); out.append(("seen", repr(seen), ""))
    return out
'''

NEW = "area", "number", "pair", "loop", "text", "kind", "grow"                 # these have to be compiled by the new way


def run(head, n):
    name = f"match_{n}"
    m = types.ModuleType(name)
    with tempfile.TemporaryDirectory() as d:
        m.__file__ = os.path.join(d, name + ".py")
        sys.modules[name] = m
        src = "from __future__ import annotations\n" + head + SRC
        with open(m.__file__, "w") as f:
            f.write(src)
        exec(compile(src, m.__file__, "exec"), m.__dict__)
        return m.main(), m


def main():
    from fastpy.core import resume, units
    taken = []
    old = resume.Resume.start
    resume.Resume.start = lambda self, *a: (taken.append(self.node.name), old(self, *a))[1]
    for back in "llvm", "c":
        os.environ["FASTPY_BACKEND"] = back
        for exact in 0, 1:
            size = f"EXACT = {30 if exact else 5}\n"
            want, _ = run(size + "native = lambda f: f\n", f"p{back}{exact}")
            got, m = run(size + f"from fastpy import native\n__fastpy_exact__ = {bool(exact)}\n", f"n{back}{exact}")
            for p, q in zip(want, got, strict=True):
                assert p == q, (back, exact, p, q)
            assert not (set(NEW) & set(units.why)), {n: units.why[n] for n in NEW if n in units.why}
    assert "grow" in taken, taken                    # Python goes on in the middle of a loop with a `match`
    print(f"test_match: {4 * len(want)} calls ok, Python took over {len(taken)} times")


if __name__ == "__main__":
    main()
