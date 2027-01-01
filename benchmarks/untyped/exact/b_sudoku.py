from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def solve(cells: list[int], rows: list[int], cols: list[int], boxes: list[int]) -> int:
    best = 10
    at = -1
    mask = 0
    for i in range(81):
        if cells[i] == 0:
            r = i // 9
            c = i % 9
            free = 1022 & ~(rows[r] | cols[c] | boxes[r // 3 * 3 + c // 3])
            n = 0
            f = free
            while f:
                f &= f - 1
                n += 1
            if n < best:
                best = n
                at = i
                mask = free
    if at < 0:
        return 1
    r = at // 9
    c = at % 9
    b = r // 3 * 3 + c // 3
    total = 0
    for v in range(1, 10):
        bit = 1 << v
        if mask & bit:
            cells[at] = v
            rows[r] |= bit
            cols[c] |= bit
            boxes[b] |= bit
            total += solve(cells, rows, cols, boxes)
            rows[r] ^= bit
            cols[c] ^= bit
            boxes[b] ^= bit
            cells[at] = 0
    return total

@native
def count(p: str) -> int:
    cells: list[int] = [0] * 81
    rows: list[int] = [0] * 9
    cols: list[int] = [0] * 9
    boxes: list[int] = [0] * 9
    for i in range(81):
        v = ord(p[i]) - 48
        if v > 0:
            cells[i] = v
            rows[i // 9] |= 1 << v
            cols[i % 9] |= 1 << v
            boxes[i // 27 * 3 + i % 9 // 3] |= 1 << v
    return solve(cells, rows, cols, boxes)
P = '530070000600195000098000060000000003400800001700020006060000200000019005000000000'

@native
def run():
    return count(P)
