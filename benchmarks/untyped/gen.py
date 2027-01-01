"""Writes the programs of plain/ again with the types that fastpy.core.infer finds, into inferred/.

python benchmarks/untyped/gen.py [exact]        exact: only functions shown never to overflow, into exact/"""
import glob
import json
import os
import sys
import time

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(here)))
from fastpy.core.infer import propose  # noqa: E402

exact = sys.argv[1:] == ["exact"]
to = "exact" if exact else "inferred"
os.makedirs(os.path.join(here, to), exist_ok=True)
reports = {}
for p in sorted(glob.glob(os.path.join(here, "plain", "b_*.py"))):
    n = os.path.basename(p)
    t = time.perf_counter()
    with open(p) as f:
        out, r, funcs = propose(f.read(), exact=exact)
    traps = {}
    for name, f in funcs.items():
        if not f.entry:
            k = sum(i.mode == "trap" for b in f.blocks for i in b.ins)
            if k:
                traps[name] = k
    reports[n[2:-3]] = dict(r, seconds=time.perf_counter() - t, traps=traps)
    with open(os.path.join(here, to, n), "w") as f:
        f.write(out)
with open(os.path.join(here, "report-exact.json" if exact else "report.json"), "w") as f:
    json.dump(reports, f, indent=1, default=str)
for n, r in reports.items():
    w = {k: v[:140] for k, v in r["why"].items()}
    print(f"{n:12} {len(r['compiled'])} compiled", w or "", r["notes"] or "")
