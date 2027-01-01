"""The functions of `random` in compiled code: the same numbers as in Python, also after somebody has replaced one of them (core/rand.py).

python tests/test_random.py"""
import os
import random
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = '''
import random
import random as rr
from random import randrange, randint as ri, random as rnd
@native
def f(a: int, b: int, x: float, y: float) -> object:
    out: list[object] = []
    for i in range(6):
        out.append((random.random(), rr.uniform(x, y), random.uniform(0, y), rnd()))
        out.append((randrange(abs(a) + 1), random.randrange(a, a + 9), ri(a, a + b % 100 + 100), random.randrange(2 ** 62 + i), random.randrange(1)))
    return out
@native
def g(a: int, b: int, kind: int) -> int:
    t = 0
    for i in range(3):
        t += random.randrange(a) if kind == 0 else random.randrange(a, b) if kind == 1 else rr.randint(a, b)
    return t
def uniform(n: int) -> int:
    return random.randrange(n)
@native
def mine(n: int) -> int:
    return uniform(n) + uniform(n) * 100
@native
def later(k: int) -> int:
    t = 1
    for i in range(k):
        t = t * random.randrange(5, 1000)
    return t
'''


MINE = random.Random(5)


def make(way, d):
    m = sys.modules["m" + way] = types.ModuleType("m" + way)
    m.__file__ = os.path.join(d, way + ".py")
    head = "from __future__ import annotations\nfrom fastpy import native\n" + f"__fastpy_exact__ = {way == 'exact'}\n"
    src = head + (SRC if way != "python" else SRC.replace("@native\n", ""))
    with open(m.__file__, "w") as f:
        f.write(src)
    exec(compile(src, m.__file__, "exec"), m.__dict__)
    return m


def values(m, limits):
    """What the functions give; limits: numbers beyond 64 bits are allowed"""
    out, big = [], 2**63 - 1
    random.seed(11)
    MINE.seed(5)
    for a, b in (3, 7), (0, 0), (-5, 2**40), (2**61, 99), (-2**62, 5):
        out.append(m.f(a, b, a * 0.5, 1e10))
    for kind in range(3):
        for a, b in (1, 3), (0, 5), (5, 5), (5, 4), (-3, -9), (-big, big), (-big - 1, -big), (big - 1, big), (7, 2**40), (0, big):
            try:
                r = m.g(a, b, kind)
            except (ValueError, OverflowError) as e:
                r = type(e).__name__, str(e)
            out.append(None if not limits and ("native int overflow" in str(r) or type(r) is int and abs(r) > big) else r)
    out += [m.mine(k) for k in (1, 7, 90)]
    out += [m.later(k) if limits or k < 5 else None for k in (0, 3, 6, 12, 40)]
    return [*out, random.random(), random.getstate()]              # the generator is where it would be


def main(d):
    ways, bad, turns = {w: make(w, d) for w in ("python", "exact", "default")}, 0, 0
    R, inst = random.Random, random._inst

    def check(what):
        nonlocal bad, turns
        turns += 1
        for w in ("exact", "default"):
            a, b = values(ways["python"], w == "exact"), values(ways[w], w == "exact")
            if w == "default":                       # (what came after an overflow differs)
                a, b = a[:5], b[:5]
            if repr(a) != repr(b):
                bad += 1
                k = next(k for k, (x, y) in enumerate(zip(a, b)) if repr(x) != repr(y))
                print(f"FAILED {what} {w}: [{k}]\n  python {str(a[k])[:300]}\n  native {str(b[k])[:300]}")
    check("as it is")
    check("again")
    old = random.randrange
    random.randrange = lambda *a: 4
    check("randrange replaced in the module")
    random.randrange = old
    check("and put back")
    below = R._randbelow
    R._randbelow = lambda self, n: n - 1
    check("_randbelow replaced in the class")
    R._randbelow = below
    check("and put back")
    R.getrandbits = lambda self, k: 0
    check("getrandbits in the class")
    del R.getrandbits
    check("and put back")
    inst.random = lambda: 0.25
    check("random of the object")
    del inst.random
    check("and put back")
    inst._randbelow = lambda n: 0
    check("_randbelow of the object")
    del inst._randbelow
    check("and put back")
    old, random.randrange = random.randrange, MINE.randrange
    check("another generator")
    random.randrange = old
    random.random, old = random.SystemRandom().random, random.random
    random.random = lambda: 0.5
    check("random of the module")
    random.random = old
    check("and put back")
    del random.random
    for w in ways:
        turns += 1
        try:
            ways[w].f(3, 7, 0.5, 2.0)
            r = None
        except AttributeError as e:
            r = str(e)
        if "random" not in str(r):
            bad += 1
            print(f"FAILED random.random is gone {w}: {r}")
    random.random = old
    check("and put back")
    from fastpy import engine
    for w in ("exact", "default"):
        for i in engine.Unit.of(ways[w].__dict__).fns.values():
            if i.bad:
                bad += 1
                print("FAILED: not compiled", w, i.name, str(i.bad)[-300:])
    print("test_random: FAILED" if bad else f"test_random: all passed ({turns} situations)")
    return bad


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        sys.exit(bool(main(tmp)))
