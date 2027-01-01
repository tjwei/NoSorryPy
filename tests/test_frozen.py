"""frozenset in calls that run without the GIL: the same items in the same order, hash and identity as in Python; as keys, in each other, from outside and back

python tests/test_frozen.py [seed]"""
import importlib.util
import os
import random
import resource
import sys
import tempfile
import threading

os.environ["FASTPY_FREE"] = "always"
SRC = '''
@native
def ops(a: frozenset[T], b: frozenset[T], s: set[T], xs: list[T]) -> list[list[T]]:
    return [[*(a | b)], [*(a & b)], [*(b & a)], [*(a - b)], [*(a ^ b)], [*(a | s)], [*(a & s)], [*(a - s)], [*(a ^ s)], [*(s | a)], [*(s & a)], [*(s - a)], [*(s ^ a)], [*a.union(xs, b)], [*a.intersection(xs)], [*a.difference(xs, s)],
            [*a.symmetric_difference(xs)], [*a.copy()], [*frozenset(xs)], [*frozenset(s)], [*set(a)], [*frozenset(a)], [*(a & a)], [*(a | a)], [*(a - a)], [*a.union()]]
@native
def tests(a: frozenset[T], b: frozenset[T], s: set[T], xs: list[T]) -> list[bool]:
    return [a == b, a != b, a < b, a <= b, a > b, a >= b, a == s, s == a, a <= s, s <= a, a.issubset(b), a.issubset(xs), a.issuperset(b), a.issuperset(xs), a.isdisjoint(b), a.isdisjoint(xs), s.issubset(a), *[x in a for x in xs], *[x in (a | b) for x in xs], *[x in (a - b) for x in xs]]
@native
def sizes(a: frozenset[T], b: frozenset[T]) -> list[int]:
    return [len(a), len(a | b), len(a & b), len(a - b), len(a ^ b), len((a | b) - (a & b)), sum([1 for x in a ^ b])]
@native
def changed(a: frozenset[T], b: frozenset[T], s: set[T]) -> list[list[T]]:
    f = a
    f |= b
    g = a
    g &= b
    h = f
    h -= g
    k = h
    k ^= b
    t = set(a)
    t |= b
    u = set(b)
    u -= a
    v = set(s)
    v &= a
    w = set(s)
    w ^= a
    v.update(a)
    w.difference_update(b)
    return [[*f], [*g], [*h], [*k], [*t], [*u], [*v], [*w], [*a]]
@native
def chain(a: frozenset[T], b: frozenset[T], n: int) -> list[T]:
    f, g = a, b
    for i in range(n):
        f, g = g ^ f, (f | g) - (f & b)
        if i % 7 == 6:
            f = f | a
    return [*f, *g]
@native
def same(a: frozenset[T], b: frozenset[T]) -> list[bool]:
    c = a.copy()
    d = frozenset(a)
    return [c is a, d is a, a is b, (a | b) is a, (a & a) is a]
@native
def keys(fs: list[frozenset[T]]) -> dict[frozenset[T], int]:
    d: dict[frozenset[T], int] = {}
    for f in fs:
        for g in fs:
            k = f & g
            d[k] = d.get(k, 0) + 1
    return d
@native
def nested(fs: list[frozenset[T]]) -> list[list[T]]:
    s = {f | g for f in fs for g in fs[:3]}
    t = frozenset([frozenset([f, g]) for f in fs for g in fs])
    n = 0
    for p in t:
        for q in p:
            n += len(q)
    pairs = {(f, len(g)) for f in fs for g in fs}
    out = [[*f] for f in s]
    out += [[*f] for f, _ in pairs]
    return out + [[*fs[0]] for _ in range(n % 5)] + [[*fs[0]] for f in fs if f in s]
@native
def back(a: frozenset[T], b: frozenset[T]) -> frozenset[T]:
    return a | b
@native
def back_own(a: frozenset[T], b: frozenset[T], n: int) -> list[frozenset[T]]:
    f = a - b
    return [f, f, a ^ b, a, frozenset()][:n]
@native
def table(a: frozenset[T], b: frozenset[T]) -> dict[frozenset[T], frozenset[T]]:
    return {a: b, a | b: a & b, a - b: a}
'''
INTS = '''
@native
def many(a: frozenset[int], b: frozenset[int], n: int) -> int:
    t = 0
    f = a
    for i in range(n):
        f = (f ^ b) - (a & b)
        g = f | a
        if g <= a:
            t += 1
        t += len(g - b)
    return t
@native
def ends(a: frozenset[int], b: frozenset[int]) -> int:
    return max(a | b) ^ min(a | b) ^ max(a) ^ min(b)
@native
def mask(n: int) -> list[frozenset[int]]:
    """Results that stay masks for a while and then are wanted whole, more of them one on the other than there may be"""
    f = frozenset(range(64))
    out = []
    for i in range(n):
        f = f - frozenset([i * 7 % 64]) if i % 3 else f | frozenset([i % 64])
        if i % 20 == 0:
            out.append(f)
    return out + [f]
'''


FILES, SEED = [], sys.argv[1] if sys.argv[1:] else ""


def load(kind, exact):
    src = SRC.replace("[T]", f"[{kind}]") + (INTS if kind == "int" else "")
    exec(src, plain := {"native": lambda f: f})
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(f"__fastpy_exact__ = {exact}\nfrom fastpy import native\n{src}")
    spec = importlib.util.spec_from_file_location(f"frozen_{kind[:5]}_{exact}", f.name)
    sys.modules[spec.name] = m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    FILES.append(f.name)                             # (read when the first function is called)
    return m, plain


def show(x):
    """With the order of sets, and the hash"""
    if isinstance(x, (set, frozenset)):
        return type(x).__name__, [show(y) for y in x], hash(frozenset(x)), isinstance(x, frozenset) and hash(x)
    return ("list" if hasattr(x, "append") else "tuple", [show(y) for y in x]) if isinstance(x, tuple) or hasattr(x, "append") else ("dict", [(show(k), show(v)) for k, v in x.items()]) if hasattr(x, "items") else (type(x).__name__, x)


def outcome(f, *args):
    try:
        return show(f(*args))
    except Exception as e:
        return repr(e)


ITEMS = {"int": [lambda r: r.randrange(64), lambda r: r.randint(-5, 70), lambda r: r.choice([-1, -2, 0, 2**40, 2**62, -2**63, 2**31, 64, 128]) + 0 * r.random().__trunc__(), lambda r: r.randrange(10**6)],
         "str": [lambda r: "".join(r.choice("abé") for _ in range(r.randrange(4)))], "tuple[int, str]": [lambda r: (r.randrange(5), r.choice(["x", "y", ""]))], "float": [lambda r: r.choice([0.5, -1.0, 3.0, 1e300, float(r.randrange(40))])]}


def main():
    from fastpy.core.runtime import runtime
    bad = calls = 0
    runs, lost = runtime().gil_count(), runtime().gil_lost()
    for kind, makers in ITEMS.items():
        for exact in False, True:
            m, plain = load(kind, exact)
            r = random.Random(f"{kind}{exact}{SEED}")
            for k in range(120):
                item = r.choice(makers)
                xs, ys, zs = ([item(r) for _ in range(r.choice([0, 1, 3, 5, 12, 40, 200]))] for _ in range(3))
                a, b, s = frozenset(xs), frozenset(ys if r.random() < .8 else xs), set(zs)
                fs = [frozenset(r.sample(xs + ys, min(len(xs + ys), r.randrange(6)))) for _ in range(r.randrange(1, 8))]
                zs = zs[:20]
                for name, args in [("ops", (a, b, s, zs)), ("tests", (a, b, s, zs)), ("sizes", (a, b)), ("changed", (a, b, s)), ("chain", (a, b, r.randrange(60))), ("same", (a, b)), ("keys", (fs,)), ("nested", (fs,)), ("back", (a, b)), ("back_own", (a, b, 5)), ("table", (a, b)),
                                   *([("ends", (a, b)), ("mask", (r.randrange(150),))] if kind == "int" else [])]:
                    calls += 1
                    x, y = outcome(plain[name], *args), outcome(getattr(m, name), *args)
                    if x != y:
                        bad += 1
                        if bad < 6:
                            print(f"FAILED {name} {kind} exact={exact} {str(args)[:200]}\n  {str(y)[:300]}\n  instead of\n  {str(x)[:300]}")
            f, g = frozenset(xs), frozenset(ys)
            got = m.back_own(f, g, 5)
            if got[0] is not got[1] or got[3] is not f:
                bad += 1
                print("FAILED: what was one object is no longer one")
    runs = runtime().gil_count() - runs
    if runs < calls * .9:
        bad += 1
        print(f"FAILED: only {runs} of {calls} calls without the GIL")
    if lost := runtime().gil_lost() - lost:
        bad += 1
        print(f"FAILED: {lost} calls began without the GIL and had to begin again with it")
    m, plain = load("int", False)
    x = frozenset(range(0, 60, 3)), frozenset(range(0, 64, 4))
    m.many(*x, 10)
    used = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if m.many(*x, 1000000) != plain["many"](*x, 2) * 500000 or (used := resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - used) > 20000:
        bad += 1
        print(f"FAILED: a million rounds need {used} KB, or are wrong")
    if left := runtime().own_count():
        bad += 1
        print("FAILED: left", left)
    print(f"test_frozen: {'FAILED' if bad else 'ok'}, {calls} calls, {runs} without the GIL")
    return bad


result = []
t = threading.Thread(target=lambda: result.append(main()))
t.start()
t.join()
for x in FILES:
    os.unlink(x)
sys.exit(result != [0])
