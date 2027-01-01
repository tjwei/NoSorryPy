"""The same small programs in C, with NoSorryPy, Numba, Node.js, PyPy and CPython, one after the other on one idle core.

  python benchmarks/languages/compare.py [name...]        NODE=... PYPY=... NUMBA_PYTHON=... say where the others are

CPython, PyPy and NoSorryPy run the same file, benchmarks/b_*.py.  JavaScript: programs.js.  Numba: programs_numba.py, with NumPy arrays instead of lists and objects.  C: benchmarks/ref.c.
Each runs for some seconds, so that the JITs are warm, and the best time counts.  An answer that is not that of C is an error."""
import json
import math
import os
import re
import shutil
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
bench, top = os.path.dirname(here), os.path.dirname(os.path.dirname(here))
sys.path.insert(0, os.path.join(bench, "pyperf"))
from against_c import idle  # noqa: E402

NAMES = ["fib", "collatz", "nqueens", "fannkuch", "nsieve", "mandelbrot", "nbody", "spectral", "matmul", "levenshtein", "quicksort", "binarytrees", "wordcount"]
SECS = os.environ.get("SECS", "3")
env = lambda **k: {**os.environ, "PYTHONPATH": top, **k}
EXACT = os.path.join(top, ".cache", "bench_exact")           # the same files with __fastpy_exact__ = True
one = [os.path.join(bench, "one.py")]
WAYS = {
    "nosorry": lambda n: ([sys.executable, *one, n, SECS], env()),
    "exact": lambda n: ([sys.executable, *one, n, SECS], env(BENCH_DIR=EXACT)),
    "numba": lambda n: ([os.environ.get("NUMBA_PYTHON", sys.executable), os.path.join(here, "programs_numba.py"), n, SECS], os.environ),
    "node": lambda n: ([os.environ.get("NODE", "node"), os.path.join(here, "programs.js"), n, SECS], os.environ),
    "pypy": lambda n: ([os.environ.get("PYPY", "pypy3"), *one, n, SECS], env(FASTPY_MODE="off")),
    "cpython": lambda n: ([sys.executable, *one, n, SECS], env(FASTPY_MODE="off")),
}


def numbers(s):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:e[-+]?\d+)?", s)]


def same(a, b):
    return len(a) == len(b) and all(math.isclose(x, y, rel_tol=1e-9) for x, y in zip(a, b))


def main(names):
    exe = os.path.join(top, ".cache", "ref")
    os.makedirs(os.path.dirname(exe), exist_ok=True)
    subprocess.run(["gcc", "-O3", "-march=native", "-ffp-contract=off", "-fno-math-errno", "-w", os.path.join(bench, "ref.c"), "-o", exe, "-lm"], check=True)
    os.makedirs(EXACT, exist_ok=True)
    for n in names:
        with open(os.path.join(bench, f"b_{n}.py")) as f, open(os.path.join(EXACT, f"b_{n}.py"), "w") as g:
            first = "from __future__ import annotations\n"
            g.write(f.read().replace(first, first + "__fastpy_exact__ = True\n", 1))
    core = str(idle(1)[0])
    c = {}
    for _ in range(3):
        for r in map(json.loads, subprocess.run(["taskset", "-c", core, exe], capture_output=True, text=True, check=True).stdout.splitlines()):
            if r["name"] in names:
                c[r["name"]] = min(c.get(r["name"], (1e9,))[0], r["best"] * 1000), numbers(r["result"])
    rows, bad = {}, 0
    for n in names:
        rows[n] = {"c": c[n][0]}
        for way, f in WAYS.items():
            cmd, e = f(n)
            if not shutil.which(cmd[0]):
                continue
            for _ in range(2):
                p = subprocess.run(["taskset", "-c", core, *cmd], capture_output=True, text=True, env=e, timeout=300)
                r = json.loads(p.stdout.splitlines()[-1]) if p.returncode == 0 else {"no": p.stderr.strip()[-300:]}
                if "no" in r:
                    print(f"{n} {way}: {r['no']}")
                    bad += p.returncode != 0
                    break
                ms, answer = (r["ms"], r["answer"]) if "ms" in r else (r["best"] * 1000, numbers(r["result"]))
                if not same(answer, c[n][1]) or r.get("bad"):
                    bad += 1
                    print(f"{n} {way}: {answer} instead of {c[n][1]} {r.get('bad', '')}")
                rows[n][way] = min(ms, rows[n].get(way, 1e9))
        print(n, {k: round(v, 3) for k, v in rows[n].items()}, flush=True)
    cell = lambda v: "–" if v is None else f"{v:.2f}" if v < 10 else f"{v:.1f}" if v < 100 else f"{v:.0f}"
    print("\n| program | C, ms | " + " | ".join(WAYS) + " |\n|---|--:|" + "--:|" * len(WAYS))
    for n, r in rows.items():
        print(f"| {n} | {r['c']:.3g} | " + " | ".join(cell(r[w] / r["c"] if w in r else None) for w in WAYS) + " |")
    both = [r for r in rows.values() if all(w in r for w in WAYS)]
    print(f"| geometric mean of the {len(both)} that all have | | " + " | ".join(cell(math.exp(sum(math.log(r[w] / r["c"]) for r in both) / len(both))) for w in WAYS) + " |")
    print(f"\n{bad} wrong answers or failures")
    path, old = os.path.join(here, "results.json"), {}
    if os.path.exists(path):
        with open(path) as f:
            old = json.load(f)
    with open(path, "w") as f:
        json.dump({**old, **rows}, f, indent=0)
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or NAMES) != 0)
