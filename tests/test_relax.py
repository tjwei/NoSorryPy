"""An int where a float is annotated: exact mode gives Python's answer, and with __fastpy_relax__ = ("int_as_float",) it may become a float.
python tests/test_relax.py"""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fastpy  # noqa: E402

CASES = '''
from fastpy import native
@native
def param(x: float): return x
@native
def item(t: tuple[int, float]): return t[1]
@native
def ret(n: int) -> float: return 0
@native
def ret2(n: int) -> float: return n
@native
def local(n: int):
    x: float = 1
    return x
@native
def branch(n: int):
    x = 0.5
    if n: x = 1
    return x
@native
def lst(n: int):
    xs: list[float] = [1, 2.5]
    xs.append(n); return xs
@native
def dflt(x: float = 0): return x
@native
def inner(n: int): return param(n)
@native
def opt(n: int):
    x: float | None = None
    if n: x = n
    return x
@native
def cond(n: int): return 1 if n else 0.5
@native
def mx(n: int): return max(n, 0.5)
@native
class O:
    v: float
    def __init__(self, v: float): self.v = v
@native
def fld(n: int): return O(n).v * 1.0
@native
def dct(n: int):
    d: dict[str, float] = {}
    d['a'] = n
    return d
'''
CALLS = [("param", 2), ("param", 2.5), ("param", True), ("item", (1, 2)), ("item", (1, 2.5)), ("ret", 1), ("ret2", 1), ("local", 1), ("branch", 0), ("branch", 1), ("lst", 3), ("dflt",),
         ("inner", 2), ("opt", 0), ("opt", 2), ("cond", 0), ("cond", 1), ("mx", 0), ("mx", 2), ("fld", 2), ("dct", 2)]


def results(head, native):
    n = f"relax_{len(head)}_{native}"
    m = sys.modules[n] = types.ModuleType(n)
    g = m.__dict__
    path = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"fastpy_relax_{os.getpid()}_{len(head)}_{native}.py")
    with open(path, "w") as f:
        f.write(head + (CASES if native else CASES.replace("from fastpy import native", "native = lambda f: f")))
    try:
        exec(compile(open(path).read(), path, "exec"), g)
        return [repr(g[n](*a)) for n, *a in CALLS], g
    finally:
        os.remove(path)


python, _ = results("", False)
exact, g = results("__fastpy_exact__ = True\n", True)
relaxed, _ = results('__fastpy_exact__ = True\n__fastpy_relax__ = ("int_as_float",)\n', True)
bad = [(c, p, e) for c, p, e in zip(CALLS, python, exact) if p != e]
for c, p, e in bad:
    print("FAILED", c, "Python:", p, "exact:", e)
other = [c for c, p, r in zip(CALLS, python, relaxed) if p != r and eval(p) != eval(r)]
assert not other, other
changed = sum(p != r for p, r in zip(python, relaxed))
assert changed >= 5, "nothing was relaxed: is it compiled at all?"
try:
    results('__fastpy_exact__ = True\n__fastpy_relax__ = ("int_as_flaot",)\n', True)
    bad.append("a wrong name")
except ValueError:
    pass
print(f"test_relax: {len(CALLS) - len(bad)} of {len(CALLS)} checks ok, {changed} differ when relaxed")
sys.exit(bool(bad))
