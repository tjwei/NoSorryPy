"""Random loops over ranges, shared among threads, against CPython: python tests/fuzz_parallel.py FIRST COUNT

The lists that a loop gets can be the same ones, or share their rows; numbers can be too large, places outside of a list or negative; and the locals are looked at
after the loop.  (No list is returned: with an ordinary list as argument, such a call would run as Python and test nothing.)  Every loop is shared, however short (FASTPY_THREADS=4!)."""
import copy
import os
import random
import signal
import sys

os.environ.setdefault("FASTPY_THREADS", "4!")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

HEAD = """from fastpy import native
@native
class P:
    v: int
    w: float
@native
def twice(a: int) -> int:
    return a * 2 + 1
@native
def part(xs: list[int], a: int) -> int:
    n = 0
    for k in range(a % 4):
        n += xs[k]
    return n
@native
def put(xs: list[int], a: int, b: int) -> None:
    xs[a] = b
@native
def rec(a: int) -> int:
    return a if a < 2 else rec(a - 2) + 1
"""
SIG = "xs: list[int], ys: list[int], fs: list[float], gs: list[float], m: list[list[int]], n: list[list[int]], ps: list[P], a: int, b: int"


class Slow(Exception):
    pass


def late(*_):
    raise Slow


def program(seed, exact):
    r = random.Random(seed)
    pick = r.choice

    def place(i):
        return pick([i, i, i, f"{i} + 1", f"{i} - 1", f"{i} + a", f"{i} - b", "a", f"{i} * 2", f"{i} // 2", f"-{i}", f"{i} + a - a", "j0"])

    def number(i, d=0):
        if d > 2 or r.random() < .3:
            return pick([i, "a", "b", str(r.randrange(-3, 9)), "t", "u"])
        return pick([lambda: f"({number(i, d + 1)} {pick('+-*')} {number(i, d + 1)})", lambda: f"xs[{place(i)}]", lambda: f"ys[{place(i)}]", lambda: f"m[{place(i)}][{pick([i, '0', '1', 'a'])}]", lambda: f"n[{place(i)}][{pick([i, '0', '1'])}]",
                     lambda: f"({number(i, d + 1)} // {number(i, d + 1)})", lambda: f"({number(i, d + 1)} % 7)", lambda: f"twice({number(i, d + 1)})", lambda: f"part({pick(['xs', 'ys', f'm[{i}]'])}, {i})", lambda: f"ps[{place(i)}].v",
                     lambda: f"rec({i})", lambda: f"len({pick(['xs', 'm', f'm[{i}]'])})", lambda: f"int(fs[{place(i)}])", lambda: f"min({i}, a)"])()

    def real(i):
        return pick([lambda: f"fs[{place(i)}]", lambda: f"gs[{place(i)}] * 2.0", lambda: f"{i} * 0.5", lambda: f"ps[{place(i)}].w + z", lambda: f"fs[{i}] / gs[{place(i)}]", lambda: f"abs(gs[{i}]) ** 0.5", lambda: "z + 1.0"])()

    def statement(i, d):
        k = r.randrange(16)
        at = pick([i, i, i, i, place(i)])
        if k < 3:
            return [f"{pick(['xs', 'ys'])}[{at}] {pick(['=', '=', '+='])} {number(i)}"]
        if k < 5:
            return [f"{pick(['m', 'n'])}[{at}][{pick(['0', '1', i, 'j0'])}] = {number(i)}"]
        if k < 7:
            return [f"{pick(['fs', 'gs'])}[{at}] = {real(i)}"]
        if k == 7:
            return [f"{pick('st')} {pick(['+=', '+=', '-=', '^='])} {number(i)}"]
        if k == 8:
            return [f"u = {number(i)}"]
        if k == 9:
            return [f"z = {real(i)}"]
        if k == 10:
            return [f"row = {pick('mn')}[{at}]", f"row[{pick(['0', '1', i])}] = {number(i)}"]
        if k == 11 and d < 2:
            return [f"if {number(i)} {pick(['<', '>', '=='])} {number(i)}:", *("    " + x for x in block(i, d + 1))]
        if k in (12, 13) and d < 2:
            j = f"j{d}"
            return [f"for {j} in range({pick(['3', 'a', i, 'len(xs)'])}):", *("    " + x for x in block(pick([i, i, j]), d + 1))]
        if k == 14:
            return [pick([f"put({pick(['xs', f'm[{i}]'])}, {pick([i, '0'])}, {number(i)})", f"s += part(xs, {i})", f"s += {i}", "break", "xs.append(1)", f"ps[{i}].v = 2", f"s += len(str({i}))"])]
        return [f"u = {i} + {pick(['a', '1', 'b'])}", f"xs[{pick(['u', i])}] = u"]

    def block(i, d):
        return [x for _ in range(r.randint(1, 2 + (d == 0))) for x in statement(i, d)]
    def short():
        """One or two statements, most of which can be shared"""
        i = pick(["i", "i", "i", "i + 1", "i - 1", "i + a", "i - b"])
        x, y = pick([("xs", "ys"), ("ys", "xs"), ("xs", "xs")])
        a, b = pick([("m", "n"), ("n", "m"), ("m", "m")])
        o = pick([i, i, i, "i", "0", "i - 1", "a", "i // 2", "-i"])
        return pick([lambda: [f"{x}[{i}] = {y}[{o}] * 3 + i"], lambda: [f"{x}[{i}] += {y}[{o}]"], lambda: [f"{x}[{o}] = i"], lambda: [f"row = {a}[{i}]", f"row[1] = {b}[{o}][0] + 1"],
                     lambda: [f"for j0 in range(3):", f"    {a}[{i}][j0] = {b}[{o}][j0 + 1] - i"], lambda: [f"s += {x}[{o}] * i"], lambda: [f"s -= {a}[{o}][1]", f"t ^= {y}[{i}]"], lambda: [f"fs[{i}] = gs[{o}] + i"],
                     lambda: [f"if {x}[{o}] > 1:", "    u = i"], lambda: [f"if {x}[{o}] > 1:", "    s += 2"], lambda: [f"u = {x}[{o}]", f"{y}[{i}] = u * u"], lambda: [f"{x}[{i}] = {b}[{o}][2]", f"s += i"],
                     lambda: [f"put({a}[{i}], 0, {x}[{o}])"], lambda: [f"put({x}, {i}, i)"], lambda: [f"{x}[{i}] = i", f"s += u", "u = i"], lambda: [f"z = gs[{o}]", f"fs[{i}] = z"], lambda: [f"z = z + gs[{o}]"], lambda: [pick(["t += t", "t = i - t", "t = t - t", "t = i + t", "s += t", "t ^= t", "t += 1\n        t -= i", "s += i\n        u = s", "t ^= i\n        t += 1", "t |= i"])],
                     lambda: [f"s += ps[{o}].v", f"fs[{i}] = ps[{i}].w"]])()
    out = [("__fastpy_exact__ = True\n" if exact else "") + HEAD]
    for k in range(8):
        body = block("i", 0) if k < 2 else short()
        rng = pick(["len(xs)", "len(xs)", "len(m)", "1, len(xs) - 1", "a, len(ys)", "len(xs) + 1", "a, b", "-2, 3"])
        out.append(f"@native\ndef f{k}({SIG}) -> tuple[int, int, int, float, int, int]:\n    s = b\n    t = a\n    u = 0\n    z = 0.0\n    j0 = 1\n    j1 = 1\n    i = -5\n    row = xs\n    for i in range({rng}):\n        "
                   + "\n        ".join(body) + "\n    return s, t, u, z, i * 10 + j0, row[0]\n")
    return "\n".join(out)


def arguments(m, r, big):
    n = r.choice([3, 5, 9, 14, 20])
    v = lambda: r.choice([0, 1, 2, 3, 5, -1, 7]) if not big or r.random() < .9 else r.choice([2**62, -2**63, 2**31, 3 * 10**9])
    xs = [v() for _ in range(n)]
    ys = xs if r.random() < .2 else [v() for _ in range(n)]
    fs = [r.random() * 4 - 1 for _ in range(n)]
    gs = fs if r.random() < .2 else [r.choice([1.5, -2.0, 0.25, 0.0 if big else 1.0]) for _ in range(n)]
    a = [[v() for _ in range(n + 1)] for _ in range(n)]
    k = r.random()
    b = a if k < .15 else [r.choice(a) for _ in range(n)] if k < .3 else [[v() for _ in range(n + 1)] for _ in range(n)]
    if r.random() < .1:
        a[r.randrange(n)] = xs
    if r.random() < .1:
        a[0] = a[-1]
    return [xs, ys, fs, gs, a, b, [m.P(r.randrange(9), r.random()) for _ in range(n)], r.choice([0, 1, 2, 3]), r.choice([1, 2, 5])]


def show(xs):
    ids = {}
    go = lambda x: ("L", ids.setdefault(id(x), len(ids)), [go(y) for y in x]) if isinstance(x, (list, tuple)) else (x.v, x.w) if type(x).__name__ == "P" else (type(x).__name__, repr(x))
    return go(xs)


def run(f, args):
    try:
        r = f(*args)
    except (ArithmeticError, LookupError, ValueError, TypeError) as e:
        r = type(e).__name__, str(e)
    return r


def load(text, name, mode):
    import importlib.util
    import tempfile
    d = tempfile.mkdtemp()
    path = os.path.join(d, name + ".py")
    with open(path, "w") as f:
        f.write(text)
    if mode == "python":
        text = text.replace("from fastpy import native", "def native(c):\n    if isinstance(c, type):\n        def __init__(self, v, w):\n            self.v, self.w = v, w\n        c.__init__ = __init__\n    return c")
        ns = {"__name__": name}
        exec(compile(text, path, "exec"), ns)
        return type("M", (), ns)
    spec = importlib.util.spec_from_file_location(name, path)
    m = sys.modules[name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main(first, count):
    os.environ["FASTPY_PARALLEL"] = "1"
    sys.set_int_max_str_digits(0)
    from fastpy import engine
    from fastpy.core.runtime import runtime
    bad = calls = errors = skipped = 0
    signal.signal(signal.SIGALRM, late)
    before = runtime().par_count()
    for seed in range(first, first + count):
        exact = seed % 3 > 0
        text = program(seed, exact)
        fast, slow = load(text, f"par{seed}", "native"), load(text, f"par{seed}", "python")
        r = random.Random(seed)
        for k in range(8):
            for t in range(12):
                state = r.getstate()
                x = arguments(fast, r, exact and t % 3 == 0)
                r.setstate(state)
                y = arguments(slow, r, exact and t % 3 == 0)
                signal.setitimer(signal.ITIMER_REAL, 1)
                try:
                    want = run(vars(slow)[f"f{k}"], y)
                except Slow:                         # numbers that are squared again and again
                    skipped += 1
                    continue
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
                got = run(getattr(fast, f"f{k}"), x)
                if not exact and type(got) is tuple and got[0] == "OverflowError" and "native int" in got[1]:
                    continue                         # (numbers of any size are only promised in exact modules)
                calls += 1
                errors += len(got) == 2
                if show([got, x]) != show([want, y]):
                    bad += 1
                    if bad < 6:
                        print(f"WRONG seed {seed} f{k} arguments {t}: {str(got)[:150]} instead of {str(want)[:150]}")
        left = [i.name for u in engine.Unit.units.values() for i in u.fns.values() if i.jf not in u.core] if hasattr(engine.Unit, "units") else []
        if len(left) > 40 and seed == first:
            print("left to Python:", left[:5])
    shared = runtime().par_count() - before
    print(f"fuzz_parallel: {count} modules, {calls} calls ({errors} with an exception, {skipped} skipped), loops shared {shared} times, {bad} wrong")
    if shared < calls / 5:
        print("too few loops were shared: this tests nothing")
        return 1
    return bad


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2])) > 0)
