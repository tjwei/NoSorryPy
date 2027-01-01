"""Loops over memory: plain Python, NumPy where it has a way to say it, buffer[T], C (gcc -O2 and -O3 -march=native).  python buffer_bench.py"""
import array
import ctypes
import os
import subprocess
import sys
import tempfile
import time

import numpy as np

from fastpy import buffer, f32, f64, i32, native, u8, u32

SRC = """
#include <stdint.h>
typedef int64_t I; typedef uint8_t u8; typedef int32_t i32; typedef uint32_t u32; typedef float f32; typedef double f64;
I bytesum(u8*a,I n){ I s=0; for(I i=0;i<n;i++) s+=a[i]; return s; }
I dot_index(i32*ix,i32*v,u8*m,I n){ I s=0; for(I i=0;i<n;i++) s+=(I)m[ix[i]]*v[i]; return s; }
I crc(u8*d,I n,u32*t){ u32 c=~0u; for(I i=0;i<n;i++) c=t[(c^d[i])&255]^(c>>8); return c^~0u; }
void gray(u8*p,u8*o,I h,I w){ for(I y=0;y<h;y++) for(I x=0;x<w;x++){ u8*q=p+(y*w+x)*3; o[y*w+x]=(q[0]*299+q[1]*587+q[2]*114)/1000; } }
void blur(f32*a,f32*o,I h,I w){ for(I y=1;y<h-1;y++) for(I x=1;x<w-1;x++) o[y*w+x]=((f64)a[(y-1)*w+x]+a[(y+1)*w+x]+a[y*w+x-1]+a[y*w+x+1])*0.25; }
void matmul(f64*a,f64*b,f64*c,I n){ for(I i=0;i<n;i++) for(I j=0;j<n;j++){ f64 s=0; for(I k=0;k<n;k++) s+=a[i*n+k]*b[k*n+j]; c[i*n+j]=s; } }
f64 pairs(f64*p,I n){ f64 best=1e300; for(I i=0;i<n;i++) for(I j=i+1;j<n;j++){ f64 x=p[i*2]-p[j*2],y=p[i*2+1]-p[j*2+1],d=x*x+y*y; if(d<best) best=d; } return best; }
void hist(u8*a,I n,i32*h){ for(I i=0;i<n;i++) h[a[i]]++; }
void dither(f32*a,I h,I w){ for(I y=0;y<h-1;y++) for(I x=1;x<w-1;x++){ f64 o=a[y*w+x],v=o>127.5?255.:0.,e=o-v; a[y*w+x]=v; a[y*w+x+1]+=e*0.4375; a[(y+1)*w+x-1]+=e*0.1875; a[(y+1)*w+x]+=e*0.3125; a[(y+1)*w+x+1]+=e*0.0625; } }
"""


def bytesum(a: buffer[u8]) -> int:
    s = 0
    for x in a:
        s += x
    return s


def dot_index(ix: buffer[i32], v: buffer[i32], m: buffer[u8]) -> int:
    s = 0
    for i in range(len(ix)):
        s += m[ix[i]] * v[i]
    return s


def crc(d: buffer[u8], t: buffer[u32]) -> int:
    c = 0xffffffff
    for b in d:
        c = t[(c ^ b) & 255] ^ (c >> 8)
    return c ^ 0xffffffff


def gray(p: buffer[u8, 3], o: buffer[u8, 2]):
    h, w = o.shape
    for y in range(h):
        for x in range(w):
            o[y, x] = (p[y, x, 0] * 299 + p[y, x, 1] * 587 + p[y, x, 2] * 114) // 1000


def blur(a: buffer[f32, 2], o: buffer[f32, 2]):
    h, w = a.shape
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            o[y, x] = (a[y - 1, x] + a[y + 1, x] + a[y, x - 1] + a[y, x + 1]) * 0.25


def matmul(a: buffer[f64, 2], b: buffer[f64, 2], c: buffer[f64, 2]):
    n = len(a)
    for i in range(n):
        for j in range(n):
            s = 0.0
            for k in range(n):
                s += a[i, k] * b[k, j]
            c[i, j] = s


def pairs(p: buffer[f64, 2]) -> float:
    best = 1e300
    for i in range(len(p)):
        for j in range(i + 1, len(p)):
            x = p[i, 0] - p[j, 0]
            y = p[i, 1] - p[j, 1]
            d = x * x + y * y
            if d < best:
                best = d
    return best


def hist(a: buffer[u8], h: buffer[i32]):
    for x in a:
        h[x] += 1


def dither(a: buffer[f32, 2]):
    h, w = a.shape
    for y in range(h - 1):
        for x in range(1, w - 1):
            old = a[y, x]
            new = 255.0 if old > 127.5 else 0.0
            e = old - new
            a[y, x] = new
            a[y, x + 1] += e * 0.4375
            a[y + 1, x - 1] += e * 0.1875
            a[y + 1, x] += e * 0.3125
            a[y + 1, x + 1] += e * 0.0625


def best(f, reset, budget=.25):
    t = 9e9
    end = time.perf_counter() + budget
    n = 0
    while n < 3 or time.perf_counter() < end:
        reset()
        s = time.perf_counter()
        f()
        t = min(t, time.perf_counter() - s)
        n += 1
        if t > 1:
            break
    return t


def libs():
    d = tempfile.mkdtemp()
    out = []
    for k, o in enumerate((["-O2"], ["-O3", "-march=native"])):
        subprocess.run(["gcc", *o, "-shared", "-fPIC", "-ffp-contract=off", "-xc", "-", "-o", f"{d}/{k}.so"], input=SRC.encode(), check=True)
        lib = ctypes.CDLL(f"{d}/{k}.so")
        lib.pairs.restype = ctypes.c_double
        for f in ("bytesum", "dot_index", "crc"):
            getattr(lib, f).restype = ctypes.c_int64
        out.append(lib)
    return out


def main():
    r = np.random.default_rng(1)
    n = 200_000
    raw = r.integers(0, 256, n, np.uint8)
    data = raw.tobytes()
    ix, v = array.array("i", r.integers(0, 65536, n).tolist()), array.array("i", r.integers(0, 50, n).tolist())
    model = r.integers(0, 256, 65536, np.uint8).tobytes()
    table = array.array("I", [0] * 256)
    for i in range(256):
        c = i
        for _ in range(8):
            c = c >> 1 ^ (0xEDB88320 if c & 1 else 0)
        table[i] = c
    img, g = r.integers(0, 256, (240, 320, 3), np.uint8), np.zeros((240, 320), np.uint8)
    fa, fo = r.random((300, 400), np.float32) * 255, np.zeros((300, 400), np.float32)
    a, b, c = r.random((120, 120)), r.random((120, 120)), np.zeros((120, 120))
    p = r.random((800, 2))
    h = array.array("i", [0] * 256)
    fd = fa.copy()

    def zero():
        h[:] = array.array("i", [0] * 256)

    def fresh():
        fd[:] = fa
    nix, nv, nm = np.frombuffer(ix, "i4"), np.frombuffer(v, "i4"), np.frombuffer(model, "u1")

    def np_blur():
        fo[1:-1, 1:-1] = (fa[:-2, 1:-1].astype(float) + fa[2:, 1:-1] + fa[1:-1, :-2] + fa[1:-1, 2:]) * .25
    jobs = [(bytesum, (data,), lambda: int(raw.sum(dtype=np.int64)), (data, n)), (dot_index, (ix, v, model), lambda: int((nm[nix].astype(np.int64) * nv).sum()), (nix, nv, model, n)),
            (crc, (data, table), None, (data, n, np.frombuffer(table, "u4"))), (gray, (img, g), lambda: (img.astype(np.int32) @ [299, 587, 114] // 1000).astype(np.uint8), (img, g, 240, 320)),
            (blur, (fa, fo), np_blur, (fa, fo, 300, 400)), (matmul, (a, b, c), lambda: np.matmul(a, b, c), (a, b, c, 120)), (pairs, (p,), None, (p, 800)),
            (hist, (data, h), lambda: np.bincount(raw, minlength=256), (data, n, np.frombuffer(h, "i4"))), (dither, (fd,), None, (fd, 300, 400))]
    lib = libs()
    conv = lambda x: ctypes.c_int64(x) if isinstance(x, int) else x.ctypes.data_as(ctypes.c_void_p) if isinstance(x, np.ndarray) else x
    print(f"{'':10} {'Python':>10} {'NumPy':>9} {'buffer':>9} {'C -O2':>9} {'C -O3 n':>9}   Python/buffer  buffer/best C")
    ratios = []
    for f, args, viaw, cargs in jobs:
        reset = zero if f is hist else fresh if f is dither else lambda: None
        fast = native(f)
        reset()
        view = [memoryview(x) if isinstance(x, np.ndarray) else x for x in args]
        want = f(*view), [bytes(x) for x in view]
        reset()
        got = fast(*args), [bytes(x) for x in view]
        assert got == want, f.__name__
        cs = []
        for w in lib:
            call = [conv(x) for x in cargs]
            fn = getattr(w, f.__name__)
            reset()
            q = fn(*call)
            assert [bytes(x) for x in view] == want[1] and (want[0] is None or q == want[0]), (f.__name__, "C", q, want[0])
            cs.append(best(lambda: fn(*call), reset))
        py, nt = best(lambda: f(*view), reset), best(lambda: fast(*args), reset)
        nu = best(viaw, reset) if viaw else None
        ratios.append((py / nt, nt / min(cs)))
        ms = lambda t: f"{t * 1e3:9.3f}" if t else "        -"
        print(f"{f.__name__:10} {ms(py):>10} {ms(nu)} {ms(nt)} {ms(cs[0])} {ms(cs[1])}   {py / nt:10.0f}x {nt / min(cs):13.2f}")
    prod = lambda xs: np.exp(np.mean(np.log(xs)))
    print(f"geometric mean: {prod([x for x, _ in ratios]):.0f}x faster than Python, {prod([x for _, x in ratios]):.2f} times the time of C (milliseconds above)")


if __name__ == "__main__":
    main()
