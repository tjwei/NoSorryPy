"""Sorting with and without a key, min and max with a key: ms per call, 20000 items.  FASTPY_MODE=off: CPython"""
from __future__ import annotations
import random
import time

from fastpy import native


@native
def words_by_length(xs: list[str]) -> list[str]:
    return sorted(xs, key=len)


@native
def pairs_by_second(xs: list[tuple[str, int]]) -> list[tuple[str, int]]:
    return sorted(xs, key=lambda p: p[1], reverse=True)


@native
def top_of_dict(d: dict[str, int]) -> list[tuple[str, int]]:
    return sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:3]


@native
def sort_in_place(n: int, k: int) -> list[int]:
    xs = [i for i in range(n)]
    xs.sort(key=lambda x: x * k % 7)
    return xs


@native
def nearest(xs: list[float], at: float) -> float:
    return min(xs, key=lambda x: abs(x - at))


@native
def key_of_largest(d: dict[str, int]) -> str:
    return max(d, key=d.get)


@native
def ints(xs: list[int]) -> list[int]:
    return sorted(xs)


@native
def floats(xs: list[float]) -> list[float]:
    return sorted(xs)


if __name__ == "__main__":
    r = random.Random(1)
    words = ["w" * r.randrange(1, 20) + str(r.random()) for _ in range(20000)]
    pairs = [(w, r.randrange(1000)) for w in words]
    counts, fs, ns = dict(pairs), [r.random() for _ in words], [r.randrange(-10**9, 10**9) for _ in words]
    for name, f in dict(words_by_length=lambda: words_by_length(words), pairs_by_second=lambda: pairs_by_second(pairs), top_of_dict=lambda: top_of_dict(counts), sort_in_place=lambda: sort_in_place(20000, 3),
                        nearest=lambda: nearest(fs, .5), key_of_largest=lambda: key_of_largest(counts), ints=lambda: ints(ns), floats=lambda: floats(fs)).items():
        for _ in range(8):
            f()
        best = 9e9
        for _ in range(30):
            t = time.perf_counter()
            f()
            best = min(best, time.perf_counter() - t)
        print(f"{name:16} {best * 1e3:.3f}")
