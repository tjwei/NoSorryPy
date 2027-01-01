"""Objects on the stack (fastpy/core/stack.py): which places are found, and one small program for each condition that this needs.  More of them, at random: fuzz_stack.py"""
import os
import sys

os.environ["FASTPY_CHECK_STACK"] = "1"               # whoever still has an object that is gone ends the program
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_stack import HEAD, run  # noqa: E402
from fastpy.core import driver, stack  # noqa: E402
from fastpy.core.ir import Instr  # noqa: E402

COUNT = {}
FAILED = []
place_ = stack.place


DIRECT = False                                       # leave out what is done when a function has got another meaning: it gives the arguments away as well, and so hides mistakes


def place(funcs, *a):
    if DIRECT:
        for f in funcs.values():
            for b in f.blocks:
                if b.term is not None and b.term.op == "cbr" and b.term.args[1].name[:5] == "other" and any(i.op == "rt" and i.mode == "stale" and i.dst is b.term.args[0] for i in b.ins):
                    b.term = Instr("br", [b.term.args[2]], line=b.term.line)
    k = place_(funcs, *a)
    for n, f in funcs.items():
        COUNT[n] = len({i.mode[0] for b in f.blocks for i in b.ins if i.op == "place"})
    return k


stack.place = driver.stack.place = place
CASES = {}


def case(name, src, calls, places=None):
    CASES[name] = src, calls, places


case("dot", "def f(a: V, b: V) -> float:\n    return (a + b).scale(2.0).dot(V(1.0, u()))", "f(A, B)", 3)
case("returned", "def f(a: V, b: V) -> V:\n    return a + b", "f(A, B)", 0)
case("in a list", "def f(a: V, b: V) -> list[V]:\n    return [a + b, a]", "f(A, B)", 0)
case("in a loop", "def f(a: V, b: V, n: int) -> float:\n    s = 0.0\n    for i in range(n):\n        c = a.scale(float(i))\n        s += c.dot(b + c)\n    return s", "f(A, B, 5)", 2)
case("the last one is still there", "def f(a: V, n: int) -> float:\n    c = V(0.0, 1.0)\n    s = 0.0\n    for i in range(n):\n        d = c\n        c = V(a.x + i, c.x)\n        s += d.x * 3.0 + c.y\n    return s", "f(A, 6)")
case("fields", "def f(a: V, b: V) -> float:\n    p = P(a + b, V(1.0, 2.0), 3)\n    return p.both().x + p.score()", "f(A, B)", 5)
case("gets out where the class is not known", "def f(a: V, b: V, o: object) -> object:\n    p = P(a + b, V(1.0, u()), 3)\n    x = o.take(p)\n    return x, p.a.x, p.b.y", "f(A, B, A), f(A, B, OTHER), KEPT[-1]")
case("holds an argument, and gets out", "def f(a: V, o: object) -> object:\n    return give(a + a, o, 1)", "f(A, A), f(A, OTHER), KEPT[-1]")
case("an argument in a field gets out", "def deeper(v: V, o: object, n: int) -> object:\n    if n > 0:\n        return deeper(v, o, n - 1)\n    q = Q(P(v, v, 1), v)\n    return o.take(q.p)\n@native\ndef f(a: V, o: object) -> object:\n    r = deeper(V(a.x + 1.0, 5.0), o, 1)\n    return r, len(KEPT)",
     "f(A, A), f(A, OTHER), KEPT[-1]")
case("a function changes a field", "def f(a: V, b: V) -> object:\n    q = Q(P(a, b, 1), None)\n    x = fill(q, a + b, 1)\n    return x + q.p.a.y + q.p.n", "f(A, B)")
case("a number that is None or not", "def f(a: V) -> float:\n    s = 0.0\n    for i in range(4):\n        t: float | None = maybe(a, float(i) - 1.0)\n        if t is not None and t > 0.75:\n            s += t\n        else:\n            s -= 1.0\n    return s", "f(A)", 0)        # (bare.py: no object at all)
case("an int used as a float", "def f(a: V, b: V, k: int) -> object:\n    t: int | None = count(b, k)\n    s: float = 0.5\n    if t is not None:\n        s = s * t\n        w: float | None = t\n        if w is not None:\n            s = s + w\n    return s", "f(A, B, 3), f(A, B, 4), f(B, A, 1)")
case("the same number", "def f(b: V, j: int, k: int) -> object:\n    s = count(b, j)\n    t = count(b, k)\n    r = s is t\n    x = s is s\n    return r, x", "f(B, 2, 2), f(B, 2, 3), f(A, 1, 2)")
case("a number that gets out", "def f(a: V, k: float) -> object:\n    t: float | None = maybe(a, k)\n    KEPT.append(t)\n    return len(KEPT)", "f(A, 0.0), f(A, 9.0), KEPT[-2:]")
case("released at the end of a function inside", "def f(q: P, k: float) -> object:\n    t = q.a.small(k)\n    q.a = V(3.0, 1.0)\n    u = q.b.small(k)\n    q.b = q.a\n    return t, u", "f(P(A, V(2.0, 1.0), 1), 0.5), f(P(A, B, 1), 7.0), f(P(V(9.0, 9.0), V(8.0, 8.0), 1), 7.0)")
case("holds itself", "def f(a: V) -> float:\n    n = N(a + a, None)\n    n.tie()\n    return n.far(3).x", "f(A)")
case("with __del__", "def f(a: V) -> object:\n    h = H(D(7, a))\n    x = h.d.n\n    KEPT.append(x)\n    return len(KEPT)", "f(A), KEPT[-2:]")
case("one of two", "def f(a: V, c: bool, h: H) -> object:\n    x: object = h\n    if c:\n        x = maybe(a, 0.0)\n    KEPT.append('before')\n    y = x is None\n    KEPT.append('after')\n    return y", "f(A, True, H(D(1, A))), f(A, False, H(D(2, A))), KEPT[-4:]")
case("an exception", "def f(a: V, b: V) -> float:\n    c = a + b\n    d = P(c, V(0.0, 1.0), 2)\n    return d.b.inv() + c.x", "f(A, B)")
case("one that is caught", "def f(a: V, b: V) -> float:\n    c = a + b\n    s = 0.0\n    for i in range(3):\n        d = P(c, V(float(i) - 1.0, 1.0), 2)\n        try:\n            s += d.b.inv()\n        except ZeroDivisionError:\n            s += c.x + d.a.y\n    return s", "f(A, B)")
case("recursion", "def f(a: V, b: V, n: int) -> float:\n    if n <= 0:\n        return a.dot(b)\n    return f(a + b, b.scale(0.5), n - 1) + f(b, V(a.x, 1.0), n - 2)", "f(A, B, 7)")
case("order at the end", "def f(a: V, c: int) -> int:\n    x = D(1, a)\n    y = H(D(2, a))\n    if c > 0:\n        z = D(3, a)\n    w = D(4, a)\n    w = D(5, a)\n    return c", "f(A, 1), KEPT[:]")

# what a function is lent, and gives away only if o is of a class that nobody expects
case("lent", "def f(a: V, o: object) -> object:\n    v = V(a.x - 1.0, 5.0)\n    x = lent(v, o, 2)\n    v.x += 0.25\n    return x, v.x, len(KEPT)", "f(A, A), f(A, OTHER), KEPT[-1]", (1, None))
case("lent, and still the same", "def f(a: V, o: object) -> object:\n    v = V(a.x - 1.0, 5.0)\n    x = held(v, o, 1)\n    return x, len(KEPT) > 0 and KEPT[0] is v", "f(A, A), f(A, OTHER), KEPT[-1]", (1, None))
case("a field is lent", "def f(a: V, o: object) -> object:\n    q = Q(P(V(0.5, 1.0), a, 1), None)\n    x = lent(q.p.a, o, 1)\n    q.p.a.y += 1.0\n    return x, q.p.a.x, q.p.a.y", "f(A, A), f(A, OTHER), KEPT[-1]")
case("holds what is lent", "def f(a: V, o: object) -> object:\n    v = V(0.5, 1.0)\n    q = P(v, a, 1)\n    x = lent(v, o, 1)\n    return x, q.a is v, q.a.x, q.score()", "f(A, A), f(A, OTHER), KEPT[-1]")
case("every call holds one of its caller", "def f(a: V, o: object) -> object:\n    r = nested(P(V(0.25, 2.0), V(1.0, 2.0), 1), V(0.5, 1.0), o, 3)\n    return r", "f(A, A), f(A, OTHER), KEPT[-1]")
case("lent, and an exception", "def f(a: V, o: object) -> object:\n    s = 0.0\n    for k in range(4):\n        v = V(k * 3.0, 1.0)\n        q = P(v, a, 1)\n        try:\n            s += lent(v, o, 1)\n        except ValueError:\n            s += v.x * 100.0 + q.a.x\n        s += v.y\n    return s, safe(a, o, 1)", "f(A, A), f(A, OTHER), KEPT[-1]")
case("lent, and not caught", "def g(a: V, o: object) -> float:\n    v = V(9.0, 1.0)\n    q = P(v, V(1.0, 1.0), 1)\n    return lent(q.a, o, 1) + q.a.x\n@native\ndef f(a: V, o: object) -> object:\n    try:\n        return g(a, o)\n    except ValueError:\n        return 'no'", "f(A, A), f(A, OTHER), KEPT[-1]")
case("lent, then changed", "def f(a: V, o: object) -> object:\n    q = P(a, V(1.0, 2.0), 1)\n    x = over_take(q, o, 1)\n    q.a = V(x, 7.0)\n    q.b = q.a\n    return x", "f(A, A), f(A, OTHER), KEPT[-1]")
case("passed on", "def g(v: V, o: object) -> float:\n    return lent(v, o, 1) + v.x\n@native\ndef f(a: V, o: object) -> object:\n    v = V(a.x, 5.0)\n    x = g(v, o)\n    return x + v.x", "f(A, A), f(A, OTHER), KEPT[-1]")
case("holds what is lent, and gets out", "def f(a: V, o: object, n: int) -> object:\n    if n > 0:\n        return f(a, o, n - 1)\n    return give2(a, o, 1) + give2(V(a.x, 2.0), o, 0)", "f(A, A, 1), f(A, OTHER, 1), KEPT[-1]")
case("lent twice", "def f(a: V, o: object) -> object:\n    v = V(0.0, 1.0)\n    x = lent(v, o, 0) + lent(v, o, 1)\n    return x, v.x, len(KEPT) == 0 or KEPT[0] is KEPT[-1]", "f(A, A), f(A, OTHER), KEPT[-1]", (1, None))
case("a number that is lent", "def f(a: V, o: object) -> object:\n    t: float | None = maybe(a, 0.0)\n    x = held(t, o, 1)\n    return x, 0.0 if t is None else t * 2.0", "f(A, A), f(A, OTHER), KEPT[-1]")
case("lent in a loop", "def f(a: V, o: object, n: int) -> object:\n    s = 0.0\n    for i in range(n):\n        v = V(i * 0.25, 1.0)\n        s += lent(v, o if i % 3 == 1 else a, 1) + v.x\n    return s", "f(A, A, 7), f(A, OTHER, 7), KEPT[:]", (1, None))

case("lent to a function that Python finishes", "def f(a: V, k: int) -> object:\n    v = V(a.x, 1.0)\n    q = P(v, V(2.0, 3.0), 1)\n    x = over(v, q, 2, k)\n    v.x += 1.0\n    return x, q.a is v, q.a.x, q.b.y, len(KEPT)", "f(A, 1)")
OVER = '\n    f(A, 9), KEPT[-1]'                          # (what does not fit: only in exact mode as in Python)

SHOW = '''
@native
def u() -> float:
    return 2.5
def show(x):
    return (type(x).__name__, *[show(getattr(x, k)) for k in ("x", "y", "a", "b", "p", "v", "n") if hasattr(x, k)]) if isinstance(x, (V, P, Q, N, D)) else [show(y) for y in x] if isinstance(x, (list, tuple)) else repr(x)
A, B, OTHER = V(1.5, -2.0), V(0.25, 3.0), Other()
'''


def check(ok, what):
    if not ok:
        FAILED.append(what)
        print("FAILED:", what[:700])


def main():
    global DIRECT
    n = 0
    for name, (src, calls, places) in CASES.items():
        if sys.argv[1:] and not any(a in name for a in sys.argv[1:]):
            continue
        for exact, DIRECT in (False, False), (True, False), *[(False, True)] * ("lent" in name or "passed" in name):
            asked = calls + ", " + OVER.strip() if exact and "over(" in src else calls
            text = HEAD % ("__fastpy_exact__ = True" if exact else "") + SHOW + "@native\n" + src + f'''
for _ in range(3):
    KEPT.clear(); SEEN.clear()
    try:
        print(show(({asked},)))
    except Exception as e:
        print(type(e).__name__, e)
    KEPT.clear(); SEEN.clear()
    print([sys.getrefcount(x) for x in (A, B, OTHER)])
'''
            want = run(text, False, f"stack_{os.getpid()}_{n}_a")
            COUNT.clear()
            got = run(text, True, f"stack_{os.getpid()}_{n}_b")
            check(got == want, f"{name}{' (exact)' if exact else ''}: Python {want!r}, here {got!r}")
            number = places[exact] if type(places) is tuple else places        # (in exact mode, what was guessed wrong is compiled again without guessing)
            if number is not None:
                check(COUNT.get("f") == number, f"{name}{' (exact)' if exact else ''}: {COUNT.get('f')} objects on the stack, not {number}")
            n += 1 + (number is not None)
    print(f"test_stack: {n - len(FAILED)} of {n} checks ok" if FAILED else f"test_stack: {n} checks ok")
    return bool(FAILED)


if __name__ == "__main__":
    sys.exit(main())
