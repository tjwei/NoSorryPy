"""Pythons for which nothing can be compiled: the program runs, and one sentence says why it is not faster.
python tests/test_versions.py      (with the newer Pythons that uv has on this machine; nothing is downloaded)"""
import os
import shutil
import subprocess
import sys

TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = "from fastpy import native\n@native\ndef f(n: int) -> int:\n    return n + 1\nprint(f(4))\n"
env = {k: v for k, v in os.environ.items() if not k.startswith("FASTPY_")} | {"PYTHONPATH": TOP}
bad, tried = 0, []


def run(python, *a):
    return subprocess.run([python, *a], capture_output=True, text=True, env=env)


r = run(sys.executable, "-c", CODE)
bad += r.stdout != "5\n" or "compiles for" in r.stderr
for v in ("3.15", "3.14t", "3.13"):
    p = shutil.which("uv") and subprocess.run(["uv", "python", "find", "--no-python-downloads", "--no-project", v], capture_output=True, text=True).stdout.strip()
    if not p:
        continue
    tried.append(v)
    r = run(p, "-c", CODE)
    if r.stdout != "5\n" or r.stderr.count("compiles for CPython 3.14") != 1 or "Traceback" in r.stderr:
        bad += 1
        print("FAILED", v, r.stdout, r.stderr[-500:])
    r = run(p, "-m", "fastpy.core", "run", "-m", "this")
    if not r.returncode or "Traceback" in r.stderr:
        bad += 1
        print("FAILED", v, "run", r.stderr[-500:])
print(f"test_versions: {'FAILED' if bad else 'ok'}, {', '.join(tried) or 'no other Python here'}")
sys.exit(bool(bad))
