"""Official pyperformance results: CPython 3.14 and PyPy run the official programs, fastpy the annotated ports."""
import difflib, glob, json, math, os, statistics as st, sys
H = os.path.dirname(os.path.abspath(__file__)); O = os.path.join(H, "../../.cache/pyperf/out")
def load(pat):
    r = {}
    for f in sorted(glob.glob(os.path.join(O, pat))):
        d = json.load(open(f))
        for b in d.get("benchmarks", [d]):
            m = {**d.get("metadata", {}), **b.get("metadata", {})}; v = [x for run in b["runs"] for x in run.get("values", [])]
            if v: r[m["name"]] = (st.mean(v), st.stdev(v) / st.mean(v) if len(v) > 1 else 0)
    return r
c, p, f = load("cpython/*.json"), load("pypy/*.json"), load("fastpy/*.json")
gm = lambda v: math.exp(sum(map(math.log, v)) / len(v))
print("| benchmark | CPython ms | PyPy ms | fastpy ms | fastpy vs CPython | fastpy vs PyPy |\n|---|--:|--:|--:|--:|--:|")
a, b = [], []
for n in sorted(f, key=lambda n: -(c[n][0] / f[n][0] if n in c else 0)):
    x = c[n][0] / f[n][0] if n in c else None; y = p[n][0] / f[n][0] if n in p else None
    if x: a.append(x)
    if y: b.append(y)
    cell = lambda d: f"{d[n][0]*1e3:.3g}" if n in d else "–"
    print(f"| {n} | {cell(c)} | {cell(p)} | {cell(f)}{'  (±%.0f%%)' % (f[n][1]*100) if f[n][1] > .1 else ''} | {x and round(x, 2) or '–'} | {y and round(y, 2) or '–'} |")
print(f"| **geomean** | | | | **{gm(a):.1f}** ({len(a)}) | **{gm(b):.2f}** ({len(b)}) |")
k = [c[n][0] / p[n][0] for n in f if n in c and n in p]
print(f"\nPyPy vs CPython on the same {len(k)}: {gm(k):.1f}x; fastpy faster than PyPy on {sum(y > 1 for y in b)} of {len(b)}; {len(c)} benchmarks in the CPython run")
