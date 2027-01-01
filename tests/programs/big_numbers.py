__fastpy_exact__ = True
import random
from fastpy import native

@native
def f(a: object, b: object, c: object, d: object) -> tuple[object, object, object, object, object]:
    x, y = b, c
    p = a * b + c * d
    q = a * 3 - c
    r = a + c * 5
    s = (q * x - y * 2) // (r * 3 + 1)
    return p, q, r, s, a * b + d

class V:                                             # tells in which order the operators run
    def __init__(self, n): self.n = n
    def __repr__(self): return self.n
    def __mul__(self, o): print(self.n, "*", o); return V(f"({self}*{o})")
    def __add__(self, o): print(self.n, "+", o); return V(f"({self}+{o})")
    def __sub__(self, o): print(self.n, "-", o); return V(f"({self}-{o})")
    def __floordiv__(self, o): return V(f"({self}/{o})")

R = random.Random(4)
big = lambda: R.choice((-1, 1)) * R.getrandbits(R.choice((3, 40, 300, 3000))) + R.choice((0, 1))
for a in [*([big() for _ in range(4)] for _ in range(500)), (2.5, 3, 1e3, 7), (True, 5, 2**90, 1.0), ("ab", 3, "cd", 2), [V(x) for x in "abcd"]]:
    try:
        print(f(*a))
    except (ZeroDivisionError, TypeError) as e:
        print(type(e).__name__, e)
