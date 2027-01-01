"""Defaults that are not constants, `and`/`or` of different types, -name as an index"""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
from bisect import bisect, bisect_left

E, W = 2, -2


@native
def turn(xs: list[int], table: object = {E: W, W: E, 0: 0}, seen: object = []) -> list[int]:
    seen.append(len(seen))
    return [table[x] for x in xs]


@native
def pick(x: int, f: object = bisect, ys: object = (1, 5, 9)) -> object:
    return f(ys, x)


@native
def three(xs: list[int]) -> object:
    a = turn(xs)
    b = turn(xs, {E: 7, W: 8, 0: 9})
    c = turn(xs, seen=[1, 2])
    return a, b, c, pick(5), pick(5, bisect_left), pick(5, ys=[7, 8])


@native
class Box:
    n: int

    def __init__(self, n: int = 2 + 3, more: object = [1]) -> None:
        self.n = n
        more.append(n)
        self.show(more)

    def show(self, more: object, sep: str = "-" * 2, tail: object = (1, 2)) -> object:
        return sep.join([str(x) for x in more]) + str(tail)


@native
class Big(Box):
    def show(self, more: object, sep: str = "=" * 2, tail: object = (3,)) -> object:
        return "big" + sep + str(tail)


@native
def boxes(b: Box) -> object:
    c, d = Box(4), Box()
    return c.n, d.n, b.show([1, 2]), b.show([1, 2], "/"), b.show([1, 2], "/", None), c.show([])


@native
def useful(dupe: bool, empties: int, weak: int, name: str) -> object:
    return not dupe and (empties or weak or (name and weak == 0))


@native
def count(xs: list[int]) -> int:
    n = 0
    for x in xs:
        if x > 3 and (x or x == 2):
            n += 1
        if (x and x > 2) or not x:
            n += 10
        n += 100 if (x or x == 0) else 0
    return n


@native
def last(xs: list[int], k: int) -> tuple[int, list[int]]:
    xs[-k] = xs[-k] + 1
    return xs[-k], xs


def show(f):
    try:
        print(f())
    except Exception as e:
        print(type(e).__name__, e)


for _ in range(3):
    show(lambda: three([E, 0, W]))
    show(lambda: (boxes(Box(1)), boxes(Big(2)), boxes(Big())))
print(turn.__defaults__, Box.__init__.__defaults__)
for d in (True, False):
    for e in (0, 3):
        for w in (0, 2**40):
            for n in ("", "x"):
                show(lambda: useful(d, e, w, n))
show(lambda: count([0, 1, 2, 3, 4, 5]))
for k in (1, 3, 0, 4, -1, -3, 2**63 - 1, -2**63, 2**63):
    show(lambda: last([1, 2, 3], k))
