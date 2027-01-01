from __future__ import annotations
from fastpy import native
@native
def pi(n: int) -> float:
    x = 12345
    hits = 0
    for _ in range(n):
        x = (x * 1103515245 + 12345) & 0x7fffffff
        a = x / 2147483648.0
        x = (x * 1103515245 + 12345) & 0x7fffffff
        b = x / 2147483648.0
        if a * a + b * b <= 1.0:
            hits += 1
    return 4.0 * hits / n
def run(): return pi(600000)
