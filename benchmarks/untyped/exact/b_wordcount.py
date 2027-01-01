from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def wordcount(words: list[str], reps: int) -> int:
    best = 0
    for _ in range(reps):
        d: dict[str, int] = {}
        for w in words:
            d[w] = d.get(w, 0) + 1
        for w, c in d.items():
            best = max(best, c * 1000 + len(d))
    return best
WORDS: list[str] = ['w' + str(i * i % 5003) for i in range(100000)]

@native
def run():
    return wordcount(WORDS, 5)
