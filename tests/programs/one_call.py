__fastpy_exact__ = True
from fastpy import native
import sys
@native
class Acc:
    n: int
    k: int
    def __init__(self, n: int) -> None: self.n = n; self.k = 0
    def times(self, a: int, b: int) -> int: return a * b * 3 % 1000
    def pair(self, a: int) -> list[int]: return [a * a % 7, a]
    def both(self, a: int, b: int) -> int:
        self.k += 1
        return a * b % 1000 + self.k
@native
def scale(a: int, b: int) -> int: return a * b % 97
@native
def user(xs: list[int], log: list[object], acc: Acc, m: int) -> tuple[list[int], int, list[int], list[list[int]]]:
    log.append("start")
    out = [scale(x, m) for x in xs]
    log.append(len(out))
    s = 0
    for x in xs:
        s += acc.times(x, m) + scale(x, x) + len(acc.pair(x))
        log.append(s)
    both = [acc.times(x, m) for x in xs if scale(m, x) % 2 == 0]
    return out, s, both, [acc.pair(x) for x in xs]
@native
class Ring:
    data: list[int]
    k: int
    def __init__(self, data: list[int], k: int) -> None: self.data = data; self.k = k
    def __getitem__(self, i: int) -> int: return self.data[i * self.k % 3]
    def __setitem__(self, i: int, v: int) -> None: self.data[i * self.k % 3] = v
    def name(self, i: int, v: str) -> str: return v + str(i * self.k % 5)
@native
def swap(r: Ring, i: int, j: int, log: list[object]) -> int:
    n = 0
    for t in range(3):
        r[i + t], r[j] = r[j], r[i + t]
        log.append(t)
        r.data[0], r[j], n = t, len(r.name(j, "a")) + n, n + 1
        a, b = str(n), r.name(i + t, r.name(j, str(t)))
        log.append(a + b)
    return n
@native
class Any3:
    data: object
    k: int
    def __init__(self, data: object, k: int) -> None: self.data = data; self.k = k
    def __getitem__(self, i: int) -> object: return self.data[i]
    def __setitem__(self, i: int, v: object) -> None:
        x: int = v
        self.data[i] = x * 2 + self.k
    def text(self, v: object, sep: str) -> str:
        x: int = v
        return sep + str(x + 1)
@native
def swap3(r: Any3, i: int, j: int, log: list[object]) -> str:
    out = ""
    for t in range(2):
        r[i], r[j] = r[j], r[i]
        log.append(r[i])
        r[j], out = r[i], out + r.text(r[i], ",") + r.text(r[j], ";")
        log.append([r.text(x, "") for x in r.data])
    return out
def three(data, i, j):
    log = []; r = Any3(data, 1)
    try: x = swap3(r, i, j, log)
    except Exception as e: x = type(e).__name__, str(e)
    print("swap3", i, j, repr(x), r.data, log)
for d in ([1, 2, 3], [1, 2**62, 3], [2**70, 1, 2], [1, 2, 2**64], [1, 2.5, 3], ["a", 1, 2], [1, True, None], [1, 2]):
    three(list(d), 0, 1); three(list(d), 2, 0); three(list(d), 1, 1); three(tuple(d), 0, 1)
def rings(k, i, j):
    log = []; r = Ring([5, 6, 7], k)
    try: x = swap(r, i, j, log)
    except Exception as e: x = type(e).__name__
    print("swap", k, i, j, repr(x), list(r.data), log)
for k in (1, 2**33): 
    for i in (0, 1, 2**33, 2**62):
        for j in (0, 5, 2**31, 2**61): rings(k, i, j)
def show(*a):
    log = []; acc = Acc(1)
    try: r = user(a[0], log, acc, a[1])
    except Exception as e: r = type(e).__name__
    print(a, repr(r), log, acc.k)
for m in (1, 2**20, 2**62): show([1, 2, 3], m); show([2**40, 5, 2**62], m); show([], m)
