"""Types for the official pyperformance programs, which have none: one run is watched for what pyperf passes in, the rest is inferred.
Writes official/bm_X/run_benchmark.py; with `exact` official-exact/...   .venv/bin/python benchmarks/untyped/official.py bm_X [exact]      (one per process: pyperf allows only one runner)"""
import ast
import contextlib
import io
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
top = os.path.dirname(os.path.dirname(here))
sys.path.insert(0, top)
from fastpy.core.infer import propose  # noqa: E402
from fastpy.core.observe import observe  # noqa: E402

exact = sys.argv[2:] == ["exact"]
to = "official-exact" if exact else "official"
for b in sys.argv[1:2]:
    p = os.path.join(top, ".venv/lib/python3.14/site-packages/pyperformance/data-files/benchmarks", b, "run_benchmark.py")
    with open(p) as f:
        src = f.read()
    sys.path.insert(0, os.path.dirname(p))
    with contextlib.redirect_stdout(io.StringIO()):
        seen = observe(p, ["--worker", "-l1", "-w0", "-n1"], [n.name for n in ast.parse(src).body if isinstance(n, ast.ClassDef)])
    out, r, _ = propose(src, seen, exact)
    os.makedirs(os.path.join(os.environ.get("OUT", here), to, b), exist_ok=True)
    with open(os.path.join(os.environ.get("OUT", here), to, b, "run_benchmark.py"), "w") as f:
        f.write(out.replace("__fastpy_exact__ = True\n", "__fastpy_exact__ = True\n__fastpy_relax__ = (\"int_as_float\",)\n", 1))       # (they write 0 for 0.0)
    print(b, len(r["compiled"]), "compiled", {k: v.splitlines()[0][:100] for k, v in r["why"].items() if v != "never called"})
