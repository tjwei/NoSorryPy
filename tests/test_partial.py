"""Functions compiled in separate batches: random unannotated functions that call each other, called in random order with changing types,
and functions and classes added in between. Usage: python tests/test_partial.py [first seed] [count]"""
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))


def gen(seed):
    r = random.Random(seed)
    n = r.randint(4, 7)

    def body(i, method=False):
        """Function i may call those with a smaller number, and itself with a smaller k."""
        def call(a, b):
            j = r.randrange(i) if i else None
            return f"f{j}({a}, {b}, 2)" if i and r.random() < .7 else f"({a} + {b})"
        out = [f"    tick(a)\n    s = {r.choice(['a', 'b', 'a + b', call('a', 'b')])}"]
        for _ in range(r.randint(1, 3)):
            c = r.random()
            if c < .35:
                out.append(f"    for i in range(k + {r.randint(0, 3)}):\n        s = tick(s) + {r.choice(['a', 'b', call('a', 's'), call('b', 'a')])}")
            elif c < .55:
                out.append(f"    if len(str(s)) > {r.randint(1, 6)}:\n        s = {call('s', 'b')}")
            elif c < .7:
                out.append(f"    xs = [a, b, s]\n    s = xs[k % 3] + xs[{r.randint(0, 2)}]")
            elif c < .85:
                out.append(f"    if k > 0:\n        s = s + f{i}(b, a, k - 1)")
            else:
                out.append(f"    g = lambda v: v + a\n    s = g(s)")
        head = f"def f{i}(a, b, k: int = {r.randint(0, 2)}):"
        return f"@{r.choice(['native', 'jit'])}\n{head}\n" + "\n".join(out) + "\n    return s\n"

    out = ["from fastpy import native, jit\nL = []\nN = [0]\ndef tick(s):\n    N[0] += 1\n    if N[0] > 300 or not isinstance(s, (int, float)) and len(s) > 500: raise MemoryError\n    return s\ndef go(f, *a):\n    N[0] = 0\n    try: L.append(repr(f(*a)))\n    except OverflowError: L.append('overflow')\n    except MemoryError: L.append('stopped')\n    except TypeError: L.append('TypeError')\n"]
    vals = ["3", "-7", "2.5", "'ab'", "'c'", "[1, 2]", "[0.5]", "(1,)", "10**20", "True"]
    calls = lambda m: "".join(f"go(f{r.randrange(m)}, {(a := r.choice(vals))}, {a if r.random() < .6 else r.choice(vals)}{r.choice(['', ', 1', ', 2'])})\n" for _ in range(r.randint(3, 8)))
    for i in range(n):
        out.append(body(i))
        if i and r.random() < .3:
            out.append(calls(i + 1))
        if r.random() < .2:
            out.append(f"@native\nclass C{i}:\n    x: int\n    def m(self, a, b): return f{i}(a, b, self.x)\n    def set(self, v): self.x = v; return self.x + 1\nc{i} = C{i}(1)\ngo(c{i}.m, 1, 2)\ngo(c{i}.set, 2)\ngo(c{i}.m, 'a', 'b')\ngo(c{i}.m, 1.5, 2)\n")
    out += [calls(n) for _ in range(5)]
    return "\n".join(out) + "\nprint('\\n'.join(L))\nfrom fastpy import MODE\nif MODE != 'off':\n    import sys; from fastpy import engine\n    print(engine.stats['compiles'], [i.bad for u in engine.Unit.units.values() for i in u.fns.values() if i.bad], file=sys.stderr)\n"


def one(d, seed):
    p = f"{d}/p{seed}.py"
    with open(p, "w") as f:
        f.write(gen(seed))

    def run(**env):
        return subprocess.run([sys.executable, "-X", "faulthandler", p], capture_output=True, text=True, timeout=240,
                              env={**os.environ, "PYTHONPATH": os.path.dirname(here), "PYTHONMALLOC": "debug", "FASTPY_OPT": "-O1", "FASTPY_CACHE": d + "/c", **env})
    want = run(FASTPY_MODE="off")
    res = [run(FASTPY_PARTIAL=str(k)) for k in (0, 1, 2)]
    err = [f"python failed: {want.stderr[-300:]}"] if want.returncode else []
    for k, q in enumerate(res):
        a, b = want.stdout.splitlines(), q.stdout.splitlines()
        bad = [(x, y) for x, y in zip(a, b) if x != y and y != "overflow"]              # native int may trap
        if q.returncode or bad or len(a) != len(b) or not q.stderr.strip().endswith(" []"):
            err.append(f"mode {k}: exit {q.returncode} {bad[:1]} {q.stderr[-500:]}")
    n = [int(q.stderr.split()[0]) if q.stderr[:1].isdigit() else 0 for q in res]
    return seed, p, err, n, len(want.stdout.splitlines()), sum("overflow" == x for x in res[1].stdout.splitlines()), want.stdout.count("TypeError")


if __name__ == "__main__":
    first, count = [int(x) for x in sys.argv[1:3]] if len(sys.argv) > 2 else (0, 24)
    d, fail, tot = tempfile.mkdtemp(), 0, [0] * 6
    with ThreadPoolExecutor(8) as ex:
        for seed, p, err, n, calls, ovf, te in ex.map(lambda s: one(d, s), range(first, first + count)):
            tot = [x + y for x, y in zip(tot, [*n, calls, ovf, te])]
            if err:
                fail += 1
                print(f"FAIL seed {seed} {p}\n  " + "\n  ".join(err))
    print(f"{tot[3]} calls ({tot[5]} raise TypeError, {tot[4]} trapped as OverflowError); compilations: {tot[0]} whole module, {tot[1]} default, {tot[2]} always separate")
    sys.exit(f"FAILED {fail} of {count}" if fail else 0)
