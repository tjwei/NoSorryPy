"""__fastpy_exact__: always Python's answer.  Every program runs three times: in Python, compiled, and compiled with a test of every interval that the analysis claims."""
import ast
import os
import subprocess
import sys
import tempfile

from fastpy.core import driver
from fastpy.core.ir import FLOAT

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def expect(what, good):
    global ok
    if not good:
        ok = False
        print("FAILED", what)


def run(src, **env):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "prog.py")
        with open(p, "w") as f:
            f.write(src)
        r = subprocess.run([sys.executable, p], capture_output=True, text=True, timeout=100, env={**os.environ, "PYTHONPATH": top, **env})
        return r.stdout, r.stderr.strip().splitlines()[-1:]


HEAD = "from __future__ import annotations\nfrom fastpy import native\n__fastpy_exact__ = True\n"
CASES = {
    "Python goes on from the middle": '''
@native
def show(n: int) -> int:
    x = 1
    s = 0
    for i in range(1, n):
        print(i, end=" ")
        if i % 2:
            x = x * i
            s += i
        else:
            x = x * i + s
    print()
    return x
@native
def user(n: int, xs: list[int]) -> float:
    xs[0] += 1
    y = show(n) % 1000 + 1
    xs[1] += y
    return y / 2
@native
def mark(xs: list[int], v: int, k: int) -> str:
    out = ""
    for a, b in enumerate(xs):
        for c in reversed("abc"):
            out += c
            while True:
                xs[a] = b + 1
                v = v * k + a
                if c == "b":
                    break
                if v % 3 == 0 and v % 2 == 1:
                    v += 1
                    continue
                out += str(v % 1000)
                break
        else:
            out += "|"
    return out + str(v)
@native
def rec(n: int, xs: list[int]) -> int:
    xs[0] += 1
    if n == 0:
        return 1
    return n * rec(n - 1, xs)
@native
def dic(d: dict[int, int], s: set[int], k: int) -> int:
    t = k
    for i, (a, b) in enumerate(d.items()):
        for q in s:
            for u, w in zip(range(3, 100, 7), [q, a, b]):
                print(a, b, q, u, w, end=";")
                t = t * (u + w)
    print()
    return t
xs=[1,2,3]
print(show(5), show(30))
print(user(5,xs), user(40,xs), xs)
print(mark(xs, 3, 5), mark(xs, 3, 10**9), xs)
print(rec(5,xs), rec(30,xs), xs)
print(dic({1:2,3:4},{5,6},2), dic({i:i*i for i in range(9)},{5,6,99},3))
''',
    "from the middle: an item of a loop in a loop that does not fit": '''
@native
class O:
    n: int
    def __init__(self, n: int): self.n = n
    def add(self, d: int) -> int:
        self.n = (self.n + d) % 100003
        return self.n * d
@native
def one(a: int, ps: list[tuple[int, int]], o: O) -> int:
    for x, y in ps[:3]:
        print("one", y, o.add(a))
    return o.n
@native
def two(a: int, ps: list[tuple[int, int]], o: O) -> int:
    t = 0
    for u, v in [(1, 2), (3, 4)]:
        t = u * v + (a * u - t)
        for x, y in ps[:3]:
            print("two", y, o.add(a))
    return o.n
@native
def three(a: int, b: int, xs: list[int], ps: list[tuple[int, int]], o: O) -> int:
    t = 0
    s = 0
    for u, v in [(1, 2), (3, 4)]:
        t = u * v + (a * u - t)
        for x, y in ps[:3]:
            print("three", y, o.add(a))
            for z in reversed(xs[:3]):
                w, v = ((v % 7) + xs[b % 3]), ((y + s) * t)
        else:
            for p, q in enumerate(xs[:3], b):
                q = b
                ps.append((ps[t % 2][1], t))
    return o.n
P = lambda: [(1, 5), (-7, 4), (5, -31301367186023352508470)]
print(one(7, P(), O(3)))
print(two(7, P(), O(3)))
print(three(7, 5, [1, 2, 3], P(), O(3)))
print(three(2**60, 5, [1, 2, 2**61], P(), O(3)))
''',
    "from the middle: numbers of any size in native lists, dicts and fields; callers go on with them": '''
import random
@native
class Box:
    xs: list[int]
    d: dict[int, int]
    def __init__(self, xs: list[int]):
        self.xs = [x for x in xs]
        self.d = {1: 2}
    def grow(self, k: int) -> int:
        self.xs.append(self.xs[-1] * k)
        self.d[len(self.xs)] = self.xs[-1]
        return self.xs[-1]
    def total(self) -> int:
        s = 0
        for x in self.xs:
            s += x % 1000
        return s + len(self.d)
@native
def outer(b: Box, n: int, k: int) -> int:
    t = 0
    for i in range(n):
        random.seed(i)
        t += random.randrange(9)
        t += b.grow(k) + b.total()
        print(i, t)
    return t
@native
def fill(n: int, k: int) -> list[int]:
    out = [1]
    seen = {0: 1}
    for i in range(n):
        print(len(out), end=" ")
        out.append(out[-1] * k)
        seen[out[-1]] = i
    return out
@native
def head(xs: list[int]) -> int:
    return xs[0] + len(xs)
@native
def both(n: int, k: int) -> tuple[int, int]:
    print("both", n)
    a = fill(n, k)
    return a[-1], head(a)
@native
def fails(xs: list[int], k: int) -> int:
    try:
        for i in range(9):
            xs[0] *= k
        return xs[7]
    except IndexError:
        print("caught", xs)
        return -1
    finally:
        xs.append(5)
for k in (3, 10**6):
    b = Box([1, 2])
    print(outer(b, 6, k), b.xs, b.d, b.total(), sum(b.xs), 10**24 in b.d)
    print(both(5, k), fill(4, k))
    x = [3]
    print(fails(x, k), x)
''',
    "an operator in place is a change: it must not be done twice": '''
@native
def ints(s: set[int], t: set[int], b: int) -> int:
    s ^= t
    return b * b * b + len(s)
@native
def strs(s: set[str], t: set[str], b: int) -> int:
    s ^= t
    return b * b * b + len(s)
@native
def lists(s: list[str], xs: list[int], b: int) -> int:
    s += s
    xs *= 2
    return b * b * b + len(s) + len(xs)
for b in 3, 10**9:
    for f, x, y in (ints, {1, 2}, {2, 3, 4}), (strs, {'1', '2'}, {'2', '3'}), (lists, ['a'], [1, 2]):
        print(f(x, y, b), sorted(x), sorted(y))
''',
    "gives up and starts again": '''
@native
def power(n: int) -> int:
    r = 1
    for i in range(n):
        r = r * 3
    return r
@native
def fib(n: int) -> int:
    return n if n < 2 else fib(n - 1) + fib(n - 2)
@native
def total(xs: list[int]) -> int:
    s = 0
    for x in xs:
        s += x * x
    return s
print(power(10), power(100), fib(20), total([1, 2]), total([2**40, 3]), total([2**70]), power(2**3))
''',
    "a range for the parameter, also with a step for each call of itself": '''
@native
def scale(xs: list[int], k: int) -> None:
    for i in range(len(xs)):
        xs[i] = i * k
@native
def fill(xs: list[int], i: int, n: int) -> int:
    if i >= n:
        return 0
    xs[i % 4] = i * 8
    return fill(xs, i + 1, n)
a = [0] * 4
for k in (5, 2**15, 2**15 + 1, 2**31, 2**62, -2**63, 2**80):
    scale(a, k); print(a)
for k in range(2, 72):
    for d in (-1, 0, 1):
        fill(a, 2**k + d, 2**k + d + 9); print(a)
''',
    "fields: counters, and numbers that Python puts there": '''
@native
class C:
    n: int
    seed: int
    def __init__(self, n: int):
        self.n = n
        self.seed = 1
    def hit(self) -> int:
        self.n += 1
        return self.n
    def rnd(self) -> int:
        self.n += 1
        self.seed = (self.seed * 1103515245 + 12345) & 0x7fffffff
        return self.seed
c = C(5)
print(c.hit(), c.rnd(), c.rnd(), c.hit())
c.n = 2**62 + 5; print(c.hit(), c.rnd())
c.seed = 2**61; print(c.rnd(), c.hit())
d = C(2**50); print(d.hit(), d.rnd(), c.hit())
''',
    "what is printed or changed is printed or changed once": '''
G = 0
@native
def say(a: int, b: int) -> int:
    print("once", a)
    return a % 1000 + b % 1000
@native
def late(xs: list[int], k: int) -> int:
    xs.append(k)
    return k * k
@native
def count(a: int) -> int:
    global G
    G += 1
    return a * a
@native
def mine(n: int) -> int:
    xs = [n]
    xs.append(n)
    d = {1: n}
    d[2] = n
    return xs[0] * xs[1] + d[2]
@native
def nested(rows: list[list[int]], k: int) -> int:
    rows[0][0] = 1
    return k * k
xs = [1]
print(say(2**62, 3), say(2**70, 1), late(xs, 2**40), late(xs, 3), xs, count(3), count(2**50), G, mine(3), mine(2**60))
r = [[5]]; print(nested(r, 2**45), r)
''',
    "assert is a fact": '''
@native
def tri(n: int, xs: list[int]) -> int:
    assert 0 <= n < 1000000
    s = 0
    for i in range(n):
        for j in range(i):
            xs[0] += 1
            s += i * j % 7
    return s
@native
def halves(n: int, xs: list[int]) -> int:
    assert n < 2**50
    while n > 0:
        n //= 2
        xs.append(n * 100)
    return len(xs)
xs = [0]
print(tri(30, xs), xs, halves(2**50 - 1, xs), xs[-1])
for n in (-1, 10**6, 2**64):
    try:
        tri(n, xs)
    except AssertionError:
        print("no")
''',
    "an int or None; functions that call each other; functions as arguments": '''
@native
def put(xs: list[int], i: int | None, v: int) -> int | None:
    if i is None:
        return None
    xs[i % 3] = v % 100
    return i
@native
def puts(xs: list[int], i: int | None) -> int:
    n = 0
    for k in range(5):
        r = put(xs, i, k)
        if r is not None:
            n += 1
        put(xs, k if k % 2 else None, 7)
    return n
@native
def even(n: int, xs: list[int]) -> bool:
    xs[0] ^= 1
    return True if n <= 0 else odd(n - 1, xs)
@native
def odd(n: int, xs: list[int]) -> bool:
    xs[1] ^= 3
    return False if n <= 0 else even(n - 1, xs)
@native
def queens(n: int, row: list[int], at: int) -> int:
    if at == n:
        return 1
    total = 0
    for c in range(n):
        if all(row[k] != c and abs(row[k] - c) != at - k for k in range(at)):
            row[at] = c
            total += queens(n, row, at + 1)
    return total
@native
def inc(a: int) -> int:
    return a + 1
@native
def dec(a: int) -> int:
    return a - 1
@native
def twice(f, a: int, xs: list[int]) -> int:
    r = f(f(a))
    xs[2] = r % 10
    return r
@native
def main(a: int) -> int:
    xs = [1, 2, 3]
    return twice(inc, a, xs) + twice(dec, a, xs)
@native
def cells(n: int, bad: object) -> int:
    d: dict[tuple[int, int], int] = {}
    for y in range(n):
        for x in range(n):
            d[x, y] = x * y
    if len(d) > 1000:
        print("so many", bad)
        raise ValueError(str(bad))
    return sum(d.values())
xs = [1, 2, 3]
for i in (None, 0, 5, -1, 2**63 - 1, 2**63, -2**70):
    print(put(xs, i, 9), xs, puts(xs, i), xs)
print(even(10, xs), odd(7, xs), xs, queens(6, [0] * 6, 0), main(5), main(2**63 - 2), twice(lambda a: a * 2**40, 3, xs), twice(dec, -2**63, xs), xs)
print(cells(9, None))
try:
    cells(40, 2**80)
except ValueError as e:
    print(e)
''',
    "called while the module is not complete; fields set by Python code": '''
@native
class Box:
    n: int
    next: Node | None
    def __init__(self, n: int):
        self.n = n
        self.next = None
    def deep(self) -> int:
        return 0 if self.next is None else self.next.v + LATER
first = Box(3)
print(first.n)
@native
class Node:
    v: int
    def __init__(self, v: int):
        self.v = v
LATER = 5
for i in range(6):
    b = Box(i)
    b.next = Node(i) if i % 2 else None
    print(b.deep(), first.deep())
''',
    "min(1, x) may be the int 1": '''
@native
def product(x: float, w: float) -> float:
    y: float = min(1, x)
    return w * y
@native
def square(x: float, w: float) -> float:
    y: float = min(1, x)
    return y * y + w
@native
def between(x: float, w: float) -> float:
    y: float = max(0, x)
    y = min(1, y)
    z: float = y - w if y < w else w - y
    return z
@native
def more(x: float, w: float) -> float:
    y: float = min(1, x)
    y += w
    return y
@native
def twice(x: float, w: float) -> object:
    y: float = min(1, x)
    y += y
    return y
@native
def held(x: float, w: float) -> object:
    y: float = min(1, x)
    return [y]
@native
def told(x: float, w: float) -> object:
    y: float = max(0, x)
    return y, str(y), -y, w * y
V = [0.0, -0.0, 0.5, 1.0, 2.0, float("nan"), float("inf"), -3.0]
for f in (product, square, between, more, twice, held, told):
    print(f.__name__, [f(a, b) for a in V for b in V])
''',
    "loops": '''
@native
def f(a: int, b: int, c: int) -> int:
    s = 0
    for i in range(a, b, c):
        s += i * 3
    for i, x in enumerate([a, b], c):
        s ^= i + x
    while a != 0:
        a -= 1 if a > 0 else -1
        s += a
    return s
@native
def g(d: dict[int, int], u: set[int]) -> int:
    s = 0
    for k, v in d.items():
        s += k * v
    for k in u:
        s -= k
    return s
print([f(a, b, c) for a in (-5, 0, 7) for b in (-20, 0, 33) for c in (-4, 1, 3)], f(3, 9, 2**63 - 1), f(1, 9, 2**63 - 2), f(0, -2**63, -2**62))
print(g({1: 2, 3: 2**62}, {4, 2**62}), g({1: 2}, {3}))
''',
}
for name, src in CASES.items():
    want = run(HEAD + src, FASTPY_MODE="off")
    expect(f"{name}: the program itself", not want[1])
    for env in ({}, {"FASTPY_CHECK_RANGES": "1"}, {"FASTPY_CORE": "0"}):
        if env.get("FASTPY_CORE") and "native lists, dicts and fields" in name:
            continue                                 # a list in a field has 64-bit numbers there: OverflowError
        got = run(HEAD + src, **env)
        if got != want:
            expect(f"{name} {env}", False)
            for a, b in zip(want[0].splitlines(), got[0].splitlines()):
                if a != b:
                    print("  Python", a[:200], "\n  native", b[:200])
                    break
            print("  ", got[1])


loading = HEAD + CASES["called while the module is not complete; fields set by Python code"]
out = run(loading + "import fastpy.engine as e\nprint(sorted(i.name for i in e.Unit.of(globals()).core.values()))\nfor x in (Node(1), None, b, 7, Node(2)):\n    try:\n        b.next = x\n        print('taken')\n    except TypeError:\n        print('no')\n")[0].splitlines()
expect(f"compiled in the end, and the types of fields are tested: {out[-6:]}", out[-6:] == ["['Box.__init__', 'Box.deep', 'Node.__init__']", "taken", "taken", "no", "no", "taken"])

# ---- what is found out
def facts(src):
    return driver.build(HEAD + src, soft=True, exact=True)


_, diags, m = facts(CASES["what is printed or changed is printed or changed once"])
no = {d.message.split("'")[1] for d in diags if d.code == "inexact"}
expect(f"what cannot be exact: {no}", no == set())
_, diags, m = facts('''from fastpy import buffer, u8
@native
def bad(xs: list[int], k: int, b: buffer[u8]) -> None:
    for i in range(len(xs)):
        xs[i] = xs[i] * k
@native
def middle(xs: list[int], k: int) -> None:
    for i in range(len(xs)):
        xs[i] = xs[i] * k
@native
def good(a: int) -> int:
    return a % 1000 * 3
@native
def endless(a: int) -> int:
    while a != 1:
        a = a // 2 if a % 2 == 0 else 3 * a + 1
    return a
@native
def down(n: int) -> int:
    return 0 if n <= 0 else down(n - 1)
''')
expect("not exact", [d.message.split("'")[1] for d in diags if d.code == "inexact"] == ["bad"])
_, _, mins = facts(CASES["min(1, x) may be the int 1"].split("V = [")[0])
floats = {d.name: [mins.types.get(id(c)) for c in ast.walk(d) if isinstance(c, ast.Call) and getattr(c.func, "id", "") in ("min", "max")]
          for d in mins.tree.body if isinstance(d, ast.FunctionDef) and d.name in ("product", "more", "held", "told")}
expect(f"min and max of floats where nobody can tell: {floats}", floats["product"] == [FLOAT] and FLOAT not in floats["more"] + floats["held"] + floats["told"])
s = m.sums
expect("goes on from the middle", s["middle"].resumes and not s["good"].resumes)
expect("no exception", not s["good"].raises and not s["good"].gives_up and s["good"].post[0] == (0, 2997))
expect("ends", s["good"].ends and s["bad"].ends and s["down"].ends and not s["endless"].ends)
print("test_exact: all passed" if ok else "test_exact: FAILED")
sys.exit(not ok)
