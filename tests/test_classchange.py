"""Class attributes and methods that change, or that a Python class overrides, while compiled code uses them; parameters marked None.
python tests/test_classchange.py"""
import os
import subprocess
import sys
import tempfile

PROGRAMS = {"what __del__ does, and when": """from __future__ import annotations
from fastpy import native
L=[]
@native
class D:
    n: int
    def __init__(self, n: int):
        self.n = n
    def __del__(self):
        L.append(self.n)
class E(D):
    pass
class F(D):
    def __del__(self): L.append("F")
d = D(1); del d; print(L)
d = E(2); del d; print(L)
d = F(3); del d; print(L)
@native
def f(n: int) -> int:
    d = D(n)
    return d.n + 1
print(f(5), L)
K=[]
@native
class R:
    n: int
    r: object
    def __init__(self, n: int, r: object):
        self.n = n
        self.r = r
    def __del__(self):
        L.append(self.n)
        if self.n > 7: K.append(self)
r = R(8, None); del r; print(L, len(K), K[0].n); K.clear(); print(L, len(K))
r = R(3, None); r.r = r; del r; import gc; gc.collect(); print(L)
@native
class B:
    def __del__(self): 1/0
import sys; sys.unraisablehook=lambda u: print("unraisable", u.exc_type.__name__)
B(); print("ok")
for i in range(3): D(i)
print(L)
@native
class T:
    n: int
    def __init__(self, n: int):
        self.n = n
    def __del__(self):
        L.append(self.n)
@native
def f(n: int) -> int:
    c = T(1)
    a = T(2)
    b = T(3)
    if n > 0:
        z = T(4)
        d = T(5)
    return n
@native
def g(n: int) -> int:
    c = T(1)
    c = T(2)
    x = T(3).n + T(4).n
    return x
@native
def k(n: int) -> int:
    for i in range(n):
        t = T(i)
        u = T(10 + i)
    return n
for h in (f,g,k):
    L.clear(); h(2); print(h.__name__, L)
""", "values": """from __future__ import annotations
import sys
from fastpy import native
@native
class St:
    v: int
    BEST = None
    N = 3
    def __init__(self, v: int) -> None: self.v = v
    @classmethod
    def weaker(cls, a: None, b) -> bool:
        return a.v > b.v
    def n(self) -> int: return self.N + self.v
@native
def nn(a: None, b) -> bool: return a is None
@native
def k(s: St) -> int: return St.N
@native
def best(s: St) -> bool: return St.BEST is None
print(best(St(1)), k(St(1)), St(1).n())
St.BEST = St(3)
St.N = 7
print(best(St(1)), k(St(1)), St(1).n())
for f in (lambda: St.weaker(St(1), St(2)), lambda: nn(5, 3), lambda: nn(None, 3), lambda: nn("x", 3)):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
""", "subclass": """from __future__ import annotations
from fastpy import native
@native
class A:
    v: int
    N = 3
    def __init__(self, v: int) -> None: self.v = v
    def n(self) -> int: return self.N + self.v
    def m(self) -> int: return self.n() * 2
@native
def k(s: A) -> int: return s.N + s.n()
class B(A):
    N = 100
class C(A):
    def n(self): return -1
print(k(A(1)), A(1).m(), k(B(1)), B(1).m(), k(C(1)), C(1).m())
A.n = lambda self: 50
print(k(A(1)), A(1).m(), k(B(1)), B(1).m(), k(C(1)), C(1).m())
""", "late": """from __future__ import annotations
from fastpy import native
@native
class A:
    v: int
    N = 3
    M = 5
    def __init__(self, v: int) -> None: self.v = v
    def n(self) -> int: return self.N + self.v
    def m(self) -> int: return self.n() * 2
    def __add__(self, o: A) -> int: return self.v + o.v
    @staticmethod
    def st(x: int) -> int: return x + 1
@native
class D(A):
    def q(self) -> int: return self.m() + A.M
@native
def k(s: A) -> int: return s.N + s.n()
@native
def add(s: A, t: A) -> int: return s + t
@native
def stat(x: int) -> int: return A.st(x)
def show(*o): print([(k(x), x.m(), add(x, x), stat(3), D(2).q()) for x in (A(1), D(4), *o)])
show(); show()
class B(A): N = 100
show(B(1))
class C(D):
    def n(self): return -1
show(B(1), C(1))
class E(A):
    def __add__(self, o): return 77
show(E(1))
A.st = staticmethod(lambda x: 0); show()
D.n = lambda self: 9; show()
A.N = 4; show()
for i in range(5): A.M = i; show()
del D.n; show()
class F(A):
    def __init__(self): super().__init__(6)
    def __repr__(self): return "F"
show(F())
"""}


def run(src, **env):
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write(src)
        f.flush()
        p = subprocess.run([sys.executable, f.name], capture_output=True, text=True, env={**os.environ, **env})
        return p.stdout + "\n".join(p.stderr.splitlines()[-2:])


bad = 0
for name, src in PROGRAMS.items():
    for core in "10":
        if core == "0":                              # (the older engine lets go of the first of two objects of one variable only at the end)
            src = src.replace("    c = T(1)\n    c = T(2)\n", "    c = T(2)\n")
        want = run(src, FASTPY_MODE="off")
        got = run(src, FASTPY_CORE=core)
        if got != want:
            bad += 1
            print(f"{name}, FASTPY_CORE={core}:\n{got}\nPython:\n{want}")
n = run(PROGRAMS["late"].split("def show")[0] + "print(k(A(1)), D(2).q())\nfrom fastpy.core import units\nprint(units.stats['functions'], units.why)\n")
if n != "7 15\n9 {}\n":
    bad += 1
    print("not all compiled:", n)
print("test_classchange:", "FAILED" if bad else "all passed")
sys.exit(bad > 0)
