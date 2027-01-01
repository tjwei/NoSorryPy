"""The new pipeline (fastpy.core): diagnostics, edge cases, lists in and out, errors, leaks.  Both backends."""
import json, math, subprocess, sys, traceback
from fastpy.core import CheckFailed, check, load
from fastpy.core.driver import build

M = 2**63 - 1
SRC = '''
import math
LIMIT = 100
def add(a: int, b: int) -> int: return a + b
def sub(a: int, b: int) -> int: return a - b
def mul(a: int, b: int) -> int: return a * b
def fdiv(a: int, b: int) -> int: return a // b
def mod(a: int, b: int) -> int: return a % b
def div(a: int, b: int) -> float: return a / b
def shl(a: int, b: int) -> int: return a << b
def shr(a: int, b: int) -> int: return a >> b
def neg(a: int) -> int: return -a
def ab(a: int) -> int: return abs(a)
def fdivf(a: float, b: float) -> float: return a // b
def modf(a: float, b: float) -> float: return a % b
def powf(a: float, b: float) -> float: return a ** b
def toint(a: float) -> int: return int(a)
def lt(a: int, b: float) -> bool: return a < b
def ge(a: int, b: float) -> bool: return a >= b
def eq(a: float, b: int) -> bool: return a == b
def mn(a: float, b: float) -> float: return min(a, b)
def sq(a: float) -> float: return a ** 2
def root(a: float) -> float: return math.sqrt(a) + math.pi
def ln(a: float) -> float: return math.log(a)
def mask(a: int, b: int) -> int: return (a * b + 12345) & 0xffff
def cube(a: int) -> int: return a ** 3
def limit(a: int) -> bool: return 0 <= a < LIMIT
def rng(a: int, b: int, c: int) -> list[int]:
    out: list[int] = []
    for i in range(a, b, c):
        out.append(i)
    return out
def comp(a: int, b: int, c: int) -> list[int]: return [i for i in range(a, b, c)]
def after(n: int) -> int:
    for i in range(n):
        pass
    return i
def forelse(xs: list[int], k: int) -> int:
    for x in xs:
        if x == k:
            break
    else:
        return -1
    return x
def nest(n: int) -> list[list[int]]: return [[i * j for j in range(i)] for i in range(n)]
def grow(xs: list[int]) -> int:
    for x in xs:
        if x > 0:
            xs.append(x - 1)
    return len(xs)
def swap(m: list[list[int]]):
    m[0], m[-1] = m[-1], m[0]
def same(m: list[list[int]]) -> list[int]:
    r = m[0]
    m[0] = [9]
    r[0] = 5
    return r
def boom(xs: list[int], n: int) -> int:
    xs[0] = 77
    return inner(xs, n)
def inner(xs: list[int], n: int) -> int:
    s = 0
    for i in range(n):
        s += xs[i]
    return s
def deep(n: int) -> int: return 1 + deep(n + 1)
def fail(k: int):
    if k == 1:
        raise ValueError("one")
    if k == 2:
        raise KeyError
    assert k != 3, "three"
def flags(b: bool, xs: list[bool]) -> list[bool]:
    xs[0] = b
    return [not x for x in xs]
def churn(n: int) -> int:
    m = [[0] * 3 for _ in range(4)]
    t = 0
    for i in range(n):
        r = m[i % 4]
        m[i % 4] = [i] * (i % 5 + 1)
        m.append(r or m[0])
        t += len(m.pop()) + len(m[i % 4] if i % 2 else r)
    return t
def leak(xs: list[list[int]], k: int) -> int:
    a = [xs[0], [k]]
    b = [x for x in a if x or True]
    return b[k][0] // k
def fixed(m: list[list[int]], r: int, n: int) -> int:
    s = 0
    for i in range(n):
        s += m[r + 1][i] * m[r][i + 1]
    return s
def wild(a: list[int], lo: int, hi: int, off: int) -> int:
    s = 0
    for i in range(lo, hi):
        s += a[i + off]
    return s
def replace(m: list[list[int]], row: list[int]) -> int:
    n = len(row)
    m[0] = [8] * n
    m[1] = [9] * n
    m[2] = [7] * n
    return row[0] * 100 + row[n - 1]
def stale(n: int) -> int:
    m = [[i] * n for i in range(1, 4)]
    return replace(m, m[0])
def shorten(m: list[list[int]], k: int) -> int:
    m[0] = m[1]
    return k
def rowswap(m: list[list[int]], n: int) -> int:
    s = 0
    for i in range(n):
        s += m[0][i]
        s += shorten(m, i)
    return s
def count(n: int) -> int:
    k = 9223372036854775800
    for i in range(n):
        k += 1
    return k
'''
CASES = dict(
    add=[(1, 2), (M, 1), (-M, -2), (-2**63, 0)], sub=[(-2**63, 1), (0, -2**63), (5, 7)], mul=[(2**32, 2**31), (2**32, -2**31), (-1, -2**63), (3, 4)],
    fdiv=[(7, 2), (-7, 2), (7, -2), (-7, -2), (1, 0), (-2**63, -1), (-2**63, 1), (0, -5)], mod=[(7, 3), (-7, 3), (7, -3), (-7, -3), (1, 0), (-2**63, -1), (6, -3)],
    div=[(1, 3), (2**53 + 1, 3), (M, M - 1), (-2**63, 7), (1, 0), (0, -5)], shl=[(1, 62), (1, 63), (0, 500), (3, 64), (1, -1), (-1, 63), (-1, 64)],
    shr=[(-5, 1), (-5, 100), (5, 64), (5, -1), (2**62, 62)], neg=[(5,), (-2**63,)], ab=[(-5,), (-2**63,), (M,)],
    fdivf=[(7.5, 2.0), (-7.5, 2.0), (1.0, 0.0), (-0.0, 3.0), (1e308, 1e-10), (1.0, float("inf")), (-1.0, float("inf"))], modf=[(7.5, 2.0), (-7.5, 2.0), (7.5, -2.0), (1.0, 0.0), (-0.0, 3.0), (5.0, float("inf"))],
    powf=[(2.0, 0.5), (0.0, -1.0), (2.0, 5000.0), (-8.0, 2.0), (float("nan"), 0.0)], toint=[(1e18,), (-1e18,), (9.3e18,), (float("nan"),), (float("inf"),), (-2.9,), (-2.0**63,)],
    lt=[(2**53 + 1, 2.0**53), (2**53, 2.0**53 + 2), (1, float("nan")), (M, 9.3e18), (M, 2.0**63), (3, 3.5), (-2**63, -2.0**63)],
    ge=[(2**53 + 1, 2.0**53), (2**60, 2.0**60), (2**60, float("nan")), (3, 3.5)], eq=[(2.0**60, 2**60), (2.0**53, 2**53 + 1), (1.0, 1)],
    mn=[(float("nan"), 1.0), (1.0, float("nan")), (0.0, -0.0), (-0.0, 0.0)], sq=[(1e200,), (3.0,), (float("inf"),), (-1.5,)], root=[(2.0,), (-1.0,), (-0.0,), (float("nan"),)],
    ln=[(1.0,), (0.0,), (-1.0,), (float("inf"),)], mask=[(M, M), (-3, 5), (2**62, 12345)], cube=[(2097151,), (2097152,), (-2097152,), (-2097153,)], limit=[(5,), (-1,), (100,)],
    rng=[(0, 5, 1), (5, 0, -2), (0, 5, 0), (M - 5, M, 2), (M - 1, M, M), (-2**63 + 3, -2**63, -2), (3, 3, 1)], comp=[(0, 5, 1), (5, 0, -2), (0, 5, 0), (M - 5, M, 2), (-2**63 + 3, -2**63, -2)],
    after=[(3,), (0,)], forelse=[([1, 2, 3], 2), ([1], 5), ([], 5)], nest=[(4,), (0,), (-3,)], grow=[([3, 0, 2],), ([],)], swap=[([[1], [2], [3]],), ([[1]],), ([],)], same=[([[1], [2]],)],
    boom=[([1, 2, 3], 3), ([1, 2, 3], 4), ([1, 2, 3], -1)], fail=[(0,), (1,), (2,), (3,)], flags=[(True, [False, True, False])], churn=[(50,)], leak=[([[4], [5]], 1), ([[4]], 0)],
    fixed=[([[1, 2, 3], [4, 5, 6]], 0, 2), ([[1, 2, 3], [4, 5, 6]], 0, 3), ([[1, 2, 3], [4, 5, 6]], 1, 2), ([[1, 2, 3], [4, 5, 6]], -2, 2), ([[1, 2, 3], [4, 5, 6]], M, 1), ([[1], [2]], 9, 0)],
    wild=[([1, 2, 3, 4], 0, 4, 0), ([1, 2, 3, 4], 0, 4, 1), ([1, 2, 3, 4], -4, 0, 0), ([1, 2, 3, 4], -4, 4, 0), ([1, 2, 3, 4], M - 3, M, -M + 3), ([1, 2, 3, 4], M - 3, M, 5), ([1, 2], 5, 5, M)],
    count=[(7,), (8,)], rowswap=[([list(range(9)), [4, 5, 6]], 3), ([list(range(9)), [4, 5, 6]], 9)], stale=[(100,), (1000,), (5,)])
OVER = {("add", 1), ("add", 2), ("sub", 0), ("sub", 1), ("mul", 0), ("mul", 2), ("fdiv", 5), ("shl", 1), ("shl", 3), ("shl", 6), ("neg", 1), ("ab", 1), ("toint", 2), ("cube", 1), ("cube", 3), ("count", 1), ("wild", 5), ("fixed", 4)}
BAD = [                                              # (source, [(code, line)])
    ("def f(x) -> int:\n    return x", [("missing-annotation", 1)]),
    ("def f(x: int) -> int:\n    if x:\n        return 1", [("missing-return", 1)]),
    ("def f(x: int) -> int:\n    return y", [("undefined", 2)]),
    ("def f(x: int) -> int:\n    y = 1.5\n    y = x\n    x = 2.5\n    return 'a'", [("type", 4), ("type", 5)]),
    ("def f(x: int) -> int:\n    del x\n    return x", [("unbound", 3)]),
    ("def f(x: int) -> int:\n    z = y\n    y = 1\n    return z", [("unbound", 2)]),
    ("def f(x: int):\n    return x", []),             # the result type is found
    ("def f(x: int):\n    if x:\n        return x\n    return [x]", [("type", 1)]),
    ("def f(x: int) -> int:\n    xs = []\n    return len(xs)", [("unknown-type", 2)]),
    ("def f(xs: list[int]) -> int:\n    xs[1.5] = 1\n    xs[0] = 1.5\n    xs.append(xs)\n    return g(1)", [("type", 2), ("type", 3), ("type", 4), ("undefined", 5)]),
    ("def f(x: int) -> int:\n    return f(1, 2) + f(1.5)", [("call", 2), ("type", 2)]),
    ("def f(x: int) -> int:\n  return (", [("syntax", 2)]),
    ("def f(x: int) -> int:\n    return x + 9223372036854775808", [("overflow", 2)]),
    ("def f(x: int) -> int:\n    while True:\n        x += 1", []),
    ("def f(x: int) -> int:\n    while True:\n        if x > 3:\n            break\n        x += 1", [("missing-return", 1)]),
    ("def f(x: int) -> str:\n    return x", [("type", 2)]),
    ("def f(x: int) -> int:\n    y = None\n    del y\n    return x", [("unsupported", 3)]),
]


def run(f, args):
    import copy
    args = copy.deepcopy(args)
    try:
        r = f(*args)
    except Exception as e:
        r = (type(e).__name__, str(e))
    return repr(r), repr(args)


def main():
    n = 0
    for src, want in BAD:
        got = [(d.code, d.line) for d in check(src) if d.severity == "error"]
        assert got == want, (src, got, [str(d) for d in check(src)])
        n += 1
    assert [(d.severity, d.line) for d in check("def f(n: int) -> int:\n    for i in range(n):\n        k = i\n    return k\n")] == [("warning", 4)]
    js = json.loads(subprocess.run([sys.executable, "-m", "fastpy.core", "check", "/dev/stdin", "--json", "--native"], input=BAD[9][0], capture_output=True, text=True).stdout)
    assert len(js) == 4 and js[0]["line"] == 2 and js[0]["code"] == "type", js
    ref = load(SRC, backend=None)[1]
    for kw in (dict(), dict(opt=0), dict(backend="c"), dict(backend="c", opt=0), dict(cpu="native")):
        ns = load(SRC, "sample.py", **kw)[1]
        for name, cases in CASES.items():
            for k, args in enumerate(cases):
                want, got = run(ref[name], args), run(ns[name], args)
                if (name, k) in OVER:
                    want = got if "'OverflowError'" in got[0] else ("OverflowError expected", "")
                # texts of messages may differ, types may not; the text matters for raise and assert
                if want != got and not (want[0].startswith("('") and name != "fail" and want[0].split(",")[0] == got[0].split(",")[0] and want[1] == got[1]):
                    raise AssertionError(f"{kw} {name}{args}: want {want}, got {got}")
                n += 1
        try:                                         # the traceback names file, line and function
            ns["boom"]([1, 2], 5)
        except IndexError as e:
            tb = [(f.filename, f.name, f.lineno) for f in traceback.extract_tb(e.__traceback__)][-2:]
            at = lambda s: SRC.split("\n").index(s) + 1
            assert tb == [("sample.py", "boom", at("    return inner(xs, n)")), ("sample.py", "inner", at("        s += xs[i]"))], tb
        try:
            ns["deep"](0)
            raise AssertionError("no RecursionError")
        except RecursionError:
            pass
        for args in ((), (1,), (1, 2, 3), ("a", 1), (1.5, 1), (2**70, 1), ([1], 2)):
            try:
                ns["add"](*args)
                raise AssertionError(args)
            except (TypeError, OverflowError):
                pass
        for bad in (([1, "a"], 1), ((1, 2), 1), ([1.5], 1), (3, 1)):
            try:
                ns["inner"](*bad)
                raise AssertionError(bad)
            except TypeError:
                pass
        r = [1]
        m = [r, r]
        assert ns["same"](m) is r and r == [5] and m[0] == [9] and m[1] is r, "identity of rows"
        from fastpy import i64, nlist
        x = nlist[i64]([1, 2, 3])
        assert ns["inner"](x, 3) == 6
        # leaks: also on the paths that fail
        def work():
            for name in ("churn", "leak", "nest", "same", "swap", "boom", "comp", "rng", "grow", "fixed"):
                for args in CASES[name]:
                    run(ns[name], args)
        for _ in range(3):
            work()
        a = sys.getallocatedblocks()
        for _ in range(200):
            work()
        grown = sys.getallocatedblocks() - a
        assert grown < 60, f"{kw}: {grown} blocks leaked"
    print(f"test_core: {n} checks ok")


main()
