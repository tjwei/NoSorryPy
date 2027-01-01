"""Module variables are cached in compiled code: every way of changing one must be seen at once. Also: range aliases, checked fields."""
import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from fastpy import native, engine

X = None
def reset(): global X; X = [0]
reset()

@native
def read(): return X
@native
def write(v): global X; X = v; return X
@native
def loop(n: int, change):
    s = []
    for i in range(n):
        s.append(X)
        change(i)
    return s

def setx(i): global X; X = f"v{i}"
def outcome(f, *a):
    try: return f(*a)
    except Exception as e: return type(e).__name__

g = globals()
assert read() == [0]; setx(1); assert read() == "v1"
g["X"] = 5; assert read() == 5
g.update(X=6); assert read() == 6
sys.modules[__name__].X = 7; assert read() == 7
assert write((1, 2)) == (1, 2) and X == (1, 2) and read() == (1, 2)
del g["X"]; assert outcome(read) == "NameError"; g["X"] = 8; assert read() == 8
assert g.pop("X") == 8 and outcome(read) == "NameError"; X = "a"
assert loop(4, setx) == ["a", "v0", "v1", "v2"]
old = object(); n = sys.getrefcount(old)
for i in range(1000): X = old; read(); X = None; read()
assert sys.getrefcount(old) == n
len = lambda x: 99                                       # a builtin shadowed before the first call of a function that reads it as a value
@native
def shadow(): f = len; return f([1])
assert shadow() == 99; del g["len"]; assert shadow() == 1

@native
def ranges(n: int):
    c = range(n); t = 0
    for i in c: t += i
    for i in reversed(c): t = t * 3 + i & 0xffff
    x: list[int] = list(range(n))[::-1]
    return t, sum(i * i for i in c), len(c), i, [v for v in x]
@native
def rebound(n: int):
    c = range(n)
    n = 2
    return [i for i in c]
for f in (ranges, rebound):
    for n in (1, 5, 9): assert f(n) == f.func(n), (f, n)

@native
class P:
    q: P | None
    v: list[int]
    def __init__(self): self.q = None; self.v = [1]
p = P(); p.q = P(); p.v = p.v
def bad(k, v): setattr(p, k, v)
assert outcome(bad, "q", 3) == "TypeError" and outcome(bad, "v", "s") == "TypeError" and type(p.q) is P
assert not [i.name for i in engine.Unit.of(g).fns.values() if i.bad], [(i.name, i.bad) for i in engine.Unit.of(g).fns.values() if i.bad]
print("globals, ranges, fields: all passed")
