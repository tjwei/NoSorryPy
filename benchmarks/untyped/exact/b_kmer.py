"""k-nucleotide style counting with an int-keyed dict."""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def count(n: int, k: int) -> tuple[int, int]:
    d: dict[int, int] = {}
    x = 42
    key = 0
    mask = (1 << 2 * k) - 1
    for i in range(n):
        x = (x * 3877 + 29573) % 139968
        key = (key << 2 | x * 4 // 139968) & mask
        d[key] = d.get(key, 0) + 1
    best = 0
    for kk, v in d.items():
        if v > best:
            best = v
    return (len(d), best)

@native
def run():
    return count(1000000, 8)
