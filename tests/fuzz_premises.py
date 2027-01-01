"""Random premises: the answer of theorems/premises.py against trying all small values.  python tests/fuzz_premises.py FIRST COUNT [lean]"""
import ast
import itertools
import os
import random
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from fastpy.theorems import premises as P


def premise(r):
    num = lambda d=0: r.choice([lambda: r.choice(["n", "m", "len(xs)"]), lambda: str(r.randrange(-6, 9)), lambda: f"({num(d + 1)} {r.choice('+-+-*')} {num(d + 1)})" if d < 2 else "n",
                                lambda: f"{r.randrange(2, 5)} * {r.choice(['n', 'm', 'x'])}".replace("x", "n"), lambda: f"({num(d + 1)}) {r.choice(['//', '%'])} {r.randrange(1, 6)}" if d < 2 else "m"])()
    cmp = lambda: f"{num()} {r.choice(['<', '<=', '>', '>=', '==', '=='] + ['!='])} {num()}"
    test = lambda: r.choice([cmp, cmp, cmp, lambda: f"({cmp()} or {cmp()})", lambda: f"not ({cmp()} and {cmp()})", lambda: f"{r.randrange(-5, 3)} <= {r.choice(['n', 'm'])} < {num()}"])()
    every = lambda: f"all({re.sub(r'\bn\b', r.choice(['x', 'n']), test())} for x in xs)"
    return " and ".join(r.choice([test, test, every])() for _ in range(r.randint(1, 5)))


def main(first, count, lean=False):
    said, bad, texts = {"contradictory": 0, "consistent": 0, "unknown": 0}, 0, []
    missed = 0
    for seed in range(first, first + count):
        r = random.Random(seed)
        text = premise(r)
        p = P.Premises(P.clauses(ast.parse(text, mode="eval").body, 1, {"n", "m"}, {"xs": True}), {"n", "m"}, {"xs"})
        what, how = p.answer()
        said[what] += 1
        code = compile(text, "", "eval")
        found = next(((n, m, k, x) for n, m, k, x in itertools.product(range(-8, 10), range(-8, 10), range(4), range(-8, 10)) if (k or x == 0) and eval(code, {"n": n, "m": m, "xs": [x] * k})), None)
        if what == "contradictory":
            wrong = found is not None
            core = " and ".join(f"({c})" for c in how)
            wrong |= any(eval(core, {"n": n, "m": m, "xs": [x] * k}) for n, m, k, x in itertools.product((-7, -2, 0, 1, 3, 8), (-7, -2, 0, 1, 3, 8), range(3), (-7, -2, 0, 1, 3, 8)))
        elif what == "consistent":
            v = {"n": 0, "m": 0, "len(xs)": 0, "xs[]": 0, **how}
            wrong = not eval(code, {"n": v["n"], "m": v["m"], "xs": [v["xs[]"]] * min(v["len(xs)"], 10**6)}) if v["len(xs)"] <= 10**6 else False
        else:
            wrong = False
            missed += found is not None
        if wrong:
            bad += 1
            print("WRONG", seed, text, "->", what, [str(x) for x in how] if type(how) is list else how, found)
        if lean and what != "unknown":
            texts.append((seed, p.text(f"f{seed}")))
    refused = 0
    if lean:
        from fastpy.theorems.certify import LEAN
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "p.lean")
            with open(path, "w") as f:
                f.write(P.library() + "\n" + "\n".join(t for _, t in texts))
            out = subprocess.run(["lean", "+" + LEAN, path], capture_output=True, text=True)
        good = {int(x[1]) for x in re.finditer(r"'f(\d+)_holds' (?:does not depend on any axioms|depends on axioms: \[(?!\s*sorry)([^\]]*)\])", out.stdout) if "sorryAx" not in x[0]}
        refused = [s for s, _ in texts if s not in good]
    print(f"fuzz_premises: {count} premises, {said}, {missed} of the unknown ones have a small example, {bad} wrong" + (f"; Lean accepts {len(texts) - len(refused)} of {len(texts)}, not {refused[:6]}" if lean else ""))
    return bad


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2]), "lean" in sys.argv) > 0)
