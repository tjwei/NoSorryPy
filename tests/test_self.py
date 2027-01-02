"""The compiler compiles itself: a renamed copy of it, compiled by the original, has to produce the same code as the copy that CPython interprets, and programs that
were compiled by it have to give the same answers.
python tests/test_self.py"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "fastpz"                                      # as long as the other one
DRIVE = '''
import hashlib, sys, time
from fastpz.core import driver, be_llvm
import fastpz.core.ir as ir
t, n = time.perf_counter(), 0
for f in sys.argv[1:]:
    with open(f) as g:
        src = g.read().replace("fastpy", "fastpz")
    for exact in False, True:
        funcs, diags, m = driver.build(src, f, exact=exact)
        text = "\\n".join(map(str, diags))
        if funcs is not None:
            n += len(funcs)
            text += "\\n".join(map(ir.dump, funcs.values())) + be_llvm.text(funcs)
        print(f.rpartition("/")[2], exact, len(text), hashlib.sha256(text.encode()).hexdigest())
print(n, "functions")
print("seconds", round(time.perf_counter() - t, 2), file=sys.stderr)
'''
RUN = '''
from fastpz import native
__fastpz_exact__ = True
@native
class P:
    x: float
    n: int
    def __init__(self, x: float, n: int): self.x, self.n = x, n
    def step(self, d: float) -> float:
        self.x += d * self.n
        return self.x
@native
def sums(ps: list[P], k: int) -> float:
    t = 0.0
    for _ in range(k):
        for p in ps: t += p.step(0.5)
    return t
@native
def power(a: int, n: int) -> int:
    r = 1
    for _ in range(n): r *= a
    return r
@native
def words(s: str) -> dict[str, int]:
    d: dict[str, int] = {}
    for w in s.split(): d[w] = d.get(w, 0) + 1
    return d
ps = [P(0.5, k) for k in range(5)]
for _ in range(3): print(sums(ps, 100), power(3, 30), power(3, 100), words("a b a c b a"))
import fastpz.core.units as u
print("left to Python:", sorted(u.why), u.stats["functions"] > 0)
'''

if __name__ == "__main__":
    bad, files = 0, sorted(glob.glob(os.path.join(top, "benchmarks", "b_*.py")))[:12]
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(os.path.join(top, "fastpy"), os.path.join(d, NAME), ignore=shutil.ignore_patterns("__pycache__", "*.so", "*.o"))
        for base, _, names in os.walk(os.path.join(d, NAME)):
            for n in names:
                p = os.path.join(base, n)
                with open(p, "rb") as f:
                    s = f.read()
                with open(p, "wb") as f:
                    f.write(s.replace(b"fastpy", NAME.encode()))
        for name, text, args in ("drive.py", DRIVE, files), ("run.py", RUN, []):
            p, out = os.path.join(d, name), []
            with open(p, "w") as f:
                f.write(text)
            for how in [], ["-m", "fastpy.core", "run"]:
                r = subprocess.run([sys.executable, "-W", "ignore", *how, p, *args], capture_output=True, text=True,
                                   env={**os.environ, "PYTHONPATH": os.pathsep.join([top, d]), "PYTHONHASHSEED": "0", "FASTPY_REPORT": "1", "FASTPY_CACHE": os.path.join(d, f"cache{len(out)}")})
                out.append(r.stdout.splitlines())
                took = re.search(r"seconds (.*)", r.stderr)
                ran = re.search(r"(\d+) function objects ran compiled", r.stderr)
                print(name, "compiled" if how else "interpreted", took[1] + " s" if took else "", ran[0] if ran else "")
                if r.returncode or len(out[-1]) < 4 or how and not (ran and int(ran[1]) > 1000):
                    bad += 1
                    print("FAILED", r.stderr[-1500:])
            for a, b in zip(*out):
                if a != b:
                    bad += 1
                    print("FAILED", b, "instead of", a)
            bad += len(out[0]) != len(out[1])
            print(out[1][-1] if out[1] else "")
    print("test_self:", "FAILED" if bad else "ok")
    sys.exit(bool(bad))
