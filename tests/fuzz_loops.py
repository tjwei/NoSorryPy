"""Differential fuzzing of loops over native lists: bounds, aliasing, resizing, ranges, versioned loops.
Same contract as fuzz.py; list arguments must also end up equal, unless an OverflowError trap was raised."""
from __future__ import annotations
import copy, importlib.util, os, random, signal, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fastpy
from fastpy import engine

HEAD = "from __future__ import annotations\nfrom fastpy import native\n@native\ndef poly(p: int, q: int) -> int:\n    return (p + q) * (p + 1) // 2 + q\n@native\ndef inv(p: int, q: int) -> float:\n    return 1.0 / ((p + q) * 2 + 1)\n@native\ndef grow(z: list[int], v: int):\n    z.append(v)\n"


class G:
    def __init__(self, r): self.r = r; self.loopvars = []; self.depth = 0
    def idx(self):
        r = self.r; v = r.choice(self.loopvars) if self.loopvars else "k"
        return r.choice([v, v, v, f"{v} + 1", f"{v} - 1", f"{v} + k", f"k - {v}", f"n - 1 - {v}", f"{v} + k - 1", "k", "0", "-1", "2", f"({v} * 3) % 5", f"a[{v}] % 4"])
    def ie(self, d=2):
        r = self.r
        if d == 0 or r.random() < .25:
            return r.choice(["k", "n", "acc", "u", "1", "2", "7", *self.loopvars, f"a[{self.idx()}]", f"b[{self.idx()}]", f"m[{self.idx()}][{self.idx()}]", f"loc[{self.idx()}]",
                             f"ord(s[{self.idx()}])", f"t[{self.idx()}]", "len(a)", "len(b)", "int(True)"])
        a, b = self.ie(d - 1), self.ie(d - 1)
        return r.choice([f"({a} + {b})", f"({a} - {b})", f"({a} % 1009 * {b})", f"({a} % 7)", f"({a} // 3)", f"({a} ^ {b})", f"min({a}, {b})", f"max({a}, {b}, 3)", f"({a} if {self.cond()} else {b})", f"poly({a}, {b})", f"({a} // {b})", f"(({a} * {b} + 5) & 1023)"])
    def fe(self):
        r = self.r; i = self.idx
        return r.choice([f"x[{i()}]", f"x[{i()}] + x[{i()}] * 0.5", f"f + x[{i()}]", f"inv({r.choice(self.loopvars or ['k'])}, k)", f"abs(x[{i()}]) / 3", "f", f"max(f, x[{i()}])"])
    def cond(self):
        r = self.r; a, b = self.ie(0), self.ie(0)
        c = f"{a} {r.choice(['<', '<=', '==', '!=', '>', '>='])} {b}"
        return r.choice([c, c, f"{c} or ({self.ie(0)} == 2 and a[{self.idx()}])", f"{c} and {self.ie(0)} > 1", f"not ({c} and {self.ie(0)})", f"flag[{self.idx()}]", f"0 <= {a} < {b}"])
    def rng(self):
        r = self.r; o = self.loopvars[-1] if self.loopvars else "k"
        return r.choice(["range(n)", "range(n)", "range(len(a))", "range(1, n)", "range(1, len(a) - 1)", f"range({o}, n)", "range(n - 1, -1, -1)", "range(n, k, -1)", "range(-2, 3)", "range(k, n + 1)", "range(0, n, 2)", "range(len(b) - 1)"])
    def stmts(self, ind, k):
        return "".join(self.stmt(ind) for _ in range(k))
    def stmt(self, ind):
        r = self.r; p = "    " * ind; q = r.random()
        if q < .22 and self.depth < 3:
            v = f"i{self.depth}"; it = self.rng(); self.depth += 1; self.loopvars.append(v)
            s = f"{p}for {v} in {it}:\n" + self.stmts(ind + 1, r.randint(1, 4)); self.loopvars.pop(); self.depth -= 1
            return s
        if q < .27 and self.depth < 3:
            it, tv = r.choice([("a", "u"), ("b", "u"), ("t", "u"), ("loc", "u"), ("x", "f")])
            self.depth += 1; s = f"{p}for {tv} in {it}:\n" + self.stmts(ind + 1, r.randint(1, 2)); self.depth -= 1
            return s
        if q < .37:
            s = f"{p}if {self.cond()}:\n" + self.stmts(ind + 1, r.randint(1, 2))
            return s + (f"{p}else:\n" + self.stmts(ind + 1, 1) if r.random() < .4 else "")
        if q < .40 and self.loopvars: return f"{p}if {self.cond()}:\n{p}    {r.choice(['break', 'continue'])}\n"
        if q < .43: return f"{p}if {self.cond()}:\n{p}    acc += {r.choice([1, 3, 2**62])}\n"
        if q < .58: return f"{p}{r.choice(['a', 'b', 'loc'])}[{self.idx()}] = {self.ie()}\n"
        if q < .66: return f"{p}{r.choice(['a', 'b', 'loc'])}[{self.idx()}] {r.choice(['+=', '-=', '^='])} {self.ie(1)}\n"
        if q < .72: return f"{p}m[{self.idx()}][{self.idx()}] {r.choice(['=', '+='])} {self.ie(1)}\n"
        if q < .80: return f"{p}x[{self.idx()}] = {self.fe()}\n"
        if q < .84: return f"{p}f = {self.fe()}\n"
        if q < .86: 
            l, c = r.choice([('a', 'a.append(acc % 9)'), ('b', 'grow(b, k)'), ('loc', 'loc.append(k)'), ('m', 'm.append([k, 1])'), ('loc', 'grow(loc, 4)'), ('a', 'grow(a, a[0])')])
            return f"{p}if len({l}) < 20:\n{p}    {c}\n"
        if q < .88: return f"{p}{r.choice(['a, b = b, a', 'a[0], a[1] = a[1], a[0]', 'm[0], m[1] = m[1], m[0]', 'loc = [1] * 6', 'flag[k] = not flag[k]'])}\n"
        if q < .89: return f"{p}if len(a) > 3:\n{p}    acc += a.pop()\n"
        return f"{p}{r.choice(['acc', 'u'])} {r.choice(['=', '+=', '+='])} {self.ie()}\n"


def gen(seed, nf=10):
    r = random.Random(seed); out = [HEAD]
    for i in range(nf):
        g = G(r)
        body = f"    for i0 in {g.rng()}:\n"; g.depth = 1; g.loopvars = ["i0"]; body += g.stmts(2, r.randint(2, 5)); g.loopvars = []; g.depth = 0
        out.append(f"@native\ndef f{i}(a: list[int], b: list[int], m: list[list[int]], x: list[float], s: str, t: bytes, n: int, k: int):\n"
                   f"    acc = 0\n    u = 0\n    f = 0.5\n    loc = [0] * 6\n    flag = [False] * 8\n{body}" + g.stmts(1, 2) + "    return acc, u, f, [v for v in loc], len(flag)\n")
    return "\n".join(out)


sys.set_int_max_str_digits(0)


class Slow(Exception): pass
def _alarm(*_): raise Slow
signal.signal(signal.SIGALRM, _alarm)


def call(f, a):
    try: r = ("ok", repr(f(*a)))
    except Slow: raise
    except Exception as e: r = ("exc", type(e).__name__)
    return r, repr(a[:4])


def main(start, count):
    os.environ["FASTPY_CACHE"] = engine.CACHE = engine._b.CACHE = tempfile.mkdtemp()
    N, D = engine.nlist[int], engine.nlist[float]
    I = engine._rt.nlist_types["i"]; F = engine._rt.nlist_types["d"]
    n = trap = exc = unc = slow = 0
    for seed in range(start, start + count):
        src = gen(seed); path = os.path.join(engine.CACHE, f"fl{seed}.py"); open(path, "w").write(src)
        spec = importlib.util.spec_from_file_location(f"fl{seed}", path); m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m
        spec.loader.exec_module(m); r = random.Random(seed)
        fns = [v for k, v in vars(m).items() if k[0] == "f" and k[1:].isdigit()]
        plain = {k: getattr(v, "func", v) for k, v in vars(m).items()}     # the same source, interpreted throughout
        import types
        for f in fns:
            ref = types.FunctionType(f.func.__code__, plain)
            for c in range(60):
                L = r.choice([5, 6, 8, 9]); vals = [0, 1, 2, 3, -1, 5, 9, 2**40, 2**62] if r.random() < .15 else [0, 1, 2, 3, -1, 5, 9]
                a = [r.choice(vals) for _ in range(L)]; b = a if r.random() < .15 else [r.choice(vals) for _ in range(r.choice([L, L, 6]))]
                mm = [[r.choice(vals) for _ in range(r.choice([L, L, 4]))] for _ in range(r.choice([L, 5]))]
                if r.random() < .1: mm[1] = mm[0]
                x = [r.choice([0.5, 1.0, -2.25, 3.0]) for _ in range(L)]
                rest = [r.choice(["abcdefghij", "漢字abcdefg", "xyzzy"]), bytes(range(1, 10)), r.choice([L, L, L - 1, L + 1, 0, 1, 3]), r.choice([0, 1, 1, 2, -1, 3])]
                w = copy.deepcopy([a, b, mm, x]) + rest
                if c % 6 == 5: g = copy.deepcopy([a, b, mm, x]) + rest                    # ordinary lists through the bridge
                else:
                    na = I(a); nm = [I(q) for q in mm]
                    if mm[1] is mm[0]: nm[1] = nm[0]
                    g = [na, na if b is a else I(b), nm, F(x)] + rest
                
                signal.setitimer(signal.ITIMER_REAL, .03)
                try: want = call(ref, w)
                except Slow: slow += 1; continue
                finally: signal.setitimer(signal.ITIMER_REAL, 0)
                got = call(f, g); n += 1; exc += want[0][0] == "exc"
                if want != got:
                    if got[0] == ("exc", "OverflowError"): trap += 1; continue
                    print(f"MISMATCH seed={seed} {f.__name__} case={c} n={rest[2]} k={rest[3]} a={a} b={b} alias={b is a}\n  cpython {want}\n  fastpy  {got}\n  {path}"); return 1
        for i in engine.Unit.of(m.__dict__).fns.values():
            if i.bad: unc += 1; print("not compiled:", seed, i.name, i.bad)
        engine.Unit.units.clear()
    print(f"ok: {n} calls, {exc} raised in CPython, {trap} trapped as OverflowError (allowed), {unc} functions not compiled, {slow} skipped as slow")


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2])))
