"""What a part of a program has made for itself goes back at once (fastpy/core/region.py, theorems/library/region.lean): where that is found, where it must not be, and that
functions use it without other threads, too."""
import contextlib
import io
import os
import subprocess
import sys

HEAD = '''from __future__ import annotations
from fastpy import native
@native
class N:
    v: int
    a: "N | None"
    b: "N | None"
@native
class Loud:
    n: "N"
    def __del__(self) -> None:
        print("gone", self.n.v)
@native
def order(n: int) -> int:
    for i in range(n):
        g = Loud(N(i, None, None))
        print("made", g.n.v)
        for j in range(2):
            print("not used any more", i, j)
    return n
@native
def tree(d: int) -> N:
    if d <= 0:
        return N(1, None, None)
    return N(d, tree(d - 1), tree(d - 1))
@native
def look(n: N | None) -> int:
    return 0 if n is None else n.v + look(n.a) + look(n.b)
@native
def same(n: N) -> N:
    return n
'''
# name -> (how many parts go back at once, the body of f(n: int) -> int).  in_old, holds_old, appended: not the objects of one round, but all that the function makes, when it is done
CASES = {
    "at_once": (1, "    for i in range(n):\n        t += look(tree(i % 5))\n"),
    "named": (1, "    for i in range(n):\n        g = tree(i % 5)\n        t += look(g)\n"),
    "loop": (1, "    for i in range(n):\n        g = tree(i % 5)\n        for j in range(3):\n            t += look(g) * j\n"),
    "ways": (2, "    for i in range(n):\n        g = tree(i % 5)\n        if i % 2:\n            t += look(g)\n        else:\n            t -= look(g.a)\n"),
    "listed": (1, "    for i in range(n):\n        xs = [tree(k) for k in range(4)]\n        for x in xs:\n            t += look(x)\n"),
    "through": (1, "    for i in range(n):\n        g = same(tree(i % 5))\n        t += look(g)\n"),
    "kept": (0, "    old = tree(1)\n    for i in range(n):\n        g = tree(i % 5)\n        t += look(old)\n        old = g\n"),
    "part_kept": (0, "    old: N | None = None\n    for i in range(n):\n        g = tree(i % 5)\n        t += look(old) + g.v\n        old = g.a\n"),
    "in_old": (1, "    old = tree(1)\n    for i in range(n):\n        g = tree(i % 5)\n        old.a = g\n        t += look(g) + look(old)\n"),
    "holds_old": (1, "    old = tree(1)\n    for i in range(n):\n        g = tree(i % 5)\n        g.a = old\n        t += look(g) + look(old)\n    t += look(old)\n"),
    "appended": (1, "    xs = [tree(1)]\n    for i in range(n):\n        g = tree(i % 5)\n        xs.append(g)\n        t += look(g)\n    for x in xs:\n        t += look(x)\n"),
    "sometimes": (0, "    old = tree(1)\n    for i in range(n):\n        g = tree(i % 5)\n        t += look(g) + look(old)\n        if i % 7 == 3:\n            old = g\n"),
}
BODY = HEAD + "".join(f"@native\ndef {n}(n: int) -> int:\n    t = 0\n{b}    return t\n" for n, (_, b) in CASES.items())


def shapes():
    """Ways through a function that the compiler seldom makes, put together by hand -> {name: how many parts go back at once}"""
    from fastpy.core import region
    from fastpy.core.ir import BOOL, INT, Block, Const, Func, Instr
    T = ("list", ("list", INT))
    out = {}

    def build(name, blocks):
        """blocks: {name: ([what], where to)}; what: "x=" makes an object for x, "-x" gives it up, "?x" reads it"""
        f = Func(name, [("c", BOOL)], INT)
        f.locals.update(x=T, y=T)
        bs = {b: Block(b) for b in blocks}
        for b, (what, to) in blocks.items():
            put = lambda op, args, t=None, mode=None: bs[b].ins.append(Instr(op, args, f.temp(t) if t else None, mode)) or bs[b].ins[-1].dst
            for w in what:
                if w[-1] == "=":
                    put("store", [put("call", [], T, "make$o")], mode=w[0])
                elif w[0] == "0":
                    put("store", [Const(None, T)], mode=w[1])
                elif w[0] == "-":
                    t = put("load", [], T, w[1])
                    put("store", [Const(None, T)], mode=w[1])
                    put("rt", [t], mode="o_drop")
                elif w[0] == "<":                    # remembers the address in x, ">" uses it
                    held = put("load", [], T, w[1])
                elif w[0] == ">":
                    put("llen", [held], INT)
                elif w[0] == "!":                    # something that reaches beyond the function
                    put(w[1:], [])
                elif w[0] == "?":
                    put("llen", [put("load", [], T, w[1])], INT)
            bs[b].term = Instr("ret", [Const(0, INT)]) if not to else Instr("br", [bs[to[0]]]) if len(to) == 1 else Instr("cbr", [put("load", [], BOOL, "c"), *(bs[t] for t in to)])
        f.blocks = [*bs.values(), fail := Block("fail", cold=True)]
        fail.term = Instr("reterr", [])
        out[name] = region.give_back(f, {}, {"make$o"})
    start = ["0x", "0y"]
    build("plain", {"a": (start, ["b"]), "b": (["x=", "?x", "-x"], ["b", "e"]), "e": ([], [])})
    build("two ends", {"a": (start, ["b"]), "b": (["x="], ["l", "r"]), "l": (["?x", "-x"], ["e"]), "r": (["-x"], ["e"]), "e": ([], ["b", "z"]), "z": ([], [])})
    build("back to its beginning", {"a": (start, ["b"]), "b": (["x="], ["b", "e"]), "e": (["?x", "-x"], [])})
    build("out without the end", {"a": (start, ["b"]), "b": (["x="], ["e", "z"]), "e": (["?x", "-x"], ["z"]), "z": ([], [])})
    build("out at once", {"a": (start, ["b"]), "b": (["x="], ["e", "z"]), "e": (["?x", "-x"], []), "z": ([], [])})
    build("address used later", {"a": (start, ["b"]), "b": (["x=", "<x", "-x", ">"], [])})
    build("address from before", {"a": ([*start, "y="], ["b"]), "b": (["<y", "x=", ">", "-x", "?y"], [])})
    build("reaches out", {"a": (start, ["b"]), "b": (["x=", "!fresh", "-x"], [])})
    build("in from elsewhere", {"a": (start, ["b", "e"]), "b": (["x="], ["e"]), "e": (["-x"], [])})
    build("set in one branch", {"a": ([*start, "y="], ["b"]), "b": (["x="], ["l", "r"]), "l": (["y="], ["e"]), "r": ([], ["e"]), "e": (["?y", "0y", "-x"], [])})
    build("set in both", {"a": (start, ["b"]), "b": (["x="], ["l", "r"]), "l": (["y="], ["e"]), "r": (["y="], ["e"]), "e": (["?y", "0y", "-x"], [])})
    build("read later", {"a": (start, ["b"]), "b": (["x=", "y=", "-x"], ["e"]), "e": (["?y"], [])})
    return out


SHAPES = {"plain": 1, "two ends": 1, "back to its beginning": 0, "out without the end": 0, "out at once": 0, "address used later": 0, "address from before": 0, "reaches out": 0, "in from elsewhere": 0, "set in one branch": 0, "set in both": 1, "read later": 0}


def child():
    import time
    from fastpy.core.runtime import runtime
    ns = {"__name__": "plain"}
    plain = BODY.replace("from fastpy import native", "def native(c):\n    if isinstance(c, type):\n        names = list(c.__annotations__)\n        def __init__(self, *a):\n            for n, x in zip(names, a): setattr(self, n, x)\n        c.__init__ = __init__\n    return c")
    exec(plain, ns)
    import region_cases as m
    bad = 0
    for n in CASES:
        for k in (0, 1, 2, 7, 40):
            want = ns[n](k)
            for _ in range(4):
                if (got := getattr(m, n)(k)) != want:
                    bad += 1
                    print(f"FAILED: {n}({k}) gives {got} instead of {want}")
    if os.environ.get("FASTPY_SOLO") == "always":    # as it really runs: with the places where Python can take over
        for n, (want, _) in CASES.items():
            c = runtime().back_count()
            getattr(m, n)(30)
            c = runtime().back_count() - c
            want = 0 if not want or os.environ.get("FASTPY_REGION") == "off" else 1 if n in ("in_old", "holds_old", "appended") else 30
            if c != want:
                bad += 1
                print(f"FAILED: {n}: memory went back {c} times at once instead of {want}")
    said = []
    for f in (ns["order"], m.order):                 # when an object with a __del__ goes, everybody can see
        with contextlib.redirect_stdout(io.StringIO()) as out:
            f(4)
        said.append(out.getvalue())
    if said[0] != said[1]:
        bad += 1
        print("FAILED: objects with a __del__ go at another time:", said)
    for _ in range(300):                             # long enough to be measured: the faster way is taken from then on
        m.at_once(3000)
    used = runtime().solo_count()
    print("solo", used, "back", runtime().back_count(), "left", runtime().own_count())
    return bad


def main():
    from fastpy.core import driver, ir, region
    early, run = {}, region.Early.run

    def note(self):
        early[self.f.name] = self.names
        return run(self)
    region.Early.run = note
    f, diags, m = driver.build(BODY, "region_cases")
    region.Early.run = run
    bad = 0
    if "g" not in early["named"] or "order" in early:
        bad += 1
        print("FAILED: which objects may go before Python would let them go:", early)
    for n, (want, _) in CASES.items():
        got = sum(i.op == "rt" and i.mode == "o_back" for b in f[n + "$o"].blocks for i in b.ins)
        if got != want:
            bad += 1
            print(f"FAILED: {n}: {got} parts go back at once instead of {want}")
    for n, got in shapes().items():
        if got != SHAPES[n]:
            bad += 1
            print(f"FAILED: {n}: {got} parts go back at once instead of {SHAPES[n]}")
    loud = HEAD + "@native\ndef f(n: int) -> int:\n    t = 0\n    for i in range(n):\n        g = Loud(tree(2))\n        t += look(g.n)\n    return t\n"
    g, _, m = driver.build(loud, "loud")
    if "f" in m.free:
        bad += 1
        print("FAILED: a class with a __del__ is put in memory of the call")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "region_cases.py"), "w") as out:
            out.write(BODY)
        for env, solo, back in (({"FASTPY_SOLO": "always"}, True, True), ({}, True, True), ({"FASTPY_SOLO": "off"}, False, False), ({"FASTPY_SOLO": "always", "FASTPY_REGION": "off"}, True, False)):
            here = os.path.dirname(os.path.abspath(__file__))
            p = subprocess.run([sys.executable, __file__, "child"], capture_output=True, text=True,
                               env={**os.environ, "FASTPY_FREE": "", "FASTPY_CHECK_REGION": "1", **env, "PYTHONPATH": os.pathsep.join((d, here, os.path.dirname(here), os.environ.get("PYTHONPATH", "")))})
            x = p.stdout.split()
            said = dict(zip(x[-6::2], map(int, x[-5::2]))) if p.returncode == 0 and len(x) >= 6 else {}
            if p.returncode or said.get("left") or (said.get("solo", 0) > 0) != solo or (said.get("back", 0) > 0) != back:
                bad += 1
                print(f"FAILED: with {env}: {p.returncode} {p.stdout[-600:]} {p.stderr[-600:]}")
    print("test_region:", "failed" if bad else f"{len(CASES) + len(SHAPES)} shapes ok")
    return bad > 0


if __name__ == "__main__":
    sys.exit(child() if sys.argv[1:] == ["child"] else main())
