"""Functions, methods, class attributes, module variables and builtins that are replaced while compiled code that uses them is running, against plain Python.
Python then does the rest of each such call (core/stale.py): what is printed, the results and the exceptions must be the same.

python tests/fuzz_stale.py [first seed] [modules]"""
import contextlib
import gc
import io
import os
import random
import signal
import sys
import tempfile
import time
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_exact import Slow, load, stop  # noqa: E402

HEAD = """from __future__ import annotations
from collections.abc import Iterator
from fastpy import native
%s
left = 0
what = 0
def tick(*a):
    'ordinary Python: at some call it replaces something'
    global left
    left -= 1
    if left == 0:
        change(what)
    return len(a)
class Odd:
    def __eq__(self, o): tick(); return True
    def __str__(self): tick(); return 'odd'
    def __add__(self, o): tick(); return 5
    def __del__(self): tick()
    def __len__(self): tick(); return 2
K = 7
def change(k):
    g = globals()
    if k == 0: g['g0'] = lambda a, b: a + 1000
    elif k == 1: g['g1'] = lambda a, b: 2**70
    elif k == 2: g['K'] = 50
    elif k == 3: A.h = lambda self, x: x - 100
    elif k == 4: A.N = 33
    elif k == 5: g['len'] = lambda x: 77
    elif k == 6: g['g1'] = lambda a, b: 'text'
    elif k == 7: A.__iter__ = lambda self: iter([4, 5])
    elif k == 8: g['it'] = lambda n: [9, 8, n]
    elif k == 9: g['abs'] = lambda x: -5
@native
class A:
    v: int
    N = 3
    def __init__(self, v: int) -> None: self.v = v
    def h(self, x: int) -> int: return self.v + x
    def two(self, o: object, x: int) -> int:
        self.v += 1
        tick(o)
        return self.h(x) + self.N
    def __iter__(self) -> Iterator[int]:
        yield self.v
        tick()
        yield self.h(1)
"""


class Gen:
    def __init__(self, r, exact):
        self.r, self.exact, self.n = r, exact, 0

    def e(self, vars, d=0):
        r = self.r
        if d > 1 or r.random() < .35:
            return r.choice([*vars, *vars, "K", str(r.randint(-3, 9))])
        a, b = self.e(vars, d + 1), self.e(vars, d + 1)
        return r.choice([f"(({a} {r.choice('+-*')} {b}) % 10007)", f"g0({a}, {b})", f"g1({a}, {b})", f"p.h({a})", "len(xs)", "p.N", "A.N", f"abs({a})", "p.v", f"({a} if {b} > 3 else {b})",
                         f"tick({a})", "p.two(o, 2)", f"sum([g0(i, 1) for i in range({r.randint(0, 3)})])", f"(tick() + g0({a}, 2))", f"(g0(tick({a}), 1) + g0({b}, 2))", f"(g1(1, p.two(o, {b})) + K)", f"sum([{r.choice(['g0(i, tick())', 'K + tick()', 'tick(i) * p.h(i)', 'g1(tick(), i) + A.N'])} for i in range({r.randint(1, 4)})])", f"(tick() + K + len(xs) + p.h({a}))"])

    def block(self, pad, vars, d):
        r, out, vars = self.r, "", list(vars)
        for _ in range(r.randint(2, 4)):
            x = r.random()
            if x < .3:
                out += f"{pad}s = {self.e(vars)}\n"
            elif x < .38:
                out += f"{pad}s += {self.e(vars)}\n{pad}s %= 100003\n"
            elif x < .46:
                out += f"{pad}print({self.e(vars)}, {self.e(vars)})\n"
            elif x < .52:
                out += f"{pad}xs.append({self.e(vars)})\n"
            elif x < .6:
                out += pad + r.choice(["tick(o)", "s += len(str(o))", "ys = [Odd()]", "ys = []", "p.v = " + self.e(vars), "if o == 3: s += 1", "t = o + 1", "s += len(ys)"]) + "\n"
            elif x < .64:
                out += f"{pad}if s % 5 == 0:\n{pad}    raise ValueError({self.e(vars)})\n"
            elif d > 2:
                out += f"{pad}s = {self.e(vars)}\n"
            elif x < .74:
                out += f"{pad}if {self.e(vars)} > {self.e(vars)}:\n{self.block(pad + '    ', vars, d + 1)}{pad}else:\n{self.block(pad + '    ', vars, d + 1)}"
            elif x < .9:
                self.n += 1
                i = f"i{self.n}"
                out += f"{pad}for {i} in {r.choice([f'range({r.randint(1, 4)})', 'list(xs)[:3]', 'p', 'it(2)', '[K, g0(1, 2)]'])}:\n{self.block(pad + '    ', [*vars, i], d + 1)}"
            elif x < .95:
                self.n += 1
                w = f"w{self.n}"
                out += f"{pad}{w} = 0\n{pad}while {w} < {r.randint(1, 4)} and g0({w}, 0) < 5000:\n{pad}    {w} += 1\n{self.block(pad + '    ', [*vars, w], d + 1)}"
            else:
                out += f"{pad}try:\n{self.block(pad + '    ', vars, d + 1)}{pad}except (ValueError, TypeError) as e:\n{pad}    print('E', {self.e(vars)})\n"
        return out


def program(r, exact):
    g = Gen(r, exact)
    s = HEAD % ("__fastpy_exact__ = True" if exact else "")
    s += f"@native\ndef g0(a: int, b: int) -> int:\n    return (a * 3 + b) % 10007\n@native\ndef g1(a: int, b: int) -> int:\n    return {r.choice(['a % 100 - b % 7', 'g0(b, a) + K', 'K'])}\n"
    s += f"@native\ndef it(n: int) -> Iterator[int]:\n    for i in range(n):\n        yield g0(i, K)\n        {r.choice(['tick()', 'pass'])}\n"
    for k in range(4):
        calls = "".join(f"    s += f{j}(o, a, p, xs, ys) % 1009\n" for j in range(k) if r.random() < .5)
        body = g.block("    ", ["s", "a"], 1)
        s += f"@native\ndef f{k}(o: object, a: int, p: A, xs: list[int], ys: list[object]) -> int:\n    s = a\n{body}{calls}    return s + g0(s, K)\n"
    return s


def outcome(m, name, a, left, what):
    out = io.StringIO()
    m.left, m.what = 0, what
    gc.collect()                                     # (a __del__ counts, too)
    gc.disable()
    p, xs, ys = m.A(a), [1, a, 3], [m.Odd()]
    o = m.Odd()
    signal.setitimer(signal.ITIMER_REAL, 5)
    try:
        with contextlib.redirect_stdout(out):
            m.left = left
            r = getattr(m, name)(o, a, p, xs, ys)
        r = type(r).__name__, r
    except Slow:
        return None
    except Exception as e:
        lines, t = [], e.__traceback__
        while t:
            if t.tb_frame.f_code.co_name[0] == "f":
                lines.append((t.tb_frame.f_code.co_name, t.tb_lineno))
            t = t.tb_next
        r = type(e).__name__, str(e), lines[-1:]
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        left, m.left = m.left, 0
        gc.enable()
    return r, out.getvalue(), p.v, list(xs), len(ys), max(left, 0)       # (after the change, a compilation may keep objects alive until the next collection)


def main(first=0, count=20):
    from fastpy import engine
    from fastpy.core import resume
    signal.signal(signal.SIGALRM, stop)
    warnings.simplefilter("ignore")
    taken, calls, bad, slow, changed, limit, native_ = [0], 0, 0, 0, 0, 0, [0, 0]
    call = resume.Resume.start
    resume.Resume.start = lambda self, *a: (taken.__setitem__(0, taken[0] + 1), call(self, *a))[1]
    with tempfile.TemporaryDirectory() as d:
        for seed in range(first, first + count):
            exact = seed % 2 == 0
            r = random.Random(seed)
            src = program(r, exact)
            for what in r.sample(range(10), 3):
                path = os.path.join(d, f"x{seed}_{what}.py")
                with open(path, "w") as f:
                    f.write(src)
                a, b = load(path, f"x{seed}_{what}", False), load(path, f"x{seed}_{what}p", True)
                u = engine.Unit.of(vars(a))
                u.compile(u.fns[a.f0])               # (takes time, which is not the time of a call)
                whole = len(u.core)
                native_[0] += whole
                native_[1] += len(u.fns)
                order = [(f"f{r.randrange(4)}", r.randint(-3, 20), r.choice([1, 2, 3, 5, 8, 13])) for _ in range(3)]
                for name, x, left in order:
                    want = outcome(b, name, x, left, what)
                    got = outcome(a, name, x, left, what)
                    if want is None or got is None:
                        slow += 1
                        break
                    calls += 1
                    changed += want[-1] <= 0
                    if not exact and want[0][0] == got[0][0] == 'TypeError':     # (a result that is not of the type that was announced)
                        want = got
                    if not exact or len(u.fns) > whole:                       # (the old engine leaves functions out of tracebacks)
                        want, got = [(w[0][:2], *w[1:]) if type(w[0]) is tuple else w for w in (want, got)]
                    if got[0] and got[0][0] == 'OverflowError' != want[0][0]:       # a number in a field, or any number without `exact`
                        limit += 1
                        break
                    if want != got:
                        bad += 1
                        print(f"seed {seed} what {what} {'exact' if exact else 'default'} {name}({x}) left {left}\n  python {str(want)[:600]}\n  fastpy {str(got)[:600]}", flush=True)
                        break
    print(f"fuzz_stale: {count} modules, {calls} calls ({changed} in which something was replaced), Python took over {taken[0]} times, {limit} limits, {slow} too slow, {native_[0]} of {native_[1]} functions compiled, {bad} wrong")
    return bad


if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:]]
    sys.exit(bool(main(*a)))
