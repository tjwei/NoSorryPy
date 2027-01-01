"""Random functions that change things and print before a number stops fitting in 64 bits, against plain Python: Python has to take over in the middle (core/resume.py).

python tests/fuzz_resume.py [first seed] [modules]"""
import contextlib
import copy
import io
import os
import random
import signal
import sys
import tempfile
from array import array
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_exact import Slow, load, stop  # noqa: E402

HEAD = """from __future__ import annotations
import random
from array import array
from fastpy import native
__fastpy_exact__ = True
class Ctx:
    def __init__(self, v, eat):
        self.v, self.eat = v, eat
    def __enter__(self):
        print("in", self.v)
        return self.v
    def __exit__(self, t, v, tb):
        print("out", t and t.__name__)
        return self.eat
class Odd:
    # what it answers is seen, and may be anything
    def __init__(self, n):
        self.n = n
    def __bool__(self):
        print("true?", self.n)
        return self.n % 3 != 0
    def __eq__(self, x):
        print("same?", self.n, x)
        return [self.n % 2, 0][x % 2:] if x % 5 else Odd(x)
    def __lt__(self, x):
        print("less?", self.n, x)
        return Odd(self.n + x)
LOG = []
class Gone:
    def __init__(self, n):
        self.n = n
    def __del__(self):
        LOG.append(("Gone", self.n))
@native
class Dies:
    n: int
    def __init__(self, n: int):
        self.n = n
    def __del__(self):
        LOG.append(("Dies", self.n))
@native
class Box:
    n: int
    f: float
    items: list[int]
    v: list[int]
    def __init__(self, n: int, items: list[int]):
        self.v = [n % 7, 5]
        self.n = n % 1000
        self.f = 0.5
        self.items = [x % 1000 for x in items]
    def add(self, d: int) -> int:
        self.n = (self.n + d) % 100003
        self.items.append(self.n)
        return self.n * d
    def get(self, i: int) -> int:
        return self.items[i % len(self.items)]
    @classmethod
    def make(cls, n: int, *more: object, **kw: object) -> int:
        o = cls(n, [len(more), 4])
        return o.add(len(kw) + 65537)
    def much(self, n: int, *more: object, k: int = 3, **kw: object) -> int:
        self.items.append(len(more) + len(kw))
        return n * k * 65537 + self.n
@native
class Sub(Box):
    v: str
    def __init__(self, n: int, items: list[int]):
        self.n = n % 100
        self.f = 7.0
        self.v = 'text'
        self.items = [x % 10 for x in items]
    def add(self, d: int) -> int:
        self.n = (self.n + 2 * d) % 1009
        return self.n * d + 7
    def only(self, d: int) -> int:
        self.n = (self.n + 3 * d) % 1013
        return self.n * d + 1
    def ask(self, d: int) -> object:
        self.items.append(d % 1000)
        return Odd(d)
@native
class Third(Sub):
    def only(self, d: int) -> int:
        self.items.append(d % 1000)
        return d - self.n
"""
SIG = "(a: int, b: int, xs: list[int], d: dict[int, int], w: dict[str, int], ps: list[tuple[int, int]], g: list[list[int]], q: set[int], ar: array['q'], m: list[object], o: Box)"
ANYSIG = "(a: int, b: int, xs: object, d: object, w: object, ps: object, g: object, q: object, ar: object, m: object, o: Box)"
ARGS = "xs, d, w, ps, g, q, ar, m, o"


class Gen:
    def __init__(self, r, k):
        self.r, self.k, self.n, self.vars, self.gen = r, k, 0, ["a", "b", "s", "t"], False
        self.dies = False                            # objects whose end can be seen, and nothing that stops an exception: what has a traceback lives longer in Python

    def e(self, d=0):
        r, x = self.r, self.r.random()
        if d > 2 or x < .32:
            return r.choice([*self.vars, *self.vars, str(r.choice([1, 2, 3, 7, 255, 65537, 2**31, 2**40])), "len(xs)", "o.n", "o.items[0]"])
        a, b = self.e(d + 1), self.e(d + 1)
        if x < .7:
            return f"({a} {r.choice('+-****+')} {b})"
        if x < .76:
            return f"({a} {r.choice(['//', '%'])} {r.choice([3, 7, 1000])})"
        if x < .8:
            return f"({a} if {self.c()} else {b})"
        if x < .84:
            return f"xs[{a} % 3]"
        if x < .87:
            return f"g[{a} % 2][{b} % 2]"
        if x < .9:
            return r.choice([f"d.get({a}, 1)", f"w.get('k', {a})", f"ps[{a} % 2][1]"])
        if x < .9 + .02:
            return r.choice([f"ar[{a} % 3]", "len(ar)", "len(m)", f"int(m[{a} % 2])", f"max(*xs, {b})", f"(1 if m[0] == {a} else {b})"])
        if x < .93:
            return r.choice([f"Box.make({a}, 1, {b})", f"Sub.make({a}, 5, d={b})", f"o.make({a}, 3, z=1)", f"o.much({a}, {b})", f"o.much({a}, 1, 2, k={b}, z=3)", f"o.much(k=2, n={a})"])
        if x < .95:
            return r.choice([f"o.add({a})", f"o.get({a})", f"(o.only({a}) if isinstance(o, Sub) else {b})", f"random.randrange(1, 9)"])
        if self.k:
            return f"f{r.randrange(min(self.k, 2))}({a}, {b}, {ARGS})"
        return a

    def call(self):
        return f"f{self.r.randrange(min(self.k, 2))}({self.e(2)}, {self.e(2)}, {ARGS})" if self.k and self.r.random() < .5 else f"o.add({self.e(2)})"

    def c(self):
        r = self.r
        if r.random() < .15:
            odd = r.choice([f"Odd({self.e(2)})", f"Odd({self.e(2)}) == {self.e(2)}", f"Odd({self.e(2)}) < {self.e(2)}", f"not Odd({self.e(2)})", f"isinstance(o, Sub) and o.ask({self.e(2)})", "m[0]", f"m[0] == {self.e(2)}"])
            rest = f"{self.e(2)} {r.choice(['<', '!='])} {self.e(2)}"
            return f"({r.choice([odd, f'{odd} and {rest}', f'{rest} and {odd}', f'{odd} or {rest}', f'({odd} or {rest}) and {rest}', f'{odd} and {self.call()} != 5'])})"
        return f"{self.e(2)} {self.r.choice(['<', '<=', '>', '==', '!='])} {self.e(2)}"

    def block(self, pad, d, loop):
        old = list(self.vars)
        out = "".join(self.s(pad, d, loop) for _ in range(self.r.randint(1, 4)))
        self.vars = old
        return out

    def new(self):
        self.n += 1
        return f"v{self.n}"

    def s(self, pad, d, loop):
        r, x = self.r, self.r.random()
        v = r.choice([v for v in self.vars if v not in ("a", "b")])
        if self.gen and r.random() < .25:
            return pad + r.choice([f"yield {self.e(1)}", f"yield {v}, {self.e(1)}", f"{v} = yield {self.e(1)}", f"{v} = yield", f"yield from [{v}, {self.e(1)}]", f"yield from range({v} % 4)", *([f"yield from h0({self.e(2)}, {self.e(2)}, {ARGS})", f"for z in h0({self.e(2)}, 1, {ARGS}): {v} += z if type(z) is int else 1"] if self.k == 5 else [])]) + "\n"
        if d < 3 and r.random() < .08:               # del
            n = self.new()
            out = f"{pad}{n} = {self.e(1)}\n{self.s(pad, 3, loop)}{pad}" + r.choice(["", f"if {self.c()}: "]) + f"del {n}\n" + self.s(pad, 3, loop)
            self.vars += [n] * (r.random() < .2)
            return out + f"{pad}{n} = {self.e(2)}\n" * (r.random() < .5)
        if self.dies and r.random() < .3:
            n, i = f"Gone({self.e(2)} % 99)", f"Dies({self.e(2)} % 99)"
            loops = [f"for k4 in [{n}, {n}]:\n{self.block(pad + '    ', 3, True)}", f"for k5 in [{i}, k2]:\n{self.block(pad + '    ', 3, True)}"] if d < 2 and r.random() < .3 else []
            return pad + r.choice(loops or [f"k1 = {n}", f"k2 = {i}", f"k1 = {r.choice([n, 'k2'])}", f"del k2\n{pad}k2 = {i}", f"del k1\n{pad}print({v})\n{pad}k1 = {n}", f"k3 = [{n}, k1]",
                                   f"LOG.append({v})", f"LOG.append({self.e(1)})", f"{v} += len([{i}])"]) + "\n"
        if r.random() < .14:
            return self.other(pad, d, loop, v)
        if x < .16:
            return f"{pad}{v} = {self.e()}\n"
        if x < .28:
            return f"{pad}{v} {r.choice(['+=', '-=', '*='])} {self.e(1)}\n"
        if x < .4:
            return pad + r.choice([f"xs[{self.e(2)} % 3] {r.choice(['=', '+=', '*='])} {self.e(1)}", f"xs.append({self.e(1)})", f"g[{self.e(2)} % 2][1] = {self.e(1)}", "g.append([s, t])",
                                   f"d[{self.e(1)}] = {self.e(1)}", f"w['k'] = {self.e(1)}", f"ps.append(({self.e(1)}, {self.e(1)}))", f"q.add({self.e(1)})", "ys = [x * s for x in xs]; xs[0] += ys[0] if ys else 1",
                                   f"d[{self.e(2)} % 4] = d.get(1, 2) + {self.e(1)}"]) + "\n"
        if x < .48:
            return f"{pad}print({v}, {self.e(1)})\n"
        if x < .52:
            return f"{pad}o.items[0] = {self.e(1)} % 1000\n"
        if x < .56 and loop:
            return f"{pad}if {self.c()}:\n{pad}    {r.choice(['break', 'continue'])}\n"
        if x < .6:
            n = self.new()
            out = f"{pad}{n}, {v} = {self.e(1)}, {self.e(1)}\n"
            self.vars.append(n)
            return out
        if x < .63:
            return f"{pad}if {self.c()}:\n{pad}    return {self.ret()}\n"
        if d > 2:
            return f"{pad}{v} = {self.e(1)}\n"
        if x < .65:                                  # a variable that may have no value
            n = self.new()
            out = f"{pad}if {self.c()}:\n{pad}    {n} = {self.e(1)}\n{self.s(pad, 3, loop)}"
            self.vars.append(n)
            return out
        if x < .74:
            return f"{pad}if {self.c()}:\n{self.block(pad + '    ', d + 1, loop)}" + (f"{pad}else:\n{self.block(pad + '    ', d + 1, loop)}" if r.random() < .5 else "")
        i, j = self.new(), self.new()
        kind = r.randrange(9)
        head = [f"for {i} in range({r.choice(['3', 'a % 5', '10, 0, -3', 'b % 4, 9, 2'])}):", f"for {i} in xs[:4]:", f"for {i}, {j} in enumerate(ps[:3]):", f"for {i}, {j} in ps[:3]:",
                f"for {i}, {j} in zip(xs[:3], reversed(range(5))):", f"for {i} in sorted(q)[:3]:", f"for {i}, {j} in d.items():", f"for {i} in reversed(xs[:3]):", f"for {i}, {j} in enumerate(xs[:3], b):"][kind]
        old = list(self.vars)
        self.vars += [i] if kind in (0, 1, 2, 5, 7) else [i, j]
        body = self.block(pad + "    ", d + 1, True)
        self.vars = old
        if kind == 6 and ("d[" in body or "f" in body):          # the dict would change in the loop
            head = f"for {i}, {j} in [(1, 2), (3, 4)]:"
        if r.random() < .2:
            m = self.new()
            test = r.choice(["", "", f" and {self.call()} != {self.e(2)}", f" and {self.e(2)} != {self.call()}"])       # a call whose result may not fit, in every test
            head = f"{m} = 0\n{pad}while {m} < {r.choice(['3', 'len(ps) % 4'])}{test}:\n{pad}    {m} += 1\n"
            return pad + head + f"{pad}    {i} = {j} = {m}\n" + body + (f"{pad}else:\n{self.block(pad + '    ', d + 1, loop)}" if r.random() < .3 else "")
        return f"{pad}{head}\n{body}" + (f"{pad}else:\n{self.block(pad + '    ', d + 1, loop)}" if r.random() < .25 else "")

    def other(self, pad, d, loop, v):
        """try, with, raise, objects of unknown type, array.array, * in calls"""
        r, x = self.r, self.r.random()
        if x < .5 or d > 2 or self.dies:
            return pad + r.choice([f"ar[{self.e(2)} % 3] {r.choice(['=', '+=', '*='])} {self.e(1)}", f"ar.append({self.e(1)} % 1000)", "ar[1:] = ar[:2]", f"m[{self.e(2)} % 2] = {self.e(1)}", f"m[0] {r.choice(['+=', '*='])} {self.e(1)}",
                                   "m.append(o.f)", "m.append(o.v[0])", f"{v} += len(o.v)", f"m.append(m[1] * 2 + {self.e(1)})", f"{v} = m[1]", f"print(*xs, m[0], ar)", f"{v} = [y * {self.e(2)} for y in ar][0]", f"m[1] = -m[0] + {self.e(2)}", f"for y in ar: {v} += y",
                                   f"if {self.c()}: raise {r.choice(['ValueError', 'KeyError'])}({self.e(2)})", f"{v} //= {self.e(2)} % 4", f"{v} = max(*ps[0], {self.e(1)})", "ys = [*xs, *ar, s]; xs[1] = ys[-1]"]) + "\n"
        if x < .85:
            out = f"{pad}try:\n{self.block(pad + '    ', d + 1, loop)}"
            kind = r.randrange(4)
            if kind < 3:
                out += f"{pad}except {r.choice(['ValueError', '(ValueError, ZeroDivisionError)', 'Exception', 'LookupError'])} as err:\n{pad}    print(type(err).__name__, {v})\n{self.block(pad + '    ', d + 1, loop)}"
                if kind == 1:
                    out += f"{pad}else:\n{self.block(pad + '    ', d + 1, loop)}"
            return out + (f"{pad}finally:\n{self.block(pad + '    ', d + 1, False)}" if kind > 1 else "")
        n = self.new()
        return f"{pad}with Ctx({self.e(2)}, {self.c()}) as {n}:\n{pad}    {v} = {n}\n{self.block(pad + '    ', d + 1, loop)}"

    def ret(self):
        return {"int": self.e(1), "float": f"o.f + len(xs) + ({self.e(1)}) % 1000", "None": "", "list[int]": self.r.choice(["xs", f"[s, {self.e(1)}]"]), "tuple[int, int]": f"s, {self.e(1)}", "str": f"str({self.e(1)})"}[self.t]


def program(r, dies):
    out = HEAD
    first = "    k1: object = Gone(1)\n    k2 = Dies(2)\n" if dies else ""
    for k in range(4):
        g = Gen(r, k)
        g.dies = dies
        g.t = "int" if k < 2 else r.choice(["int", "float", "None", "list[int]", "tuple[int, int]", "str"])
        out += f"@native\ndef f{k}{SIG} -> {g.t}:\n    s = {r.choice(['0', 'a', '1'])}\n    t = {r.choice(['2', 'b', '1'])}\n" + first + g.block("    ", 0, False) + g.block("    ", 0, False) + f"    return {g.ret()}\n"
    for k in range(2):                               # generators
        g = Gen(r, 4 + k)
        g.t, g.gen, g.dies = "None", True, dies
        out += f"@native\ndef h{k}{ANYSIG}:\n    s = {r.choice(['0', 'a', '1'])}\n    t = {r.choice(['2', 'b', '1'])}\n" + first + g.block("    ", 0, False) + "    s = yield s\n    if s is None: s = 3\n" + g.block("    ", 0, False) + "    yield t\n"
    return out


def drive(g, k):
    """What a generator gives when it is asked in several ways"""
    out = []
    for n in range(40):
        try:
            out.append(next(g) if k % 3 == 0 or n == 0 else g.send(n * 2**(k % 50)) if n % 3 else g.throw(ValueError(n)) if n % 5 == 4 else next(g))
        except StopIteration as e:
            out.append(("end", e.value))
            break
        except Slow:
            raise
        except Exception as e:
            out.append((type(e).__name__, "" if isinstance(e, (TypeError, OverflowError)) else str(e)))
            FAILED[0] = True
    if k % 2:
        g.close()
    return out


ENDS, FAILED = [0], [False]                         # FAILED: did a generator raise something?
WHY = os.environ.get("WHY")                          # which functions are left to Python, and why


def outcome(m, name, *args):
    out, (n, items) = io.StringIO(), args[-1]
    o = (m.Third if n % 9 == 4 else m.Sub if n % 3 == 1 else m.Box)(n, items)
    random.seed(5)
    m.LOG.clear()
    failed = FAILED[0] = False
    signal.setitimer(signal.ITIMER_REAL, .2 if m.__name__[-1] == "p" else 5, .05)        # (again and again: a `with` may stop the exception)
    try:
        with contextlib.redirect_stdout(out):
            r = getattr(m, name)(*args[:-1], o)
            if name[0] == "h":
                r = drive(r, abs(n))
    except Slow:
        return None
    except Exception as e:
        r = type(e).__name__, "" if isinstance(e, (TypeError, OverflowError)) else str(e)
        failed = True                                # (the traceback has the variables in Python)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    ends = [] if failed or FAILED[0] else m.LOG
    ENDS[0] += len(ends)
    return repr(r), repr(ends), *map(repr, args[:-1]), o.n, repr(o.items), out.getvalue()


def main(first=0, count=20):
    warnings.simplefilter("ignore")
    signal.signal(signal.SIGALRM, stop)
    sys.set_int_max_str_digits(0)
    import fastpy.engine as engine
    from fastpy.core import resume
    taken = 0
    old = resume.Resume.start

    def counted(self, *args):
        nonlocal taken
        taken += 1
        return old(self, *args)
    resume.Resume.start = counted
    bad = calls = limit = compiled = left = 0
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(first, first + count):
            r = random.Random(seed)
            path = os.path.join(tmp, f"x{seed}.py")
            with open(path, "w") as f:
                f.write(program(r, seed % 2))
            m, p = load(path, f"x{seed}", False), load(path, f"x{seed}p", True)
            wrong = 0
            m.f0.hook and engine.Unit.of(m.__dict__).compile(engine.Unit.of(m.__dict__).fns[m.f0])        # (takes time, which is not the time of a call)
            for name in ("f0", "f1", "f2", "f3", "h0", "h1"):
                for _ in range(12):
                    num = lambda: r.choice([r.randint(-9, 9), r.randint(-9, 9), r.randint(-2**40, 2**40), 2**62, 3 * 2**70 if r.random() < .1 else 5])
                    xs = [num() for _ in range(3)]
                    args = [num(), num(), xs, {1: num(), 2: 3}, {"k": num()}, [(1, num()), (num(), 4)], [[1, num()], [num(), 2]], {num(), 3}, array("q", [r.randint(-9, 9), 3, r.randint(-2**40, 2**40)]), [num(), num()], (r.randint(0, 99), [1, 2])]
                    if r.random() < .2:
                        args[6].append(xs)           # the same list twice
                    x = outcome(p, name, *copy.deepcopy(args))
                    if x is None or max(map(len, map(str, x))) > 4000:
                        continue
                    y = outcome(m, name, *copy.deepcopy(args)) or outcome(m, name, *copy.deepcopy(args)) or outcome(m, name, *copy.deepcopy(args)) or ("too slow",)        # (the first time may be spent compiling)
                    calls += 1
                    if x != y and y[0].startswith("('OverflowError'"):
                        limit += 1                   # a field has 64 bits
                    elif x != y:
                        wrong += 1
                        if wrong < 3:
                            print(f"seed {seed} {name} {args}\n  python {str(x)[:600]}\n  native {str(y)[:600]}")
            bad += wrong
            u = engine.Unit.of(m.__dict__)
            compiled += len(u.core)
            left += len(u.fns) - len(u.core)
            for i in u.fns.values() if WHY else ():
                if i.bad:
                    print(seed, i.name, str(i.bad)[-160:])
            if wrong:
                print(f"seed {seed}: {wrong} WRONG")
    print(f"fuzz_resume: {count} modules, {calls} calls, Python took over {taken} times, {limit} limits, {ENDS[0]} ends of objects, {compiled} functions compiled, {left} left to Python, {bad} wrong")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(*map(int, sys.argv[1:]))))
