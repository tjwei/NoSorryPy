"""Random integer code full of tests, loops and values near the limits: the result, or the place where
it overflows or an index is wrong, must be that of Python with a check after every operation.

python tests/fuzz_ranges.py [first seed] [programs]"""
import ast
import importlib.util
import os
import random
import sys
import tempfile

MIN, MAX = -2**63, 2**63 - 1
EDGE = [0, 1, -1, 2, 7, 100, 2**31, -2**31, 2**58, 2**60, 2**60 + 1, -2**60, 2**62, MAX, MAX - 1, MIN + 1, MAX - 20]


def program(r):
    names = ["a", "b", "x", "y", "z"]
    fuel = [0]

    def atom():
        return r.choice(names) if r.random() < .7 else repr(r.choice(EDGE) if r.random() < .4 else r.randrange(-4, 20))

    def expr(d=0):
        k = r.random()
        if d > 1 or k < .4:
            return atom()
        if k < .75:
            return f"({expr(d + 1)} {r.choice('+-+-*')} {expr(d + 1)})"
        if k < .8:
            return f"({expr(d + 1)} % {r.choice([3, 8, 10])})"
        if k < .85:
            return f"({expr(d + 1)} // {r.choice([2, 5])})"
        if k < .9:
            return f"({expr(d + 1)} & {r.choice([7, 255])})"
        return r.choice([f"xs[{atom()}]", "len(xs)", f"min({atom()}, {atom()})", f"abs({atom()})"])

    def test():
        c = f"{atom()} {r.choice(['<', '<=', '>', '>=', '==', '!='])} {atom() if r.random() < .7 else 'len(xs)'}"
        return f"{c} {r.choice(['and', 'or'])} {atom()} {r.choice(['<', '>'])} {atom()}" if r.random() < .3 else f"not ({c})" if r.random() < .1 else c

    def block(d, pad, loop):
        out = []
        for _ in range(r.randrange(1, 4)):
            k = r.random()
            if k < .35:
                out.append(f"{pad}{r.choice(names)} {r.choice(['+=', '-=', '+='])} {r.choice([1, 1, 2, 16, 17, 2**57])}")
            elif k < .6 or d > 2:
                out.append(f"{pad}{r.choice(names)} = {expr()}")
            elif k < .82:
                out += [f"{pad}if {test()}:", *block(d + 1, pad + "    ", loop)]
                if r.random() < .5:
                    out += [f"{pad}else:", *block(d + 1, pad + "    ", loop)]
            elif k < .93:
                n = fuel[0] = fuel[0] + 1
                out += [f"{pad}f{n} = 0", f"{pad}while {test()}:", f"{pad}    f{n} += 1", f"{pad}    if f{n} > 12:", f"{pad}        break", *block(d + 1, pad + "    ", True)]
            elif loop:
                out.append(pad + r.choice(["break", "continue"]))
            else:
                out.append(f"{pad}xs[{atom()}] = {atom()}")
        return out
    return "\n".join(["def f(a: int, b: int, xs: list[int]) -> int:", "    x = 0", "    y = b", "    z = 3", *block(0, "    ", False), "    return (x ^ y) ^ (z ^ a) ^ b"])


class Checked(ast.NodeTransformer):
    def low(self, n):
        """Only the low bits of n are used: + - * need no check (the result is right without one)."""
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult)):
            n.left, n.right = self.low(n.left), self.low(n.right)
            return n
        return self.visit(n)

    def visit_BinOp(self, n):
        if isinstance(n.right, ast.Constant) and (isinstance(n.op, ast.BitAnd) or isinstance(n.op, ast.Mod) and n.right.value == 8):
            n.left = self.low(n.left)
            return n
        self.generic_visit(n)
        return ast.Call(ast.Name("chk", ast.Load()), [n], [])

    def visit_AugAssign(self, n):
        self.generic_visit(n)
        return ast.Assign([n.target], ast.Call(ast.Name("chk", ast.Load()), [ast.BinOp(ast.Name(n.target.id, ast.Load()), n.op, n.value)], []))

    def visit_Call(self, n):
        self.generic_visit(n)
        return ast.Call(ast.Name("chk", ast.Load()), [n], [])


def chk(v):
    if not MIN <= v <= MAX:
        raise OverflowError
    return v


def outcome(f, a, b, xs):
    xs = list(xs)
    try:
        return f(a, b, xs), xs
    except (OverflowError, IndexError) as e:
        return type(e).__name__, xs


def main(first=0, count=60):
    bad = calls = fine = 0
    for seed in range(first, first + count):
        r = random.Random(seed)
        srcs = [program(r).replace("def f(", f"def f{k}(") for k in range(10)]
        path = os.path.join(tmp, f"ranges{seed}.py")
        with open(path, "w") as out:
            out.write("from fastpy import native\n" + "\n".join("@native\n" + s for s in srcs))
        spec = importlib.util.spec_from_file_location(f"ranges{seed}", path)
        g = importlib.util.module_from_spec(spec)
        sys.modules[g.__name__] = g
        spec.loader.exec_module(g)
        for k, s in enumerate(srcs):
            h = {"chk": chk}
            exec(compile(ast.fix_missing_locations(Checked().visit(ast.parse(s))), "<reference>", "exec"), h)
            for _ in range(12):
                a, b = (r.choice(EDGE) if r.random() < .5 else r.randrange(-5, 30) for _ in "ab")
                xs = [r.choice(EDGE) for _ in range(r.randrange(0, 6))]
                want, got = outcome(h[f"f{k}"], a, b, xs), outcome(getattr(g, f"f{k}"), a, b, xs)
                calls += 1
                fine += type(want[0]) is int
                if want != got:
                    bad += 1
                    if bad < 4:
                        print(f"seed {seed} f{k}({a}, {b}, {xs}): {want} != {got}\n{s}")
    print(f"fuzz_ranges: {count} modules, {calls} calls ({fine} without an error), {bad} wrong")
    return bad


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        sys.exit(bool(main(*map(int, sys.argv[1:]))))
