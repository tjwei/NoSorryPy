"""Speed of four versions of every benchmark, one process each; the answers must be the same.

  cpython   without types, the ordinary interpreter
  object    without types, compiled by fastpy.core's object mode (built ahead of time)
  inferred  the types found by fastpy.core.infer
  exact     the same, but only functions in which no integer can leave 64 bits
  typed     the types written by hand

python benchmarks/untyped/compare.py [processes at once]"""
import json
import math
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
top = os.path.dirname(os.path.dirname(here))
one = os.path.join(top, "benchmarks", "one.py")
plain, inferred = os.path.join(here, "plain"), os.path.join(here, "inferred")
WAYS = {"cpython": (plain, [one], {"FASTPY_MODE": "off"}), "object": (plain, ["-m", "fastpy.core", "run", one], {"FASTPY_MODE": "off"}), "inferred": (inferred, [one], {}), "exact": (os.path.join(here, "exact"), [one], {}), "typed": (os.path.join(top, "benchmarks"), [one], {})}


def measure(job):
    b, way = job
    folder, cmd, env = WAYS[way]
    p = subprocess.run([sys.executable, *cmd, b, "0.4"], capture_output=True, text=True, timeout=170, env={**os.environ, "PYTHONPATH": top, "BENCH_DIR": folder, **env})
    try:
        r = json.loads(p.stdout.splitlines()[-1])
        return b, way, r["best"], r["result"], len(r.get("old", ()))
    except (IndexError, ValueError):
        return b, way, None, p.stderr.strip().splitlines()[-1][:120] if p.stderr.strip() else "?", 0


def main(n=3):
    subprocess.run([sys.executable, "-m", "fastpy.core", "build", "-j", str(n), plain], env={**os.environ, "PYTHONPATH": top}, capture_output=True, check=True)
    names = sorted(x[2:-3] for x in os.listdir(plain) if x.startswith("b_"))
    with ThreadPoolExecutor(n) as pool:
        rows = list(pool.map(measure, [(b, w) for w in WAYS for b in names]))
    t = {b: {} for b in names}
    for b, w, best, result, old in rows:
        t[b][w] = best, result, old
    good = []
    print(f"{'ms':12}" + "".join(f"{w:>10}" for w in WAYS) + "  inferred/typed")
    for b in names:
        r = t[b]
        same = {r[w][1] for w in WAYS if r[w][0]}
        note = "" if len(same) == 1 else "  ANSWERS DIFFER"
        note += "".join(f"  {w}: {r[w][1]}" for w in WAYS if r[w][0] is None)
        if all(r[w][0] for w in WAYS) and len(same) == 1:
            good.append(b)
        print(f"{b:12}" + "".join(f"{r[w][0] * 1000:10.2f}" if r[w][0] else f"{'-':>10}" for w in WAYS) + (f"{r['inferred'][0] / r['typed'][0]:10.2f}" if r["inferred"][0] and r["typed"][0] else "") + note)
    gm = lambda a, b: math.exp(sum(math.log(t[x][a][0] / t[x][b][0]) for x in good) / len(good))
    print(f"{len(good)} programs, geometric mean of times: object/cpython {gm('object', 'cpython'):.3f}, cpython/inferred {gm('cpython', 'inferred'):.1f}, cpython/typed {gm('cpython', 'typed'):.1f}, cpython/exact {gm('cpython', 'exact'):.1f}, inferred/typed {gm('inferred', 'typed'):.3f}")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
