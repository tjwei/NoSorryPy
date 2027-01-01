"""Random functions of numbers, which make lists and objects for themselves, called by several threads at once and run without the GIL: what each call gives or raises must be what Python gives.

python tests/fuzz_free.py [first seed] [programs]"""
import importlib.util
import os
import random
import sys
import tempfile
import threading

os.environ.setdefault("FASTPY_FREE", "always")
os.environ["FASTPY_STRICT"] = "1"
EDGE = [0, 1, -1, 2, 7, 100, 2**31, 2**58, 2**62, 2**63 - 1, -2**63]


def function(r, name, known):
    own = r.random() < .7
    ints, floats = ["a", "b", "x", "y"], ["u", "v"]
    depth = [0]

    def atom():
        return r.choice(ints + [f"i{k}" for k in range(depth[0])]) if r.random() < .7 else repr(r.choice(EDGE) if r.random() < .2 else r.randrange(-4, 20))

    def at(n):
        return f"{atom()} % {n}" if r.random() < .8 else atom()

    def change():
        k = r.random()
        if k < .5:
            return f"{r.choice([f'p[{at(4)}]', f'm[{at(3)}][{at(2)}]', 'o.v', f'o.w[{at(2)}]'])} {r.choice(['=', '+=', '^='])} {whole()}"
        return r.choice([f"q.append({whole()})", f"q.append({atom()})", "q.pop()", "q.extend(p)", "o = Box(x)", "o.w = p", "o.w = q", "p = [x, y, a, b]", "p = [1] * 5", f"m[{at(3)}] = {r.choice(['p', 'q', 'o.w'])}",
                         "q = []", f"m = [[{atom()}] * 2 for _ in range(3)]", "m.append(p)", f"o = spare(o, {atom()})", "p = o.w"])

    def whole(d=0):
        k = r.random()
        if d > 1 or k < .35:
            return atom()
        if k < .7:
            return f"({whole(d + 1)} {r.choice('+-+-*')} {whole(d + 1)})"
        if k < .8:
            return f"({whole(d + 1)} {r.choice(['%', '//'])} {r.choice([3, 8, 10, atom()])})"
        if k < .87:
            return f"({whole(d + 1)} {r.choice('&|^')} {r.choice([7, 255, atom()])})"
        if k < .9:
            return f"({whole(d + 1)} {r.choice(['<<', '>>'])} {r.randrange(5)})"
        if own and .9 < k < .96:
            return r.choice([f"p[{at(4)}]", f"m[{at(3)}][{at(2)}]", "o.v", f"o.w[{at(2)}]", "len(q)", f"q[{at(3)}]", f"total({r.choice(['p', 'q', 'o.w', f'm[{at(3)}]'])})", "len(m)"])
        if known and k < .95:
            return f"{r.choice(known)}({atom()}, {atom()}, {r.choice(floats)})"
        return r.choice([f"min({atom()}, {atom()})", f"abs({atom()})"])

    def real(d=0):
        k = r.random()
        if d > 1 or k < .4:
            return r.choice([*floats, "0.5", "-3.0", f"({atom()} / {r.choice([2, 7, atom()])})"])
        return f"({real(d + 1)} {r.choice('+-*/')} {real(d + 1)})"

    def test():
        return f"{atom()} {r.choice(['<', '<=', '>', '>=', '==', '!='])} {atom()}" if r.random() < .8 else f"{real(1)} {r.choice(['<', '>'])} {real(1)}"

    def block(d, pad):
        out = []
        for _ in range(r.randrange(1, 4)):
            k = r.random()
            if own and r.random() < .4:
                out.append(pad + change())
            elif k < .45:
                out.append(f"{pad}{r.choice(['x', 'y'])} {r.choice(['=', '+=', '-=', '^='])} {whole()}")
            elif k < .6:
                out.append(f"{pad}{r.choice(floats)} = {real()}")
            elif k < .75 and d < 3:
                out += [f"{pad}if {test()}:", *block(d + 1, pad + "    "), *([f"{pad}else:", *block(d + 1, pad + "    ")] if r.random() < .5 else [])]
            elif k < .85 and depth[0] < 2:
                v = f"i{depth[0]}"
                depth[0] += 1
                out += [f"{pad}for {v} in range({r.randrange(-3, 4)}, {r.randrange(3, 12)}):", *block(d + 1, pad + "    ")]
                depth[0] -= 1
            elif k < .9 and depth[0]:
                out.append(f"{pad}if {test()}: {r.choice(['break', 'continue'])}")
            elif k < .94:
                out.append(f"{pad}assert {test()} or x != {r.randrange(5)}")
            else:
                out.append(f"{pad}if {test()}: return {{}}")
        return out
    kind = r.choice(["int", "int", "float", "bool", "None"])
    give = {"int": whole, "float": real, "bool": test, "None": lambda: ""}[kind]
    body = ["    x = a", "    y = 1", "    v = u", f"    for i0 in range({r.randrange(1, 15)}):"]
    if own:
        body[3:3] = ["    p = [0] * 4", "    q: list[int] = []", "    m = [[1, 2] for _ in range(3)]", "    o = Box(b)"]
    depth[0] = 1
    body += block(1, "        ")
    depth[0] = 0
    body += block(0, "    ") + [f"    return {give()}"]
    return "\n".join([f"@native\ndef {name}(a: int, b: int, u: float) -> {kind}:", *(x.replace("{}", give()) for x in body)]) + "\n", kind


def program(r):
    out, known = ["""@native
class Box:
    v: int
    w: list[int]

    def __init__(self, v: int) -> None:
        self.v = v
        self.w = [v, 1]
""", """@native
def spare(o: Box, k: int) -> Box:
    return Box(k) if k > 5 else o
""", """@native
def total(xs: list[int]) -> int:
    s = 0
    for x in xs:
        s = (s * 3 + x) % 1000003
    return s
"""], []
    for k in range(6):
        src, kind = function(r, f"f{k}", known)
        out.append(src)
        if kind == "int":
            known.append(f"f{k}")
    return "\n\n".join(out)


def load(src, name, exact):
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(f"__fastpy_exact__ = {exact}\nfrom fastpy import native\n\n\n{src}")
    spec = importlib.util.spec_from_file_location(name, f.name)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m, f.name


def outcome(f, a):
    try:
        x = f(*a)
        return type(x).__name__, repr(x)
    except Exception as e:
        return "raised", type(e).__name__, str(e)


def main(first, many):
    from fastpy.core.runtime import runtime
    calls = wrong = given = skipped = raised = 0
    runtime()
    for seed in range(first, first + many):
        r = random.Random(seed)
        src = program(r)
        plain = {}
        exec(src, scope := {"native": lambda f: plain.setdefault(f.__name__, f) if f.__name__[0] == "f" else f})
        args = [(r.choice([r.randrange(-9, 30), r.choice(EDGE)]), r.randrange(-9, 30), r.choice([0.0, 1.5, -2.25, 1e300])) for _ in range(12)]
        want = {(n, a): outcome(f, a) for n, f in plain.items() for a in args}
        for exact in (False, True):
            m, path = load(src, f"free_{seed}_{exact}", exact)
            got = []

            def run(k):
                jobs = [*want] * 3
                random.Random(k).shuffle(jobs)
                got.extend((j, outcome(getattr(m, j[0]), j[1])) for j in jobs)
            n = runtime().gil_count()
            ts = [threading.Thread(target=run, args=(k,)) for k in range(3)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            given += runtime().gil_count() - n
            for j, x in got:
                calls += 1
                if x[0] == "raised":
                    raised += 1
                if x[:2] == ("raised", "OverflowError") and (not exact or x[2] in ("value does not fit the native int type", "int too big to convert")):
                    skipped += 1                     # a native int did not fit: allowed (in an exact program only for a field of a native class)
                elif x != want[j]:
                    wrong += 1
                    if wrong < 6:
                        print(f"seed {seed} exact={exact} {j}: {x} instead of {want[j]}  {path}")
            if not wrong:
                os.unlink(path)
    if runtime().own_count():
        print("memory is left:", runtime().own_count())
        wrong += 1
    print(f"fuzz_free: {many} programs, {calls} calls in 3 threads, {given} without the GIL, {raised} raised ({skipped} did not fit), {wrong} wrong")
    return wrong > 0 or given < calls // 8              # (that it runs without the GIL often enough to mean something)


if __name__ == "__main__":
    sys.exit(main(*(int(x) for x in (sys.argv[1:] + ["0", "20"][len(sys.argv) - 1:]))))
