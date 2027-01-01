from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
import math

@native
def a(i: int, j: int) -> float:
    return 1.0 / ((i + j) * (i + j + 1) // 2 + i + 1)

@native
def times(u: list[float], v: list[float], trans: bool) -> None:
    n = len(u)
    for i in range(n):
        s = 0.0
        for j in range(n):
            s += (a(j, i) if trans else a(i, j)) * u[j]
        v[i] = s

@native
def spectral(n: int) -> float:
    u: list[float] = [1.0] * n
    v: list[float] = [0.0] * n
    t: list[float] = [0.0] * n
    for _ in range(10):
        times(u, t, False)
        times(t, v, True)
        times(v, t, False)
        times(t, u, True)
    vbv = 0.0
    vv = 0.0
    for i in range(n):
        vbv += u[i] * v[i]
        vv += v[i] * v[i]
    return math.sqrt(vbv / vv)

@native
def run():
    return round(spectral(200), 12)
