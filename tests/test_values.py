"""range as a value, print with keyword arguments, functions of other modules: compiled code against Python.  python tests/test_values.py"""
import os
import subprocess
import sys
import tempfile

SRC = '''from __future__ import annotations
import io
import random
import sys
import time as clock
from random import randint, choice
from fastpy import native, typed
@native
def one(n: int) -> int:
    r = range(n)
    s = 0
    for i in r: s += i
    n = 0
    for i in r:
        for j in r: s += i * j
    return s + sum([k for k in r])
@native
def three(a: int, b: int) -> list[int]:
    r = range(a, b, -2)
    return [x for x in r]
@native
def mixed(n: int, last: int | None) -> list[int]:
    out: list[int] = []
    free = range(n) if last is None else [last, last + 1]
    for i in free:
        if i == 3: continue
        if i == 7: break
        out.append(i)
    else:
        out.append(-1)
    for i in free:
        out.append(i * 10)
    for i in (range(2) if n > 2 else range(5, 8)): out.append(i + 100)
    return out
@native
def nested(n: int, xs: list[int]) -> int:
    s = 0
    for k in range(3):
        it = xs if k == 1 else range(k, n)
        for a in it:
            for b in it: s += a * b + k
    return s
@native
def grows(xs: list[int], c: bool) -> list[int]:
    it = range(2) if c else xs
    for x in it:
        if len(xs) < 6: xs.append(x)
    return xs
def note(xs, x):
    xs.append(x)
    return x
@native
def show(xs: list[int], f: float) -> None:
    for x in xs: print(x, end=" ")
    print()
    print(xs, f, "a", sep="|", end="!\\\\n", flush=True)
    print(end="e\\\\n")
    print("none", sep=None, end=None, file=None)
@native
def dice(n: int) -> list[float]:
    random.seed(n)
    xs = list(range(5))
    random.shuffle(xs)
    return [random.random() + randint(1, 6) + choice(xs) + random.randrange(n) + random.uniform(1.0, 2.0)] + [float(x) for x in xs]
@native
def bad(n: int) -> int: return random.randrange(n)
@native
def later(n: int) -> bool:
    a = clock.perf_counter()
    clock.sleep(0.001)
    return clock.perf_counter() - a >= 0.001 and clock.time_ns() > 0
@native
def slow(n: int) -> int:
    r = range(n) if n > 2 else [5, 6]
    s = 0
    try:
        for i in r: s += i
    finally:
        s += 1
    return s
@native
class Poly:
    c: list[float]
    BASE = 3
    def __init__(self, c: list[float]) -> None: self.c = c
    def __call__(self, x: float, k: int = BASE) -> float:
        s = 0.0
        for a in self.c: s = s * x + a
        return s + k
    def __mul__(self, o: Poly) -> str:
        return "no " + str(type(o)) + str(type(1.5))
@native
def calls(ps: list[Poly], x: float) -> float:
    p = ps[0]
    return ps[1](x) + p(x, 1) + p(x, k=2) + Poly(ps[0].c)(2.0)
@native
def conv(n: float, w: int) -> list[str]:
    out: list[str] = []
    for i in range(w):
        x = n * i / 3
        y = x + 0.5
        x = int(x)
        if x == 2:
            x += 5
        out.append(str(x) + " " + str(y))
    n = int(n)
    n = n // 2
    s = w * 2
    s = str(s)
    return out + [s + str(n)]
seen = []
def plain(*a):
    seen.append([str(x) for x in a])
    a[0].append(9)
    return {}
@native
def tells(xs: list[int], x: float) -> int:
    plain(xs, x)
    plain(xs, len(xs))
    return len(xs) * 10 + xs[-1]
ps = [Poly(typed("list[float]", [1.0, 2.0])), Poly(typed("list[float]", [3.0]))]
print(calls(ps, 2.0), conv(3.7, 4), ps[0](1.0), ps[0] * ps[1])
class Sub(Poly):
    def __call__(self, x, k=0): return -1.0
print(calls([Sub(ps[0].c), ps[0]], 2.0))
plain = lambda xs, x: xs.append(int(x) + 3)
print(tells([1], 0.5))
Poly.__call__ = lambda self, x, k=5: 9.0
print(calls(ps, 2.0))
print(tells([1], 0.5), seen)
print(one(5), three(9, 2), mixed(4, None), mixed(9, None), mixed(1, 3), mixed(3, 7), nested(4, [2, 3]), slow(5), slow(1))
print(grows([1, 2, 3], True), grows([1, 2, 3], False))
show([1, 2], 1.5)
print(dice(10), dice(3), later(1))
for f in (lambda: bad(0),):
    try: f()
    except ValueError as e: print(e)
r = sys.getrefcount(random), sys.getrefcount(sys.stdout)
for _ in range(50): dice(4)
print((sys.getrefcount(random), sys.getrefcount(sys.stdout)) == r)
old = random.randrange
random.randrange = lambda n: 42
print(bad(5))
random.randrange = old
class random:
    randrange = staticmethod(lambda n: -7)
print(bad(5))
'''

OBJECTS = '''from __future__ import annotations
import io, sys
from fastpy import native, typed
@native
class Box:
    tag: int
    what: object
    def __init__(self, tag: int, what: object) -> None:
        self.tag = tag; self.what = what
    def get(self) -> object: return self.what
@native
def out(xs: list[int], f: object) -> int:
    for x in xs: print(x, end=";", file=f)
    if f is None: return 0
    return 1
@native
def thru(xs: list[int], f: object, n: int) -> object:
    y = f
    if n: return thru(xs, y, n - 1)
    out(xs, y)
    b = Box(n, y)
    b.what = b.get()
    b.tag += out(xs, None)
    return b.get()
@native
def odd(n: int) -> list[object]:
    r: list[object] = []
    r.append(n); r.append("s"); r.append(None); r.append((n, 1.5)); r.append(Box(1, 2).what)
    print(r[0], r[3], f"{r[1]}", str(r[2]))
    return r
@native
def dflt(x: object = None, y: object = 3) -> object: return y if x is None else x
s = io.StringIO()
print(thru(typed("list[int]", [1, 2]), s, 3) is s, s.getvalue(), odd(4), dflt(), dflt(2), dflt([1]), dflt(y="q"))
r = sys.getrefcount(s); [thru(typed("list[int]", []), s, 3) for _ in range(99)]; print(sys.getrefcount(s) - r)
b = Box(1, "x"); b.what = 5; print(b.what, b.get(), Box(2, None).get())
'''


def run(src, **env):
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write(src)
        f.flush()
        p = subprocess.run([sys.executable, f.name], capture_output=True, text=True, env={**os.environ, **env})
        return p.stdout + "\n".join(p.stderr.splitlines()[-3:])


ok = True
for src, core in ((SRC, "1"), (SRC, "0"), (OBJECTS, "1"), (OBJECTS, "0")):
    want, got = run(src, FASTPY_MODE="off"), run(src, FASTPY_CORE=core)
    if got != want:
        ok = False
        print(f"FASTPY_CORE={core}:\n{got}\nPython:\n{want}")
n = run(SRC.split("ps = [")[0] + "one(1)\nfrom fastpy.core import units\nprint(units.stats['functions'], sorted(units.why))\n")
if n != "16 []\n":
    ok = False
    print("compiled:", n)
print("test_values:", "all passed" if ok else "FAILED")
sys.exit(not ok)
