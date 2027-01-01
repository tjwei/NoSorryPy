__fastpy_exact__ = True
from fastpy import native
import random

@native
def ops(a: frozenset[int], b: frozenset[int]) -> tuple[list[object], list[int], list[int], list[int]]:
    c = a & b
    d = a | b
    e = a - b
    f = (a ^ b) | c
    return [c, d, e, f, a <= b, c <= d, c < d, c == a, a != b, d >= e, d > a, len(c), len(d - e), 5 in f, 70 in d, -1 in d, bool(a & b), sum(a ^ b)], sorted(d), [x for x in d], [x for x in (d - c) | e]

@native
def least(a: frozenset[int], b: frozenset[int]) -> tuple[int, int]:
    return min(a & b), max(a | b)

@native
def deep(a: frozenset[int], n: int) -> frozenset[int]:
    b = frozenset([1, 2, 3])
    for i in range(n):
        a = a ^ frozenset([i % 60, (i * 7) % 50])
        b = (b | a) - (a & b) if i % 3 else a
    return a - b if n & 1 else b

@native
def key(l: list[frozenset[int]]) -> dict[frozenset[int], int]:
    d: dict[frozenset[int], int] = {}
    for x in l:
        for y in l:
            z = x & y
            d[z] = d.get(z, 0) + 1
    return d

@native
def mk(l: list[int]) -> frozenset[int]:
    return frozenset(x * 2 for x in l if x > 3)

@native
def same(a: frozenset[int]) -> tuple[bool, bool, bool]:
    c = a & a
    return frozenset(a) is a, c is a, c == a

@native
def mix(a: set[int], b: frozenset[int]) -> list[object]:
    return [a & b, b & a, a - b, b | a, a <= b, a == b, b == a, set(b), frozenset(a), b.union(a), b.issubset(a), b.copy(), b.isdisjoint(a)]

@native
def words(a: frozenset[str], b: frozenset[str]) -> list[object]:
    return [len(a & b), sorted(a | b), a < b, "x" in a, len(a - b), hash(a) == hash(b), min(a | b), bool(a - b)]

@native
class Node:
    s: frozenset[int]
    seen: frozenset[int] | None

    def __init__(self, s: frozenset[int]):
        self.s = s
        self.seen = None

    def go(self, o: frozenset[int]) -> int:
        self.seen = self.s & o
        self.s = self.s - o
        return len(self.s)

@native
def solve(free: frozenset[int], pieces: list[frozenset[int]], out: list[frozenset[int]], done: list[list[frozenset[int]]]) -> int:
    if not free:
        done.append(out[:])
        return 1
    m = min(free)
    n = 0
    for p in pieces:
        if m in p and p <= free:
            out.append(p)
            n += solve(free - p, pieces, out, done)
            out.pop()
    return n

@native
def left(a: frozenset[int], b: frozenset[int], big: int) -> tuple[frozenset[int], int, int, list[int]]:      # Python goes on with a set that has no table yet
    c = a - b
    n = big * big * 3
    return c, n, len(c), [x for x in c]

@native
def give(a: frozenset[int], b: frozenset[int]):
    c = a | b
    yield c
    for x in c - a:
        yield x
    yield c & a

def show(f, *a):
    try:
        r = f(*a)
        print(f.__name__, r)
    except Exception as e:
        print(f.__name__, type(e).__name__, e)

R = random.Random(5)
def some(top, low=0):
    return frozenset(R.randrange(low, top) for _ in range(R.choice([0, 1, 2, 5, 9, 30, 90])))
for i in range(300):
    top = R.choice([8, 33, 64, 64, 65, 200, 10**6])
    a, b = some(top, R.choice([0, 0, 0, -5])), some(top)
    if i % 50 == 8: a = frozenset([2**70, 5])
    if i % 3 == 0: b = frozenset(R.sample(sorted(a), len(a) // 2))
    for f in ops, least, left:
        show(f, a, b, *[R.choice([5, 2**40])] * (f is left))
    show(deep, a, R.randrange(70))
    show(lambda *a: list(give(*a)), a, b)
    show(mix, set(a), b)
    show(same, a)
    show(key, [a, b, a | b, a - b])
    show(mk, list(a))
    n = Node(a)
    print(n.go(b), n.s, n.seen, hash(n.s) == hash(a - b))
print(words(frozenset("abcx"), frozenset("bcd")), words(frozenset(), frozenset("bcd")))
done = []
print(solve(frozenset(range(12)), [frozenset(x) for x in ([0, 1, 2], [3, 4, 5], [6, 7, 8], [9, 10, 11], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 1, 3], [2, 4, 5], [9, 10], [11], [8, 11])], [], done), done)
