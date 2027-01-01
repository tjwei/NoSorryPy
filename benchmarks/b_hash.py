"""FNV-1a + xorshift64*: arithmetic modulo 2**64, the case where Python ints hurt most."""
from __future__ import annotations
from fastpy import *
MASK = 0xFFFFFFFFFFFFFFFF
@native
def mix(n: int) -> u64:
    h: u64 = 0xcbf29ce484222325
    x: u64 = 88172645463325252
    for i in range(n):
        x = x ^ (x >> 12)
        x = x ^ ((x << 25) & MASK)
        x = x ^ (x >> 27)
        r = (x * 0x2545F4914F6CDD1D) & MASK
        h = ((h ^ (r & 255)) * 0x100000001b3) & MASK
    return h
def run(): return mix(1000000)
