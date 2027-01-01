from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def solve(full: int, cols: int, d1: int, d2: int) -> int:
    if cols == full:
        return 1
    n = 0
    free = full & ~(cols | d1 | d2)
    while free:
        bit = free & -free
        free = free ^ bit
        n += solve(full, cols | bit, (d1 | bit) << 1 & full, (d2 | bit) >> 1)
    return n

@native
def run():
    return solve((1 << 9) - 1, 0, 0, 0)
