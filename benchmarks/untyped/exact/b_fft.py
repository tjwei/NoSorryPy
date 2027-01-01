from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
import math

@native
def fft(re: list[float], im: list[float], inverse: bool) -> None:
    n = len(re)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            re[i], re[j] = (re[j], re[i])
            im[i], im[j] = (im[j], im[i])
    size = 2
    while size <= n:
        ang = 2 * math.pi / size * (1 if inverse else -1)
        wr = math.cos(ang)
        wi = math.sin(ang)
        half = size // 2
        for start in range(0, n, size):
            cr = 1.0
            ci = 0.0
            for k in range(start, start + half):
                ur = re[k]
                ui = im[k]
                vr = re[k + half] * cr - im[k + half] * ci
                vi = re[k + half] * ci + im[k + half] * cr
                re[k] = ur + vr
                im[k] = ui + vi
                re[k + half] = ur - vr
                im[k + half] = ui - vi
                cr, ci = (cr * wr - ci * wi, cr * wi + ci * wr)
        size *= 2

@native
def bench(n: int) -> float:
    re: list[float] = [float(i * i % 17) for i in range(n)]
    im: list[float] = [0.0] * n
    fft(re, im, False)
    fft(re, im, True)
    s = 0.0
    for i in range(n):
        s += abs(re[i] / n) * (i % 3)
    return s

@native
def run():
    return round(bench(16384), 5)
