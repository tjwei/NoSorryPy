from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def mergesort(a: list[float], tmp: list[float], lo: int, hi: int) -> None:
    if hi - lo < 2:
        return
    mid = (lo + hi) // 2
    mergesort(a, tmp, lo, mid)
    mergesort(a, tmp, mid, hi)
    i = lo
    j = mid
    for k in range(lo, hi):
        if i < mid and (j >= hi or a[i] <= a[j]):
            tmp[k] = a[i]
            i += 1
        else:
            tmp[k] = a[j]
            j += 1
    for k in range(lo, hi):
        a[k] = tmp[k]

@native
def bench(n: int) -> tuple[float, float, float]:
    x = 42
    a: list[float] = []
    for i in range(n):
        x = x * 1103515245 + 12345 & 2147483647
        a.append(x / 1024.0)
    mergesort(a, [0.0] * n, 0, n)
    return (a[0], a[n // 2], a[n - 1])

@native
def run():
    return bench(100000)
