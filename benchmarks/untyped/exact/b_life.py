from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def life(n: int, gens: int) -> int:
    g: list[list[int]] = [[1 if (i * i + 3 * j) % 7 < 3 else 0 for j in range(n)] for i in range(n)]
    for _ in range(gens):
        h: list[list[int]] = []
        for i in range(n):
            up = g[i - 1]
            me = g[i]
            dn = g[(i + 1) % n]
            line: list[int] = [0] * n
            for j in range(n):
                l = j - 1
                r = j + 1 if j + 1 < n else 0
                c = up[l] + up[j] + up[r] + me[l] + me[r] + dn[l] + dn[j] + dn[r]
                line[j] = 1 if c == 3 or (c == 2 and me[j]) else 0
            h.append(line)
        g = h
    return sum((sum(r) for r in g))

@native
def run():
    return life(128, 30)
