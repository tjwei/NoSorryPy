"""Two versions of heapq: the generic one is CPython's (any comparable object);
heappush_i64 / heappop_i64 / heapify_i64 work on nlist[i64]. The generic names
dispatch on the container, so existing code changes only where the heap is created."""
from __future__ import annotations
import heapq as _h
from heapq import *  # noqa: F401,F403
from .. import i64, native, nlist

_I64 = type(nlist[i64]())


@native
def _down(h: nlist[i64], start: i64, pos: i64):
    x = h[pos]
    while pos > start:
        parent = (pos - 1) >> 1
        p = h[parent]
        if x < p:
            h[pos] = p
            pos = parent
        else:
            break
    h[pos] = x


@native
def _up(h: nlist[i64], pos: i64):
    n = len(h)
    start = pos
    x = h[pos]
    c = 2 * pos + 1
    while c < n:
        if c + 1 < n and not h[c] < h[c + 1]:
            c += 1
        h[pos] = h[c]
        pos = c
        c = 2 * pos + 1
    h[pos] = x
    _down(h, start, pos)


@native
def heappush_i64(h: nlist[i64], x: i64):
    h.append(x)
    _down(h, 0, len(h) - 1)


@native
def heappop_i64(h: nlist[i64]) -> i64:
    last = h.pop()
    if len(h) == 0:
        return last
    r = h[0]
    h[0] = last
    _up(h, 0)
    return r


@native
def heapify_i64(h: nlist[i64]):
    for i in reversed(range(len(h) // 2)):
        _up(h, i)


def heappush(h, x):
    return heappush_i64(h, x) if type(h) is _I64 and _I64 is not list else _h.heappush(h, x)


def heappop(h):
    return heappop_i64(h) if type(h) is _I64 and _I64 is not list else _h.heappop(h)


def heapify(h):
    return heapify_i64(h) if type(h) is _I64 and _I64 is not list else _h.heapify(h)
