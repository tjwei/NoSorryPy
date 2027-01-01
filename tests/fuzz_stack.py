"""Random programs whose objects live for a short time: fastpy/core/stack.py puts them on the stack, or moves them to the heap where they get out.  Compared with Python.

    fuzz_stack.py FIRST COUNT [exact] [c]        c: with the C compiler as back end

Classes with numbers and with other objects in their fields, methods that make, return, keep or drop them, loops, branches, `| None`, numbers that become objects,
exceptions.  What goes away must be the same as well: the last line of each program tells how often every object of the heap is referred to."""
import contextlib
import ctypes
import io
import os
import random
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastpy.core import driver, stack  # noqa: E402

HEAD = '''from __future__ import annotations
import gc
import sys
from fastpy import native
%s

@native
class V:
    x: float
    y: float
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y
    def __add__(self, o: V) -> V:
        return V(self.x + o.x, self.y + o.y)
    def scale(self, k: float) -> V:
        return V(self.x * k, self.y * k)
    def dot(self, o: V) -> float:
        return self.x * o.x + self.y * o.y
    def me(self) -> V:
        return self
    def pick(self, o: V) -> V:
        if self.x < o.x:
            return o
        return self
    def turn(self) -> V:
        t = self.x
        self.x = self.y
        self.y = t
        return self
    def keep(self) -> float:
        KEPT.append(self)
        return self.x
    def take(self, q: P) -> float:
        return q.a.x - self.y
    def touch(self, v: V) -> float:
        return v.x - self.y
    def have(self, x: object) -> float:
        return self.x
    def some(self, k: float) -> V:
        if k > 1.0:
            return self
        return V(self.x * k, k)
    def small(self, k: float) -> float | None:
        """What is released at the end may be an argument or an object of this call"""
        a = self.some(k)
        if a.x < 0.5:
            return None
        return a.x - 0.5
    def inv(self) -> float:
        return 1.0 / self.x

@native
class W(V):
    def me(self) -> V:
        return V(self.y, self.x)

@native
class P:
    a: V
    b: V
    n: int
    def __init__(self, a: V, b: V, n: int):
        self.a = a
        self.b = b.scale(2.0)
        self.n = n
    def both(self) -> V:
        return self.a + self.b
    def first(self) -> V:
        return self.a
    def swap(self) -> P:
        return P(self.b, self.a, self.n + 1)
    def put(self, v: V) -> None:
        self.a = v
    def score(self) -> float:
        return self.a.x - self.b.y * self.n

@native
class Q:
    p: P
    v: V | None
    def __init__(self, p: P, v: V | None):
        self.p = p
        self.v = v
    def get(self) -> P:
        return self.p

@native
class D:
    """Tells when it goes away"""
    n: int
    v: V
    def __init__(self, n: int, v: V):
        self.n = n
        self.v = v
    def __del__(self):
        KEPT.append(("gone", self.n))

@native
class N:
    v: V
    next: N | None
    def __init__(self, v: V, next: N | None):
        self.v = v
        self.next = next
    def tie(self) -> None:
        self.next = self
    def tail(self) -> N | None:
        return self.next
    def far(self, n: int) -> V:
        if n > 0 and self.next is not None:
            return self.next.far(n - 1)
        return self.v

@native
class H:
    """Has a D, so that one can also tell when this goes away"""
    d: D
    def __init__(self, d: D):
        self.d = d
    def top(self) -> D:
        return self.d

class Other:
    """Python's: what is given to it is kept"""
    def dot(self, o):
        KEPT.append(o)
        return float(o.x)
    def take(self, q):
        KEPT.append(q)
        return float(q.b.y)
    def score(self):
        return 2.5
    def touch(self, v):
        """Keeps it, changes it, and sometimes fails"""
        KEPT.append(v)
        v.x += 1.0
        if v.x > 8.0:
            raise ValueError
        return float(v.y)
    def have(self, x):
        KEPT.append(x)
        return 1.0

KEPT: list[object] = []
SEEN: list[V] = []

@native
def maybe(v: V, k: float) -> float | None:
    if v.x > k:
        return v.x - k
    return None

@native
def count(v: V, k: int) -> int | None:
    if v.y < 0.0:
        return None
    return k * 3 - 5

@native
def deep(v: V, n: int) -> V:
    if n <= 0:
        return v.scale(0.5)
    if n > 4:
        KEPT.append(v)
        return deep(v, 2)
    return deep(v + V(1.0, 0.0), n - 1)

@native
def total(v: V, q: P, n: int) -> float:
    """Calls itself with its arguments"""
    if n <= 0:
        return v.x + q.a.y
    return total(q.a, P(v, v, n), n - 1) + v.y

@native
def give(v: V, o: object, n: int) -> object:
    """An object of this call that holds an argument gets out"""
    if n > 0:
        return give(v, o, n - 1)
    return o.take(P(v, V(1.0, 2.0), 1))

@native
def fill(q: Q, v: V, n: int) -> float:
    """Changes what an argument holds"""
    if n > 0:
        return fill(q, v, n - 1)
    q.p = P(v, v, 5)
    return v.x

@native
def stash(v: V, q: P, n: int) -> float:
    if n == 1:
        SEEN.append(q.a)
    if n <= 0:
        return 0.0
    return stash(v, q, n - 1) + 1.0

@native
def lent(v: V, o: object, n: int) -> float:
    """Gives its argument away only if o is of a class that nobody expects"""
    if n > 0:
        return lent(v, o, n - 1) + v.x
    return o.touch(v)

@native
def nested(q: P, v: V, o: object, n: int) -> float:
    """Every call has objects of its own that hold those of its callers; one of them gets out"""
    if n > 0:
        p = P(v, q.a, n)
        r = nested(p, q.a, o, n - 1)
        q.b.y = q.b.y * 0.5
        return r * 0.5 + q.a.x + p.a.x - p.b.y
    c = Q(q, v)
    if o.touch(c.p.a) > 0.0:
        return c.p.a.x + q.a.y
    return v.x

@native
def over_take(q: P, o: object, n: int) -> float:
    if n > 0:
        return over_take(q, o, n - 1) + q.a.x
    return o.take(q)

@native
def give2(v: V, o: object, n: int) -> float:
    """An object of this call is given away together with the one that holds it and a parameter"""
    if n > 0:
        return give2(v, o, n - 1) + v.x
    w = V(v.y, 4.0)
    p = P(w, w, 1)
    p.b = v
    f = o.touch(w)
    return f + p.a.x + p.b.x + v.y

@native
def safe(v: V, o: object, n: int) -> float:
    w = v + V(1.0, 0.0)
    q = Q(P(w, v, 1), w)
    f = 0.0
    try:
        f = lent(q.p.a, o, n)
    except ValueError:
        f = w.x - 7.0
    return f + q.p.a.x * 2.0 + w.x

@native
def over(v: V, q: P, n: int, k: int) -> float:
    """In exact mode a number that does not fit is Python's, which then has v and q"""
    if n > 0:
        return over(v, q, n - 1, k) + v.x + q.b.x
    m = k * 2305843009213693952
    if m > 7:
        KEPT.append(q.a)
        v.y += 1.0
    return v.y + q.a.x

@native
def held(x: object, o: object, n: int) -> bool:
    """Is it still the same object?"""
    if n > 0:
        return held(x, o, n - 1)
    k = len(KEPT)
    f = o.have(x)
    return len(KEPT) > k and KEPT[k] is x and f > 0.0

@native
def low(v: V, k: float) -> V | None:
    if v.x > k:
        return None
    return v.scale(0.5)
'''

TAIL = '''
def refs(x):
    return 0 if x is None or isinstance(x, (int, float)) else sys.getrefcount(x)        # (how many share a number says nothing)

def show(x):
    if isinstance(x, V):
        return type(x).__name__, repr(x.x), repr(x.y)
    if isinstance(x, P):
        return "P", show(x.a), show(x.b), x.n
    if isinstance(x, Q):
        return "Q", show(x.p), show(x.v)
    if isinstance(x, (list, tuple)):
        return [show(y) for y in x]
    if isinstance(x, D):
        return "D", x.n, show(x.v)
    if isinstance(x, N):
        return "N", show(x.v), x.next is x, x.next is None
    return repr(x)

def go():
    gc.disable()                                     # (else rings of objects go away at some time or other)
    big = [V(1.5, -2.0), W(-0.5, 3.0), V(0.0, 1.0)]
    ps = [P(big[0], big[1], 2), P(big[2], big[2], -1)]
    for name, f in FUNCS:
        for a, b, p, n, u in ((big[0], big[1], ps[0], 3, 0.25), (big[1], big[2], ps[1], 0, -1.0), (big[2], big[2], ps[0], 7, 2.0)):
            for o in OTHERS:
                try:
                    r = show(f(a, b, p, o, n, u))
                except Exception as e:
                    r = type(e).__name__
                print(name, r, [refs(x) for x in (*big, *ps)], [refs(x) for x in KEPT[-3:]], len(KEPT), show(KEPT[-2:]), show(SEEN[-2:]))
        KEPT.clear()
        SEEN.clear()
        print([show(x) for x in (*big, *ps)], [refs(x) for x in (*big, *ps)])
'''


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.exact = False
        self.much = seed % 2                         # programs in which functions are lent objects all the time
        self.n = 0

    def ch(self, *xs):
        return self.r.choice(xs)

    def num(self, d=0):
        r = self.r.random()
        if r < 0.25 or d > 2:
            return self.ch("u", "1.5", "f", "-0.5", "g", "2.0")
        if r < 0.45:
            return f"{self.vec(d + 1)}.{self.ch('x', 'y')}"
        if r < 0.65:
            return f"{self.vec(d + 1)}.dot({self.vec(d + 1)})"
        if r < 0.7:
            return f"{self.pair(d + 1)}.score()"
        if r < 0.73:
            return f"{self.vec(d + 1)}.keep()"
        if r < 0.77:
            return f"{self.vec(d + 1)}.inv()"
        if r < 0.81:
            return self.ch(f"over_take({self.pair(d + 1)}, o, {self.ch('0', '1')})", f"give2({self.vec(d + 1)}, o, {self.ch('0', '1')})", f"nested({self.pair(d + 1)}, {self.vec(d + 1)}, o, {self.ch('0', '1', '2')})", f"lent({self.vec(d + 1)}, o, {self.ch('0', '1', '2')})", f"safe({self.vec(d + 1)}, o, {self.ch('0', '1')})", f"total({self.vec(d + 1)}, {self.pair(d + 1)}, 2)", f"stash({self.vec(d + 1)}, {self.pair(d + 1)}, {self.ch('1', '2', 'n')})", "h.d.v.x", "h.top().v.y")
        return f"({self.num(d + 1)} {self.ch('+', '-', '*')} {self.num(d + 1)})"

    def vec(self, d=0):
        r = self.r.random()
        if r < 0.35 or d > 3:
            return self.ch("a", "b", "v", "w", "v", "w")
        if r < 0.5:
            return f"V({self.num(d + 1)}, {self.num(d + 1)})"
        if r < 0.6:
            return f"({self.vec(d + 1)} + {self.vec(d + 1)})"
        if r < 0.7:
            return f"{self.vec(d + 1)}.scale({self.num(d + 1)})"
        if r < 0.78:
            return f"{self.vec(d + 1)}.{self.ch('me()', 'turn()', 'me()')}"
        if r < 0.85:
            return f"{self.vec(d + 1)}.pick({self.vec(d + 1)})"
        if r < 0.87:
            return self.ch(f"deep({self.vec(d + 1)}, {self.ch('1', '2', 'n')})", "l.far(1)", "l.far(n)", "l.v", "h.d.v")
        if r < 0.89:
            return f"W({self.num(d + 1)}, {self.num(d + 1)})"
        return f"{self.pair(d + 1)}.{self.ch('a', 'b', 'both()', 'first()')}"

    def pair(self, d=0):
        r = self.r.random()
        if r < 0.5 or d > 3:
            return self.ch("p", "q", "q")
        if r < 0.8:
            return f"P({self.vec(d + 1)}, {self.vec(d + 1)}, {self.ch('n', '2', 'i')})"
        if r < 0.9:
            return f"{self.pair(d + 1)}.swap()"
        return f"Q({self.pair(d + 1)}, {self.vec(d + 1)}).{self.ch('p', 'get()')}"

    def body(self, d, loop=False):
        out = []
        for _ in range(self.r.randint(1, 4 if d else 6)):
            r = self.r.random() if not self.much or self.r.random() < 0.6 else 0.87
            pad = "    "
            if r < 0.28:
                out.append(f"{self.ch('v', 'w')} = {self.vec()}")
            elif r < 0.36:
                out.append(f"q = {self.pair()}")
            elif r < 0.5:
                out.append(f"{self.ch('f', 'g')} = {self.num()}")
            elif r < 0.55:
                self.n += 1
                out += self.ch([f"q.put({self.vec()})"], [f"c{self.n} = Q({self.pair()}, {self.vec()})", f"f = fill(c{self.n}, {self.vec()}, 1)", f"q = c{self.n}.p"])
            elif r < 0.59:
                out.append(self.ch(f"SEEN.append({self.vec()})", f"KEPT.append({self.vec()})", f"KEPT.append({self.pair()})", f"KEPT.append(({self.vec()}, f))"))
            elif r < 0.64:
                out.append(f"{self.ch('v', 'q.a', 'w')}.{self.ch('x', 'y')} = {self.num()}")
            elif r < 0.7:
                self.n += 1
                t = f"t{self.n}"
                out += [f"{t}: float | None = maybe({self.vec()}, {self.num()})", f"if {t} is not None{self.ch('', f' and {t} > f')}:", f"{pad}f = {t}{self.ch('', ' + 1.0')}"]
                if self.r.random() < 0.3:
                    out.append(f"KEPT.append({t})")
            elif r < 0.75:
                self.n += 1
                t = f"k{self.n}"
                out += [f"{t}: int | None = count({self.vec()}, i)", f"if {t} is not None{self.ch('', f' and {t} != 4')}:", f"{pad}{self.ch(f'i = {t}', f'i = {t} + 1', f'f = {t} + 0.5', f'f = {t} * g')}"]
                if self.r.random() < 0.3:
                    out.append(f"KEPT.append({t})")
            elif r < 0.8:
                self.n += 1
                t = f"m{self.n}"
                out += [f"{t}: V | None = low({self.vec()}, {self.num()})", f"if {t} is not None:", f"{pad}{self.ch('v', 'w')} = {t}", "else:", f"{pad}f = f - 1.0"]
            elif r < 0.83:
                self.n += 1
                out.append(self.ch(f"h = H(D({self.n}, {self.vec()}))", f"h = H(h.d)", f"d{self.n} = H(D({self.n}, v)).top()", f"l = N({self.vec()}, l)", f"l = N({self.vec()}, None)", f"l = N({self.vec()}, N({self.vec()}, l))", "l.tie()",
                                   f"y{self.n} = N({self.vec()}, l)\n    y{self.n}.tie()\n    f = f + y{self.n}.far(2).x" if not d else "l.tie()"))
            elif r < 0.85:
                self.n += 1
                a, b = f"r{self.n}", f"s{self.n}"
                out += [*self.ch((f"{a} = {self.ch('p.a', 'q.a', 'h.d.v', 'l.v', self.vec())}.small({self.num()})", f"{b} = {self.ch('q.a', 'l.v', 'v')}.small({self.num()})"), (f"{a}: float | None = maybe({self.vec()}, {self.num()})", f"{b} = {self.ch(a, f'maybe({self.vec()}, 0.0)')}"),
                                 (f"{a}: int | None = count({self.vec()}, {self.ch('1', 'i')})", f"{b} = count({self.vec()}, {self.ch('1', 'i')})")), f"if {a} is {self.ch('', 'not ')}{b}:", f"{pad}f = f + 2.0", f"if {a} is {self.ch('l', 'v')}:", f"{pad}f = 0.0"]
            elif r < 0.89:
                self.n += 1
                if self.much or self.r.random() < 0.85:      # who else has it sees the same
                    x = self.ch("v", "w", "q", "q.a", self.vec(), "V(f, 1.0)")
                    if self.exact and self.r.random() < 0.4:
                        out += [f"y{self.n} = P(V(f, 2.0), {self.ch('v', 'w')}, 1)", f"f = f + over({self.ch('v', 'w', f'y{self.n}.a')}, y{self.n}, {self.ch('0', '1', '2')}, {self.ch('1', '4', '5')})", f"f = f + y{self.n}.score() + v.y"]
                        continue
                    out += self.ch([f"if held({x}, o, {self.ch('0', '1')}):", f"{pad}f = f + 3.0"], [f"e{self.n}: float | None = maybe({self.vec()}, f)", f"if held(e{self.n}, o, 1) and e{self.n} is not None:", f"{pad}g = e{self.n}"],
                                   [f"y{self.n} = P(V(f, 2.0), v, 1)", f"f = f + nested(y{self.n}, V(1.0, 0.5), o, {self.ch('0', '1', '2')})", f"f = f + y{self.n}.a.x + y{self.n}.b.y"],
                                   [f"f = f + {self.ch('lent', 'safe')}({x if x != 'q' else 'q.b'}, o, 1)", "f = f + v.x + w.x + q.a.x"])
                    continue
                out += [f"z{self.n}: object = {self.ch(f'o.dot({self.vec()})', f'o.take({self.pair()})', f'give({self.vec()}, o, 1)')}"]
            elif r < 0.935 and d < 3:
                out += [f"if {self.num()} {self.ch('<', '>')} {self.num()}:", *(pad + x for x in self.body(d + 1, loop)), *(["else:", *(pad + x for x in self.body(d + 1, loop))] if self.r.random() < 0.6 else [])]
            elif d < 2:
                self.n += 1
                out += [f"for j{self.n} in range({self.ch('n', '3', '2')}):", *(pad + x for x in self.body(d + 1, True))]
            elif loop:
                out += [f"if f {self.ch('<', '>')} {self.num()}:", pad + self.ch("break", "continue", f"return {self.vec()}")]
        return out or ["f = f + 1.0"]

    def program(self, exact):
        self.exact = exact
        fs = []
        for k in range(4):
            b = ["v = a", f"w = {self.ch('b', 'a + b', 'V(u, 1.0)')}", f"q = {self.ch('p', 'P(a, b, 1)')}", "h = H(D(0, V(u, 0.0)))", "l = N(a, None)", "f = u", "g = 0.5", "i = n", *self.body(0)]
            fs.append(f"@native\ndef f{k}(a: V, b: V, p: P, o: object, n: int, u: float) -> object:\n" + "\n".join("    " + x for x in b) + f"\n    return {self.ch('v', '(v, f, i)', '(w, q)', 'f + g', 'Q(q, v)', 'q.score()', 'v.dot(w)', 'l', 'h.d')}\n")
        return HEAD % ("__fastpy_exact__ = True" if exact else "") + "\n" + "\n".join(fs) + TAIL + "\nFUNCS = [" + ", ".join(f'("f{k}", f{k})' for k in range(4)) + "]\nOTHERS = [V(2.0, 1.0), Other(), W(1.0, 1.0)]\ngo()\n"


def run(src, compiled, name):
    if not compiled:
        src = src.replace("from fastpy import native", "native = lambda x: x")
    out = io.StringIO()
    m = sys.modules[name] = type(sys)(name)
    m.__file__ = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"{name}.py")
    with open(m.__file__, "w") as f:
        f.write(src)
    try:
        with contextlib.redirect_stdout(out):
            exec(compile(src, m.__file__, "exec"), m.__dict__)
    finally:
        os.unlink(m.__file__)
        del sys.modules[name]
    return out.getvalue()


def main(first, count, exact=False, c=False):
    if c:
        code = driver.machine_code
        never = ctypes.c_int64(0)                    # (this back end has no code that notices when it is out of date)

        def machine_code(funcs, backend=None, classes=None, **kw):
            addrs, (keep, objs) = code(funcs, "c", classes)
            return addrs, (types.SimpleNamespace(lib=keep, get_global_value_address=lambda name: ctypes.addressof(never)), objs)
        driver.machine_code = machine_code
    placed = lifts = lends = bad = 0
    moves = ctypes.c_int64.from_address(driver.runtime().addresses["moves"])
    old = stack.place

    def place(funcs, *a):
        nonlocal placed, lifts, lends
        k = old(funcs, *a)
        placed += k
        lends += sum(i.op == "vrt" and i.mode == "lend" for f in funcs.values() for b in f.blocks for i in b.ins)
        lifts += sum(i.op == "vrt" and i.mode == "lift" for f in funcs.values() for b in f.blocks for i in b.ins)
        return k
    stack.place = driver.stack.place = place
    for seed in range(first, first + count):
        src = Gen(seed).program(exact)
        want = run(src, False, f"stack_{os.getpid()}_{seed}_a")
        try:
            got = run(src, True, f"stack_{os.getpid()}_{seed}_b")
        except Exception as e:
            got = f"{type(e).__name__}: {e}"
        if got != want:
            bad += 1
            a, b = want.splitlines(), got.splitlines()
            d = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            print(f"seed {seed}: line {d}\n  Python {(a[d:] or ['-'])[0][:400]}\n  here   {(b[d:] or ['-'])[0][:400]}")
    print(f"seeds {first}-{first + count - 1}{' exact' if exact else ''}{' C' if c else ''}: {placed} places on the stack, {lifts} ways to the heap, {lends} for what was lent ({moves.value} moved), {bad} wrong")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2]), "exact" in sys.argv[3:], "c" in sys.argv[3:]))
