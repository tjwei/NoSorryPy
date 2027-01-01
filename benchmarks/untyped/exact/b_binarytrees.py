from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
class Node:
    left: Node | None
    right: Node | None

    def __init__(self, left: Node | None, right: Node | None) -> None:
        self.left = left
        self.right = right

@native
def make(d: int) -> Node:
    if d == 0:
        return Node(None, None)
    return Node(make(d - 1), make(d - 1))

@native
def check(t: Node | None) -> int:
    if t.left is None:
        return 1
    return 1 + check(t.left) + check(t.right)

@native
def bench(maxd: int) -> int:
    long = make(maxd)
    r = 0
    for d in range(4, maxd + 1, 4):
        for _ in range(1 << maxd - d + 4):
            r += check(make(d))
    return r + check(long)

@native
def run():
    return bench(13)
