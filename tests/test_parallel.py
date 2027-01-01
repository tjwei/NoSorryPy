"""Loops that are shared among threads (fastpy/core/parallel.py, rt_par.c).  python tests/test_parallel.py; random ones: fuzz_parallel.py"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
os.environ["FASTPY_THREADS"] = "4!"                  # every loop is shared, the last iterations first
from array import array

from fastpy import buffer, native
from fastpy.core import parallel
from fastpy.core.runtime import runtime
from fastpy.theorems import claims

ok = True


def expect(what, good):
    global ok
    if not good:
        ok = False
        print("FAILED", what)


HEAD = "from fastpy import native, buffer\n@native\nclass P:\n    v: int\n"
SIG = "xs: list[int], ys: list[int], fs: list[float], m: list[list[int]], ps: list[P], b: buffer[int], a: int, n: int"
# body of `for i in range(n)` -> None: it is shared; or a word of the reason
CASES = {
    "xs[i] = i": None,
    "xs[i] = ys[i // 2] + ys[0]": None,
    "xs[i + a] += 1": None,
    "m[i][a] = i": None,
    "row = m[i]\nfor j in range(3):\n    row[j] = j": None,
    "s += xs[i]": None,
    "t ^= i\ns -= 1": None,
    "k = xs[i]\nys[i] = k * k": None,
    "b[i] = i": None,
    "if xs[i] == 3:\n    s += ps[i].v": None,
    "xs[i] = xs[i - 1]": "another one",
    "xs[ys[i]] = 1": "another round",
    "xs[a] = i": "another round",
    "s = s * 2 + i": "earlier one left in 's'",
    "s += s": "earlier one left in 's'",
    "z += fs[i]": "floats",
    "xs.append(i)": "length",
    "print(i)": "",
    "ps[i].v = 1": "field",
    "if xs[i]:\n    break": "",
    "k += 1\nxs[k] = 1": "",
    "ms = [i]\ns += len(ms)": "new object",
    "s += len(str(i))": "Python object",
    "m[i] = xs": "object into a list",
}
for body, want in CASES.items():
    text = "".join(f"        {x}\n" for x in body.split("\n"))
    src = HEAD + f"@native\ndef f({SIG}) -> int:\n    s = t = k = 0\n    z = 0.0\n    for i in range(n):\n{text}    return s + t + k + int(z)\n"
    r = claims.read(src, "x.py").ask("parallel", "f")
    expect(f"{body!r}: {r.why} instead of {want}", not r.why if want is None else r.why and any(want in w for _, w in r.why))


def count(f, *args):
    n = runtime().par_count()
    r = f(*args)
    return r, runtime().par_count() - n


@native(parallel=True)
def triple(xs: list[int], ys: list[int]) -> int:
    s = 0
    for i in range(len(xs)):
        xs[i] = ys[i] * 3
        s += i
    return s


@native(parallel=True)
def shift(b: buffer[int], c: buffer[int], n: int) -> None:
    for i in range(n):
        b[i] = c[i] + 1


@native(parallel=True)
def rows(m: list[list[int]], n: int) -> int:
    last = -1
    for i in range(n):
        row = m[i]
        for j in range(len(row)):
            row[j] = i * j + 100 // (n - 5)
        last = i
    return last


@native(parallel=True)
def add(xs: list[int]) -> int:
    s = 0
    for i in range(len(xs)):
        s += xs[i]
    return s


xs, ys = [0] * 50, list(range(50))
expect("a plain loop", count(triple, xs, ys) == (1225, 1) and xs == [3 * k for k in range(50)])
short = [7] * 60
try:
    triple(short, ys)
    expect("no exception", False)
except IndexError:
    expect("what was done before the exception", short == [3 * k for k in range(50)] + [7] * 10)
b = array("q", range(100))
expect("two buffers", count(shift, b, array("q", range(100)), 100)[1] == 1 and list(b) == list(range(1, 101)))
v = memoryview(b)
expect("buffers that overlap", count(shift, v[1:], v[:-1], 99)[1] == 0 and list(b) == list(range(1, 101)))
expect("buffers side by side", count(shift, v[:50], v[50:], 50)[1] == 1 and list(b)[:50] == list(range(52, 102)))
g = memoryview(array("q", [0] * 100))[::2]
expect("a buffer with gaps", count(shift, g, v, 50) == (None, 0) and list(g) == [x + 1 for x in v[:50]])
m = [[0] * 4 for _ in range(30)]
expect("rows", count(rows, m, 30) == (29, 1) and m == [[i * j + 4 for j in range(4)] for i in range(30)])
m = [[0] * 4] * 30
expect("the same row again and again", count(rows, m, 30) == (29, 0) and m[0] == [29 * j + 4 for j in range(4)])
m = [[1] * 4 for _ in range(5)]
try:
    rows(m, 5)
    expect("no exception", False)
except ZeroDivisionError:
    expect("nothing was written", m == [[1] * 4 for _ in range(5)])
expect("no rounds", count(add, []) == (0, 0) and add([5]) == 5)
expect("a sum", count(add, list(range(1000))) == (499500, 1))
try:
    add([2**62] * 4)
    expect("a sum that is too large", False)
except OverflowError:
    pass
pid = os.fork()                                      # the threads are gone in the child, which must start its own
if not pid:
    os._exit(count(triple, xs, ys) != (1225, 1))
expect("after a fork", os.waitpid(pid, 0)[1] == 0)

import threading
wrong = []


def work():
    for _ in range(200):
        zs = [0] * 50
        if triple(zs, ys) != 1225 or zs != xs:
            wrong.append(1)


ts = [threading.Thread(target=work) for _ in range(4)]
[t.start() for t in ts]
[t.join() for t in ts]
expect("several Python threads", not wrong)

# many short calls, for which threads are not worth it, say nothing about a long one (without "!", which shares everything)
import subprocess
r = subprocess.run([sys.executable, "-c", """
from fastpy import native
from fastpy.core.runtime import runtime
@native(parallel=True)
def count(n: int) -> int:
    t = 0
    for i in range(1, n):
        x = i
        while x > 1:
            x = x // 2 if x % 2 == 0 else 3 * x + 1
            t += 1
    return t
for _ in range(50):
    count(30)
n = runtime().par_count()
count(300000)
print(n, runtime().par_count() - n)
"""], env={**os.environ, "FASTPY_THREADS": "3"}, capture_output=True, text=True)
expect(f"a long call after short ones: {r.stdout}{r.stderr[-300:]}", r.stdout.split() == ["0", "1"])

if "--no-lean" not in sys.argv:
    good = [claims.Answer("parallel", "good", proof=parallel.Proof("good", [(1, [(True, 0, 0), (False, 0, 0), (False, 1, None)]), (2, [(False, 0, None)])]))]
    bad = [claims.Answer("parallel", "bad", proof=parallel.Proof("bad", [(1, x)])) for x in ([(True, 0, 0), (False, 0, 1)], [(True, 0, None)])]
    for a in good + bad:
        claims.lean([a])
    expect(f"Lean: {[a.lean for a in good + bad]}", good[0].lean == "accepted" and all(a.lean != "accepted" for a in bad))

# the same program without asking for anything in its text
code = "from fastpy import native\n@native\ndef f(n: int) -> int:\n    s = 0\n    for i in range(n):\n        s += i % 7\n    return s\nfrom fastpy.core.runtime import runtime\nprint(f(100000), runtime().par_count())\n"
REFUSED = "from fastpy import native, NotProved\n@native(parallel=True)\ndef prefix(xs: list[int]) -> None:\n    for i in range(1, len(xs)):\n        xs[i] += xs[i - 1]\ntry:\n    prefix([1, 2])\nexcept NotProved as e:\n    print(e)\n"
import tempfile
with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, "p.py"), "w") as f:
        f.write(code)
    env = {**os.environ, "PYTHONPATH": os.path.join(HERE, "..") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    for on, want in (("0", "299995 0\n"), ("1", "299995 1\n")):
        r = subprocess.run([sys.executable, os.path.join(d, "p.py")], capture_output=True, text=True, env={**env, "FASTPY_PARALLEL": on})
        expect(f"FASTPY_PARALLEL={on}: {r.stdout}{r.stderr[-400:]}", r.stdout == want)
    with open(os.path.join(d, "q.py"), "w") as f:
        f.write(REFUSED)
    r = subprocess.run([sys.executable, os.path.join(d, "q.py")], capture_output=True, text=True, env=env)
    expect(f"prefix sums must be refused: {r.stdout}{r.stderr[-400:]}", ":5:" in r.stdout and "another one writes" in r.stdout)
print(f"{len(CASES)} loops:", "all good" if ok else "FAILED")
sys.exit(not ok)
