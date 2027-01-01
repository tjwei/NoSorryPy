from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def floyd(n: int) -> int:
    d: list[list[int]] = [[0] * n for _ in range(n)]
    x = 7
    for i in range(n):
        for j in range(n):
            x = (x * 1103515245 + 12345) % 2147483648
            d[i][j] = 0 if i == j else x % 1000 + 1
    for k in range(n):
        dk = d[k]
        for i in range(n):
            di = d[i]
            dik = di[k]
            for j in range(n):
                t = dik + dk[j]
                if t < di[j]:
                    di[j] = t
    s = 0
    for i in range(n):
        for j in range(n):
            s += d[i][j]
    return s

@native
def run():
    return floyd(110)
