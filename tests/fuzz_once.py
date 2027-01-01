"""Random loops with objects that are often the same in every round (core/once.py), against plain Python: results, what the objects hold after it, which of them are the same.

python tests/fuzz_once.py [first seed] [programs]"""
import ast
import os
import random
import subprocess
import sys
import tempfile
import types
import warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_once import look  # noqa: E402

HEAD = '''
@native
class V:
    x: float
    y: float
    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y
    def minus(self, o: V) -> V:
        return V(self.x - o.x, self.y - o.y)
    def half(self) -> V:
        if self.x > 50.0:
            raise ValueError("large")
        return V(self.x / 2, self.y / 2)
    def shift(self, d: float) -> float:
        self.y += d
        return self.y
    def dot(self, o: V) -> float:
        return self.x * o.x + self.y * o.y
@native
class R:
    p: V
    v: V
    n: float
    def __init__(self, p: V, v: V) -> None:
        self.p = p
        self.v = v.half()
        self.n = 1.0
    def far(self) -> float:
        return self.p.x + self.v.x * self.n
@native
class S:
    c: V
    last: R | None
    def __init__(self, c: V) -> None:
        self.c = c
        self.last = None
    def t(self, r: R) -> float:
        return self.c.dot(r.v) + r.p.x + r.n
    def hold(self, r: R) -> float:
        if self.c.x > 2.0:
            self.last = r
        return r.v.x
    def spoil(self, r: R) -> float:
        if self.c.x > 3.0:
            r.n += 1.0
        return r.far()
    def own(self, r: R) -> float:
        self.c.x += 1.0
        return r.far() + self.c.x
    def vec(self, r: R) -> V:
        return r.v
    def near(self, r: R) -> bool:
        return r.far() > self.c.x
'''
AFTER = '''
class Below(S):
    def t(self, r):
        r.p.x += 2.0
        return r.v.x
class Below2(S):
    def t(self, r):
        S.kept_.append(r.v)
        return r.v.y + r.n
class Dies:
    def __init__(self, c): self.c = c
    def __del__(self): self.c.x += 1.0
'''


class Gen:
    def __init__(self, r):
        self.r = r

    def vec(self, d=0):
        r = self.r
        if d > 1 or r.random() < .6:
            return r.choice(["a", "a", "b", "b", "a", "s.c", "w"])
        return f"{self.vec(d + 1)}.minus({self.vec(d + 1)})" if r.random() < .7 else f"V({self.num()}, {self.num()})"

    def num(self):
        return self.r.choice(["1.5", "2.0", "a.x", "b.y", "k0", "s.c.y"])

    def ray(self):
        return f"R({self.vec()}, {self.vec()})" if self.r.random() < .85 else "keep"

    def value(self):
        r = self.r
        return r.choice([f"s.t({self.ray()})"] * 5 + [f"s.hold({self.ray()})", f"s.spoil({self.ray()})", f"s.own({self.ray()})", f"{self.ray()}.far()", f"{self.vec()}.dot({self.vec()})", f"s.vec({self.ray()}).x"])

    def stmt(self, d, deep):
        r, pad = self.r, "    " * d
        k = r.random()
        if k < .55:
            return f"{pad}z = z * 0.5 + {self.value()}\n"
        if k < .6:
            return f"{pad}{r.choice('abw')} = {self.vec()}\n"
        if k < .65:
            return f"{pad}z += {r.choice(['a', 'b', 's.c'])}.shift(0.25)\n"
        if k < .68:
            return f"{pad}{r.choice('ab')}.x += 0.5\n"
        if k < .72:
            return f"{pad}out.append({r.choice(['s.vec(' + self.ray() + ')', self.vec()])})\n"
        if k < .75:
            return f"{pad}rays.append({self.ray()})\n"
        if k < .78:
            return f"{pad}keep = {self.ray()}\n"
        if k < .81:
            return f"{pad}xs[i % len(xs)] = None\n"
        if k < .84:
            return f"{pad}if s.near({self.ray()}):\n{pad}    {r.choice(['continue', 'break', 'z += 1.0', 'return z'])}\n"
        if k < .92 and deep < 2:
            return f"{pad}if s.c.x > {r.randint(0, 3)}.0:\n" + self.body(d + 1, deep + 1)
        if k < .96 and deep < 2:
            return f"{pad}try:\n" + self.body(d + 1, deep + 1) + f"{pad}except ValueError:\n{pad}    z += 100.0\n"
        if deep < 1:
            return f"{pad}for s in ss[:{r.randint(1, 3)}]:\n" + self.body(d + 1, deep + 1)
        return f"{pad}z += 0.125\n"

    def body(self, d, deep):
        return "".join(self.stmt(d, deep) for _ in range(self.r.randint(1, 3)))

    def func(self, n):
        return (f"@native\ndef f{n}(ss: list[S], a: V, b: V, xs: list[object], out: list[V], rays: list[R], k0: float) -> float:\n    z = 0.0\n    i = 0\n    w = b\n    keep = R(b, a)\n"
                f"    for s in ss:\n        i += 1\n{self.body(2, 0)}    return z\n")


def one(seed, way):
    from fastpy.core import once
    r, made, old = random.Random(seed), set(), once.once

    def watched(*a):
        x = old(*a)
        made.update(x[0])
        return x
    once.once = watched
    g = Gen(r)
    warnings.simplefilter("ignore", RuntimeWarning)
    src = HEAD + "".join(g.func(n) for n in range(6))
    out = []
    with tempfile.TemporaryDirectory() as d:
        m = sys.modules["m"] = types.ModuleType("m")
        m.__file__ = os.path.join(d, "m.py")
        src = f"from __future__ import annotations\nfrom fastpy import native\n__fastpy_exact__ = {way == 'exact'}\n" + (src if way != "python" else src.replace("@native\n", "")) + AFTER
        with open(m.__file__, "w") as f:
            f.write(src)
        exec(compile(src, m.__file__, "exec"), m.__dict__)
        V, S = m.V, m.S
        kept = S.kept_ = []
        for n in range(6):
            for _ in range(8):
                kept.clear()
                a, b = V(r.randint(0, 9) / 2, 2.0), V(r.choice((3.0, 7.5, 200.0)), 5.0)
                same = r.random() < .15
                ss = [r.choice((S, S, S, S, m.Below, m.Below2))(r.choice((a, None, None, None, None)) or V(float(r.randint(0, 5)), 1.0)) for _ in range(r.randint(0, 6))]
                xs, vs, rs = [r.choice((1.5, None, m.Dies(a), m.Dies(b))) for _ in range(3)], [], []
                try:
                    z = getattr(m, f"f{n}")(ss, a, a if same else b, xs, vs, rs, 0.5)
                except Exception as e:
                    z = type(e).__name__, str(e)
                xs = None
                out.append((n, look([z, a, b, ss, vs, rs, kept], {})))
        bad = []
        if way != "python":
            from fastpy import engine
            bad = [i.name for i in engine.Unit.of(m.__dict__).fns.values() if i.bad]
    print(repr((out, len(made), len(bad))))


def main(first=0, count=20):
    from concurrent.futures import ThreadPoolExecutor
    ways, jobs = ("python", "default", "exact"), [(seed, way) for seed in range(first, first + count) for way in ("python", "default", "exact")]

    def run(j):
        p = subprocess.run([sys.executable, __file__, "one", *map(str, j)], capture_output=True, text=True, env={**os.environ, "PYTHONMALLOC": "debug", "FASTPY_CHECK_STACK": "1"})
        return ast.literal_eval(p.stdout) if not p.returncode else ([(-1, f"it ended with {p.returncode}: {p.stderr[-400:]}")], 0, 0)
    with ThreadPoolExecutor(2) as pool:
        got = dict(zip(jobs, pool.map(run, jobs)))
    bad = calls = 0
    for seed in range(first, first + count):
        for way in ways[1:]:
            a, b = got[seed, "python"][0], got[seed, way][0]
            calls += len(b)
            wrong = [(x, y) for x, y in zip(a, b) if x != y] or ([(len(a), len(b))] if len(a) != len(b) else [])
            if wrong:
                bad += 1
                print(f"seed {seed} {way}\n  python {str(wrong[0][0])[:600]}\n  here   {str(wrong[0][1])[:600]}")
    print(f"fuzz_once: {count} programs, {calls} calls, made once: {sum(x[1] for x in got.values())} places, {sum(x[2] for x in got.values())} functions not compiled, {bad} wrong")
    return bad


if __name__ == "__main__":
    a = sys.argv[1:]
    sys.exit(bool(one(int(a[1]), a[2]) if a[:1] == ["one"] else main(*map(int, a))))
