"""Random programs that build trees and chains, look at them and drop them: does everything that goes back at once (fastpy/core/region.py) really belong to nobody any more?
What has gone back is overwritten (FASTPY_CHECK_REGION), so that a use of it gives something wrong or crashes.

python tests/fuzz_region.py [first seed] [programs]"""
import importlib.util
import os
import random
import shutil
import sys
import tempfile
import threading

os.environ.setdefault("FASTPY_FREE", "always")
os.environ.setdefault("FASTPY_SOLO", "always")
os.environ["FASTPY_STRICT"] = os.environ["FASTPY_CHECK_REGION"] = "1"

HEAD = '''
@native
class N:
    v: int
    a: "N | None"
    b: "N | None"
    w: str
@native
class H:
    n: N
    xs: list[N]
    k: float
def tree(d: int, v: int) -> N:
    if d <= 0:
        return N(v, None, None, "leaf")
    return N(v, tree(d - 1, v + 1), tree(d - 2, v * 3 % 17), "n" + str(v % 7))
def chain(n: int, v: int) -> N:
    x = N(v, None, None, "end")
    for i in range(n):
        x = N(v + i, x, None, "c")
    return x
def size(n: N | None) -> int:
    return 0 if n is None else 1 + size(n.a) + size(n.b)
def look(n: N | None) -> int:
    if n is None:
        return 3
    return (n.v + 5 * look(n.a) + 7 * look(n.b) + len(n.w)) % 1000003
def left(n: N, k: int) -> N:
    while k > 0 and n.a is not None:
        n = n.a
        k -= 1
    return n
def join(x: N, y: N | None, v: int) -> N:
    return N(v, x, y, x.w)
def turn(n: N) -> None:
    n.a, n.b = n.b, n.a
    n.v += 1
def words(n: N | None) -> str:
    return "" if n is None else n.w + words(n.a)[:9] + words(n.b)[:9]
def hold(n: N, k: int) -> H:
    return H(n, [tree(k % 3, i) for i in range(k % 4)], k / 2)
def weigh(h: H) -> int:
    t = look(h.n) + int(h.k * 2)
    for n in h.xs:
        t += look(n)
    return t % 1000003
def pair(d: int, v: int) -> tuple[N, N]:
    return tree(d, v), chain(d, v)
'''


def function(r, name):
    depth, pairs = [0], r.random() < .1                # (a tuple of objects as the result of a function: that keeps the GIL so far)

    def num():
        return r.choice(["x", "y", "t % 9", *(f"i{k}" for k in range(depth[0])), str(r.randrange(6))])

    def small():
        return f"{num()} % {r.choice([3, 4, 5])}"

    def new():
        """Something that has just been made, or holds something old"""
        k = r.random()
        if k < .35:
            return f"tree({small()}, {num()})"
        if k < .6:
            return f"chain({small()}, {num()})"
        if k < .7:
            return f"left({new()}, {num()} % 3)"
        if k < .8:
            return f"join({new()}, {r.choice(['p', 'q', 'None', new()])}, {num()})"
        if k < .9:
            return f"join({r.choice(['m', new()])}, {r.choice(['p', 'None'])}, {num()})"
        return f"N({num()}, {r.choice(['p', 'q', 'None', new()])}, None, {r.choice(['s', repr('z')])})"

    def value():
        return r.choice([f"look({new()})", f"look({new()})", f"size({new()})", f"len(words({new()}))", f"weigh(hold({r.choice(['m', new()])}, {num()}))", f"{new()}.v", f"look({r.choice('pqm')})",
                         f"look({new()}.a)", f"len([{new()}, {new()}])"])

    def block(n, pad):
        return "".join(statement(pad) for _ in range(n))

    def statement(pad):
        k = r.random()
        if k < .3:
            return f"{pad}t = (t * 3 + {value()}) % 1000003\n"
        if k < .55:
            return pad + r.choice([f"p = {new()}", f"q = {new()}", f"m = {new()}", "p = q", "q = p", "p = m", "q = None", "p = None", f"u = {new()}", "u = m", f"s = (s + words({new()}))[-20:]",
                                   f"xs.append({new()})", f"xs = [{new()}]", "xs.clear()", f"h = hold({r.choice(['m', new()])}, {num()})", f"o, e = pair({small()}, {num()})" if pairs else f"o = {new()}"]) + "\n"
        if k < .75:
            return pad + r.choice([f"u.a = {r.choice(['None', new()])}", f"m.b = {new()}", "turn(u)", "turn(m)", "t += look(u)", "t += weigh(h)", "t += look(e) + o.v", "t += sum([look(n) for n in xs])",
                                   f"g = {new()}\n{pad}t += look(g)", f"g = {new()}\n{pad}g.b = {new()}\n{pad}t += look(g) + size(g)", f"g = {new()}\n{pad}turn(g)\n{pad}{r.choice('pqm')} = g.a or m" if 0 else f"g = {new()}\n{pad}t ^= g.v",
                                   f"g = {new()}\n{pad}{r.choice(['p', 'q'])} = g.a", f"g = {new()}\n{pad}xs.append(g)", f"if m.a is not None: u = m.a"]) + "\n"
        if k < .88 and depth[0] < 2:
            depth[0] += 1
            x = f"{pad}for i{depth[0] - 1} in range({r.choice(['x % 6', 'y % 6', '4', '3'])}):\n" + block(r.randrange(1, 5), pad + "    ") + (f"{pad}    if t % 5 == 0: {r.choice(['break', 'continue'])}\n" if r.random() < .3 else "")
            depth[0] -= 1
            return x
        if k < .97:
            return f"{pad}if {r.choice(['t % 2', 'x > y', 'p is None', 'q is not None'])}:\n" + block(r.randrange(1, 3), pad + "    ") + (f"{pad}else:\n" + block(r.randrange(1, 3), pad + "    ") if r.random() < .5 else "")
        return f"{pad}if t % 11 == 1: return f'{{t}} {{s}} {{look(p)}}'\n"
    clean = "    if size(p) > 200: p = None\n    if size(q) > 200: q = None\n    if size(m) > 200: m = chain(2, 1)\n    if size(u) > 200: u = chain(1, 1)\n"
    body = "".join(block(r.randrange(1, 4), "    ") + clean for _ in range(r.randrange(2, 5)))
    return (f"def {name}(x: int, y: int) -> str:\n    p: N | None = None\n    q: N | None = None\n    m = tree(2, x)\n    u = chain(2, y)\n    g = m\n    o, e = {'pair(1, x)' if pairs else 'tree(1, x), chain(1, x)'}\n"
            f"    h = hold(m, 2)\n    xs: list[N] = []\n    t, s = 0, 's'\n{body}    return f'{{t + look(q) + look(m) + look(u) + weigh(h) + len(xs)}} {{s}} {{words(u)}} {{look(p)}}'\n")


def program(r):
    return HEAD + "".join(function(r, f"f{k}") for k in range(4))


def outcome(f, a):
    try:
        return f(*a)
    except Exception as e:
        return type(e).__name__, str(e)


def main(first, many):
    from fastpy.core.runtime import runtime
    rt, calls, wrong = runtime(), 0, 0
    for seed in range(first, first + many):
        r = random.Random(seed)
        src = program(r)
        plain = {"native": lambda f: f, "__name__": "plain"}
        # @native classes make their own __init__
        exec("def native(c):\n    if isinstance(c, type):\n        names = list(c.__annotations__)\n        def __init__(self, *a):\n            for n, x in zip(names, a, strict=True): setattr(self, n, x)\n        c.__init__ = __init__\n    return c\n" + src, plain)
        args = [(r.randrange(-3, 30), r.randrange(30)) for _ in range(6)]
        want = {(n, a): outcome(plain[n], a) for n in ("f0", "f1", "f2", "f3") for a in args}
        path = os.path.join(tempfile.mkdtemp(), f"region_{seed}.py")
        with open(path, "w") as f:
            f.write("from __future__ import annotations\nfrom fastpy import native\n" + src.replace("\ndef ", "\n@native\ndef "))
        spec = importlib.util.spec_from_file_location(f"region_{seed}", path)
        m = importlib.util.module_from_spec(spec)
        sys.modules[m.__name__] = m
        spec.loader.exec_module(m)
        got = [(j, outcome(getattr(m, j[0]), j[1])) for j in want] * 1
        run = lambda: got.extend((j, outcome(getattr(m, j[0]), j[1])) for _ in range(2) for j in want)
        ts = [threading.Thread(target=run) for _ in range(2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        bad = [(j, x) for j, x in got if x != want[j]]
        calls += len(got)
        for j, x in bad[:2]:
            print(f"seed {seed} {j}: {x} instead of {want[j]}  {path}")
        wrong += len(bad)
        if not bad:
            shutil.rmtree(os.path.dirname(path))
    if rt.own_count():
        wrong += 1
        print("memory is left:", rt.own_count())
    print(f"fuzz_region: {many} programs, {calls} calls, {rt.solo_count()} alone and {rt.gil_count()} without the GIL in memory of their own ({rt.gil_lost()} failed and ran again), {rt.back_count()} times memory went back at once, {wrong} wrong")
    return wrong > 0 or rt.back_count() < calls or rt.solo_count() + rt.gil_count() < calls // 2


if __name__ == "__main__":
    sys.exit(main(*(int(x) for x in (sys.argv[1:] + ["0", "20"][len(sys.argv) - 1:]))))
