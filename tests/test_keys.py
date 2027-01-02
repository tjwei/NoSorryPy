"""sorted, min, max and list.sort with a key: the same answers, exceptions and order of what happens as Python (fastpy/core/keys.py)."""
import os
import sys

from test_ordinary import run

KEYS = '''import math, random
log = []
nan = math.nan
@native
def weight(s: str) -> int: return len(s) * 2
def heavy(x): log.append(x); return -x if isinstance(x, (int, float)) else str(x)
class P:
    def __init__(s, v): s.v = v
    def __repr__(s): return f"P{s.v}"
class L(P):
    def __lt__(s, o): log.append(("lt", s.v, o.v)); return s.v < o.v
    def __gt__(s, o): log.append(("gt", s.v, o.v)); return s.v > o.v
@native
def a(xs: list[int], k: int) -> list[int]: return sorted(xs, key=lambda x: x % k)
@native
def b(xs: list[int], k: int, r: bool) -> list[int]: return sorted(xs, key=lambda x: x % k, reverse=r)
@native
def c(xs: list[float]) -> list[float]: return sorted(xs, key=lambda x: abs(x), reverse=True)
@native
def d(xs: list[float]) -> list[float]: return sorted(xs, key=lambda x: 1 / x)
@native
def e(xs: list[str]) -> list[str]: return sorted(xs, key=len)
@native
def f(xs: list[str]) -> list[str]: return sorted(xs, key=weight, reverse=True)
@native
def g(xs: list[tuple[str, int]]) -> list[tuple[str, int]]: return sorted(xs, key=lambda p: (-p[1], p[0]))
@native
def h(d: dict[str, int]) -> list[tuple[str, int]]: return sorted(d.items(), key=lambda kv: kv[1], reverse=True)[:3]
@native
def i(d: dict[str, int]) -> str: return max(d, key=d.get)
@native
def j(xs: list[float], at: float) -> float: return min(xs, key=lambda x: abs(x - at))
@native
def k(xs: list[int]) -> tuple[int, int]: return max(xs, key=lambda x: x % 5), min(xs, key=lambda x: x % 5)
@native
def l(xs: list[int], k: int) -> list[int]:
    xs.sort(key=lambda x: x % k)
    return xs
@native
def m(xs: list[int], r: bool) -> list[int]:
    xs.sort(reverse=r, key=lambda x: -x * 3)
    return xs
@native
def n(xs: list[int]) -> list[int]:                     # (the list is empty while the keys are made: that stays Python's work)
    xs.sort(key=lambda x: len(xs) * x)
    return xs
@native
def o(xs: object): return sorted(xs, key=lambda x: x)
@native
def p(xs: object): return sorted(xs, key=heavy)
@native
def q(xs: object): return max(xs, key=heavy), log[-1]
@native
def r(xs: object): return [sorted(xs, key=str), min(xs, key=repr)]
@native
def s(xs: list[object]): return sorted(xs, key=lambda o: o.v)
@native
def t(xs: list[object]): return min(xs, key=lambda o: o.v, default=None)
@native
def u(xs: list[int]) -> list[int]: return sorted(xs, key=None, reverse=True)
@native
def v(n: int) -> list[list[int]]: return [sorted(range(i), key=lambda x: (x * 7 + i) % 5) for i in range(n)]
@native
def w(xs: list[int], x: int):
    ys = sorted([y + x for y in xs], key=lambda x: -x)
    return x, ys
@native
def x(xs: list[list[int]]) -> list[list[int]]: return sorted(xs, key=lambda y: sum(y))
@native
def y(xs: list[list[int]]) -> list[list[int]]: return sorted(xs, key=lambda y: y)
@native
def z(xs: list[bool], k: int) -> list[bool]: return sorted(xs, key=lambda b: not b)
@native
def aa(xs: list[int]): return sorted((x * x for x in xs), key=lambda x: x % 7)
@native
def ab(xs: list[int]) -> list[int]: return sorted(xs, key=lambda x: sorted([x, 3, 5], key=lambda y: -y)[0])
@native
def ac(xs: list[int], sorted: object): return sorted(xs, key=lambda x: -x)
@native
def ad(xs: list[int]):
    fs = []
    for x in sorted(xs, key=lambda x: -x): fs.append(lambda: x)
    return [f() for f in fs]
@native
def ae(xs: list[int]): return sorted(xs, key=lambda x, k=3: x % k)
@native
def af(xs: list[int], k: int) -> list[int]: return sorted(xs, key=lambda x: x * 4611686018427387904 + k)
@native
def ag(xs: object, n: int):
    xs.sort(key=lambda x: -x)
    return xs
@native
def ah(xs: list[str]): return sorted(xs, key=lambda s: (len(s), s)), sorted(xs, key=lambda s: s[::-1]), sorted(xs, key=lambda s: s.encode())
@native
def ai(xs: object): return sorted(xs, key=lambda x: nan if x == 3 else x)
@native
def aj(xs: list[int], ks: list[float]): return sorted(xs, key=lambda i: ks[i])
@native
def ak(xs: list[int], ks: list[float]): return max(xs, key=lambda i: ks[i]), min(xs, key=lambda i: ks[i])
@native
def al(xs: list[int], ks: list[int]) -> list[int] | None:
    try: xs.sort(key=lambda i: 10 // ks[0] // i)
    except ZeroDivisionError as err: return None
    return xs
@native
def am(xs: list[str]): return sorted(xs, key=lambda w: sum(ord(c) for c in w)), max([*xs, ""], key=lambda w: max([0, *[w.count(c) for c in "ab"]]))
@native
def an(xs: list[int], r: bool) -> list[int]: return sorted(xs, reverse=r)
@native
def ao(xs: list[float], r: bool) -> list[float]: return sorted(xs, reverse=r)
@native
def ap(xs: list[tuple[int, float]], r: bool) -> list[tuple[int, float]]: return sorted(xs, reverse=r)
@native
def aq(xs: list[object]) -> list[object]: return sorted(xs)
@native
def ar(xs: list[tuple[int, object]]) -> list[tuple[int, object]]: return sorted(xs)
class C:
    def __init__(s): s.k = 3; s.xs = [5, 4, 3, 2, 1, 0]
    @native
    def by(s): return sorted(s.xs, key=lambda x: (x % s.k, x))
    @native
    def put(s): s.xs.sort(key=lambda x: x % s.k); return s.xs
class Sub(list):
    def __iter__(s): log.append("iter"); return super().__iter__()
    def sort(s, **k): log.append(("sort", sorted(k))); return super().sort(**k)
def gen(n):
    for x in range(n): log.append(("made", x)); yield x
    if n == 4: raise KeyError("gen")
def show(f, *args):
    log.clear()
    try: v = f(*args)
    except Exception as e: v = type(e).__name__, str(e), type(e.__context__).__name__
    print(f.__name__, v, args if len(repr(args)) < 300 else "", log[:40])
rnd = random.Random(5)
sizes = [0, 1, 2, 3, 7, 8, 9, 17, 63, 64, 65, 95, 96, 97, 200, 1000]
for N in sizes:
    for top in (3, 100, 10**18):
        ints = [rnd.randrange(-top, top) for _ in range(N)]
        floats = [rnd.choice([0.0, -0.0, 1.5, -1.5, rnd.random() * top, float(rnd.randrange(top))]) for _ in range(N)]
        words = ["".join(rnd.choice("abé中") for _ in range(rnd.randrange(12))) for _ in range(N)]
        pairs = [(w, x) for w, x in zip(words, ints)]
        for R in (True, False):
            show(b, ints, 7, R); show(m, ints[:], R)
            for xs in (ints, sorted(ints), sorted(ints)[::-1]): show(an, xs, R); show(ao, [float(x) for x in xs], R)
            for xs in (floats, sorted(floats), sorted(floats)[::-1], floats + [nan, 1.0, 0.0, -0.0, nan]): show(ao, xs, R); show(ap, [(i // 3 * 7 % 5, x) for i, x in enumerate(xs)], R)
        show(aq, pairs); show(aq, [(x % 3, nan if k % 9 == 4 else k) for k, x in enumerate(ints)]); show(aq, [(x % 3, "a" if k == N - 1 else -k) for k, x in enumerate(ints)]); show(ar, [(x % 3, nan if k % 9 == 4 else -k) for k, x in enumerate(ints)])
        show(a, ints, 7); show(a, ints, 0); show(c, floats); show(d, [x or 2.0 for x in floats]); show(d, floats); show(e, words); show(f, words); show(g, pairs); show(h, dict(pairs)); show(i, dict(pairs))
        show(j, floats, .5); show(k, ints); show(l, ints[:], 5); show(l, ints[:], 0); show(u, ints); show(w, ints, 2); show(z, [x % 2 == 0 for x in ints], 1); show(aa, ints[:60]); show(af, ints, 0); show(af, ints, 2**62); show(ah, words); show(am, words)
        show(x, [ints[i:i + 3] for i in range(0, N, 3)]); show(y, [ints[i:i + 3] for i in range(0, N, 3)]); show(o, ints); show(o, tuple(floats)); show(o, set(words)); show(p, ints); show(ai, ints); show(q, ints); show(r, ints); show(ag, ints[:], 1)
        show(c, floats + [nan, 1.0, nan, 2.0]); show(j, floats + [nan, 3.0], .5); show(j, [nan] + floats, .5); show(aj, list(range(N)), floats); show(aj, list(range(N)), floats[1:] + [nan]); show(ak, list(range(N)), floats)
for xs in ([1, "a"], ["a", 1, None], [None], [None, None], [2**70, 5, -2**70], [1, 2.5, True], [(1, "a"), (1, 2)], [(1,), (1, 2), ()], [[3], [2, 1]], [{1}, {1, 2}], [P(1), P(2)], [L(3), L(1), L(2)], [3, 1, 2, 3, 0], "hello", b"hello", {3: 1, 2: 0}, 5, None, range(5), Sub([3, 1, 2])):
    for fn in (o, p, q, r, ai): show(fn, xs)
    show(ag, xs, 1)
for fn in (o, p, q, r, ai):
    for N in (0, 3, 4): show(fn, gen(N))
for xs in ([P(3), P(1), P(2)], [L(1)], [P(1), P("x")], [P(L(2)), P(L(1))], [1], [P(nan), P(1.0), P(nan)], []): show(s, xs); show(t, xs)
show(v, 12); show(ab, [1, 9, 4, 7]); show(ac, [1, 2], lambda xs, key: [key(x) for x in xs]); show(ad, [1, 3, 2]); show(ae, [5, 4, 3, 2])
for xs, ks in (([1, 2, 5], [3]), ([1, 2, 5], [0]), ([0, 1], [1]), ([1, 0, 2], []), ([3, 2, 1], [60])): show(al, xs, ks)
ks = [2, 1]; show(al, ks, ks)
ks = [3, 1, 2]; show(n, ks)
ks = Sub([3, 1, 2]); show(n, ks); show(a, ks, 2); show(l, ks, 2)
show(C().by); show(C().put)
'''

# the names mean something else, at once or later
OTHER = '''@native
def a(xs: object): return sorted(xs, key=lambda x: -x)
@native
def b(xs: list[int]): return max(xs, key=lambda x: -x)
@native
def c(xs: list[int], len: object): return min(xs, key=len)
@native
def d(xs: list[str]): return min(xs, key=len)
def sorted(xs, key): return "mine", [key(x) for x in xs]
import builtins
def show():
    print(a([1, 2]), b([1, 2]), c([1, 2], lambda x: -x), d(["ab", "c"]))
show()
old = builtins.max, builtins.len
builtins.max = lambda xs, key: ("max", [key(x) for x in xs])
show()
builtins.len = lambda s: -old[1](s)
show()
builtins.max, builtins.len = old
show()
len = lambda x: 5
show()
'''

if __name__ == "__main__":
    done = [run("keys", KEYS, 3), run("other", OTHER, 0)]
    os.environ["FASTPY_FREE"] = "always"             # without the GIL, where it can be proved
    done.append(run("free", KEYS, 3))
    bad, n = (sum(x) for x in zip(*done))
    print(f"test_keys: {'FAILED' if bad else 'all passed'}, {n} answers")
    sys.exit(bool(bad))
