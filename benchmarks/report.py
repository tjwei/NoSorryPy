"""Summarise results/*.jsonl: speedup over CPython 3.14 (best-of times)."""
import json, math, os, sys
d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
names = open(os.path.join(d, "../list.txt")).read().split()
cfg = sys.argv[1:] or ["pypy", "pyint", "native", "c"]
R = {c: {r["name"]: r for r in map(json.loads, open(f"{d}/{c}.jsonl"))} for c in ["cpython", *cfg]}
print("| benchmark | CPython ms | " + " | ".join(cfg) + " |\n|---|--:|" + "--:|" * len(cfg))
gm = {c: [] for c in cfg}
for n in names:
    b = R["cpython"][n]["best"]; row = []
    for c in cfg:
        r = R[c].get(n)
        if not r: row.append("–"); continue
        if c != "c" and r["result"] != R["cpython"][n]["result"]: row.append("WRONG"); continue
        if r.get("bad"): print("NOT COMPILED", c, n, r["bad"], file=sys.stderr)
        s = b / r["best"]; gm[c].append(s); row.append(f"{s:.1f}" if s < 100 else f"{s:.0f}")
    print(f"| {n} | {b*1e3:.1f} | " + " | ".join(row) + " |")
print("| **geomean** | | " + " | ".join(f"**{math.exp(sum(map(math.log, v))/len(v)):.2f}**" if len(v) == len(names) else f"({len(v)})" for v in gm.values()) + " |")
