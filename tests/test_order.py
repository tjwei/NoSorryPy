"""x.f(g()): Python looks up x.f first, and g may replace it.  In plain Python, in the default mode and in exact mode the same has to come out.
python tests/test_order.py"""
import contextlib
import io
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = """
def tick(k):
    if k == 1:
        A.h = lambda self, x: x - 100
        A.s = staticmethod(lambda x: x - 1000)
        A.N = 50
    return 0
@native
class A:
    v: int
    N = 3
    def __init__(self, v: int) -> None:
        self.v = v
    def h(self, x: int) -> int:
        return self.v + x
    @staticmethod
    def s(x: int) -> int:
        return x * 2
@native
def f(p: A, k: int, xs: list[int]) -> int:
    xs.append(p.h(tick(k) + p.h(k)))
    y = p.h(3) + p.h(tick(0) + p.h(k)) + p.N
    return y + A.s(tick(0) + p.s(5))
@native
def g(p: A, k: int, xs: list[int]) -> int:
    return A.s(tick(k) + p.s(5)) + p.s(xs[0])
@native
def n(p: A, k: int, xs: list[int]) -> int:
    return p.N + tick(k) + p.N + A.N
o = A.__dict__["h"], A.__dict__["s"], A.N
for q in f, g, n:
    for k in 0, 1:
        xs = [7]
        print(q.__name__, k, q(A(5), k, xs), xs)
    A.h, A.s, A.N = o
class P:
    def m(self, x, y=0): return ("m", x, y)
def swap(o, k):
    if k: o.m = lambda x, y=0: ("new", x, y)
    return k
@native
def u(o: object, k: int) -> object:
    a = [o.m(swap(o, k)), o.m(1, y=swap(o, 0)), o.m(tick(0)), o.m(k)]
    return a
@native
def w(o: object, k: int) -> object:
    return o.none(swap(o, k))
@native
def z(o: object, k: int) -> object:
    return o.h(tick(k) + 1)
for k in 0, 1, 0, 1: print(u(P(), k))
q = P()
try: w(q, 1)
except AttributeError as e: print(e, "m" in q.__dict__)
for k in 0, 1: print(z(A(4), k))
"""


def main():
    out = {}
    with tempfile.TemporaryDirectory() as d:
        for way in "python", "default", "exact":
            m = sys.modules["o" + way] = types.ModuleType("o" + way)
            m.__file__ = os.path.join(d, way + ".py")
            src = "from __future__ import annotations\nfrom fastpy import native\n" + f"__fastpy_exact__ = {way == 'exact'}\n" + (SRC if way != "python" else SRC.replace("@native\n", ""))
            with open(m.__file__, "w") as f:
                f.write(src)
            with contextlib.redirect_stdout(io.StringIO()) as said:
                exec(compile(src, m.__file__, "exec"), m.__dict__)
            out[way] = said.getvalue().splitlines()
    bad = 0
    for way in "default", "exact":
        for a, b in zip(out["python"], out[way], strict=True):
            if a != b:
                bad += 1
                print(f"FAILED {way}\n  python {a}\n  here   {b}")
    from fastpy import engine
    left = [(m, i.name) for m in ("odefault", "oexact") for i in engine.Unit.of(vars(sys.modules[m])).fns.values() if i.bad and i.name in ("u", "w")]
    if left:
        bad += 1
        print("FAILED: not compiled", left)
    print(f"test_order: {'FAILED' if bad else 'all passed'} ({len(out['python'])} lines)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
