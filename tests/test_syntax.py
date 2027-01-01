"""Statements and expressions beyond the numeric core, compared with CPython. Usage: python tests/test_syntax.py [group ...]"""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
code = r"""
import sys, gc
import syntax_cases as m
from fastpy import engine
only = sys.argv[1:]
for n in [x for x in dir(m) if x.startswith("case_")]:
    if only and n not in only: continue
    f = getattr(m, n)
    out = []
    for _ in range(3):
        try: out.append(repr(f()))
        except Exception as e: out.append(f"raised {type(e).__name__}: {e}")
    print("CASE", n, out[0], "" if out[0] == out[1] == out[2] else f"UNSTABLE {out[1]} {out[2]}")
bad = [f"{i.name}: {i.bad}" for u in engine.Unit.units.values() for i in u.fns.values() if i.bad]
print("BAD", bad, file=sys.stderr)
"""


def run(group, **env):
    return subprocess.run([sys.executable, "-c", code, group], capture_output=True, text=True, cwd=here, timeout=110, env={**os.environ, "PYTHONPATH": os.path.dirname(here) + ":" + here, **env})


def check(group):
    """Errors of one group, in a process of its own."""
    want, got = run(group, FASTPY_MODE="off"), run(group)
    a, b = want.stdout.strip(), got.stdout.strip()
    err = []
    if not a:
        err.append("nothing ran")
    if a != b:
        k = next((j for j, (p, q) in enumerate(zip(a, b)) if p != q), 0)
        err.append(f"python: ...{a[max(0, k - 60):k + 200]}\n  fastpy: ...{b[max(0, k - 60):k + 200]}")
    if got.returncode or want.returncode:
        err.append(f"exit codes {want.returncode} {got.returncode} {want.stderr[-1500:]} {got.stderr[-3000:]}")
    if "BAD []" not in got.stderr:
        err.append(got.stderr[-1000:])
    return err


names = re.findall(r"^def (case_\w+)", open(os.path.join(here, "syntax_cases.py")).read(), re.M)
todo = [n for n in names if not sys.argv[1:] or n in sys.argv[1:] or n[5:] in sys.argv[1:]]
with ThreadPoolExecutor(6) as ex:
    res = dict(zip(todo, ex.map(check, todo)))
for n, err in res.items():
    if err:
        print(f"FAIL {n}\n  " + "\n  ".join(err))
if not todo or any(res.values()):
    sys.exit("FAILED")
print(f"all {len(todo)} groups agree and every function is compiled")
