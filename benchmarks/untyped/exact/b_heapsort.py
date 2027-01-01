from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def heapsort(a: list[int]) -> None:
    n = len(a)
    start = n // 2
    end = n
    while True:
        if start > 0:
            start -= 1
            x = a[start]
        else:
            end -= 1
            if end <= 0:
                return
            x = a[end]
            a[end] = a[0]
        root = start
        child = root * 2 + 1
        while child < end:
            if child + 1 < end and a[child + 1] > a[child]:
                child += 1
            if a[child] <= x:
                break
            a[root] = a[child]
            root = child
            child = root * 2 + 1
        a[root] = x

@native
def bench(n: int) -> tuple[int, int, int]:
    a: list[int] = []
    x = 42
    for i in range(n):
        x = x * 1103515245 + 12345 & 2147483647
        a.append(x)
    heapsort(a)
    return (a[0], a[n // 2], a[n - 1])

@native
def run():
    return bench(100000)
