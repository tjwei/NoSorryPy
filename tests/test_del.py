"""`del x`, and when objects go away: at the same moment and in the same order as in Python, also if Python takes over in the middle.

python tests/test_del.py"""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = '''
LOG = []
class Gone:
    def __init__(self, n):
        self.n = n
    def __del__(self):
        LOG.append(self.n)
@native
def c1(k: int) -> int:
    k1: object = Gone(1)
    for i in range(3):
        k3 = [Gone(10+i), k1]
        k2 = Gone(20+i)
        LOG.append("i")
    return k
@native
def c2(k: int) -> int:
    k3 = [Gone(10), Gone(11), Gone(12)]
    k3 = [Gone(13), Gone(14)]
    LOG.append("i")
    return k
@native
def c3(k: int) -> int:
    k1: object = Gone(1)
    for i in range(3):
        k3 = [Gone(10+i), k1]
        k1 = Gone(30+i)
        LOG.append("i")
    return k
@native
def c4(k: int) -> int:
    k1: object = Gone(1)
    for k4 in [Gone(2), Gone(3)]:
        k3 = [Gone(4), k1]
    LOG.append("i")
    return k
@native
def c5(k: int) -> int:
    k3 = (Gone(10), Gone(11), Gone(12))
    k3 = (Gone(13), Gone(14), Gone(15))
    LOG.append("i")
    return k
@native
def c6(k: int) -> int:
    d = {1: Gone(10), 2: Gone(11)}
    d = {1: Gone(13), 2: Gone(14)}
    LOG.append("i")
    return k
@native
def c7(k: int) -> int:
    k1: object = Gone(1)
    s = 1
    for i in range(3):
        s = s * 2097152
        k3 = [Gone(s % 99), k1]
        k2 = Gone(20+i)
        LOG.append("i")
    return k
@native
def c8(k: int) -> int:
    k1: object = Gone(1)
    for v4, v5 in [(1, 2), (3, 4611686018427387904), (4, 5)]:
        k3 = [Gone(v5 * k % 99), k1]
        k2 = Gone(20+v4)
        LOG.append("i")
    return k
@native
def c9(k: int) -> int:
    x = (Gone(1), Gone(2)), [Gone(3)], Gone(4)
    y = k * 4611686018427387904
    del x
    LOG.append("i")
    x = (Gone(1), Gone(2)), [Gone(3)], Gone(4)
    return k
@native
def c10(k: int) -> int:
    x = (Gone(1), Gone(2)), [Gone(3)], Gone(4)
    LOG.append("i")
    return k
@native
def two(k: int) -> tuple[object, object]:
    return Gone(k), Gone(k + 1)
@native
def c11(k: int) -> int:
    two(5)
    LOG.append("i")
    two(7)[0]
    a, b = two(9)
    LOG.append(b is a)
    for x, y in [two(11), two(13)]:
        LOG.append("j")
    return k
@native
def use(x: object) -> int:
    LOG.append("use")
    return 1
@native
def usep(x: tuple[object, object]) -> int:
    LOG.append("use")
    return 1
@native
def c12(k: int) -> int:
    x = use(Gone(1)) + use(Gone(2))
    LOG.append("i")
    x = usep((Gone(1), Gone(2))) + use([Gone(3)])
    LOG.append("i")
    x = len([Gone(4)]) + use(Gone(5)) + use(k)
    (Gone(6), Gone(7))
    LOG.append("i")
    y = (Gone(8), Gone(9))[0]
    LOG.append("i")
    if use(Gone(10)):
        LOG.append("j")
    for i in range(use(Gone(11))):
        LOG.append("j")
    while use(Gone(12)) + use(k) > 5:
        k = 4
    return use(Gone(13)) + use(k)
@native
def use2(x: object, y: object) -> int:
    z = Gone(50)
    return 1
@native
def give(x: object, y: object) -> object:
    return x
@native
class N:
    a: object
    n: int
    def __init__(self, a: object, n: int):
        self.a = a
        self.n = n
    def __del__(self):
        LOG.append(100 + self.n)
    def m(self, x: object) -> int:
        return self.n
def py(*a):
    LOG.append("py")
    return a[0]
@native
def c13(k: int) -> int:
    use2(Gone(1), Gone(2))
    LOG.append("i")
    use2(give(Gone(3), Gone(4)), give(Gone(5), Gone(6)))
    LOG.append("i")
    x = N(Gone(7), 7).m(Gone(8)) + use(k)
    LOG.append("i")
    x = N(Gone(9), 8).n + use(k)
    LOG.append("i")
    y = N(Gone(10), 9).a
    LOG.append("i")
    x = len([Gone(11), Gone(12)]) + isinstance(Gone(13), N) + use(k)
    LOG.append("i")
    x = (Gone(14) is y) + (Gone(15) == Gone(16)) + use(k)
    LOG.append("i")
    LOG.append(N(Gone(17), 17).n)
    y = N(Gone(18), 18).a if k else Gone(19)
    LOG.append("i")
    y = Gone(20) and Gone(21)
    LOG.append("i")
    y = Gone(22) or Gone(23)
    LOG.append("i")
    y = py(Gone(24), Gone(25)), py(Gone(26))
    LOG.append("i")
    return N(y, 30).n
@native
def c14(k: int) -> int:
    for i in range(k):
        x = N(Gone(i), i).n * 4611686018427387904 + use2(Gone(9), Gone(8)) * use(Gone(7))
        LOG.append(x)
    return k
@native
class D:
    n: int
    def __init__(self, n: int):
        self.n = n
    def __del__(self):
        LOG.append(self.n)
@native
class H:
    d: D
    def __init__(self, d: D):
        self.d = d
@native
def a1(k: int) -> int:
    h = H(D(1))
    m = k * 4611686018427387904
    LOG.append("a")
    h = H(D(2))
    LOG.append("b")
    return h.d.n + (m > 5)
@native
def a2(k: int) -> int:
    h = H(D(1))
    m = k * 4611686018427387904
    LOG.append("a")
    del h
    LOG.append("b")
    return int(m > 5)
@native
def a3(k: int) -> int:
    s = 0
    for h in [H(D(1)), H(D(2)), H(D(3))]:
        s += int(k * 4611686018427387904 > 5)
        LOG.append("a")
    LOG.append("b")
    return s
@native
def a4(k: int) -> int:
    h = H(D(1))
    x = a1(k)
    LOG.append("c")
    h = H(D(9))
    LOG.append("d")
    return x
@native
def b1(k: int) -> int:
    x = 5
    if k > 1:
        del x
    if k == 3:
        x = 7
    return x + 1
@native
def b2(k: int, p: list[int]) -> int:
    n = 0
    try:
        for i in range(k):
            n += p[i]
            del n
            n = p[i + 1] * 4611686018427387904
    except IndexError:
        return n
    return n
@native
def b3(k: int, p: list[int]) -> int:
    del p
    t = (k, "ab")
    if k:
        p = [k]
    del t, k
    return len(p)
@native
def b4(k: int) -> int:
    x, y = 1, [2]
    s = 0
    while k:
        del (x, y)
        s += k * 4611686018427387904 > 9
        x, y = k, [k]
        k -= 1
    return s + x + y[0]
@native
def b5(k: int) -> int:
    x = 5
    del x
    if k:
        del x
    return 1
@native
def b6(k: int) -> str:
    x = "a" * k
    try:
        y = k * 4611686018427387904
        if k == 2:
            del x
        z = 10 // (k - 2)
        return x + str(y)
    except ZeroDivisionError:
        return x
@native
def b7(k: int) -> int:
    x = [k]
    m = k * 4611686018427387904
    del x
    if k > 4:
        x = [m]
    return len(x)
@native
def g1(k: int) -> Iterator[int]:
    x = k
    yield x
    del x
    if k > 1:
        x = 2
    yield x
@native
def b8(k: int) -> list[object]:
    return list(g1(k))
@native
def b9(k: int) -> int:
    x = None
    del x
    if k:
        x = None
    return x is None
'''
LEFT = {"b5"}                                        # reads a variable that certainly has no value


def go(d, native, exact):
    name = f"m{native:d}{exact:d}"
    m = types.ModuleType(name)
    m.__file__ = os.path.join(d, name + ".py")
    sys.modules[name], g, out = m, m.__dict__, {}
    text = "from __future__ import annotations\nfrom collections.abc import Iterator\n" + (f"from fastpy import native\n__fastpy_exact__ = {exact}\n" if native else "native = lambda x: x\n") + SRC
    with open(m.__file__, "w") as f:
        f.write(text)
    exec(compile(text, m.__file__, "exec"), g)
    for f in [x for x in g if x[0] in "abc" and x[1:].isdigit()]:
        for k in range(7):
            g["LOG"].clear()
            try:
                r = g[f](k, [1, 2, 3]) if "p: list" in SRC.split(f"def {f}(")[1].split(")")[0] else g[f](k)
            except Exception as e:
                r = repr(e)
            out[f, k] = r, list(g["LOG"])
    if native:
        from fastpy import engine
        for i in engine.Unit.of(g).fns.values():
            if exact and bool(i.bad) != (i.name in LEFT):
                out[i.name, "compiled"] = str(i.bad)[-200:]
    return out


def main():
    from fastpy.core import resume
    taken, old = [0], resume.Resume.start

    def counted(self, *args):
        taken[0] += 1
        return old(self, *args)
    resume.Resume.start = counted
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        python = go(d, False, False)
        for exact in (True, False):
            native = go(d, True, exact)
            for k in {**python, **native}:
                a, b = python.get(k), native.get(k)
                if a != b and not (not exact and b and "native int overflow" in str(b[0])):
                    bad += 1
                    print(f"FAILED {k} exact={exact}\n  python {a}\n  native {b}")
    if taken[0] < 10:
        bad += 1
        print("FAILED: Python took over only", taken[0], "times")
    print("test_del: FAILED" if bad else f"test_del: all passed ({len(python)} calls, Python took over {taken[0]} times)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
