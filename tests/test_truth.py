"""How often `not`, `and`, `or` ask __bool__: `not (p or q)` as a value asks twice where p is true, in an `if` once.  The default and exact mode do what Python does.

python tests/test_truth.py [seed] [expressions]"""
import contextlib
import io
import os
import random
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHAPES = ["not (p or q)", "not not (p or q)", "not not not (p or q)", "not not (p and q)", "not not p", "(not (p or q)) or q", "not (not p or q)", "not not (p if q else q)", "bool(p or q)",
          "not not (p or q) and q", "not not not not (p and q)", "not ((p or q) and p)", "not (p or not (q and p))", "p and not (q or p)"]


def shape(r, d=0):
    x = r.random()
    if d > 3 or x < .3:
        return r.choice("pq")
    if x < .55:
        return f"(not {shape(r, d + 1)})"
    if x < .65:
        return f"({shape(r, d + 1)} if {shape(r, d + 1)} else {shape(r, d + 1)})"
    return f"({shape(r, d + 1)} {r.choice(['and', 'or'])} {shape(r, d + 1)})"


class Int(int):
    def __bool__(self):
        return self == 0


OWN = [0, 1, -1, 5, 2**30, -2**62, 2**64, -2**200, False, True, None, 0.0, -0.0, 1.5, "", "a", [], [0], {}, {1: 2}, (), Int(0), Int(3)]
PAIRS = [(x, OWN[(k * 7 + 3) % len(OWN)]) for k, x in enumerate(OWN)]


HEAD = """from fastpy import native
__fastpy_exact__ = %s
class P:
    def __init__(self, v): self.v = v
    def __bool__(self): print("?", end=""); return self.v
"""
ONE = """@native
def value{i}(p: object, q: object) -> object:
    return {e}
@native
def test{i}(p: object, q: object) -> int:
    if {e}:
        return 1
    return 0
@native
def loop{i}(p: object, q: object) -> int:
    n = 0
    while n < 2 and ({e}):
        n += 1
    return n + (5 if {e} else 0)
"""


def main(seed=0, count=150):
    r, out = random.Random(seed), {}
    SHAPES.extend(sorted({shape(r) for _ in range(count)} - {"p", "q"}))
    with tempfile.TemporaryDirectory() as d:
        for way in "python", "default", "exact":
            src = HEAD % (way == "exact") + "".join(ONE.format(i=i, e=e) for i, e in enumerate(SHAPES))
            m = sys.modules["t" + way] = types.ModuleType("t" + way)
            m.__file__ = os.path.join(d, way + ".py")
            src = src if way != "python" else src.replace("@native\n", "")
            with open(m.__file__, "w") as f:
                f.write(src)
            exec(compile(src, m.__file__, "exec"), m.__dict__)
            for i, e in enumerate(SHAPES):
                for k in "value", "test", "loop":
                    for a in range(4):
                        p, q = m.P(a > 1), m.P(a % 2 == 1)
                        with contextlib.redirect_stdout(io.StringIO()) as said:
                            x = getattr(m, f"{k}{i}")(p, q)
                        out[way, e, k, a] = "p" if x is p else "q" if x is q else x, said.getvalue()
                    for a, (p, q) in enumerate(PAIRS):       # what Python's own types say, with short ways for some of them
                        out[way, e, k, "own", a] = repr(getattr(m, f"{k}{i}")(p, q)), ""
    bad = 0
    for (way, *what), r in out.items():
        if r != out["python", *what]:
            bad += 1
            print("FAILED", way, *what, "python", out["python", *what], "here", r)
    from fastpy import engine
    left = [i.name for w in ("tdefault", "texact") for i in engine.Unit.of(vars(sys.modules[w])).fns.values() if i.bad]
    if left:
        bad += 1
        print("FAILED: not compiled", left)
    print(f"test_truth: {'FAILED' if bad else 'all passed'} ({len(out) // 3} calls)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(*map(int, sys.argv[1:]))))
