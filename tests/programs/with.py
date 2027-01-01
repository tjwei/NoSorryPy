__fastpy_exact__ = True
from fastpy import native
import sys, contextlib, io, tempfile, os
log = []
class C:
    def __init__(self, n, eat=False, bad=None): self.n, self.eat, self.bad = n, eat, bad
    def __enter__(self):
        log.append(("in", self.n))
        if self.bad == "in": raise KeyError(self.n)
        return self.n
    def __exit__(self, t, e, tb):
        log.append(("out", self.n, t and t.__name__, repr(e), tb and tb.tb_lineno and True, sys.exc_info()[0] and 1))
        if self.bad == "out": raise ValueError(self.n)
        return self.eat
class No: pass
class Half:
    def __enter__(self): return 1

@native
def w1(a: object, k: int, big: int) -> int:
    s = 0
    for i in range(4):
        with C(i) as x, C(x * 10 + i, k == 1) as y:
            s += i + y
            if k == 0 and i == 2: return s
            if k == 1 and i == 1: raise RuntimeError("one")
            if k == 2 and i == 1: break
            if k == 3 and i == 1: continue
            if k == 4: s = s * big
            if k == 5: a[7]
            log.append(s)
        s += 1000
    return s

@native
def w2(o: object, xs: list[object]) -> object:
    try:
        with o as (a, b):
            xs.append(a)
            xs.append(b)
        with o:
            xs.append(1)
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        xs.append(type(e).__name__ + str(e))
    finally:
        xs.append("fin")
    return xs

@native
def w3(p: str, n: int) -> int:
    with open(p, "w") as f:
        for i in range(n):
            f.write("%d\n" % i)
            print(i, file=f)
    t = 0
    with open(p) as f:
        for line in f:
            t += len(line)
    with open(p) as f: rows = [int(a) * int(b) for a, b in zip(f, f)]
    for r in rows: t = t * 3 + r
    return t

@native
def w4(n: int, big: int) -> object:
    out = []
    t = 1
    with contextlib.redirect_stdout(io.StringIO()) as f:
        with contextlib.suppress(ZeroDivisionError):
            for i in range(n):
                print(i, t)
                t = t * big
                if i == 5: t // (i - 5)
                out.append(t)
        print("end")
    return f.getvalue(), out, t

@native
def w5(x: int | None) -> int:
    if x is None: return 0
    with C(1): x = None
    return -1 if x is None else x

def show(f, *a):
    log.clear()
    try: r = f(*a)
    except Exception as e: r = type(e).__name__, str(e)
    print(f.__name__, repr(r), log)
for k in range(7):
    for b in (3, 2**40): show(w1, [1], k, b)
for o in (C((1, 2)), C((1, 2), True), C(5), C(5, True), C((1, 2), True, "in"), C((1, 2), False, "out"), No(), Half(), 5): show(w2, o, [])
p = tempfile.mktemp()
for n in (0, 9, 60): show(w3, p, n)
show(w3, "/nonexistent/x", 3)
for b in (2, 2**20): show(w4, 9, b); show(w4, 3, b)
show(w5, 3); show(w5, None)
os.path.exists(p) and os.remove(p)
