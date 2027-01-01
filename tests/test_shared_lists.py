"""Ordinary lists that compiled code gets as copies (bridge.py), while other code looks at them, changes them or waits for their objects to go away.

python tests/test_shared_lists.py"""
import os
import subprocess
import sys
import tempfile

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEN = '''import sys
L=[1,2,3]; G=[[1],[2]]; DD={1:2}; out=[]
def show(k): out.append((k,list(L),[list(r) for r in G],dict(DD)))
def change(): L.append(77); G[0].append(8)
@native
def f1(x: list[int]) -> int:
    x.append(4)
    show(1)
    return len(x)
@native
def f2(g: list[list[int]]) -> int:
    g[0].append(5)
    show(2)
    return len(g[0])
@native
def f3(d: dict[int,int]) -> int:
    d[5] = 6
    show(3)
    return len(d)
@native
def f4(x: list[int]) -> int:
    change()
    return len(x)
@native
def f5(x: list[int]) -> int:
    n = len(x)
    L.append(5)
    return n * 100 + len(x)
@native
def f6(x: list[int]) -> int:
    x.append(9)
    raise ValueError("x")
@native
def f7(x: list[int], y: list[int]) -> int:
    x.append(9)
    return len(y)
K=[10,20,30]
@native
def f9(x: list[int]) -> int:
    x[0] = 5
    return K[0] + x[0]
@native
def f10(x: list[int]) -> int:
    print("hi", len(x))
    return len(x)
class O: pass
o=O(); o.l=L
@native
def f11(o: object, x: list[int]) -> int:
    x.append(6)
    return len(o.l)
import time
from bisect import bisect
log = []
@native
def f17(x: list[int], k: int) -> int:
    log.append(k)
    x.append(k)
    log.append(k + 1)
    return len(x)
@native
def f18(g: list[list[int]], k: int) -> int:
    log.append(k)
    g[0].append(k)
    return len(g[0])
@native
def f15(x: list[int], b: object = bisect) -> int:
    x.append(100)
    return b(x, 50) + len(x)
@native
def f16(x: list[int], b: object = bisect) -> int:
    return f15(x) + f15(x, b)
def bad(x, v): L.append(-5); return 1
from time import perf_counter as pc
@native
def f12(x: list[int]) -> int:
    t = time.perf_counter() + pc()
    x.append(3)
    print("q", len(x), t > 0)
    return len(x) + (t < 0)
class Out:
    def __init__(s): s.o = sys.stdout
    def write(s, t): L.append(1); return s.o.write(t)
    def flush(s): pass
def f13(x):
    sys.stdout = Out()
    r = f12(x)
    sys.stdout = sys.stdout.o
    return r
def f14(x):
    old = time.perf_counter
    time.perf_counter = lambda: L.append(5) or old()
    r = f12(x)
    time.perf_counter = old
    return r
for f,a in ((f17,([1],5)),(f17,(log,6)),(f17,([2],5)),(f18,([[1],[2]],7)),(f18,([log],7)),(f18,([[1],log],8)),(f15,(L,)),(f15,(L,bad)),(f15,(L,)),(f16,(L,)),(f16,(L,bad)),(f12,(L,)),(f13,(L,)),(f12,(L,)),(f14,(L,)),(f9,(K,)),(f10,(L,)),(f11,(o,L)),(f1,(L,)),(f2,(G,)),(f3,(DD,)),(f4,(L,)),(f5,(L,)),(f6,(L,)),(f7,(L,L))):
    try: r=f(*a)
    except Exception as e: r=type(e).__name__
    show((f.__name__,r))
for o in out: print(o)
print(log)
'''
GONE = '''gone=[]
@native
class T:
    n: int
    def __init__(self, n: int) -> None:
        self.n = n
@native
class D:
    n: int
    t: T
    def __init__(self, n: int, t: T) -> None:
        self.n = n
        self.t = t
    def __del__(self) -> None:
        gone.append(self.n)
@native
def lose(ds: list[D]) -> None:
    ds.clear()
@native
def a1(p: T, ds: list[D]) -> int:
    d = D(7, p)
    lose(ds)
    return 1
@native
def a2(p: T, ds: list[D]) -> int:
    d = D(7, p)
    ds[0] = D(10, p)
    return 1
@native
def a3(p: T, ds: list[D]) -> int:
    d = D(7, p)
    ds.clear()
    return 1
@native
def a4(p: T, ds: list[D]) -> int:
    s = p.n
    if p.n:
        d = D(7, p)
        lose(ds)
    return s
@native
def a5(p: T, ds: list[D], g: list[list[int]] = [[1]]) -> int:
    d = D(7, p)
    lose(ds)
    return 1
@native
def a6(p: T, ds: list[D], a: list[T] = []) -> int:
    d = D(7, p)
    lose(ds)
    return 1
@native
def a7(p: T, ds: list[D], g: list[list[int]], k: int) -> int:
    d = ds[0]
    ds[:] = [d]
    g[0].append(k)
    return len(ds) + d.n
def go():
    for f in (a1, a2, a3, a4, a5, a6, lambda p, ds: a7(p, ds, [[1]], 3)):
        p = T(1); gone.clear(); ds = [D(i, p) for i in range(3)]
        print(f.__name__, f(p, ds), gone)
        ds = None
go()
'''
COUNT = """
import atexit, sys
from fastpy import bridge
n = [0]
old = bridge.copy_back
def count(memo):
    n[0] += any(o is not x for o, x in memo.values())
    old(memo)
bridge.copy_back = count
atexit.register(lambda: print(n[0], file=sys.stderr))
"""


def run(path, src):
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([sys.executable, "-W", "ignore", path], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": top})
    assert not r.returncode, r.stderr
    return r.stdout, r.stderr


with tempfile.TemporaryDirectory() as d:
    for name, src in ("seen", SEEN), ("gone", GONE):
        head = "from __future__ import annotations\n"
        want = run(f"{d}/plain.py", head + "native = lambda x: x\n" + src)[0]
        for exact in "", "__fastpy_exact__ = True\n":
            have, err = run(f"{d}/{name}{len(exact)}.py", head + exact + "from fastpy import native\n" + COUNT + src)
            for x, y in zip(want.splitlines(), have.splitlines(), strict=True):
                assert x == y, f"{name} {exact}\nPython {x}\nfastpy {y}"
            copies = int(err.splitlines()[-1])
            assert copies > 1 or name == "gone", copies                # the way that is tested here is really taken
            print(f"{name}{' exact' if exact else ''}: {len(want.splitlines())} lines, {copies} calls with copies: ok")
