from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
class Cell:
    value: int
    next: Cell | None

    def __init__(self, value: int, next: Cell | None) -> None:
        self.value = value
        self.next = next

@native
def build(n: int) -> Cell | None:
    head: Cell | None = None
    for i in range(n):
        head = Cell(i * 7 % 101, head)
    return head

@native
def reverse(c: Cell | None) -> Cell | None:
    prev: Cell | None = None
    while c is not None:
        nxt: Cell | None = c.next
        c.next = prev
        prev = c
        c = nxt
    return prev

@native
def total(c: Cell | None) -> int:
    s = 0
    i = 0
    while c is not None:
        s += c.value * (i & 3)
        i += 1
        c = c.next
    return s

@native
def bench(n: int, reps: int) -> int:
    s = 0
    for _ in range(reps):
        c: Cell | None = build(n)
        for _ in range(4):
            c = reverse(c)
            s += total(c)
    return s

@native
def run():
    return bench(2000, 60)
