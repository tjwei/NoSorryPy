__fastpy_exact__ = True
from fastpy import native
import sys
@native
class P:
    x: int
    y: float
    def __init__(self, x: int, y: float) -> None:
        self.x = x * 3; self.y = y
    def scale(self, k: int) -> float: return float(self.x * k) + self.y
    def me(self, k: int) -> "P":
        k = k * k
        return self if k > 9 else P(k, 1.0)
@native
class Q:
    ps: list[P]
    n: int
    def __init__(self, n: int, k: int) -> None:
        self.n = 0
        self.ps = [P(i * k, float(i)) for i in range(n)]
        self.n = len(self.ps)
@native
def total(n: int, k: int, log: list[object]) -> tuple[list[int], list[float], float]:
    log.append("start")
    q = Q(n, k)
    log.append(q.n)
    s = [p.scale(k) for p in q.ps]
    log.append(sum(s))
    log.append([p.me(k).x for p in q.ps if p.me(k) is not None])
    return [p.x for p in q.ps], s, max([p.scale(k) for p in q.ps])
@native
class Base:
    a: int
    def __init__(self, a: int) -> None: self.a = a * 7
    def f(self, b: int) -> int: return self.a + b
@native
class Der(Base):
    b: int
    def __init__(self, a: int, b: int, log: list[object]) -> None:
        log.append(a)
        super().__init__(a)
        self.b = b * 5
        log.append(self.b)
    def f(self, b: int) -> int:
        self.b += 1
        return super(Der, self).f(b) * self.b
@native
def ders(a: int, b: int, log: list[object]) -> int:
    d = Der(a, b, log)
    return d.f(a) + d.f(b)
def show(f, *a):
    log = []
    try: r = f(*a, log)
    except Exception as e: r = type(e).__name__, str(e)
    print(f.__name__, a, repr(r), log)
for n in (0, 1, 4):
    for k in (1, 2, 2**31, 2**40, 2**62, 2**70): show(total, n, k)
for a in (1, 2**40, 2**61, 2**63):
    for b in (3, 2**61, 2**70): show(ders, a, b)
