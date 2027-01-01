from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def sparse(n: int, nz: int, iters: int) -> float:
    val: list[float] = []
    col: list[int] = []
    row: list[int] = [0]
    for i in range(n):
        for k in range(nz):
            col.append((i * 7 + k * k * 31) % n)
            val.append((i + k) % 9 * 0.25)
        row.append(len(col))
    x: list[float] = [1.0 / (i + 1) for i in range(n)]
    y: list[float] = [0.0] * n
    for _ in range(iters):
        for r in range(n):
            s = 0.0
            for i in range(row[r], row[r + 1]):
                s += x[col[i]] * val[i]
            y[r] = s
        x, y = (y, x)
        for r in range(n):
            x[r] = x[r] * 0.1
    s = 0.0
    for v in x:
        s += v
    return s

@native
def run():
    return sparse(2000, 8, 40)
