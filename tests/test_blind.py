"""Values with which nobody can tell 1 from 1.0 (fastpy/core/blind.py): they give what Python gives, and Python does not have to take over.
python tests/test_blind.py [how many random programs [seed]]"""
import os
import random
import subprocess
import sys
import tempfile

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = '''
import math
from fastpy import native
__fastpy_exact__ = True
@native
class V:
    x: float
    def __init__(self, x: float = 0): self.x = x
    def scale(self, k: float): return V(k * self.x)
    def add(self, k: float):
        k += self.x
        return k
@native
def tot(xs: list[float]) -> float:
    t: float = 0
    for x in xs: t += x
    return t
@native
def tot2(xs: list[float], n: int):
    t: float = 0
    for x in xs:
        if x > n: break
        t += x
    if t: n += 1
    y = t * 2
    return t, y, str(t), n
@native
def best(xs: list[float]):
    b: float = -1
    for x in xs:
        if x > b: b = x
    return b
@native
def sq(k: float) -> float: return k * k
@native
def use(v: V, n: int): return v.scale(n).x, v.scale(-1).x, v.add(3), v.add(True), sq(3), V(n).x * 1.5, V().x * 1.5
@native
def ping(k: float, n: int): return pong(k, n - 1) if n else 1.5 * k
@native
def pong(k: float, n: int): return ping(k, n - 1) if n else k
@native
def rec(n: int): return ping(3, n)
@native
def chg(a: list[int], xs: list[float]):
    t: float = 0
    a[0] += 1
    for x in xs: t -= x
    a.append(5)
    print("t", t)
    return t
@native
def resets(xs: list[float]):
    t: float = 7
    for x in xs:
        t += x
        if t > 9: t = 0
    return t
def go(f, *a):
    try: return f(*a)
    except Exception as e: return type(e).__name__, str(e)
class W(V):
    def scale(self, k): return repr(k)
for xs in [], [1.5], [1.5, 2.5, 8.0, -0.0], [-0.0]:
    for f in tot, best, resets: print(f.__name__, go(f, xs), end=" ")
    for n in 0, 2: print(go(tot2, xs, n), end=" ")
    a = [1]; print(go(chg, a, xs), a)
for n in 2, 2**53 + 1, 2**62 + 1, -5, 2**70: print(go(use, V(1.5), n), go(sq, 2), go(tot, [1, 2]), go(rec, n if n < 10 and n > 0 else 3))
@native
def via(v: V, n: int): return v.scale(n)
@native
class Node:
    mass: float
    left: Node | None
    right: Node | None
    def __init__(self, mass: float): self.mass, self.left, self.right = mass, None, None
    def force(self, p: float) -> tuple[float, float]:
        if self.mass == 0: return (0, 0)
        if self.left is None: return (self.mass * p, 0)
        x: float = self.mass
        x, y = (0, 0)
        for n in (self.left, self.right):
            if n:
                a, b = n.force(p)
                x += a
                y -= b
        return x, y
    def one(self, n: int) -> float:
        if n == 0: return 0
        if n < 0: return n
        return self.mass if n & 1 else True
@native
def tree(ms: list[float], p: float):
    r = Node(1.0)
    for m in ms:
        n = Node(m)
        n.left = r
        r = n
    a, b = r.force(p)
    c, d = r.force(p)
    return a * 1.5, b + 0.5, c, d
@native
def ones(v: Node, n: int, x: float):
    t = -0.0
    t += v.one(n)
    u: float = 0
    u += v.one(n)
    w: float = 0
    w -= v.one(0)
    z = v.one(n) * v.one(0)
    q = x - v.one(n) if v.one(n) < v.one(0) else v.one(n) / x
    v.one(n)
    return t, u, w, z, q, v.one(n), str(v.one(n)), not v.one(n), 1.5 * (v.one(0) + v.one(n)), -v.one(0), x * -v.one(0), v.one(n) + v.one(n) + x
@native
def pick(a: bool, x: float) -> float: return 0 if a else x
@native
def picked(a: bool, x: float): return pick(a, x) + x, pick(a, x), (0 if a else x) * x, pick(a, x) * (0 if a else 2) + x
@native
def sums(k: float, x: float) -> float: return ((k + 1) + 1) * x
@native
def zero(v: V, a: bool) -> float: return 0 if a else v.x
@native
def signs(v: V, a: bool): return (zero(v, a) * -1) + -0.0
@native
def minus(v: V, a: bool): return -zero(v, a) + -0.0, (0.0 - zero(v, a)) + -0.0
@native
def less(v: V, a: bool): return (zero(v, a) - zero(v, a)) + -0.0
@native
def strange(v: V, a: bool, x: float):
    u: float = pick(a, x)
    r: float = 0.5
    v.x += 1.0                                       # (from here on Python cannot start again, and goes on with what u is here)
    if (y := pick(a, x)) != 9.0: r = u * y
    return r
@native
def site(k: float, y: float): return k * y
@native
def sites(v: V, a: bool, x: float):
    u: float = pick(a, x)
    v.x += 1.0
    return site(u, pick(a, x))
@native
def large(v: V, n: int, x: float):
    u: float = n
    v.x += 1.0
    return u > x, u * x
@native
class A:
    f: float
    def __init__(self, f: float): self.f = f
    def g(self, k: float) -> float: return k * 1.5
    def h(self) -> float: return 0 if self.f > 1.0 else 2
@native
class B(A):
    def g(self, k: float) -> float: return k
    def h(self) -> float: return 5
@native
def family(v: A): return v.g(2), v.h() + 1.5, v.h()
@native
def swaps(x: float):
    a: float = 1.5
    b: float = 2.5
    a, b = (0, x)
    c = a
    a, b = (b, 1)
    return a, b, str(c), a * b
@native
def both(k: float, x: float) -> float: return k * x + 0.5
@native
def cube(k: float) -> float: return k * k * 0.5
for k in 2**53, 2**53 - 1, 3, -2**53: print(go(sums, k, 1.0), go(sums, k, 1.5))
for a in False, True: print(go(signs, V(1.5), a), go(signs, V(-0.0), a), go(minus, V(1.5), a), go(less, V(1.5), a), go(strange, V(1.5), a, 2.5), go(sites, V(1.5), a, 2.5))
for n in 2**53, 2**53 + 1, -2**53 - 1, 2**62 + 1: print(go(large, V(1.5), n, 2.0**53), go(large, V(1.5), n, -2.0**53), go(large, V(1.5), n, 3.0))
print(go(family, A(1.5)), go(family, A(0.5)), go(family, B(1.5)), go(swaps, 3.5), go(swaps, 2))
class M(Node):
    def one(self, n): return n
for ms in [], [0], [1.5], [0.0], [1.5, 2.0], [0, 1.5]:
    for p in 2, 0, -1.5: print(go(tree, ms, p), end=" ")
    print()
for n in 0, -1, -7, 1, 2, 3, -2**53 - 1, -2**62 - 1, -2**70:
    print(go(ones, Node(2.5), n, 3.5), go(ones, M(2.5), n, 3.5), go(ones, Node(2.5), n, 0.0), go(Node(2.0).one, n))
for a in False, True: print(go(picked, a, -2.5), go(pick, a, 3), go(pick, a, -0.0), go(picked, a, 2))
for k in 2, True, 2**53, 2**53 + 1, -2**53 - 1, 2**62 + 1, 2**70, "a", None, 1.5:
    for x in 3, 1.5, 2**60 + 1: print(go(both, k, x), end=" ")
    print(go(cube, k))
import sys
units = sys.modules.get("fastpy.core.units")
print("left to Python:", sorted(units.why) if units else [])
Node.one = lambda self, n: n
print(go(ones, Node(2.5), 3, 3.5))
for _ in range(3): print(go(via, V(2.0), 3).x, go(via, W(2.0), 3))
V.scale = lambda self, k: repr(k)
print(go(via, V(2.0), 3))
_sq = sq
def sq(k): return repr(k)
print(go(use, V(1.5), 2))
'''
SMALL = '''
from fastpy import native
@native
class V:
    x: float
    def __init__(self, x: float = 0): self.x = x
    def scale(self, k: float) -> V: return V(k * self.x)
@native
def tot(xs: list[float]) -> float:
    t: float = 0
    for x in xs: t += x
    return t
@native
def sq(k: float) -> float: return k * k
@native
def give(k: float) -> float: return k
@native
def on(k: float) -> float: return give(k) * 2.0
@native
def half(k: float, v: V) -> float: return v.scale(k).x + k * 0.5
@native
def none(x: float) -> float: return 0 if x > 1.5 else x
@native
def two(x: float) -> float: return none(x) + tot([x]) * 2.0
@native
def count(n: int) -> float:
    c: float = n
    c += 1
    return c
'''


class Program:
    """Functions in which ints go to where floats are announced, and that call each other"""

    def __init__(self, r):
        self.r, self.names, self.lines = r, [], ["from fastpy import native", "__fastpy_exact__ = True", "@native", "class P:", "    a: float", "    b: float",
                                                "    def __init__(self, a: float, b: float = 0): self.a, self.b = a, b",
                                                "import os",                # (a float field holds a float, see docs/status.md: so in plain Python too, to compare)
                                                "if os.environ['FASTPY_MODE'] == 'off': P.__setattr__ = lambda o, k, v: object.__setattr__(o, k, float(v))"]
        for k in range(r.randint(2, 4)):
            self.function(f"f{k}", r.random() < 0.3)
        self.lines += ["def go(f, *a):", "    try: return f(*a)", "    except Exception as e: return type(e).__name__, str(e)"]
        for n, _ in self.names:
            for _ in range(6):
                self.lines.append(f"p = P({r.choice(['1.5', '0.0', '2'])}); print(go({n}, p, {r.choice(['1.5', '-0.0', '2', '0', '2**53 + 1', 'True', '-3.25'])}, "
                                  f"{r.choice(['0.5', '-2.0', '0', '7'])}, {r.choice(['0', '1', '2', '3', '-4', '2**53 + 3', '2**62'])}), p.a, p.b)")

    def number(self, d=0):
        r = self.r
        k = r.randint(0, 13 if d < 3 else 6)
        one = [n for n, t in self.names if not t]
        if k < 3:
            return r.choice("xyuvw")
        if k == 3:
            return r.choice(["0", "0", "1", "-1", "2"])
        if k == 4:
            return r.choice(["1.5", "-0.5", "0.0", "2.0"])
        if k == 5:
            return r.choice(["p.a", "p.b"])
        if k in (6, 7) and one:
            return f"{r.choice(one)}(p, {self.number(d + 1) if d < 3 else 'x'}, {r.choice(['y', '0', '1.5', 'n'])}, n - 1)"
        if k == 8:
            return f"({self.number(d + 1)} if {self.test(d + 1)} else {self.number(d + 1)})"
        if k == 9:
            return f"({self.number(d + 1)} / {r.choice(['1.5', 'p.a', 'y'])})"
        if k == 10:
            return f"-{r.choice('xyuvw')}"
        return f"({self.number(d + 1)} {r.choice('++-*')} {self.number(d + 1)})"

    def test(self, d=0):
        return self.r.choice([f"{self.number(d + 1)} {self.r.choice(['<', '>=', '==', '!='])} {self.number(d + 1)}", "n > 1", f"not {self.r.choice('xyuvw')}", self.r.choice("xuvw")])

    def body(self, pad, d=0):
        r = self.r
        for _ in range(r.randint(1, 3)):
            k, two = r.randint(0, 9), [n for n, t in self.names if t]
            if k < 3:
                self.lines.append(f"{pad}{r.choice('uvw')} {r.choice(['=', '=', '+=', '-=', '*='])} {self.number()}")
            elif k == 3:
                self.lines.append(f"{pad}p.{r.choice('ab')} {r.choice(['=', '+='])} {self.number()}")
            elif k == 4:
                a, b = r.sample("uvw", 2)
                self.lines.append(f"{pad}{a}, {b} = {self.number()}, {self.number()}")
            elif k == 5 and two:
                a, b = r.sample("uvw", 2)
                self.lines.append(f"{pad}{a}, {b} = {r.choice(two)}(p, {r.choice('xu')}, y, n - 1)")
            elif k == 6 and r.random() < 0.3:
                self.lines.append(f"{pad}print({r.choice('uvwx')})")
            elif d < 2 and k > 6:
                self.lines.append(f"{pad}if {self.test()}:" if k < 9 else f"{pad}for i{d} in range(3):")
                self.body(pad + "    ", d + 1)
            else:
                self.lines.append(f"{pad}u += {self.number()}")

    def function(self, name, two):
        r = self.r
        value = lambda: f"{self.number()}, {self.number()}" if two else self.number()
        self.lines += ["@native", f"def {name}(p: P, x: float, y: float, n: int) -> {'tuple[float, float]' if two else 'float'}:",
                       *(f"    {v}: float = {r.choice(['0', '0', '0.0', '1', 'x', 'p.a'])}" for v in "uvw")]
        self.body("    ")
        if r.random() < 0.6:
            self.lines += [f"    if {self.test()}: return {'0, 0' if two else '0'}"]
            self.body("    ")
        self.lines.append(f"    return {value()}")
        self.names.append((name, two))


KNOWN = 7106, 7147, 7225, 7240, 7285, 7294, 7321, 7327, 7341          # random programs that once failed


def both(text, d):
    """What a program prints in Python and in native code"""
    p, out = os.path.join(d, "blind_program.py"), []
    with open(p, "w") as f:
        f.write(text)
    for mode in "off", "native":
        r = subprocess.run([sys.executable, "-W", "ignore", p], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": top, "FASTPY_MODE": mode, "FASTPY_CACHE": d})
        out.append((r.stdout + r.stderr).splitlines())
    return out


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        out = both(SOURCE, d)
        bad = [(a, b) for a, b in zip(*out) if a != b]
        for a, b in bad:
            print("FAILED", b, "instead of", a)
        assert len(out[0]) == len(out[1]) > 15, out[1][-5:]
        sys.path.insert(0, top)
        import ast
        from fastpy.core import driver
        m = driver.build(ast.parse(SMALL), "small.py", exact=True)[2]
        assert {x for x in m.blind if x[0] not in ("tot", "two", "none$float")} == {("V.__init__", "x"), ("V.scale", "k"), ("half", "k"), ("tot$float", "t"), ("tot$float", "x")}, m.blind
        assert m.half == {("tot", "t")}, m.half
        assert set(m.views) == {"tot$float", "none$float"} and sum(v == "two" for v, _ in m.near_calls) == 2, (m.views, m.near_calls)
        n, seed, wrong = int(sys.argv[1]) if len(sys.argv) > 1 else 25, int(sys.argv[2]) if len(sys.argv) > 2 else 1, 0
        for k in (*KNOWN, *range(seed, seed + n)):
            text = "\n".join(Program(random.Random(k)).lines)
            a, b = both(text, d)
            if a != b or len(a) < 12:
                wrong += 1
                print("FAILED random program", k, *next(((y, "instead of", x) for x, y in zip(a, b) if x != y), (len(a), len(b))))
    print(f"test_blind: {len(out[0]) - len(bad)} of {len(out[0])} lines ok, {n + len(KNOWN) - wrong} of {n + len(KNOWN)} random programs")
    sys.exit(bool(bad or wrong))
