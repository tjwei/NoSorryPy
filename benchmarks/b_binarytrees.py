from __future__ import annotations
from fastpy import *
@native
class Node:
    left: Node | None
    right: Node | None
@native
def make(d: int) -> Node:
    if d == 0:
        return Node(None, None)
    return Node(make(d - 1), make(d - 1))
@native
def check(t: Node) -> int:
    if t.left is None:
        return 1
    return 1 + check(t.left) + check(t.right)
@native
def bench(maxd: int) -> int:
    long = make(maxd)
    r = 0
    for d in range(4, maxd + 1, 4):
        for _ in range(1 << (maxd - d + 4)):
            r += check(make(d))
    return r + check(long)
def run(): return bench(13)
