"""Premises that suggest.py finds for random functions: python tests/fuzz_suggest.py FIRST COUNT [exact]

A few calls of a random function (fuzz_assume.py) are looked at.  Then every premise that is proposed has to
  - hold in all these calls (Python says so),
  - be no contradiction,
  - change nothing: the function with it gives what Python gives, for these calls and for others."""
import ast
import copy
import os
import random
import signal
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fuzz_assume  # noqa: E402


def main(first, count, exact=False):
    from fastpy.core import assume, driver, suggest
    signal.signal(signal.SIGALRM, fuzz_assume.late)
    wrong = found = ran = held = most = 0
    names = ["n", "m", "xs", "ys", "zs"]
    for seed in range(first, first + count):
        text, plain, _, gen = fuzz_assume.program(seed, exact)
        if gen or "    assert " in text:
            continue
        r = random.Random(seed)
        tree = ast.parse(text)
        part, why = suggest.own(tree, "f")
        assert part, why
        p = {}
        exec(plain, p)
        node = next(n for n in part.body if getattr(n, "name", "") == "f")
        d = node.decorator_list[0]
        node.decorator_list[0] = d.func              # (without the premise that it has)
        s = suggest.Seen(*assume.parameters(node, False))
        looked = [fuzz_assume.arguments(r, []) for _ in range(r.randint(1, 6))]
        if r.random() < .6:                          # small numbers only, so that more can be said about them
            looked = [[a % 100 if type(a) is int else [x % max(1, len(b[3])) for x in a] for a in b] for b in looked]
        for a in looked:
            s.calls += 1
            s.look(dict(zip(names, a)))
        shape = suggest.Shape(part, "f")
        if shape.of("") is None:
            continue
        everything = suggest.text(suggest.candidates(s), names)
        premises = suggest.propose(shape, s, {*names, "i", "s", "v"})
        found += bool(premises)
        for k, q in enumerate([everything, *premises]):
            most += 1
            test = eval(f"lambda n, m, xs, ys, zs: {q or True}")
            if not all(test(*a) for a in looked):
                wrong += 1
                print(f"WRONG seed {seed}: `{q}` does not hold for {[a for a in looked if not test(*a)][:1]}")
                continue
            n = driver.goals(ast.parse(suggest.with_premise(part, "f", q)))
            n = dict(assume.functions(n))["f"]
            if n.fp_bad or q and assume.answer(n)[0] == "contradictory":
                wrong += 1
                print(f"WRONG seed {seed}: `{q}`: {n.fp_bad or assume.answer(n)}")
                continue
            if not q:
                continue
            code, path = suggest.with_premise(part, "f", q) + ("" if "def own" in ast.unparse(part) else "\n@native\ndef own(n: int) -> list[int]:\n    return [0] * n\n"), os.path.join(os.environ.get("TMPDIR") or "/tmp", f"fs_{os.getpid()}_{seed}_{k}.py")
            g = {"__name__": f"fs{seed}_{k}"}
            with open(path, "w") as f:
                f.write(code)
            sys.modules[g["__name__"]] = type(sys)(g["__name__"])
            try:
                exec(compile(code, path, "exec"), g)
                for a in [*looked, *(fuzz_assume.arguments(r, []) for _ in range(5))]:
                    memo, c = {}, copy.deepcopy(a)
                    b = copy.deepcopy(a) if exact else [memo[id(x)] if id(x) in memo else memo.setdefault(id(x), fuzz_assume.native(g["own"], x)) if type(x) is list else x for x in a]
                    holds = test(*a)
                    signal.setitimer(signal.ITIMER_REAL, .3)
                    try:
                        x = fuzz_assume.outcome(p["f"], c, False)
                    except TimeoutError:             # (it appends to the list that it goes through)
                        continue
                    finally:
                        signal.setitimer(signal.ITIMER_REAL, 0)
                    y = fuzz_assume.outcome(g["f"], b, False)
                    y = y[0], [list(z) for z in y[1]]
                    if x[0] == "MemoryError" or not exact and (y[0] == "OverflowError" or "OverflowError" in str(x[0]) or any(not -2**63 <= z < 2**63 for l in x[1] for z in l)):
                        continue
                    ran += 1
                    held += holds
                    if x != y:
                        wrong += 1
                        print(f"WRONG seed {seed}: Python {x}, with `{q}` {y}, for {a}")
                        break
            finally:
                os.unlink(path)
                sys.modules.pop(g["__name__"], None)
    print(f"fuzz_suggest {'exact' if exact else 'default'}: {count} programs, for {found} a premise was proposed; {most} premises tested, {ran} calls compared ({held} with the premise true), {wrong} wrong")
    return wrong


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2]), "exact" in sys.argv) > 0)
