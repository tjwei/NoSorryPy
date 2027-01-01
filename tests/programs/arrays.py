__fastpy_exact__ = True
from fastpy import native
from array import array
import sys
@native
class M:
    d: array['d']
    w: int
    o: array['i'] | None
    def __init__(self, w: int, h: int) -> None:
        self.d = array('d', [0]) * (w * h); self.w = w; self.o = None
    def at(self, x: int, y: int) -> float: return self.d[y * self.w + x]
    def put(self, x: int, y: int, v: float) -> None: self.d[y * self.w + x] = v
    def opt(self, k: int) -> int:
        if self.o is None: self.o = array('i', range(5))
        self.o[k] = k * 2
        return self.o[k] + self.o[-1]
@native
def mul(a: list[array['d']], b: list[array['d']], n: int) -> list[array['d']]:
    c = [array('d', [0]) * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            s = 0.0
            for k in range(n): s += a[i][k] * b[k][j]
            c[i][j] = s
    return c
@native
def dot(a: array['d'], b: array['d']) -> float:
    s = 0.0
    for i in range(len(a)): s += a[i] * b[i]
    return s
@native
def total(a: array['i'], log: list[object]) -> int:
    t = 1
    for x in a:
        log.append(x); t *= x
    return t
@native
def store(a: array['b'], k: int, v: int, log: list[object]) -> array['b']:
    log.append("in")
    a[k] = v
    a[-1] += v
    log.append("out")
    return a
@native
def big(a: array['Q'], k: int) -> object: return a[k]
@native
def bigs(a: array['Q'], k: int, v: int) -> object:
    a[k] = v
    return a[k] - 1
@native
def flo(a: array['f'], v: float) -> float:
    a[0] = v
    a[1] = 3
    return a[0]
@native
def cut(a: array['d'], n: int) -> tuple[array['d'], array['d'], int]:
    b = a[:n]
    c = b + a[n:]
    c[:] = c[::-1]
    b *= 2
    b.append(4.5)
    c.extend([1.0, 2.0])
    b[1:2] = array('d', [9, 8, 7])
    return b, c, len(b) + len(c)
@native
def grow(n: int) -> list[float]:
    a = array('d')
    for i in range(n): a.append(i / 3)
    x = a.pop()
    return [v * 2 for v in a if v > 0.5] + [x, sum(a), max(a)]
@native
def shrink(a: array['i']) -> int:
    s = 0
    for i in range(len(a)):
        s += a[i]
        if i == 2: a.pop()
    return s
@native
def truth(a: array['i']) -> int: return 1 if a else 0
@native
def gen(n: int) -> array['q']: return array('q', (i * i for i in range(n)))
def show(f, *a):
    try: r = f(*a)
    except Exception as e: r = type(e).__name__, str(e)
    print(f.__name__, repr(r), a)
D = lambda *a: array('d', a)
m = M(3, 4); m.put(1, 2, 5); print(m.at(1, 2), m.d); show(m.at, 5, 9); show(m.put, 7, 7, 1.0)
for k in (0, 4, 5, 2**31, 2**70): show(m.opt, k)
show(mul, [D(1, 2), D(3, 4)], [D(5, 6), D(7, 8)], 2); show(mul, [D(1, 2), D(3)], [D(5, 6), D(7, 8)], 2)
show(dot, D(1, 2, 3), D(4, 5, 6)); show(dot, D(1, 2, 3), D(4, 5)); show(dot, [1.5], [2.5]); show(dot, array('i', [1]), D(2))
show(total, array('i', [1, 2, 3]), []); show(total, array('i', [2**31 - 1] * 4), []); show(total, array('i'), [])
for k, v in ((0, 5), (0, 127), (1, 128), (1, -129), (9, 1), (-3, 2), (0, 2**70), (0, 100)): show(store, array('b', [1, 2, 3]), k, v, [])
show(big, array('Q', [1, 2**63, 2**64 - 1]), 0); show(big, array('Q', [1, 2**63, 2**64 - 1]), 1); show(big, array('Q', [1, 2**63, 2**64 - 1]), -1)
for v in (5, -5, 2**63, 2**64 - 1, 2**64): show(bigs, array('Q', [0]), 0, v)
show(flo, array('f', [0, 0]), 0.1); show(flo, array('f', [0, 0]), 1e300); show(flo, array('f'), 1.0)
show(cut, D(1, 2, 3, 4), 2); show(cut, D(), 2); show(grow, 5); show(grow, 0)
show(shrink, array('i', [1, 2, 3, 4, 5])); show(truth, array('i')); show(truth, array('i', [0])); show(gen, 5); show(gen, 0)
