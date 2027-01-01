"""Random functions with `match`: before and after core/match.py, both in Python, and what is seen on the way has to be the same.

python tests/fuzz_match.py [FIRST [COUNT]]"""
import ast
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastpy.core import match  # noqa: E402

HEAD = '''
LOG = []
class A:
    __match_args__ = ("p", "q")
    def __init__(self, p, q=0):
        self.p, self.q = p, q
class B(A):
    pass
class C:
    __match_args__ = ("p", "look")
    def __init__(self, p):
        self.p = p
        self.look = 1
    @property
    def look(self):
        LOG.append("look")
        return self.p
    @look.setter
    def look(self, x):
        pass
class D:
    __match_args__ = ("p", "late")
    def __init__(self, p):
        self.p = p
        if p == 1:
            self.late = 1
class E:
    def __init__(self, p):
        self.p = p
    def __eq__(self, o):
        LOG.append(("eq", show(self.p), o if isinstance(o, (int, str)) else 0))
        return self.p == o
def bump(o, k):
    LOG.append("bump")
    if isinstance(o, (A, C)):
        o.p = k
    return k % 2 == 0
def show(x):
    return (type(x).__name__, show(x.p), show(getattr(x, "q", None))) if isinstance(x, (A, C, D, E)) else tuple(map(show, x)) if type(x) is tuple else x
'''


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)

    def pattern(self, d, names):
        r, k = self.r, self.r.random()
        if k < 0.25:
            return r.choice(["0", "1", "-1", "2", "'a'", "None", "True", "False", "2.0"])
        if k < 0.45 and names:
            return names.pop(r.randrange(len(names)))
        if k < 0.52:
            return "_"
        if k < 0.62 and d:
            return "(" + " | ".join([self.pattern(0, []) for _ in range(r.randint(1, 2))] + [r.choice(["1", "None", "A()"])]) + ")" if r.random() < 0.8 else "(A(p=x) | C(p=x))"
        if k < 0.68 and d and names:
            x = names.pop()
            return f"({r.choice(['1 | 2', 'A()', 'int()', 'A(0) | B(1)'])}) as {x}"
        if k < 0.74:
            return r.choice(["int()", "str()", "bool()", "float()", "int(1)", "list()"])
        if not d:
            return "3"
        c = r.choice("AAABBCDE")
        a = [self.pattern(d - 1, names)] if c != "E" and r.random() < 0.6 else []
        if a and c != "D" and r.random() < 0.5:
            a.append(self.pattern(d - 1, names))
        if not a and r.random() < 0.7:
            a.append("p=" + self.pattern(d - 1, names))
        if len(a) < 2 and c in "AB" and r.random() < 0.3:
            a.append("q=" + self.pattern(d - 1, names))
        return f"{c}({', '.join(a)})"

    def value(self, d=2):
        r = self.r
        if d and r.random() < 0.6:
            c = r.choice("AAABBCDE")
            return f"{c}({self.value(d - 1)}{', ' + self.value(d - 1) if c in 'AB' and r.random() < 0.6 else ''})"
        return r.choice(["0", "1", "-1", "2", "3", "'a'", "None", "True", "False", "2.0", "[1]"])

    def match(self, pad, d=1):
        r = self.r
        two = r.random() < 0.35
        subject = r.choice(["a, b", "b, a", "a, 1", "(a, x)"]) if two else r.choice(["a", "b", "x", "show(a)", "a"])
        out, used = [f"{pad}match {subject}:"], set()
        for _ in range(r.randint(1, 5)):
            names = ["x", "y", "z"]
            if two:
                p = r.choice(["{}, {}", "({}, {})", "[{}, {}]"]).format(self.pattern(1, names), self.pattern(1, names)) if r.random() < 0.9 else r.choice(["_", "x", "(1, *_)", "(1, 2, 3)"])
            else:
                p = self.pattern(2, names)
            g = r.choice([" if x == 1", " if x is y", " if bump(a, 2)", " if bump(a, 3)", " if not isinstance(y, int)", " if bump(x, 4)", " if (z := 5) == 5", " if a is not None"]) if r.random() < 0.35 else ""
            body = [f"{pad}        LOG.append(({r.randint(0, 99)}, show(x), show(y), show(z)))"]
            k = r.random()
            if k < 0.25:
                body.append(f"{pad}        return {r.choice('xyz')}, {r.randint(0, 9)}")
            elif k < 0.4:
                body.append(f"{pad}        {r.choice('abxyz')} = {r.choice('01xyz')}")
            elif k < 0.55 and d:
                body += self.match(pad + "        ", d - 1)
            elif k < 0.7:
                body.append(f"{pad}        {r.choice(['break', 'continue'])}")
            out += [f"{pad}    case {p}{g}:", *body]
        return out

    def module(self):
        r = self.r
        body = ["def f(a, b):", "    x, y, z = 7, 8, 9" if r.random() < 0.6 else "    x = y = z = None", f"    for i in range({r.randint(1, 3)}):"]
        for _ in range(r.randint(1, 2)):
            body += self.match("        ")
        body += ["    LOG.append((show(x), show(y), show(z)))" if r.random() < 0.6 else "    pass", "    return show(a), show(b)"]
        return HEAD + "\n".join(body) + "\n"


def run(code, calls):
    out = []
    g = {}
    exec(code, g)
    for c in calls:
        g["LOG"].clear()
        try:
            v = repr([g["show"](x) for x in eval(f"f({c})", g)])
        except Exception as e:
            v = f"{type(e).__name__}: {e}"
        out.append((c, v, repr(g["LOG"])))
    return out


def main(first=0, count=3000):
    changed = left = calls = bad = skipped = 0
    for seed in range(first, first + count):
        g = Gen(seed)
        src = g.module()
        try:
            old = compile(src, "old", "exec")
        except SyntaxError:                          # (a pattern that can never be reached, a name that is bound twice)
            skipped += 1
            continue
        tree = ast.parse(src)
        match.simplify(tree)
        left += (k := sum(isinstance(n, ast.Match) for n in ast.walk(tree)))
        changed += sum(isinstance(n, ast.Match) for n in ast.walk(ast.parse(src))) - k
        args = [f"{g.value()}, {g.value()}" for _ in range(12)]
        p, q = run(old, args), run(compile(tree, "new", "exec"), args)
        calls += len(args)
        for a, b in zip(p, q):
            if a != b:
                bad += 1
                if bad < 4:
                    print(f"seed {seed}: f({a[0]})\n  Python {a[1:]}\n  here   {b[1:]}\n{src[len(HEAD):]}")
                break
    assert changed > count // 5, (changed, left)
    print(f"fuzz_match: {count - skipped} modules, {calls} calls, {changed} `match` changed, {left} left as they are, {bad} wrong")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(*map(int, sys.argv[1:3]))))
