"""fuzz_core.py [first seed] [count] [1: short loops]: random programs for fastpy.core.  LLVM (O2 and O0) and C must agree with CPython
about results, contents of lists passed in, and exceptions; CPython runs with every int result checked against 64 bits."""
import ast, copy, random, sys
from fastpy.core import CheckFailed, load
from fastpy.core.driver import build, strip

MASKS = (255, 0xffff, 0x7fffffff, 2**62, 7)
INTS = [0, 1, 2, 3, 5, -1, -2, -7, 10, 64, 63, 100, 2**31, -2**31, 2**53 + 1, 2**62, -2**62, 2**63 - 1, -2**63 + 1]
FLTS = [0.0, 1.0, -1.0, 0.5, 2.5, -3.25, 1e10, 1e300, -1e-3, 9007199254740993.0, 1e18, 9.3e18]


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.funcs = []
        self.mild = seed % 4 != 0                    # mostly programs that run to the end
        self.within = {}                             # loop variable -> list whose length bounds it

    def ch(self, *xs):
        return self.r.choice(xs)

    def var(self, t):
        xs = [v for v, u in self.env.items() if u == t]
        if self.maybe and self.r.random() < .003:
            xs = [v for v, u in self.maybe.items() if u == t] or xs
        return self.r.choice(xs) if xs else None

    def index(self, xs, d):
        r = self.r.random()
        if self.mild and r < .97:
            safe = [i for i in self.loopvars if self.within.get(i) == xs]
            if safe and r < .85:
                i = self.r.choice(safe)
                return self.ch(i, i, i, f"-{i}", f"{i} - 1", f"-1 - {i}")
            i = self.r.choice(self.loopvars) if self.loopvars and r < .8 else self.var("int") or "3"
            return f"({i} + {self.ch(0, 1, 5)}) % len({xs})"
        i = self.r.choice(self.loopvars) if self.loopvars and r < .75 else self.var("int")
        if i is None or r > .95:
            return str(self.ch(0, 1, -1, 2))
        k = self.var("int") or "2"
        e = self.ch(i, i, f"{i} + 1", f"{i} - 1", f"{i} + {k}", f"{i} - {k}", f"{k} + {i}", f"-{i}", f"{i} * 2", f"{i} - 1 + {k}")
        return f"({e}) % len({xs})" if self.r.random() < .45 else e

    def item(self, t, d):
        """an expression xs[...] of type t"""
        L = f"list[{t}]"
        if t in ("int", "float") and self.r.random() < .4:
            m = self.var(f"list[{L}]")
            if m:
                row = f"{m}[{self.index(m, d)}]"
                return f"{row}[{self.index(row, d) if self.r.random() < .5 else self.index(m, d)}]"
        xs = self.var(L)
        return xs and f"{xs}[{self.index(xs, d)}]"

    def expr(self, t, d=0):
        r, E = self.r.random(), lambda u: self.expr(u, d + 1)
        leaf = d > 3 or r < .3
        if t.startswith("list"):
            return self.list(t, d)
        if r > .93 and d < 3:
            c = self.call(t, d)
            if c:
                return c
        if r > .8:
            v = self.item(t, d)
            if v:
                return v
        if t == "int":
            if leaf:
                v = self.var("int")
                return v if v and self.r.random() < .75 else str(self.ch(*INTS[:11], *(() if self.mild else INTS)))
            k = self.r.randrange(17)
            if self.mild and self.r.random() < .97:
                if k < 5:
                    return self.ch(f"({E('int')} {self.ch('+', '-')} {E('int')})", f"({E('int')} * {E('int')} & {self.ch(*MASKS)})")
                if k < 8:
                    return f"({E('int')} {self.ch('//', '%')} {self.ch(3, 7, 8, 1024, -3, 10, f'({E('int')} | 1)')})"
                if k == 10:
                    return f"({E('int')} {self.ch('<< 1', '>> 3', '>> 40', f'>> ({E('int')} & 127)', '<< 2')})"
                if k == 12:
                    return self.ch(f"(-{E('int')})", f"(~{E('int')})", f"abs({E('int')})", f"(({E('int')} & 31) ** {self.ch(0, 1, 2, 3, 5)})")
            if k < 6:
                return f"({E('int')} {self.ch('+', '-', '*', '+', '-')} {E('int')})"
            if k < 8:
                return f"({E('int')} {self.ch('//', '%')} {self.ch(E('int'), 7, 8, 1024, -3, 10)})"
            if k < 10:
                return f"({E('int')} {self.ch('&', '|', '^')} {self.ch(E('int'), self.ch(*MASKS))})"
            if k == 10:
                return f"({E('int')} {self.ch('<<', '>>')} {self.ch(1, 3, 40, 70, f'({E('int')} & 63)', f'({E('int')} & 127)', E('int'))})"
            if k == 11:
                return f"({E('int')} {self.ch('&', '%')} {self.ch(255, 65536, 2**31)})"
            if k == 12:
                return self.ch(f"(-{E('int')})", f"(~{E('int')})", f"abs({E('int')})", f"({E('int')} ** {self.ch(0, 1, 2, 3, 5)})")
            if k == 13:
                return f"{self.ch('min', 'max')}({E('int')}, {E('int')}{self.ch('', ', ' + E('int'))})"
            if k == 14:
                return self.ch(f"int({E('float')} % 1e9)" if self.mild else f"int({E('float')})", f"int({E('bool')})", f"({E('int')} {self.ch('and', 'or')} {E('int')})")
            if k == 15:
                xs = self.var(self.ch("list[int]", "list[float]", "list[list[int]]"))
                return f"len({xs})" if xs else "4"
            return f"({E('int')} if {E('bool')} else {E('int')})"
        if t == "float":
            if leaf:
                v = self.var("float")
                return v if v and self.r.random() < .7 else repr(self.r.choice(FLTS))
            k = self.r.randrange(11)
            if self.mild and self.r.random() < .97:
                if k == 4:
                    return f"({E('float')} {self.ch('/', '//', '%')} {self.ch(f'(abs({E('float')}) + 1.5)', 2.0, 4, -3.5)})"
                if k == 5:
                    return f"({E('int')} / {self.ch(3, 2**60, 7)})"
                if k == 6:
                    return self.ch(f"math.sqrt(abs({E('float')}))", f"math.exp({E('float')} % 3.0)")
                if k == 7:
                    return self.ch(f"(-{E('float')})", f"abs({E('float')})", f"(({E('float')} % 1000.0) ** 2)", f"({E('int')} * {E('float')})")
            if k < 4:
                return f"({E('float')} {self.ch('+', '-', '*')} {E(self.ch('float', 'int'))})"
            if k == 4:
                return f"({E('float')} {self.ch('/', '//', '%')} {self.ch(E('float'), 2.0, 4)})"
            if k == 5:
                return f"({E('int')} / {self.ch(E('int'), 3, 2**60)})"
            if k == 6:
                return self.ch(f"math.sqrt(abs({E('float')}))", f"math.sin({E('float')})", f"math.sqrt({E('float')})", f"math.exp({E('float')})")
            if k == 7:
                return self.ch(f"(-{E('float')})", f"abs({E('float')})", f"({E('float')} ** 2)", f"({E('int')} * {E('float')})")
            if k == 8:
                return f"{self.ch('min', 'max')}({E('float')}, {E('float')})"
            if k == 9:
                return f"float({E(self.ch('int', 'float', 'bool'))})"
            return f"({E('float')} if {E('bool')} else {E('float')})"
        v = self.var("bool")
        if leaf and v:
            return v
        k, op = self.r.randrange(8), lambda: self.ch("<", "<=", "==", "!=", ">", ">=")
        if k < 3 or d > 4:
            return f"({E('int')} {op()} {E('int')})"
        if k == 3:
            return f"({E('float')} {op()} {E(self.ch('float', 'int'))})"
        if k == 4:
            return f"({E('int')} {op()} {E('int')} {op()} {E('int')})"
        if k == 5:
            return f"({E('bool')} {self.ch('and', 'or', '&', '^', '|')} {E('bool')})"
        if k == 6:
            return f"(not {E(self.ch('bool', 'int', 'float'))})"
        xs = self.var("list[int]")
        return f"bool({xs})" if xs else "True"

    def list(self, t, d):
        it, r = t[5:-1], self.r.random()
        v = self.var(t)
        if v and r < (.3 if it.startswith("list") else .15):
            return v
        if r < .2 and it.startswith("list"):
            n = self.var("int")
            return f"[[0] * ({n} & 3) for _ in range({n} & 7)]" if it == "list[int]" and n else f"[{self.expr(it, d + 1)}]"
        if r < .35:
            m = self.var(f"list[{t}]")
            if m:
                return f"{m}[{self.index(m, d)}]"
        if r < .42:
            return f"([{self.expr(it, d + 2)}] * ({self.expr('int', d + 2)} & 15))"
        if r < .47 and d < 2:
            return f"({self.list(t, d + 2)} if {self.expr('bool', d + 2)} else {self.list(t, d + 2)})"
        if r < .5 and d < 2:
            return f"({self.list(t, d + 2)} {self.ch('or', 'and')} {self.list(t, d + 2)})"
        if r < .55:
            c = self.call(t, d)
            if c:
                return c
        if r < .8 and d < 3:
            old, lv = dict(self.env), list(self.loopvars)
            x = self.ch("q", "w", "i")
            src = self.var("list[int]")
            it2 = f"range({self.ch('', self.ch('1, ', '-2, '))}{self.expr('int', d + 2)} & 15{self.ch('', ', 2', '')})" if self.r.random() < .7 or not src else src
            if ", 2" in it2 and it2.count(",") == 1:
                it2 = it2.replace("range(", "range(0, ")
            self.env[x] = "int"
            self.loopvars.append(x)
            e = f"[{self.expr(it, d + 2)} for {x} in {it2}{self.ch('', '', f' if {self.expr('bool', d + 2)}')}]"
            self.env, self.loopvars = old, lv
            return e
        return "[" + ", ".join(self.expr(it, d + 2) for _ in range(self.r.randrange(1, 5))) + "]"

    def call(self, t, d):
        fs = [f for f in self.funcs if f[2] == t]
        if not fs or self.inloop > 1:
            return None
        n, ps, _ = self.r.choice(fs)
        return f"{n}({', '.join(self.expr(p, d + 2) for p in ps)})"

    def block(self, ind, d):
        out = []
        for _ in range(self.r.randrange(1, 5 if d else 7)):
            out += self.stmt(ind, d)
        return out

    def sub(self, ind, d):
        """a block whose new names are only maybe assigned afterwards"""
        old = dict(self.env)
        b = self.block(ind + "    ", d + 1)
        self.maybe.update({k: v for k, v in self.env.items() if k not in old})
        self.env = old
        return b

    def new(self, t):
        for v, u in self.maybe.items():
            if u == t and v not in self.env and self.r.random() < .3:
                return v
        self.n += 1
        return f"{t[0].replace('f', 'r')}{self.n}" if not t.startswith("list") else f"{'m' if t.startswith('list[list') else 'x'}{self.n}"

    def stmt(self, ind, d):
        r = self.r.random()
        T = lambda: self.ch("int", "int", "int", "float", "float", "bool", "list[int]", "list[float]", "list[bool]", "list[list[int]]", "list[list[float]]")
        if r < .28:
            t = T()
            e = self.expr(t)
            old = self.var(t) if self.r.random() < .5 else None
            v = old if old and old in self.env and old not in self.fixed else self.new(t)
            self.env[v] = t
            return [f"{ind}{v}: {t} = {e}" if t.startswith("list") and v not in self.declared and not self.declared.add(v) else f"{ind}{v} = {e}"]
        if r < .42:
            t = self.ch("int", "int", "float")
            v = self.var(t)
            if v and v in self.env and v not in self.fixed:
                return [f"{ind}{v} {self.ch('+', '-', '*', '+') if t == 'float' else self.ch('+', '-', '*', '//', '%', '&', '^', '+', '+')}= {self.expr(t, 1)}"]
        if r < .58:
            t = self.ch("int", "float", "int", "bool", "list[int]")
            v = self.item(t, 0)
            if v:
                return [f"{ind}{v} {self.ch('', '+', '-', '*') if t in ('int', 'float') else ''}= {self.expr(t, 1)}"]
        if r < .66:
            t = self.ch("int", "float", "list[int]")
            xs = self.var(f"list[{t}]")
            if xs:
                if self.r.random() < .25:
                    return [f"{ind}if len({xs}) > 3:", f"{ind}    {xs}.pop()"] if self.mild else [f"{ind}{xs}.pop()"]
                return [f"{ind}if len({xs}) < 60:", f"{ind}    {xs}.append({self.expr(t, 1)})"]
        if r < .70:
            a, b = self.var("int"), self.var("int")
            if a and b and a != b and a in self.env and b in self.env and not {a, b} & self.fixed:
                return [f"{ind}{a}, {b} = {b}, {self.expr('int', 1)}"]
        if d > 3 or self.inloop > 2:
            return [f"{ind}pass"]
        if r < .80:
            out = [f"{ind}if {self.expr('bool')}:"] + self.sub(ind, d)
            if self.r.random() < .5:
                out += [f"{ind}else:"] + self.sub(ind, d)
            return out
        if r < .96:
            out, lv, fx = [], list(self.loopvars), set(self.fixed)
            i = self.ch("i", "j", "k") if self.r.random() < .8 else self.new("int")
            if self.env.get(i) not in (None, "int") or i in self.fixed:
                return [f"{ind}pass"]
            xs = self.var(self.ch("list[int]", "list[float]", "list[list[int]]"))
            n = f"len({xs})" if xs and self.r.random() < .6 else f"({self.expr('int', 2)} & {self.ch(7, 31)})"
            lo = self.ch("0", "1", "-2", "2", f"({self.expr('int', 2)} & 7)")
            src = self.ch(f"range({n})", f"range({n})", f"range({lo}, {n})", f"range({n} - 1, {lo}, -1)", f"range({n}, -1, -1)", f"range({lo}, {n}, {self.ch(2, 3, f'({self.expr('int', 2)} & 7)')})",
                          "range(9223372036854775800, 9223372036854775807)")
            ys = self.var("list[int]")
            if ys and self.r.random() < .15:
                src = ys
            if self.mild and self.r.random() < .97 and src != ys:
                src = self.ch(f"range(len({xs}))", f"range(len({xs}))", f"range(1, len({xs}))", f"range(len({xs}) - 1, -1, -1)", f"range(0, len({xs}), 3)") if xs else f"range({self.ch(3, 9)})"
            self.within = {k: v for k, v in self.within.items() if k != i}
            if xs and f"len({xs})" in src and "7)" not in src:
                self.within[i] = xs
            self.env[i] = "int"
            self.loopvars.append(i)
            self.inloop += 1
            if self.r.random() < .85:
                self.fixed.add(i)
            if self.r.random() < .5:
                self.fixed |= {v for v, t in self.env.items() if t.startswith("list")}
            b = self.sub(ind, d)
            if self.r.random() < .2:
                b += [f"{ind}    if {self.expr('bool')}:", f"{ind}        {self.ch('break', 'continue')}"] + self.sub(ind, d)
            out = [f"{ind}for {i} in {src}:"] + b
            if self.r.random() < .1:
                out += [f"{ind}else:"] + self.sub(ind, d)
            self.inloop -= 1
            self.loopvars, self.fixed = lv, fx
            del self.env[i]
            self.maybe[i] = "int"
            return out
        if r < .98:
            self.n += 1
            z = f"z{self.n}"
            self.env[z] = "int"
            self.fixed.add(z)
            self.inloop += 1
            b = self.sub(ind, d)
            self.inloop -= 1
            return [f"{ind}{z} = 0", f"{ind}while {z} < {self.ch(3, 10)} and {self.expr('bool')}:", f"{ind}    {z} += 1"] + b
        if r < .99:
            return [f"{ind}assert {self.expr('bool')}, 'no'"]
        return [f"{ind}if {self.expr('bool')}:", f"{ind}    return {self.expr(self.ret)}"]

    def func(self, k):
        T = ["int", "int", "int", "float", "bool", "list[int]", "list[int]", "list[float]", "list[bool]", "list[list[int]]", "list[list[float]]"]
        ps = [self.r.choice(T) for _ in range(self.r.randrange(1, 6))]
        self.ret = self.ch(*T[2:])
        self.env = {f"p{i}": t for i, t in enumerate(ps)}
        self.declared, self.maybe, self.fixed, self.loopvars, self.inloop, self.n = set(self.env), {}, set(), [], 0, 0
        head = f"def f{k}({', '.join(f'{v}: {t}' for v, t in self.env.items())}) -> {self.ret}:"
        body = self.block("    ", 0) + self.block("    ", 0)
        body.append(f"    return {self.expr(self.ret)}")
        self.funcs.append((f"f{k}", ps, self.ret))
        return "\n".join([head, *body])

    def loop_func(self, k):
        """Short functions around innermost loops, for the passes that remove checks: indices at and just past both ends."""
        ps = dict(xs="list[int]", ys="list[float]", m="list[list[int]]", a="int", b="int", c="int")
        off = lambda i: self.ch(i, i, f"{i} + 1", f"{i} - 1", f"{i} + a", f"{i} - b", f"c + {i}", f"{i} + a - 1", f"{i} + (a + b)", f"{i} + a + b", f"{i} * 2")
        row = lambda: f"m[{self.ch('a', 'b', '0', '1', 'a + 1', 'b - 1', 'j', 'j + 1', 'a + b - 1', '-1')}]"

        def read(i):
            q = self.r.randrange(9)
            return (f"xs[{off(i)}]" if q < 3 else f"{row()}[{off(i)}]" if q < 6 else f"int(ys[{off(i)}])" if q == 6 else
                    f"{i} * {self.ch(2**61, 2**60, -2**61, 3)}" if q == 7 else f"m[{off(i)}][{self.ch('a', '0', 'j')}]")

        def line(i):
            q = self.r.randrange(17)
            if q == 16:
                return "s += " + self.ch(f"shrink({self.ch('xs', row())})", "swap(m, i)", "outer(m, i)")
            if q < 7:
                return f"s {self.ch('+', '+', '^', '-')}= {read(i)}"
            if q == 7:
                return f"xs[{off(i)}] {self.ch('', '+')}= {read(i)}"
            if q == 8:
                return f"{row()}[{off(i)}] = {read(i)}"
            if q == 9:
                return f"ys[{off(i)}] = float({read(i)})"
            if q == 10:
                return self.ch("if len(xs) < 40: xs.append(s & 7)", "if len(xs) > 2: s += xs.pop()", f"if len({row()}) > 2: {row()}.pop()")
            if q == 11:
                return f"{row()} = {self.ch('xs', '[s & 3, 2]', '[1] * (s & 7)', row())}"
            if q == 12:
                return f"if {read(i)} {self.ch('<', '==', '>')} {self.ch('s', 'a', '3')}: {self.ch('break', 'continue', 's += 1', 'a += 1')}"
            if q == 13:
                return f"xs, {self.ch('b', 'c')} = {self.ch('xs', row())}, {self.ch('b', 'a')}"
            return f"s = max(s, {read(i)}) + helper({read(i)}, {self.ch('xs', row())})"
        body = ["    s = 0"]
        for _ in range(self.r.randrange(1, 3)):
            ind = "    "
            if self.r.random() < .5:
                body.append(f"    for j in range({self.ch('len(m)', 'len(m) - 1', '2')}):")
                ind = "        "
            else:
                body.append("    j = 0")
            src = self.ch("len(xs)", "len(xs) - 1", "1, len(xs)", "1, len(xs) - 1", "a, b", "a, len(ys)", "len(xs) - 1, -1, -1", "b, a, -1", "0, len(xs), 2", "len(xs), 0, -2", "a, len(xs), c", f"len({row()})", f"len({row()}) - 1", "c")
            body += [f"{ind}for i in range({src}):"] + [f"{ind}    {line('i')}" for _ in range(self.r.randrange(1, 4))]
        self.funcs.append((f"f{k}", list(ps.values()), "int"))
        return "\n".join([f"def f{k}({', '.join(f'{v}: {t}' for v, t in ps.items())}) -> int:", *body, "    return s"])

    def loop_args(self):
        n = self.r.choice([0, 1, 2, 3, 4, 6, 9])
        big = lambda k: self.r.choice(INTS) if self.r.random() < .05 else k
        ints = lambda n: [self.r.randrange(-9, 90) for _ in range(n)]
        w = self.r.choice([n, n, n + 1, 3])
        return [ints(n), [float(v) for v in ints(self.r.choice([n, n + 1, n + 2]))], [ints(self.r.choice([w, w, w, w + 1, 2])) for _ in range(self.r.choice([2, 3, 4]))],
                *(big(self.r.choice([0, 0, 1, 1, 2, -1, 3, n, n - 1])) for _ in range(3))]

    def value(self, t):
        if t == "int":
            return self.r.choice(INTS) if self.r.random() < (.05 if self.mild else .4) else self.r.randrange(-3, 40)
        if t == "float":
            return self.r.choice(FLTS)
        if t == "bool":
            return self.r.random() < .5
        n = self.ch(4, 8, 8, 20) if self.mild and not t.startswith("list[list") else self.ch(0, 1, 4, 8, 20) if not t.startswith("list[list") else self.ch(1, 4, 8)
        v = [self.value(t[5:-1]) if t[5:-1] != "int" or self.r.random() < .1 else self.r.randrange(-50, 50) for _ in range(n)]
        if t.startswith("list[list") and self.r.random() < .2:
            v[-1] = v[0]                             # the same row twice
        return v


class Checked(ast.NodeTransformer):
    """int results must fit 64 bits, except under a constant mask."""
    def ck(self, e):
        return ast.Call(ast.Name("ck_", ast.Load()), [e], [])

    def const(self, e):
        return e.value if isinstance(e, ast.Constant) and type(e.value) is int else -1

    def free(self, e):
        """the operand of a mask: + - * and so on may exceed 64 bits"""
        if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Sub, ast.Mult, ast.BitAnd, ast.BitOr, ast.BitXor)):
            e.left, e.right = self.free(e.left), self.free(e.right)
            return e
        if isinstance(e, ast.BinOp) and isinstance(e.op, ast.LShift) and 0 <= self.const(e.right) < 64:
            e.left = self.free(e.left)
            return e
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub) and not isinstance(e.operand, ast.Constant):
            e.operand = self.free(e.operand)
            return e
        return self.visit(e)

    def visit_BinOp(self, e):
        c, l = self.const(e.right), self.const(e.left)
        if isinstance(e.op, ast.BitAnd) and c >= 0 or isinstance(e.op, ast.Mod) and c > 0 and c & c - 1 == 0:
            e.left = self.free(e.left)
        elif isinstance(e.op, ast.BitAnd) and l >= 0:
            e.right = self.free(e.right)
        else:
            self.generic_visit(e)
        return self.ck(e)

    def visit_UnaryOp(self, e):
        self.generic_visit(e)
        return self.ck(e)

    def visit_Call(self, e):
        self.generic_visit(e)
        return self.ck(e) if isinstance(e.func, ast.Name) and e.func.id in ("abs", "int") else e

    def visit_AugAssign(self, s):
        if isinstance(s.target, ast.Name):
            return ast.copy_location(ast.Assign([s.target], self.ck(ast.BinOp(ast.Name(s.target.id, ast.Load()), s.op, self.visit(s.value)))), s)
        f = ast.Lambda(ast.arguments([], [ast.arg("v_")], None, [], [], None, []), self.ck(ast.BinOp(ast.Name("v_", ast.Load()), s.op, self.visit(s.value))))
        return ast.copy_location(ast.Expr(ast.Call(ast.Name("aug_", ast.Load()), [self.visit(s.target.value), self.visit(s.target.slice), f], [])), s)

    def visit_AnnAssign(self, s):
        s.value = self.visit(s.value)
        return s

    def visit_FunctionDef(self, s):
        s.body = [self.visit(x) for x in s.body]
        return s


def ck_(v):
    if type(v) is int and not -2**63 <= v < 2**63:
        raise OverflowError
    return v


def aug_(xs, i, f):
    xs[i] = f(xs[i])


class Endless(Exception):
    pass


def range_(*a):
    r = range(*a)
    if r and (r[-1] - r[0]) // r.step > 200000:
        raise Endless
    return r


def outcome(f, args):
    args = copy.deepcopy(args)                       # keeps rows that are the same list the same
    try:
        r = f(*args)
    except Exception as e:
        r = type(e).__name__.replace("MemoryError", "OverflowError").replace("NameError", "UnboundLocalError")      # 1 << huge in CPython
    return repr(r), repr(args)


HELPER = "def helper(x: int, xs: list[int]) -> int:\n    return (x ^ len(xs)) & 3\n" \
    "def shrink(xs: list[int]) -> int:\n    if len(xs) > 2:\n        return xs.pop() & 7\n    return 1\n" \
    "def swap(m: list[list[int]], k: int) -> int:\n    m[k & 1] = m[k & 3]\n    return k & 3\n" \
    "def outer(m: list[list[int]], k: int) -> int:\n    return swap(m, k) + 1\n"


def main(first=0, count=100, loops=0):
    calls = rejected = 0
    kinds, bad = {}, 0
    for seed in range(first, first + count):
        g = Gen(seed)
        random.seed(seed)
        src = "import math\n" + (HELPER + "\n".join(g.loop_func(k) for k in range(6)) if loops else "\n".join(g.func(k) for k in range(6))) + "\n"
        funcs, diags, _ = build(src)
        if funcs is None:
            rejected += 1
            if any(d.code not in ("unbound", "overflow") for d in diags if d.severity == "error"):
                print(f"seed {seed}: rejected", next(d for d in diags if d.severity == "error" and d.code not in ("unbound", "overflow")), src.splitlines()[next(d for d in diags if d.severity == "error" and d.code not in ("unbound", "overflow")).line - 1])
                bad += 1
            continue
        ref = dict(ck_=ck_, aug_=aug_, range=range_)
        exec(compile(ast.fix_missing_locations(Checked().visit(strip(ast.parse(src)))), "ref", "exec"), ref)
        mods = {"llvm": load(src)[1], "llvm-O0": load(src, opt=0)[1], "c": load(src, backend="c", opt=2 if seed % 2 else 0)[1]}
        for name, ps, _ in g.funcs:
            for _ in range(60 if loops else 6):
                args = g.loop_args() if loops else [g.value(p) for p in ps]
                want = outcome(ref[name], args)
                if want[0] == "'Endless'":
                    continue
                calls += 1
                k = want[0] if want[0].startswith("'") else "value"
                kinds[k] = kinds.get(k, 0) + 1
                for m, ns in mods.items():
                    got = outcome(ns[name], args)
                    if got != want:
                        bad += 1
                        print(f"seed {seed} {m} {name}{tuple(args)!r}\n  want {want}\n  got  {got}"[:1500])
                        break
                if bad > 5:
                    print(src)
                    return 1
    print(f"seeds {first}-{first + count - 1}: {calls} calls, {rejected} modules rejected for unbound variables, {bad} bad; outcomes {kinds}")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:])))
