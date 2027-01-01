"""x[a:b] + y[c:d] and z[i:j] = x[a:b] + y[c:d] on lists of numbers, which make no lists for the parts: the same as Python, for all bounds and when the lists are the same one.

python tests/test_pieces.py [first seed] [rounds]"""
import os
import random
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HEAD = "from __future__ import annotations\nfrom fastpy import native\n__fastpy_exact__ = %s\n"
PARTS = ["{x}", "{x}[a:]", "{x}[:b]", "{x}[a:b]", "{x}[c:c + 1]", "{x}[:]", "{x}[-a:-b]", "{x}[one(xs, a):]", "[a]", "{x}[a:b:c]"]
SETS = ["{x}[a:b]", "{x}[c:]", "{x}[:c]", "{x}[:]", "{x}[a + 1:a - 2]", "{x}[::c]", "{x}[one(ys, b):]"]
ODD = '''
def one(xs: list[T], a: int) -> int:
    if xs and a > 2:
        xs.pop()
    return a
def none(xs: list[T] | None, a: int) -> list[T]:
    return xs[a:] + xs[:a]
def three(xs: list[T], a: int, b: int) -> list[T]:
    xs[a:b] = xs[b:] + xs[:a] + xs[a:b]
    return xs + xs + xs
def fields(xs: list[T], ys: list[T]) -> list[T]:
    b = Two(xs[:], ys[:])
    b.x[1:3] = b.y[:2] + b.x[2:]
    return b.x + b.y[1:]
def turn(xs: list[T], ys: list[T], a: int, b: int) -> tuple[list[T], list[T], int]:
    xs[:a + 1] = xs[a::-1]
    ys[:a + 1] = xs[a::-1]
    ys[1:4] = ys[3:0:-1]
    ys[1:4] = ys[4:1:-1]
    xs[2:4] = ys[1:3]
    xs[1:3] = xs[2:4]
    xs[-1:] = xs[:1]
    xs[b:] = xs[:b - 1:-1]
    return xs, ys, len(xs)
class Two:
    x: list[T]
    y: list[T]
    def __init__(self, x: list[T], y: list[T]) -> None:
        self.x, self.y = x, y
'''


def source(rnd, t):
    out, names = [ODD.replace("T]", t + "]")], []
    for k in range(12):
        x, y = (rnd.choice(PARTS).format(x=rnd.choice(["xs", "ys"])) for _ in range(2))
        z = rnd.choice(SETS).format(x=rnd.choice(["xs", "ys"]))
        out.append(f"def f{k}(xs: list[{t}], ys: list[{t}], a: int, b: int, c: int) -> {f'list[{t}]' if k % 2 else f'tuple[list[{t}], list[{t}], int]'}:\n" + (f"    zs = {x} + {y}\n    zs.append(zs[0])\n    return zs" if k % 2 else f"    {z} = {x} + {y}\n    return xs, ys, len(xs)"))
        names.append(f"f{k}")
        if k % 4 == 0:
            x = rnd.choice(["{x}[a:b]", "{x}[a::c]", "{x}[::-1]", "{x}[a:b:c]", "{x}[:b:-1]", "{x}[one(xs, a):]"]).format(x=rnd.choice(["xs", "ys"]))
            out.append(f"def g{k}(xs: list[{t}], ys: list[{t}], a: int, b: int, c: int) -> tuple[list[{t}], list[{t}], int]:\n    {z} = {x}\n    return xs, ys, len(xs)")
            names.append(f"g{k}")
    src = "\n".join(out).replace("[a]", {"int": "[a]", "float": "[a * 0.5]", "bool": "[a > 0]"}[t])
    return src, names


def main(d, first, rounds):
    from fastpy.core import driver
    calls = bad = 0
    for seed in range(first, first + rounds):
        rnd = random.Random(seed)
        t = rnd.choice(["int", "int", "float", "bool"])
        src, names = source(rnd, t)
        ms = []
        for way in "python", "exact", "default":
            m = sys.modules[f"p{seed}{way}"] = types.ModuleType(f"p{seed}{way}")
            m.__file__ = os.path.join(d, f"p{seed}{way}.py")
            text = HEAD % (way == "exact") + (src if way == "python" else src.replace("\ndef ", "\n@native\ndef ").replace("\nclass ", "\n@native\nclass "))
            with open(m.__file__, "w") as f:
                f.write(text)
            exec(compile(text, m.__file__, "exec"), m.__dict__)
            ms.append(m)
        value = {"int": lambda: rnd.choice([rnd.randrange(-9, 9), 2 ** 62]), "float": lambda: rnd.random(), "bool": lambda: rnd.random() < .5}[t]
        for n in [*names * 12, *["none", "three", "fields"] * 6, *["turn"] * 30]:
            xs, ys = ([value() for _ in range(rnd.choice([0, 1, 2, 5, 9, 200]))] for _ in range(2))
            a, b, c = (rnd.choice([0, 1, -1, 2, 3, 5, 8, -3, 2 ** 62, -2 ** 63]) for _ in range(3))
            same = rnd.random() < .3
            got = []
            for m in ms:
                x = xs[:]
                y = x if same else ys[:]
                args = {"none": (x if a else None, b), "three": (x, a, b), "fields": (x, y), "turn": (x, y, a, b)}.get(n, (x, y, a, b, c))
                try:
                    r = getattr(m, n)(*args)
                except Exception as e:
                    r = type(e).__name__, str(e)
                got.append(("OverflowError" if "native int overflow" in str(r) else repr(r), x, y))
            calls += 1
            for way, g in zip(("exact", "default"), got[1:]):
                if g != got[0] and not (way == "default" and g[0] == "OverflowError"):
                    bad += 1
                    if bad < 6:
                        print(f"FAILED {way} seed {seed} {n}{(xs[:9], ys[:9], a, b, c, same)}\n  python {str(got[0])[:300]}\n  here   {str(g)[:300]}\n" + src[src.find(f"def {n}("):][:260])
        from fastpy import engine
        for m in ms[1:]:
            for f in engine.Unit.of(m.__dict__).fns.values():
                if f.bad:
                    bad += 1
                    print("FAILED: not compiled", seed, f.name, str(f.bad)[-300:])
    USED = dict.fromkeys(("slice_two", "set_two", "set_part"), 0)
    for seed in range(first, first + rounds):        # did these functions really use it?
        rnd = random.Random(seed)
        fs = driver.build(HEAD % False + source(rnd, rnd.choice(["int", "int", "float", "bool"]))[0], "p")[0] or {}
        for x in USED:
            USED[x] += sum(any(i.op == "rt" and i.mode == x for b in f.blocks for i in b.ins) for f in fs.values())
    if not all(USED.values()):
        bad += 1
        print("FAILED: never used", USED)
    print(f"test_pieces: {'FAILED' if bad else 'all passed'} ({calls} calls; {USED['slice_two']} functions with parts, {USED['set_two']} that store them, {USED['set_part']} that store one)")
    return bad


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        sys.exit(bool(main(tmp, *(int(x) for x in [*sys.argv[1:], *["1", "12"][len(sys.argv) - 1:]]))))
