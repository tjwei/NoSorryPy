from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def lu(n: int) -> float:
    a: list[list[float]] = [[(i * 37 + j * 91) % 101 / 10.0 + (n if i == j else 0) for j in range(n)] for i in range(n)]
    det = 1.0
    for k in range(n):
        p = k
        for i in range(k + 1, n):
            if abs(a[i][k]) > abs(a[p][k]):
                p = i
        if p != k:
            a[p], a[k] = (a[k], a[p])
            det = -det
        ak = a[k]
        det *= ak[k] / n
        for i in range(k + 1, n):
            ai = a[i]
            f = ai[k] / ak[k]
            ai[k] = f
            for j in range(k + 1, n):
                ai[j] -= f * ak[j]
    return det

@native
def run():
    return lu(130)
