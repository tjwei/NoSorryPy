from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def nsieve(m: int) -> int:
    flags: list[bool] = [True] * m
    count = 0
    for i in range(2, m):
        if flags[i]:
            count += 1
            for j in range(i + i, m, i):
                flags[j] = False
    return count

@native
def run():
    return nsieve(2000000)
