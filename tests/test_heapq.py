"""heapq on lists that are compiled: the same results, the same heaps and the same errors as Python's, also where only Python knows how to compare.

python tests/test_heapq.py [SEED]"""
from __future__ import annotations

import copy
import heapq
import os
import random
import subprocess
import sys
import textwrap
from heapq import heappop, heappush
from unittest import mock

HEAD = """from __future__ import annotations
import heapq
from heapq import heappush as put, heappop as take
from fastpy import native
__fastpy_exact__ = {exact}
"""
BODY = """
@native
def work_{n}(h: list[{t}], xs: list[{t}], ops: list[int]) -> tuple[list[{t}], list[{t}]]:
    out: list[{t}] = []
    heapq.heapify(h)
    k = 0
    for o in ops:
        x = xs[k % len(xs)]
        k += 1
        if o == 0: heapq.heappush(h, x)
        elif o == 1:
            if h: out.append(heapq.heappop(h))
        elif o == 2: out.append(heapq.heappushpop(h, x))
        elif o == 3:
            if h: out.append(heapq.heapreplace(h, x))
        elif o == 4: put(h, x)
        elif h: out.append(take(h))
    return out, h
@native
def most_{n}(h: list[{t}], xs: list[{t}], ops: list[int]) -> tuple[list[{t}], list[{t}]]:
    out: list[{t}] = []
    heapq.heapify_max(h)
    k = 0
    for o in ops:
        x = xs[k % len(xs)]
        k += 1
        if o == 0 or o == 4: heapq.heappush_max(h, x)
        elif o == 1 or o == 5:
            if h: out.append(heapq.heappop_max(h))
        elif o == 2: out.append(heapq.heappushpop_max(h, x))
        elif h: out.append(heapq.heapreplace_max(h, x))
    return out, h
@native
def sort_{n}(xs: list[{t}]) -> list[{t}]:
    h = []
    for x in xs: heappush_(h, x)
    return [heapq.heappop(h) for _ in range(len(h))]
"""
REST = """
heappush_ = heapq.heappush
@native
def things(xs: list[tuple[int, object]], n: int) -> list[tuple[int, object]]:
    h: list[tuple[int, object]] = []
    out: list[tuple[int, object]] = []
    for x in xs:
        try:
            if len(h) < n: heapq.heappush(h, x)
            elif x[0] == 1: out.append(heapq.heapreplace(h, x))
            else: out.append(heapq.heappushpop(h, x))
        except KeyError as e:
            out += h
    try:
        while h: out.append(heapq.heappop(h))
    except KeyError as e:
        out += h
    return out
@native
def things_max(xs: list[tuple[int, object]], n: int) -> list[tuple[int, object]]:
    h: list[tuple[int, object]] = []
    out: list[tuple[int, object]] = []
    for x in xs:
        try:
            if len(h) < n: heapq.heappush_max(h, x)
            elif x[0] == 1: out.append(heapq.heapreplace_max(h, x))
            else: out.append(heapq.heappushpop_max(h, x))
        except KeyError as e:
            out += h
    return out + h
@native
def things_all(xs: list[tuple[int, object]], n: int) -> list[tuple[int, object]]:
    try:
        heapq.heapify(xs)
    except KeyError:
        return xs + xs
    return xs
@native
def none(h: list[int]) -> int:
    return heapq.heappop(h)
@native
def none2(h: list[int]) -> int:
    return heapq.heapreplace(h, 1)
@native
def paths(graph: list[list[tuple[int, int]]], a: int) -> list[int]:
    far = [-1] * len(graph)
    todo = [(0, a)]
    while todo:
        d, x = heapq.heappop(todo)
        if far[x] >= 0:
            continue
        far[x] = d
        for y, w in graph[x]:
            if far[y] < 0:
                heapq.heappush(todo, (d + w, y))
    return far
@native
def patched(f: object, n: int) -> int:
    h = [5, 3, 4]
    heapq.heapify(h)
    s = 0
    for i in range(n):
        if i == 2: f()
        s = s * 10 + heapq.heappop(h)
    return s
"""


class Odd(int):
    """Compares as it likes"""
    def __lt__(self, o):
        return int(self) % 7 < int(o) % 7


class Loud(int):
    seen = []

    def __lt__(self, o):
        Loud.seen.append((int(self), int(o)))
        if len(Loud.seen) % 11 == 0:
            raise KeyError(len(Loud.seen))
        return int(self) < int(o)


class Thing:
    fails = 0

    def __init__(self, v):
        self.v = v

    def __lt__(self, o):
        Loud.seen.append((self.v, o.v))
        if Thing.fails and len(Loud.seen) % Thing.fails == 0:
            raise KeyError(len(Loud.seen))
        return self.v < o.v

    def __repr__(self):
        return f"Thing({self.v})"


def value(r, t, odd):
    if t == "int":
        return r.choice([r.randrange(20), r.randrange(-9**9, 9**9)]) if not odd or r.random() < .9 else r.choice([2**70, -2**80, Odd(r.randrange(50)), True])
    if t == "float":
        return r.choice([r.random(), 0.0, -0.0, 1.5]) if not odd or r.random() < .8 else r.choice([float("nan"), float("inf")])
    if t == "bool":
        return r.random() < .5
    if t == "str":
        return "".join(r.choice("abé你") for _ in range(r.randrange(4)))
    if t == "bytes":
        return bytes(r.randrange(3) for _ in range(r.randrange(4)))
    return tuple(value(r, x.strip(), odd) for x in t[6:-1].split(","))


def outcome(f, *a):
    a = copy.deepcopy(a)
    try:
        v = f(*a)
    except Exception as e:
        v = type(e).__name__, str(e)
    return repr((v, a)), [list(map(type, x)) for x in a if type(x) is list]


def same(f, *a):
    Loud.seen = []
    want = outcome(f.func, *a), Loud.seen
    Loud.seen = []
    got = outcome(f, *a), Loud.seen
    assert got == want, f"{f.__name__}{a!r:.600}\n  {got!r:.900}\n  {want!r:.900}"


def main(seed):
    r = random.Random(seed)
    kinds = ["int", "float", "bool", "str", "bytes", "tuple[int, int]", "tuple[float, str]", "tuple[str, bytes, bool]"]
    n = 0
    for exact in False, True:
        g = {"__name__": "m"}
        text = HEAD.format(exact=exact) + REST + "".join(BODY.format(n=i, t=t) for i, t in enumerate(kinds))
        name = f"heaps_{exact}"
        import types
        m = types.ModuleType(name)
        sys.modules[name] = m
        path = os.path.join(TMP, name + ".py")
        open(path, "w").write(text)
        m.__file__ = path
        exec(compile(text, path, "exec"), m.__dict__)
        for i, t in enumerate(kinds):
            for k in range(60):
                odd = exact and k % 3 == 0
                size = r.choice([0, 1, 2, 3, 7, 30, 200])
                h, xs = [value(r, t, odd) for _ in range(size)], [value(r, t, odd) for _ in range(r.randrange(1, 40))]
                ops = [r.randrange(6) for _ in range(r.randrange(80))]
                same(getattr(m, f"work_{i}"), h, xs, ops)
                if hasattr(heapq, "heappop_max"):
                    same(getattr(m, f"most_{i}"), h, xs, ops)
                same(getattr(m, f"sort_{i}"), xs)
                n += 3
        if exact:                                    # what compares is Python code: it sees the same, in the same order, and its errors leave the same behind
            for k in range(60):
                h = [(Loud(r.randrange(9)), r.randrange(9)) for _ in range(r.randrange(12))]
                same(m.work_5, h, [(Loud(r.randrange(9)), 1) for _ in range(5)], [r.randrange(6) for _ in range(20)])
        # the same number in front: then objects are compared, by Python code that sees the heap, and sometimes fails
        for k in range(150):
            xs = [(r.randrange(3), Thing(r.randrange(6))) for _ in range(r.randrange(25))]
            for f in m.things, m.things_max, m.things_all:
                Thing.fails = r.choice([0, 0, 5, 9])
                same(f, xs, r.randrange(2, 5))
        Thing.fails = 0
        same(m.none, [])
        same(m.none2, [])
        graph = [[(r.randrange(300), r.randrange(1, 50)) for _ in range(4)] for _ in range(300)]
        same(m.paths, graph, 0)
        # a function of heapq is replaced, for a while or while the code runs
        same(m.patched, lambda: None, 3)
        with mock.patch("heapq.heappop", lambda h: 7):
            assert m.patched(lambda: None, 3) == 777
        assert m.patched(lambda: None, 3) == 345
        old = heapq.heappop
        def change():
            heapq.heappop = lambda h: 8
        try:
            assert m.patched(change, 3) == 348, m.patched
        finally:
            heapq.heappop = old
        assert m.patched(lambda: None, 3) == 345
        from fastpy import engine
        done = {i.name for i in engine.Unit.of(m.__dict__).core.values()}
        assert {"paths", "none", "patched", "things", "things_max", "things_all", *(f"{x}_{i}" for i in range(len(kinds)) for x in ("work", "sort"))} <= done, done
    e = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\nimport heaps_True as m\nprint(m.none([3, 4]))" % TMP], capture_output=True, text=True)
    assert (e.stdout, e.stderr) == ("3\n", ""), e    # (nothing is said at the end)
    print(f"test_heapq: ok, {n} comparisons")


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as TMP:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10**6))
