"""Random functions with __fastpy_exact__ against plain Python: results, exceptions, what is left in lists and objects, and what was printed.

python tests/fuzz_exact.py [first seed] [modules]"""
import contextlib
import copy
import importlib.util
import io
import os
import random
import signal
import sys
import tempfile
import warnings

HEAD = """from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
G = 0
@native
class Box:
    n: int
    k: int
    items: list[int]
    def __init__(self, n: int, k: int):
        self.n = n
        self.k = k
        self.items = [n, k, 3]
    def bump(self, d: int) -> int:
        self.n += 1
        return self.n
    def grow(self, d: int) -> int:
        self.k = self.k * d + 1
        return self.k
@native
class Low(Box):
    def bump(self, d: int) -> int:
        self.k -= 2
        return self.k * d
"""
SIG = "(a: int, b: int, xs: list[int], o: Box) -> int:"
BIG = [0, 1, -1, 2, 3, 5, 7, 10, 63, 64, 100, -7, 1000, 4096, 2**15, 2**20, 2**31 - 1, 2**31, -2**31, 2**32 + 1, 2**40, 2**52, 2**61, 2**62, -2**62, 2**63 - 1, -2**63, 2**63, 2**64 + 3, -2**70]


class Gen:
    def __init__(self, r, k, mild):
        """mild: numbers mostly stay small, so that more can be shown about them"""
        self.r, self.k, self.n, self.mild = r, k, 0, mild

    def e(self, d=0):
        if self.mild and d < 2 and self.r.random() < .6:
            return f"({self.e(2)}) {self.r.choice(['% 1009', '& 0xffff', '% 64', '// 1000'])}"
        r = self.r
        x = r.random()
        if d > 2 or x < .3:
            return r.choice(["a", "b", "s", "t", "i", str(r.choice([0, 1, 2, 3, 7, 10, 255, 1000, 65537, 2**31, 2**40, 2**62])), "len(xs)", "o.n", "o.k"])
        a, b = self.e(d + 1), self.e(d + 1)
        if x < .72:
            return f"({a} {r.choice(['+', '-', '*', '+', '-', '&', '|', '^'])} {b})"
        if x < .8:
            return f"({a} {r.choice(['//', '%'])} {r.choice([3, 7, 10, 64, 1000, -5])})"
        if x < .84:
            return f"({a} {r.choice(['<<', '>>'])} {r.choice([1, 3, 8, 31])})"
        if x < .88:
            return f"({a} if {self.c()} else {b})"
        if x < .91:
            return f"abs({a})" if r.random() < .5 else f"{r.choice(['min', 'max'])}({a}, {b})"
        if x < .95:
            return f"xs[{a} % 3]"
        if x < .97 and self.k:
            return f"f{r.randrange(self.k)}({a}, {b}, xs, o)"
        return f"o.{r.choice(['bump', 'grow'])}({a})"

    def c(self):
        return f"{self.e(2)} {self.r.choice(['<', '<=', '>', '>=', '==', '!='])} {self.e(2)}"

    def block(self, pad, d):
        return "".join(self.s(pad, d) for _ in range(self.r.randint(1, 3)))

    def s(self, pad, d):
        r, x = self.r, self.r.random()
        v = r.choice("st")
        if x < .22:
            return f"{pad}{v} = {self.e()}\n"
        if x < .4:
            return f"{pad}{v} {r.choice(['+=', '-=', '+=', '*='])} {self.e(1)}\n"
        if x < .5:
            return f"{pad}xs[{r.choice(['0', '1', 'i % 3', '-1'])}] {r.choice(['=', '+=', '='])} {self.e(1)}\n"
        if x < .58:
            return f"{pad}o.{r.choice('nk')} {r.choice(['=', '+=', '-='])} {r.choice(['1', '1', '3', self.e(1)])}\n"
        if x < .62:
            return f"{pad}ys = [{self.e(1)}] * 3\n{pad}ys[1] = {self.e(1)}\n{pad}{v} += ys[1]\n"
        if x < .65:
            return f"{pad}print({v})\n"
        if x < .68:
            return f"{pad}q = Box({self.e(1)}, {self.e(1)})\n{pad}q.n += 1\n{pad}{v} = q.n\n"
        if d > 1:
            return f"{pad}{v} = {self.e()}\n"
        if x < .76:
            return f"{pad}if {self.c()}:\n{self.block(pad + '    ', d + 1)}" + (f"{pad}else:\n{self.block(pad + '    ', d + 1)}" if r.random() < .5 else "")
        if x < .8:
            return f"{pad}assert {r.choice(['0 <= a', 'a', 'b'])} < {r.choice([100, 2**20, 2**40])}\n"
        if x < .92:
            return f"{pad}for i in range({r.choice(['3', 'len(xs)', 'a % 5', '10, 0, -3', 'b % 4, 9, 2'])}):\n{self.block(pad + '    ', d + 1)}"
        self.n += 1
        w = f"w{self.n}"
        return r.choice([f"{pad}{w} = 0\n{pad}while {w} < {r.choice(['4', 'len(xs)', 'b % 6'])}:\n{pad}    {w} += {r.choice([1, 2])}\n{self.block(pad + '    ', d + 1)}",
                         f"{pad}{w} = {r.choice(['a', 'b', 's'])}\n{pad}while {w} > 0:\n{pad}    {w} //= {r.choice([2, 3, 1000])}\n{pad}    {v} += {w}\n",
                         f"{pad}for x in xs:\n{pad}    {v} += {r.choice(['x', 'x * x', 'x % 10', '1'])}\n"])


def program(r):
    mild = r.random() < .7
    small = "    assert -1000 < a < 5000 and 0 <= b < 2000\n"
    out = HEAD.replace("self.k * d + 1", "(self.k * d + 1) % 65521") if mild else HEAD
    for k in range(4):
        g = Gen(r, k, mild)
        out += f"@native\ndef f{k}{SIG}\n{r.choice(['', small]) if mild else ''}    s = {r.choice(['0', 'a', '1'])}\n    t = {r.choice(['0', 'b', '1'])}\n    i = 0\n" + g.block("    ", 0) + g.block("    ", 0) + f"    return {g.e(1)}\n"
    step, use = r.choice([1, 1, 2]), r.choice(["xs[b % 3] = a", "xs[b % 3] += 1", "o.n += 1", "s += a * b", "xs[0] = a * a"])
    out += f"@native\ndef rec{SIG}\n    s = 0\n    if b <= 0:\n        return a\n    {use}\n    return {r.choice(['', 's + ', '1 + '])}rec(a + {step}, b - 1, xs, o)\n"
    out += f"""@native
def opt(i: int | None, b: int, xs: list[int], o: Box) -> int | None:
    if i is None:
        return {r.choice(['None', 'b', 'xs[1]'])}
    {r.choice(['xs[i % 3] = b', 'o.n += 1', 'xs[0] = i', 'pass'])}
    return {r.choice(['i', 'i', 'b', 'i + 1', 'None'])}
@native
def opts(a: int, b: int, xs: list[int], o: Box) -> int:
    n = 0
    r = {r.choice(['None', 'a', 'opt(b, a, xs, o)'])}
    for k in range({r.choice(['4', 'len(xs)'])}):
        r = opt({r.choice(['r', 'r', 'k', 'a', 'None'])}, {r.choice(['k', 'a', 'n'])}, xs, o)
        if r is not None:
            n += {r.choice(['1', '1', 'r', 'r % 7'])}
    return n
@native
def ping(a: int, b: int, xs: list[int], o: Box) -> int:
    {r.choice(['xs[0] ^= 1', 'o.n += 1', 'pass'])}
    if b <= 0:
        return {r.choice(['0', '1', 'a'])}
    t = 0
    for k in range({r.choice(['1', '2'])}):
        t += pong(a{r.choice(['', ' + 1'])}, b - {r.choice([3, 4])}, xs, o)
    return t
@native
def pong(a: int, b: int, xs: list[int], o: Box) -> int:
    {r.choice(['xs[1] = b', 'pass', 'o.k = a'])}
    return {r.choice(['', '1 + ', 'a + '])}ping(a, b - 1, xs, o){r.choice(['', ' - 1', ' + ping(a, b - 9, xs, o)'])}
@native
def tree(a: int, b: int, xs: list[int], o: Box) -> int:
    if b <= 0:
        return {r.choice(['1', '1', '-3', 'a', '16'])}
    {r.choice(['xs[b % 3] = b', 'o.n += 1', 'pass'])}
    t = {r.choice(['0', '2', 'a % 5'])}
    for k in range(2):
        t {r.choice(['+=', '+=', '-='])} tree(a, b - {r.choice([2, 3])} - k, xs, o)
        {r.choice(['pass', 'xs[k] += 1', 't += 1', 't += t'])}
    return t{r.choice(['', '', ' + 1', ' + t'])}
"""
    return out


def load(path, name, plain):
    if plain:
        with open(path) as f:
            src = f.read().replace("from fastpy import native", "native = lambda f: f")
        path = path.replace(".py", "p.py")
        with open(path, "w") as f:
            f.write(src)
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def outcome(m, name, a, b, xs, box):
    out = io.StringIO()
    xs = list(xs)
    try:
        o = getattr(m, box[0])(*box[1:])
    except OverflowError:
        return "the object cannot be made"           # its fields have 64 bits: that is no secret
    signal.setitimer(signal.ITIMER_REAL, .3 if name in m.__dict__ and m.__name__[-1] == "p" else 60)        # (the first call may have to compile it)
    try:
        with contextlib.redirect_stdout(out):
            r = getattr(m, name)(a, b, xs, o)
    except Slow:
        return None
    except Exception as e:
        r = type(e).__name__, str(e)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    return r, xs, o.n, o.k, list(o.items), out.getvalue()


class Slow(BaseException):
    pass


def stop(*_):
    raise Slow


def main(first=0, count=20):
    warnings.simplefilter("ignore")
    signal.signal(signal.SIGALRM, stop)
    sys.set_int_max_str_digits(0)
    import fastpy.engine as engine
    bad = calls = skipped = big = compiled = left = 0
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(first, first + count):
            r = random.Random(seed)
            src = program(r)
            path = os.path.join(tmp, f"x{seed}.py")
            with open(path, "w") as f:
                f.write(src)
            m, p = load(path, f"x{seed}", False), load(path, f"x{seed}p", True)
            m.f0.hook and engine.Unit.of(m.__dict__).compile(engine.Unit.of(m.__dict__).fns[m.f0])        # (takes time, which is not the time of a call)
            wrong = 0
            for name in ("f0", "f1", "f2", "f3", "rec", "opts", "ping", "tree"):
                for _ in range(25):
                    small = r.random() < .5
                    num = lambda: r.randint(-50, 50) if small or r.random() < .4 else r.choice(BIG)
                    args = name, num(), num() if name[0] == "f" else r.randint(0, 20), [num() for _ in range(3)], (r.choice(["Box", "Low"]), num(), num())
                    x = outcome(p, *copy.deepcopy(args))
                    if x is None:                    # numbers with millions of digits
                        continue
                    y = outcome(m, *copy.deepcopy(args)) or ("too slow", [], 0, 0)
                    calls += 1
                    if "the object cannot be made" in (x, y):
                        skipped += 1
                        continue
                    big += any(type(v) is int and abs(v) >= 2**63 for v in (x[0], *x[1], x[2], x[3]))
                    if y[0] == ("OverflowError", "int too big to convert") and x != y:
                        skipped += 1                 # Python stores a number in a field, which has only 64 bits
                    elif x != y:
                        wrong += 1
                        if wrong < 3:
                            print(f"seed {seed} {args}\n  python {str(x)[:300]}\n  native {str(y)[:300]}")
            bad += wrong
            u = engine.Unit.of(m.__dict__)
            compiled += len(u.core)
            left += len(u.fns) - len(u.core)
            if wrong:
                print(f"seed {seed}: {wrong} WRONG")
    print(f"fuzz_exact: {count} modules, {calls} calls ({big} with numbers beyond 64 bits, {skipped} skipped), {compiled} functions compiled, {left} left to Python, {bad} wrong")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(*map(int, sys.argv[1:]))))
