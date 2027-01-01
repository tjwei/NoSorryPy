"""The last step before machine code (core/late.py): variables of the module that get their new number in place, and numbers looked for in a set without an object.
The same program in Python and compiled in several ways; whoever looks at the module from outside must see the same at any time.

python tests/test_late.py"""
import os
import subprocess
import sys
import tempfile

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HOME)
PROGRAM = '''from __future__ import annotations
import random, sys
MODE
N: int = 0
F: float = 0.5
G: int = 7
@native
def up(k: int) -> int:
    global N
    N += k
    return N
@native
def many(n: int) -> int:
    global N, F
    for i in range(n):
        N += i
        F = F * 1.5 - i
    return N
@native
def ask(f: object, n: int) -> object:
    global N
    out: list[object] = []
    for i in range(n):
        N += 1
        out.append(f())
        out.append(N)
    return out
@native
def there(s: set[int], n: int) -> int:
    t = 0
    for i in range(-n, n):
        if i in s:
            t += 1
        elif i % 3 == 0:
            s.add(i * i)
    return t
@native
def build(n: int, m: int) -> object:
    s: set[int] = set()
    k = 1
    for i in range(n):
        k = (k * 63641 + i) % m - m // 2 if m else -i
        if k not in s:
            s.add(k)
    return s
def main():
    global N, F, G
    m, out = sys.modules[__name__], []
    for v in (0, 1, -1, 2**30 - 1, -2**30, 2**59, -2**61, 2**61, -5, True):
        N = v
        a = N
        out.append((up(1), N, a))
        b = N
        up(2)
        out.append((b, N, hash(N), N == b + 2, str(N), N // 7, type(N).__name__))
        c = [N]
        up(-3); up(-3)
        out.append((c, N))
        m.__dict__["N"] = v + 9
        out.append((up(1), N))
        out.append(ask(lambda: N, 3))                       # somebody has kept the object
        kept = []
        out.append(ask(lambda: kept.append(N), 3))
        out.append(kept)
    def change():
        global N
        N = N * 2
        return N
    N = 3
    out.append(ask(change, 5))
    del m.N
    try:
        up(1)
    except NameError as e:
        out.append(str(e))
    N = 3
    out += [many(10), F, N]
    d = dict(m.__dict__)
    many(5)
    out += [d["N"], d["F"], N, F]
    F = 2
    many(3)
    out += [F, type(F).__name__]
    exec("N = 100", m.__dict__)
    out += [up(1), eval("N", m.__dict__)]
    old = N
    m.__dict__.update(N=old)
    out += [up(1), old, N]
    r = random.Random(5)
    class Three:
        def __hash__(self): return hash(3)
        def __eq__(self, x): return x == 3
        def __repr__(self): return "Three"
    for k in range(60):
        s = {r.choice((1, 2, 5, 1000, -7, -1, -2, 2**61 - 1, 2**61, 3.0, True, 0.0, -2.0, 2**80, 1.5)) for _ in range(r.randrange(9))} | set(range(0, r.randrange(1, 400), r.randrange(1, 9)))
        if k % 4 == 0:
            s.add(Three())
        for x in r.sample(sorted(s, key=repr), len(s) // 3):
            s.discard(x)                                    # leaves places behind that are no longer used
        n = r.randrange(1, 90)
        out.append((there(s, n), list(map(repr, s)), sys.getsizeof(s)))        # (the order, too: the same places in the same table)
    for n, w in ((0, 5), (3, 7), (40, 0), (200, 97), (900, 10**6), (900, 2**40)):
        s = build(n, w)
        out.append((len(s), sorted(s), min(s, default=None) in s, "x" in s, list(s), sys.getsizeof(s), [s.pop() for _ in range(len(s) // 2)], list(s | {-1, 7}), list(s.copy())))
    m.N = "x"
    try:
        up(1)
    except TypeError:
        out.append("TypeError")
    N = 1
    out.append(up(1))
    return out
if __name__ == "__main__":
    print(main())
'''
NATIVE = "from fastpy import native"
WAYS = [("default", NATIVE, {}), ("exact", NATIVE + "\n__fastpy_exact__ = True", {}), ("late off", NATIVE, {"FASTPY_LATE": "off"}), ("C", NATIVE, {"FASTPY_BACKEND": "c"}), ("debug", NATIVE, {"PYTHONMALLOC": "debug"})]
COUNT = '''
from fastpy.core import driver
import collections
C = collections.Counter()
old = driver.machine_code
def machine_code(funcs, *a, **k):
    r = old(funcs, *a, **k)
    C.update(i.mode for f in funcs.values() for b in f.blocks for i in b.ins if i.op == "rt")
    return r
driver.machine_code = machine_code
'''


def run(text, env):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "late_prog.py")
        with open(path, "w") as f:
            f.write(text)
        p = subprocess.run([sys.executable, "-W", "ignore", path], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": HOME + os.pathsep + os.environ.get("PYTHONPATH", ""), **env})
    assert not p.returncode, p.stderr[-2000:]
    return p.stdout


def main():
    want = run(PROGRAM.replace("MODE", "native = lambda f: f"), {})
    assert len(want) > 10000
    for name, head, env in WAYS:
        got = run(PROGRAM.replace("MODE", COUNT + head) + "    print(sorted(k for k in C if k in ('gv_get', 'gv_set_i', 'gv_set_f', 'set_has_i', 'set_add_i')))\n", env)
        got, used = got.splitlines(True)
        if got != want:
            k = next(k for k, (x, y) in enumerate(zip(want, got)) if x != y)
            raise AssertionError(f"{name}: Python has {want[max(0, k - 60):k + 60]!r}, this is {got[max(0, k - 60):k + 60]!r}")
        assert (used == "[]\n") == (name == "late off"), (name, used)
        if name == "default":
            assert used.count("'") == 10, used
    from fastpy.core.runtime import runtime
    assert runtime().set_tested() == (1, 1), "this Python has other sets or random numbers: all is slower, but right"
    print(f"test_late: the same in {len(WAYS)} ways")


if __name__ == "__main__":
    main()
