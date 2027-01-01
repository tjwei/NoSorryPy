"""Random programs full of `float | None`: results of functions and variables that core/bare.py keeps as two values.  Compared with Python.

    fuzz_bare.py FIRST COUNT [c]        c: with the C compiler as back end"""
import os
import random
import re
import sys
import tempfile
import types

sys.path.insert(len(sys.path) if "FASTPY_LIB" in os.environ else 0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if "c" in sys.argv[3:]:
    os.environ["FASTPY_BACKEND"] = "c"

DIR = tempfile.TemporaryDirectory()
HEAD = '''from __future__ import annotations
MODE
LOG = []
class Other:
    def __init__(self, r):
        self.r = r
    def hit(self, x):
        k = int(abs(x) * 4) % 5
        return None if k == 0 else INT if k == 1 else x * self.r if k < 4 else ODD
    def size(self, x):
        return x + 0.5
@native
class A:
    r: float
    def __init__(self, r: float):
        self.r = r
    def hit(self, x: float) -> float | None:
        d = self.r - x * x
        return None if d < 0 else d
    def size(self, x: float) -> float:
        return self.r * x
@native
class B:
    n: int
    last: float | None
    def __init__(self, n: int):
        self.n = n
        self.last = None
    def hit(self, x: float) -> float | None:
        old = self.last
        self.last = x if x > 0.25 else None
        return old
    def size(self, x: float) -> float:
        if x > 9.0:
            raise ValueError(self.n)
        return x - self.n
'''


class Gen:
    def __init__(self, r):
        self.r, self.fns = r, []

    def num(self, d=0):
        r = self.r
        k = r.randrange(9 if d < 2 else 5)
        if k < 2:
            return r.choice(("x", "y", "s"))
        if k == 2:
            return repr(r.choice((0.0, -0.0, 0.5, 1.5, -2.25, 3.0)))
        if k < 5:
            return f"({r.choice('xys')} {r.choice('+-*')} {r.choice(('0.5', '1.25', 'x', 'y'))})"
        if k == 5:
            return f"({self.num(d + 1)} {r.choice('+-*')} {self.num(d + 1)})"
        if k == 6:
            return f"({r.choice(self.maybes)} or {self.num(d + 1)})"
        m = r.choice(self.maybes)
        return f"({m} {r.choice('+-*')} {self.num(d + 1)})" if r.random() < .3 else f"({m} if {m} is not None else {self.num(d + 1)})"

    def maybe(self, d=0):
        r = self.r
        k = r.randrange(9)
        if k < 2:
            return r.choice(self.maybes)
        if k == 2:
            return "None"
        if k < 5 and self.fns:
            f = r.choice(self.fns)
            return f"{f}(n - 1, {self.num(1)}, {self.num(1)}, o)"
        if k == 5:
            return f"{r.choice(('a', 'b'))}.hit({self.num(1)})"
        if k == 6:
            return f"(None if {self.test()} else {self.num(1)})"
        return self.num()

    def test(self):
        r = self.r
        m = r.choice(self.maybes)
        return r.choice((f"{m} is None", f"{m} is not None", f"{m} is not None and {m} > {self.num(2)}", f"{r.choice('xy')} < {r.choice('sy')}", f"{m} is None or {m} < 1.0"))

    def stmt(self, ind, d=0):
        r, p = self.r, "    " * ind
        k = r.randrange(16 if d < 2 else 9)
        if k < 4:
            return [f"{p}{r.choice(self.maybes)} = {self.maybe()}"]
        if k == 4:
            return [f"{p}{r.choice(('s', 'y'))} = {self.num()}"]
        if k == 5:
            return [f"{p}{r.choice(self.maybes)} = o.hit({self.num(1)})"]
        if k == 6:
            return [f"{p}s = o.size({self.num(1)})"]
        if k == 7:
            return [f"{p}LOG.append({r.choice(self.maybes)})"]
        if k == 8:
            return [f"{p}{r.choice(('L', 'L', 'M'))}.append({self.maybe()})"] if r.random() < .5 else [f"{p}p, q = q, p"]
        if k < 11:
            out = [f"{p}if {self.test()}:", *self.body(ind + 1, d + 1)]
            return out + ([f"{p}else:", *self.body(ind + 1, d + 1)] if r.random() < .5 else [])
        if k < 13:
            i = f"i{ind}"
            return [f"{p}for {i} in range({r.randint(1, 4)}):", *self.body(ind + 1, d + 1), *([f"{p}    if {self.test()}:", f"{p}        {r.choice(('break', 'continue'))}"] if r.random() < .4 else [])]
        if k == 13:
            return [f"{p}try:", *self.body(ind + 1, d + 1), f"{p}except (TypeError, ValueError):", *self.body(ind + 1, d + 1)]
        if k == 14:
            return [f"{p}if {self.test()}:", f"{p}    return {self.maybe()}"]
        return [f"{p}try:", *self.body(ind + 1, d + 1), f"{p}finally:", f"{p}    LOG.append({r.choice(self.maybes)})"]

    def body(self, ind, d):
        return [l for _ in range(self.r.randint(1, 3)) for l in self.stmt(ind, d)]

    def function(self, name):
        r = self.r
        self.maybes = ["p", "q", "t"]
        self.fns.append(name)
        out = ["@native", f"def {name}(n: int, x: float, y: float, o: object) -> float | None:", "    if n <= 0:", f"        return {r.choice(('None', 'x', 'x * y'))}",
               "    a = A(x)", "    b = B(n)", "    s = 0.0", "    L: list[float | None] = []", "    M: list[object] = []",
               "    p: float | None = None", f"    q: float | None = {r.choice(('None', 'x', 'y + 1.0'))}", "    t: float | None = a.hit(y)"]
        for _ in range(r.randint(3, 8)):
            out += self.stmt(1)
        return out + ["    LOG.append((L, M))"] * (r.random() < .5) + [f"    return {self.maybe()}"]


def program(seed):
    r = random.Random(seed)
    g = Gen(r)
    fs = [f"f{k}" for k in range(r.randint(2, 4))]
    lines = [l for f in fs for l in g.function(f)]
    for f in fs:
        lines += ["@native", f"def go_{f}(n: int, x: float, y: float, o: object) -> object:", f"    return {f}(n, x, y, o)"]
    return "\n".join(lines), fs


def calls(text, fs, name, odd, native, whole):
    m = types.ModuleType(name)
    m.__file__ = os.path.join(DIR.name, name + ".py")
    g = m.__dict__
    sys.modules[name] = m
    head = HEAD.replace("MODE", f"from fastpy import native\n__fastpy_exact__ = {native == 'exact'}" if native else "native = lambda f: f")
    g.update(ODD=odd, INT=3 if whole else 3.0)
    with open(m.__file__, "w") as f:
        f.write(head + text)
    exec(compile(head + text, m.__file__, "exec"), g)
    out = []
    for f in fs:
        for o in (g["A"](2.0), g["B"](2), g["Other"](1.5)):
            for n, x, y in ((0, 1.5, 0.5), (1, 0.5, 1.0), (2, 1.25, -0.5), (3, -1.0, 2.0)):
                g["LOG"].clear()
                try:
                    v = repr(g["go_" + f](n, x, y, o))
                except Exception as e:
                    v = type(e).__name__ if native != "exact" else repr(e)
                out.append((f, type(o).__name__, n, v, repr(g["LOG"])))
    return out, m


def main():
    from fastpy import engine
    from fastpy.core import bare
    first, count = int(sys.argv[1]), int(sys.argv[2])
    two, split, wrong, compiled, left, ran = 0, 0, 0, 0, {}, 0
    old, go = bare.bare, bare.Split.go

    def seen(funcs, *a):
        nonlocal two
        k = old(funcs, *a)
        two += k
        return k

    def went(self):
        nonlocal split
        split += len(self.vars)
        return go(self)
    bare.bare, bare.Split.go = seen, went
    for seed in range(first, first + count):
        text, fs = program(seed)
        for way in ("exact", "default"):
            odd = random.Random(seed).choice((7, 2.5, None, "a")) if way == "exact" else 2.5       # (without `exact`, types are what the program says)
            a, _ = calls(text, fs, f"py{seed}", odd, "", way == "exact")
            b, m = calls(text, fs, f"{way}{seed}", odd, way, way == "exact")
            if way == "default":
                a = [(*q[:3], q[3], q[4]) for q in a]
            for i in engine.Unit.of(m.__dict__).fns.values():
                compiled += not i.bad
                if i.bad:
                    k = str(i.bad).split("error[")[-1][:110]
                    left[k] = left.get(k, 0) + 1
            whole = lambda q: (*q[:3], *(re.sub(r"(?<![\w.])(\d+)\.0(?!\d)", r"\1", x) for x in q[3:]))         # (3 given to an `x: float` is 3.0 from then on)
            for p, q in zip(map(whole, a), map(whole, b)):
                ran += 1
                same = p[:3] == q[:3] and p[4] == q[4] and (p[3] == q[3] or p[3].split("(")[0] == q[3].split("(")[0] and "Error" in p[3])
                if not same:
                    wrong += 1
                    if wrong <= 3:
                        print(f"seed {seed} {way}\n  python {p}\n  native {q}")
                        with open(os.path.join(os.environ.get("TMPDIR", "/tmp"), f"fuzz_bare_{seed}.py"), "w") as f:
                            f.write(text)
                    break
    if os.environ.get("WHY"):
        for k, v in sorted(left.items(), key=lambda x: -x[1])[:12]:
            print(v, k)
    print(f"fuzz_bare: {count} programs, {ran} calls, {compiled} functions compiled ({sum(left.values())} not), {two} with two values, {split} variables split, {wrong} WRONG")
    return wrong or not two or not split


if __name__ == "__main__":
    sys.exit(bool(main()))
