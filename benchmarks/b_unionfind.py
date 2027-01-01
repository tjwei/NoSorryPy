from __future__ import annotations
from fastpy import native
@native
def find(p: list[int], x: int) -> int:
    while p[x] != x:
        p[x] = p[p[x]]
        x = p[x]
    return x
@native
def components(n: int, m: int) -> int:
    p = [i for i in range(n)]
    size = [1] * n
    c = n
    x = 1
    for _ in range(m):
        x = (x * 1103515245 + 12345) & 0x7fffffff
        a = find(p, x % n)
        x = (x * 1103515245 + 12345) & 0x7fffffff
        b = find(p, x % n)
        if a != b:
            if size[a] < size[b]:
                a, b = b, a
            p[b] = a
            size[a] += size[b]
            c -= 1
    return c
def run(): return components(100000, 120000)
