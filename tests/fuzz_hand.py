"""Random programs that hang objects about: variables and slots give objects to each other, in loops and branches, with calls and exceptions between (fastpy/core/hand.py, twin.py).
The answers must be those of Python, freed memory is overwritten (PYTHONMALLOC=debug), and in the end nothing may be left.

  python tests/fuzz_hand.py [first seed] [how many]"""
import gc
import importlib.util
import os
import random
import subprocess
import sys
import tempfile

HEAD = '''from __future__ import annotations
from fastpy import native
LOG = []
@native
class N:
    v: int
    a: "N | None"
    b: "N | None"
@native
class D:
    v: int
    n: "N | None"
    d: "D | None"
    def __del__(self) -> None:
        LOG.append(self.v)
@native
def look(n: N | None, deep: int) -> int:
    if n is None or deep == 0:
        return 1
    return (n.v * 3 + look(n.a, deep - 1) * 5 + look(n.b, deep - 1) * 7) % 1000003
@native
def same(n: N | None) -> N | None:
    return n
@native
def cut(n: N | None) -> N | None:
    if n is None:
        return None
    m = n.a
    n.a = None
    return m
@native
def turn(c: N | None) -> N | None:
    p: N | None = None
    k = 0
    while c is not None and k < 50:
        x = c.a
        c.a = p
        p = c
        c = x
        k += 1
    return p
@native
def size(c: N | None) -> int:
    k = 0
    while c is not None and k < 50:
        k += 1
        c = c.a
    return k
@native
def must(n: N | None) -> N:
    if n is None:
        raise ValueError
    return n
'''


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.out, self.loops = [], 0

    def value(self):
        r, x = self.r, self.r.choice(NAMES)
        return r.choice([x, x, x, "None", f"N(i + {r.randrange(9)}, {r.choice(NAMES)}, {r.choice(NAMES)})", f"N({r.randrange(9)}, None, {x})", f"same({x})", f"cut({x})", f"turn({x})", f"xs[{r.randrange(3)}]"])

    def body(self, depth, pad):
        for _ in range(self.r.randint(1, 4 if depth else 7)):
            self.statement(depth, pad)

    def statement(self, depth, pad):
        r, w = self.r, lambda s: self.out.append(pad + s)
        (x, y), z, s = r.sample(NAMES, 2), r.choice(NAMES), r.choice("ab")
        k = r.randrange(17)
        if k < 4:
            w(f"{x} = {self.value()}")
        elif k < 7:
            w(f"if {y} is not None:")
            w(f"    {x} = {y}.{s}")
        elif k < 10:
            w(f"if {x} is not None:")
            w(f"    {x}.{s} = {self.value()}")
        elif k == 10:                                # as when a list is turned round
            w(f"if {x} is not None:")
            w(f"    {y} = {x}.{s}")
            w(f"    {x}.{s} = {z}")
            w(f"    {z} = {x}")
            w(f"    {x} = {y}")
        elif k == 11:
            w(f"t = (t * 31 + look({x}, 3) + size({y})) % 1000003")
        elif k == 12:
            w(f"xs[{r.randrange(3)}] = {self.value()}")
        elif k == 13 and depth < 2:
            w("try:")
            w(f"    {x} = must({y}).{s}")
            self.body(depth + 1, pad + "    ")
            w("except ValueError:")
            w("    t += 1")
            if r.random() < .5:
                w(f"    {z} = {x}")
        elif k == 14 and depth < 2:
            w(f"if (i + t) % {r.randint(2, 4)} == 0:")
            self.body(depth + 1, pad + "    ")
            if r.random() < .6:
                w("else:")
                self.body(depth + 1, pad + "    ")
        elif k == 15 and depth < 2:
            self.loops += 1
            w(f"for j{self.loops} in range({r.randint(2, 4)}):")
            self.body(depth + 1, pad + "    ")
        elif k == 16 and depth < 2:
            self.loops += 1
            w(f"k{self.loops} = 0")
            w(f"while {x} is not None and k{self.loops} < 6:")
            w(f"    k{self.loops} += 1")
            self.body(depth + 1, pad + "    ")
            w(f"    if {x} is not None:")
            w(f"        {x} = {x}.{s}")
        else:
            q, p = r.sample(["e", "f", "g"], 2)
            w(r.choice([f"{q} = D(i * 10 + {r.randrange(9)}, {x}, {p})", f"{q} = {p}", f"{q} = None", f"if {q} is not None:\n{pad}    {p} = {q}.d\n{pad}    {q}.d = None\n{pad}    {q} = {p}", f"if {q} is not None:\n{pad}    {x} = {q}.n"]))


NAMES = ["p", "q", "c", "d", "h"]


def program(seed, count=4):
    out = [HEAD]
    for k in range(count):
        g = Gen(seed * 100 + k)
        g.body(0, "        ")
        text = "\n".join(g.out)
        out.append(f"@native\ndef f{k}(p: N | None, q: N | None, n: int) -> int:\n    c: N | None = None\n    d: N | None = p\n    h: N | None = None\n"
                   f"    e: D | None = None\n    f: D | None = None\n    g: D | None = None\n    xs: list[N | None] = [None, p, q]\n    t = 0\n    for i in range(n):\n{text}\n"
                   f"    for x in (p, q, c, d, h):\n        t = (t * 31 + look(x, 4)) % 1000003\n    return t\n".replace("for x in (p, q, c, d, h):\n        t = (t * 31 + look(x, 4)) % 1000003", "\n    ".join(f"t = (t * 31 + look({x}, 4)) % 1000003" for x in NAMES)))
    return "".join(out)


def load(path, name):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    sys.modules[name] = m
    s.loader.exec_module(m)
    return m


def results(m, count=4, tidy=True):
    out = []
    for k in range(count):
        for n in (0, 1, 2, 5, 9):
            m.LOG.clear()
            p = m.N(1, m.N(2, None, None), m.N(3, m.N(4, None, None), None))
            q = m.N(5, p, None)
            r = getattr(m, f"f{k}")(p, q, n)
            out.append((k, n, r, m.look(p, 5), m.look(q, 5), list(m.LOG)))
            p.a = p.b = q.a = q.b = None
            if tidy:
                gc.collect()
    return out


def child(path, mode):
    made = [0, 0]
    if mode == "native":
        from fastpy.core import driver
        build = driver.build

        def count(*a, **k):
            got = build(*a, **k)
            made[0] += getattr(got[2], "handed", 0)
            made[1] += getattr(got[2], "twins", 0)
            return got
        driver.build = count
    m = load(path, "hand_program")
    for x in results(m):
        print(x)
    if mode == "native":
        def blocks(times):
            for _ in range(times):
                results(m, 4, False)
            gc.collect()
            return sys.getallocatedblocks()
        blocks(30)                                   # (Python's own caches fill up first)
        had = [blocks(40) for _ in range(7)]
        more = min(b - a for a, b in zip(had, had[1:]))          # what is lost once in a round makes at least 40 each time; a cache stops growing
        objects = sum(type(o).__name__ in ("N", "D") for o in gc.get_objects())
        if more >= 40 or objects:
            print("LEFT", more, objects)
        print("MADE", *made)


def main(first, many):
    with tempfile.TemporaryDirectory() as cache:             # (what is in the cache would not be counted)
        return check(first, many, cache)


def check(first, many, cache):
    wrong = handed = twins = 0
    top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for seed in range(first, first + many):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "hand_program.py")
            with open(path, "w") as f:
                f.write(program(seed))
            exactly = os.path.join(d, "hand_exact.py")
            with open(exactly, "w") as f:
                f.write(program(seed).replace("annotations\n", "annotations\n__fastpy_exact__ = True\n", 1))
            got = []
            for file, mode, env in ((path, "off", {"FASTPY_MODE": "off"}), (path, "native", {"PYTHONMALLOC": "debug"}), (exactly, "native", {"PYTHONMALLOC": "debug"}),
                                    (path, "native", {"PYTHONMALLOC": "debug", "FASTPY_SOLO": "always"})):
                p = subprocess.run([sys.executable, "-W", "ignore", os.path.abspath(__file__), "child", file, mode], capture_output=True, text=True, timeout=300,
                                   env={**os.environ, "PYTHONPATH": os.pathsep.join((top, os.environ.get("PYTHONPATH", ""))), "FASTPY_STRICT": "1", "FASTPY_CACHE": os.path.join(cache, env.get("FASTPY_SOLO", "")), **env})
                lines = p.stdout.splitlines()
                if mode == "native" and lines and lines[-1].startswith("MADE"):
                    _, a, b = lines.pop().split()
                    handed, twins = handed + int(a), twins + int(b)
                got.append(lines if p.returncode == 0 else [f"ended with {p.returncode}: {p.stderr[-700:]}"])
            for g in got[1:]:
                if g != got[0]:
                    wrong += 1
                    a, b = next(((x, y) for x, y in zip(got[0], g) if x != y), (len(got[0]), g[len(got[0]):] or len(g)))
                    print(f"seed {seed}: Python {a}\n   here {b}")
    print(f"fuzz_hand: {many} programs, {handed} references handed on, {twins} loops with a twin, {wrong} wrong")
    return wrong > 0 or handed < many


if __name__ == "__main__":
    if sys.argv[1:2] == ["child"]:
        sys.exit(child(*sys.argv[2:4]))
    sys.exit(main(*(int(x) for x in (sys.argv[1:] + ["0", "20"][len(sys.argv) - 1:]))))
