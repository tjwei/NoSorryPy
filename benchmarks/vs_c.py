"""vs_c.py [config] [C config]: time relative to hand-written C (1.0 = same speed), worst first."""
import json, math, os, re, sys
d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
L = lambda c: {r["name"]: r for r in map(json.loads, open(f"{d}/{c}.jsonl"))}
cfg, ref = (sys.argv[1:] + ["native", "c"][len(sys.argv) - 1:])[:2]
P, C = L(cfg), L(ref)
nums = lambda s: [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:e[-+]?\d+)?", s)]
rows = []
for n, c in C.items():
    if n not in P: continue
    a, b = nums(P[n]["result"]), nums(c["result"])
    ok = len(a) == len(b) and all(math.isclose(x, y, rel_tol=1e-7) for x, y in zip(a, b))
    rows.append((P[n]["best"] / c["best"], n, "" if ok else "  RESULT DIFFERS", P[n].get("bad") or ""))
rows.sort(reverse=True)
for r, n, w, bad in rows: print(f"{n:12} {r:6.2f}x{w} {bad}")
rs = [r[0] for r in rows]
print(f"geomean {math.exp(sum(map(math.log, rs)) / len(rs)):.2f}x of C time; <=2x: {sum(r <= 2 for r in rs)}, <=3x: {sum(r <= 3 for r in rs)}, of {len(rs)}")
