"""The static checks of `python -m fastpy.core check` (fastpy/core/lint.py): mistakes that a C compiler would not let through are found, at the right line, and correct
programs give no errors.  python tests/test_lint.py"""
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from fastpy.core import lint

ok = True


def expect(what, good):
    global ok
    if not good:
        ok = False
        print("FAILED", what)


def found(src):
    return [(d.line, d.code, d.severity) for d in lint.check(src, "x.py", HERE)]


# program -> what is found: (line, kind, severity)
CASES = {
    "def f():\n    return lenn('a')\n": [(2, "undefined", "error")],
    "def f(a):\n    if a:\n        k = 1\n    return k\n": [(4, "unbound", "warning")],
    "def f():\n    print(k)\n    k = 1\n": [(2, "unbound", "error")],
    "import math\ndef f(x):\n    return math.sqr(x)\n": [(3, "attribute", "error")],
    "from collections import Conter\n": [(1, "import", "error")],
    "def f(a, b): return a\nf(1)\n": [(2, "call", "error")],
    "def f(a, b): return a\nf(1, 2, 3)\n": [(2, "call", "error")],
    "def f(a, b): return a\nf(1, c=3)\n": [(2, "call", "error")],
    "class A:\n    def go(self): return self.og()\n": [(2, "attribute", "warning")],
    "x = 'a' + 1\n": [(1, "type", "error")],
    "'abc'.uper()\n": [(1, "attribute", "error")],
    # correct, although it looks strange
    "try:\n    unicode\nexcept NameError:\n    unicode = str\n": [],
    "def f(*a, **k): return a, k\nf(1, 2, z=3)\n": [],
    "class A:\n    def __getattr__(self, n): return 1\n    def go(self): return self.anything\n": [],
    "def f():\n    global g\n    g = 1\ndef h(): return g\n": [],
    "def f(xs):\n    for x in xs: pass\n    else: y = 1\n    return y\n": [],
    "from os.path import *\ndef f(): return join('a', 'b')\n": [],
    "class A: pass\na = A()\na.x = 1\nprint(a.x)\n": [],
    "def f(x):\n    match x:\n        case [a, *b]: return a, b\n        case {'k': v}: return v\n        case _: return None\n": [],
    "xs = [y for y in range(3) if (z := y)]\nprint(z)\n": [],
    "with open(p := 'a') as f: pass\nmatch p:\n    case k if (w := k): pass\nprint(p, w)\n": [],
    "def deco(f): return lambda *a: f(1, *a)\n@deco\ndef f(a, b): return a\nf(2)\n": [],
}
for src, want in CASES.items():
    got = found(src)
    expect(f"{src!r}: {got} instead of {want}", got == want)

with open(os.path.join(HERE, "mistakes_sample.py.txt")) as f:
    ds = lint.check(f.read(), "a.py", HERE)
expect(f"the sample with mistakes: {len(ds)}", len(ds) == 18 and sum(d.severity == "error" for d in ds) == 16)

# correct programs: our own ones, and a part of the standard library
files = [f for d in ("programs", "../benchmarks", "../fastpy", ".") for f in glob.glob(os.path.join(HERE, d, "*.py"))]
import json
import email
import asyncio
for m in (json, email, asyncio):
    files += glob.glob(os.path.join(os.path.dirname(m.__file__), "*.py"))
errors = []
PURPOSE = {"more_arguments.py", "dyn_program.py", "test_buffers.py"}      # these make mistakes on purpose, to see the exceptions
for f in files:
    if os.path.basename(f) in PURPOSE:
        continue
    with open(f, encoding="utf-8") as h:
        errors += [str(d) for d in lint.check(h.read(), f, os.path.dirname(f)) if d.severity == "error"]
expect(f"errors in correct programs: {errors[:5]}", not errors)

r = subprocess.run([sys.executable, "-m", "fastpy.core", "check", os.path.join(HERE, "mistakes_sample.py.txt")], capture_output=True, text=True, cwd=os.path.join(HERE, ".."))
expect(f"the command: {r.returncode} {r.stderr[-300:]}", r.returncode == 1 and "did you mean 'sqrt'" in r.stdout + r.stderr)
print(f"{len(CASES)} cases, {len(files)} correct files:", "all good" if ok else "FAILED")
sys.exit(not ok)
