from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def push(hk: list[int], hv: list[int], k: int, v: int) -> None:
    hk.append(k)
    hv.append(v)
    i = len(hk) - 1
    while i > 0:
        p = i - 1 >> 1
        if hk[p] <= k:
            break
        hk[i] = hk[p]
        hv[i] = hv[p]
        i = p
    hk[i] = k
    hv[i] = v

@native
def pop(hk: list[int], hv: list[int]) -> int:
    top = hk[0] * 1048576 + hv[0]
    k = hk.pop()
    v = hv.pop()
    n = len(hk)
    if n:
        i = 0
        while True:
            c = 2 * i + 1
            if c >= n:
                break
            if c + 1 < n and hk[c + 1] < hk[c]:
                c += 1
            if hk[c] >= k:
                break
            hk[i] = hk[c]
            hv[i] = hv[c]
            i = c
        hk[i] = k
        hv[i] = v
    return top

@native
def dijkstra(n: int, deg: int) -> int:
    dist: list[int] = [1 << 40] * n
    dist[0] = 0
    hk: list[int] = [0]
    hv: list[int] = [0]
    while len(hk) > 0:
        t = pop(hk, hv)
        d = t >> 20
        u = t & 1048575
        if d > dist[u]:
            continue
        for e in range(deg):
            v = (u * 31 + e * e * 1009 + 1) % n
            nd = d + (u * 17 + e * 71) % 97 + 1
            if nd < dist[v]:
                dist[v] = nd
                push(hk, hv, nd, v)
    s = 0
    for d in dist:
        if d < 1 << 40:
            s += d
    return s

@native
def run():
    return dijkstra(40000, 6)
