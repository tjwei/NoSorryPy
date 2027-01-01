"""Functions that return `float | None`: the number itself comes back, and an object is made only where one is needed (core/bare.py).

python tests/test_bare.py"""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = '''
LOG = []
@native
class S:
    r: float
    def __init__(self, r: float):
        self.r = r
    def hit(self, x: float) -> float | None:
        d = self.r * self.r - x * x
        if d < 0:
            return None
        return d
@native
def twice(s: S, x: float) -> float | None:
    if x > 100.0:
        return s.hit(x - 100.0)
    t = s.hit(x)
    return None if t is None else t * 2.0
@native
def same(x: float | None) -> float | None:
    return x
@native
def a1(k: int) -> float:
    s = S(5.0)
    t = 0.0
    for i in range(k * 3):
        h = s.hit(i * 1.0)
        if h is not None and h > 0.5:
            t += h
    return t
@native
def a2(k: int) -> object:
    s = S(5.0)
    return [s.hit(i * 1.0) for i in range(k * 2)], twice(s, k * 2.0), twice(s, 100.0 + k), same(s.hit(1.0))
@native
def a3(k: int) -> float:
    s = S(5.0)
    try:
        return s.hit(k * 1.0) + 1.0
    except TypeError:
        return -1.0
@native
def a4(k: int) -> object:
    s = S(5.0)
    x = [k, 2]
    y: object = bigone(k, x)
    return y, x[0], x[1]
@native
def bigone(k: int, x: list[int]) -> float | None:
    x[0] = 7
    m = k * 4611686018427387904
    x[1] = k
    if m == 0:
        return None
    return m / 2.0
@native
def rec(n: int, x: float) -> float | None:
    if n == 0:
        return x if x > 1.0 else None
    r = rec(n - 1, x + 0.25)
    return r if r is None else r + 1.0
@native
def a5(k: int) -> object:
    return rec(k, 0.0), S(3.0).hit(1.0), (rec(2, 0.9) or 0.0) + 1.0
@native
class D:
    n: int
    def __init__(self, n: int):
        self.n = n
    def __del__(self):
        LOG.append(self.n)
@native
def cleans(k: int) -> float | None:
    d = D(k)
    return None if k % 3 == 0 else k * 0.5
@native
def a6(k: int) -> object:
    x = cleans(k)
    LOG.append("after")
    y = cleans(k + 1) is None
    return [x, y, cleans(k + 2)]
@native
def field(s: list[float | None]) -> float | None:
    return s[0]
@native
def a7(k: int) -> object:
    xs: list[float | None] = [k * 0.5, None]
    y: object = field(xs)
    z: object = xs[0]
    return y is z
class Whole:
    def size(self, x):
        return 3 if x > 0 else None
@native
def deep(o: object, n: int) -> float:
    if n > 0:
        r = deep(o, n - 1)
        return r
    x: float = o.size(1.0)
    return x
@native
def shallow(o: object) -> float | None:
    y = deep(o, 2)
    return y
@native
def perhaps(o: object, x: float) -> float | None:
    y: float | None = o.size(x)
    return y
@native
def a8(k: int) -> object:
    y: object = Whole()
    return deep(y, k), shallow(y), perhaps(y, k - 3.0), perhaps(y, 1.0)
'''
WANT = {"S.hit", "twice", "bigone", "rec", "cleans", "shallow", "perhaps"}      # not: same, field (they return an object that somebody has already)


def go(d, native, exact):
    name = f"m{native:d}{exact:d}"
    m = types.ModuleType(name)
    m.__file__ = os.path.join(d, name + ".py")
    sys.modules[name], g, out = m, m.__dict__, {}
    text = "from __future__ import annotations\n" + (f"from fastpy import native\n__fastpy_exact__ = {exact}\n" if native else "native = lambda x: x\n") + SRC
    with open(m.__file__, "w") as f:
        f.write(text)
    exec(compile(text, m.__file__, "exec"), g)
    for f in [x for x in g if x[0] == "a" and x[1:].isdigit()]:
        for k in range(8):
            g["LOG"].clear()
            try:
                r = repr(g[f](k))
            except Exception as e:
                r = repr(e)
            out[f, k] = r, list(g["LOG"])
    if native:
        from fastpy import engine
        for i in engine.Unit.of(g).fns.values():
            if i.bad:
                out[i.name, "compiled"] = str(i.bad)[-200:]
    return out


def main():
    from fastpy.core import bare
    old, found, bad = bare.bare, set(), 0

    def seen(funcs, *args):
        r = old(funcs, *args)
        found.update(n for n, f in funcs.items() if f.ret == ("rec", "int", "float"))
        return r
    bare.bare = seen
    with tempfile.TemporaryDirectory() as d:
        python = go(d, False, False)
        for exact in (True, False):
            found.clear()
            native = go(d, True, exact)
            for k in {**python, **native}:
                if k[0] == "a8" and not exact:           # (3 becomes 3.0 there)
                    continue
                a, b = python.get(k), native.get(k)
                if a != b and not (not exact and b and "native int overflow" in str(b[0])):
                    bad += 1
                    bad < 4 and print(f"FAILED {k} exact={exact}\n  python {a}\n  native {b}")
            if found != WANT - ({"perhaps"} if not exact else set()):         # (without `exact`, what an unknown method gives is only tested where it is used)
                bad += 1
                print("FAILED: these functions return the number itself:", sorted(found), "exact", exact)
    print("test_bare: FAILED" if bad else f"test_bare: all passed ({len(python)} calls)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
