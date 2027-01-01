from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def kmp(text: bytes, pat: bytes) -> int:
    m = len(pat)
    fail: list[int] = [0] * m
    k = 0
    for i in range(1, m):
        while k > 0 and pat[i] != pat[k]:
            k = fail[k - 1]
        if pat[i] == pat[k]:
            k += 1
        fail[i] = k
    k = 0
    hits = 0
    for c in text:
        while k > 0 and c != pat[k]:
            k = fail[k - 1]
        if c == pat[k]:
            k += 1
        if k == m:
            hits += 1
            k = fail[k - 1]
    return hits
TEXT: bytes = bytes((97 + i * i % 11 % 3 for i in range(1000000)))

@native
def run():
    return kmp(TEXT, TEXT[5:16])
