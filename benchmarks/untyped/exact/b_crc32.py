from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def make_table() -> list[int]:
    t: list[int] = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = c >> 1 ^ 3988292384 if c & 1 else c >> 1
        t.append(c)
    return t

@native
def crc32(data: bytes, table: list[int]) -> int:
    c = 4294967295
    for b in data:
        c = table[(c ^ b) & 255] ^ c >> 8
    return c ^ 4294967295
DATA: bytes = bytes((i * i % 251 for i in range(1000000)))

@native
def run():
    return crc32(DATA, make_table())
