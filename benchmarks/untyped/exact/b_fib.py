from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def fib(n: int) -> int:
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)

@native
def run():
    return fib(30)
