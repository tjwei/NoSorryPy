from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def lev(a: str, b: str) -> int:
    m = len(b)
    prev: list[int] = [j for j in range(m + 1)]
    cur: list[int] = [0] * (m + 1)
    for i in range(len(a)):
        cur[0] = i + 1
        ca = ord(a[i])
        for j in range(m):
            cost = prev[j] + (0 if ord(b[j]) == ca else 1)
            cost = min(cost, prev[j + 1] + 1, cur[j] + 1)
            cur[j + 1] = cost
        prev, cur = (cur, prev)
    return prev[m]
A: str = ''.join((chr(97 + i * i % 23) for i in range(1000)))
B: str = ''.join((chr(97 + i * i * i % 19) for i in range(900)))

@native
def run():
    return lev(A, B)
