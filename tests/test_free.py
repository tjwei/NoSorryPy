"""Functions of numbers run without the GIL when there are other threads: the same answers and exceptions, and others go on meanwhile"""
import array
import os
import resource
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastpy import buffer, native, u8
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
expect("a function that reads a list", listed(list(range(2_000_000))) == 1999999000000 and runs() == n + 1)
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
    "@native\ndef f(xs: list[int]) -> int:\n    s = 0\n    for x in xs:\n        s += x\n    return s\n": True,
    "@native\ndef f(xs: list[int]) -> int:\n    s = 0\n    for i in range(len(xs)):\n        s += xs[i]\n        xs[i] = s\n    return s\n": False,
    "@native\ndef f(xs: list[str]) -> int:\n    s = 0\n    for x in xs:\n        s += len(x)\n    return s\n": False,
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


# what a call is given and only reads
@native
class Pair:
    left: list[int]
    right: list[int]
    k: int

    def __init__(self, n: int) -> None:
        self.left = [0] * n
        self.right = self.left
        self.k = 0


@native
def put(p: Pair, v: int) -> None:
    for i in range(len(p.left)):
        p.left[i] = v
    p.k = v


@native
def even(xs: list[int], rounds: int) -> int:
    """How often two items next to each other are different"""
    s = 0
    for k in range(rounds):
        for i in range(1, len(xs)):
            s += xs[i] ^ xs[i - 1]
        s += xs[0] ^ xs[len(xs) - 1]
    return s


@native
def evens(m: list[list[int]], rounds: int) -> int:
    s = 0
    for k in range(rounds):
        for r in m:
            s += even(r, 1) + (r[0] ^ m[0][0])
    return s


@native
def pairs(p: Pair, rounds: int) -> int:
    s = 0 if p.left is p.right else 1000
    for k in range(rounds):
        s += even(p.left, 1) + even(p.right, 1) + (p.left[0] ^ p.k)
    return s


@native
def floats(xs: buffer[float], rounds: int) -> float:
    s = 0.0
    for k in range(rounds):
        for i in range(1, len(xs)):
            s += abs(xs[i] - xs[i - 1])
    return s


@native
def total(xs: buffer[u8], rounds: int) -> int:
    s = 0
    for k in range(rounds):
        for x in xs:
            s += x ^ k
    return s


@native
def plane(xs: buffer[float, 2], rounds: int) -> float:
    s = 0.0
    for k in range(rounds):
        for i in range(xs.shape[0]):
            for j in range(xs.shape[1]):
                s = s * 0.5 + xs[i, j]
    return s


N = 2000
ones, zeros = [1] * N, [0] * N
plain, pair, arr = [0] * N, Pair(N), array.array("d", zeros)
rows = [pair.left, pair.right, pair.left]
both = array.array("d", ones), array.array("d", zeros)
stop, changed = False, [0]


def change():                                        # each of these happens in one moment, as far as Python can see
    k = 0
    while not stop:
        k += 1
        plain[:] = ones if k & 1 else zeros
        put(pair, k & 1)
        arr[:] = both[k & 1]
        changed[0] += 1
        time.sleep(0.0002)


t = threading.Thread(target=change)
t.start()
for name, f in {"list": lambda: even(plain, 2000), "native list": lambda: even(pair.left, 2000), "list of lists": lambda: evens(rows, 700), "object": lambda: pairs(pair, 1000), "buffer": lambda: floats(arr, 1000)}.items():
    f()
    n, c = runs(), changed[0]
    got = [f() for _ in range(20)]
    expect(f"{name}: seen in one moment: {got[:4]}", got == [0] * 20)
    expect(f"{name}: without the GIL ({runs() - n})", runs() - n >= 15)
    expect(f"{name}: changed meanwhile ({changed[0] - c})", changed[0] - c >= 10)
stop = True
t.join()

data = bytes(range(256)) * 50
t = threading.Thread(target=lambda: [time.sleep(0.001) for _ in range(400)])
t.start()
n = runs()
expect("bytes", total(data, 200) == total(bytearray(data), 200) == total(memoryview(data), 200) == sum(x ^ k for k in range(200) for x in range(256)) * 50)
try:
    import numpy as np
    a = np.arange(60000.0).reshape(200, 300)
    for x in (a, a[::-2, 3::7], a.T, np.asfortranarray(a), a[:0]):
        s = plane(np.ascontiguousarray(x), 9)
        expect(f"an array with gaps, {x.strides}", plane(x, 9) == s == plane.__wrapped__(x, 9) if hasattr(plane, "__wrapped__") else plane(x, 9) == s)
except ImportError:
    pass
around = [[1, 2]]
around.append(around)
expect(f"a list that holds itself: {outcome(evens, around, 1)}", outcome(evens, around, 1)[0] == "TypeError")
expect("nothing in it", outcome(even, [], 3) == ("IndexError", "list index out of range") and evens([], 3) == 0)
t.join()
expect(f"all copies are gone: {runtime().own_count()}", runtime().own_count() == 0)


# tables that a call makes for itself, and that it is given
@native
def walk(n: int, seed: int) -> int:
    """A set in the order of Python, after many changes, and dicts"""
    s: set[int] = set()
    at: dict[tuple[int, int], int] = {}
    rows: dict[int, list[int]] = {}
    x = seed
    for i in range(n):
        x = (x * 1103515245 + 12345) % 2147483648
        k = (x >> 8) % 3000 - 1500
        if i % 3 == 2:
            s.discard(k)
        elif i % 50 == 1:
            s.add(k << 40)
        else:
            s.add(k)
        at[k % 50, i % 7] = at.get((k % 50, i % 7), 0) + i
        if k in rows:
            rows[k].append(i)
        else:
            rows[k] = [i]
        if len(rows) > 2000:
            del rows[k]
    t = len(s)
    for v in s:
        t = (t * 31 + v) % 1000000007
    for (a, b), c in at.items():
        t = (t * 31 + a * 7 + b + c) % 1000000007
    for k, r in rows.items():
        t = (t * 31 + k + len(r) + r[0]) % 1000000007
    return t


@native
def same_all(d: dict[int, int], s: set[int], rounds: int) -> int:
    """How many values of d are different from that of 0, and is s as big as d[0] says?"""
    t = 0
    for k in range(rounds):
        for v in d.values():
            t += v ^ d[0]
        t += 0 if len(s) == d[0] else 1
    return t


@native
def alike(n: int) -> int:
    """Keys that are different and have the same hash: -1 and -2, and v and v + 2**61 - 1; and a dict where much is deleted"""
    d: dict[tuple[int, int], int] = {}
    s: set[tuple[int, int]] = set()
    u: set[int] = set()
    for i in range(n):
        for k in range(-3, 3):
            d[k, i] = k
            s.add((i, k))
            u.add(k + i % 2 * 2305843009213693951)
    t = len(d) * 1000003 + len(s) * 1009 + len(u)
    for (a, b), c in d.items():
        t += a ^ c
    e: dict[int, int] = {}
    for i in range(n * 8):
        k = i * i % 97
        if i % 3 and k in e:
            del e[k]
        else:
            e[k] = e.get(k, 0) + i
            t += e[k] * 7 % 31
    return t * 100 + len(e)


@native
def rubbish(n: int) -> int:
    """Makes much that is not used for long"""
    t = 0
    for i in range(n):
        xs = [i] * 1000
        d = {i: xs}
        s = {(i, 1)}
        t += len(d[i]) + len(s)
    return t


def plain_walk(n, seed):
    return WALK["walk"](n, seed)


WALK = {}
source = open(__file__).read()
exec(source[source.index("def walk("):source.index("def plain_walk(")].replace("@native", ""), WALK)
walk(1, 1)                                           # (compiled now: until then, threads run it in Python)
want = [plain_walk(n, n) for n in (0, 10, 3000, 40000)]
n = runs()
with ThreadPoolExecutor(4) as ex:
    for got in ex.map(lambda _: [walk(n, n) for n in (0, 10, 3000, 40000)], range(6)):
        expect(f"tables: {got} {want}", got == want)
expect(f"without the GIL: {runs() - n}", runs() - n >= 10)
both = [dict.fromkeys(range(500), k) for k in range(30)], [set(range(k)) for k in range(30)]
alike(1), rubbish(1)
n = runs()
with ThreadPoolExecutor(2) as ex:
    expect("the same hash", list(ex.map(alike, [2000] * 4)) == [WALK["alike"](2000)] * 4)
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    expect("much rubbish", list(ex.map(rubbish, [100000] * 2)) == [100100000] * 2)
    used = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before
    expect(f"it goes away at once: {used >> 10} MB", used < 100 << 10)
expect(f"without the GIL: {runs() - n}", runs() - n >= 5)
expect("given tables", same_all(both[0][7], both[1][7], 5000) == 0 and same_all(both[0][7], both[1][8], 3) == 3)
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
