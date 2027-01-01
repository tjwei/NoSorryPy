"""no_side_effect (fastpy/theorems/effects.py): what is proved and what is not, where the reason is; Lean accepts the proofs and no wrong ones; @native(no_side_effect=True);
and if the table of what instructions do were wrong, running the functions would show it.
python tests/test_effects.py [first seed]"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fuzz_effects
from fastpy.core import exact
from fastpy.theorems import effects, rules

ok = True


def expect(what, good):
    global ok
    if not good:
        ok = False
        print("FAILED", what)


HEAD = fuzz_effects.HEAD
P = "xs: list[int], ll: list[list[int]], d: dict[int, int], s: set[int], o: Node, n: int"
# body -> None: it has no side effect; or (line of the body, a word of the reason)
CASES = {
    "return sum(xs) + n": None,
    "ys = list(xs)\nys.sort()\nys[0] = 5\nreturn ys[0]": None,
    "grid = [[0] * 3 for i in range(3)]\ngrid[1][2] = n\nrow = grid[1]\nrow.append(4)\nreturn len(row)": None,
    "ys = [xs, xs]\nys.append(xs)\nys.pop()\nreturn len(ys)": None,                          # the new list holds an old one, which stays the same
    "p = Node(1, [n], None)\np.v = 5\np.grow(3)\nreturn p.total()": None,                          # a method that changes what is new
    "try:\n    return 1 // n\nexcept ZeroDivisionError:\n    raise ValueError(str(n))": None,
    "t = s | {n}\nt ^= s\nt.add(4)\ne = dict(d)\ne[5] = 6\ndel e[5]\nreturn len(t) + len(e)": None,
    "t = set(xs)\nt.update(s)\nreturn len(t.union(s)) + len(s.intersection(xs))": None,
    "s.update(xs)\nreturn 0": (1, "'s'"),
    "xs.append(1)\nreturn 0": (1, "'xs'"),
    "ys = xs\nn += 1\nys[0] = 1\nreturn 0": (3, "'ys'"),
    "ys = [xs]\nys[0].append(3)\nreturn 0": (2, "something"),
    "for row in ll:\n    row[0] = 1\nreturn 0": (2, "'row'"),
    "s ^= {n}\nreturn 0": (1, "'s'"),
    "o.grow(2)\nreturn 0": (1, "Node.grow"),
    "p = Node(1, [n], o)\np.next.v = 3\nreturn 0": (2, "something"),
    "p = Node(1, xs, None)\nreturn p.grow(1)": (2, "Node.grow"),
    "print(n)\nreturn 0": (1, "prints"),
    "global COUNT\nCOUNT = n\nreturn 0": (2, "changes"),
    "return helper(n)": (1, "helper"),
}
for text, want in CASES.items():
    body = "".join(f"    {x}\n" for x in text.splitlines())
    src = f"{HEAD}COUNT: int = 0\ndef helper(n):\n    return n\n@native\ndef f({P}) -> int:\n{body}"
    first = src[:src.index("def f(")].count("\n") + 1
    ps, diags = effects.proofs(src, soft=True)
    expect(f"{text!r}: {diags}", ps)
    if ps:
        why = ps["f"].why
        expect(f"{text!r}: {why}", not why if want is None else why and why[0][0] - first == want[0] and any(want[1] in y for _, y in why))

# ---- Lean: every proof, and none for a function that has a side effect, whatever is claimed about it
try:
    subprocess.run(["lean", "+" + rules.LEAN, "--version"], capture_output=True, check=True)
    lean = True
except (OSError, subprocess.CalledProcessError):
    lean = False
first = int(sys.argv[1]) if len(sys.argv) > 1 else 0
SEEDS = 8
tried = [fuzz_effects.changed(k) for k in range(first, first + SEEDS)]
single = [fuzz_effects.changed(f"one{k}", src) for k, src in enumerate(fuzz_effects.one_by_one())]
expect("most single changes change something", sum(sum(real.values()) for _, real in single) > 70)
if lean:
    n = 0
    for src, real in tried[:4]:
        ps, _ = effects.proofs(src, soft=True)
        for f, why in effects.lean(ps.values()).items() if ps else ():
            n += 1
            expect(f"Lean does not accept the proof for {f}: {why}\n{src}", why is None)
    expect(f"{n} proofs are few", n > 20)
    src = f"{HEAD}@native\ndef f({P}) -> int:\n    xs[0] = n\n    return 0\n@native\ndef g({P}) -> int:\n    print(n)\n    return 0\n"
    ps, _ = effects.proofs(src, soft=True)
    for f in "f", "g":
        ps[f].why = []
        for ps[f].closed in True, False:
            expect(f"Lean accepts something wrong about {f}", effects.lean([ps[f]])[f])
        ps[f].old = {k: set() for k in ps[f].old}    # `everything is new`
        expect(f"Lean accepts a wrong claim about {f}", effects.lean([ps[f]])[f])

# ---- the table of what instructions do, against what happens; and wrong tables
T = effects.Translate
right = T.instruction


def without(what):
    """The table, if somebody had forgotten that this changes something"""
    def instruction(self, i):
        out = right(self, i)
        if what in (i.op, i.mode) or what == "in place" and exact.in_place(i):
            return [x for x in out if x[0] != "put"]
        return out
    return instruction


def but(op, other):
    def instruction(self, i):
        return other(self, i, right(self, i)) if i.op == op or i.mode == op else right(self, i)
    return instruction


def contradictions(programs=single):
    n = 0
    for src, real in programs:
        ps, diags = effects.proofs(src, soft=True)
        expect(f"not compiled: {[d for d in diags if d.severity == 'error'][:3]}", ps or programs is tried)
        n += sum(ch and not ps[f].why for f, ch in real.items()) if ps else 0
    return n


expect("a function that is said to have no side effect has one: tests/fuzz_effects.py", contradictions() + contradictions(tried) == 0)
new = lambda self, i, out: [("make", x[1], [], []) if x[0] in ("get", "move") else x for x in out]
WRONG = {**{x: without(x) for x in ("lset", "lsetlen", "fset", "eset", "in place", "pop", "sort", "reverse", "set_add", "nd_del_i", "dict_clear")},
         "what an object holds is new": but("fget", new), "what a list holds is new": but("lget", new), "a variable is new": but("load", new),
         "calls change nothing": but("call", lambda self, i, out: [("data", out[0][1])]), "a copy holds nothing": but("slice", lambda self, i, out: [("make", x[1], [], []) if x[0] == "make" else x for x in out])}
seen = set()
try:
    for what, T.instruction in WRONG.items():
        if contradictions():
            seen.add(what)
finally:
    T.instruction = right
# (what makes a list longer or shorter is seen at another instruction, too)
expect(f"wrong tables that are not noticed: {sorted(WRONG.keys() - seen)}", WRONG.keys() - seen <= {"lsetlen"})
known = exact.CHANGES | exact.RUNS | exact.QUIET | {"buf_get", "buf_put"}
expect("a runtime function that nobody has thought about may do anything", "new_thing" not in known)

# ---- @native(no_side_effect=True)
SRC = """from fastpy import native
%s
@native(no_side_effect=True)
def med(xs: list[int]) -> int:
    ys = %s
    ys.sort()
    return ys[len(ys) // 2] * 2**%d
v = [5, 1, 4]
try:
    print(med(v), v)
except TypeError as e:
    print(type(e).__name__, e)
"""
for head in "", "__fastpy_exact__ = True":
    for value, power, want in ("list(xs)", 40, "4398046511104 [5, 1, 4]"), ("xs", 40, "NotProved med: no_side_effect is not proved.*:6:.*'ys'"), *([("list(xs)", 70, f"{4 * 2**70} \\[5, 1, 4\\]")] if head else []):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "prog.py")
            with open(path, "w") as f:
                f.write(SRC % (head, value, power))
            out = subprocess.run([sys.executable, path], capture_output=True, text=True)
            expect(f"{head} {value} {power}: {out.stdout} {out.stderr[-300:]}", out.stdout.strip() == want or re.match(want, out.stdout))
print("test_effects:", ("all passed" if ok else "FAILED") + ("" if lean else " (without Lean)"))
sys.exit(not ok)
