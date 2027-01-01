from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def intdot(n: int, reps: int) -> int:
    a: list[int] = [i % 1000 for i in range(n)]
    b: list[int] = [i * 7 % 1000 for i in range(n)]
    s = 0
    for r in range(reps):
        for i in range(n):
            s += a[i] * b[i]
        for i in range(n):
            a[i] = a[i] ^ b[i] >> 3
    return s

@native
def run():
    return intdot(4000, 200)
