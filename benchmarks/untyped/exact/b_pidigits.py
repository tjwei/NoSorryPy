"""Control: genuine bigint work. Native ints cannot help; time is spent in CPython's long arithmetic."""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def pidigits(n: int) -> tuple[int, int]:
    out: list[int] = []
    k = 1
    n1 = 4
    n2 = 3
    d = 1
    i = 0
    n10 = 0
    while i < n:
        u = n1 // d
        v = n2 // d
        if u == v:
            out.append(u)
            i += 1
            u = u * -10 * d
            n1 = n1 * 10 + u
            n2 = n2 * 10 + u
        else:
            k2 = k * 2
            u = n1 * (k2 - 1)
            v = n2 + n2
            w = n1 * (k - 1)
            n1 = u + v
            u = n2 * (k + 2)
            n2 = w + u
            d = d * (k2 + 1)
            k += 1
    return (len(out), sum((x * 1 for x in out)))

@native
def run():
    return pidigits(1000)
