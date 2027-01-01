from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def collatz(limit: int) -> int:
    best = 0
    arg = 0
    for i in range(1, limit):
        n = i
        c = 0
        while n != 1:
            if n % 2 == 0:
                n = n // 2
            else:
                n = 3 * n + 1
            c += 1
        if c > best:
            best = c
            arg = i
    return arg

@native
def run():
    return collatz(60000)
