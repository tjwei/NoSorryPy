"""Random programs with variables that hold a tuple or None, which core/apart.py takes apart.  The items say when they go away.  Compared with Python.

    fuzz_apart.py FIRST COUNT [c]        c: with the C compiler as back end"""
import os
import random
import sys
import tempfile
import types

sys.path.insert(len(sys.path) if "FASTPY_LIB" in os.environ else 0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if "c" in sys.argv[3:]:
    os.environ["FASTPY_BACKEND"] = "c"

DIR = tempfile.TemporaryDirectory()
HEAD = '''from __future__ import annotations
MODE
LOG = []
class D:
    def __init__(self, n):
        self.n = n
    def __del__(self):
        LOG.append(self.n)
    def __repr__(self):
        return f"D{self.n}"
class Bad:
    def __init__(self):
        self.k = 0
    def __call__(self, n):
        self.k += 1
        if self.k % 5 == 4:
            raise ValueError(n)
        return D(n)
'''
TYPE = "tuple[object, float | None, object] | None"


class Gen:
    def __init__(self, r):
        self.r, self.fns = r, []

    def var(self):
        return self.r.choice(self.vars)

    def tup(self):
        r = self.r
        self.k += 1
        x = r.choice(("None", "x", "x * 2.0", "t", "x if n > 1 else None"))
        o = lambda: r.choice((f"new({self.k})", f"new({self.k} + k)", "o", "o", "None"))
        return f"({o()}, {x}, {o()})"

    def value(self):
        r, k = self.r, self.r.randrange(10)
        if k < 4:
            return self.tup()
        if k < 7:
            return self.var()
        if k < 9 and self.fns:
            return f"{r.choice(self.fns)}(n - 1, {r.choice(('x', 'x + 1.0', '-x'))}, k, o, new)"
        return "None"

    def stmt(self, ind, d=0):
        r, p, v = self.r, "    " * ind, self.var()
        k = r.randrange(18 if d < 2 else 11)
        if k < 4:
            return [f"{p}{v} = {self.value()}"]
        if k == 4:
            return [f"{p}if {v} is not None:", f"{p}    o, t, u = {v}", *([f"{p}    LOG.append((t, repr(u)))"] * r.randrange(2))]
        if k == 5:
            return [f"{p}if {v} is not None and {v}[1] is not None and {v}[1] > {r.choice(('0.5', 'x', '-1.0'))}:", *self.body(ind + 1, d + 1)]
        if k == 6:
            return [f"{p}LOG.append('{ind}{d}')"]
        if k == 7:
            return [f"{p}o = {v}[{r.choice((0, 2))}]"]                    # TypeError, if it is None
        if k == 8:
            return [f"{p}k = k * {r.choice((3, 65537, 2**40))} + 1"]       # does not fit at some time: Python does the rest
        if k == 9:
            return [f"{p}{v}, {self.var()} = {self.var()}, {v}"]
        if k == 10:
            return [f"{p}{r.choice(('o', 'u'))} = {r.choice(('None', 'new(k % 100)'))}"]
        if k < 13:
            return [f"{p}if {r.choice((f'{v} is None', f'{v}', f'not {v}', 'k % 2 == 0'))}:", *self.body(ind + 1, d + 1), *([f"{p}else:", *self.body(ind + 1, d + 1)] if r.random() < .5 else [])]
        if k < 16:
            i = f"i{ind}"
            out = [f"{p}for {i} in range({r.randint(1, 4)}):"]
            if r.random() < .5:
                w = self.var()
                out += [f"{p}    {w} = {self.tup()}", f"{p}    if {w}[1] is not None and ({v} is None or {v}[1] is None or {w}[1] < {v}[1]):", f"{p}        {v} = {w}"]
            return [*out, *self.body(ind + 1, d + 1), *([f"{p}    if {v} is {r.choice(('', 'not '))}None:", f"{p}        {r.choice(('break', 'continue'))}"] if r.random() < .3 else [])]
        if k == 16:
            return [f"{p}try:", *self.body(ind + 1, d + 1), f"{p}except (TypeError, ValueError):", *self.body(ind + 1, d + 1)]
        return [f"{p}if k > {r.randint(1, 60)}:", f"{p}    return {self.value()}"]

    def body(self, ind, d):
        return [l for _ in range(self.r.randint(1, 3)) for l in self.stmt(ind, d)]

    def function(self, name):
        r = self.r
        self.vars, self.k = ["a", "b", "c"], 100 * len(self.fns)
        out = ["@native", f"def {name}(n: int, x: float, k: int, o: object, new: object) -> {TYPE}:", "    if n <= 0:", "        return None",
               *(f"    {v}: {TYPE} = {r.choice(('None', self.tup().replace('t,', 'x,')))}" for v in self.vars), "    t: float | None = x", "    u: object = None"]
        for _ in range(r.randint(3, 8)):
            out += self.stmt(1)
        self.fns.append(name)
        if r.random() < .15:
            out.append("    LOG.append(repr(a))")            # (then a stays a tuple)
        return out + [f"    return {self.value()}"]


def program(seed):
    r = random.Random(seed)
    g = Gen(r)
    fs = [f"f{k}" for k in range(r.randint(2, 4))]
    return "\n".join(l for f in fs for l in g.function(f)), fs


def calls(text, fs, name, native):
    m = types.ModuleType(name)
    m.__file__ = os.path.join(DIR.name, name + ".py")
    g = m.__dict__
    sys.modules[name] = m
    head = HEAD.replace("MODE", f"from fastpy import native\n__fastpy_exact__ = {native == 'exact'}" if native else "native = lambda f: f")
    with open(m.__file__, "w") as f:
        f.write(head + text)
    exec(compile(head + text, m.__file__, "exec"), g)
    out, raised = [], []
    M = sys.monitoring
    if not native:
        M.use_tool_id(3, "fuzz")
        M.register_callback(3, M.events.PY_UNWIND, lambda code, *_: raised.append(code.co_name) if code.co_filename == m.__file__ and code.co_name in fs else None)
        M.set_events(3, M.events.PY_UNWIND)
    for f in fs:
        for n, x, k in ((0, 1.5, 0), (1, 0.5, 1), (2, 1.25, -7), (3, -1.0, 12), (2, 0.25, 2**50)):
            g["LOG"].clear()
            new, o = g["Bad"](), g["D"](-1)          # (o: held here, as whoever calls a function that is not Python's own holds the arguments until it is over)
            log = g["LOG"]
            raised.clear()
            try:
                v = repr(g[f](n, x, k, o, new))
            except Exception as e:
                v = type(e).__name__
                del e
            log = [repr(e) for e in log]
            # Did an exception leave a function?  (The traceback of Python holds the variables of all of those; compiled code lets go of them at once: then the order is not compared.)
            out.append((f, n, k, v, log, new.k, bool(raised)))
    if not native:
        M.set_events(3, 0)
        M.free_tool_id(3)
    return out, m


def main():
    from fastpy import engine
    from fastpy.core import apart, resume
    first, count = int(sys.argv[1]), int(sys.argv[2])
    split = wrong = ran = compiled = left = taken = over = whole = unordered = 0
    old, res = apart.Apart.go, resume.Resume.start

    def went(self, some):
        nonlocal split, whole
        split += len(self.vars)
        old(self, some)
        whole += sum(i.op == "vrt" and i.mode == "whole" for b in self.f.blocks for i in b.ins)

    def resumed(self, *a):
        nonlocal taken
        taken += 1
        return res(self, *a)
    apart.Apart.go, resume.Resume.start = went, resumed
    for seed in range(first, first + count):
        text, fs = program(seed)
        a, _ = calls(text, fs, f"py{seed}", "")
        for way in ("exact", "default"):
            b, m = calls(text, fs, f"{way}{seed}", way)
            for i in engine.Unit.of(m.__dict__).fns.values():
                compiled += not i.bad
                left += bool(i.bad)
                if i.bad and os.environ.get("WHY"):
                    print(seed, way, i.name, str(i.bad)[-150:])
            for p, q in zip(a, b):
                ran += 1
                if p[-1]:
                    unordered += 1
                    p, q = [(*z[:4], sorted(z[4]), z[5]) for z in (p, q)]
                p, q = p[:6], q[:6]
                if way == "default" and q[3] == "OverflowError":
                    over += 1                        # (native int)
                elif p != q:
                    wrong += 1
                    if wrong <= 3:
                        print(f"seed {seed} {way}\n  python {p}\n  native {q}")
                        with open(os.path.join(os.environ.get("TMPDIR", "/tmp"), f"fuzz_apart_{seed}.py"), "w") as f:
                            f.write(text)
                    break
    print(f"fuzz_apart: {count} programs, {ran} calls ({over} too large, {unordered} without the order because an exception left a function), {compiled} functions compiled ({left} not), {split} variables taken apart, {whole} places where Python gets the tuple, "
          f"Python took over {taken} times, {wrong} WRONG")
    return wrong or not split or not taken or not whole


if __name__ == "__main__":
    sys.exit(bool(main()))
