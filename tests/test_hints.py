"""Standard type hints as the only change: native list/dict storage, inferred local lists, ordinary lists as arguments."""
from __future__ import annotations
import os, subprocess, sys, types
here = os.path.dirname(os.path.abspath(__file__)); root = os.path.dirname(here); sys.path.insert(0, root)
from fastpy import *
from fastpy import engine
@native
class P:
    x: int
    w: list[float]
@native
def sieve(n: int) -> list[int]:
    f = [True] * (n + 1)
    out = []
    for i in range(2, n + 1):
        if f[i]:
            out.append(i)
            for j in range(i * i, n + 1, i): f[j] = False
    return out
@native
def mat(n: int) -> list[list[float]]:
    a: list[list[float]] = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n): a[i][j] = i * j / 2
    a[0] = [1.0] * n
    return a
@native
def cnt(n: int) -> dict[int, int]:
    d: dict[int, int] = {}
    for x in [i * i % 7 for i in range(n)]: d[x] = d.get(x, 0) + 1
    return d
@native
def widen(n: int):
    a = [0] * n; a[1] = 1.5; b = [1, 2]; b.append(n); c = []
    return a[0], a[1], b[2], len(c)
@native
def fields(n: int):
    p = P(n, [1.0] * n); p.w = [2.0, 3.0]; p.w[1] += p.x
    return p.w[1], p.x
@native
def words(k: int) -> dict[str, int]:
    ws: list[str] = [str(i % 3) for i in range(k)]
    d: dict[str, int] = {w: 0 for w in ws}
    for w in ws: d[w] += 1
    return d
@native
def rows(n: int):
    m: list[list[int]] = [[i + j for j in range(n)] for i in range(n)]
    s = 0
    for i in range(n):
        r = m[i]; m[i], m[0] = m[0], m[i]
        for j in range(n): s += m[i][j] * r[j]
    return s
@native
def bytesum(b: bytes, s: str) -> int:
    t = 0
    for c in b: t = t * 3 + c
    for i in range(len(s)): t += ord(s[i]) * (i + 1)
    return t
bad = 0
g = {k: getattr(v, "func", v) for k, v in globals().items()}
class PP:
    def __init__(self, x, w): self.x, self.w = x, w
g["P"] = PP
for f, a in [(sieve, (50,)), (mat, (4,)), (cnt, (30,)), (widen, (5,)), (fields, (4,)), (words, (10,)), (rows, (6,)), (bytesum, (b"abc", "h\u00e9llo")), (bytesum, (b"", "\u6f22x"))]:
    want, got = repr(types.FunctionType(f.func.__code__, g)(*a)), repr(f(*a))
    if want != got: bad += 1; print("MISMATCH", f.__name__, a, want, got)
for i in engine.Unit.of(globals()).fns.values():
    if i.bad: bad += 1; print("not compiled:", i.name, i.bad)
def rss():
    return int(open("/proc/self/statm").read().split()[1]) * 4
for _ in range(200): rows(60); mat(60); words(500)
r0 = rss()
for _ in range(1500): rows(60); mat(60); words(500)
if rss() - r0 > 2000: bad += 1; print("LEAK", rss() - r0, "kB")
p = os.path.join(here, "hints_plain.py"); env = {**os.environ, "PYTHONPATH": root}
a = subprocess.run([sys.executable, p], capture_output=True, text=True).stdout
b = subprocess.run([sys.executable, "-m", "fastpy", p], capture_output=True, text=True, env=env).stdout
if a != b or not a: bad += 1; print("python -m fastpy differs:\n", a, b)
print("hints:", "FAILED" if bad else "all passed"); sys.exit(bool(bad))
