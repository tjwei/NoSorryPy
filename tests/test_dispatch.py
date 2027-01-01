"""Methods that only the classes below have, and conditions that run other code before a number stops fitting in 64 bits.

python tests/test_dispatch.py"""
import os
import sys
import tempfile
import types
import warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = '''
LOG = []
class Odd:
    def __init__(self, n):
        self.n = n
    def __bool__(self):
        LOG.append(("true?", self.n))
        return self.n % 3 != 0
    def __ne__(self, x):
        LOG.append(("other?", self.n, x))
        return [0] * (x % 3)
@native
class Shape:
    n: int
    def __init__(self, n: int) -> None:
        self.n = n
    def both(self, k: int) -> int:
        self.start(k)
        return self.size(k) + self.n
    def none(self) -> int:
        return self.nowhere()
@native
class Square(Shape):
    def start(self, k: int) -> None:
        LOG.append(("square", k))
    def size(self, k: int) -> int:
        self.n += 1
        return self.n * k
@native
class Big(Square):
    def size(self, k: int) -> int:
        self.n += 2
        return self.n * k * 4611686018427387904
@native
class Text(Shape):
    def start(self, k: int) -> None:
        self.n -= 1
    def size(self, k: int) -> int:
        return self.n - k
class Later(Shape):
    def start(self, k):
        LOG.append(("later", k))
    def size(self, k):
        return k * 0.5
@native
def total(ss: list[object], k: int) -> int:
    t = 0
    for s in ss:
        t += s.both(k)
    return t
@native
def cond(ss: object, k: int, o: Shape) -> int:
    t = 0
    for s in ss:
        if s and o.size(k) != 5:
            t += 1
        if s != k and o.size(k) > 2:
            t += 10
        while not s or s != k and o.size(k + 1) > 3:
            t += 100
            break
    return t
BASE = 3 * 7 - 1
def float_(x):
    return 5.0
@native
class C:
    A = 32
    B = 1
    m1 = (B << A - 2) + ((B << A - 2) - B)
    m2 = B << A // 2
    dm1 = 1.0 / float(m1)
    neg = -BASE % 7
    inv = ~A | 5
    big = B << 70
    huge = 2 ** 63 - 1
    over = huge + B
    A = 4
    late = A * 2
    other = float_(A)
    def get(self, k: int) -> object:
        return self.m1 + k, self.m2 * k, self.dm1 * k, self.neg, self.inv, self.big, self.huge, self.over, self.late, self.other, C.late + BASE
@native
def scaled(c: C, k: int) -> float:
    return c.dm1 * k + c.m1
'''
WANT = {"Shape.both", "total", "cond", "Square.size", "Big.size", "Text.size", "C.get", "scaled"}


def go(d, native, exact):
    path = os.path.join(d, f"t{native}{exact}.py")
    with open(path, "w") as f:
        f.write("from __future__ import annotations\nfrom fastpy import native\n" + f"__fastpy_exact__ = {exact}\n" * native + (SRC if native else SRC.replace("@native\n", "")))
    m = sys.modules["m"] = types.ModuleType("m")
    m.__file__ = path
    with open(path) as f:
        exec(compile(f.read(), path, "exec"), m.__dict__)
    g, out = m.__dict__, {}
    for turn in range(2):                            # (what is compiled changes after the first surprise)
        for name in ("Square", "Big", "Text", "Later", "Shape"):
            for k in (0, 1, 2, 3, 7):
                for what in ("both", "total", "cond", "none"):
                    g["LOG"].clear()
                    o = g[name](k * 5 - 3)
                    try:
                        r = o.both(k) if what == "both" else o.none() if what == "none" else g["total"]([o, g["Text"](2), g["Square"](1)], k) if what == "total" else g["cond"]([g["Odd"](x) for x in range(4)], k, o)
                    except Exception as e:
                        r = type(e).__name__, str(e)
                    out[name, k, what, turn] = repr(r), list(g["LOG"]), o.n
    c = g["C"]()
    for k in (0, 3, -5):
        out["consts", k] = repr((c.get(k), g["scaled"](c, k))), [], 0
    g["C"].m1, g["C"].late, g["C"].dm1 = 5, 2.5, 7.5
    out["changed", 0] = repr((c.get(2), g["scaled"](c, 2))), [], 0
    left = {}
    if native:
        from fastpy import engine
        left = {i.name: str(i.bad)[-300:] for i in engine.Unit.of(g).fns.values() if i.bad}
    return out, left


def main():
    bad = 0
    with tempfile.TemporaryDirectory() as d, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        python, _ = go(d, False, False)
        for exact in (True, False):
            native, left = go(d, True, exact)
            for k, a in python.items():
                b = native[k]
                if a != b and not (not exact and ("native int overflow" in b[0] or k[0] == "Later")):          # (documented: 64 bits, and other types than announced)
                    bad += 1
                    bad < 6 and print(f"FAILED {k} exact={exact}\n  python {a}\n  native {b}")
            if exact and WANT & set(left):
                bad += 1
                print("FAILED: not compiled", {k: left[k] for k in WANT & set(left)})
    print("test_dispatch: FAILED" if bad else f"test_dispatch: all passed ({len(python)} calls)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
