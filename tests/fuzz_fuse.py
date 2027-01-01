"""Random programs with lists that only one loop reads (fastpy/core/fuse.py), and with lists that something else needs as well.  Compared with Python: results, exceptions, what is printed,
changed or kept, and how often every object is referred to.

    fuzz_fuse.py FIRST COUNT [exact] [c]        c: with the C compiler as back end

The last line tells how many loops became one, how often such a loop came to its end, and how often it was left for the code as written."""
import ctypes
import os
import random
import re
import signal
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_stack import run  # noqa: E402
from fastpy.core import driver, fuse  # noqa: E402

HEAD = '''from __future__ import annotations
import gc
import sys
from fastpy import native
%s

@native
class V:
    x: int
    y: float
    def __init__(self, x: int, y: float):
        self.x = x
        self.y = y
    def add(self, k: int) -> int:
        return self.x + k
    def half(self) -> float | None:
        if self.x %% 3 == 0:
            return None
        return self.y / 2.0
    def inv(self) -> int:
        return 100 // self.x
    def big(self) -> int:
        return self.x * 4611686018427387904
    def step(self) -> int:
        self.x += 1
        return self.x
    def note(self) -> int:
        KEPT.append(self.x)
        return self.x
    def me(self) -> V:
        return self
    def copy(self) -> V:
        return V(self.x + 1, self.y)

@native
class W(V):
    def add(self, k: int) -> int:
        return self.x - k

class Other:
    """Python's"""
    def __init__(self, x):
        self.x = x
    def add(self, k):
        KEPT.append(k)
        return self.x + 2 * k
    def __del__(self):
        KEPT.append(("gone", self.x))
%s
KEPT: list[object] = []
SEEN: list[int] = []

@native
def first(ys: list[tuple[V, int]]) -> tuple[V, int] | None:
    best: tuple[V, int] | None = None
    for y in ys:
        if best is None or y[1] < best[1]:
            best = y
    return best

@native
def pick(ys: list[tuple[object, float | None, int]], lim: float) -> tuple[object, float | None, int] | None:
    r: tuple[object, float | None, int] | None = None
    for y in ys:
        t = y[1]
        if t is not None and t > lim:
            if r is None or t < r[1]:
                r = y
    return r

@native
def total(ys: list[int]) -> int:
    s = 0
    for y in ys:
        s += y
    return s

@native
def twice(ys: list[int]) -> int:
    s = 0
    for y in ys:
        s += y
    return s + len(ys)

@native
def find(ys: list[int], k: int) -> int:
    for y in ys:
        if y > k:
            return y
    return -1

@native
def loud(ys: list[int]) -> int:
    s = 0
    for y in ys:
        SEEN.append(y)
        s += 1
    return s

@native
def ratio(ys: list[int], k: int) -> int:
    s = 0
    for y in ys:
        s += k // y
    return s * 2

@native
def names(ys: list[str]) -> str:
    r = ""
    for y in ys:
        r += y + ","
    return r

@native
def objs(ys: list[V]) -> int:
    s = 0
    for y in ys:
        s += y.x
    return s

@native
def bump(ys: list[V]) -> int:
    s = 0
    for y in ys:
        s += y.step()
    return s

@native
def sq(k: int) -> int:
    return k * k + 1

@native
def bad(k: int) -> int:
    if k == 4:
        raise ValueError("four")
    return k

@native
def forever(k: int) -> int:
    while k > 0:
        k //= 2
    return k
'''

TAIL = '''
def refs(x):
    return sys.getrefcount(x)

def show(x):
    if isinstance(x, (V, Other)):
        return type(x).__name__, x.x, repr(getattr(x, "y", None))
    if isinstance(x, tuple) or hasattr(x, "append"):
        return [show(y) for y in x]
    return repr(x)

def go():
    gc.disable()
    for name, f in FUNCS:
        for k, (n, m, u) in enumerate(((5, 2, 0.25), (0, 3, 1.0), (9, 0, -1.0), (3, 4000000000000000000, 0.0), (6, -3, 2.0))):
            vs = [V(3, 1.5), V(1, -2.0), W(4, 8.0), V(7, 0.5), V(5, 5.0)][:n]
            os = [*vs, *([Other(2)] if k % 2 else [])]
            xs = [7, 2, 9, m, 5, 3][:n]
            ss = ["a", "bcd", "", "ef"][:n]
            for again in range(2):
                try:
                    r = show(f(vs, os, xs, ss, n, m, u))
                except Exception as e:
                    r = type(e).__name__, str(e)
                r = r, [refs(x) for x in vs], [refs(x) for x in os], [show(x) for x in (vs, os, xs, ss)], show(KEPT), show(SEEN)
                print(name, k, r)
                KEPT.clear()
                SEEN.clear()
'''


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.n = 0

    def ch(self, *xs):
        return self.r.choice(xs)

    def new(self, x):
        self.n += 1
        return f"{x}{self.n}"

    def int_(self, x, kind, d=0):
        """An int made of the variable x"""
        r = self.r.random()
        if kind == "v":
            return self.ch(f"{x}.x", f"{x}.x", f"{x}.add(m)", f"{x}.add(2)", f"{x}.inv()", f"{x}.copy().x", f"{x}.me().x * 2", *([f"{x}.big()", f"{x}.step()", f"{x}.note()", f"sq({x}.x)", f"bad({x}.x)"] if r < 0.4 else []))
        if kind == "s":
            return self.ch(f"len({x})", f"len({x}) - 1", f"len({x} + 'q')")
        return self.ch(x, f"{x} * {x}", f"{x} + a", f"{x} - 3", f"{x} % 5", f"sq({x})", *([f"{x} * m", f"bad({x})", f"10 // {x}", f"xs[{x}]", f"{x} * 4611686018427387904", f"forever({x})", f"int(u) + {x}"] if r < 0.4 else []))

    def source(self):
        """(what the first loop runs over, the kind of its items)"""
        return self.ch(("vs", "v"), ("vs", "v"), ("xs", "i"), ("range(n)", "i"), ("range(1, n)", "i"), ("range(n, 0, -1)", "i"), ("ss", "s"), ("range(0, n, 2)", "i"))

    def comp(self, want):
        """A comprehension whose items are of the kind `want`"""
        it, k = self.source()
        x = self.new("e")
        more = self.ch("", "", "", f" if {self.int_(x, k)} > {self.ch('2', 'a', 'm')}")
        if self.r.random() < 0.12:
            it2, k2 = self.source()
            y = self.new("e")
            more = f" for {y} in {it2}" + more
            if self.r.random() < 0.5:
                x, k = y, k2
                return f"[{self.item(y, k2, want)} for {self.first(more, it)}"
        return f"[{self.item(x, k, want)} for {x} in {it}{more}]"

    def first(self, more, it):
        return f"{self.new('z')} in {it}{more}]" if " if " not in more else f"{self.n and 'z0'} in {it}{more.split(' if ')[0]}]"

    def item(self, x, k, want):
        i = self.int_(x, k)
        if want == "int":
            return i
        if want == "str":
            return self.ch(f"str({i})", f"{x} * 2" if k == "s" else f"str({i}) + 'k'")
        if want == "V":
            return self.ch(f"V({i}, u)", f"V({i}, 0.5)", *([x, f"{x}.copy()", f"{x}.me()"] if k == "v" else [])) if k != "v" or self.r.random() < 0.5 else self.ch(x, f"{x}.copy()", f"{x}.me()")
        if want == "pair":
            return f"({self.item(x, k, 'V')}, {i})"
        if want == "float":
            return self.ch(f"{i} * 0.5", f"{i} * u")
        raise ValueError(want)

    def pipe(self, d):
        """Statements that make a list, and those that read it"""
        ys, y = self.new("ys"), self.new("y")
        want = self.ch("int", "int", "int", "str", "V", "pair", "pair", "pick")
        out, r = [], self.r.random()
        t = {"int": "int", "str": "str", "V": "V", "pair": "tuple[V, int]", "pick": "tuple[object, float | None, int]"}[want]
        if want == "pick":
            e = self.new("e")
            c = f"[({e}, {self.ch(f'{e}.half()', f'{e}.me().half()')}, {self.int_(e, 'v')}) for {e} in vs]"
        else:
            c = self.comp(want)
        use = {"int": [f"a += total({ys})", f"a += twice({ys})", f"a += find({ys}, {self.ch('3', 'a', 'm')})", f"a += loud({ys})", f"a += ratio({ys}, m)", f"a += sum({ys})", f"a += max({ys})", f"a += len({ys})"],
               "str": [f"t += names({ys})", f"a += len(names({ys}))"], "V": [f"a += objs({ys})", f"a += bump({ys})"], "pair": [f"b = first({ys})", f"b = first({ys})"], "pick": [f"p = pick({ys}, u)", f"p = pick({ys}, 0.0)"]}[want]
        if r < 0.45:                                 # given to a function
            u = self.ch(*use)
            if self.r.random() < 0.5:
                out.append(u.replace(ys, c))
                return out
            out += [f"{ys}: list[{t}] = {c}", u]
        else:
            it = ys
            direct = self.r.random() < 0.4
            if not direct:
                out.append(f"{ys}: list[{t}] = {c}")
                if self.r.random() < 0.2:
                    out.append(self.ch("a += 1", "KEPT.append(a)", "b = None", "c0 = V(a, u)", f"KEPT.append({ys if want not in ('pair', 'pick') else 'a'})", "SEEN.append(a)", "vs = vs[1:]", "a = a // m"))
            else:
                it = c
            k = self.new("k")
            form = self.r.random()
            head = [f"for {y} in {it}:"] if form < 0.75 else [f"for {k}, {y} in enumerate({it}):", f"    a += {k}"] if form < 0.9 else [f"for {y}, {k} in zip({it}, xs):", f"    a += {k}"]
            out += head
            v = {"int": y, "str": f"len({y})", "V": f"{y}.x", "pair": f"{y}[1]", "pick": f"{y}[2]"}[want]
            for _ in range(self.r.randint(1, 3)):
                out += ["    " + s for s in self.read(y, v, want, ys)]
            if self.r.random() < 0.1:
                out += ["else:", "    a += 7"]
        if self.r.random() < 0.15 and out[0].startswith(ys):
            out.append(self.ch(f"a += len({ys})", f"KEPT.append({ys if want not in ('pair', 'pick') else 'a'})", f"for q0 in {ys}:\n    KEPT.append(a)", f"if {ys}:\n    a += 5"))
        return out

    def read(self, y, v, want, ys):
        extra = [f"KEPT.append({y}{'[0]' if want in ('pair', 'pick') else ''})",         # (a tuple is a value here: kept twice, it is two)
                  f"SEEN.append({v})", f"xs[0] = {v}", "vs[0].x = a", "print(a)"]
        r = self.r.random()
        if r < 0.12:
            return [self.ch(*extra)]
        if r < 0.24:
            return [f"if {v} > {self.ch('4', 'm', 'a')}:", "    " + self.ch("break", "continue", "return a, g, t, d, b, p, c0", "a -= 1", "raise KeyError(a)")]
        if r < 0.34:
            return [f"d.append({v})"]
        if r < 0.42 and want == "V":
            return [self.ch(f"c0 = {y}", f"{y}.x = 3", f"a += {y}.step()", f"a += {y}.add(1)")]
        if r < 0.45 and want == "pair":
            return [f"b = {y}", f"c0 = {y}[0]"]
        if r < 0.5:
            return [f"for w0 in range({self.ch('2', f'{v} % 5')}):", "    a += w0"]
        return [self.ch(f"a += {v}", f"a = a * 3 + {v}", f"a = sq({v})", f"a += 50 // {v}", f"g += {v} * 0.5", f"t += str({v})", f"a = a ^ {v}", f"a += {v} * m", f"if {v} < a: a = {v}")]

    def body(self, d=0):
        out = []
        for _ in range(self.r.randint(1, 2 if d else self.size)):
            r = self.r.random()
            if r < 0.72 or d > 1:
                out += self.pipe(d)
            elif r < 0.84:
                out += [f"for {self.new('o')} in range({self.ch('3', 'n')}):", *("    " + x for s in self.body(d + 1) for x in s.split("\n"))]
            elif r < 0.92:
                out += ["try:", *("    " + x for s in self.body(d + 1) for x in s.split("\n")), f"{self.ch('except ZeroDivisionError', 'except (ValueError, IndexError)', 'finally')}:", "    a += 11"]
            else:                                    # lists of lists
                out.append(self.ch("d = [q + 1 for q in [w * 2 for w in xs]]", "a += sum([q + 1 for q in [w * 2 for w in xs if w != 2]])", "a += total([q * q for q in [w - 1 for w in [len(z) for z in ss]]])", "d = [q.x for q in [V(w, u) for w in xs]]"))
        return out

    def program(self, exact, gone):
        self.size = 2 if exact else 4                # (the search for what fits in 64 bits takes long)
        fs = []
        for k in range(self.size):
            b = ["a = 1", "g = 0.5", 't = ""', "d: list[int] = []", "b: tuple[V, int] | None = None", "p: tuple[object, float | None, int] | None = None", "c0 = V(1, 1.0)", *(x for s in self.body() for x in s.split("\n"))]
            if self.r.random() < 0.25:               # objects of a class that nobody expected
                e = self.new("e")
                b.append(self.ch(f"for y0 in [{e}.add(m) for {e} in os]:\n        a += y0 if isinstance(y0, int) else 0", f"d += [int(q0) for q0 in [{e}.add(2) for {e} in os]]"))
            fs.append(f"@native\ndef f{k}(vs: list[V], os: list[object], xs: list[int], ss: list[str], n: int, m: int, u: float) -> tuple[int, float, str, list[int], tuple[V, int] | None, tuple[object, float | None, int] | None, V]:\n" + "\n".join("    " + x for x in b) + "\n    return a, g, t, d, b, p, c0\n")
        last = '''
@native
class Gone:
    n: int
    def __init__(self, n: int):
        self.n = n
    def __del__(self):
        KEPT.append(self.n)
''' if gone else ""
        return HEAD % ("__fastpy_exact__ = True" if exact else "", last) + "\n" + "\n".join(fs) + TAIL + "\nFUNCS = [" + ", ".join(f'("f{k}", f{k})' for k in range(self.size)) + "]\ngo()\n"


def groups(want, got):
    """Without the calls that ended with "an int does not fit": by default that is an exception, and in exact mode it is one for the fields of objects (they have 64 bits)"""
    def parts(s):
        out, now = [], []
        for x in s.splitlines():
            now.append(x)
            if re.match(r"f\d \d \(", x):
                out.append(now)
                now = []
        return out + [now]
    a, b, n = parts(want), parts(got), 0
    if len(a) != len(b):
        return want, got, 0
    for k, x in enumerate(b):
        if "OverflowError" in x[-1:].__str__() or k and k % 2 and not b[k - 1]:              # (the second call of the two gets what the first one left)
            n += 1
            a[k] = b[k] = []
    return "\n".join(sum(a, [])), "\n".join(sum(b, [])), n


def c_backend():
    code, never = driver.machine_code, ctypes.c_int64(0)             # (this back end has no code that notices when it is out of date)

    def machine_code(funcs, backend=None, classes=None, **kw):
        addrs, (keep, objs) = code(funcs, "c", classes)
        return addrs, (types.SimpleNamespace(lib=keep, get_global_value_address=lambda name: ctypes.addressof(never)), objs)
    driver.machine_code = machine_code


def main(first, count, exact=False, c=False):
    if c:
        c_backend()
    seen = {"read": 0, "bail": 0}
    whys = {}

    def watch(what):
        seen[what] += 1
    fuse.WATCH = watch
    old, made, bad, skipped = fuse.fuse, 0, 0, 0

    def one(*a):
        nonlocal made
        r = old(*a)
        made += len(r[0])
        for _, _, w in r[1]:
            whys[w] = whys.get(w, 0) + 1
        return r
    fuse.fuse = one
    def late(*_):
        raise TimeoutError
    signal.signal(signal.SIGALRM, late)
    large = 0
    for seed in range(first, first + count):
        src = Gen(seed).program(exact, seed % 10 == 9)
        try:
            signal.setitimer(signal.ITIMER_REAL, 1)
            want = run(src, False, f"fuse_{os.getpid()}_{seed}_a")
        except (TimeoutError, ValueError):           # numbers with thousands of digits
            large += 1
            continue
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        try:
            signal.setitimer(signal.ITIMER_REAL, 40)
            got = run(src, True, f"fuse_{os.getpid()}_{seed}_b")
        except Exception as e:
            got = f"{type(e).__name__}: {e}"
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        want, got, left = groups(want, got)
        skipped += left
        if got != want:
            bad += 1
            a, b = want.splitlines(), got.splitlines()
            d = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            print(f"seed {seed}: line {d}\n  Python {(a[d:] or ['-'])[0][:260]}\n  here   {(b[d:] or ['-'])[0][:260]}")
    if os.environ.get("WHY"):
        print(*sorted(whys.items(), key=lambda x: -x[1]), sep="\n")
    print(f"seeds {first}-{first + count - 1}{' exact' if exact else ''}{' C' if c else ''}: {made} loops became one, {seen['read']} times to the end and {seen['bail']} times left; {skipped} calls and {large} programs not compared, {bad} wrong")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2]), "exact" in sys.argv[3:], "c" in sys.argv[3:]))
