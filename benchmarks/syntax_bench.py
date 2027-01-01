"""Speed of the newly supported syntax. Same file runs on CPython (FASTPY_MODE=off), fastpy and PyPy."""
import sys, time
try: from fastpy import native
except ImportError: native = lambda f: f

@native
def closure_counter(n: int) -> int:
    total: int = 0
    def add(k: int):
        nonlocal total
        total = (total + k * k) & 0xFFFFFF
    for i in range(n): add(i)
    return total

@native
def closure_escapes(n: int) -> int:
    def make(k: int):
        def f(x: int) -> int: return (x * k + 1) & 0xFFFF
        return f
    f = make(3); s: int = 0
    for i in range(n): s = f(s + i)
    return s

@native
def genexp_sum(n: int) -> int:
    return sum((i * i) & 255 for i in range(n) if i % 3)

@native
def genexp_any(n: int) -> int:
    c: int = 0
    for i in range(2, n):
        if all(i % j for j in range(2, 30) if j < i): c += 1
    return c

@native
def sort_key(n: int) -> int:
    xs = [(i * 7919) % 10007 for i in range(n)]
    xs.sort(key=lambda v: (v % 100, v))
    return xs[n // 2]

@native
def match_vm(n: int) -> int:
    a: int = 0; b: int = 1
    for i in range(n):
        match i % 5:
            case 0: a += b
            case 1 | 2: b = (b + i) & 1023
            case 3 if a > 100000: a = a & 255
            case _: a ^= 1
    return a * 10000 + b

@native
def match_tuple(n: int) -> int:
    s: int = 0
    for i in range(n):
        match (i % 3, i & 7):
            case (0, y): s += y
            case (x, 0): s += x
            case (x, y) if x == y: s += 2
            case _: s += 1
    return s

@native
def varargs(n: int) -> int:
    def f(*a): return len(a) + a[0]
    s: int = 0
    for i in range(n): s += f(i, 2, 3)
    return s

@native
def star(a: int, *, b: int = 2, c: int = 3) -> int:
    return a * b + c
@native
def kwonly(n: int) -> int:
    s: int = 0
    for i in range(n): s = (s + star(i, c=s)) & 0xFFFFFF
    return s

@native
def acc(n: int):
    t: int = 0
    while t < n: t += (yield t) or 1
@native
def yield_expr(n: int) -> int:
    g = acc(n); s: int = next(g)
    for v in g: s += v
    return s

for f, n in [(closure_counter, 10**6), (closure_escapes, 10**6), (genexp_sum, 10**6), (genexp_any, 10**5), (sort_key, 10**5), (match_vm, 10**6), (match_tuple, 10**6), (varargs, 10**6), (kwonly, 10**6), (yield_expr, 10**6)]:
    r = f(n); best = 9
    for _ in range(7):
        t = time.perf_counter(); q = f(n); best = min(best, time.perf_counter() - t)
        assert q == r
    print(f.__name__, r, f"{best * 1e3:.3f}")
