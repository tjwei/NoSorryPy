from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def knapsack(n: int, cap: int) -> int:
    best: list[int] = [0] * (cap + 1)
    for i in range(n):
        w = i * 37 % 91 + 5
        v = i * 53 % 97 + 1
        for c in range(cap, w - 1, -1):
            t = best[c - w] + v
            if t > best[c]:
                best[c] = t
    return best[cap]

@native
def run():
    return knapsack(150, 10000)
