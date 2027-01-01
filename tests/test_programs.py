"""Programs in programs/ (try, with, objects of unknown type, array.array, isinstance ...): the output of compiled code against that of Python.

With `__fastpy_exact__` it must be the same, except where a number does not fit into a field; so also with a test of every interval that the analysis claims.
Without it a line may instead end in an OverflowError or TypeError."""
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
ONLY_EXACT = {"generators", "varied_fields", "fields", "objects", "numbers"}        # (sum() of no floats is 0.0 there, a negative number has no fractional powers, and operations on objects give large numbers)


def run(src, name, **env):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, name + ".py")
        with open(p, "w") as f:
            f.write(src)
        r = subprocess.run([sys.executable, "-W", "ignore", p], capture_output=True, text=True, timeout=100, env={**os.environ, "PYTHONPATH": os.path.dirname(here), **env})
        why = [x for x in r.stderr.splitlines() if x.startswith("LEFT")]
        return re.sub("0x[0-9a-f]+", "0x", r.stdout).splitlines(), r.returncode, "".join(why) or r.stderr[-300:]


def one(name):
    with open(os.path.join(here, "programs", name + ".py")) as f:
        src = f.read()
    left = "\nimport sys\nfrom fastpy.core import units\nif units.why: sys.stderr.write(f'LEFT {units.why}')\n"
    plain, code, err = run(src.replace("from fastpy import native", "native = lambda f: f"), name)
    bad = [] if code == 0 and plain else [f"{name}: Python fails: {err}"]
    kinds = [("exact", src, {}), ("checked", src, {"FASTPY_CHECK_RANGES": "1"})] + [("typed", src.replace("__fastpy_exact__ = True", ""), {})] * (name not in ONLY_EXACT)
    for kind, text, env in kinds:
        got, code, err = run(text + left, name, **env)
        allowed = "int too big to convert" if kind != "typed" else "OverflowError|TypeError"
        if code or len(got) != len(plain) or err.startswith("LEFT") and kind == "exact" and name not in LEFT:
            bad.append(f"{name}, {kind}: exit {code}, {len(got)} lines, {len(plain)} expected; {err[:300]}")
        bad += [f"{name}, {kind}:\n    {a[:200]}\n    {b[:200]}" for a, b in zip(plain, got) if a != b and not re.search(allowed, b)][:3]
    return len(plain), bad


LEFT = {"defaults", "generators", "objects", "with", "more_arguments"}                           # programs with functions that are not compiled on purpose
names = sys.argv[1:] or sorted(x[:-3] for x in os.listdir(os.path.join(here, "programs")) if x.endswith(".py"))
with ThreadPoolExecutor(3) as ex:
    rs = list(ex.map(one, names))
for _, bad in rs:
    for b in bad:
        print("FAILED", b)
print(f"test_programs: {len(names)} programs, {sum(n for n, _ in rs)} lines, " + ("all equal" if not any(b for _, b in rs) else "FAILED"))
sys.exit(any(b for _, b in rs))
