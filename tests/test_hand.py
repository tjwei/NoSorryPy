"""References that are handed on (fastpy/core/hand.py), parameters that walk along a chain (borrow.walkers) and loops with a twin for what is unexpected (twin.py)"""
import os
import subprocess
import sys
import tempfile

PROGRAM = '''from __future__ import annotations
import gc, sys
from fastpy import native
LOG = []
@native
class N:
    v: int
    a: "N | None"
@native
class H:
    xs: list[int]
@native
class D:
    v: int
    a: "D | None"
    def __del__(self) -> None:
        LOG.append(self.v)
@native
class P:
    x: float
    def get(self) -> float:
        return self.x
@native
def reverse(c: N | None) -> N | None:
    p: N | None = None
    while c is not None:
        x = c.a
        c.a = p
        p = c
        c = x
    return p
@native
def total(c: N | None) -> int:
    t = 0
    while c is not None:
        t = t * 7 % 1009 + c.v
        c = c.a
    return t
@native
def branch(c: N | None, k: int) -> N | None:
    y = c                                            # y takes a reference of its own, c gets another value
    c = c.a if c is not None and k > 1 else None
    if k % 2:
        c = y
    return c
@native
def front(c: N | None) -> N | None:                  # the one whose slot is read goes away in the middle
    c = N(5, c)
    c = c.a
    return c
@native
def two(c: N | None) -> int:                         # both look at the same object: only one reference may go on
    if c is None:
        return 0
    x = c.a
    y = x
    z = x
    c.a = None
    t = total(y) * 3 + total(z)
    c.a = y
    return t
@native
def other(c: N, d: N) -> N | None:                   # the slot that is written is not the one that was read
    x = c.a
    c = d
    c.a = None
    return x
@native
def changed(c: N) -> N | None:
    x = c.a
    c.a = None
    c.a = N(8, None)
    return x
@native
def dels(n: int) -> int:                             # somebody notices when these go away: as late as in Python
    c: D | None = None
    for i in range(n):
        c = D(i, c)
    p: D | None = None
    while c is not None:
        x = c.a
        c.a = p
        p = c
        c = x
        LOG.append(-1)
    LOG.append(-2)
    return n
@native
def last(n: int) -> int:
    a = D(n, None)
    b = a
    LOG.append(-3)
    b = None
    LOG.append(-4)
    a = None
    LOG.append(-5)
    return n
@native
def late(n: int) -> int:                             # a is not read again, but has the object until the end
    ds: list[D] = []
    for i in range(n):
        ds.append(D(i, None))
    a = ds.pop()
    b = ds.pop()
    b = a
    LOG.append(-6)
    b = ds.pop()
    LOG.append(-7)
    return b.v
@native
def several(n: int) -> list[N]:
    cs: list[N] = []
    for i in range(n):
        cs.append(N(i, N(i + 1, N(i + 2, None))))
    return cs
@native
def borrows(n: int) -> int:                          # z looks at something that only x keeps: x must not give its reference to y, which drops it
    cs = several(n)
    x = cs.pop()
    z = x.a
    y = cs.pop()
    y = x
    y = cs.pop()
    return total(z) * 100 + total(y)
@native
def inside(n: int) -> int:                           # the same within an expression
    hs: list[H] = []
    for i in range(n):
        hs.append(H([i, i + 1, i + 2]))
    x = hs.pop()
    y = hs.pop()
    return x.xs[len((y := x).xs) - 4 + len((y := hs.pop()).xs)] + len(y.xs)
@native
def boom(k: int) -> int:
    if k > 1:
        raise ValueError(k)
    return k
@native
def handler(n: int, k: int) -> int:                  # x is read again only if something goes wrong
    cs = several(n)
    x = cs.pop()
    t = 0
    try:
        y = cs.pop()
        y = x
        y = cs.pop()
        t = boom(k) + total(y)
    except ValueError:
        t = total(x) * 2
    return t
@native
def missing(c: N, n: int, k: int) -> N | None:       # an exception after the slot was read and before it is written
    xs = several(n)
    x = c.a
    c.a = xs[k]
    return x
@native
def steps(c: N | None) -> int:                       # each c is another one and may be None
    t = c.v
    c = c.a
    t = t * 7 + c.v
    c = c.a
    return t * 7 + c.v
@native
def caught(c: N | None, k: int) -> int:
    t = 0
    for i in range(k):
        x = c
        try:
            c = c.a
            t += x.v
        except AttributeError:
            t += 100
            c = N(i, N(i + 1, None))
        t = (t * 3 + total(x) + total(c)) % 100003
    return t
@native
def found(p: N, k: int) -> int:                      # an `except` that goes on with the loop: c has an object of its own from then on, and x only borrows it
    t = 0
    c = p.a
    for i in range(k):
        x = c
        try:
            c = c.a
            t += x.v
        except AttributeError:
            t += 100
            c = N(i, N(i + 1, None))
        t = (t * 3 + total(x) + total(c)) % 100003
    return t
@native
def summed(ps: list[P], n: int) -> float:
    s = 0.0
    for k in range(n):
        for p in ps:
            s += p.get() * k
    return s
@native
def walk(rows: list[list[float]], n: int) -> float:
    s = 0.0
    for k in range(n):
        r = rows[k % len(rows)]
        for i in range(1, len(r)):
            r[i] = r[i - 1] * 0.5 + r[i]
            s += r[i]
    return s
class Q(P):
    def get(self):
        LOG.append("Q")
        if len(LOG) == 3:
            P.get = lambda self: 100.0
        return 7.0
def chain(n):
    c = None
    for i in range(n):
        c = N(i, c)
    return c
def caller(f, *args):
    try:
        return f(*args)
    except Exception as e:
        return type(e).__name__, str(e)
def rounds():
    out = []
    for n in (0, 1, 2, 7):
        c = chain(n)
        had = None if c is None else sys.getrefcount(c)
        r = reverse(c)
        out.append((n, total(r), total(c), total(reverse(r)), total(c), had is None or sys.getrefcount(c) - had))
        c = chain(n)
        for k in range(4):
            x = branch(c, k)
            out.append((total(x), x is c))
        out += [total(front(c)), two(c), total(c), caught(c, 9), total(c)]
        if c is not None:
            out += [borrows(4), inside(5), handler(4, n), total(c), caller(steps, c)]
            for k in (0, 5, 0, -9, 1):
                x = caller(missing, c, 2, k)
                out.append((x if type(x) is tuple else total(x), total(c)))
            d = chain(3)
            out.append(found(c, 9))
            out += [total(other(c, d)), total(c), total(d), total(changed(c)), total(c)]
    LOG.clear()
    dels(3)
    last(9)
    late(3)
    out.append(list(LOG))
    return out
for _ in range(3):
    print(rounds())
def held():
    gc.collect()
    return sum(type(o).__name__ in "ND" for o in gc.get_objects())
had = held()
for _ in range(20):
    rounds()
print("left", held() - had)
rows = [[1.0, 2.0, 3.0], [4.0], [], [0.5] * 9]
print(caller(walk, rows, 9), rows)
print(caller(walk, [[1.0, 2.0], [1.0, "x", 2.0]], 2), caller(walk, [], 2), caller(walk, [[1.0, 2.0], None], 2))
LOG.clear()
print(caller(summed, [P(1.5), P(2.5)], 4))
print(caller(summed, [P(1.5), Q(2.5), P(3.5)], 4), LOG)   # (the method of P changes in the middle of the loop)
print(caller(summed, [P(1.5), None], 4))
'''

COUNT = """import runpy, sys
from fastpy.core import driver
build, seen = driver.build, {}
def count(*a, **k):
    r = build(*a, **k)
    if r[0]:
        seen[tuple(sorted(r[0]))] = getattr(r[2], "handed", 0), getattr(r[2], "twins", 0)
    return r
driver.build = count
runpy.run_path(sys.argv[1])
print([sum(x) for x in zip(*seen.values())])
"""


def main():
    from fastpy.theorems import rules as theorems
    top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    first = "from __future__ import annotations\n"
    exact = PROGRAM.replace(first, first + "__fastpy_exact__ = True\n")
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "p.py")
        with open(path, "w") as f:
            f.write(PROGRAM)
        with open(path.replace("p.py", "e.py"), "w") as f:
            f.write(exact)
        if theorems.proved("hand") and theorems.proved("twin"):
            for name, least in ("p.py", (9, 0)), ("e.py", (9, 2)):
                out = subprocess.run([sys.executable, "-W", "ignore", "-c", COUNT, os.path.join(d, name)], capture_output=True, text=True, timeout=300,
                                     env={**os.environ, "PYTHONPATH": os.pathsep.join((top, os.environ.get("PYTHONPATH", ""))), "FASTPY_CACHE": os.path.join(d, "cache")}).stdout
                got = eval(out.splitlines()[-1])
                print(name, "handed on, twins:", got)
                bad += any(a < b for a, b in zip(got, least))
        want = None
        ways = [("p.py", {"FASTPY_MODE": "off"})]
        ways += [(n, v) for n in ("p.py", "e.py") for v in ({}, {"PYTHONMALLOC": "debug"}, {"FASTPY_SOLO": "always"}, {"FASTPY_HAND": "off"}, {"FASTPY_TWIN": "off"}, {"FASTPY_BORROW": "off"})]
        for name, env in ways:
            p = subprocess.run([sys.executable, "-W", "ignore", os.path.join(d, name)], capture_output=True, text=True, timeout=300,
                               env={**os.environ, "PYTHONPATH": os.pathsep.join((top, os.environ.get("PYTHONPATH", ""))), **env})
            out = p.stdout if p.returncode == 0 else f"ended with {p.returncode}: {p.stderr[-900:]}"
            if want is None:
                want = out
                if p.returncode:
                    print(out)
                    return 1
            elif out != want:
                bad += 1
                a, b = next(((x, y) for x, y in zip(want.splitlines(), out.splitlines()) if x != y), (want[-300:], out[-900:]))
                print(f"FAILED {name} {env}:\n  Python {a}\n  here   {b}")
    print("test_hand:", "FAILED" if bad else "all passed")
    return bad > 0


if __name__ == "__main__":
    sys.exit(main())
