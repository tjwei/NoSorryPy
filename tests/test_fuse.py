"""Two loops that become one (fastpy/core/fuse.py): one small program for each condition of the theorem `fuse`, and Lean looks at the proof of each case.  More of them, at random: fuzz_fuse.py

Each program runs as it is, by default and in exact mode; `loops` tells how many lists disappear, `left` how often the new loop gives up and the code as written does it."""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_fuse import HEAD, c_backend  # noqa: E402
from fuzz_stack import run  # noqa: E402
from fastpy.core import driver, fuse  # noqa: E402
from fastpy.theorems import effects  # noqa: E402
from fastpy.theorems.certify import AXIOMS, LEAN  # noqa: E402

FAILED, CASES, PROOFS = [], [], []
SEEN = {"read": 0, "bail": 0}
MADE, WHY = [], []


def watch(what):
    SEEN[what] += 1


def fuse_(*a, old=fuse.fuse):
    r = old(*a)
    MADE.extend(r[0])
    WHY.extend(w for _, _, w in r[1])
    return r


fuse.fuse, fuse.WATCH = fuse_, watch
GONE = '''
@native
class Gone:
    n: int
    def __init__(self, n: int):
        self.n = n
    def __del__(self):
        KEPT.append(self.n)
'''


LATE = '''
class Late:
    """Python's; when it goes away, a number changes that the loop may be reading"""
    def __init__(self, v, k):
        self.v, self.k = v, k
    def __del__(self):
        self.v.x += self.k

def late(v: V, n: int) -> list[object]:
    return [Late(v, 10 ** (k + 1)) for k in range(n)]

def one(v: V) -> object:
    return Late(v, 1000)

def change(v):
    global sq
    v.x += 1
    sq = lambda k: -k
'''


def case(name, src, calls, loops, left=0, why=None, exact=None, only=None, last=""):
    """exact: loops in exact mode if not the same; only: "exact" where the default gives an exception instead of a large number"""
    CASES.append((name, src, calls, loops, left, why, loops if exact is None else exact, only, last))


ONE = "def f(n: int, m: int) -> int:\n    s = 0\n    for y in [i * i for i in range(n)]:\n        s += y%s\n    return s"
VS = "[V(3, 1.5), V(1, -2.0), W(4, 8.0), V(7, 0.5)]"
# ---- what becomes one loop
case("directly", ONE % "", "f(5, 0), f(0, 0), f(-1, 0)", 1)
case("by a name", "def f(n: int) -> int:\n    ys = [i * 3 for i in range(n) if i % 2 == 1]\n    s = 1\n    for y in ys:\n        s = s * 5 + y\n    return s", "f(9), f(1)", 1)
case("in a function", "def f(xs: list[int]) -> int:\n    return total([x + 1 for x in xs])", "f([1, 2, 3]), f([])", 1)
case("text", "def f(xs: list[int]) -> str:\n    return names([str(x) for x in xs])", "f([1, 22, 3]), f([])", 1)
case("objects", "def f(n: int) -> int:\n    return objs([V(i, 0.5) for i in range(n)])", "f(6)", 1)
case("objects that exist", f"def f(vs: list[V]) -> int:\n    return objs([v for v in vs])", f"f({VS}), f([])", 1)
case("tuples", "def f(vs: list[V]) -> object:\n    r = pick([(v, v.half(), v.x) for v in vs], 0.0)\n    if r is None:\n        return None\n    return r[2], r[1], r[0]", f"f({VS}), f([])", 1)
case("a tuple that is kept", "def f(vs: list[V]) -> object:\n    r = best([(v, v.half(), i) for i, v in enumerate(vs)])\n    return None if r is None else (r[2], r[1], r[0])\n@native\ndef best(ys: list[tuple[object, float | None, int]]) -> tuple[object, float | None, int] | None:\n    r: tuple[object, float | None, int] | None = None\n    for y in ys:\n        t = y[1]\n        if t is not None and (r is None or t < r[1]):\n            r = y\n    return r", f"[f({VS}) for _ in range(300)][-1], f([])", 1)
case("enumerate", "def f(xs: list[int]) -> int:\n    s = 0\n    for k, y in enumerate([x * 2 for x in xs]):\n        s += k * y\n    return s", "f([5, 6, 7])", 1)
case("a list of a list", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [q + 1 for q in [w * 2 for w in xs]]:\n        s += y\n    return s", "f([5, 6, 7])", 1)
case("in a loop", "def f(n: int) -> int:\n    s = 0\n    for k in range(4):\n        for y in [i + k for i in range(n)]:\n            s = s * 3 + y\n    return s", "f(5), f(0)", 1)
case("again and again", "def f(n: int) -> int:\n    s = 0\n    for y in [i + 1 for i in range(n)]:\n        s += y\n    for y in [i + 2 for i in range(n)]:\n        s = s * 2 + y\n    return s", "f(5)", 2)
case("the last item is still there", "def f(vs: list[V]) -> object:\n    y = V(0, 0.0)\n    for y in [v.copy() for v in vs]:\n        pass\n    return y", f"f({VS}), f([])", 1)
# ---- either side ends with an exception: which one comes first, and what was changed before
case("an exception in the item", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [10 // x for x in xs]:\n        s += y\n    return s", "f([1, 2]), f([5, 0, 1])", 1, 1)
case("an exception in the body", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [x - 1 for x in xs]:\n        s += 10 // y\n    return s", "f([3, 2]), f([3, 1, 2])", 1, 1)
case("one in each", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [bad(x) for x in xs]:\n        s += 10 // y\n    return s", "f([3, 2]), f([0, 4]), f([4, 0]), f([0, 1])", 1, 3)
case("one that is caught", "def f(xs: list[int]) -> object:\n    s = 0\n    try:\n        for y in [bad(x) for x in xs]:\n            s += 10 // y\n    except ValueError:\n        return s, 'value'\n    except ZeroDivisionError:\n        return s, 'zero'\n    return s, ''", "f([3, 2]), f([5, 4]), f([0, 4]), f([5, 0])", 1, 3)
case("raised", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [x + 1 for x in xs]:\n        if y > 5:\n            raise KeyError(y)\n        s += y\n    return s", "f([3, 2]), f([3, 5, 6])", 0, 0, exact=1)
# ---- ends early
case("stops, and the items are certain", "def f(n: int, k: int) -> int:\n    for y in [i ^ 3 for i in range(n)]:\n        if y > k:\n            return y\n    return -1", "f(9, 3), f(9, 100), f(0, 0)", 1)
case("stops, but an item may fail", "def f(xs: list[int], k: int) -> int:\n    for y in [10 // x for x in xs]:\n        if y > k:\n            return y\n    return -1", "f([1, 2], 3), f([1, 0], 3)", 0, why="it may stop early")
case("stops, but a call may not end", "def f(xs: list[int], k: int) -> int:\n    s = 0\n    for y in [forever(x) for x in xs]:\n        if y >= k:\n            break\n        s += 1\n    return s", "f([1, 2], 3), f([1, 0], 0)", 0, why="it may stop early")
case("the body may never end, and an item fails", "def spin(k: int) -> int:\n    n = 0\n    while k == 10:\n        n ^= 1\n    return n\n@native\ndef f(xs: list[int]) -> int:\n    s = 0\n    for y in [10 // x for x in xs]:\n        s += spin(y)\n    return s", "f([2, 5]), f([1, 0])", 0, why="not certain that spin ends")
# ---- numbers without limit
case("a large number in the item", "def f(xs: list[int], k: int) -> int:\n    s = 0\n    for y in [x * k for x in xs]:\n        s += y\n    return s", "f([1, 2, 3], 5), f([1, 2, 3, 4], 4000000000000000000)", 1, 1, only="exact")
case("a large number in the body", "def f(xs: list[int], k: int) -> int:\n    s = 0\n    for y in [x + 1 for x in xs]:\n        s = s * k + y\n    return s", "f([1, 2, 3], 5), f([1, 2, 3, 4], 4000000000000000000)", 1, 1, only="exact")
case("a large number, and something was changed before", "def f(xs: list[int], k: int) -> int:\n    KEPT.append(k)\n    s = 0\n    for y in [x * k for x in xs]:\n        s += y\n    KEPT.append(s)\n    return s", "f([1, 2, 3], 5), f([1, 2, 3, 4], 4000000000000000000), KEPT[:]", 1, 1, only="exact")
# ---- a loop that others can see
case("the items change something", "def f(vs: list[V]) -> int:\n    s = 0\n    for y in [v.step() for v in vs]:\n        s = s * 2 + y\n    return s", f"f({VS})", 0, why="changes")
case("the body changes something", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [x + 1 for x in xs]:\n        xs[0] = y\n        s += y\n    return s", "f([1, 2, 3])", 0, why="changes")
case("the body changes what the items read", "def f(vs: list[V]) -> int:\n    s = 0\n    for y in [v.x + vs[0].x for v in vs]:\n        vs[0].x = y\n        s += y\n    return s", f"f({VS})", 0, why="changes")
case("the body prints", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [bad(x) for x in xs]:\n        print(y)\n        s += y\n    return s", "f([1, 2]), f([1, 4])", 0)
case("something changes in between", "def f(xs: list[int]) -> int:\n    s = 0\n    ys = [x + 1 for x in xs]\n    xs[0] = 100\n    for y in ys:\n        s += y\n    return s, xs[0]".replace("-> int", "-> object"), "f([1, 2, 3])", 0, why="changes")
case("a class that is not known", "def f(vs: list[object]) -> object:\n    r: object = None\n    for y in [v.add(2) for v in vs]:\n        r = y\n    return r, len(KEPT)", f"f({VS}), f([V(1, 1.0), Other(5)])", 1, None)
case("one in a function that is called", "def ask(o: object, k: int) -> int:\n    o.add(k)\n    return 10 // k\n@native\ndef f(o: object, xs: list[int]) -> int:\n    s = 0\n    for y in [ask(o, x) for x in xs]:\n        s += y\n    return s", "f(V(1, 1.0), [1, 2]), f(Other(5), [1, 2]), f(Other(6), [3, 0]), KEPT[:]", 0)
# ---- somebody else needs the list
case("used later", "def f(xs: list[int]) -> int:\n    ys = [x + 1 for x in xs]\n    s = 0\n    for y in ys:\n        s += y\n    return s + len(ys)", "f([1, 2])", 0, why="used later")
case("kept", "def f(xs: list[int]) -> object:\n    ys = [x + 1 for x in xs]\n    KEPT.append(ys)\n    s = 0\n    for y in ys:\n        s += y\n    return s, KEPT[-1]", "f([1, 2])", 0)
case("used by the function that gets it", "def f(xs: list[int]) -> int:\n    return twice([x + 1 for x in xs])", "f([1, 2])", 0, why="used later")
case("read only sometimes", "def f(xs: list[int], c: bool) -> int:\n    ys = [10 // x for x in xs]\n    s = 0\n    if c:\n        for y in ys:\n            s += y\n    return s", "f([1, 2], True), f([1, 2], False), f([1, 0], False)", 0, why="no loop reads it")
case("read twice", "def f(xs: list[int]) -> int:\n    ys = [x + 1 for x in xs]\n    s = 0\n    for y in ys:\n        s += y\n    for y in ys:\n        s = s * 3 + y\n    return s", "f([1, 2])", 0, why="used later")
case("a loop in the loop", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [x + 1 for x in xs]:\n        for k in range(y):\n            s += k\n    return s", "f([1, 2, 5])", 0, why="a loop in the loop")
# ---- variables
case("the same name for both", "def f(xs: list[int]) -> int:\n    s = 0\n    x = 7\n    for x in [x + s for x in xs]:\n        s += x\n    return s * 100 + x", "f([1, 2, 5]), f([])", 0, why="variable")
case("the body changes what the item needs", "def f(xs: list[int]) -> int:\n    s = 1\n    for y in [x * s for x in xs]:\n        s += y\n    return s", "f([1, 2, 5])", 0, why="variable")
# ---- objects with __del__
case("with __del__", "def f(n: int) -> int:\n    s = 0\n    for y in [Gone(i) for i in range(n)]:\n        s += y.n\n    KEPT.append(-1)\n    return s", "f(3), KEPT[:]", 0, last=GONE)
case("other classes have a __del__", ONE % "", "f(5, 0)", 1, last=GONE)
case("a class with __del__ in a list that somebody else has", "def f(xs: list[Gone]) -> int:\n    s = 0\n    for y in [g.n for g in xs]:\n        s += y\n    KEPT.append(-1)\n    return s", "f([Gone(3), Gone(5)]), KEPT[:]", 0, last=GONE)
case("a list that somebody else has", "def f(vs: list[object]) -> object:\n    r: object = None\n    for y in [v.add(2) for v in vs]:\n        r = y\n    return r", f"f({VS})", 1, None)
case("a list that nobody else has", "def f(vs: list[object]) -> object:\n    r: object = None\n    for y in [v.add(2) for v in vs[1:]]:\n        r = y\n    return r", f"f({VS})", 1, None, exact=-1)
case("what a variable holds goes away in the loop", "def f(vs: list[V], us: list[object]) -> int:\n    y: object = one(vs[0])\n    s = 0\n    for y in [v for v in us]:\n        s = s * 3 + vs[0].x\n    return s", f"f({VS}, [1, None, 2])", 1, 0, last=LATE)
case("what a variable holds goes away, and changes the items", "def f(vs: list[V]) -> object:\n    y: object = one(vs[0])\n    s = 0\n    for y in [sq(vs[0].x) for v in vs]:\n        s = s * 3 + vs[0].x\n    return y, s", f"f({VS})", 1, 0, last=LATE)
case("what the items are made from goes away before the other loop", "def f(vs: list[V]) -> int:\n    s = 0\n    for y in [2 if o is None else 3 for o in [p for p in late(vs[0], 3)]]:\n        s = s * y + vs[0].x\n    return s", f"f({VS})", 1, 0, last=LATE)
# ---- a function gets another meaning
case("replaced", "def f(xs: list[int]) -> int:\n    s = 0\n    for y in [sq(x) for x in xs]:\n        s += y\n    return s", "f([1, 2]), swap('sq', lambda k: KEPT.append(k) or -k), f([1, 2]), KEPT[:]", 1, None)
case("a method is replaced", "def f(vs: list[V]) -> int:\n    s = 0\n    for y in [v.inv() for v in vs]:\n        s += y\n    return s", f"f({VS}), setattr(V, 'inv', lambda self: KEPT.append(self.x) or 1000), f({VS}), KEPT[:]", 1, None, exact=-1)          # (exact: the name is known as replaced since the run before)
case("replaced just before the loop", "def f(vs: list[V]) -> int:\n    s = 0\n    change(vs[0])\n    for y in [sq(v.x) for v in vs]:\n        s = s * 3 + y\n    return s", f"f({VS})", 1, None, exact=-1, last=LATE)
case("other types for the variable", "def f(xs: list[int], us: list[float], vs: list[V]) -> object:\n    y: object = None\n    for y in xs:\n        KEPT.append(y)\n    z: float | None = None\n    for z in us:\n        pass\n    w: V | None = None\n    for w in vs:\n        pass\n    a: object = 0\n    for a in [x * 0.5 for x in xs]:\n        pass\n    b: object = 0\n    for b in range(3):\n        KEPT.append(b)\n    return y, z, w, a, b", f"f([1, 2], [0.5], {VS}), f([], [], []), KEPT[:]", 1, None)
# ---- after the loop, and names that others can see
case("the rest goes to Python", "def f(xs: list[int], k: int) -> int:\n    s = 0\n    for y in [x + 1 for x in xs]:\n        s += y\n    KEPT.append(s)\n    return s * k * k", "f([1, 2, 3], 5), f([1, 2, 3], 4000000000000000000), KEPT[:]", 1, 0, only="exact")
case("closures", "def f(xs: list[int]) -> int:\n    ys = [x + 1 for x in xs]\n    s = 0\n    for y in ys:\n        s += y\n    g = lambda: len(ys)\n    return s + g()", "f([1, 2, 3])", 0, why="")

TAIL = '''
def swap(n, v):
    globals()[n] = v

def show(x):
    if isinstance(x, (V, Other)):
        return type(x).__name__, x.x, repr(getattr(x, "y", None))
    if isinstance(x, tuple) or hasattr(x, "append"):
        return [show(y) for y in x]
    return repr(x)

for t in CALLS:
    try:
        print(t, show(eval(t)))
    except Exception as e:
        print(t, type(e).__name__, e)
gc.collect()
'''


def check(ok, what):
    if not ok:
        FAILED.append(what)
        print("FAILED", what)


def needed(text, src):
    """Without the functions of HEAD that src does not use (each would be compiled every time)"""
    first, *more = text.split("\n@native\ndef ")
    return first + "".join("\n@native\ndef " + x for x in more if re.search(rf"\b{x.split('(')[0]}\b", src))


def split(s):
    """The calls, at the commas outside of brackets"""
    out, d = [""], 0
    for c in s:
        d += (c in "([") - (c in ")]")
        if c == "," and d == 0:
            out.append("")
        else:
            out[-1] += c
    return [x.strip() for x in out]


def lean():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "fuse.lean")
        with open(path, "w") as f:
            f.write(effects.library() + "\n" + "\n".join(p.text(f"f{k}") for k, (_, p) in enumerate(PROOFS)))
        try:
            r = subprocess.run(["lean", "+" + LEAN, path], capture_output=True, text=True, timeout=300)
        except OSError:
            print("(Lean is not installed: the proofs were not looked at)")
            return
    said = r.stdout + r.stderr
    good = {int(x[1]) for x in re.finditer(r"'f(\d+)_\w+' (does not depend on any axioms|depends on axioms: \[([^\]]*)\])", said) if set((x[3] or "").replace("\n", "").replace(" ", "").split(",")) - {""} <= AXIOMS}
    for k, (name, _) in enumerate(PROOFS):
        check(k in good, f"Lean, {name}: {next((x for x in said.splitlines() if 'error' in x), 'no answer')}")
    return len(PROOFS)


def main():
    n = 0
    for back in ["llvm"] + ["c"] * ("c" in sys.argv[1:]):
        if back == "c":
            c_backend()
        for mode in ("", "exact"):
            for k, (name, src, calls, loops, left, why, exact, only, last) in enumerate(CASES):
                if only and mode != only or back == "c" and left is None:
                    continue
                what = f"{name} ({mode or 'default'}{', C' if back == 'c' else ''})"
                text = needed(HEAD % ("__fastpy_exact__ = True" if mode else "", last), src) + f"\n@native\n{src}\nCALLS = {split(calls)!r}\n" + TAIL
                MADE.clear()
                WHY.clear()
                SEEN.update(read=0, bail=0)
                want, got = run(text, False, f"fuse_{os.getpid()}_a{k}{mode}{back}"), run(text, True, f"fuse_{os.getpid()}_b{k}{mode}{back}")
                n += 3
                check(got == want, f"{what}:\n--- Python\n{want}--- here\n{got}")
                made = len({(u.f, u.line) for u in MADE})
                wish = exact if mode else loops
                check(wish < 0 or made == wish, f"{what}: {made} loops became one, not {wish} {WHY}")
                check(left is None or SEEN["bail"] == left, f"{what}: left {SEEN['bail']} times, not {left}")
                if why:
                    n += 1
                    check(any(why in w for w in WHY), f"{what}: why not? {WHY}")
                if back == "llvm":
                    PROOFS.extend((what, p) for u in MADE for p in u.sides)
    n += lean() or 0
    print(f"test_fuse: {n - len(FAILED)} of {n} checks ok" if FAILED else f"test_fuse: {n} checks ok")
    return bool(FAILED)


if __name__ == "__main__" and "-k" in sys.argv:     # only those with this in their names
    CASES[:] = [c for c in CASES if sys.argv[sys.argv.index("-k") + 1] in c[0]]
if __name__ == "__main__":
    sys.exit(main())
