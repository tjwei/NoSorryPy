from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def matmul(n: int) -> float:
    a: list[list[float]] = [[(i - j) * (i + j) / n for j in range(n)] for i in range(n)]
    b: list[list[float]] = [[(i + 2 * j) / n for j in range(n)] for i in range(n)]
    tr = 0.0
    col: list[float] = [0.0] * n
    for j in range(n):
        for k in range(n):
            col[k] = b[k][j]
        for i in range(n):
            row = a[i]
            s = 0.0
            for k in range(n):
                s += row[k] * col[k]
            tr += s
    return tr

@native
def run():
    return matmul(200)
