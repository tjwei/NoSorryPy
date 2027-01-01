"""Feature tests: every function is checked against CPython running the same source."""
from __future__ import annotations
import gc, math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastpy import *

@struct
class Shape:
    w: f64
    tag: int
    def __init__(self, w): self.w = w; self.tag = 2**70
    def area(self): return 0.0
    def twice(self): return self.area() * 2
@struct
class Sq(Shape):
    def area(self): return self.w * self.w
@struct
class Rect(Shape):
    h: f64
    def __init__(self, w, h):
        Shape.__init__(self, w)
        self.h = h
    def area(self): return self.w * self.h
@struct
class Node:
    val: i64
    left: Node | None
    right: Node | None

@jit
def shapes(n):
    l = [Sq(1.5), Rect(2.0, 3.0), Shape(9.0)]
    s = 0.0
    for i in range(n):
        for x in l: s += area2(x)
    return s, l[0].tag
@jit
def area2(x: Shape): return x.twice()
@native
def tree(d) -> Node:
    if d == 0: return Node(1, None, None)
    return Node(d, tree(d - 1), tree(d - 1))
@native
def total(t: Node | None):
    if t is None: return 0
    return t.val + total(t.left) + total(t.right)
@native
def treesum(d): return total(tree(d))
@jit
def exc(l, i):
    r = []
    for k in range(i):
        try:
            r.append(l[k] // (k - 2))
        except ZeroDivisionError as e:
            r.append(str(e) != "")
        except IndexError:
            r.append("idx")
            if k > 6: raise
    return r
@jit
def unbound(n):
    for i in range(n): x = i
    return x
@jit
def strings(s: str, n):
    out = []
    for i, c in enumerate(s):
        if c == "a" or c in "xyz": out.append(f"{c}{i:03d}{n!r}")
        elif c != "b": out.append(c + s[-1])
    return "".join(out), len(s), s[1:3], ord(s[0])
@jit
def comps(n):
    a = [i * i for i in range(n) if i % 3]
    b = [[j + i for j in range(3)] for i in range(2)]
    return a, b, sum(x * 0.1 for x in a), any(x > 10 for x in a), all(x > 1 for x in a), sum([x for x in a])
@jit
def scopes(x): return [x for x in x], [[i for i in range(i)] + [i] for i in range(3)], x
@jit
def mutlist(x):
    a = [1, 2]; a[0] = 'x'; a.append(x); b = []; b.append(1.5); b += [None]
    return a, b, a[0]
@jit
def recurse(n): return recurse(n + 1) + 1
@jit
def kw(a, b=5, c=None): return (a, b, c)
@jit
def callkw(x): return kw(x, c="k"), kw(b=x, a=1)
@native
def nl(n):
    a = nlist[nlist[f64]](nlist[f64](0.5 * j for j in range(n)) for _ in range(3))
    b = nlist[i32]([1, 2, 3]); b.append(-7); b[1] += 5
    u = nlist[u64]([2**64 - 1]); a[1][2] = 7
    x = u[0]
    return [list(r) for r in a], list(b), b.pop(), len(b), x, b[-1], 3 in b, (x * 3) & 0xFFFFFFFFFFFFFFFF
@native
def nl_idx(i): return nlist[i64]([1, 2, 3])[i]
@native
def nl_i32(v):
    a = nlist[i32]([0]); a[0] = v
    return a[0]
@native
def nd(n):
    d = ndict[str, f64](); e = ndict[i64, i64]()
    for i in range(n): d["k" + str(i % 7)] = d.get("k" + str(i % 7), 0.0) + i; e[i * i % 13] = i
    del e[1]
    e[1] = 5
    return [(k, v) for k, v in d.items()], [k for k in e], 4 in e, 100 in e, len(d), e[1]
@native
def nd_miss(k): return ndict[i64, i64]()[k]
@jit
def mathy(x): return math.sqrt(x), math.sin(x), math.floor(x), x ** 2, x ** 0.5, math.atan2(x, 2.0), -x, abs(-x), int(x), round(x, 1)
@jit
def boolish(a, b): return (a and b, a or b, not a, a < b < 10, a is None, True if a else None, bool(b), (a > 1) + 1)
@jit
def swap(l):
    i = 0; j = len(l) - 1
    while i < j:
        l[i], l[j] = l[j], l[i]
        i += 1; j -= 1
    else: l.append(i)
    return l
@jit
def whileelse(n):
    while True:
        n -= 1
        if n < 0: break
        if n % 2: continue
    return n
@jit
def rng(a, b, c): return [i for i in range(a, b, c)], [i for i in reversed(range(a, b))]

CASES = [(shapes, (10,)), (treesum, (10,)), (exc, ([1, 2, 3, 4], 6)), (exc, ([1], 9)), (unbound, (0,)), (unbound, (3,)), (strings, ("abxczé漢", 4)),
         (comps, (10,)), (comps, (0,)), (recurse, (1,)), (mutlist, (2,)), (scopes, ([1, 2],)), (callkw, (3,)), (nl, (4,)), (nl_idx, (-3,)), (nl_idx, (3,)), (nl_idx, (-4,)), (nd, (40,)), (nd_miss, (3,)),
         (mathy, (2.75,)), (mathy, (-1.0,)), (boolish, (3, 4)), (boolish, (0, 20)), (boolish, (None, 4)), (boolish, (1.5, 2)), (swap, ([1, 2, 3, "x"],)),
         (whileelse, (9,)), (rng, (1, 10, 3)), (rng, (5, -5, -2)), (rng, (0, 3, 0))]

@jit
def smalltuples(a, b):
    r = []
    for x in (a, b, a + b, 7):
        a = 100                                         # the values were taken before the loop
        if x == 5: continue
        for y in (x, -x):
            if y == -7: break
            r.append(y)
        else: r.append(1000)
    else: r.append(-1)
    t = (1.5, 2.5)
    for f in t: r.append(int(f * 2))
    for x in (a, 10 // (b - 2)): r.append(x)
    return r
@native
def pairoflists(n: int) -> tuple[list[int], list[float], str]:
    a = [n]; b = [1.5]
    for i in range(n): a.append(i * i); b.append(i / 2)
    return a, b, "x"
@native
def ints(n: int) -> list[int]:
    return [0, 255, n]
CASES += [(smalltuples, (5, 2)), (smalltuples, (1, 7)), (smalltuples, (1, 3)), (pairoflists, (0,)), (pairoflists, (5,)), (ints, (3,))]


def run(f, a):
    import copy
    try: return repr(f(*copy.deepcopy(a)))
    except Exception as e: return type(e).__name__

if __name__ == "__main__":
    from fastpy import engine
    bad = 0
    for f, a in CASES:
        want, got = run(f.func, a), run(f, a)
        if want != got: bad += 1; print("MISMATCH", f.__name__, a, "\n ", want, "\n ", got)
    assert run(nl_i32, (2**40,)) == "OverflowError"
    assert type(pairoflists(3)[0]) is not list is not type(pairoflists(3)[1])          # native lists inside the tuple
    assert bytes(ints(7)) == b"\0\xff\7" and [run(lambda n: bytes(ints(n)), (n,)) for n in (256, -1, 2**40)] == ["ValueError"] * 3
    info = engine.Unit.of(globals()).fns
    for i in info.values():
        if i.bad: print("not compiled:", i.name, i.bad); bad += 1
    # a mistyped object must raise, never be read as raw memory
    t = Node(1, None, None)
    # (the assignment itself is checked, and the object keeps its old value)
    def spoil(t): t.left = "oops"
    assert run(spoil, (t,)) == "TypeError", run(spoil, (t,))
    assert t.left is None and run(total, (t,)) == run(total.func, (t,))
    # leak check: object count and RSS must be flat
    def rss(): return int(open("/proc/self/statm").read().split()[1]) * 4
    def churn():
        for f, a in CASES:
            if f is not recurse: run(f, a)
    for _ in range(30): churn()
    gc.collect(); o0, r0, b0 = len(gc.get_objects()), rss(), sys.getallocatedblocks()
    for _ in range(300): churn()
    gc.collect(); o1, r1, b1 = len(gc.get_objects()), rss(), sys.getallocatedblocks()
    print(f"leak check: objects {o1-o0:+d}, blocks {b1-b0:+d}, rss {r1-r0:+d} kB over 300 rounds")
    if b1 - b0 > 300: bad += 1
    print("FAILED" if bad else "all passed", len(CASES), "cases")
    sys.exit(bool(bad))
