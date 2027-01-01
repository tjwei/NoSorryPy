"""A function that ends without `return`, `is` between things that cannot be the same object, and when the old value of a variable goes away: as in Python, in the default and exact mode,
and in the older compiler that takes what the newer one cannot (`older...`).

python tests/test_ends.py"""
import contextlib
import io
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = '''
class V:
    x: float
    def __init__(self, x: float): self.x = x
class D:
    n: int
    def __init__(self, n: int): self.n = n
    def __del__(self): print("gone", self.n)
class H:
    d: D
    def __init__(self, d: D): self.d = d
def a(r: float | None, v: V) -> int: return (1 if r is v else 0) + (2 if r is not v else 0)
def b(r: float | None, v: V | None) -> int: return (1 if r is v else 0) + (2 if r is not v else 0)
def c(r: int | None, v: list[int] | None) -> int: return (1 if r is v else 0) + (2 if v is not r else 0)
def d(r: bool, v: str | None) -> int: return 1 if v is r else 0
def e(r: float, v: V) -> bool: return v is r
def t(n: int) -> float | None:
    if n > 2: return n * 0.5
def u(n: int) -> object:
    if n > 2: return n
def w(n: int) -> list[int] | None:
    for i in range(n):
        if i == 3: return [i]
def x(n: int) -> object:
    try:
        if n: return 5
    finally:
        n += 1
def newer(n: int) -> object:
    h = H(D(n))
    h = H(D(n + 1))
    print("middle")
    h = H(D(h.d.n + 1))
    print("end")
def older(n: int, r: float | None, s: float | None) -> object:
    if (r is None) is not (s is None) or r is not s:
        print("different")
    h = H(D(n))
    h = H(D(n + 1))
    print("middle")
    h = H(D(h.d.n + 1))
    print("end")
    return None
def older_loop(n: int, r: float | None, s: float | None) -> object:
    if r is not s:
        print("different")
    for i in range(n):
        h = D(i)
        print("one")
        h = D(i + 10)
        print("two")
        d = [D(i + 20)]
        d = [D(i + 30), *d]
        print(len(d))
    return n
'''


def play(m):
    v = m.V(1.0)
    print(m.a(1.0, v), m.a(None, v), m.b(1.0, v), m.b(None, v), m.b(None, None), m.b(2.0, None), m.c(1, [1]), m.c(None, None), m.c(None, [1]), m.d(True, "a"), m.d(False, None), m.e(1.0, v))
    for k in range(3):
        print(m.t(k * 2), m.u(k * 2), m.w(k * 4), m.x(k))
        m.newer(k)
        m.older(k, None, 1.0)
        m.older_loop(k, None, 1.0)


def main():
    out, bad = {}, 0
    from fastpy import engine
    with tempfile.TemporaryDirectory() as tmp:
        for way in "python", "default", "exact":
            m = sys.modules["e" + way] = types.ModuleType("e" + way)
            m.__file__ = os.path.join(tmp, way + ".py")
            src = f"from __future__ import annotations\nfrom fastpy import native\n__fastpy_exact__ = {way == 'exact'}\n" + (SRC if way == "python" else SRC.replace("\ndef ", "\n@native\ndef ").replace("\nclass ", "\n@native\nclass "))
            with open(m.__file__, "w") as f:
                f.write(src)
            exec(compile(src, m.__file__, "exec"), m.__dict__)
            with contextlib.redirect_stdout(io.StringIO()) as said:
                play(m)
            out[way] = said.getvalue()
            if way != "python":
                u = engine.Unit.of(vars(m))
                old = {i.name for jf, i in u.fns.items() if jf not in u.core}
                if old != {"older", "older_loop"}:
                    bad += 1
                    print("FAILED", way, "not compiled by fastpy/core:", old)
    for way in "default", "exact":
        if out[way] != out["python"]:
            bad += 1
            print(f"FAILED {way}\n--- python\n{out['python']}\n--- here\n{out[way]}")
    print(f"test_ends: {'FAILED' if bad else 'all passed'} ({len(out['python'].splitlines())} lines)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
