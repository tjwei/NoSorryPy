from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def conv(n: int, m: int) -> float:
    x: list[float] = [i * 7 % 13 * 0.5 for i in range(n)]
    h: list[float] = [1.0 / (k + 1) for k in range(m)]
    y: list[float] = [0.0] * (n - m + 1)
    for i in range(n - m + 1):
        s = 0.0
        for k in range(m):
            s += x[i + k] * h[k]
        y[i] = s
    t = 0.0
    for v in y:
        t += v
    return t

@native
def run():
    return conv(20000, 64)
