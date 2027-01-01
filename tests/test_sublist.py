"""`class X(list): pass`: compiled code works on it as on a list, but it stays an X.  Python, the default mode and exact mode have to say the same,
for each operation, for what may go wrong (an X with an `append` of its own, a class that is changed later), and for random programs, also
without annotations (fastpy.core.infer)."""
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
top = os.path.dirname(here)

HEAD = '''from __future__ import annotations
from fastpy import native
__fastpy_exact__ = %s
class X(list):
    """nothing of its own"""
class Y(list):
    pass
@native
class P:
    n: int
    def __init__(self, n: int) -> None:
        self.n = n
    def __repr__(self) -> str:
        return "P" + str(self.n)
def show(x):
    return type(x).__name__, x
def say(f, *a):
    try:
        r = f(*a)
        print(f.__name__, {'nlist': 'list', 'ndict': 'dict'}.get(type(r).__name__[:5], type(r).__name__), r, *a[:2])          # (the default mode shows its own lists and dicts)
    except Exception as e:
        print(f.__name__, type(e).__name__, e if __fastpy_exact__ else "", *a[:2])
def mk(k, c=X):
    x = c()
    for i in range(k):
        x.append(P(i))
    return x
'''

OPS = ["r = a", "r = a[0]", "r = a[-1].n", "r = a[1:3]", "r = a[::-1]", "r = a.copy()", "r = a + a", "r = a * 2", "r = len(a)", "r = a.pop()", "r = a.pop(0)", "a.append(p); r = a",
       "a.insert(1, p); r = a", "a.remove(a[1]); r = a", "a.reverse(); r = a", "a.clear(); r = a", "a.extend(a[:2]); r = a", "a.extend([p, p]); r = a", "r = a.index(a[2])", "r = a.count(a[2])",
       "a[1] = p; r = a", "a[1:2] = [p, p]; r = a", "del a[0]; r = a", "r = p in a", "r = a[0] in a", "r = [q.n for q in a]", "r = [q.n for q in reversed(a)]", "r = [i + q.n for i, q in enumerate(a)]",
       "r = list(a)", "r = tuple(a)", "r = sorted([q.n for q in a])", "r = a == a[:]", "r = a != a", "r = a is a", "r = bool(a)", "r = 1 if a else 2", "r = not a", "r = isinstance(a, list)", "r = isinstance(a, X)", "r = 0; if isinstance(a, list): r = 1", "r = 0; if not isinstance(a, list): r = 1", "r = 0; if isinstance(a, (int, dict)): r = 1",
       "r = type(a) is list", "r = type(a) is X", "r = type(a).__name__", "r = show(a)", "r = str(a)", "r = X()", "r = X(a)", "r = X([p])", "r = X(a[1:])", "a += [p]; r = a", "r = max(a, key=lambda q: q.n)",
       "r = a[9]", "r = a.pop(9)", "a.remove(p); r = a", "q, *s = a; r = s", "q, s = a; r = s", "q, s, t, u = a; r = u", "r = [a, a]", "r = {1: a}", "a.tag = 5; r = a.tag", "r = sum(q.n for q in a)", "b = a; b.append(p); r = len(a)",
       "b: X[P] = X(); b.append(p); r = b", "b = a[1:]; b.append(p); r = (a, b)", "a.sort(key=lambda q: -q.n); r = a", "r = a.__len__()", "r = hash(a)", "r = X[int].__name__"]

ODD = '''
@native
def add(a: X[P], p: P) -> int:
    a.append(p)
    return len(a)
@native
def twice(a: X[P], p: P, hook: object) -> int:
    k = 0
    for i in range(4):
        hook(i)
        a.append(p)
        k += len(a)
    return k
@native
def maybe(a: X[P] | None) -> int:
    if a is None:
        return -1
    return len(a) + a[0].n
@native
class H:
    xs: X[P]
    def __init__(self) -> None:
        self.xs = X()
    def put(self, p: P) -> None:
        self.xs.append(p)
def main():
    none = lambda i: None
    p = P(7)
    say(add, mk(2), p), say(add, [p], p), say(add, mk(2, Y), p), say(add, None, p), say(add, (1,), p), say(maybe, None), say(maybe, mk(2)), say(maybe, mk(0))
    x = mk(1)
    x.other = 3
    say(add, x, p)
    x.append(3)
    h = H()
    h.put(p)
    h.xs = X([p, p])
    h.put(p)
    print(show(h.xs))
    x = mk(1)
    OWN
    old = X
    def change(i):
        if i == 2:
            X.append = lambda self, v: list.extend(self, [v, v])
    say(twice, mk(1), p, change)
    say(add, mk(1), p)
    del X.append
    say(twice, mk(1), p, none)
    X.__len__ = lambda self: 50
    say(add, mk(1), p)
    del X.__len__
    say(add, mk(1), p)
    globals()["X"] = type("X", (list,), {"append": lambda self, v: print("mine")})
    say(add, X([p]), p), say(add, old([p]), p)
main()
'''
OWN = '''x.append = lambda v: print("own", v)
    say(add, x, p)
    def change(i):
        if i == 2:
            y.append = lambda v: print("own", v)
    y = mk(1)
    say(twice, y, p, change)'''
OWN_DEFAULT = '''x.append = lambda v: print("own", v)
    try:
        add(x, p)
    except OverflowError as e:
        print("refused", len(x))'''               # (the default mode says that it does not do this)


def ops():
    out = [f"@native\ndef o{k}(a: X[P], p: P) -> object:\n    " + s.replace("; ", "\n    ") + "\n    return r\n" for k, s in enumerate(OPS)]
    return "".join(out) + "".join(f"for k in 0, 1, 4: say(o{k}, mk(k), P(9))\n" for k in range(len(OPS)))


def rand(r):
    """A program without annotations: lists and X that meet, are in fields and go through functions"""
    def expr(d=0):
        return r.choice(["X()", "[]", "mk(3)", "mk(2)[:]", "a", "b", "h.xs", "a[1:]", "b.copy()", "X(a)", "a + b", "f(b)", "Y()"])
    def stat(ind):
        k = r.randrange(9)
        x, y = r.choice(["a", "b", "h.xs"]), r.choice(["a", "b", "h.xs"])
        return ind + [f"{x} = {expr()}", f"{x}.append(P({r.randrange(9)}))", f"{x}.extend({y}[:3])", f"if len({x}) > {r.randrange(4)}: {x}.pop({r.choice(['', '0'])})", f"for q in {x}: k += q.n",
                      f"if {x} == {y}: k += {r.randrange(9)}", f"{x}.insert(0, P({r.randrange(9)}))", f"if {x}: k += {x}[0].n * len({x})", f"print(type({x}).__name__, {x})"][k] + "\n"
    body = lambda n: "".join(stat("    ") for _ in range(n))
    one = r.random() < .6                            # only X, so that its type is known
    s = ("class X(list):\n    pass\nclass Y(list):\n    pass\nclass P:\n    def __init__(self, n):\n        self.n = n\n    def __eq__(self, o):\n        return self.n == o.n\n    def __repr__(self):\n        return 'P' + str(self.n)\n"
         "class H:\n    def __init__(self):\n        self.xs = X()\ndef mk(k):\n    x = X()\n    for i in range(k):\n        x.append(P(i))\n    return x\n"
         f"def f(a):\n    h = H()\n    k = 0\n    b = mk(2)\n{body(5)}    print(k)\n    return {'X(b)' if one else r.choice(['a', 'b', 'h.xs'])}\n"
         f"def g(k):\n    a = mk(k)\n    b = X()\n    h = H()\n{body(12)}    print(k, a, b, h.xs)\n    return k\nfor i in range(3):\n    g(i)\n")
    return s.replace("[]", "X()").replace("Y()", "X()").replace("mk(2)[:]", "mk(2)").replace("= a[1:]", "= X(a[1:])").replace("= b.copy()", "= X(b)").replace("= a + b", "= X(a + b)") if one else s


def run(d, name, src, exact):
    p = os.path.join(d, name + ".py")
    with open(p, "w") as f:
        f.write(src)
    end = "\nimport sys\nfrom fastpy import engine\nfrom fastpy.core import units\nu = engine.Unit.of(globals())\nprint(len(u.core), units.why, file=sys.stderr)\n" if exact is not None else ""
    with open(p, "a") as f:
        f.write(end)
    r = subprocess.run([sys.executable, "-X", "faulthandler", p], capture_output=True, text=True, timeout=240, env={**os.environ, "PYTHONPATH": top, "PYTHONMALLOC": "debug"})
    return r.returncode, r.stdout, r.stderr


def three(d, name, src):
    plain = src.replace("@native\n", "").replace("from fastpy import native\n", "")
    want = run(d, name + "p", plain, None)
    assert want[0] == 0, want
    return want


def main():
    n, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 20, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    sys.path.insert(0, top)
    from fastpy.core.infer import propose
    jobs, used = [], []
    with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(3) as pool:
        def fixed(name, src, own):
            for way, exact in ("default", False), ("exact", True):
                s = src.replace("OWN", own[way == "default"])
                want, got = three(d, name + way, HEAD.replace("%s", str(exact)) + s), run(d, name + way, HEAD % exact + s, exact)
                assert got[:2] == want[:2], (name, way, got[2][-1500:], [x for x in zip(want[1].splitlines(), got[1].splitlines()) if x[0] != x[1]][:5])
                used.append((name, way, got[2].split()[0], got[2].count("'X[P]' is not supported")))
            return name

        def own_default(src):
            got = run(d, "own", HEAD % False + src.replace("OWN", OWN_DEFAULT), False)
            assert got[0] == 0 and "refused 1\n" in got[1], got

        def program(k):
            src = rand(random.Random(seed * 1000 + k))
            want = run(d, f"r{k}p", src, None)
            for exact in False, True:
                out, r, _ = propose(src, {}, exact)
                got = run(d, f"r{k}{exact}", out, exact)
                assert want[:2] == got[:2] or want[0] and got[0], (k, exact, want, got, out)
                used.append(("random", exact, len(r["compiled"]), out.count("X[")))
        jobs = [pool.submit(fixed, "ops", ops(), ("", "")), pool.submit(fixed, "odd", ODD, (OWN, "pass")), pool.submit(own_default, ODD), *(pool.submit(program, k) for k in range(n))]
        for j in jobs:
            j.result()
    rs = [u for u in used if u[0] == "random"]
    print(f"{len(OPS)} operations, {[u for u in used if u[0] != 'random']}; {n} random programs, {sum(u[2] for u in rs)} functions compiled, X[T] written {sum(u[3] for u in rs)} times")
    assert sum(u[3] for u in rs) >= n


if __name__ == "__main__":
    main()
