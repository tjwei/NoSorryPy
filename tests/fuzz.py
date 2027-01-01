"""Differential fuzzing: compiled function vs. the same function run by CPython.
Contract: @jit gives exactly CPython's result/exception. With i64/u64/@native, the
result is CPython's or OverflowError (a trap), never a silently different value."""
from __future__ import annotations
import importlib.util, math, os, random, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fastpy

EDGE = [0, 1, -1, 2, -2, 3, 7, -7, 10, 63, 64, 65, 255, 2**30, 2**31 - 1, -2**31, 2**32, 2**53, 2**53 + 1, 2**61, 2**62 - 1, 2**62, -2**62, -2**62 - 1, 2**63 - 1, -2**63]
BIG = EDGE + [2**63, 2**64 - 1, 2**64, -2**64, 10**30, -10**30]
FEDGE = [0.0, -0.0, 1.0, -1.5, 0.1, 3.7, 1e300, -1e-300, 2.0**53, 1e18]


def ie(r, d, vs):
    if d == 0 or r.random() < .15:
        return r.choice(vs) if r.random() < .75 else str(r.choice([0, 1, 2, 3, 5, 7, 8, 16, -1, -3, 2**31, 2**40, 2**62]))
    k = r.random()
    a, b = ie(r, d - 1, vs), ie(r, d - 1, vs)
    if k < .55:
        return f"({a} {r.choice(['+', '-', '*', '//', '%', '&', '|', '^'])} {b})"
    if k < .63:
        return f"({a} {r.choice(['<<', '>>'])} {r.choice([0, 1, 5, 31, 62, 63, 64])})"
    if k < .73:
        return f"((({a}) * ({b}) + {r.choice(vs)}) & {r.choice([0xff, 2**32-1, 2**63-1])})"
    if k < .8:
        return f"({a} if {a} {r.choice(['<', '<=', '==', '!=', '>', '>='])} {b} else {b})"
    if k < .86:
        return f"{r.choice(['min', 'max'])}({a}, {b})"
    if k < .9:
        return f"abs({a})"
    if k < .95:
        return f"(-{a})"
    return f"({a} and {b})" if r.random() < .5 else f"({a} or {b})"


def fe(r, d, fs, vs):
    if d == 0:
        return r.choice(fs + ["0.5", "2.0", "1e10"])
    a, b = fe(r, d - 1, fs, vs), fe(r, d - 1, fs, vs) if r.random() < .8 else r.choice(vs)
    return r.choice([f"({a} + {b})", f"({a} - {b})", f"({a} * {b})", f"({a} / {b})", f"({a} % {b})", f"({a} // {b})", f"({a} if {a} < {b} else {a} * 2)", f"abs({a})"])


def gen(seed):
    r = random.Random(seed)
    out = ["from __future__ import annotations", "from fastpy import *"]
    fns = []
    for i in range(12):
        kind = ["jit", "i64", "native", "float"][i % 4]
        name, vs = f"f{i}", ["a", "b", "c"]
        ann = ": i64" if kind == "i64" else ""
        deco = "native" if kind == "native" else "jit"
        n = r.randint(1, 6)
        if kind == "float":
            body = f"""    s = x
    for i in range({n}):
        y = {fe(r, 2, ['x', 's'], ['a', 'i'])}
        s = {fe(r, 2, ['x', 's', 'y'], ['a', 'i'])}
    return s
"""
            out.append(f"@jit\ndef {name}(x, a):\n{body}")
        else:
            cont = f"nlist[i64]" if kind != "jit" else "list"
            body = f"""    t = {ie(r, 2, vs)}
    l = {cont}([a, b, c])
    d = {'ndict[i64, i64]()' if kind != 'jit' else '{}'}
    for i in range({n}):
        x = {ie(r, 2, vs + ['i', 't'])}
        t = {ie(r, 2, vs + ['x', 't'])}
        if t {r.choice(['<', '>', '=='])} x:
            {r.choice(['continue', 't = x', 'break', 'l[i % 3] = t'])}
        l[{r.choice(['i % 3', '-1', '(x & 3) - 1', 'x & 3'])}] = {ie(r, 1, vs + ['x', 't'])}
        d[x] = d.get(x, 0) + {ie(r, 1, ['t', 'i'])}
    else:
        t = t ^ 1
    u = 0
    for v in l:
        u = u ^ v
    return t, u, list(d.items())
"""
            out.append(f"@{deco}\ndef {name}(a{ann}, b{ann}, c{ann}):\n{body}")
        fns.append((name, kind))
    return "\n".join(out), fns


def run(f, a):
    try:
        return ("ok", repr(f(*a)))
    except Exception as e:
        return ("exc", type(e).__name__)


def main(start, count):
    os.environ["FASTPY_CACHE"] = tmp = tempfile.mkdtemp()
    fastpy.engine.CACHE = fastpy.engine._b.CACHE = tmp
    ncase = ntrap = nexc = 0
    for seed in range(start, start + count):
        src, fns = gen(seed)
        path = os.path.join(tmp, f"fz{seed}.py")
        open(path, "w").write(src)
        spec = importlib.util.spec_from_file_location(f"fz{seed}", path)
        m = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = m
        spec.loader.exec_module(m)
        r = random.Random(seed)
        for name, kind in fns:
            f = getattr(m, name)
            for _ in range(60):
                if kind == "float":
                    a = (r.choice(FEDGE), r.choice(EDGE))
                else:
                    pool = BIG if kind == "jit" else EDGE
                    a = tuple(r.choice(pool) if r.random() < .6 else r.randint(-50, 50) for _ in range(3))
                want, got = run(f.func, a), run(f, a)
                ncase += 1
                nexc += want[0] == "exc"
                if want != got:
                    if kind in ("i64", "native") and got == ("exc", "OverflowError"):
                        ntrap += 1
                        continue
                    print(f"MISMATCH seed={seed} {name} ({kind}) args={a}\n  cpython {want}\n  fastpy  {got}\n  {path}")
                    return 1
            assert f.func is not None
            info = fastpy.engine.Unit.of(m.__dict__).fns[f]
            assert not info.bad or "literal" in info.bad, (seed, name, info.bad)
    print(f"ok: {ncase} calls, {count * 12} functions, {nexc} raised in CPython, {ntrap} trapped as OverflowError (allowed)")


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 0, int(sys.argv[2]) if len(sys.argv) > 2 else 40))
