"""Functions of numbers run without the GIL when there are other threads: the same answers and exceptions, and others go on meanwhile"""
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastpy import native
from fastpy.core import driver
from fastpy.core.runtime import runtime

failed = 0


def expect(what, good):
    global failed
    if not good:
        failed += 1
        print("FAILED:", what)


@native
def work(n: int, m: int) -> int:
    s = 0
    for i in range(1, n):
        s += (i * i + 3) % m
        s ^= i
    return s


@native
def divide(n: int, at: int) -> int:
    s = 0
    for i in range(n):
        s += 1000 // (i - at)
    return s


@native
def grow(n: int, by: int) -> int:
    s = 1
    for i in range(n):
        s = s * by + i
        if i % 64 == 63:
            s = 1
    return s


@native
def halves(n: int, x: float) -> float:
    s = 0.0
    for i in range(1, n):
        s += x / i
    return s


@native
def short(n: int) -> int:
    s = 0
    for i in range(n):
        s += i ^ 3
    return s


@native
def listed(xs: list[int]) -> int:
    s = 0
    for x in xs:
        s += x
    return s


def runs():
    return runtime().gil_count()


def outcome(f, *a):
    try:
        return f(*a)
    except Exception as e:
        return type(e).__name__, str(e)


jobs = [(work, 300000 + k, 97 + k) for k in range(8)] + [(divide, 200000, -1 - k) for k in range(4)] + [(divide, 200000, 150000 + k) for k in range(4)] + \
       [(halves, 300000, 1.5 * k) for k in range(4)] + [(grow, 200000, 1), (grow, 200000, 2)]
alone = [outcome(*j) for j in jobs]
expect("one thread keeps the GIL", os.environ.get("FASTPY_FREE") == "always" or runs() == 0)
expect("there are exceptions among them", sum(type(x) is tuple for x in alone) >= 4)
with ThreadPoolExecutor(4) as ex:
    for _ in range(10):
        n = runs()
        expect("the same in several threads", list(ex.map(lambda j: outcome(*j), jobs)) == alone)
        expect(f"the GIL was let go of ({runs() - n} times)", runs() - n >= len(jobs) - 4)
    where = []
    def line():
        try:
            divide(200000, 1000)
        except ZeroDivisionError as e:
            t = e.__traceback__
            while t.tb_next:
                t = t.tb_next
            where.append((t.tb_frame.f_code.co_name, t.tb_lineno))
    ex.submit(line).result()
    line()
    expect(f"the traceback {where}", len(where) == 2 and where[0] == where[1] and where[0][0] == "divide")

# others go on meanwhile
ticks, stop = [0], False
def tick():
    while not stop:
        ticks[0] += 1
        time.sleep(0.0005)
t = threading.Thread(target=tick)
t.start()
time.sleep(0.01)
n = 20_000_000
while True:                                          # long enough to see it
    a, s = ticks[0], time.perf_counter()
    work(n, 97)
    s, a = time.perf_counter() - s, ticks[0] - a
    if s > 0.1:
        break
    n *= 4
expect(f"another thread went on: {a} rounds in {s:.2f} s", a > 20)
n = runs()
for _ in range(5000):
    short(10)
expect(f"short ones keep the GIL: {runs() - n} of 5000", runs() - n < 50 or os.environ.get("FASTPY_FREE") == "always")
n = runs()
short(50_000_000)
short(50_000_000)
expect("a long call after many short ones", runs() - n >= 1)
n = runs()
listed(list(range(200000)))
expect("a function with a list keeps it", runs() == n)
stop = True
t.join()

# what may not run without the GIL
HEAD = "from fastpy import native\n"
for src, good in {
    "@native\ndef f(n: int) -> int:\n    s = 0\n    for i in range(n):\n        s += i\n    return s\n": True,
    "@native\ndef g(n: int) -> int:\n    s = 0\n    for i in range(n):\n        s ^= i\n    return s\n@native\ndef f(n: int) -> int:\n    return g(n) + 1\n": True,
    "@native\ndef f(n: int) -> int:\n    return n + 1\n": False,
    "@native\ndef f(n: int) -> int:\n    for i in range(n):\n        print(i)\n    return n\n": False,
    "xs: list[int] = [1, 2]\n@native\ndef f(n: int) -> int:\n    s = 0\n    for i in range(n):\n        s += xs[0]\n    return s\n": False,
    "k: int = 0\n@native\ndef f(n: int) -> int:\n    global k\n    for i in range(n):\n        k += i\n    return k\n": False,
    "@native\ndef f(xs: list[int]) -> int:\n    s = 0\n    for x in xs:\n        s += x\n    return s\n": False,
    "@native\ndef f(n: int) -> int:\n    xs = [0]\n    for i in range(n):\n        xs[0] += i\n    return xs[0]\n": True,
    "@native\ndef f(n: int) -> str:\n    s = 0\n    for i in range(n):\n        s += i\n    return 'a'\n": False,
    "@native\ndef f(n: int) -> int:\n    if n < 2:\n        return n\n    s = 0\n    for i in range(3):\n        s += i\n    return f(n - 1) + f(n - 2) + s\n": True,
    "@native\nclass P:\n    x: int\n@native\ndef f(n: int) -> int:\n    p = P(0)\n    for i in range(n):\n        p.x += i\n    return p.x\n": True,
    "@native\nclass P:\n    x: int\n    def __del__(self) -> None:\n        print(1)\n@native\ndef f(n: int) -> int:\n    p = P(0)\n    for i in range(n):\n        p.x += i\n    return p.x\n": False,
    "@native\nclass P:\n    x: str\n@native\ndef f(n: int) -> int:\n    p = P('a')\n    for i in range(n):\n        p.x = 'b'\n    return n\n": False,
    "@native\ndef f(n: int) -> int:\n    s = 0\n    for i in range(n):\n        s += len(str(i))\n    return s\n": False,
}.items():
    funcs, diags, m = driver.build(HEAD + src, "x.py")
    expect(f"compiled: {diags}\n{src}", funcs is not None)
    if funcs is not None and good is not None:
        expect(f"{'f' in m.free} for\n{src}", ("f" in m.free) == good)


# what a call makes for itself
@native
class Node:
    value: int
    kids: list[int]

    def __init__(self, value: int) -> None:
        self.value = value
        self.kids = [value] * 3


@native
def makes(n: int, at: int) -> int:
    grid = [[0] * 8 for _ in range(8)]
    found: list[int] = []
    nodes = [Node(k) for k in range(4)]
    for i in range(n):
        grid[i % 8][i * 3 % 8] += i
        grid[i % 8] = grid[(i + 1) % 8]
        found.append(i)
        if len(found) > 50:
            found = [found.pop(), 7]
            same = [found] * 3
            same.extend(same)
            same[1] = [i]
            same = [same[5], same[1]]
            found = [same[0][0], same[1][0], len(same[0])]
        node = Node(i)
        nodes[i % 4] = node
        node.kids[i % 3] += nodes[(i + 1) % 4].kids[0]
        if i == at:
            return grid[9][0]
    return sum(map_(grid)) + len(found) + nodes[1].kids[1]


@native
def map_(grid: list[list[int]]) -> list[int]:
    out: list[int] = []
    for row in grid:
        out.extend(row)
    return out


@native
def down_(n: int) -> int:
    xs = [n] * 2
    return xs[1] + down_(n - 1) if n else 0


want = [outcome(makes, 30000, -1), outcome(makes, 30000, 25000), outcome(down_, 3000), outcome(down_, 10**7), outcome(makes, 30000, -1)]
expect(f"exceptions among them: {want}", want[1][0] == "IndexError" and want[3][0] == "RecursionError")
n = runs()
with ThreadPoolExecutor(4) as ex:
    got = list(ex.map(lambda k: [outcome(makes, 30000, -1), outcome(makes, 30000, 25000), outcome(down_, 3000), outcome(down_, 10**7), outcome(makes, 30000, -1)], range(8)))
expect(f"own lists and objects: {[x for g in got for x, y in zip(g, want) if x != y][:3]}", got == [want] * 8)
expect(f"without the GIL ({runs() - n})", runs() - n >= 24)
expect(f"all of them are gone: {runtime().own_count()}", runtime().own_count() == 0)


# two threads that each run native code which calls Python, which calls native code: the limit of one stack is not that of the other
@native
def down(n: int, f: object) -> int:
    f()
    if n == 0:
        return 0
    return down(n - 1, f) + 1


def wait():
    barrier.wait()
    short(5)
    barrier.wait()


def deep():
    for _ in range(40):
        try:
            got.append(down(20, wait))
        except Exception as e:
            got.append(repr(e))
            return


got, barrier = [], threading.Barrier(2, timeout=3)
t = threading.Thread(target=deep)
t.start()
deep()
t.join()
expect(f"deep calls in two threads: {[x for x in got if x != 20][:2]}", got == [20] * 80)
print("test_free:", "failed" if failed else "ok")
sys.exit(failed > 0)
