"""Variables with which nobody can tell 1 from 1.0 (fastpy/core/blind.py): they give what Python gives, and Python does not have to take over.
python tests/test_blind.py"""
import os
import subprocess
import sys
import tempfile

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = '''
from fastpy import native
__fastpy_exact__ = True
@native
class V:
    x: float
    def __init__(self, x: float = 0): self.x = x
    def scale(self, k: float): return V(k * self.x)
    def add(self, k: float):
        k += self.x
        return k
@native
def tot(xs: list[float]) -> float:
    t: float = 0
    for x in xs: t += x
    return t
@native
def tot2(xs: list[float], n: int):
    t: float = 0
    for x in xs:
        if x > n: break
        t += x
    if t: n += 1
    y = t * 2
    return t, y, [t], n
@native
def best(xs: list[float]):
    b: float = -1
    for x in xs:
        if x > b: b = x
    return b
@native
def sq(k: float) -> float: return k * k
@native
def use(v: V, n: int): return v.scale(n).x, v.scale(-1).x, v.add(3), v.add(True), sq(3), V(n).x * 1.5, V().x * 1.5
@native
def ping(k: float, n: int): return pong(k, n - 1) if n else 1.5 * k
@native
def pong(k: float, n: int): return ping(k, n - 1) if n else k
@native
def rec(n: int): return ping(3, n)
@native
def chg(a: list[int], xs: list[float]):
    t: float = 0
    a[0] += 1
    for x in xs: t -= x
    a.append(5)
    print("t", t)
    return t
@native
def resets(xs: list[float]):
    t: float = 7
    for x in xs:
        t += x
        if t > 9: t = 0
    return t
def go(f, *a):
    try: return f(*a)
    except Exception as e: return type(e).__name__, str(e)
class W(V):
    def scale(self, k): return repr(k)
for xs in [], [1.5], [1.5, 2.5, 8.0, -0.0], [-0.0]:
    for f in tot, best, resets: print(f.__name__, go(f, xs), end=" ")
    for n in 0, 2: print(go(tot2, xs, n), end=" ")
    a = [1]; print(go(chg, a, xs), a)
for n in 2, 2**53 + 1, 2**62 + 1, -5, 2**70: print(go(use, V(1.5), n), go(sq, 2), go(tot, [1, 2]), go(rec, n if n < 10 and n > 0 else 3))
@native
def via(v: V, n: int): return v.scale(n)
for _ in range(3): print(go(via, V(2.0), 3).x, go(via, W(2.0), 3))
V.scale = lambda self, k: repr(k)
print(go(via, V(2.0), 3))
_sq = sq
def sq(k): return repr(k)
print(go(use, V(1.5), 2))
'''
SMALL = '''
from fastpy import native
@native
class V:
    x: float
    def __init__(self, x: float = 0): self.x = x
    def scale(self, k: float) -> V: return V(k * self.x)
@native
def tot(xs: list[float]) -> float:
    t: float = 0
    for x in xs: t += x
    return t
@native
def sq(k: float) -> float: return k * k
@native
def give(k: float) -> float: return k
@native
def on(k: float) -> float: return give(k) * 2.0
@native
def half(k: float, v: V) -> float: return v.scale(k).x + k * 0.5
'''

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "blind_program.py")
        with open(p, "w") as f:
            f.write(SOURCE)
        out = []
        for mode in "off", "native":
            r = subprocess.run([sys.executable, "-W", "ignore", p], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": top, "FASTPY_MODE": mode, "FASTPY_CACHE": d})
            out.append((r.stdout + r.stderr).splitlines())
        bad = [(a, b) for a, b in zip(*out) if a != b]
        for a, b in bad:
            print("FAILED", b, "instead of", a)
        assert len(out[0]) == len(out[1]) > 15, out[1][-5:]
        sys.path.insert(0, top)
        import ast
        from fastpy.core import driver
        m = driver.build(ast.parse(SMALL), "small.py", exact=True)[2]
        assert m.blind == {("V.__init__", "x"), ("V.scale", "k"), ("half", "k")}, m.blind
        assert m.half == {("tot", "t")}, m.half
    print(f"test_blind: {len(out[0]) - len(bad)} of {len(out[0])} lines ok")
    sys.exit(bool(bad))
