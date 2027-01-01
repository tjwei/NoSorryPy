"""The library of theorems (fastpy/theorems): where a theorem is used, where it may not be, and that a new one is picked up without telling the compiler.
Every program must print the same in Python, with the library and without it.  (python -m fastpy.theorems check proves the theorems again: that needs Lean.)"""
import json
import os
import subprocess
import sys
import tempfile

os.environ.pop("FASTPY_THEOREMS", None)
from fastpy.core import driver  # noqa: E402
from fastpy.theorems import rules  # noqa: E402

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def expect(what, good):
    global ok
    if not good:
        ok = False
        print("FAILED", what)


def run(src, **env):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "prog.py")
        with open(p, "w") as f:
            f.write(src)
        r = subprocess.run([sys.executable, p], capture_output=True, text=True, timeout=100, env={**os.environ, "PYTHONPATH": top, **env})
        return r.stdout, r.stderr.strip().splitlines()[-1:]


HEAD = "from __future__ import annotations\nfrom collections.abc import Iterator\nfrom fastpy import native\n"
EXACT = "__fastpy_exact__ = True\n"


def used(src, exact=True):
    """{function: names of the theorems that are used in it}, and the functions of the IR"""
    funcs, diags, m = driver.build(HEAD + (EXACT if exact else "") + src, soft=True, exact=exact)
    return sorted(u.rule.name for u in m.uses.values()), set(funcs or ())


expect("all theorems of the library are certified", {r.name for r in rules.every()} == set(rules.library()) and len(rules.library()) >= 10)

# ---- expressions: (the function, the theorems in it, calls)
RULES = {
    "distinct": ("def f(n: int, k: int) -> int:\n    return len(set(i * k % 50 for i in range(n)))", ["distinct"], ["f(20, 3)", "f(0, 1)", "f(9, 0)", "f(100, 7)"]),
    "far apart: the fast way gives up": ("def f(n: int, k: int) -> int:\n    return len(set(i * k for i in range(n)))", ["distinct"], ["f(20, 3)", "f(20, 1000)", "f(9, -100)", "f(3, 2**61)"]),
    "a set comprehension": ("def f(n: int, k: int) -> int:\n    return len({i * k % 9 for i in range(n)})", ["distinct"], ["f(20, 3)"]),
    "sum(range)": ("def f(n: int) -> int:\n    return sum(range(n))", ["sum_of_range"], ["f(10)", "f(0)", "f(-5)", "f(2**31)"]),
    "sum of a list": ("def f(n: int) -> int:\n    return sum([i * i for i in range(n)])", ["sum_of_list"], ["f(10)", "f(0)"]),
    "any": ("def f(xs: list[int], k: int) -> bool:\n    return any([x == k for x in xs])", ["any_of_list"], ["f([1, 2], 2)", "f([], 2)", "f([1], 3)"]),
    "all": ("def f(xs: list[int], k: int) -> bool:\n    return all([x < k for x in xs])", ["all_of_list"], ["f([1, 2], 2)", "f([], 2)", "f([1], 3)"]),
    "count": ("def f(xs: list[int], k: int) -> int:\n    return len([x for x in xs if x > k])", ["count"], ["f([1, 2, 5], 1)", "f([], 2)"]),
    "least": ("def f(xs: list[int]) -> int:\n    return sorted(xs)[0]", ["least_of_sorted"], ["f([3, 1, 2])", "f([7])", "f([])"]),
    "greatest": ("def f(xs: list[int]) -> int:\n    return sorted(xs)[-1]", ["greatest_of_sorted"], ["f([3, 1, 2])", "f([-7])", "f([])"]),
    "x in list": ("def f(xs: list[int], k: int) -> bool:\n    return k in [x % 10 for x in xs]", ["in_list"], ["f([13, 25], 5)", "f([], 5)", "f([1], 5)"]),
    # where a theorem would change what can be seen
    "an item that raises must raise": ("def f(xs: list[int], k: int) -> bool:\n    return any([k // x > 1 for x in xs])", [], ["f([1, 0], 5)", "f([1, 2], 5)"]),
    "an item that prints must print": ("def g(x: int) -> bool:\n    print('g', x)\n    return x > 1\n@native\ndef f(xs: list[int]) -> bool:\n    return any([g(x) for x in xs])", [], ["f([1, 2, 3])"]),
    "another len": ("def f(n: int) -> int:\n    return len([i for i in range(n) if i > 2])\ndef len(x): return 77", [], ["f(5)"]),
    "another sum": ("def f(n: int) -> int:\n    sum = max\n    return sum(range(n))", [], ["f(5)"]),
}
for name, (src, want, calls) in RULES.items():
    src = "@native\n" + src + "\n"
    got, _ = used(src)
    expect(f"{name}: uses {got}, not {want}", got == want)
    text = src + "\nfor c in " + repr(calls) + ":\n    try:\n        print(c, eval(c))\n    except Exception as e:\n        print(c, type(e).__name__, e)\n"
    plain = run(HEAD + EXACT + text, FASTPY_MODE="off")
    expect(f"{name}: the program itself {plain[1]}", not plain[1])
    for env in ({}, {"FASTPY_THEOREMS": "off"}):
        now = run(HEAD + EXACT + text, **env)
        expect(f"{name} {env}\n  Python {plain}\n  native {now}", now == plain)

# ---- loops over generators: what is printed is the same, and there is a version without a generator object
TREE = '''
@native
class Tree:
    left: Tree | None
    value: int
    right: Tree | None
    def __init__(self, left: Tree | None, value: int, right: Tree | None) -> None:
        self.left = left
        self.value = value
        self.right = right
    def __iter__(self) -> Iterator[int]:
        if self.left:
            yield from self.left
        yield self.value
        if self.right:
            yield from self.right
def tree(a, b):
    return Tree(tree(a, (a + b) // 2), (a + b) // 2, tree((a + b) // 2 + 1, b)) if a < b else None
def shown(f, *a):
    try:
        print(f.__name__, f(*a))
    except Exception as e:
        import traceback
        print(f.__name__, type(e).__name__, e, [t.line for t in traceback.extract_tb(e.__traceback__) if "native_" not in t.name and t.filename == __file__][-2:])
'''
PUSH = {
    "leaving in every way": '''
@native
def stops(t: Tree, k: int) -> int:
    s = 0
    for v in t:
        if v == k: break
        s += v
    else:
        s = -s
    return s
@native
def finds(t: Tree, k: int) -> int:
    for v in t:
        if v * v > k: return v
    return -1
@native
def fails(t: Tree, k: int) -> int:
    s = 0
    for v in t:
        s += 100 // (v - k)
    return s
@native
def pairs(t: Tree, k: int) -> int:
    s = 0
    for v in t:
        for w in t:
            if w > v: break
            if v + w == k: continue
            s = s * 3 % 1000003 + w
        s += v
    return s
for f in stops, finds, fails, pairs:
    for k in -1, 0, 5, 300: shown(f, tree(0, 20), k)
''',
    "a generator that raises": '''
@native
def g(n: int, bad: int) -> Iterator[int]:
    for i in range(n):
        yield 100 // (bad - i)
@native
def f(n: int, bad: int, xs: list[int]) -> int:
    s = 0
    try:
        for v in g(n, bad):
            xs.append(v)
            s += v
    except ZeroDivisionError:
        s += 1000000
    return s
@native
def h(n: int, bad: int) -> int:
    s = 0
    for v in g(n, bad): s += v
    return s
for n, bad in (5, 9), (5, 3), (0, 0), (1, 0):
    xs = []
    print(f(n, bad, xs), xs)
    shown(h, n, bad)
''',
    "objects, and variables of the loop afterwards": '''
@native
def words(n: int, xs: list[str]) -> Iterator[str]:
    for i in range(n):
        yield xs[i % len(xs)] + str(i)
@native
def f(n: int, xs: list[str], stop: str) -> str:
    w = 'none'
    out = ''
    last = ''
    for w in words(n, xs):
        out += w
        if w == stop: break
        last = w
    return out + '|' + w + '|' + last
for n in 0, 1, 7:
    for s in 'a0', 'b4', 'q': print(f(n, ['a', 'b', 'c'], s))
''',
    "what the body changes is seen by the generator": '''
@native
def rest(t: Tree, most: int) -> Iterator[int]:
    n = 0
    while t.value < most and n < 50:
        n += 1
        t.value += 1
        yield t.value
        if t.left: yield t.left.value
@native
def f(t: Tree, most: int) -> int:
    s = 0
    for v in rest(t, most):
        s = s * 7 % 100003 + v
        if v % 3 == 0: t.left = t.right
        if v % 5 == 0: t.value -= 2
        if v % 11 == 0: t.left = None
    return s
@native
def grow(t: Tree) -> int:
    n = 0
    for v in t:
        n += 1
        if n < 40 and t.right: t.right = Tree(t.right, v + n, None)
    return n
t = tree(0, 5)
for i in 10, 20, 30, 30: print(f(t, i), t.value, t.left is None)
print(grow(tree(0, 5)), grow(tree(0, 1)))
''',
    "generators in generators": '''
@native
def up(n: int) -> Iterator[int]:
    for i in range(n): yield i
@native
def squares(n: int, odd: bool) -> Iterator[int]:
    for v in up(n):
        if odd and v % 2 == 0: continue
        if v > 20: return
        yield v * v
@native
def deep(n: int) -> Iterator[int]:
    if n > 0:
        yield n
        yield from deep(n - 1)
        yield from squares(n, True)
        yield -n
@native
def f(n: int, most: int) -> int:
    s = 0
    for v in deep(n):
        s = (s * 31 + v) % 1000003
        for w in squares(v, False):
            s += w
            if s > most: return -s
    return s
for n in 0, 1, 5, 9: print(f(n, 10**9), f(n, 900000))
''',
    "too deep": '''
@native
def down(n: int) -> Iterator[int]:
    yield n
    yield from down(n + 1)
@native
def f(most: int) -> int:
    s = 0
    for v in down(0):
        s += v
        if v == most: break
    return s
print(f(100))
try:
    f(-1)
except RecursionError as e:
    print('RecursionError')
print(f(200))
''',
}
ONLY_EXACT = {
    "a number that does not fit, in the body and in the generator": '''
@native
def powers(n: int, b: int) -> Iterator[int]:
    x = 1
    for i in range(n):
        print('made', i)
        yield x
        x = x * b
@native
def f(n: int, b: int, k: int) -> int:
    s = 1
    for v in powers(n, b):
        print('seen', v)
        s = s * k + v
    return s
@native
def tot(t: Tree, k: int) -> int:
    s = 1
    for v in t:
        s = s * k + v
        if s % 1000 == 999: break
    return s
for a in (5, 3, 2), (30, 10, 1), (30, 1, 10), (30, 100, 100): print(f(*a))
for k in 1, 2, 3, 100: print(tot(tree(0, 50), k))
''',
    "a method and a function that are replaced during the loop": '''
@native
def g(n: int) -> Iterator[int]:
    yield n
    if n > 0:
        yield from g(n - 1)
@native
def change(k: int) -> None:
    other(k)
def other(k):
    if k == 2: globals()['g'] = lambda n: iter([70 + n, 80])
    if k == 3: Tree.__iter__ = lambda self: iter([self.value, 1000])
@native
def f(t: Tree, k: int) -> int:
    s = 0
    for v in g(4):
        s = s * 100 % 1000000007 + v
        change(v if v == k else 0)
    for v in t:
        s = s * 100 % 1000000007 + v
        change(v if v == k else 0)
    for v in t: s = s * 100 % 1000000007 + v
    return s
old, it = g, Tree.__iter__
for k in 9, 2, 3, 9:
    print(f(tree(0, 7), k))
    g, Tree.__iter__ = old, it
print(f(tree(0, 7), 9))
''',
}
for exact in True, False:
    for name, src in {**PUSH, **(ONLY_EXACT if exact else {})}.items():
        src = TREE + src
        _, funcs = used(src, exact)
        expect(f"{name}: no generator objects", any("$push" in f for f in funcs))
        text = HEAD + (EXACT if exact else "") + src
        plain = run(text, FASTPY_MODE="off")
        expect(f"{name}: the program itself {plain[1]}", not plain[1])
        for env in ({}, {"FASTPY_THEOREMS": "off"}, *([{"FASTPY_CHECK_RANGES": "1"}] if exact else [])):
            now = run(text, **env)
            if now != plain:
                expect(f"{name} exact={exact} {env} {now[1]}", False)
                print(*[f"  Python {a[:200]}\n  native {b[:200]}" for a, b in zip(plain[0].splitlines(), now[0].splitlines()) if a != b][:1], sep="\n")

_, funcs = used(TREE + "@native\ndef f(t: Tree, n: int) -> int:\n    s = 0\n    for i in range(n):\n        for v in t:\n            s += v * i\n    return s\n")
expect("a loop inside of another one", any(n.startswith("f$loop") for n in funcs))

# ---- a new theorem, in a directory of its own.  (The certificate is written here as if Lean had accepted the proof; `check` is what does that.)
NEW = '''"""Twice the number of items."""


def before(xs: Items[int]) -> int:
    return len(list(xs)) * 2


def after(xs: Items[int]) -> int:
    n = 0
    for x in xs:
        n = n + 2
    return n
'''
PROGRAM = "@native\ndef f(n: int) -> int:\n    return len(list(i * 3 for i in range(n))) * 2\n"
with tempfile.TemporaryDirectory() as d:
    def write(name, text):
        with open(os.path.join(d, name), "w") as f:
            f.write(text)

    def now():
        rules._library.clear()
        return used(PROGRAM)[0]
    os.environ["FASTPY_THEOREMS"] = d
    expect("before it is there", "twice" not in now())
    write("twice.py", NEW)
    write("twice.lean", "theorem proof : Statement := sorry\n")
    expect("not proved, so not used", "twice" not in now())
    rule = next(r for r in rules.every() if r.name == "twice")
    write(rules.CERTIFICATES, json.dumps({"twice": {"key": rules.key(rule), "gain": 2.0}}))
    expect(f"used as soon as it is certified: {now()}", "twice" in now())
    write("twice.py", NEW.replace("n + 2", "n + 3"))
    expect("changed after it was proved, so not used", "twice" not in now())
    write("twice.py", NEW)
    write("twice.lean", "theorem proof : Statement := by simp\n")
    expect("the proof was changed, so not used", "twice" not in now())
    write("twice.lean", "theorem proof : Statement := sorry\n")
    write(rules.CERTIFICATES, json.dumps({"twice": {"key": rules.key(rule), "gain": 1.0}}))
    expect("not faster, so not used", "twice" not in now())
print("test_theorems: all passed" if ok else "test_theorems: FAILED")
sys.exit(not ok)
