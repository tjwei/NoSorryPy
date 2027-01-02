"""python -m fastpy.core explain: what it says about functions that are slow for a known reason.  And FASTPY_VERBOSE=1 names those left to Python, in both modes."""
import json
import os
import subprocess
import sys
import tempfile

PROGRAM = """from fastpy import native
import sys
__fastpy_exact__ = True


@native
def good(n: int) -> int:
    s = 0
    for i in range(n):
        s += i
    return s


@native
def dynamic(a: object, n: int) -> int:
    for i in range(n):
        a.x = a.x + i
    return a.x


@native
def first(xs: list[int]) -> int:
    return xs[0]


@native
def big(n: int) -> int:
    x = 1
    for i in range(n):
        x = x * 3
    return x % 1000


@native
def log(xs: list[int], n: int) -> int:
    x = 1
    for i in range(n):
        xs.append(i)
        x = x * 3
    return x % 1000


@native
class P:
    v: int

    def __init__(self, v: int):
        self.v = v

    def up(self, f: object, n: int) -> int:
        for i in range(n):
            self.v += f(i)
        return self.v


class A:
    x = 0


good(1000)
dynamic(A(), 50)
for _ in range(400):
    first(list(range(5000)))
for _ in range(7):
    big(100)
    log([], 100)
P(3).up(abs, 9)


@native
def never(n: int) -> int:
    return n


print("out", sys.argv[1:], __name__)
sys.exit(3)
"""
bad = 0


def expect(what, ok):
    global bad
    if not ok:
        bad += 1
        print("FAILED", what)


def run(*args, **env):
    return subprocess.run([sys.executable, "-W", "ignore", *args], capture_output=True, text=True, env={**os.environ, **env}, timeout=300)


def about(text):
    """{name: what is said}"""
    return {p.split(" (line")[0]: p for p in text.split("\n\n") if " (line" in p.split("\n")[0]}


with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "prog.py")
    with open(path, "w") as f:
        f.write(PROGRAM)
    line = lambda s: PROGRAM[:PROGRAM.index(s)].count("\n") + 1
    p = run("-m", "fastpy.core", "explain", path, "a", "--b")
    said = about(p.stderr)
    expect("the program runs as it would", p.stdout == "out ['a', '--b'] __main__\n" and p.returncode == 3)
    expect("nothing about a good one", "good" not in said and "Nothing to report: good" in p.stderr)
    expect("attributes of objects", f"Python does the work in a loop, line {line('        a.x = a.x')}: a.x = a.x + i" in said.get("dynamic", ""))
    expect("converting", "converting them took longer" in said.get("first", "") and "after all" not in said["first"])
    expect("started again", "- 7 calls ran in Python after all" in said.get("big", ""))
    expect("taken over", f"Python took over 7 times, line {PROGRAM[:PROGRAM.rindex('        x = x * 3')].count(chr(10)) + 1}: x = x * 3" in said.get("log", "") and "after all" not in said["log"])
    expect("not compiled", f"not compiled: line {line('    def up')}: " in said.get("P.up", ""))
    expect("not called", "Not called in this run: never" in p.stderr)
    expect("no word about threads", "GIL" not in p.stderr)
    p = run("-m", "fastpy.core", "explain", "--threads", path)
    expect("threads", "holds the GIL" in about(p.stderr).get("log", ""))
    p = run("-m", "fastpy.core", "explain", "--json", path)
    x = {r["name"]: r for r in json.loads(p.stderr)}
    expect("json", list(x)[:2] == ["good", "dynamic"] and x["good"]["python"] == [] and x["dynamic"]["python"][0]["loops"] == 1 and x["big"]["restarts"] == 7)
    p = run("-m", "fastpy.core", "explain", "--nothing", path)
    expect("unknown option", p.returncode == 2 and "explain" in p.stdout)
    p = run(path, FASTPY_VERBOSE="1")
    expect("FASTPY_VERBOSE in exact mode", "interpreting P.up: " in p.stderr and "interpreting good" not in p.stderr)
    with open(path, "w") as f:
        f.write("from fastpy import native\n\n\n@native\ndef f(x, n: int):\n    return x\n\n\nf(1, 2)\n1 / 0\n")
    p = run("-m", "fastpy.core", "explain", path)
    expect("an exception of the program", "ZeroDivisionError" in p.stderr and p.returncode == 1)
    expect("the older compiler", "compiled by the older compiler" in about(p.stderr).get("f", ""))
with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, "part.py"), "w") as f:
        f.write(PROGRAM[:PROGRAM.index("good(1000)\n")])
    with open(os.path.join(d, "start.py"), "w") as f:
        f.write("import part\npart.big(100)\npart.good(9)\n")
    for args in ([os.path.join(d, "start.py")], ["-m", "start"]):
        p = subprocess.run([sys.executable, "-W", "ignore", "-m", "fastpy.core", "explain", *args], capture_output=True, text=True, cwd=d, timeout=300)
        expect(f"functions of a module that is imported, {args[0]}", "part.py" in p.stderr and "- 1 call ran in Python after all" in about(p.stderr).get("big", "") and p.returncode == 0)
print("test_explain:", "failed" if bad else "ok")
sys.exit(bad > 0)
