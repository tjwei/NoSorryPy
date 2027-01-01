__fastpy_exact__ = True
from fastpy import native
@native
def total(xs: list[float], log: list[object]) -> list[object]:
    log.append("in")
    a = sum(xs)
    log.append(a)
    return [a, sum(x * 2 for x in xs if x > 1), sum(xs, 5), sum(xs, 0.5)]
@native
def power(x: float, y: float, log: list[object]) -> object:
    log.append("in")
    a = x ** y
    log.append(a)
    return [a, x ** 0.5, x ** 3, 2.0 ** y]
def show(f, *a):
    log = []
    try: r = f(*a, log)
    except Exception as e: r = type(e).__name__
    print(f.__name__, a, repr(r), log)
for xs in ([], [1.0], [0.1] * 10, [-1.5, 2.5]): show(total, xs)
for x in (2.0, -2.0, 0.0, -0.5):
    for y in (3.0, 0.5, -1.0, 2.5): show(power, x, y)


# LLVM calculates such loops with a division of 128 bits
@native
def closed(b: int, n: int) -> int:
    x = 0
    k = 0
    while x <= n:
        k += 1
        if k > 12:
            break
        x += 144115188075855872
        x += 1
    return x ^ b ^ k


for n in (0, 5, 2**60, 2**62): print(closed(8, n))
