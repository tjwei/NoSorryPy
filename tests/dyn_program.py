"""Program for test_dyn.py: ordinary Python without any annotation; prints results and tracebacks."""
import math
def fib(n): return n if n<2 else fib(n-1)+fib(n-2)
def f(xs,y=3,*a,k=1,**kw):
    t=0
    for i,x in enumerate(xs):
        if x in (1,2) or x>10 and not k: continue
        t+=x*y
    else: t-=1
    return t,a,kw,[v+t for v in xs if v],f"{t!r:>5}{y}"
class P:
    def __init__(s,x): s.x=x
    def get(s): return s.x
    @property
    def dbl(s): return s.x*2
class Q(P):
    def __init__(s,x): super().__init__(x); s.y=1
    def get(s): return super().get()+s.y
def g(d):
    try:
        return d["a"]
    except KeyError as e:
        r=repr(e)
        try: raise ValueError(r) from e
        except ValueError as z: return str(z),type(z.__cause__)
    finally: d["f"]=1
def h():
    n=0
    def inc():
        nonlocal n; n+=1; return n
    inc(); inc()
    return n
import contextlib
@contextlib.contextmanager
def cm():
    try: yield 5
    except ZeroDivisionError: pass
def w():
    with cm() as c: 1/0
    return c
def s(n):
    r=""
    for i in range(n): r+=str(i)
    return r
def unb(c):
    if c: q=1
    return q
def m(v):
    match v:
        case [a,b]: return a+b
        case {"k":x}: return x
        case str(): return "s"
        case _: return None


def order(log):
    def k(x):
        log.append(x)
        return x
    return [k(1) < k(2) < k(0) < k(9), k(3) if k(0) else k(4), {k(5): k(6)}, (k(7), *[k(8)])]


def swap(a, *, b=2):
    a, b = b, a
    del a
    return b, locals()


class Meter:
    __slots__ = "n", "log"

    def __init__(self):
        self.n, self.log = 0, []

    def __enter__(self):
        self.n += 1
        return self

    def __exit__(self, t, v, tb):
        self.log.append(t and t.__name__)
        return t is LookupError

    def __iadd__(self, k):
        self.n += k
        return self


def use(m, e):
    for i in range(3):
        with m as q:
            q += i
            if i == 1:
                raise e("x")
    return m.n


def loops(n):
    out = []
    for i in range(n):
        for j in range(n):
            if j > i:
                break
            if (i + j) % 2:
                continue
            out.append(i * j)
        else:
            out.append("full")
    while n:
        n -= 1
        if n == 1:
            break
    return out, n


def deep(n):
    return deep(n + 1)


def frames():
    f = sys._getframe()
    return f.f_code.co_name, f.f_back.f_code.co_name, sorted(f.f_locals)


class Counted:
    alive = 0

    def __init__(self):
        Counted.alive += 1

    def __del__(self):
        Counted.alive -= 1


class Slots:
    __slots__ = "v"


def overwrite(o, n):
    """Every value but the last must be gone."""
    for i in range(n):
        o.v = Counted()
        d = {0: o.v}
        d[0] = l = [o.v]
        l[0] = None
    return Counted.alive


def ended(x):
    x()
    if x:
        pass
    y = 1
    return y


import sys, traceback
if __name__ == "__main__":
    log = []
    print(order(log), log, swap(1), swap(1, b=5), loops(4), frames())
    print(f([1, 5, 20, 0], 2, 9, z=1), f([3]), Q(4).get(), Q(4).dbl, g({}), g({"a": 1}), h(), w(), s(12), [m(v) for v in ([1, 2], {"k": 3}, "x", 4)], fib(15))
    print(overwrite(Slots(), 9), overwrite(P(1), 9), Counted.alive)
    seen = []
    ended(lambda: seen.append(sys._getframe(1)))
    print(seen[0].f_lineno - seen[0].f_code.co_firstlineno, seen[0].f_locals["y"])
    x = Meter()
    print(use(x, LookupError), x.log, big := 2 ** 70 + fib(9), -big // 7, 1e300 * 1e10)
    for c in (lambda: unb(0), lambda: f(), lambda: f(5), lambda: fib("x"), lambda: deep(0), lambda: use(Meter(), ValueError), lambda: Q(1).nope, lambda: Q(1, 2), lambda: 1 // 0, lambda: undefined):
        try:
            c()
        except Exception as e:
            traceback.print_exc(limit=-2, file=sys.stdout)
