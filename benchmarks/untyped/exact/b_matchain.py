from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def matchain(n: int) -> int:
    p: list[int] = [i * 37 % 41 + 5 for i in range(n + 1)]
    m: list[list[int]] = [[0] * n for _ in range(n)]
    for span in range(1, n):
        for i in range(n - span):
            j = i + span
            best = 1 << 60
            for k in range(i, j):
                c = m[i][k] + m[k + 1][j] + p[i] * p[k + 1] * p[j + 1]
                if c < best:
                    best = c
            m[i][j] = best
    return m[0][n - 1]

@native
def run():
    return matchain(130)
