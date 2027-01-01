from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def gcd(a: int, b: int) -> int:
    while b:
        a, b = (b, a % b)
    return a

@native
def total(n: int) -> int:
    s = 0
    for i in range(1, n):
        for j in range(i, n):
            s += gcd(i, j)
    return s

@native
def run():
    return total(600)
