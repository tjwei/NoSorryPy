from __future__ import annotations
from fastpy import *
@native
def fib(n: int) -> int:
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)
def run(): return fib(30)
