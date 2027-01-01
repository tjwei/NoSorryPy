from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
class Node:
    key: int
    left: Node | None
    right: Node | None

    def __init__(self, key: int, left: None, right: None) -> None:
        self.key = key
        self.left = left
        self.right = right

@native
def insert(root: Node, key: int) -> bool:
    t: Node | None = root
    while True:
        if key == t.key:
            return False
        if key < t.key:
            if t.left is None:
                t.left = Node(key, None, None)
                return True
            t = t.left
        else:
            if t.right is None:
                t.right = Node(key, None, None)
                return True
            t = t.right

@native
def height(t: Node | None) -> int:
    if t is None:
        return 0
    return 1 + max(height(t.left), height(t.right))

@native
def bst(n: int) -> tuple[int, int]:
    root = Node(1 << 30, None, None)
    x = 9
    added = 0
    for _ in range(n):
        x = x * 1103515245 + 12345 & 2147483647
        if insert(root, x):
            added += 1
    return (added, height(root))

@native
def run():
    return bst(30000)
