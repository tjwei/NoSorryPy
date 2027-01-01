"""base64 with native b85 codecs: 32-bit groups, so every intermediate value fits i64."""
from __future__ import annotations
from base64 import *  # noqa: F401,F403
from base64 import _b85alphabet
from .. import i64, native, nlist, u8


@native
def _enc85(b: bytes, table: bytes, pad: bool):
    out = nlist[u8]()
    n = len(b)
    i = 0
    while i < n:
        w = 0
        for k in range(4):
            w = w * 256 + (b[i + k] if i + k < n else 0)
        d = 85 * 85 * 85 * 85
        keep = 5 if pad or n - i >= 4 else n - i + 1
        for k in range(keep):
            out.append(table[w // d % 85])
            d //= 85
        i += 4
    return bytes(out)


@native
def _dec85(b: bytes, rev: nlist[i64]):
    out = nlist[u8]()
    n = len(b)
    i = 0
    while i < n:
        acc = 0
        for k in range(5):
            c = rev[b[i + k]] if i + k < n else 84
            if c < 0:
                raise ValueError(f"bad base85 character at position {i + k}")
            acc = acc * 85 + c
        if acc > 0xffffffff:
            raise ValueError(f"base85 overflow in hunk starting at byte {i}")
        keep = 4 if n - i >= 5 else n - i - 1
        for k in range(keep):
            out.append((acc >> (24 - 8 * k)) & 255)
        i += 5
    return bytes(out)


_rev85 = nlist[i64]([_b85alphabet.find(bytes([i])) for i in range(256)])


def b85encode(b, pad=False):
    return _enc85(bytes(memoryview(b).tobytes()), bytes(_b85alphabet), bool(pad))


def b85decode(b):
    if isinstance(b, str):
        b = b.encode("ascii")
    return _dec85(bytes(b), _rev85)
