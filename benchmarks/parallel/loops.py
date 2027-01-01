"""Four loops that @native(parallel=True) shares among threads: python benchmarks/parallel/loops.py (FASTPY_THREADS=1 for one thread)"""
import time
from math import sqrt

from fastpy import native


@native(parallel=True)
def matmul(a: list[list[float]], b: list[list[float]], c: list[list[float]], n: int) -> None:
    for i in range(n):
        ai = a[i]
        row = c[i]
        for j in range(n):
            s = 0.0
            for k in range(n):
                s += ai[k] * b[k][j]
            row[j] = s


@native(parallel=True)
def collatz(n: int) -> int:
    total = 0
    for i in range(1, n):
        x = i
        while x != 1:
            x = x // 2 if x % 2 == 0 else 3 * x + 1
            total += 1
    return total


@native(parallel=True)
def mandel(out: list[int], w: int, h: int) -> None:
    for p in range(w * h):
        cr = p % w * 3.0 / w - 2.0
        ci = p // w * 2.0 / h - 1.0
        x = y = 0.0
        k = 0
        while k < 200 and x * x + y * y < 4.0:
            x, y = x * x - y * y + cr, 2.0 * x * y + ci
            k += 1
        out[p] = k


@native(parallel=True)
def forces(x: list[float], y: list[float], fx: list[float], fy: list[float]) -> None:
    n = len(x)
    for i in range(n):
        a = b = 0.0
        for j in range(n):
            dx = x[j] - x[i]
            dy = y[j] - y[i]
            d = dx * dx + dy * dy + 0.01
            d = d * sqrt(d)
            a += dx / d
            b += dy / d
        fx[i] = a
        fy[i] = b


@native
def numbers(n: int, seed: int) -> list[float]:
    out = [0.0] * n
    for i in range(n):
        seed = (seed * 1103515245 + 12345) % 2147483648
        out[i] = seed / 2147483648
    return out


@native
def rows(n: int, seed: int) -> list[list[float]]:
    return [numbers(n, seed + i) for i in range(n)]


@native
def zeros(n: int) -> list[int]:
    return [0] * n


def best(f, *args):
    t = 9e9
    for _ in range(4):
        start = time.perf_counter()
        r = f(*args)
        t = min(t, time.perf_counter() - start)
    return t, r


if __name__ == "__main__":
    n = 500                                          # (the lists are made by native code; ordinary ones would be copied, by one thread)
    A, B, C = rows(n, 1), rows(n, 1000), rows(n, 2000)
    out = zeros(1600 * 1000)
    X, Y, F, G = (numbers(8000, k) for k in range(4))
    print("matmul  %.4f" % best(matmul, A, B, C, n)[0])
    print("collatz %.4f" % best(collatz, 2000000)[0])
    print("mandel  %.4f" % best(mandel, out, 1600, 1000)[0])
    print("forces  %.4f" % best(forces, X, Y, F, G)[0])
