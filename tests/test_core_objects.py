"""tuple, str, bytes, dict, set in fastpy.core: LLVM and C against CPython, on results, changed arguments, exceptions and leaks."""
import sys
from fastpy.core import CheckFailed, check, load

SRC = '''
import math
WORD = "needle"
A, B = 3, "x"
def pair(a: int, b: float):
    return a + 1, b * 2
def usepair(n: int) -> float:
    s = 0.0
    for i in range(n):
        a, b = pair(i, 0.5)
        s += a * b
    return s
def swap3(a: int, b: str, c: float) -> tuple[str, float, int]:
    a, b, c = a + 1, b + "!", c / 2
    return b, c, a
def nested(t: tuple[int, tuple[str, int]]):
    a, (b, c) = t
    return (b, a), c, t[1][0], t[-1], len(t)
def tuples(xs: list[tuple[int, str]]) -> list[tuple[int, str]]:
    ys = [(a * 2, b + b) for a, b in xs]
    ys.append((0, "end"))
    xs[0], xs[-1] = xs[-1], xs[0]
    ys.sort()
    return ys
def tcmp(a: tuple[int, float, str], b: tuple[int, float, str]):
    return a == b, a != b, a < b, a <= b, a > b, a >= b
def tidx(t: tuple[int, int, int], i: int) -> int:
    return t[i]
def tadd(a: tuple[int, str], b: tuple[str]):
    c = a + b
    return c, c[1:], c[::-1], a[:1]
def opt(d: dict[str, int], k: str):
    v = d.get(k)
    if v is None:
        return -1
    return v + 1
def opt2(x: int | None, y: str | None):
    if x is not None and y is not None:
        return str(x) + y
    return y or "none"
def optf(x: float | None) -> float:
    return x + 1
def first(xs: list[str | None]) -> str | None:
    for x in xs:
        if x:
            return x
    return None
def text(s: str, i: int):
    return s[i], s[0] == "a", s + s[i], len(s), s[1:], s[:-1], s[::-1], s * 2, 2 * s
def scan(s: str) -> int:
    n = 0
    for c in s:
        if c == "a" or c in "eiou":
            n += 1
        elif c.isdigit():
            n += ord(c) - ord("0")
        elif "p" <= c <= "z":
            n += 100
    return n
def build(n: int) -> str:
    s = ""
    for i in range(n):
        s += chr(97 + i % 26)
        if i % 10 == 0:
            s += str(i)
    return s
def alias(s: str) -> tuple[str, str, str]:
    t = s
    s += "x"
    u = s
    s += s
    return t, u, s
def fmt(a: int, b: float, c: str, d: bool, xs: list[int]) -> str:
    return f"{a}|{b}|{c}|{d}|{xs}|{a:05d}|{b:.3f}|{c!r:>8}|{a + 1}{c}{{}}|{(a, c)}|{None}"
def strs(s: str, t: str):
    return s < t, s == t, s != t, t in s, s.find(t), s.upper(), s.split(), s.split(t), s.replace(t, "-"), s.startswith(t), t.join(["a", s, "b"]), s.strip().title(), s.count(t), ",".join(c + c for c in s)
def parse(s: str) -> float:
    return int(s) + float(s)
def base(s: str, b: int) -> int:
    return int(s, b)
def partition(s: str):
    a, b, c = s.partition("=")
    return a, c, "%s-%d" % (a, len(c)), "%s" % b
def raw(b: bytes, i: int):
    n = 0
    for x in b:
        n = n * 31 + x & 0xffff
    return b[i], n, b[1:], b + b"z", len(b), b == b"ab", b.hex(), bytes([1, 2, n % 256]), 97 in b, b.decode()
def words(s: str) -> dict[str, int]:
    d = {}
    for w in s.split():
        d[w] = d.get(w, 0) + 1
    return d
def words2(s: str) -> dict[str, int]:
    d: dict[str, int] = {}
    for w in s.split():
        if w in d:
            d[w] += 1
        else:
            d[w] = 1
    return d
def idict(n: int, m: int):
    d = {}
    for i in range(n):
        d[i * i % m] = i
    s = 0
    for k, v in d.items():
        s += k * v
    for k in d:
        s += k
    for v in d.values():
        s -= v
    return s, len(d), 3 in d, sorted(d), sorted(d.values()), sorted(d.items())
def fdict(d: dict[int, float], k: int) -> float:
    d[k] += 1.5
    d[k + 1] = d[k] * 2
    del d[k]
    return d[k + 1]
def getk(d: dict[str, float], k: str) -> float:
    return d[k]
def pops(d: dict[str, int], e: dict[int, str], f: dict[str, list[int]]):
    a = d.pop("a", 7)
    b = d.pop("b")
    c = e.pop(1, "none")
    f.setdefault("x", []).append(a)
    f.setdefault("x", []).append(b)
    g = e.get(5, "five")
    return a, b, c, g, f, d.copy(), e.copy(), bool(d)
def update(d: dict[int, int], e: dict[int, int], f: dict[str, str]):
    d.update(e)
    g = {k: v for k, v in d.items() if v > 1}
    f.update({"a": "b"})
    e.clear()
    return g, d == g, d != e
def grid(n: int):
    seen: dict[tuple[int, int], int] = {}
    for i in range(n):
        for j in range(n):
            seen[(i, j)] = seen.get((i - 1, j), 0) + j
            seen[i, j] += 1
    return seen, (0, 1) in seen, seen.get((9, 9))
def changing(d: dict[int, int]) -> int:
    n = 0
    for k in d:
        d[k + 100] = 1
        n += 1
    return n
def changing2(d: dict[str, str]) -> int:
    n = 0
    for k in d:
        d[k + "x"] = k
        n += 1
    return n
def sets(xs: list[int], ys: list[int]):
    a, b = set(xs), {y for y in ys if y > 1}
    a.add(5)
    a.discard(1)
    c = a | b
    n = 0
    for x in a:
        n += x
    b |= {100}
    return sorted(c), sorted(a & b), sorted(a - b), n, len(c), 5 in a, 7 in b, a == b, sorted(a.union(b)), sorted(b), a <= c, c < a, a != b
def setrm(s: set[str], x: str) -> int:
    s.remove(x)
    return len(s)
def dedupe(s: str) -> list[str]:
    seen = set()
    out = []
    for w in s.split():
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out
def lists(xs: list[int], ys: list[str]):
    zs = xs + [1, 2]
    zs.insert(1, 50)
    zs.extend(xs)
    zs += [7]
    zs.remove(50)
    ys.insert(0, "zero")
    ys += ["q"]
    ys.reverse()
    w = ys.pop(0) + ys.pop()
    del zs[0]
    del ys[1:2]
    xs[1:2] = [9, 9, 9]
    return zs, zs.index(7), zs.count(1), zs[::-1], ys.index("a"), 9 in xs, "a" in ys, "b" not in ys, w, zs.copy(), xs == zs, ys == ["a"], sorted(ys, reverse=True), sorted(zs)
def lerr(xs: list[int], k: int) -> int:
    if k == 0:
        return xs.index(99)
    if k == 1:
        xs.remove(99)
    if k == 2:
        return xs.pop(99)
    if k == 3:
        a, b = xs
        return a
    if k == 4:
        del xs[99]
    if k == 5:
        return min(xs[99:])
    raise ValueError(f"k is {k}")
def folds(xs: list[int], ys: list[float], zs: list[str]):
    return (sum(xs), sum(ys), sum(x * x for x in xs if x > 1), sum(x > 1 for x in xs), any(x > 2 for x in xs), all(xs), max(xs), min(ys), max(zs), min(len(z) for z in zs),
            max(xs[0], 7), min(zs[0], "b", "a"), sum(ys, 1), max((y, z) for y, z in zip(ys, zs)))
def loops(xs: list[int], s: str) -> list[tuple[int, int, str]]:
    r = []
    for i, (x, c) in enumerate(zip(xs, s), 5):
        r.append((i, x, c))
    for i, x in enumerate(reversed(xs)):
        r.append((i, x, "r"))
    for i in reversed(range(3, 10, 3)):
        r.append((i, 0, "v"))
    for a, b in zip(range(3), range(10, 0, -4)):
        r.append((a, b, "z"))
    for w in ("p", "q"):
        r.append((1, 1, w))
    for x, y in [(a, b) for a in range(3) for b in range(a) if a + b != 2]:
        r.append((x, y, s[x]))
    return r
def comps(n: int):
    return [[i * j for j in range(i)] for i in range(n)], {i: str(i) for i in range(n)}, {i % 3 for i in range(n)} == {0, 1, 2}, [c for w in ["ab", "cd"] for c in w], list(range(n)), list("abc"), [None if i % 2 else i for i in range(n)]
def rows(m: list[list[str]], k: str) -> int:
    n = 0
    for row in m:
        for j in range(len(row)):
            if row[j] == k:
                row[j] = "*"
                n += 1
    m.append([k])
    return n
def nums(a: int, b: int, x: float):
    return divmod(a, b), divmod(x, 2.5), round(x), round(x, 1), math.floor(x), math.ceil(x), math.gcd(a, b), math.atan2(x, 1.0), math.isnan(x), abs(-x), int(x), float(a), math.hypot(3, 4), bool(a), a if x > 1 else b
def consts(s: str) -> tuple[bool, int, str]:
    return s == WORD, A, B
def boolop(a: int, b: int, s: str, t: str):
    return a and b, a or b, s or t, s and t, not s, (s != "" and a > 1) or t == "", (a or b) + 1
def msg(k: int) -> int:
    assert k > 0, "k=" + str(k)
    if k == 2:
        raise KeyError("two" + str(k))
    return k
def unpack(xs: list[str]):
    a, b, c = xs
    return c, b, a
def chars(s: str) -> list[str]:
    a = s[0]
    b = a
    if len(s) > 1:
        b = s[1]
    return [a, b, a + b, max(a, b), min(s), a * 3, a.upper()]
def store(d: dict[str, dict[str, int]], a: str, b: str, v: int) -> int:
    d.setdefault(a, {})[b] = v
    d[a][b] += 1
    return len(d[a]) + d[a][b]
def tdict(d: dict[str, tuple[int, float]]) -> float:
    s = 0.0
    for k, (a, b) in d.items():
        s += a * b
    d["new"] = 1, s
    d["new"] = (d["new"][0] + 1, d["new"][1])
    return s
def rec(n: int, acc: list[tuple[int, str]]) -> tuple[int, str]:
    if n == 0:
        return 0, ""
    a, b = rec(n - 1, acc)
    acc.append((a, b))
    return a + n, b + str(n)
def kw(a: int, b: str = "dflt", *, c: float = 1.5, d: int | None = None) -> str:
    return f"{a}{b}{c}{d}"
def callkw(n: int) -> str:
    return kw(n) + kw(n, c=2.0) + kw(b="q", a=1) + kw(1, "r", d=n)
def chain(a: str, b: str, c: str) -> bool:
    return a < b < c or a == b == c
def heap(xs: list[tuple[int, str]], x: tuple[int, str]) -> tuple[int, str]:
    xs.append(x)
    i = len(xs) - 1
    while i and xs[i] < xs[(i - 1) // 2]:
        xs[i], xs[(i - 1) // 2] = xs[(i - 1) // 2], xs[i]
        i = (i - 1) // 2
    return xs[0]
def drop(xs: list[list[str]]) -> int:
    xs = xs[0:1]
    row = xs[0]
    xs = [row, row]
    row = row + ["n"]
    return len(xs) * 10 + len(row)
def nothing(xs: list[str]):
    xs.append("a")
def wide(s: str, t: str):
    return s + t, s[1], t[0] in s, s.index(t[0]), [ord(c) for c in s + t], max(s + t), s[0] + t[0]
'''
D = {"a": 1, "b": 2, "c": 3}
CASES = dict(
    usepair=[(0,), (9,)], swap3=[(1, "s", 3.0)], nested=[((1, ("k", 2)),), ((1, 2),), ((1, ("k", "v")),), ([1, 2],)], tuples=[([(3, "c"), (1, "a"), (2, "b")],), ([(1, 2)],), ([],)],
    tcmp=[((1, 2.0, "a"), (1, 2.0, "a")), ((1, 2.0, "a"), (1, 2.0, "b")), ((1, 3.0, "a"), (1, 2.0, "b")), ((0, 3.0, "a"), (1, 2.0, "b"))], tidx=[((5, 6, 7), 0), ((5, 6, 7), -1), ((5, 6, 7), 3)],
    tadd=[((1, "b"), ("c",))], opt=[(D, "a"), (D, "z")], opt2=[(1, "a"), (None, "a"), (2, None), (None, "")], optf=[(1.5,), (None,)], first=[(["", None, "a", "b"],), ([None],), ([],)],
    text=[("abc", 0), ("abc", -1), ("abc", 3), ("a", 0), ("", 0), ("é漢😀", 1), ("é漢😀", 2), ("éa", 0)], scan=[("a1b2xyzeiou",), ("",), ("漢a字9",)], build=[(0,), (57,), (3000,)], alias=[("q",), ("",)],
    fmt=[(5, 0.1, "it's", True, [1, 2]), (-2**63, 1e100, "", False, [])], strs=[("a b a", "a"), ("", " "), ("héllo wörld", "ö"), (" x ", "zz"), ("ab", "")], parse=[("12",), (" 7 ",), ("x",), ("1.5",)],
    base=[("ff", 16), ("0x1f", 0), ("9", 8), ("1", 99)], partition=[("a=b=c",), ("abc",), ("",)], raw=[(b"ab", 0), (b"\xff\x00a", -1), (b"", 0)], words=[("a b a c a b",), ("",)], words2=[("a b a c a b",)],
    idict=[(50, 17), (0, 1), (5, 0)], fdict=[({1: 2.0, 5: 1.0}, 1), ({}, 3), ({2: 1.0, 3: 0.5}, 2)], getk=[({"a": 1.5}, "a"), ({"a": 1.5}, "b")],
    pops=[({"a": 1, "b": 2}, {1: "x"}, {}), ({"b": 2}, {}, {"x": [5]}), ({}, {}, {})], update=[({1: 1, 2: 2}, {3: 3}, {})], grid=[(3,), (0,)], changing=[({1: 1},), ({},), ({1: 1, 2: 2, 3: 3},)], changing2=[({"a": "b"},), ({},)],
    sets=[([1, 2, 3], [2, 3, 7]), ([], [])], setrm=[({"a", "b"}, "a"), ({"a"}, "c")], dedupe=[("a b a c b",)], lists=[([3, 1, 1], ["a", "b"]), ([], [])],
    lerr=[([1, 2, 3], k) for k in range(7)] + [([1, 2], 3)], folds=[([1, 2, 3], [0.1] * 10, ["b", "cc"]), ([5], [float("inf"), 1.0], ["z"]), ([], [], []), ([1, 0], [1e100, 1.0, -1e100], ["x", "y", "zzz"])],
    loops=[([4, 5, 6], "abcd"), ([], "xyz"), ([1], "")], comps=[(0,), (5,)], rows=[([["a", "b"], ["b"]], "b"), ([], "x"), ([["a"], [1]], "a"), ([["a"], 5], "a")],
    nums=[(17, 5, 2.5), (-17, 5, -3.7), (17, 0, 1.0), (4, 6, float("nan")), (4, 6, 1e300)], consts=[("needle",), ("",)], boolop=[(0, 2, "", "t"), (2, 0, "s", ""), (3, 4, "s", "t")], msg=[(1,), (0,), (2,)],
    unpack=[(["a", "b", "c"],), (["a"],)], chars=[("xy",), ("x",), ("",)], store=[({}, "a", "b", 3), ({"a": {"c": 1}}, "a", "b", 3)], tdict=[({"a": (1, 2.0), "b": (3, 0.5)},), ({"a": (1,)},)],
    rec=[(4, []), (0, [])], callkw=[(3,)], chain=[("a", "b", "c"), ("a", "a", "a"), ("b", "a", "c")], heap=[([(1, "a"), (3, "b")], (0, "z")), ([], (1, "a"))], drop=[([["a"], ["b"]],), ([],)], nothing=[([],)],
    wide=[("é漢", "a"), ("ab", "😀b"), ("a", "b"), ("xy", "")])
LOOSE = {"parse", "optf", "unpack", "lerr", "fmt", "tdict"}             # texts of the messages differ
BAD = [
    ("def f(d: dict[list[int], int]): pass", "type", "cannot be a key") if False else ("def f(a: int): return {[a]: 1}", "type", "cannot be a key"),
    ("def f(a: str) -> int: return a + 1", "type", "Add is not defined for str and int"),
    ("def f(a: tuple[int, str]) -> int: return a[1]", "type", "returns int, not str"),
    ("def f(a: tuple[int, str]) -> int: return a[2]", "type", "out of range"),
    ("def f(a: tuple[int, str], i: int): return a[i]", "type", "constant"),
    ("def f(a: tuple[int, str]):\n    x, y, z = a", "type", "2 items, not 3"),
    ("def f(d: dict[str, int]) -> int: return d[1]", "type", "a key must be str, got int"),
    ("def f(d: dict[str, int]): d['a'] = 'b'", "type", "expected int, got str"),
    ("def f(s: set[int]) -> bool: return 'a' in s", "type", "cannot look for str"),
    ("def f(s: str): s[0] = 'a'", "type", ""),
    ("def f(s: str) -> int: return s.fooo()", "unsupported", "fooo"),
    ("def f(n: int):\n    x = 1\n    x = 'a'", "type", "'x' is int but is assigned str"),
    ("def f(n: int):\n    d = {}\n    return n", "unknown-type", "item type"),
    ("def f(s: str) -> str: return min(s, 1)", "type", "different types"),
    ("def f(a: int) -> int: return g(a, b=1)\ndef g(a: int, c: int = 0) -> int: return a", "call", "takes 2"),
]


def fresh(x):
    """A copy in which strings are new objects as well, so that a lost reference shows as memory"""
    if type(x) in (list, tuple, set):
        return type(x)(map(fresh, x))
    return {fresh(k): fresh(v) for k, v in x.items()} if type(x) is dict else x[:1] + x[1:] if type(x) in (str, bytes) and len(x) > 1 else x


def run(f, args):
    args = fresh(args)
    try:
        r = f(*args)
    except Exception as e:
        r = ("raised", type(e).__name__, str(e))
    return repr(r), repr(args), r


def main():
    n = 0
    for src, code, text in BAD:
        ds = check(src)
        assert any(d.code == code and text in d.message for d in ds), (src, list(map(str, ds)))
        n += 1
    ref = load(SRC, backend=None)[1]
    for kw in (dict(), dict(opt=0), dict(backend="c")):
        ns = load(SRC, "objs.py", **kw)[1]
        bad = 0
        for name, cases in CASES.items():
            for args in cases:
                want, got = run(ref[name], args), run(ns[name], args)
                n += 1
                same = want[:2] == got[:2]
                if not same and type(want[2]) is type(got[2]) is tuple and want[2][:1] == got[2][:1] == ("raised",) and want[1] == got[1]:
                    same = want[2][1] == got[2][1] and (name in LOOSE or want[2][1] in ("IndexError", "TypeError", "ValueError", "ZeroDivisionError"))
                same = same or got[2][:2] == ("raised", "OverflowError") and "native int" in got[2][2] if type(got[2]) is tuple and got[2] and not same else same
                same = same or type(got[2]) is tuple and got[2][:2] == ("raised", "TypeError") and "expected" in got[2][2]     # wrong types are noticed at the call
                if not same:
                    bad += 1
                    print(f"{kw} {name}{args}:\n   want {want[0]} {want[1]}\n   got  {got[0]} {got[1]}")
        assert not bad, f"{bad} differences"

        def work():
            for name, cases in CASES.items():
                for args in cases:
                    run(ns[name], args)
        for _ in range(20):
            work()
        for _ in range(3):                           # what is kept only once (caches) stops growing, a leak does not
            a = sys.getallocatedblocks()
            for _ in range(200):
                work()
            grown = sys.getallocatedblocks() - a
            if grown < 100:
                break
        assert grown < 100, f"{kw}: {grown} blocks leaked: " + ", ".join(f"{k} {leak(ns[k], v)}" for k, v in CASES.items() if leak(ns[k], v) > 50)
    print(f"test_core_objects: {n} checks ok")


def leak(f, cases):
    a = 0
    for k in range(120):
        if k == 20:
            a = sys.getallocatedblocks()
        for args in cases:
            run(f, args)
    return sys.getallocatedblocks() - a


main()
