"""The second start of a program: the same source gives the same code in each run, so that what is in the cache is found; and what is written down about functions that could not be
compiled (units.hint) is used, but never for another source, and nothing goes wrong if it is damaged."""
import glob
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHILD = """
import importlib.util, os, sys, time, types, hashlib
path, exact, show = sys.argv[1], sys.argv[2] == "exact", sys.argv[3:]
sys.path.insert(0, os.path.dirname(path))
p = types.ModuleType("pyperf")
p.Runner, p.perf_counter = object, time.perf_counter
sys.modules["pyperf"] = p
from fastpy.core import be_llvm, driver, units
texts, text, builds, build = [], be_llvm.text, [0], driver.build


def text_(f):
    texts.append(text(f))
    return texts[-1]


def build_(*a, **k):
    builds[0] += 1
    return build(*a, **k)


be_llvm.text, driver.build = text_, build_
spec = importlib.util.spec_from_file_location("prog", path)
m = sys.modules["prog"] = importlib.util.module_from_spec(spec)
if exact:
    m.__fastpy_exact__ = True
spec.loader.exec_module(m)
from fastpy import engine
u = engine.Unit.of(vars(m))
u.compile(next(iter(u.fns.values())))
print(hashlib.sha256("".join(texts).encode()).hexdigest()[:16], len(u.core), builds[0], [eval(x, vars(m)) for x in show], sorted(units.why))
"""
bad = 0


def expect(what, ok):
    global bad
    if not ok:
        bad += 1
        print("FAILED", what)


def run(path, mode, *show, **env):
    p = subprocess.run([sys.executable, "-W", "ignore", "-c", CHILD, path, mode, *show], capture_output=True, text=True, env={**os.environ, **env}, timeout=600)
    if p.returncode:
        print(p.stderr[-2000:])
    return p.stdout.split(maxsplit=3) if p.returncode == 0 else None


for name in "nqueens", "generators", "scimark", "richards", "raytrace":
    path = os.path.join(HERE, "benchmarks", "pyperf", "ported", f"bm_{name}", "run_benchmark.py")
    for mode in "exact", "plain":
        got = {tuple(run(path, mode, PYTHONHASHSEED=str(k), FASTPY_NOTES="off")[:2]) for k in (1, 2, 3, 4)}
        expect(f"{name}, {mode}: the same code in each run, {got}", len(got) == 1)

PROGRAM = """from fastpy import native


@native
class P:
    v: int

    def __init__(self, v: int):
        self.v = v


@native
def good(n: int) -> int:
    return n * 3


@native
def odd(p: P, f: object, n: int) -> int:
    for i in range(n):
        p.v += f(i)
    return p.v
"""
SHOW = "good(5)", "odd(P(1), abs, 4)", "odd(P(1), lambda x: x * 2, 4)"
WANT = str([15, 7, 13])
with tempfile.TemporaryDirectory() as d:
    path, cache = os.path.join(d, "prog.py"), os.path.join(d, "cache")
    hints = lambda: glob.glob(os.path.join(cache, "core", "h*"))

    def look(what, builds, compiled, **env):
        r = run(path, "exact", *SHOW, FASTPY_CACHE=cache, **env)
        expect(f"{what}: {r}", r is not None and r[3].startswith(WANT) and int(r[1]) == compiled and (int(r[2]) == 1) == (builds == 1))
        return r
    with open(path, "w") as f:
        f.write(PROGRAM)
    look("the first time", 9, 2)
    expect("it is written down", len(hints()) == 1 and list(json.load(open(hints()[0]))[0]) == ["odd"])
    r = look("the second time", 1, 2)
    expect("the reason is still known", "'odd'" in r[3])
    look("switched off", 9, 2, FASTPY_NOTES="off")
    for text in "", "{", "[1, 2]", "[{\"odd\": 3}, {}]", "[{}, {\"odd\": 7}]", "[[], []]", "null":
        with open(hints()[0], "w") as f:
            f.write(text)
        look(f"damaged: {text!r}", 9, 2)
    with open(hints()[0], "w") as f:                 # wrong, but well formed: slower, and the same answers
        json.dump([{"good": "a mistake", "odd": "x"}, {}], f)
    r = run(path, "exact", *SHOW, FASTPY_CACHE=cache)
    expect(f"a wrong hint changes no answer: {r}", r is not None and r[3].startswith(WANT))
    with open(path, "w") as f:                       # now it can be compiled
        f.write(PROGRAM.replace("        p.v += f(i)\n    return p.v", "        n += i\n    return n"))
    r = run(path, "exact", "good(5)", "odd(P(1), abs, 4)", FASTPY_CACHE=cache)
    expect(f"another source: {r}", r is not None and int(r[1]) == 3 and r[3].startswith("[15, 10]"))
    with open(path, "w") as f:
        f.write(PROGRAM)
    os.chmod(os.path.join(cache, "core"), 0o500)
    look("a cache that cannot be written", 9, 2, FASTPY_GUESS="x")
    os.chmod(os.path.join(cache, "core"), 0o700)
print("test_second_start:", "failed" if bad else "ok")
sys.exit(bad > 0)
