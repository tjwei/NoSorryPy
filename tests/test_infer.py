"""Types found by fastpy.core.infer: they must be right, and what cannot be right must be left to Python.  python tests/test_infer.py"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile

from fastpy.core.infer import propose
from fastpy.core.observe import observe

bad = 0


def expect(what, ok):
    global bad
    if not ok:
        bad += 1
        print("FAILED", what)


def run(src):
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write(src)
        f.flush()
        p = subprocess.run([sys.executable, f.name], capture_output=True, text=True)
        return p.stdout, p.stderr.strip().splitlines()[-1:]


# facts
out, r, _ = propose('''
class P:
    def __init__(self, x, n):
        self.x = x
        self.next = n
def total(ps):
    s = 0.0
    d = {}
    for p in ps:
        s += p.x
        d[p.x] = [1]
    return s, d
print(total([P(1.5, None), P(2.5, P(1.0, None))]))
''')
f = r["facts"]
expect("fields", f["P.x"] == "float" and f["P.next"] == "P | None")
expect("containers", f["total(ps)"] == "list[P]" and "dict[float, list[int]]" in f["total ->"])
expect("compiled", "total" in r["compiled"])
expect("same output", run(out) == ("(4.0, {1.5: [1], 2.5: [1]})\n", []))

# an attribute set from outside that is not a field: the class stays an ordinary one
src = '''
class A:
    def __init__(self):
        self.x = 1
    def get(self):
        return self.x
a = A()
a.extra = 5
print(a.get(), a.extra)
'''
out, r, _ = propose(src)
expect("extra attribute", run(out) == run(src) == ("1 5\n", []))

# large numbers: with exact, Python does what does not fit in 64 bits
src = '''
def power(n):
    r = 1
    for i in range(n):
        r = r * 3
    return r
def small(n):
    return n % 100 * 7
print(power(100), small(1))
'''
out, r, _ = propose(src, exact=True)
expect("exact", r["compiled"] == ["power", "small"] and run(out) == run(src))
out, r, _ = propose(src)
expect("not exact: an exception, never a wrong number", run(out)[1] == ["OverflowError: native int overflow"])

# the list is changed before a number does not fit: Python takes over in the middle
src2 = "def f(xs, k):\n    for i in range(len(xs)):\n        xs[i] = xs[i] * k\nxs = [1, 2]\nf(xs, 2**40)\nf(xs, 2**40)\nprint(xs)\n"
out, r, _ = propose(src2, exact=True)
expect("exact, from the middle", r["compiled"] == ["f"] and run(out) == run(src2))

# nothing compiled: no marks are left
src2 = "def f(xs, k):\n    for i in range(len(xs)):\n        xs[i] = xs[i] * k\n    xs.sort(key=lambda x, k=1: -x)\nxs = [1, 2]\nf(xs, 2**40)\nf(xs, 2**40)\nprint(xs)\n"
out, r, _ = propose(src2, exact=True)
expect("nothing exact", r["compiled"] == [] and run(out) == run(src2))
expect("no marks", "@native" not in out)

# a parameter that is None is tested like the others: another value means that Python runs the function
out = '''from fastpy import native
@native
def f(x: None) -> int:
    return 1 if x is None else 0
print(f(None), f("a"))
'''
expect("None parameter", run(out)[0] == "1 0\n")
# array.array; a class that is only known from the run; isinstance with a known answer
src = """
from array import array
class Grid:
    def __init__(self, w, h):
        self.w = w
        self.d = array('d', [0]) * (w * h)
    def __getitem__(self, i):
        if isinstance(i, tuple):
            return self.d[i[1] * self.w + i[0]]
        return self.d[i]
def fill(make, n):
    g = make(n, n)
    for i in range(n):
        g.d[i] = i / 2
    return g[1] + sum(g.d)
def main():
    return fill(Grid, 4)
if __name__ == "__main__":
    print(main())
"""
with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, "p.py"), "w") as f:
        f.write(src)
    seen = observe(f.name, (), ("Grid",))
out, r, _ = propose(src, seen, exact=True)
expect(f"arrays {r['why']}", set(r["compiled"]) == {"Grid.__init__", "Grid.__getitem__", "fill", "main"} and "d: array['d']" in out and run(out) == run(src))

# a parameter that may be of two unrelated classes, of which a run showed one: that type; with the other one Python does the call (exact) or there is an error
src = """
import sys
class V:
    def __init__(self, x):
        self.x = x
    def dot(self, o):
        return self.x * o.x
class P:
    def __init__(self, x):
        self.x = x
def pick(n):
    return V(n) if n % 2 else P(n)
def main(n):
    log = []
    for i in range(n):
        log.append(V(i).dot(pick(2 * i + (i < 5))))
    return log
if __name__ == "__main__":
    print(main(int((sys.argv + ["9"])[1])))
"""
with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, "p.py"), "w") as f:
        f.write(src)
    with contextlib.redirect_stdout(io.StringIO()):
        seen = observe(f.name, ["4"], ("V", "P"))
out, r, _ = propose(src, seen, exact=True)
expect(f"unseen class, exact {r}", "def dot(self, o: V)" in out and "V.dot" in r["compiled"] and run(out) == run(src) and run(src)[1] == [])
out, r, _ = propose(src, seen)
expect("unseen class: an exception, never a wrong answer", run(out)[1][0].startswith("TypeError"))

print("test_infer:", "all passed" if not bad else f"{bad} failed")
sys.exit(bad > 0)
