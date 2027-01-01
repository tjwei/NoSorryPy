"""buffer[T]: what may be passed, errors, layouts, overlap, sums near the limits, diagnostics, @native, hint files, leaks."""
import array
import ctypes
import mmap
import os
import subprocess
import sys
import tempfile
import warnings

import fastpy
from fastpy import buffer, f32, f64, i8, i16, i32, i64, native, u8, u16, u32, u64
from fastpy.core import check, load

try:
    import numpy as np
except ImportError:
    np = None
Bytes = buffer[u8]
SRC = '''
from fastpy import buffer, i8, u8, i16, u16, i32, u32, i64, u64, f32, f64
def add(a: buffer[i64], s: int) -> int:
    for x in a:
        s += x
    return s
def sub(a: buffer[i32], s: int) -> int:
    for i in range(len(a)):
        s -= a[i]
    return s
def two(a: buffer[u32], b: buffer[u32], s: int, t: int) -> int:
    for i in range(len(a)):
        s += a[i] * 3
        t -= b[i]
        s += 1
    return s ^ t
def bytesum(a: buffer[u8]) -> int:
    s = 0
    for i in range(len(a)):
        s += a[i]
    return s
def back(a: buffer[u8], s: int) -> int:
    for i in range(len(a) - 1, -1, -1):
        s = a[i] + s
    return s
def total2(m: buffer[f64, 2]) -> float:
    s = 0.0
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            s += m[i, j]
    return s
def matmul(a: buffer[f64, 2], b: buffer[f64, 2], c: buffer[f64, 2]):
    n, m = a.shape
    for i in range(n):
        for j in range(b.shape[1]):
            s = 0.0
            for k in range(m):
                s += a[i, k] * b[k, j]
            c[i, j] = s
def blur(src: buffer[u8, 3], out: buffer[u8, 3]):
    h, w, c = src.shape
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            for k in range(c):
                out[y, x, k] = (src[y - 1, x, k] + src[y + 1, x, k] + src[y, x - 1, k] + src[y, x + 1, k]) // 4
def shift(a: buffer[u8], b: buffer[u8]):
    for i in range(1, len(a)):
        b[i] = a[i - 1]
def keep(a: buffer[i32]) -> int:
    old, cur = a, a
    s = 0
    for i in range(len(a) - 1):
        old = cur
        cur = a[i:i + 2]
        s = s * 3 + old[0] + cur[1]
    return s
def pick(a: buffer[f32], b: buffer[f32], c: bool) -> float:
    x = a if c else b
    x[0] = 0.1
    return x[0]
def count(a: buffer[bool]) -> int:
    n = 0
    for x in a:
        if x:
            n += 1
    return n
def items(a: buffer[i16]) -> list[int]:
    return [x * 2 for x in a if x > 0]
def scaled(a: buffer[i16], k: float) -> list[float]:
    return [x * k for x in a]
def edge(a: buffer[u8], b: buffer[i8], v: int):
    a[0] = (v & 255) + 1
    b[0] = (v & 255) - 129
def column(m: buffer[i32, 2], j: int) -> int:
    s = 0
    for i in range(m.shape[0]):
        s += m[i, j - 1]
    return s
def maybe(a: buffer[u8], c: bool) -> int:
    if c:
        b = a[1:]
    return len(b)
'''
passed = 0


def eq(got, want, what=""):
    global passed
    assert got == want and type(got) is type(want), f"{what}: {got!r} instead of {want!r}"
    passed += 1


def fails(exc, text, f, *a):
    global passed
    try:
        r = f(*a)
    except exc as e:
        assert text in str(e), f"message {str(e)!r} lacks {text!r}"
        passed += 1
        return
    raise AssertionError(f"{f.__name__}{a} returned {r!r}")


def pipeline(backend, **kw):
    m = load(SRC, "<buffers>", backend, **kw)[0]
    A = array.array
    top = 2**63 - 1
    # sums: the version without overflow checks may only run where nothing can overflow
    for xs, s in (([1, 2, 3], 5), ([2**62, 2**62], 0), ([2**62, 2**62 - 1], 0), ([-2**62, -2**62], 0), ([-2**62, -2**62, -1], 0), ([2**62, 2**62, -2**62], 0), ([1], top), ([1], top - 1), ([-1], -top - 1)):
        t, over = s, False
        for x in xs:
            t += x
            over |= not -2**63 <= t <= top
        fails(OverflowError, "overflow", m.add, A("q", xs), s) if over else eq(m.add(A("q", xs), s), t, "add")
    for s in (0, top, -top - 1, top - 5, -2**62, -2**62 - 1, 2**62, 2**62 + 1):
        xs = [7, -3, 2**31 - 1, -2**31, 9] * 20
        t, over = s, False
        for x in xs:
            t -= x
            over |= not -2**63 <= t <= top
        fails(OverflowError, "overflow", m.sub, A("i", xs), s) if over else eq(m.sub(A("i", xs), s), t, "sub")
        ys = [5, 2**32 - 1, 0, 77] * 25
        a = b = s
        over = False
        for y in ys:
            a += y * 3
            over |= a > top
            b -= y
            a += 1
            over |= a > top or b < -2**63
        fails(OverflowError, "overflow", m.two, A("I", ys), A("I", ys), s, s) if over else eq(m.two(A("I", ys), A("I", ys), s, s), a ^ b, "two")
    eq(m.bytesum(bytes(range(256)) * 300), 255 * 128 * 300)
    eq(m.bytesum(b""), 0)
    eq(m.back(b"\x01\xff", top - 256), top)
    fails(OverflowError, "overflow", m.back, b"\x01\xff", top - 255)
    # what may be passed
    data = bytes(range(1, 11))
    for x in (data, bytearray(data), memoryview(data), A("B", data), (ctypes.c_ubyte * 10)(*data), memoryview(bytes(10)).cast("b").cast("B")):
        eq(m.bytesum(x), sum(bytes(x)), type(x).__name__)
    with mmap.mmap(-1, 4096) as mm:
        mm[:3] = b"abc"
        eq(m.bytesum(mm), sum(b"abc"))
    eq(m.bytesum(memoryview(data)[::-3]), sum(data[::-3]))
    eq(m.bytesum(memoryview(data)[7:2]), 0)
    for x in ("text", [1, 2], None, 5):
        fails(TypeError, "must be a buffer of u8, not", m.bytesum, x)
    for x, text in ((A("b", [1]), "format 'b'"), (A("H", [1]), "2 bytes"), (memoryview(b"ab").cast("c"), "format 'c'"), (A("f", [1]), "format 'f'")):
        fails(TypeError, text, m.bytesum, x)
    fails(ValueError, "must have 1 dimension, not 2", m.bytesum, memoryview(bytes(4)).cast("B", (2, 2)))
    fails(TypeError, "", m.bytesum, (ctypes.c_uint.__ctype_be__ * 2)())
    fails(TypeError, "2 positional arguments but 1 was given", m.shift, data)
    # writing
    b = bytearray(b"abcdef")
    m.shift(b, b)                                    # each item is copied from the one just written
    eq(bytes(b), b"aaaaaa")
    b = bytearray(b"abcdef" * 20)
    m.shift(memoryview(b)[1:], memoryview(b)[:-1])   # overlap that moves the other way
    r = bytearray(b"abcdef" * 20)
    for i in range(1, len(r) - 1):
        r[i] = r[i]
    eq(b, r)
    c = bytearray(6)
    m.shift(b"abcdef", c)
    eq(bytes(c), b"\0abcde")
    c.append(1)                                      # no longer held
    fails(TypeError, "argument 'b' is changed by the function, but this 'bytes' is read-only", m.shift, b"ab", b"ab")
    fails(TypeError, "read-only", m.shift, b"ab", memoryview(bytearray(2)).toreadonly())
    fails(IndexError, "buffer index out of range", m.shift, b"abc", bytearray(2))
    m.shift(data, bytearray(10))
    eq(m.keep(A("i", [1, 2, 3, 4])), (((1 + 2) * 3) + 1 + 3) * 3 + 2 + 4)
    x, y = A("f", [1, 2]), A("f", [3, 4])
    eq(m.pick(x, y, False), A("f", [.1])[0])
    eq((x[0], y[0]), (1.0, A("f", [.1])[0]))
    fails(TypeError, "'a' is changed", m.pick, memoryview(x).toreadonly(), y, False)
    eq(m.count(memoryview(b"\0\1\1\0\1").cast("?")), 3)
    eq(m.items(A("h", [3, -1, 5])), [6, 10])
    eq(m.scaled(A("h", [3, -1]), .5), [1.5, -.5])
    eq(m.maybe(b"abc", True), 2)
    fails(UnboundLocalError, "'b'", m.maybe, b"abc", False)
    p, q = bytearray(1), A("b", [0])
    m.edge(p, q, 254)
    eq((p[0], q[0]), (255, 125))
    fails(ValueError, "does not fit u8", m.edge, p, q, 255)
    fails(ValueError, "does not fit i8", m.edge, p, q, 0)
    eq(p[0], 1)
    v = memoryview(A("i", range(12))).cast("B").cast("i", (3, 4))
    eq([m.column(v, j) for j in (1, 4, 0, -3)], [12, 21, 21, 12])
    fails(IndexError, "", m.column, v, 5)
    fails(IndexError, "", m.column, v, -4)
    # the whole layout matters, not the order in memory
    v = memoryview(A("d", range(12))).cast("B").cast("d", (3, 4))
    eq(m.total2(v), 66.0)
    if np:
        r = np.random.default_rng(1)
        a, b2, c = r.random((7, 5)), r.random((5, 6)), np.zeros((7, 6))
        for f, g, h in ((a, b2, c), (np.asfortranarray(a), b2, c), (a[::-1], b2[:, ::-1], c), (a[::2, 1:3], b2[1:3, ::3], np.zeros((8, 4))[::2, ::2])):
            m.matmul(f, g, h)
            want = [[sum(f[i, k] * g[k, j] for k in range(f.shape[1])) for j in range(g.shape[1])] for i in range(f.shape[0])]
            assert np.allclose(h, want, rtol=1e-14), "matmul"
            passed_()
        img = r.integers(0, 256, (12, 15, 3), np.uint8)
        for s in (img, img[::-1, ::2], img.transpose(1, 0, 2), img[:, :, :1]):
            out, z = np.zeros(s.shape, np.uint8), s.astype(int)
            m.blur(s, out)
            want = np.zeros(s.shape, np.uint8)
            want[1:-1, 1:-1] = (z[:-2, 1:-1] + z[2:, 1:-1] + z[1:-1, :-2] + z[1:-1, 2:]) // 4
            assert (out == want).all(), "blur"
            passed_()
        ro = np.zeros(4, np.uint8)
        ro.flags.writeable = False
        eq(m.bytesum(ro), 0)
        fails(TypeError, "read-only", m.shift, ro, ro)
        eq(m.bytesum(np.broadcast_to(np.uint8(3), 100)), 300)
        odd = np.frombuffer(bytes(range(1, 14)), "<i4", 3, offset=1)     # not aligned
        eq(m.sub(odd, 0), -int(odd.sum(dtype=np.int64)), "unaligned")
        many = np.frombuffer(bytes(4001), "<i4", 1000, offset=1)
        eq(m.sub(many, 5), 5, "unaligned")
        rec = np.zeros(5, [("a", "u1"), ("b", "<i4")])
        rec["b"] = range(5)
        fails(ValueError, "not a multiple", m.sub, rec["b"], 0)
        for bad in (np.zeros(3, ">i4"), np.zeros(3, "e"), np.zeros(3, complex), np.array([None])):
            fails(TypeError, "format", m.sub, bad, 0)
        fails(ValueError, "must have 1 dimension, not 0", m.bytesum, np.array(3, np.uint8))
        eq(m.total2(np.zeros((0, 5))), 0.0)


def passed_():
    global passed
    passed += 1


def diagnostics():
    head = "from fastpy import buffer, u8, f64\nimport fastpy as fp\nP = buffer[u8]\n"
    for body, code, text in (
            ("def f(a: buffer[str]): pass", "unsupported", "not a buffer type"), ("def f(a: buffer[u8, 5]): pass", "unsupported", "not a buffer type"),
            ("def f(a: P) -> P: return a", "unsupported", "cannot be returned"), ("def f(a: list[P]): pass", "unsupported", "cannot hold buffers"),
            ("def f(a: P): b = [a]", "unsupported", "cannot hold buffers"), ("def f(a: P):\n    if a: pass", "type", "no truth value"),
            ("def f(a: P): a[0] = 1.5", "type", "expected int, got float"), ("def f(a: P): a[1:2] = 3", "unsupported", "needs 1 index"),
            ("def f(a: buffer[u8, 2]) -> int: return a[0]", "unsupported", "needs 2 indices"), ("def f(a: buffer[u8, 2]) -> int: return a.shape[2]", "type", "from 0 to 1"),
            ("def f(a: buffer[u8, 2]): n, m, k = a.shape", "type", "2 items"), ("def f(a: buffer[u8, 2]):\n    for r in a: pass", "type", "cannot iterate"),
            ("def f(a: P): a += a", "unsupported", "buffers is not supported"), ("def f(a: P) -> int: return a[::2][0]", "unsupported", "step"),
            ("def f(a: P): g(a)\ndef g(a: buffer[f64]): pass", "type", "is buffer[f64], got buffer[u8]"), ("def f(a: P) -> bool: return a == a", "unsupported", "cannot compare"),
            ("def f(a: P, n: int = 'x'): pass", "type", "is int, not str"), ("def f(a: P, n: int = 1.5): pass", "type", "is int, not float"),
            ("def f(a: P): a.sort()", "unsupported", "method 'sort' of buffer[u8]")):
        ds = check(head + body)
        assert any(d.code == code and text in d.message for d in ds), (body, list(map(str, ds)))
        passed_()
    eq(check(head + "def f(a: fp.buffer[fp.i32, 2], b: fp.i64 = -3) -> int: return a[0, b]\ndef g(a: fp.buffer[fp.i32, 2]) -> int: return f(a)"), [])


@native
def inc(a: Bytes, by: int = 1, at: int = 0) -> int:
    """Adds."""
    a[at] += by
    return twice(a[at:])


@native
def twice(a: Bytes) -> int:
    return a[0] * 2


@native
def asm(a: buffer[u8]):
    return a.hex()


def decorator():
    b = bytearray(3)
    eq((inc(b), inc(b, 5), inc(b, at=2), inc(by=3, a=b)), (2, 12, 2, 18))
    eq(b, bytearray(b"\x09\0\1"))
    eq((inc.__name__, inc.__doc__), ("inc", "Adds."))
    fails(TypeError, "missing 1 required positional argument: 'a'", inc)
    fails(TypeError, "unexpected keyword argument 'z'", lambda: inc(b, z=1))
    eq(inc(memoryview(b)[::2]), 20)
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        eq(asm(b"\1"), "01")
        assert len(w) == 1 and "asm stays interpreted" in str(w[0].message) and "method 'hex'" in str(w[0].message), [str(x.message) for x in w]
    try:
        inc(b, at=9)
    except IndexError as e:
        t = e.__traceback__
        while t.tb_next:
            t = t.tb_next
        eq((t.tb_frame.f_code.co_name, t.tb_lineno), ("inc", inc.__wrapped__.__code__.co_firstlineno + 3))
    for t in (i8, u8, i16, u16, i32, u32, i64, u64, f32, f64, int, float, bool):
        buffer[t], buffer[t, 2]
    for t in (str, (u8, 0), (u8, 9), 5):
        fails(TypeError, "not a buffer type", buffer.__class_getitem__, t)


def elsewhere():
    """A hint file, a module with string annotations, plain Python."""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + "/hints")
        w = lambda n, s: open(os.path.join(d, n), "w").write(s)
        w("kern.py", "def dot(a, b):\n    s = 0\n    for i in range(len(a)):\n        s += a[i] * b[i]\n    return s\n")
        w("hints/kern.pyi", "from fastpy import buffer, i32, u8\ndef dot(a: buffer[i32], b: buffer[u8]) -> int: ...\n")
        w("late.py", "from __future__ import annotations\nfrom fastpy import native, buffer as B, u8\n@native\ndef first(a: B[u8]) -> int:\n    return a[0]\n")
        w("prog.py", "import array, kern, late, sys\nx = array.array('i', range(100)), bytes(range(100))\nprint(kern.dot(*x), late.first(b'a'), hasattr(kern.dot, 'native'), hasattr(late.first, 'native'))\n")
        env = {**os.environ, "PYTHONPATH": os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "FASTPY_HINTS": d + "/hints", "FASTPY_CACHE": d + "/cache"}
        go = lambda *a, **k: subprocess.run([sys.executable, *a, "prog.py"], cwd=d, env={**env, **k}, capture_output=True, text=True)
        r = go("-m", "fastpy.core", "run")
        eq(r.stdout, "328350 97 True True\n", r.stderr)
        r = go(FASTPY_MODE="off")
        eq(r.stdout, "328350 97 False False\n", r.stderr)


def leaks():
    m = load(SRC, "<buffers>", "llvm")[0]
    b, ro = bytearray(4000), bytes(10)
    before = sys.getrefcount(b), sys.getrefcount(ro)
    import resource
    base = 0
    for k in range(60000):
        m.bytesum(ro)
        for a in ((ro, ro), (ro, b), (memoryview(b)[::7], b), ("x", b), (b, None)):
            try:
                m.shift(*a)
            except TypeError:
                pass
        if k == 20000:
            base = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    a = None
    eq((sys.getrefcount(b), sys.getrefcount(ro)), before, "references")
    b.append(1)
    grown = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - base
    assert grown < 1500, f"memory grew by {grown} KB"


if __name__ == "__main__":
    pipeline("llvm")
    pipeline("llvm", cpu="native")
    pipeline("llvm", opt=0)
    pipeline("c")
    diagnostics()
    decorator()
    elsewhere()
    leaks()
    print(f"test_buffers: {passed} checks ok{'' if np else ' (without NumPy)'}")
