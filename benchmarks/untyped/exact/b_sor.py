from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def sor(n: int, iters: int) -> float:
    g: list[list[float]] = [[i * j % 7 * 0.5 for j in range(n)] for i in range(n)]
    omega = 1.25
    w = omega * 0.25
    for _ in range(iters):
        for i in range(1, n - 1):
            gi = g[i]
            up = g[i - 1]
            dn = g[i + 1]
            for j in range(1, n - 1):
                gi[j] = w * (up[j] + dn[j] + gi[j - 1] + gi[j + 1]) + (1.0 - omega) * gi[j]
    return g[n // 2][n // 2]

@native
def run():
    return sor(100, 60)
