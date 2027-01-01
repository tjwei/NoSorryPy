from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def find(p: list[int], x: int) -> int:
    while p[x] != x:
        p[x] = p[p[x]]
        x = p[x]
    return x

@native
def components(n: int, m: int) -> int:
    p: list[int] = [i for i in range(n)]
    size: list[int] = [1] * n
    c = n
    x = 1
    for _ in range(m):
        x = x * 1103515245 + 12345 & 2147483647
        a = find(p, x % n)
        x = x * 1103515245 + 12345 & 2147483647
        b = find(p, x % n)
        if a != b:
            if size[a] < size[b]:
                a, b = (b, a)
            p[b] = a
            size[a] += size[b]
            c -= 1
    return c

@native
def run():
    return components(100000, 120000)
