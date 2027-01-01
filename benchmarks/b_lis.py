from __future__ import annotations
from fastpy import native
@native
def lis(n: int) -> int:
    tails: list[int] = []
    x = 5
    for _ in range(n):
        x = (x * 1103515245 + 12345) & 0x7fffffff
        lo = 0
        hi = len(tails)
        while lo < hi:
            mid = (lo + hi) // 2
            if tails[mid] < x:
                lo = mid + 1
            else:
                hi = mid
        if lo == len(tails):
            tails.append(x)
        else:
            tails[lo] = x
    return len(tails)
def run(): return lis(150000)
