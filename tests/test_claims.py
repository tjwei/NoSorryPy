"""The modes (fastpy/theorems/claims.py): asked for with a decorator, a `with` block, or from the command line about a whole function or some lines; where the reason is;
that Lean accepts the proofs; and that a function that is proved to run no Python code runs none.  python tests/test_claims.py"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from fastpy.theorems import claims, steps

ok = True


def expect(what, good):
    global ok
    if not good:
        ok = False
        print("FAILED", what)


HEAD = "from fastpy import native, no_python, no_gil, known_types\nimport colorsys\n@native\nclass P:\n    v: int\n"
SIG = "xs: list[int], s: str, o: object, p: P, n: int"
TYPED = SIG.replace("o: object, ", "")
ALL = ["known_types", "no_gil", "no_python"]
# body -> the modes that hold
CASES = {
    "return n * 2 + xs[0]": ALL,
    "t = 0\nfor i in range(n):\n    t += i * i\nreturn t": ALL,
    "ys = sorted(xs)\nreturn ys[0]": ["known_types", "no_python"],
    "return len(s + 'a')": ["known_types", "no_python"],
    "return len(str(o))": [],
    "colorsys.rgb_to_hsv(1.0, 0.5, 0.2)\nreturn 0": [],
}
src = HEAD + "".join(f"@native\ndef f{k}({SIG if '(o)' in body else TYPED}) -> int:\n" + "".join(f"    {x}\n" for x in body.split("\n")) for k, body in enumerate(CASES))
program = claims.read(src, "x.py")
answers = []
for k, (body, want) in enumerate(CASES.items()):
    got = [program.ask(m, f"f{k}") for m in ALL]
    answers += got
    expect(f"{body!r}: {[(a.claim, a.why) for a in got]} instead of {want}", [a.claim for a in got if a.proved] == want)
    expect(f"{body!r}: no_gil without no_python", got[2].proved or not got[1].proved)
if "--no-lean" not in sys.argv:
    claims.lean(answers)
    expect(f"Lean: {[(a.where, a.claim, a.lean) for a in answers if a.proved and a.lean != 'accepted']}", all(a.lean == "accepted" for a in answers if a.proved))

RUN = r'''
import sys
from fastpy import NotProved, native, no_gil, no_python, known_types, buffer
from array import array
@native(no_python=True)
def good(xs: list[int]) -> int:
    ys = sorted(xs)
    return ys[0]
@native
def part(xs: list[int], s: str) -> int:
    t = s.title()
    with no_gil:
        n = 0
        for i in range(len(xs)):
            n ^= xs[i]
    return n + len(t)
@native(no_gil=True, no_side_effect=True, known_types=True)
def three(a: int, b: int) -> int:
    return a * b % 1000
@native
class A:
    x: int
    @native(no_side_effect=True)
    def get(self) -> int:
        return self.x
@native(no_gil=True)
def buf(b: buffer[float]) -> float:
    t = 0.0
    for i in range(len(b)):
        t += b[i]
    return t
assert good([3, 1]) == 1 and part([1, 2], "abc") == 6 and three(30, 40) == 200 and A(5).get() == 5
assert buf(array("d", [1.0, 2.5])) == 3.5
print("good")
'''
# a function that is refused stops its module, like an error of a compiler: (program, call, the line in the message)
REFUSED = [("def bad(xs: list[int], o: object) -> int:\n    with no_python:\n        n = len(xs)\n        t = str(o)\n    return n + len(t)\n", "bad([1], 2)", 6),
           ("class A:\n    x: int\n    @native(no_side_effect=True)\n    def set(self, v: int) -> None:\n        self.x = v\n", "A(1).set(2)", 8),
           ("def fill(b: buffer[float]) -> None:\n    with no_python:\n        str(sys)\n    for i in range(len(b)):\n        b[i] = 1.0\n", "fill(array('d', [0.0]))", 6)]
REFUSED.append(("def fill(b: buffer[float]) -> None:\n    for i in range(len(b)):\n        b[i] = 1.0\n", "fill(array('d', [0.0]))", 6))
SHOULD = "def f(xs: list[int], o: object) -> int:\n    n = 0\n    for i in range(len(xs)):\n        n += xs[i]\n    return n + len(str(o))\ndef g(a, b):\n    return a + b\n"
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "m.py")
    with open(path, "w") as f:
        f.write(RUN)
    env = {**os.environ, "PYTHONPATH": os.path.join(HERE, "..") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    for mode in ("on", "off"):
        r = subprocess.run([sys.executable, path, mode], capture_output=True, text=True, env={**env, **({"FASTPY_MODE": "off"} if mode == "off" else {})})
        expect(f"decorators and blocks, mode {mode}: {r.stdout[-300:]}{r.stderr[-900:]}", r.stdout == "good\n")
    for k, (text, call, line) in enumerate(REFUSED):
        goal = "(no_side_effect=True)" if k == 3 else ""
        with open(path, "w") as f:
            f.write(f"from fastpy import *; import sys; from array import array\nfrom fastpy import native, buffer, no_python, NotProved\n@native{goal}\n{text}try:\n    print({call})\nexcept NotProved as e:\n    print('refused', e)\n")
        r = subprocess.run([sys.executable, path], capture_output=True, text=True, env=env)
        expect(f"{call} must be refused in line {line + (k == 0)}: {r.stdout[-300:]}{r.stderr[-300:]}", r.stdout.startswith("refused") and f":{line + (k == 0)}:" in r.stdout)
    with open(path, "w") as f:                       # a program without anything of ours
        f.write(SHOULD)

    def ask(*args):
        r = subprocess.run([sys.executable, "-m", "fastpy.core", "check", path, *args], capture_output=True, text=True, env=env, cwd=d)
        return r.returncode, r.stdout + r.stderr
    c, out = ask("--mode", "no_python", "--only", "f")
    expect(f"the whole function: {c} {out}", c == 1 and ":5:" in out)
    c, out = ask("--mode", "no_python,known_types", "--only", "f", "--lines", "2-4")
    expect(f"lines 2-4: {c} {out}", c == 0 and "is proved" in out)
    c, out = ask("--mode", "parallel", "--only", "f")
    expect(f"parallel: {c} {out}", c == 0 and "parallel is proved" in out)

# what is proved to run no Python code runs none
WATCH = HEAD.replace("import colorsys\n", "") + """class Loud:
    def __str__(self): return 'x'
    def __eq__(self, o): return True
    def __hash__(self): return 1
"""
E = ["str(o)", "o == o", "len(xs)", "sorted(xs)[0]", "s.upper()", "xs[0] ** 2", "{1: s}[1]", "[o, o][0]", "o in [p]", "p.v + n", "(o, n)[1]", "s == 'a'", "hash(n)", "f'{n} {s}'", "f'{o}'"]
WATCH += "".join(f"@native\ndef f{k}({SIG}) -> int:\n    x = {e}\n    return n\n" for k, e in enumerate(E))
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "watched.py")
    with open(path, "w") as f:
        f.write(WATCH)
    sys.path.insert(0, d)
    import watched
program = claims.read(WATCH, path)
ran = []
mon = sys.monitoring
mon.use_tool_id(3, "test")
mon.register_callback(3, mon.events.PY_START, lambda code, _: ran.append(code.co_name) if code.co_filename == path and code.co_name[:2] == "__" else None)
count = [0, 0]
for table in ("right", "wrong"):
    saved = steps.ALLOWED["no_python"]
    wrong = 0
    for k, e in enumerate(E):
        a = program.ask("no_python", f"f{k}")
        f = getattr(watched, f"f{k}")
        f([1], "a", watched.Loud(), watched.P(1), 2)
        ran.clear()
        mon.set_events(3, mon.events.PY_START)
        f([1], "a", watched.Loud(), watched.P(1), 2)
        mon.set_events(3, 0)
        proved = a.proved or table == "wrong"        # as if everything were called harmless
        count[0] += a.proved and table == "right"
        count[1] += bool(ran) and table == "right"
        wrong += bool(ran) and proved
    expect(f"{table} table: {wrong} functions ran Python code", (wrong == 0) == (table == "right"))
expect(f"the test shows both kinds: {count}", count[0] >= 6 and count[1] >= 3)
# ---- a promise that does not exist must not look like one that was kept: `check` says so, and still looks at the others
from fastpy.core import driver as _driver  # noqa: E402
_src = "from fastpy import native\nP = True\n@native(no_side_effect=True, terminates=True)\ndef f(xs: list[int]) -> int:\n    xs.sort()\n    return 1\n@native(no_python=P)\ndef g(n: int) -> int:\n    return n\n@native(no_python=True)\ndef h(n: int) -> int:\n    return n\n"
_said = sorted((d.line, d.code) for d in _driver.build(_src)[1] if d.severity == "error")
assert (3, "no-such-goal") in _said and (7, "no-such-goal") in _said and not any(k >= 10 for k, _ in _said), _said
_said = [(d.line, d.code) for d in _driver.build(_src.replace(", terminates=True", "").replace("=P", "=True"))[1] if d.severity == "error"]
assert [c for _, c in _said] == ["not-proved"], _said
print("a promise that does not exist is an error")

print(f"{len(CASES) * 3} questions, {count[0]} of {len(E)} expressions proved to run no Python code, {count[1]} ran some:", "all good" if ok else "FAILED")
sys.exit(not ok)
