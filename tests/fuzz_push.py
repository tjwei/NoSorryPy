"""Random generators and loops over them, against plain Python: such loops run without generator objects (core/push.py), until Python needs one.
What is printed, the results, and where exceptions come from must be the same.

python tests/fuzz_push.py [first seed] [modules]"""
import contextlib
import gc
import io
import os
import random
import signal
import sys
import tempfile
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_exact import Slow, load, stop  # noqa: E402

HEAD = """from __future__ import annotations
from collections.abc import Iterator
from fastpy import native
%s
def swap(cls, name, k):
    'changes a class while somebody is running its methods.  (A function of the module that is replaced: the present call may still use the old one, see design/en/readme-2027-01-01.md)'
    if k == 3:
        setattr(cls, 'new' + name, lambda self: iter([1, 2, 3]))
"""


class Gen:
    def __init__(self, r, exact):
        self.r, self.exact, self.n = r, exact, 0

    def new(self):
        self.n += 1
        return f"v{self.n}"

    def short(self, make, word, most):
        """What make() gives, once it has the word and not too many lines"""
        while word not in (s := make()) or s.count("\n") > most:
            pass
        return s

    def e(self, vars, d=0):
        r = self.r
        if d > 1 or r.random() < .4:
            return r.choice([*vars, *vars, str(r.randint(-3, 9)), *(["2**61", "3**39"] if self.exact and r.random() < .3 else [])])
        a, b = self.e(vars, d + 1), self.e(vars, d + 1)
        x = r.random()
        if x < .6:
            op = r.choice("+-*")
            return f"({a} {op} {b})" if self.exact else f"(({a} {op} {b}) % 10007)"
        return f"({a} {r.choice(['//', '%'])} {r.choice([3, 5, 7, a if r.random() < .1 else 2])})" if x < .8 else f"({a} if {b} > {r.randint(-2, 5)} else {b})"

    def c(self, vars):
        return f"{self.e(vars, 1)} {self.r.choice(['<', '>', '==', '!=', '<='])} {self.e(vars, 1)}"

    def source(self, vars, gens, tree):
        """An iterable of ints"""
        r = self.r
        if tree and r.random() < .4:
            return tree
        if gens and r.random() < .85:
            return f"g{r.choice(gens)}({self.e(vars, 1)} % {r.randint(2, 9)}, {self.e(vars, 1)})"
        return r.choice([f"range({r.randint(0, 4)})", f"[{self.e(vars, 1)}, {self.e(vars, 1)}]"])

    def gen(self, pad, vars, gens, tree, d, loop=False):
        """Statements of a generator"""
        r, out, vars = self.r, "", list(vars)
        for _ in range(r.randint(1, 3)):
            x = r.random()
            if x < .35:
                out += f"{pad}yield {self.e(vars)}\n"
            elif x < .5 and not (loop and d > 1):
                out += f"{pad}yield from {self.source(vars, gens, tree)}\n"
            elif x < .58:
                out += f"{pad}print('g', {self.e(vars)})\n"
            elif x < .66:
                out += f"{pad}s = {self.e(vars)}\n"
            elif x < .7:
                out += f"{pad}if {self.c(vars)}:\n{pad}    " + r.choice(["return", f"raise ValueError({self.e(vars)})"]) + "\n"
            elif d < 3 and x < .82:
                out += f"{pad}if {self.c(vars)}:\n{self.gen(pad + '    ', vars, gens, tree, d + 1, loop)}" + (f"{pad}else:\n{self.gen(pad + '    ', vars, gens, tree, d + 1, loop)}" if r.random() < .4 else "")
            elif d < 3:
                v = self.new()
                out += f"{pad}for {v} in {self.source(vars, gens, tree)}:\n{self.gen(pad + '    ', [*vars, v], gens, None, d + 1, True)}"
                if r.random() < .3:
                    out += f"{pad}    if {self.c([*vars, v])}: {r.choice(['break', 'continue'])}\n"
            else:
                out += f"{pad}yield s\n"
        return out

    def use(self, pad, vars, gens, d, loop=False):
        """Statements of a function with loops over generators"""
        r, out, vars = self.r, "", list(vars)
        for _ in range(r.randint(1, 4)):
            x = r.random()
            if d < 3 and x < .4:
                v = self.new()
                out += f"{pad}for {v} in {self.source(vars, gens, r.choice(['o', 'o', 'o.left or o']))}:\n{self.use(pad + '    ', [*vars, v], gens, d + 1, True)}"
                if r.random() < .25:
                    out += f"{pad}else:\n{self.use(pad + '    ', vars, gens, d + 1, loop)}"
            elif x < .55:
                out += f"{pad}{r.choice('st')} {r.choice(['=', '+=', '-=', *(['*='] if self.exact else [])])} {self.e(vars)}\n"
            elif x < .62:
                out += f"{pad}print({r.choice(vars)}, {self.e(vars)})\n"
            elif x < .7:
                out += pad + r.choice([f"xs.append({self.e(vars)})", f"w += str({self.e(vars)})", "xs = [*xs[-3:], s]", "p = o.left", "o.value += 1", f"k = [w, {self.e(vars)}]", "print(w[-9:], xs[-2:])"]) + "\n"
            elif x < .78 and loop:
                out += f"{pad}if {self.c(vars)}:\n{pad}    {r.choice(['break', 'break', 'continue'])}\n"
            elif x < .84:
                out += f"{pad}if {self.c(vars)}:\n{pad}    " + r.choice([f"return {self.e(vars)}", f"raise KeyError({self.e(vars)})", f"s //= {self.e(vars, 1)} % 3"]) + "\n"
            elif d < 3 and x < .92:
                out += f"{pad}if {self.c(vars)}:\n{self.use(pad + '    ', vars, gens, d + 1, loop)}"
            elif d < 3 and x < .96:
                out += f"{pad}try:\n{self.use(pad + '    ', vars, gens, d + 1, loop)}{pad}except {r.choice(['ValueError', 'KeyError', 'Exception'])} as err:\n{pad}    print(type(err).__name__)\n"
            elif x < .98:
                out += pad + r.choice(["swap(type(o), 'x', s % 7)", "o.left = o.right"]) + "\n"
            else:
                out += f"{pad}s += len(xs)\n"
        return out


def program(r, exact):
    g = Gen(r, exact)
    out = HEAD % ("__fastpy_exact__ = True" if exact else "")
    order = [("left", None), ("right", None), ("value", None)]
    r.shuffle(order)
    body = ""
    for what, _ in order:
        kind = r.random()
        if what == "value":
            body += r.choice(["        yield self.value\n", "        yield self.value\n", f"        s = {g.e(['self.value'])}\n        yield s\n", "        for i in range(2):\n            yield self.value + i\n", "        print('at', self.value)\n        yield self.value\n"])
        elif kind < .8:
            body += r.choice([f"        if self.{what}:\n            yield from self.{what}\n", f"        if self.{what} is not None:\n            for x in self.{what}:\n                yield x\n"])
    if r.random() < .2:
        body += f"        if self.value == {r.randint(0, 9)}:\n            raise ValueError(self.value)\n"
    out += f"""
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
{body}
@native
def tree(a: int, b: int, k: int) -> Tree | None:
    if a >= b: return None
    m = (a + b) // 2
    return Tree(tree(a, m, k), m * k, tree(m + 1, b, k))
"""
    for k in range(3):
        rec = f"    if a > 0:\n        yield from g{k}(a - 1, b)\n" if r.random() < .4 else ""
        out += f"@native\ndef g{k}(a: int, b: int) -> Iterator[int]:\n    s = a\n" + g.short(lambda: g.gen("    ", ["a", "b", "s"], list(range(k)), None, 0), "yield", 14) + rec
    for k in range(4):
        out += f"@native\ndef u{k}(a: int, b: int, o: Tree, xs: list[int]) -> int:\n    s = a\n    t = 1\n    w = ''\n" + g.short(lambda: g.use("    ", ["a", "b", "s", "t"], [0, 1, 2], 0), "for ", 24) + "    print(s, w[-20:], xs[-3:])\n    return s + t\n"
    return out


def outcome(m, name, a, b, n, k, xs):
    out = io.StringIO()
    tree, xs, g0 = m.tree(0, n, k), list(xs), m.g0
    signal.setitimer(signal.ITIMER_REAL, .04 if m.__name__[-1] == "p" else 5, .05)
    try:
        with contextlib.redirect_stdout(out):
            r = getattr(m, name)(a, b, tree, xs)
    except Slow:
        return None
    except Exception as e:
        r, t = [type(e).__name__, "" if isinstance(e, (TypeError, OverflowError)) else str(e)], e.__traceback__.tb_next
        while t:
            if os.path.basename(t.tb_frame.f_code.co_filename)[0] == "x":
                here = t.tb_frame.f_code.co_name.split(".")[-1], t.tb_lineno
                r[2:] = r[2:-1] + [here] if len(r) > 2 and r[-1][0] == here[0] else r[2:] + [here]       # (where Python takes over, the function is there twice)
            t = t.tb_next
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        m.g0 = g0
    return repr(r), repr(xs), repr([tree.value, tree.left and tree.left.value]), out.getvalue()


def main(first=0, count=20):
    warnings.simplefilter("ignore")
    signal.signal(signal.SIGALRM, stop)
    sys.set_int_max_str_digits(0)
    import fastpy.engine as engine
    from fastpy.core import push, resume
    taken = loops = 0
    old, enter = resume.Resume.start, push.Pusher.enter

    def counted(self, *args):
        nonlocal taken
        taken += 1
        return old(self, *args)

    def entered(self, *args):
        nonlocal loops
        loops += 1
        return enter(self, *args)
    resume.Resume.start, push.Pusher.enter = counted, entered
    bad = late = calls = limit = compiled = left = 0
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(first, first + count):
            r = random.Random(seed)
            exact = seed % 3 != 0
            path = os.path.join(tmp, f"x{seed}.py")
            with open(path, "w") as f:
                f.write(program(r, exact))
            m, p = load(path, f"x{seed}", False), load(path, f"x{seed}p", True)
            wrong = 0
            m.tree.hook and engine.Unit.of(m.__dict__).compile(engine.Unit.of(m.__dict__).fns[m.tree])           # (takes time, which is not the time of a call)
            for name in ("u0", "u1", "u2", "u3"):
                slow = 0
                for _ in range(10):
                    num = lambda: r.choice([r.randint(-9, 9), r.randint(-9, 9), *([2**62, -2**63, r.randint(-2**40, 2**40)] if exact else [r.randint(0, 99)])])
                    args = name, num(), num(), r.randint(1, 9), r.choice([1, 1, 3, *([2**59] if exact else [])]), [num()]
                    x = outcome(p, *args)
                    if x is None or max(map(len, x)) > 20000:
                        slow += 1
                        if slow == 2:
                            break
                        continue
                    y = outcome(m, *args) or outcome(m, *args) or outcome(m, *args)
                    calls += 1
                    if y is None:                    # (it changes a class each time, and everything is compiled again)
                        late += 1
                        continue
                    if x != y and "OverflowError" in y[0] and (not exact or "'OverflowError'" in y[0]):
                        limit += 1                   # a field, or a number in the default mode, has 64 bits
                    elif x != y:
                        wrong += 1
                        if wrong < 3:
                            print(f"seed {seed} {args}\n  python {str(x)[:700]}\n  native {str(y)[:700]}")
            bad += wrong
            u = engine.Unit.of(m.__dict__)
            compiled += len(u.core)
            left += len(u.fns) - len(u.core)
            if wrong:
                print(f"seed {seed}: {wrong} WRONG")
            gc.collect()
    print(f"fuzz_push: {count} modules, {calls} calls, {loops} loops without a generator object, Python took over {taken} times, {limit} limits, {late} too slow, {compiled} functions compiled, {left} left to Python, {bad} wrong")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(*map(int, sys.argv[1:]))))
