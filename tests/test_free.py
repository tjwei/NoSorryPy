"""Functions of numbers run without the GIL when there are other threads: the same answers and exceptions, and others go on meanwhile"""
import array
import ctypes
import gc
import importlib.util
import os
import resource
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastpy import bridge, buffer, native, u8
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
    "@native\ndef f(xs: list[str]) -> int:\n    s = 0\n    for x in xs:\n        s += len(x)\n    return s\n": True,
    "@native\ndef f(n: int) -> int:\n    xs = [0]\n    for i in range(n):\n        xs[0] += i\n    return xs[0]\n": True,
    "@native\ndef f(n: int) -> str:\n    s = 0\n    for i in range(n):\n        s += i\n    return 'a'\n": True,
    "@native\ndef f(n: int) -> int:\n    if n < 2:\n        return n\n    s = 0\n    for i in range(3):\n        s += i\n    return f(n - 1) + f(n - 2) + s\n": True,
    "@native\nclass P:\n    x: int\n@native\ndef f(n: int) -> int:\n    p = P(0)\n    for i in range(n):\n        p.x += i\n    return p.x\n": True,
    "@native\nclass P:\n    x: int\n    def __del__(self) -> None:\n        print(1)\n@native\ndef f(n: int) -> int:\n    p = P(0)\n    for i in range(n):\n        p.x += i\n    return p.x\n": False,
    "@native\nclass P:\n    x: str\n@native\ndef f(n: int) -> int:\n    p = P('a')\n    for i in range(n):\n        p.x = 'b'\n    return n\n": True,
    "@native\ndef f(n: int) -> int:\n    s = 0\n    for i in range(n):\n        s += len(str(i))\n    return s\n": True,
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
def ninth(a: str, b: str, c: str, d: str, e: str, f: str, g: str, h: str, i: str, n: int) -> str:
    for k in range(n):
        i = i if k else i
    return i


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

# strings, and objects that are given back
@native
class Two:
    a: list[int]
    b: list[int]
    name: str

    def __init__(self, a: list[int], b: list[int], name: str) -> None:
        self.a = a
        self.b = b
        self.name = name


@native
def count(t: str) -> dict[str, int]:
    d: dict[str, int] = {}
    for w in t.split():
        w = w.strip(",.").lower()
        d[w] = d.get(w, 0) + 1
    return d


@native
def longest(xs: list[str], k: int) -> str:
    """One of the arguments, or part of one, or something new"""
    best = ""
    for x in xs:
        if len(x) > len(best):
            best = x
    return best[:k]


@native
def itself(t: str, k: int) -> str:
    for c in t:
        if c == "!":
            k += 1
    return t if k else t + "."


@native
def weighed(t: str, k: int) -> str:
    """The argument itself, after enough work that it is worth a copy"""
    for c in t:
        k = (k * 31 + ord(c)) % 1000003
    return t if k >= 0 else "never"


@native
def twins(n: int) -> Two:
    a = [n, 2]
    for i in range(n):
        a.append(i)
    return Two(a, a, f"{n}:{n / 2}")


@native
def rows(n: int) -> list[list[int]]:
    r = [0, n]
    return [r if i % 2 else [i] for i in range(n)]


@native
def seen(t: str) -> set[str]:
    s: set[str] = set()
    for w in t.split():
        s.add(w)
    for i in range(200):
        s.add(str(i % 50 * 3))
        if i % 3 == 0:
            s.discard(str(i))
    return s


@native
def lengthen(n: int) -> str:
    """Adds to a string, while another name has an earlier one"""
    s = ""
    old = s
    for i in range(n):
        s += str(i % 10)
        if i == 1000:
            old = s
        if i % 1000 == 7:
            s += "中"
    return s + "|" + old


@native
def hashed(t: str) -> int:
    """A string that grows after its hash was needed"""
    parts: set[str] = set()
    for i in range(1, len(t)):
        parts.add(t[:i])
    s = ""
    n = 0
    for c in t:
        n += 1 if s in parts else 0
        s += c
        n += 1 if s in parts else 0
    return n


@native
def grouped(ws: list[str]) -> dict[str, list[str]]:
    d: dict[str, list[str]] = {}
    for w in ws:
        d.setdefault(w[:1], []).append(w)
        if len(w) > 1 and w in d:
            del d[w]
        d[w] = d[w[:1]]
    return d


@native
def overwritten(n: int) -> int:
    """Each list goes away when another one takes its place, or its key is deleted"""
    d: dict[str, list[int]] = {}
    e: dict[str, str] = {"x": ""}
    for i in range(n):
        d["a"] = [i] * 1000
        d["b"] = d["a"]
        del d["b"]
        e["x"] = "ab" * 500 + str(i)
    return len(d["a"]) + len(e["x"])


@native
def looked_up(d: dict[str, list[str]], e: dict[str, str], ws: list[str]) -> int:
    n = 0
    for w in ws:
        n += len(d.get(w, ws)) + len(e.get(w, w))
    for k, v in d.items():
        n = (n * 31 + len(k) + len(v)) % 1000003
    for k in set(d):
        n = (n * 31 + len(k)) % 1000003
    for k in set(set(d)):
        n = (n * 31 + len(k)) % 1000003
    return n


def plain(f):
    s = source[source.index(f"def {f.__name__}("):]
    exec(s[:s.index("\n\n\n")], e := {"Two": Two})
    return e[f.__name__]


text = "The quick brown fox, the lazy dog. Et cetera 中文 é " * 200
jobs = [(count, (text,)), (longest, (text.split(), 99)), (longest, (["abc", "de"], 2)), (itself, (text, 1)), (itself, (text, 0)), (rows, (50,)), (lengthen, (20000,)), (seen, (text,)), (hashed, (text[:300],)), (grouped, (text.split(),)),
        (looked_up, ({w: [w] * (i % 7) for i, w in enumerate(text.split())}, {w: w[::-1] for w in text.split()}, text.split()))]
for f, a in jobs + [(twins, (3,))]:
    f(*a)
want = [plain(f)(*a) for f, a in jobs]
n = runs()
with ThreadPoolExecutor(4) as ex:
    for _ in range(5):
        for (f, a), x, y in zip(jobs, ex.map(lambda j: j[0](*j[1]), jobs), want):
            expect(f"{f.__name__}{str(a)[:40]}", ([*x.items()] == [*y.items()]) if f is count else ([*map(list, x)] == y) if f is rows else [*x] == [*y] if f is seen else x == y)
    much, k = text * 30, runs()
    expect("the same object comes back", all(x is much for x in ex.map(weighed, [much] * 8, [1] * 8)))
    expect(f"and that without the GIL: {runs() - k}", runs() - k >= 4)
    p = ex.submit(twins, 3).result()
    expect("what was one object is one object", p.a is p.b and list(p.a) == [3, 2, 0, 1, 2] and p.name == "3:1.5")
    p.a.append(9)
    overwritten(1)
    with open("/proc/self/clear_refs", "w") as f:    # (the largest size so far is counted from now on)
        f.write("5")
    before, k = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, runs()
    expect("overwritten", list(ex.map(overwritten, [60000] * 6)) == [2005] * 6)
    used = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before
    expect(f"what is overwritten goes away: {used} KB", used < 60000)
    expect(f"overwritten without the GIL: {runs() - k}", runs() - k >= 3)
    x = ex.submit(grouped, ["ab", "ac", "b"]).result()
    expect(f"a dict of lists {x}", type(x) is dict and x["a"] is x["ab"] is x["ac"] and x == {"a": ["ab", "ac"], "ab": ["ab", "ac"], "ac": ["ab", "ac"], "b": ["b"]} and [*x] == ["a", "ab", "ac", "b"])
    x = ex.submit(rows, 50).result()
    expect("the same in a list", x[1] is x[3] and x[0] is not x[2])
    s = ex.submit(seen, text).result()
    for k in range(2000):
        s.add(k)
        s.discard(str(k))
    expect("a set that can be changed", len(s) == 2000 + len({*want[7]} - {str(k) for k in range(2000)}))
    d = ex.submit(count, text).result()
    for k in range(2000):
        d[str(k)] = k
    del d["the"]
    expect("a dict that can be changed", len(d) == len(want[0]) + 1999 and d["fox"] == 200 and "the" not in d)


@native
def sets_go(n: int) -> int:
    """Each set goes away, also those that are made on the way, and what was in them"""
    s = {str(k) for k in range(100)}
    t = 0
    for i in range(n):
        u = {str(k) + "x" * 200 for k in range(i % 7, i % 7 + 90)}
        v = (s | u) - (s & u) ^ u
        v.update(u)
        v.intersection_update(u)
        w = v.pop()
        v.symmetric_difference_update(s)
        v.difference_update(u)
        u.clear()
        t += len(v) + len(w) + int(v <= s) + int(v.isdisjoint(u))
    return t


@native
def popped(s: set[int], n: int, long: int) -> set[int]:
    """Where the next pop of the caller begins depends on the ones here"""
    t = s | {n}
    k = 0
    for i in range(n):
        k ^= t.pop()
    for i in range(20):                              # (these come to stand before the place where the next pop begins)
        t.add(i)
    for i in range(long):                            # (so that it is worth it)
        k = (k * 3 + i) % 1000003
    return t if k < 1000003 else s.copy()


@native
def fewer(n: int) -> int:
    """A set that is much smaller than the one which is taken away from it: first what both have is found"""
    many, t = {k for k in range(2000)}, 0
    for i in range(n):
        few = {k for k in range(1900, 2000 + i % 3)}
        few -= many
        t += len(few)
    return t


@native
def same(n: int) -> int:
    """Numbers are made from those of a list, only to find that the set has them"""
    xs = [k + 5000 for k in range(1000)]
    s = {k for k in xs}
    for i in range(n):
        s.update(xs)
    return len(s)


sets_plain = {}
exec("def sets_go" + open(__file__).read().split("\ndef sets_go")[1].split("\n\n\n")[0], sets_plain)
with ThreadPoolExecutor(4) as ex:
    want = [sets_plain["sets_go"](2000)] * 4
    sets_go(1)
    with open("/proc/self/clear_refs", "w") as f:
        f.write("5")
    before, k = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, runs()
    expect("operators of sets", list(ex.map(sets_go, [2000] * 4)) == want)
    expect("a small set less a large one", fewer(3) == 3 and list(ex.map(fewer, [20000] * 3)) == [19999] * 3)
    expect("numbers that the set has", list(ex.map(same, [3000] * 3)) == [1000] * 3)
    used = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before
    expect(f"sets go away: {used} KB", used < 30000)
    class Info(ctypes.Structure):                    # (what malloc has given out; how much memory the process has says nothing if there was more before)
        _fields_ = [(f"x{i}", ctypes.c_size_t) for i in range(10)]
    (info := ctypes.CDLL(None).mallinfo2).restype = Info
    now = lambda: (lambda m: (m.x7 + m.x4) // 1024)(info())
    before = now()
    k2 = runs()
    expect("numbers of many calls", set(ex.map(fewer, [300] * 1000)) == {300})
    expect(f"most of them without the GIL: {runs() - k2}", runs() - k2 > 500)
    used = now() - before
    expect(f"numbers go away with their call: {used} KB", used < 30000)
    expect(f"nothing is left of them: {runtime().own_count()}", runtime().own_count() == 0)
    expect(f"sets without the GIL: {runs() - k}", runs() - k >= 2)
    want = {k * 7 % 101 for k in range(40)} | {20}
    for _ in range(20):
        want.pop()
    want.update(range(20))
    s, k = {k * 7 % 101 for k in range(40)}, runs()
    x = list(ex.map(popped, [s] * 8, [20] * 8, [300000] * 8))[-1]
    expect("pop goes on where it was", runs() - k >= 2 and type(x) is set and [x.pop() for _ in range(15)] == [want.pop() for _ in range(15)] and len(s) == 40)


@native
def constants(n: int) -> int:
    xs = ["a constant that is shared"] * 3
    for i in range(n):
        x = "a constant that is shared"
        xs[i % 3] = x
    return len(xs)


@native
def chosen(n: int) -> str:
    """A constant, which is the same object in all of Python"""
    for i in range(n):
        if i * i % 1000003 == 7:
            n += 1
    return "one_constant" if n >= 0 else ""


@native
def many(n: int) -> list[str]:
    xs: list[str] = []
    for i in range(n):
        xs.append("one_constant")
        xs.append(f"{i}")
        xs.append("2")
    return xs


chosen(1), many(1)                                  # (compiled now)
with ThreadPoolExecutor(4) as ex:
    k = runs()
    expect("the constant itself", all(x is sys.intern("one_constant") for x in ex.map(chosen, [3000000] * 8)))
    expect("the constants in a list", all(x[0] is x[3] is sys.intern("one_constant") and x[2] is sys.intern("2") and x[4] == "1" for x in ex.map(many, [30000] * 8)))
    expect(f"constants without the GIL: {runs() - k}", runs() - k >= (16 if os.environ.get("FASTPY_FREE") == "always" else 4))      # (the second is nearly all about making objects: it keeps the GIL after the first time)
names = [f"name_{i}" for i in range(400)]             # (more of them than the table has room for at first)
with open(path := os.path.join(tempfile.mkdtemp(), "names.py"), "w") as out:
    out.write("from fastpy import native\n@native\ndef all_names(n: int) -> list[str]:\n    xs: list[str] = []\n    for i in range(n):\n        xs = [" + ", ".join(map(repr, names)) + "]\n    return xs\n")
spec = importlib.util.spec_from_file_location("names", path)
spec.loader.exec_module(several_names := importlib.util.module_from_spec(spec))
several_names.all_names(1)
with ThreadPoolExecutor(4) as ex:
    k = runs()
    expect("many constants", all(len(x) == 400 and all(a is sys.intern(b) for a, b in zip(x, names)) for x in ex.map(several_names.all_names, [3000] * 8)))
    expect(f"many constants without the GIL: {runs() - k}", runs() - k >= 4)
constants(1)
constant = sys.intern("a constant that is shared")
before = sys.getrefcount(constant)
with ThreadPoolExecutor(4) as ex:
    expect("constants", list(ex.map(constants, [300000] * 8)) == [3] * 8)
expect(f"nobody counts a constant: {before} {sys.getrefcount(constant)}", sys.getrefcount(constant) == before)
expect(f"strings without the GIL: {runs() - n}", runs() - n >= (40 if os.environ.get("FASTPY_FREE") == "always" else 5))      # (else the short ones keep it)
del p, x, s, d
gc.collect()
@native
def several_results(n: int, b: bytes) -> tuple[Pair, list[Pair], str, Pair, int, list[int], bytes, list[int]]:
    """Objects that are in more than one of the results"""
    p, q, xs = Pair(1), Pair(2), [n]
    for i in range(n):
        xs.append(i * i % 7)
    return p, [p, q, p], "%05d|%-3s|%.2f" % (n, "a", n / 7), q, len(xs), xs, b"-".join([b, b[1:], b"%"]), xs


@native
def two_numbers(n: int) -> tuple[int, float]:
    t = 0
    for i in range(n):
        t ^= i * i
    return t, t / 2


@native
def too_large(n: int) -> tuple[list[str], list[int]]:
    """Fails when the first result is there already"""
    xs = [n]
    for i in range(n):
        xs.append(i)
    return [str(x) for x in xs], [x * 4611686018427387904 for x in xs]


k, nine, raw = runs(), "".join(["nin", "th"]), bytes([1, 2, 3])
with ThreadPoolExecutor(4) as ex:
    expect("the ninth argument itself", all(x is nine for x in ex.map(lambda _: ninth(*"abcdefgh", nine, 3000000), range(8))))
    for a, b, c, d, e, f, g, h in ex.map(several_results, [300000] * 8, [raw] * 8):
        expect("several results", a is b[0] is b[2] and d is b[1] and a is not d and f is h and (c, e) == ("300000|a  |42857.14", 300001) and f[:3] == [300000, 0, 1] and g == b"\1\2\3-\2\3-%")
    expect("several numbers", len({*ex.map(two_numbers, [300000] * 8)}) == 1)
    expect("a result that is too large", [outcome(too_large, 30000)] * 4 == list(ex.map(lambda n: outcome(too_large, n), [30000] * 4)))
expect(f"several results without the GIL: {runs() - k}", runs() - k >= 8)
expect(f"all of them are gone: {runtime().own_count()}", runtime().own_count() == 0)


# two threads in a function that gives up, so that Python has to run it with the lists as they were: neither may take the arguments of the other for its own
with open(path := os.path.join(tempfile.mkdtemp(), "giving_up.py"), "w") as out:
    out.write("""__fastpy_exact__ = True
from fastpy import native
@native
def product(xs: list[int], n: int, a: int) -> int:
    t = 1
    for _ in range(n):
        for x in xs:
            t = (t * x) % 1000003
    return t ^ abs(a)
""")
spec = importlib.util.spec_from_file_location("giving_up", path)
giving_up = importlib.util.module_from_spec(spec)
spec.loader.exec_module(giving_up)


def several(k):
    bad = 0
    for _ in range(40):
        xs = [10**9 + k, 10**9 + 7, 10**9, 3]
        t = 1
        for x in xs * 20:
            t = t * x % 1000003
        bad += giving_up.product(xs, 20, -2**63) != t ^ 2**63
    return bad


before = sys.getswitchinterval()
sys.setswitchinterval(1e-5)
with ThreadPoolExecutor(4) as ex:
    expect("compiled in several threads", sum(ex.map(several, range(8))) == 0)
gave_up, asked = bridge.Bridge.gave_up, []
giving_up.product([1], 1, 1)                        # (now it is compiled)


def slowly(self, full):
    """Let the other threads in, just where one asks whether these arguments are its own"""
    time.sleep(0.001)
    asked.append(gave_up(self, full))
    return asked[-1]


bridge.Bridge.gave_up = slowly
try:
    with ThreadPoolExecutor(4) as ex:
        expect("giving up in several threads", sum(ex.map(several, range(8))) == 0)
except RecursionError:
    expect("giving up in several threads: RecursionError", False)
finally:
    bridge.Bridge.gave_up = gave_up
expect(f"each call is asked about twice, and the second time it is its own: {len(asked)} {sum(asked)}", (len(asked), sum(asked)) == (640, 320))
sys.setswitchinterval(before)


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


got, barrier = [], threading.Barrier(2, timeout=60)
t = threading.Thread(target=deep)
t.start()
deep()
t.join()
expect(f"deep calls in two threads: {[x for x in got if x != 20][:2]}", got == [20] * 80)
print("test_free:", "failed" if failed else "ok")
sys.exit(failed > 0)
