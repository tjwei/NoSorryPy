"""Something that running compiled code uses is replaced: from then on the new one counts, as in Python (core/stale.py).
python tests/test_stale.py"""
import importlib.util
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HEAD = {"python": "def native(f): return f\n", "default": "from fastpy import native\n", "exact": "from fastpy import native\n__fastpy_exact__ = True\n"}
SRC = """
from collections.abc import Iterator
K = 7
O = int('9')
class Eq:
    def __init__(self, cb): self.cb = cb
    def __eq__(self, o): self.cb(); return True
    def __str__(self): self.cb(); return "x"
    def __del__(self): self.cb()
@native
class A:
    v: int
    N = 3
    def __init__(self, v: int): self.v = v
    def h(self, x: int) -> int: return self.v + x
@native
def g(x: int) -> int:
    return x + 1
@native
def mid(cb: object, i: int) -> int:
    if i == 2:
        cb()
    return g(i)
@native
def gen(cb: object, n: int) -> Iterator[int]:
    for i in range(n):
        yield g(i)
        if i == 2:
            cb()
@native
def f(cb: object, n: int) -> int:
    a = A(3)
    xs = [1, 2]
    s = 0
"""
LOOP = "    for i in range(n):\n        s = s * 3 + %s\n        if i == 2:\n            cb()\n"
BODIES = {
    "function": LOOP % "g(i)", "method": LOOP % "a.h(i)", "variable": LOOP % "K", "class constant": LOOP % "a.N + A.N", "builtin": LOOP % "len(xs)",
    "callee": "    for i in range(n):\n        s = s * 3 + mid(cb, i) + g(i)\n", "generator": "    for x in gen(cb, n):\n        s = s * 3 + x + g(x)\n",
    "==": "    e = Eq(cb)\n    for i in range(n):\n        s = s * 3 + g(i)\n        if i == 2 and e == 5:\n            s += K\n",
    "__del__": "    e = [Eq(cb)]\n    for i in range(n):\n        s = s * 3 + g(i)\n        if i == 2:\n            e.pop()\n", "str": "    e = Eq(cb)\n    s = len(str(e)) + g(1)\n",
    "looked up before": "    s = g(mid(cb, 2)) + g(1)\n", "looked up before, in a comprehension": "    s = sum([g(mid(cb, i)) + g(i) for i in range(n)])\n", "keyword": "    s = g(x=mid(cb, 2)) + g(x=1)\n",
    "one statement": "    s = (0 if cb() else 1) + g(1) + K + a.h(2) + a.N\n", "objects": "    s = sum([i + O if i != 2 or cb() else 0 for i in range(n)])\n", "comprehension": "    s = sum([g(i) + K + a.h(i) + a.N if i != 2 or cb() else 0 for i in range(n)])\n",
    "generator expression": "    s = sum(g(i) + K if i != 2 or cb() else 0 for i in range(n))\n", "dict": "    d = {i: g(i) if i != 2 or cb() else 0 for i in range(n)}\n    s = sum(d.values())\n",
    "any": "    s = 1 if any(g(i) > 90 or i == 2 and cb() == 1 for i in range(n)) else 5\n", "try": "    try:\n        cb()\n        s = g(1)\n    finally:\n        s += K\n",
    "return": "    if cb() is None:\n        return g(K)\n", "f-string": "    t = f'{cb()} {g(1)} {K} {a.h(2)}'\n    s = len(t)\n", "while": "    while g(s) < 60:\n        s += 1\n        if s == 5:\n            cb()\n",
}


def replace(m, big):
    m.g = (lambda x: 2**70) if big else (lambda x: x + 100)
    m.K, m.A.N, m.len = 50, 33, lambda x: 77
    m.O = 1000
    m.A.h = lambda self, x: x - 100


def main():
    bad = taken = 0
    from fastpy import engine
    from fastpy.core import resume
    old = resume.Resume.start

    def counted(self, *a):
        nonlocal taken
        taken += 1
        return old(self, *a)
    resume.Resume.start = counted
    with tempfile.TemporaryDirectory() as d:
        for k, (what, body) in enumerate(BODIES.items()):
            for big in (False, True) if what in ("function", "callee", "return") else (False,):         # the new function gives numbers that do not fit
                got = {}
                for mode, head in HEAD.items():
                    if big and mode == "default":
                        continue
                    name = f"stale_{k}_{big}_{mode}"
                    path = os.path.join(d, name + ".py")
                    with open(path, "w") as out:
                        out.write(head + SRC + body + "    return s\n")
                    spec = importlib.util.spec_from_file_location(name, path)
                    m = sys.modules[name] = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(m)
                    try:
                        got[mode] = m.f(lambda: replace(m, big), 6)
                    except Exception as e:
                        got[mode] = repr(e)
                if len(set(map(repr, got.values()))) != 1:
                    bad += 1
                    print(what, big, got)
    # another module that changes is of no concern; and what is compiled again is used
    assert taken > 20, taken
    assert engine.Unit.units
    print("test_stale:", "all passed" if not bad else f"{bad} wrong")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
