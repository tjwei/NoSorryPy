"""
The Computer Language Benchmarks Game
http://benchmarksgame.alioth.debian.org/

Contributed by Sokolov Yura, modified by Tupteq.
"""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
__fastpy_relax__ = ("int_as_float",)
import pyperf
DEFAULT_ARG = 9

@native
def fannkuch(n: int) -> int:
    count: list[int] = list(range(1, n + 1))
    max_flips = 0
    m = n - 1
    r = n
    perm1: list[int] = list(range(n))
    perm: list[int] = list(range(n))
    perm1_ins = perm1.insert
    perm1_pop = perm1.pop
    while 1:
        while r != 1:
            count[r - 1] = r
            r -= 1
        if perm1[0] != 0 and perm1[m] != m:
            perm = perm1[:]
            flips_count = 0
            k = perm[0]
            while k:
                perm[:k + 1] = perm[k::-1]
                flips_count += 1
                k = perm[0]
            if flips_count > max_flips:
                max_flips = flips_count
        while r != n:
            perm1_ins(r, perm1_pop(0))
            count[r] -= 1
            if count[r] > 0:
                break
            r += 1
        else:
            return max_flips
if __name__ == '__main__':
    runner = pyperf.Runner()
    arg = DEFAULT_ARG
    runner.bench_func('fannkuch', fannkuch, arg)
