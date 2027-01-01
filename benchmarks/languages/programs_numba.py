"""The programs of benchmarks/b_*.py as one writes them for Numba: NumPy arrays instead of lists and objects.  python programs_numba.py NAME SECONDS"""
import json
import math
import sys
import time

import numpy as np
from numba import njit, typed


@njit
def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)


@njit
def collatz(limit):
    best = arg = 0
    for i in range(1, limit):
        n, c = i, 0
        while n != 1:
            if n % 2 == 0:
                n = n // 2
            else:
                n = 3 * n + 1
            c += 1
        if c > best:
            best, arg = c, i
    return arg


@njit
def solve(full, cols, d1, d2):
    if cols == full:
        return 1
    n = 0
    free = full & ~(cols | d1 | d2)
    while free:
        bit = free & -free
        free = free ^ bit
        n += solve(full, cols | bit, ((d1 | bit) << 1) & full, (d2 | bit) >> 1)
    return n


@njit
def fannkuch(n):
    p, q, s = np.arange(n), np.arange(n), np.arange(n)
    sign, maxflips, total = 1, 0, 0
    while True:
        q0 = p[0]
        if q0 != 0:
            for i in range(1, n):
                q[i] = p[i]
            flips = 1
            while True:
                qq = q[q0]
                if qq == 0:
                    total += sign * flips
                    if flips > maxflips:
                        maxflips = flips
                    break
                q[q0] = q0
                if q0 >= 3:
                    i, j = 1, q0 - 1
                    while i < j:
                        q[i], q[j] = q[j], q[i]
                        i += 1
                        j -= 1
                q0 = qq
                flips += 1
        if sign == 1:
            p[0], p[1] = p[1], p[0]
            sign = -1
        else:
            p[1], p[2] = p[2], p[1]
            sign = 1
            for i in range(2, n):
                sx = s[i]
                if sx != 0:
                    s[i] = sx - 1
                    break
                if i == n - 1:
                    return total, maxflips
                s[i] = i
                t = p[0]
                for j in range(i + 1):
                    p[j] = p[j + 1]
                p[i + 1] = t


@njit
def nsieve(m):
    flags = np.ones(m, np.bool_)
    count = 0
    for i in range(2, m):
        if flags[i]:
            count += 1
            flags[i + i::i] = False                  # (five times as fast as a loop)
    return count


@njit
def mandelbrot(n):
    total = 0
    for y in range(n):
        ci = 2.0 * y / n - 1.0
        for x in range(n):
            cr = 2.0 * x / n - 1.5
            zr = zi = 0.0
            i = 0
            while i < 50 and zr * zr + zi * zi <= 4.0:
                t = zr * zr - zi * zi + cr
                zi = 2.0 * zr * zi + ci
                zr = t
                i += 1
            total += i
    return total


@njit
def advance(pos, vel, mass, dt, steps):
    n = len(mass)
    for _ in range(steps):
        for i in range(n):
            for j in range(i + 1, n):
                dx = pos[i, 0] - pos[j, 0]
                dy = pos[i, 1] - pos[j, 1]
                dz = pos[i, 2] - pos[j, 2]
                d2 = dx * dx + dy * dy + dz * dz
                mag = dt / (d2 * math.sqrt(d2))
                bm = mass[j] * mag
                am = mass[i] * mag
                vel[i, 0] -= dx * bm
                vel[i, 1] -= dy * bm
                vel[i, 2] -= dz * bm
                vel[j, 0] += dx * am
                vel[j, 1] += dy * am
                vel[j, 2] += dz * am
        for i in range(n):
            pos[i, 0] += dt * vel[i, 0]
            pos[i, 1] += dt * vel[i, 1]
            pos[i, 2] += dt * vel[i, 2]


@njit
def energy(pos, vel, mass):
    e = 0.0
    n = len(mass)
    for i in range(n):
        e += 0.5 * mass[i] * (vel[i, 0] * vel[i, 0] + vel[i, 1] * vel[i, 1] + vel[i, 2] * vel[i, 2])
        for j in range(i + 1, n):
            dx = pos[i, 0] - pos[j, 0]
            dy = pos[i, 1] - pos[j, 1]
            dz = pos[i, 2] - pos[j, 2]
            e -= mass[i] * mass[j] / math.sqrt(dx * dx + dy * dy + dz * dz)
    return e


def nbody(steps):
    sm, d = 4 * math.pi * math.pi, 365.24
    b = [(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, sm),
         (4.84143144246472090e+00, -1.16032004402742839e+00, -1.03622044471123109e-01, 1.66007664274403694e-03 * d, 7.69901118419740425e-03 * d, -6.90460016972063023e-05 * d, 9.54791938424326609e-04 * sm),
         (8.34336671824457987e+00, 4.12479856412430479e+00, -4.03523417114321381e-01, -2.76742510726241780e-03 * d, 4.99852801234917238e-03 * d, 2.30417297573763929e-05 * d, 2.85885980666130812e-04 * sm),
         (1.28943695621391310e+01, -1.51111514016986312e+01, -2.23307578892655734e-01, 2.96460137564761618e-03 * d, 2.37847173959480950e-03 * d, -2.96589568540237556e-05 * d, 4.36624404335156298e-05 * sm),
         (1.53796971148509165e+01, -2.59193146099879641e+01, 1.79258772950371181e-01, 2.68067772490389322e-03 * d, 1.62824170038242295e-03 * d, -9.51592254519715870e-05 * d, 5.15138902046611451e-05 * sm)]
    pos, vel, mass = np.array([x[:3] for x in b]), np.array([x[3:6] for x in b]), np.array([x[6] for x in b])
    vel[0] = [-sum(x[k] * x[6] for x in b) / sm for k in (3, 4, 5)]
    advance(pos, vel, mass, 0.01, steps)
    return energy(pos, vel, mass)


@njit
def a(i, j):
    return 1.0 / ((i + j) * (i + j + 1) // 2 + i + 1)


@njit
def times(u, v, trans):
    n = len(u)
    for i in range(n):
        s = 0.0
        for j in range(n):
            s += (a(j, i) if trans else a(i, j)) * u[j]
        v[i] = s


@njit
def spectral(n):
    u, v, t = np.ones(n), np.zeros(n), np.zeros(n)
    for _ in range(10):
        times(u, t, False)
        times(t, v, True)
        times(v, t, False)
        times(t, u, True)
    vbv = vv = 0.0
    for i in range(n):
        vbv += u[i] * v[i]
        vv += v[i] * v[i]
    return math.sqrt(vbv / vv)


@njit
def matmul(n):
    a, b = np.empty((n, n)), np.empty((n, n))
    for i in range(n):
        for j in range(n):
            a[i, j] = (i - j) * (i + j) / n
            b[i, j] = (i + 2 * j) / n
    tr = 0.0
    col = np.zeros(n)
    for j in range(n):
        for k in range(n):
            col[k] = b[k, j]
        for i in range(n):
            s = 0.0
            for k in range(n):
                s += a[i, k] * col[k]
            tr += s
    return tr


@njit
def lev(a, b):
    m = len(b)
    prev, cur = np.arange(m + 1), np.zeros(m + 1, np.int64)
    for i in range(len(a)):
        cur[0] = i + 1
        ca = a[i]
        for j in range(m):
            cost = prev[j] + (0 if b[j] == ca else 1)
            cur[j + 1] = min(cost, prev[j + 1] + 1, cur[j] + 1)
        prev, cur = cur, prev
    return prev[m]


def levenshtein(a, b):
    return lev(np.frombuffer(a.encode(), np.uint8), np.frombuffer(b.encode(), np.uint8))


@njit
def sort(a, lo, hi):
    while lo < hi:
        p = a[(lo + hi) // 2]
        i, j = lo, hi
        while i <= j:
            while a[i] < p:
                i += 1
            while a[j] > p:
                j -= 1
            if i <= j:
                a[i], a[j] = a[j], a[i]
                i += 1
                j -= 1
        if j - lo < hi - i:
            sort(a, lo, j)
            lo = i
        else:
            sort(a, i, hi)
            hi = j


@njit
def quicksort(n):
    a = np.empty(n, np.int64)
    x = 42
    for i in range(n):
        x = (x * 1103515245 + 12345) & 0x7fffffff
        a[i] = x
    sort(a, 0, n - 1)
    return a[0], a[n // 2], a[n - 1]


@njit
def wordcount(words, reps):
    best = 0
    for _ in range(reps):
        d = {}
        for w in words:
            if w in d:
                d[w] += 1
            else:
                d[w] = 1
        for c in d.values():
            best = max(best, c * 1000 + len(d))
    return best


A = "".join(chr(97 + i * i % 23) for i in range(1000))
B = "".join(chr(97 + i * i * i % 19) for i in range(900))
RUN = {"fib": lambda: fib(30), "collatz": lambda: collatz(60000), "nqueens": lambda: solve((1 << 9) - 1, 0, 0, 0), "fannkuch": lambda: fannkuch(9), "nsieve": lambda: nsieve(2000000), "mandelbrot": lambda: mandelbrot(200),
       "nbody": lambda: nbody(40000), "spectral": lambda: spectral(200), "matmul": lambda: matmul(200), "levenshtein": lambda: levenshtein(A, B), "quicksort": lambda: quicksort(150000)}

if __name__ == "__main__":
    name, secs = sys.argv[1], float(sys.argv[2])
    if name == "wordcount":
        words = typed.List(["w" + str(i * i % 5003) for i in range(100000)])
        RUN[name] = lambda: wordcount(words, 5)
    if name not in RUN:
        print(json.dumps({"no": "not written for Numba"}))
        sys.exit()
    run = RUN[name]
    run()
    best, n, end = 1e9, 0, time.perf_counter() + secs
    while n < 5 or time.perf_counter() < end:
        t = time.perf_counter()
        r = run()
        best, n = min(best, time.perf_counter() - t), n + 1
    print(json.dumps({"ms": best * 1000, "answer": [float(x) for x in (r if isinstance(r, tuple) else (r,))]}))
