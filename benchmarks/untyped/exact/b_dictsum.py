from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def dictsum(n: int) -> int:
    seen: dict[int, int] = {}
    x = 1
    pairs = 0
    for i in range(n):
        x = x * 1103515245 + 12345 & 2147483647
        k = x >> 13
        if 262143 - k in seen:
            pairs += seen[262143 - k]
        if k in seen:
            seen[k] += 1
        else:
            seen[k] = 1
    s = 0
    for k, v in seen.items():
        s += k * v
    return s + pairs

@native
def run():
    return dictsum(400000)
