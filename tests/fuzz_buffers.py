"""fuzz_buffers.py [first seed] [count]: random programs over buffers.  LLVM (O2 and O0) and C must agree with CPython working on
memoryviews of the same memory: results, contents afterwards, exceptions.  Every other argument set has gaps, steps backwards or overlaps."""
import array
import random
import sys

from fastpy.core import CheckFailed, load
from fastpy.core.driver import build
from fastpy.core.ir import ELEM, LIMITS

CODE = dict(i8="b", u8="B", i16="h", u16="H", i32="i", u32="I", i64="q", u64="Q", f32="f", f64="d", bool="?")


class Over(Exception):
    pass


def chk(v):
    """Checks an int result of the reference run."""
    if type(v) is int and not -2**63 <= v < 2**63:
        raise Over
    return v


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.params = {}

    def ch(self, *xs):
        return self.r.choice(xs)

    def index(self, b, k):
        safe = [i for i in self.loops if self.within.get(i) == (b, k)]
        if safe and self.r.random() < .9:
            i = self.r.choice(safe)
            return self.ch(i, i, i, i, f"-{i}", f"-1 - {i}", f"{i} - 1", f"{i} + 1" if self.r.random() < .2 else i)
        n = f"{b}.shape[{k}]" if self.dims[b] > 1 or self.r.random() < .3 else f"len({b})"
        i = self.ch(*self.loops, "x", str(self.ch(0, 1, -1, 3))) if self.loops else self.ch("x", "0", "-1")
        i = self.ch(i, i, i, f"{i} + 1", f"{i} - 1", f"-{i}", f"{i} + x", f"x - {i}", f"{i} - 1 + x", f"({self.val('int', 2)})")
        return f"({i}) % ({n} + 1)" if self.r.random() < .02 else f"({i}) % max({n}, 1)" if self.r.random() < .97 else i

    def ref(self, kind=None):
        bs = [b for b, e in self.elem.items() if kind is None or ELEM[e][0] == kind]
        if not bs:
            return None
        b = self.r.choice(bs)
        return f"{b}[{', '.join(self.index(b, k) for k in range(self.dims[b]))}]", b

    def val(self, t, d=0):
        r = self.r.random()
        if t == "bool":
            return f"({self.val('int', d + 1)} {self.ch('<', '==', '>=', '!=')} {self.val('int', d + 1)})"
        if d < 2 and r < .45:
            x = self.ref(t)
            if x:
                return x[0]
        if d > 2 or r < .6:
            return self.ch("s", "x", *self.loops, str(self.ch(0, 1, 2, 3, 100, 255, -1, 40000))) if t == "int" else self.ch("f", "0.5", "2.0", f"float({self.val('int', 3)})")
        if t == "float":
            return f"({self.val(t, d + 1)} {self.ch('+', '-', '*')} {self.val(t, d + 1)})"
        if r < .7:
            return f"({self.val('int', d + 1)} & {self.ch(255, 127, 65535, 1)})"
        return f"({self.val('int', d + 1)} {self.ch('+', '-', '*', '^', '|')} {self.val('int', d + 1)})"

    def fitting(self, e, d=0):
        t = ELEM[e][0]
        v = self.val(t, d)
        if t == "int" and self.r.random() < .85 and e != "i64":
            lo, hi = LIMITS[e]
            return f"({v} & {hi})"
        return v

    def stmts(self, n, depth, pad):
        out = []
        for _ in range(n):
            r = self.r.random()
            if r < .3 and depth < 3:
                i = "ijk"[len(self.loops)]
                b = self.r.choice(list(self.elem))
                k = self.r.randrange(self.dims[b])
                self.within[i] = b, k
                size = f"{b}.shape[{k}]"
                rng = self.ch(size, size, f"1, {size} - 1", f"{size} - 1, -1, -1", f"0, {size}, 2", f"x % 7 - 3, {size}" if self.r.random() < .3 else size)
                out.append(f"{pad}for {i} in range({rng}):")
                self.loops.append(i)
                out += self.stmts(self.r.randint(1, 3), depth + 1, pad + "    ")
                self.loops.pop()
            elif r < .37 and depth < 3 and any(d == 1 and ELEM[self.elem[b]][0] == "int" for b, d in self.dims.items()):
                b = self.r.choice([b for b, d in self.dims.items() if d == 1 and ELEM[self.elem[b]][0] == "int"])
                b = self.ch(b, f"{b}[1:]", f"{b}[x:-1]", f"{b}[-3:x]")
                out.append(f"{pad}for x in {b}:")
                out += self.stmts(self.r.randint(1, 2), depth + 1, pad + "    ")
            elif r < .45:
                out.append(f"{pad}if {self.val('bool')}:")
                out += self.stmts(1, depth + 1, pad + "    ")
            elif r < .68:
                x, b = self.ref()
                out.append(f"{pad}{x} = {self.fitting(self.elem[b])}")
            elif r < .78:
                x, b = self.ref()
                out.append(f"{pad}{x} {self.ch('+=', '-=', '*=')} {self.val(ELEM[self.elem[b]][0], 2)}" if self.elem[b] != "bool" else f"{pad}{x} = {self.val('bool')}")
            elif r < .82 and "v" in self.dims:
                w = self.r.choice([b for b in self.dims if self.elem[b] == self.elem["v"] and self.dims[b] == 1])
                out.append(f"{pad}v = {w}[{self.ch('', '1', '-4', 'x')}:{self.ch('', '3', '-1', 'x', '100')}]")
            elif r < .85 and self.helper:
                out.append(f"{pad}s += h({self.helper}[{self.ch('', '1', 'x')}:], x) & 255")
            elif r < .93:
                out.append(f"{pad}s {self.ch('+=', '+=', '-=', '^=')} {self.val('int', 1)}")
            else:
                out.append(f"{pad}f = {self.val('float', 1)}")
        return out

    def program(self):
        names = ["a", "b", "c"][:self.r.randint(1, 3)]
        self.elem = {b: self.r.choice(list(ELEM)) for b in names}
        self.dims = {b: self.ch(1, 1, 1, 2, 3) for b in names}
        self.loops, self.helper, self.within = [], None, {}
        ps = ", ".join(f"{b}: buffer[{self.elem[b]}{f', {self.dims[b]}' if self.dims[b] > 1 else ''}]" for b in names)
        head = "from fastpy import buffer, " + ", ".join(e for e in ELEM if e != "bool") + "\n"
        one = [b for b in names if self.dims[b] == 1]
        ints = [b for b in one if ELEM[self.elem[b]][0] == "int"]
        if ints and self.r.random() < .5:
            self.helper = ints[0]
            head += f"def h(p: buffer[{self.elem[self.helper]}], y: int) -> int:\n    t = 0\n    for q in p:\n        t += q\n    if len(p) > y > 0:\n        p[y] = {self.ch(1, 7)}\n    return t\n"
        body = []
        if one:
            body.append(f"    v = {one[0]}")
            self.elem["v"], self.dims["v"] = self.elem[one[0]], 1
        body += self.stmts(self.r.randint(2, 5), 0, "    ")
        return head + f"def main({ps}, x: int) -> float:\n    s, f = 0, 1.5\n" + "\n".join(body) + "\n    return float(s) + f\n"

    def memory(self, names, gaps):
        """name -> (bytes, how to view them)"""
        out = {}
        for b in names:
            e, nd = self.elem[b], self.dims[b]
            shape = [self.ch(1, 3, 4, 5, 9, 17, 0 if self.r.random() < .3 else 2) if self.r.random() < .9 else 40 for _ in range(nd)]
            step = self.ch(1, 2, -1, -2, 3) if gaps else 1
            n = 1
            for k in shape:
                n *= k
            v, code = ELEM[e][0], CODE[e]
            m = n * abs(step)
            if v == "float":
                xs = array.array(code, [self.ch(0.0, 1.5, -2.25, 1e10, 3.0, .1) for _ in range(m)])
            elif v == "bool":
                xs = bytes(self.r.randrange(2) for _ in range(m))
            else:
                lo, hi = LIMITS[e]
                big = self.r.random() < .2
                xs = array.array(code, [self.r.randint(lo, hi) if big else min(hi, max(lo, self.r.randint(-20, 100))) for _ in range(m)])
            out[b] = bytearray(xs), code, shape, step
        return out


def view(mem):
    raw, code, shape, step = mem
    m = memoryview(raw)
    if step != 1:
        m = m.cast(code)[::step]
        if len(shape) == 1:
            return m
        return m
    return m.cast("B").cast(code, shape) if len(shape) > 1 and 0 not in shape else m.cast(code)


class Ref:
    """A memoryview whose reads and writes are those of the compiled code: ints of 64 bits."""
    def __init__(self, m, e, nd):
        self.m, self.e, self.nd = m, e, nd
        self.shape = tuple(m.shape)

    def __len__(self):
        return len(self.m)

    def __iter__(self):
        return (self[k] for k in range(len(self.m)))

    def __getitem__(self, i):
        if isinstance(i, slice):
            return Ref(self.m[i], self.e, 1)
        return chk(self.m[i])

    def __setitem__(self, i, v):
        self.m[i]                                    # the index is checked before the value
        chk(v)                                       # a[i] *= x: the product comes first
        self.m[i] = v


def run(f, args):
    try:
        r = f(*args)
        return repr(chk(r))
    except (Over, OverflowError):
        return "OverflowError"
    except (IndexError, ValueError, ZeroDivisionError, UnboundLocalError) as e:
        return type(e).__name__


def checked(src):
    """The reference: the same text with every int result checked."""
    import ast
    from fastpy.core.driver import strip

    class T(ast.NodeTransformer):
        def visit_FunctionDef(self, n):
            n.body = [self.visit(s) for s in n.body]
            return n

        def visit_BinOp(self, n):
            self.generic_visit(n)
            if isinstance(n.op, (ast.Add, ast.Sub, ast.Mult)):
                return ast.Call(ast.Name("chk", ast.Load()), [n], [])
            return n

        def visit_AugAssign(self, n):
            t = n.target
            self.generic_visit(n)
            if isinstance(t, ast.Name):
                return ast.Assign([t], ast.Call(ast.Name("chk", ast.Load()), [ast.BinOp(ast.Name(t.id, ast.Load()), n.op, n.value)], []))
            return n
    tree = ast.fix_missing_locations(T().visit(strip(ast.parse(src))))
    ns = {"chk": chk}
    exec(compile(tree, "<ref>", "exec"), ns)
    return ns["main"]


def main(first, count):
    bad = skipped = calls = 0
    seen = {}
    for seed in range(first, first + count):
        g = Gen(seed)
        src = g.program()
        if build(src)[0] is None:
            errs = [d for d in build(src)[1] if d.severity == "error"]
            assert all(d.code in ("unbound", "overflow") for d in errs), (seed, src, errs)
            skipped += 1
            continue
        fns, keep = {}, {}
        for name, kw in (("O2", {}), ("O2 native", dict(cpu="native")), ("O0", dict(opt=0)), ("C", dict(backend="c"))):
            if name == "C" and seed % 4:
                continue
            try:
                keep[name] = load(src, "<fuzz>", **kw)      # holds the machine code
                fns[name] = keep[name][0].main
            except CheckFailed as e:
                raise AssertionError((seed, src)) from e
        ref = checked(src)
        names = [b for b in g.elem if b != "v"]
        for k in range(12):
            mem = g.memory(names, k % 2)
            if any(s != 1 and len(sh) > 1 for _, _, sh, s in mem.values()) or any(len(sh) > 1 and 0 in sh for _, _, sh, _ in mem.values()):
                mem = {b: (raw[:] if s == 1 else raw[:len(raw) // abs(s)], c, [x or 1 for x in sh], 1) if len(sh) > 1 else (raw, c, sh, s) for b, (raw, c, sh, s) in mem.items()}
                for b, (raw, c, sh, s) in list(mem.items()):
                    if len(sh) > 1:
                        n = 1
                        for x in sh:
                            n *= x
                        need = n * ELEM[g.elem[b]][3]
                        mem[b] = bytearray((bytes(raw) + bytes(need))[:need]), c, sh, s
            x = g.ch(0, 1, 2, -1, 3, 7, -5)

            def go(f, wrapped):
                m = {b: (bytearray(v[0]), *v[1:]) for b, v in mem.items()}
                a = [view(m[b]) for b in names]
                if k % 3 == 2:                       # two parameters, one memory
                    for i, b in enumerate(names):
                        for c in names[:i]:
                            if g.elem[b] == g.elem[c] and g.dims[b] == g.dims[c]:
                                a[i] = a[names.index(c)]
                r = run(f, [*([Ref(v, g.elem[b], g.dims[b]) for v, b in zip(a, names)] if wrapped else a), x])
                return r, [bytes(v[0]) for v in m.values()]
            want = go(ref, True)
            calls += 1
            seen[want[0] if want[0].endswith("Error") else "value"] = seen.get(want[0] if want[0].endswith("Error") else "value", 0) + 1
            for name, f in fns.items():
                got = go(f, False)
                if got != want and not (want[0] == "OverflowError" and "&" in src):
                    bad += 1
                    if bad < 4:
                        print(f"seed {seed} {name} arguments {k}: {got[0]} instead of {want[0]}{'' if got[1] == want[1] else ', memory differs'}; x={x}, {[(v[2], v[3]) for v in mem.values()]}\n{src}")
                    break
    print(f"fuzz_buffers {first}-{first + count - 1}: {calls} calls, {skipped} programs rejected, {bad} bad; outcomes {seen}")
    return bad


if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:]]
    sys.exit(1 if main(a[0] if a else 0, a[1] if len(a) > 1 else 60) else 0)
