"""Random functions of numbers, lists and objects, some made by themselves and some given, called by several threads at once and run without the GIL: what each call gives or raises, and what it leaves in the things it was given, must be what Python gives.

python tests/fuzz_free.py [first seed] [programs]"""
import importlib.util
import os
import random
import sys
import tempfile
import threading
import warnings

os.environ.setdefault("FASTPY_FREE", "always")
os.environ["FASTPY_STRICT"] = "1"
EDGE = [0, 1, -1, 2, 7, 100, 2**31, 2**58, 2**62, 2**63 - 1, -2**63]


def function(r, name, known):
    own, given = r.random() < .7, r.random() < .6
    holds = r.random() < .3                         # an own list that holds given ones: no other own list in a list can be changed then, as far as the compiler knows
    writes = given and r.random() < .3              # (then it keeps the GIL, or should)
    ints, floats = ["a", "b", "x", "y"], ["u", "v"]
    depth = [0]

    def atom():
        return r.choice(ints + [f"i{k}" for k in range(depth[0])]) if r.random() < .7 else repr(r.choice(EDGE) if r.random() < .2 else r.randrange(-4, 20))

    def at(n):
        return f"{atom()} % {n}" if r.random() < .8 else atom()

    def change():
        k = r.random()
        if given and r.random() < .3:                # own things that hold given ones
            return r.choice(["p = g[:] if len(g) > 9 else p", f"m[{at(3)}] = [g[0], len(g)]", "if len(q) < 99: q.extend(g)", "m.append([*g])" if writes else "q.append(len(h))", "o = Box(g[0])", "p = [z for z in g]",
                             *(["p = g", f"m[{at(3)}] = g", "o.w = g", "m.append(c.w)", f"p = h[{at(2)}]", "o = spare(c, x)", "o = c", "g = p", "c = o", f"g[{at(4)}] = {whole()}", f"c.v ^= {atom()}", "h.append(q)", "if len(g) < 50: g.append(x)"] if writes else
                               ["r = g", f"r = h[{at(2)}]", "r = c.w", *([f"n = [g, h[{at(2)}]]", "n = h"] if holds else [])])])
        if k < .5:
            return f"{r.choice([f'p[{at(4)}]', f'm[{at(3)}][{at(2)}]', 'o.v', f'o.w[{at(2)}]'])} {r.choice(['=', '+=', '^='])} {whole()}"
        return r.choice([f"q.append({whole()})", f"q.append({atom()})", "q.pop()", "if len(q) < 99: q.extend(p)", "o = Box(x)", "o.w = p", "o.w = q", "p = [x, y, a, b]", "p = [1] * 5", f"m[{at(3)}] = {r.choice(['p', 'q', 'o.w'])}",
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
        if given and r.random() < .5:
            return r.choice([f"g[{at(4)}]", f"h[{at(2)}][{at(2)}]", "c.v", f"c.w[{at(2)}]", "len(g)", "len(h)", f"total({r.choice(['g', 'c.w', f'h[{at(2)}]', 'r'])})", f"r[{at(2)}]", f"n[{at(2)}][{at(2)}]" if holds else "g[0]", "twice(c)", "sum(g)",
                             "int(r is g)", "int(c.w is g)", "int(h[0] is h[1])"])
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
            elif given and k < .92 and d < 3:
                out += [f"{pad}for y in {r.choice(['g', 'c.w', 'r', f'h[{at(2)}]'])}:", f"{pad}    if len(q) > 200: break" if own else f"{pad}    y ^= 1", *block(d + 1, pad + "    ")]
            elif k < .94:
                out.append(f"{pad}assert {test()} or x != {r.randrange(5)}")
            else:
                out.append(f"{pad}if {test()}: return {{}}")
        return out
    kind = r.choice(["int", "int", "float", "bool", "None"])
    give = {"int": whole, "float": real, "bool": test, "None": lambda: ""}[kind]
    body = ["    x = a", "    y = 1", "    v = u", f"    for i0 in range({r.randrange(1, 15)}):"]
    if own:
        body[3:3] = ["    r = h[0]", *(["    n = [h[0], c.w]"] if holds else [])] if given else []
        body[3:3] = ["    p = [0] * 4", "    q: list[int] = []", "    m = [[1, 2] for _ in range(3)]", "    o = Box(b)"]
    if given and not own:
        body[3:3] = ["    r = h[0]", *(["    n = [h[0], c.w]"] if holds else [])]
    depth[0] = 1
    body += block(1, "        ")
    depth[0] = 0
    body += block(0, "    ") + [f"    return {give()}"]
    return "\n".join([f"@native\ndef {name}({"g: list[int], h: list[list[int]], c: Box, " if given else ""}a: int, b: int, u: float) -> {kind}:", *(x.replace("{}", give()) for x in body)]) + "\n", kind, given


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
def twice(o: Box) -> int:
    return o.v * 2 + len(o.w)
""", """@native
def total(xs: list[int]) -> int:
    s = 0
    for x in xs:
        s = (s * 3 + x) % 1000003
    return s
"""], []
    for k in range(6):
        src, kind, given = function(r, f"f{k}", known)
        out.append(src)
        if kind == "int" and not given:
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


def outcome(f, a, box):
    """box: the class Box of the program"""
    things = []
    if f.__code__.co_varnames[:1] == ("g",):
        v, w, same = a[3]
        c = box(v)
        c.w.append(w)
        made = (lambda xs: setattr(b := box(0), "w", xs) or b.w) if w & 1 else lambda xs: xs       # (in a program that is compiled: a list of native numbers)
        g = c.w if same & 1 else made([v, 2, w, 5] + [7] * (w & 3))
        row = g if same & 2 else made([w, v])
        things = [g, [row, row if same & 4 else made([3, v, w])], c]
    try:
        x = f(*things, *a[:3])
        x = type(x).__name__, repr(x)
    except Exception as e:
        x = "raised", type(e).__name__, str(e)
    return *x, repr([list(things[0]), [list(y) for y in things[1]], things[2].v, list(things[2].w)] if things else 0)


def main(first, many):
    from fastpy.core.runtime import runtime
    calls = wrong = given = skipped = raised = taken = copies = 0
    warnings.simplefilter("ignore", RuntimeWarning)  # (a function that stays in Python puts an ordinary list into a native object)
    runtime()
    for seed in range(first, first + many):
        r = random.Random(seed)
        src = program(r)
        plain = {}
        exec(src, scope := {"__name__": "plain", "native": lambda f: plain.setdefault(f.__name__, f) if f.__name__[0] == "f" else f})
        args = [(r.choice([r.randrange(-9, 30), r.choice(EDGE)]), r.randrange(-9, 30), r.choice([0.0, 1.5, -2.25, 1e300]), (r.randrange(-3, 9), r.randrange(99), r.randrange(8))) for _ in range(12)]
        want = {(n, a): outcome(f, a, scope["Box"]) for n, f in plain.items() for a in args}
        for exact in (False, True):
            m, path = load(src, f"free_{seed}_{exact}", exact)
            got = []

            def run(k):
                jobs = [*want] * 3
                random.Random(k).shuffle(jobs)
                got.extend((j, outcome(getattr(m, j[0]), j[1], m.Box)) for j in jobs)
            n = runtime().gil_count()
            ts = [threading.Thread(target=run, args=(k,)) for k in range(3)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            given += runtime().gil_count() - n
            n = runtime().gil_count()
            more = [j for j in want if getattr(m, j[0]).__code__.co_varnames[:1] == ("g",)]
            got += [(j, outcome(getattr(m, j[0]), j[1], m.Box)) for j in more]
            taken, copies = taken + len(more), copies + runtime().gil_count() - n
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
    print(f"fuzz_free: {many} programs, {calls} calls in 3 threads, {given} without the GIL, {copies} of {taken} with lists and objects as arguments, {raised} raised ({skipped} did not fit), {wrong} wrong")
    return wrong > 0 or given < calls // 8 or copies < taken // 8              # (that it runs without the GIL often enough to mean something)


if __name__ == "__main__":
    sys.exit(main(*(int(x) for x in (sys.argv[1:] + ["0", "20"][len(sys.argv) - 1:]))))
