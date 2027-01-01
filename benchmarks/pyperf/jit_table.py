"""CPython's own JIT (3.14 and 3.15) against its interpreter, PyPy and fastpy (run jit.sh first, for both versions)."""
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()): from table import load, gm
D = {k: load(k + "/*.json") for k in ("jit0", "jit1", "jit0_315", "jit1_315", "pypy", "fastpy")}
N = sorted((n for n in D["fastpy"] if all(n in d for d in D.values())), key=lambda n: -D["jit0_315"][n][0] / D["jit1_315"][n][0])
g = lambda a, b: gm([D[a][n][0] / D[b][n][0] for n in N])
print("| benchmark | 3.14 ms | 3.14 JIT ms | 3.15 ms | 3.15 JIT ms | fastpy ms | 3.15 JIT vs 3.15 | fastpy vs 3.15 JIT |\n|---|--:|--:|--:|--:|--:|--:|--:|")
for n in N:
    print(f"| {n} | " + " | ".join(f"{D[k][n][0]*1e3:.3g}" for k in ("jit0", "jit1", "jit0_315", "jit1_315", "fastpy")) + f" | {D['jit0_315'][n][0]/D['jit1_315'][n][0]:.2f} | {D['jit1_315'][n][0]/D['fastpy'][n][0]:.2f} |")
print(f"| **geomean** ({len(N)}) | | | | | | **{g('jit0_315','jit1_315'):.2f}** | **{g('jit1_315','fastpy'):.1f}** |\n")
for a, b in (("jit0", "jit1"), ("jit0", "jit0_315"), ("jit0_315", "jit1_315"), ("jit0", "jit1_315"), ("jit1", "jit1_315"), ("jit1_315", "pypy"), ("jit0_315", "fastpy"), ("jit1_315", "fastpy")):
    r = [D[a][n][0] / D[b][n][0] for n in N]; print(f"- {b} is {gm(r):.2f}x as fast as {a}; faster by >2% on {sum(x > 1.02 for x in r)}, slower by >2% on {sum(x < .98 for x in r)}")
print("- run-to-run spread, worst:", ", ".join(f"{k} {max((D[k][n][1], n) for n in N)[1]} {max(D[k][n][1] for n in N)*100:.0f}%" for k in D))
