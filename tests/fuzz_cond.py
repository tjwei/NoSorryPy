"""Random conditions in which other code runs (__bool__, __eq__, methods that only the classes below have) before a number stops fitting in 64 bits, against plain Python.

python tests/fuzz_cond.py [first seed] [modules]"""
import ast
import contextlib
import io
import os
import random
import sys
import tempfile
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_exact import load  # noqa: E402

HEAD = """from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
class Odd:
    def __init__(self, n):
        self.n = n
    def __bool__(self):
        print("true?", self.n)
        return self.n % 3 != 0
    def __eq__(self, x):
        print("same?", self.n, x)
        return [self.n % 2, 0][x % 2:] if x % 5 else Odd(x)
    def __lt__(self, x):
        print("less?", self.n, x)
        return Odd(self.n + x)
@native
class Box:
    n: int
    def __init__(self, n: int):
        self.n = n % 1000
    def add(self, d: int) -> int:
        self.n = (self.n + d) % 100003
        return self.n * d
@native
class Sub(Box):
    def only(self, d: int) -> int:
        self.n = (self.n + 3 * d) % 1013
        return self.n * d + 1
    def ask(self, d: int) -> object:
        self.n += 1
        return Odd(d % 1000)
@native
class Third(Sub):
    def only(self, d: int) -> int:
        self.n -= 1
        return d - self.n
    def ask(self, d: int) -> object:
        print("ask", d)
        return d % 2 == 0
"""


class Gen:
    def __init__(self, r):
        self.r = r

    def num(self, d=0):
        r = self.r
        x = r.random()
        if d > 1 or x < .4:
            return r.choice(["a", "b", "t", "o.n", "1", "3", "65537"])
        if x < .7:
            return f"({self.num(d + 1)} {r.choice('+-**')} {self.num(d + 1)})"
        return r.choice([f"o.add({self.num(d + 1)})", f"o.only({self.num(d + 1)})", f"p.only({self.num(d + 1)})"])

    def odd(self):
        r = self.r
        return r.choice(["p", "q", "m[0]", "m[1]", f"p == {self.num(1)}", f"q == {self.num(2)}", f"p < {self.num(1)}", f"o.ask({self.num(2)})", f"p < {self.num(2)}", "z"]).replace("p.only", "o.only")

    def cond(self, d=0):
        r, x = self.r, self.r.random()
        if d > 2 or x < .3:
            return self.odd() if r.random() < .55 else f"{self.num()} {r.choice(['<', '!=', '>', '=='])} {self.num()}"
        if x < .45:
            return f"not {self.cond(d + 1)}"
        if x < .5:
            return f"({self.cond(d + 1)} if {self.cond(d + 1)} else {self.cond(d + 1)})"
        return f"({self.cond(d + 1)} {r.choice(['and', 'or'])} {self.cond(d + 1)})"

    def s(self):
        r = self.r
        return r.choice([f"    if {self.cond()}:\n        t += {self.num()}\n", f"    if {self.cond()}:\n        t = {self.num()}\n    else:\n        m[0] = q\n", f"    t = {self.num()} if {self.cond()} else {self.num()}\n",
                         f"    for i in range(3):\n        if {self.cond()}:\n            continue\n        t += i\n", f"    k = 0\n    while {self.cond()} and k < 3:\n        k += 1\n        xs.append(k)\n", f"    y: object = {self.cond()}\n    print(type(y).__name__)\n",
                         f"    t += len([i for i in range(3) if {self.cond(1)}])\n", f"    assert {self.cond()}, str(t)\n"]).replace("p.only", "o.only")


def program(r):
    out = HEAD
    for k in range(12):
        g = Gen(r)
        out += f"@native\ndef f{k}(a: int, b: int, o: Box, p: object, q: object, m: list[object], xs: list[int], z: Box | None) -> int:\n    t = 1\n" + "".join(g.s() for _ in range(r.randint(1, 3))) + "    return t\n"
        # (the lists are made by compiled code: a list from outside would have to be copied, and as these functions run code of others, Python would do all of the call)
        out += f"@native\ndef go{k}(a: int, b: int, o: Box, p: object, q: object, y: object, n: int, j: int, z: Box | None) -> tuple[object, list[object], list[int]]:\n    m: list[object] = [y, n]\n    xs: list[int] = [1] * j\n"
        out += f"    try:\n        return f{k}(a, b, o, p, q, m, xs, z), m, xs\n    except Exception as e:\n        return e, m, xs\n"
    return out


def main(first=0, count=10):
    warnings.simplefilter("ignore")
    import fastpy.engine as engine
    from fastpy.core import resume
    taken = {False: 0, True: 0}
    old = resume.Resume.start

    def counted(self, *args):
        taken[any(isinstance(x, (ast.Name, ast.Compare, ast.Subscript)) or "ask(" in ast.unparse(x) for x in self.calls)] += 1
        return old(self, *args)
    resume.Resume.start = counted
    bad = calls = compiled = left = 0
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(first, first + count):
            r = random.Random(seed)
            path = os.path.join(tmp, f"x{seed}.py")
            with open(path, "w") as f:
                f.write(program(r))
            m, p = load(path, f"x{seed}", False), load(path, f"x{seed}p", True)
            for k in range(12):
                for _ in range(16):
                    num = lambda: r.choice([r.randint(-9, 9), r.randint(-2**20, 2**20), r.randint(-2**62, 2**62)])
                    a, b, kind, ns = num(), num(), r.choice(["Sub", "Sub", "Third", "Box"]), [r.randint(0, 9) for _ in range(6)]
                    got = []
                    for w in (p, m):
                        o, text = getattr(w, kind)(ns[4]), io.StringIO()
                        x, mm, xs = None, [None], None
                        with contextlib.redirect_stdout(text):
                            try:
                                x, mm, xs = getattr(w, f"go{k}")(a, b, o, w.Odd(ns[0]), w.Odd(ns[1]), w.Odd(ns[2]), ns[3] % 2, ns[5] % 2, o if ns[5] % 3 else None)
                                if isinstance(x, Exception):
                                    raise x
                            except Exception as e:
                                x = type(e).__name__, "" if isinstance(e, OverflowError) else str(e)
                        got.append((repr(x), o.n, repr(xs), str(getattr(mm[0], "n", mm[0])), text.getvalue()))
                    calls += 1
                    if got[0] != got[1]:
                        bad += 1
                        if bad < 4:
                            print(f"seed {seed} f{k}({a}, {b}, {kind}, {ns})\n  python {str(got[0])[:500]}\n  native {str(got[1])[:500]}")
            u = engine.Unit.of(m.__dict__)
            compiled += len(u.core)
            left += len(u.fns) - len(u.core)
            for i in u.fns.values() if os.environ.get("WHY") else ():
                if i.bad:
                    print(seed, i.name, str(i.bad)[-160:])
    print(f"fuzz_cond: {count} modules, {calls} calls, Python took over {sum(taken.values())} times, {taken[True]} of them after such a condition, {compiled} functions compiled, {left} left to Python, {bad} wrong")
    if not taken[True]:
        print("nothing was tested")
    return bad or not taken[True]


if __name__ == "__main__":
    sys.exit(bool(main(*map(int, sys.argv[1:3]))))
