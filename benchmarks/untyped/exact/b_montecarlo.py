from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def pi(n: int) -> float:
    x = 12345
    hits = 0
    for _ in range(n):
        x = x * 1103515245 + 12345 & 2147483647
        a = x / 2147483648.0
        x = x * 1103515245 + 12345 & 2147483647
        b = x / 2147483648.0
        if a * a + b * b <= 1.0:
            hits += 1
    return 4.0 * hits / n

@native
def run():
    return pi(600000)
