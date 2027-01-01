"""Module variables, defaults that name them and aliases of methods in compiled code: like Python, also after a change.  python tests/test_modvars.py"""
import subprocess
import sys
import tempfile

SRC = '''from __future__ import annotations
import math, sys
from fastpy import native, typed
A: list[int] = typed("list[int]", [3, 1, 2])
B: list[str] = ["x", "y"]
K = len(B) * 10
T: tuple[int, str] = (5, "q")
D: dict[str, int] = typed("dict[str, int]", {"a": 1})
@native
class P:
    v: int
    def __init__(self, v: int = K):
        self.v = v
Q: P = P(4)
@native
def f(n: int, xs: list[int] = A, s: str = "k", k: int = K) -> int:
    push = xs.append
    pop = xs.pop
    r = math.sqrt
    for i in range(n):
        push(i)
    t = 0
    while len(xs) > 3:
        t += pop()
    return t + int(r(16.0)) + k + len(s)
@native
def g() -> int:
    a, b = T
    return len(B) + a + len(b) + A[0] + K + Q.v + D["a"]
@native
def many(n: int) -> int:
    t = 0
    for i in range(n):
        for x in A:
            t += x
        for y in B:
            t += len(y)
        z = Q
        w = T
        t += z.v + w[0]
    return t
@native
def h() -> int:
    return f(5) + f(3, k=1) + P().v
def show(w, *fs):
    for x in fs:
        try: print(w, x.__name__, x())
        except Exception as e: print(w, x.__name__, type(e).__name__)
me = sys.modules[__name__]
print(f(4), f(4, [1, 2, 3], "zz", 0)); show("first", g, h)
import sys
def counts(): return [sys.getrefcount(x) for x in (A, B, Q, T, D)]
many(3); r = counts(); print(many(1000)); print(r == counts())
B.append("z"); A[0] = 9; Q.v = 100; D["a"] = 50; show("contents", g, h)
setattr(me, "K", 7); show("K", g, h); print(f(1))
setattr(me, "B", [1, 2, 3, 4]); show("B", g, h)
setattr(me, "A", [5]); show("A", g, h); print(f(2))
delattr(me, "T"); show("T", g, h)
@native
def alias(xs: list[int], c: bool) -> int:
    add = xs.append
    add(1)
    if c:
        xs = [7]
    add(2)
    return len(xs)
@native
def late(c: bool) -> int:
    xs: list[int] = []
    if c:
        push = xs.append
    push(3)
    return len(xs)
print(alias([1, 2], True), alias([1, 2], False), late(True)); show("late", lambda: late(False))
'''

CHANGING = '''from __future__ import annotations
import sys
from fastpy import native
T: int = 0
NAME: str = "a"
XS: list[str] = []
F: float = 0
@native
class Node:
    v: int
    def __init__(self, v: int):
        global T
        self.v = v
        T += v
CUR: Node | None = None
@native
def tick(n: int) -> int:
    global T, NAME, XS, CUR, F
    for i in range(n):
        T += 1
        NAME = NAME + "b"
        XS.append(NAME)
        F = F + 0.5
    CUR = Node(T)
    T, F = T * 2, 1.5
    return T + len(XS) + CUR.v
@native
def read() -> str:
    global XS
    XS = XS[1:]
    return f"{T} {NAME} {len(XS)} {CUR.v if CUR is not None else -1} {F}"
@native
def both(T: int) -> int:
    return T + len(NAME)
@native
def swap(k: int) -> int:
    global CUR
    c = CUR
    CUR = None
    s = 0
    for i in range(k):
        CUR = Node(i)
        s += CUR.v
    return s + c.v
print(tick(3), T, NAME, XS, F, CUR.v)
print(read(), both(5), swap(10), T, CUR.v)
NAME = "zz"; T = 100; XS = ["q"]
print(tick(2), read())
del T
try: tick(1)
except NameError as e: print(e)
T = "x"
def rc(): return sys.getrefcount(XS), sys.getrefcount(NAME), sys.getrefcount(CUR)
T = 1; swap(3); r = rc(); [swap(5) for _ in range(100)]; print(r == rc())
'''


def run(src, mode):
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write(src)
        f.flush()
        p = subprocess.run([sys.executable, f.name], capture_output=True, text=True, env={**__import__("os").environ, "FASTPY_MODE": mode})
        return p.stdout + "\n".join(p.stderr.splitlines()[-2:])


a = run(SRC, "native") if len(sys.argv) < 2 else run(SRC + "from fastpy.core import units\nprint(units.why)\n", "native")
b = run(SRC, "off")
if len(sys.argv) > 1:
    print(a)
first = run(SRC.split("def show")[0] + "print(h(), g())\nfrom fastpy.core import units\nprint(units.stats['functions'], units.why)\n", "native")
ok = a == b or len(sys.argv) > 1
if not ok:
    print("compiled:\n" + a + "\nPython:\n" + b)
if not first.endswith("6 {}\n"):
    ok = False
    print("not all compiled:", first)
a, b = run(CHANGING, "native"), run(CHANGING, "off")
if a != b or not run(CHANGING.split("print(tick")[0] + "tick(1)\nfrom fastpy.core import units\nprint(units.stats['functions'], units.why)\n", "native").endswith("5 {}\n"):
    ok = False
    print("changing variables:\n" + a + "\nPython:\n" + b)
print("test_modvars:", "all passed" if ok else "FAILED")
sys.exit(not ok)
