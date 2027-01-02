"""Operators whose method returns NotImplemented, after it has done something: with and without fastpy, in both modes."""
import os
import subprocess
import sys
import tempfile

PROGRAM = '''
from __future__ import annotations
import operator
from fastpy import native
__fastpy_exact__ = EXACT
log = []
@native
class V:
    x: int
    def __init__(self, x: int): self.x = x
    def __eq__(self, o: object) -> bool:
        log.append("eq")
        if not isinstance(o, V): return NotImplemented
        return self.x == o.x
    def __hash__(self) -> int: return self.x
    def __lt__(self, o: V) -> bool:
        log.append("lt")
        if o.x < 0: return NotImplemented
        return self.x < o.x
    def __gt__(self, o: V) -> bool:
        log.append("gt")
        if self.x == -1: return NotImplemented
        return self.x > o.x
    def __add__(self, o: V) -> V:
        log.append("add")
        if o.x < 0: return NotImplemented
        return V(self.x + o.x)
    def __radd__(self, o: V) -> V:
        log.append("radd")
        return V(1000 + self.x)
    def __sub__(self, o: V) -> V:
        if o.x < 0: return NotImplemented
        return V(self.x - o.x)
    def __isub__(self, o: V) -> V:
        log.append("isub")
        if o.x < 5: return NotImplemented
        self.x -= o.x
        return self
    def __mul__(self, o: V) -> V:
        try:
            if o.x < 0: return V(7)
        finally:
            log.append("mul")
        return V(self.x * o.x)
@native
class W(V):
    def __eq__(self, o: object) -> bool:
        log.append("W")
        return super().__eq__(o)
    def __hash__(self) -> int: return self.x
class X(V): pass                         # not known when V is compiled
class N(V):
    def __ne__(self, o): log.append("N"); return True
    def __radd__(self, o): log.append("N+"); return V(5)
class Y:
    x = -5
    def __radd__(self, o): return V(77)
    def __eq__(self, o): log.append("Y"); return True
@native
class U:                                 # without __radd__
    x: int
    def __init__(self, x: int): self.x = x
    def __add__(self, o: U) -> U:
        log.append("U+")
        return U(self.x + o.x)
@native
def add_u(a: U, b: U) -> int: return (a + b).x
@native
def eq(a: V, b: V) -> bool: return a == b
@native
def ne(a: V, b: V) -> bool: return a != b
@native
def lt(a: V, b: V) -> bool: return a < b
@native
def lt_all(a: V, b: V) -> int:
    n = 0
    for i in range(3):
        if a < b and V(i) < b: n += 1
    return n
@native
def add(a: V, b: V) -> int: return (a + b).x
@native
def sub(a: V, b: V) -> int: return (a - b).x
@native
def isub(a: V, b: V) -> int:
    c = V(a.x)
    c -= b
    return c.x
@native
def caught(a: V, b: V) -> str:
    try:
        return "yes" if a < b else "no"
    except TypeError as e:
        return "caught " + str(e)
@native
def mul(a: V, b: V) -> int: return (a * b).x
@native
def has(xs: list[V], b: V) -> bool: return b in xs
values = [V(1), V(2), V(-1), V(-2), V(6), W(1), W(-1), X(1), X(-1), N(1)]
def show(f, *a):
    log.clear()
    try: r = f(*a)
    except Exception as e: r = type(e).__name__, str(e)
    print(f.__name__, r.x if isinstance(r, V) else r, log)
def late():                              # one that comes when everything is compiled
    class L(V):
        def __lt__(self, o): log.append("L"); return True
        def __gt__(self, o): log.append("L>"); return True
        def __radd__(self, o): log.append("L+"); return V(9)
        def __ne__(self, o): log.append("L!="); return True
    values.append(L(1))
    del values[1:3]
us = [U(1), U(2)]
def plain():
    class E(V): pass                     # it has nothing of its own, but is asked first
    values.append(E(2))
def back():
    class B(U):
        def __radd__(self, o): log.append("B+"); return U(50)
    us.append(B(3))
for k in range(7):
    if k % 2 == 0 and k: (plain, back, late)[k // 2 - 1]()
    for a in us:
        for b in us: show(add_u, a, b)
    for a in values:
        for b in values:
            for f in eq, ne, lt, lt_all, add, sub, isub, caught, mul: show(f, a, b)
            show(has, values[:3], b)
        for b in values + [3, None, Y()]:
            show(operator.eq, a, b); show(operator.ne, a, b)
            if b is not None and b != 3: show(operator.add, a, b); show(operator.lt, a, b) if not isinstance(b, Y) else None
    show(V.__eq__, V(1), 2); show(V.__lt__, V(1), V(-1)); show(V.__add__, V(1), V(-1)); show(W.__eq__, W(1), 2)
'''


def main():
    alone = PROGRAM[:PROGRAM.index("@native\nclass W")] + PROGRAM[PROGRAM.index("@native\nclass U"):].replace("W(1), W(-1), X(1), X(-1), N(1)", "").replace(", Y()", "").replace("if not isinstance(b, Y) else None", "").replace("; show(W.__eq__, W(1), 2)", "")
    for exact, known in (False, True), (True, True), (False, False), (True, False), (False, None), (True, None):           # known: is there a class below that is compiled too?  None: no class below, until one comes late
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.py")
            open(p, "w").write((alone if known is None else PROGRAM if known else PROGRAM.replace("@native\nclass W(V)", "class W(V)")).replace("EXACT", str(exact)) + "from fastpy.core import units\nimport sys\nprint({k: v for k, v in units.why.items()}, file=sys.stderr)\n")
            a, b = (subprocess.run([sys.executable, p], capture_output=True, text=True, env={**os.environ, "FASTPY_MODE": m, "FASTPY_NOTES": "off"}) for m in ("off", "native"))
            assert not a.returncode and len(a.stdout) > 10000, a.stderr
            for x, y in zip(a.stdout.splitlines(), b.stdout.splitlines()):
                assert x == y, f"exact {exact}, {known}\n  python {x}\n  fastpy {y}"
            assert a.stdout == b.stdout, b.stderr
            assert b.stderr.strip().splitlines()[-1] == "{}", b.stderr
    print("test_not_implemented: ok")


if __name__ == "__main__":
    main()
