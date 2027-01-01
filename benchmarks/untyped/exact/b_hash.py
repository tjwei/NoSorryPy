"""FNV-1a + xorshift64*: arithmetic modulo 2**64, the case where Python ints hurt most."""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
MASK = 18446744073709551615

def mix(n: int):
    h = 14695981039346656037
    x = 88172645463325252
    for i in range(n):
        x = x ^ x >> 12
        x = x ^ x << 25 & MASK
        x = x ^ x >> 27
        r = x * 2685821657736338717 & MASK
        h = (h ^ r & 255) * 1099511628211 & MASK
    return h

def run():
    return mix(1000000)
