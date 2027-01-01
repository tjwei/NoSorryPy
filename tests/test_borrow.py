"""Variables that do not count their references (fastpy/core/borrow.py): one small function for each thing that the compiler has to look out for.

python tests/test_borrow.py"""
import os
import subprocess
import sys
import tempfile

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROGRAM = '''
import sys
gone = []
log = []
@native
class T:
    n: int
    row: list[int]
    kids: list[T]
    next: T | None
    def __init__(self, n: int) -> None:
        self.n = n
        self.row = [n, n + 1]
        self.kids = []
        self.next = None
@native
class D:
    n: int
    t: T
    def __init__(self, n: int, t: T) -> None:
        self.n = n
        self.t = t
    def __del__(self) -> None:
        gone.append(self.n)
        self.t.kids.clear()
@native
def make(k: int) -> T:
    if k > 1000:
        return make(k - 1)
    return T(k)
@native
def tree(k: int) -> T:
    t = make(k)
    for i in range(3):
        t.kids.append(make(k + i + 1))
    t.next = make(k + 9)
    return t
@native
def waste() -> int:
    s = 0
    for i in range(4):
        s += make(900 + i).n
    return s
@native
def plain(p: T) -> int:
    s = 0
    for t in p.kids:
        r = t.row
        for x in r:
            s += x * t.n
    return s
@native
def variable(p: T) -> int:                           # the variable that holds the object gets another one
    u = make(5)
    v = u
    s = v.n
    u = make(6)
    s += waste()
    return s + v.n + v.row[0] + u.n
@native
def variable_field(p: T) -> int:
    u = make(5)
    r = u.row
    s = len(r)
    u = make(6)
    s += waste()
    return s + r[0] + len(r) + u.n
@native
def alias(p: T) -> int:
    u = make(5)
    v = u
    return v.n + v.row[0] + u.n
@native
def item(p: T) -> int:
    t = p.kids[0]
    s = t.n
    p.kids[0] = make(7)
    s += waste()
    return s + t.n + t.row[1]
@native
def field(p: T) -> int:
    r = p.row
    s = len(r)
    p.row = [3]
    s += waste()
    return s + len(r) + r[0]
def outside(p):
    p.next = None
@native
def called(p: T) -> int:
    t = p.next
    s = 0 if t is None else t.n
    outside(p)
    s += waste()
    return s + (0 if t is None else t.n + t.row[0])
@native
def popped(p: T) -> int:
    return p.kids.pop(0).n + waste()
@native
def two_ways(p: T) -> int:
    l: list[T] = []
    for i in range(6):
        l.append(p.kids[0] if i % 2 else p)
    p.kids.clear()
    return waste() + sum([t.n + t.row[0] for t in l])
@native
def gives(p: T, k: int) -> T:
    t = p.kids[0]
    if k:
        t = p.kids[1]
    return t
@native
def given(p: T) -> int:
    a = gives(p, 0)
    b = gives(p, 1)
    p.kids.clear()
    s = waste()
    return s + a.n + b.n * 100 + a.row[0] + b.row[1]
@native
def swap(p: T) -> int:
    a = p.kids[0]
    b = p.kids[1]
    for i in range(5):
        c = a
        a = b
        b = c
    p.kids.clear()
    return waste() + a.n * 100 + b.n
@native
def deleted(p: T) -> int:                            # d goes away, and its __del__ clears the list from which t is
    d = D(1, p)
    t = p.kids[0]
    s = t.n
    d = D(2, make(3))
    s += waste()
    return s + t.n + t.row[0] + d.n
@native
def last_one(p: T, ds: list[D]) -> int:
    s = 0
    for d in ds:
        s += d.n
        if len(ds) == 3:
            ds.pop(0)
            log.append(len(gone))
    log.append(len(gone))
    return s
@native
def held_by_name(p: T, ds: list[D]) -> int:          # d keeps its object until the end, and __del__ tells when that is
    d = ds[0]
    s = d.n
    ds.pop(0)
    x = D(5, p)
    x = D(6, p)
    return s + len(ds)
@native
def cleared_by_del(p: T, ds: list[D]) -> int:
    d = D(7, p)
    e = D(8, p)
    t = p.kids[0]
    s = t.n
    d = e
    return s + t.n + t.row[0]
@native
def set_item(p: T, u: T) -> int:                     # (and nothing else happens in between)
    t = p.kids[0]
    s = t.n
    p.kids[0] = u
    return s + t.n + t.row[1]
@native
def python_goes_on(p: T, k: int) -> int:             # k * k does not fit: Python does the rest, with t
    s = 0
    for t in p.kids:
        s += t.n
        k = k * k + 1
        log.append(k)
        s += t.row[0]
    return s + k
@native
def python_goes_on_later(p: T, k: int) -> int:       # and gives t up, which nobody uses any more
    s = 0
    for i in range(6):
        t = p.kids[0]
        s += t.n
        p.kids[0] = make(8)
        s += waste()
        k = k * k + 1
        log.append(k)
    return s + k
@native
def python_and_back(p: T, k: int) -> int:
    t = p.kids[1]
    r = t.row
    s = 0
    for i in range(6):
        s += t.n + r[0]
        k = k * k + 1
        log.append(i)
    p.kids.clear()
    return s + k
@native
def quietly(p: T, k: int) -> int:                    # t and r are borrowed when Python takes over
    s = 0
    for t in p.kids:
        r = t.row
        s += t.n
        k = k * k + 1
        s += t.row[0] + r[1]
    for t in p.kids:
        k = k * k + 1
        s += t.n
    return s + k
@native
def quietly_later(p: T, k: int) -> int:              # t is there no more, and not needed either
    s = 0
    for i in range(6):
        t = p.kids[0]
        s += t.n
        p.kids[0] = make(8)
        s += waste()
        k = k * k + 1
    return s + k
@native
def fails(p: T, k: int) -> int:
    s = 0
    for t in p.kids:
        try:
            s += t.row[k]
        except IndexError:
            s += t.n
            k = 0
        s += t.n
    return s + p.kids[k + 9].n
def go():
    for f in FUNCTIONS:
        for again in range(3):
            p = tree(20)
            log.clear()
            gone.clear()
            a = [p]
            if f in (last_one, held_by_name, cleared_by_del):
                a.append([D(i, make(1)) for i in range(3)])
            elif f is set_item:
                a.append(make(9))
            elif f.__name__ in ("python_goes_on", "python_goes_on_later", "python_and_back", "quietly", "quietly_later", "fails"):
                a.append(3)
            try:
                r = f(*a)
            except Exception as e:
                r = type(e).__name__, str(e)
            print(f.__name__, r, log, gone, p.n, list(p.row), [(t.n, list(t.row)) for t in p.kids])
FUNCTIONS = [plain, variable, variable_field, alias, item, field, called, popped, two_ways, given, swap, deleted, last_one, held_by_name, cleared_by_del, set_item, python_goes_on, python_goes_on_later, python_and_back, quietly, quietly_later, fails]
go()
'''
COUNT = '''
import atexit, sys
from fastpy.core import borrow
found = {}
old = borrow.borrow
def counted(*a):
    r = old(*a)
    found.update({k: sorted(x for x in v if x[0] != "$") for k, v in r.items() if v})
    return r
borrow.borrow = counted
atexit.register(lambda: print(found, file=sys.stderr))
'''


def run(path, src, **env):
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([sys.executable, "-W", "ignore", path], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": top, **env})
    return r.returncode, r.stdout, r.stderr


# what is given away must not be counted on the ways out before that
GIVEN = '''
import sys
@native
class P:
    n: P | None
    k: list[P]
    def __init__(self):
        self.n = None
        self.k = []
    def me(self) -> P:
        return self
@native
def field(a: P, b: P, k: int):
    b.k[k].n = a
@native
def after_call(a: P, b: P, k: int):
    b.k[k].me().n = a
@native
def item(a: P, b: P, k: int):
    b.k[k].k[0] = a
for q in field, after_call, item:
    a, b = P(), P()
    x = sys.getrefcount(a)
    for _ in range(100):
        try:
            q(a, b, 2)
        except IndexError:
            pass
    assert sys.getrefcount(a) == x, (q.__name__, sys.getrefcount(a) - x)
    b.k = [P()]
    b.k[0].k = [P()]
    q(a, b, 0)
    assert sys.getrefcount(a) == x + 1, (q.__name__, sys.getrefcount(a) - x)
'''


def main():
    with tempfile.TemporaryDirectory() as d:
        head = "from __future__ import annotations\n"
        for exact in False, True:
            code, _, err = run(f"{d}/given.py", head + "__fastpy_exact__ = True\n" * exact + "from fastpy import native\n" + GIVEN)
            assert not code, err[-800:]
        code, want, err = run(f"{d}/plain.py", head + "native = lambda x: x\n" + PROGRAM)
        assert not code, err
        want = want.splitlines()
        for exact in False, True:
            src = head + "__fastpy_exact__ = True\n" * exact + "from fastpy import native\n" + COUNT + PROGRAM
            for env in {"PYTHONMALLOC": "debug"}, {}, {"FASTPY_BORROW": "off"}, *({"FASTPY_CHECK_BORROW": str(k)} for k in range(3)):
                code, have, err = run(f"{d}/native.py", src, **env)
                assert not code, (exact, env, err[-1500:])
                have = have.splitlines()
                assert len(want) == len(have)
                for x, y in zip(want, have):
                    if x != y and not (not exact and "OverflowError" in y):
                        sys.exit(f"exact={exact} {env}\nPython {x}\nfastpy {y}")
                if env == {}:
                    found = eval(err.splitlines()[-1])
                    print("exact" if exact else "default", found)
                    for f, x in ("plain", "t"), ("plain", "r"), ("alias", "v"):
                        assert x in found.get(f, ()), (f, x)             # these can do without
                    for f, x in ("variable", "v"), ("variable_field", "r"), ("item", "t"), ("field", "r"), ("called", "t"), ("deleted", "t"), ("last_one", "d"), ("held_by_name", "d"), ("cleared_by_del", "t"), ("set_item", "t"):
                        assert x not in found.get(f, ()), (f, x)         # and these cannot
    print("test_borrow: all passed")


if __name__ == "__main__":
    main()
