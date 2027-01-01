"""`thread_safe`: what is proved, what is not and why, and that Lean accepts the proofs (and no wrong ones).  python tests/test_threads.py [--no-lean]"""
import subprocess
import sys

from fastpy import native
from fastpy.engine import NotProved
from fastpy.theorems import claims, threads

failed = 0


def expect(what, good):
    global failed
    if not good:
        failed += 1
        print("FAILED:", what)


SRC = '''from fastpy import native
total: int = 0
@native
class Acc:
    n: int
    seen: list[int]
    def __init__(self, n: int) -> None:
        self.n = 0
        self.seen = [0] * n
    def add(self, x: int) -> None:
        self.n += x
        self.seen[x % len(self.seen)] += 1
@native
class Loud:
    n: int
    def __del__(self) -> None:
        print("gone")
@native
class Link:
    n: int
    next: "Link | None"
@native
def numbers(n: int) -> int:
    return sum(i * i for i in range(n))
@native
def objects(n: int) -> int:
    a = Acc(8)
    for i in range(n):
        a.add(i)
    return a.n + a.seen[0]
@native
def nested(n: int) -> int:
    m = [[0] * n for _ in range(n)]
    m.append(m[0])
    return len(m)
@native
def recursive(n: int) -> int:
    xs = [n]
    return xs[0] + recursive(n - 1) if n else 0
@native
def takes(xs: list[int]) -> int:
    return len(xs)
@native
def through(n: int) -> int:
    return takes([n] * 3)
@native
def gives(n: int) -> list[int]:
    return [n]
@native
def prints(n: int) -> int:
    print(n)
    return n
@native
def module(n: int) -> int:
    global total
    total += n
    return total
@native
def loud(n: int) -> int:
    x = Loud(n)
    return x.n
@native
def link(n: int) -> int:
    return Link(n, None).n
@native
def deep(n: int) -> int:
    return prints(n) + 1
@native
def text(n: int) -> int:
    return len(str(n))
'''
WANT = {"numbers": None, "objects": None, "nested": None, "recursive": None, "through": None, "takes": "from outside", "gives": "gives back an object", "prints": "", "module": "variable of the module",
        "loud": "__del__", "link": "", "deep": "(in 'prints')", "text": "a string"}
p = claims.read(SRC, "x.py")
good = []
for f, want in WANT.items():
    a = p.ask("thread_safe", f)
    expect(f"{f}: {a}", a.proved if want is None else not a.proved and any(want in w for _, w in a.why))
    good += [a] if a.proved else []


class Lie(threads.Proof):
    def __init__(self, access, puts):
        self.name, self.access, self.puts, self.why = "lie", access, puts, []


if "--no-lean" not in sys.argv:
    claims.lean(good)
    expect(f"Lean: {[(a.where, a.lean) for a in good]}", all(a.lean == "accepted" for a in good))
    for access, puts in (([(True, "fixed")], []), ([(False, "common")], []), ([(True, "common")], []), ([], [("common", "own")]), ([], [("fixed", "own")])):
        a = claims.Answer("thread_safe", "lie", proof=Lie(access, puts))
        claims.lean([a])
        expect(f"Lean refuses {access} {puts}: {a.lean}", a.lean != "accepted")


# asked for in a program
@native(thread_safe=True)
def asked(n: int) -> int:
    xs = [0] * 4
    for i in range(n):
        xs[i % 4] += i
    return xs[1]


expect("@native(thread_safe=True)", asked(10) == 15)
r = subprocess.run([sys.executable, "-c", "from fastpy import native\n@native(thread_safe=True)\ndef f(xs: list[int]) -> int:\n    return len(xs)\nprint(f([1]))\n"], capture_output=True, text=True)
expect(f"refused: {r.stdout} {r.stderr[-200:]}", not r.stdout and "NotProved" in r.stderr and "from outside" in r.stderr)
r = subprocess.run([sys.executable, "-m", "fastpy.core", "check", "--mode", "thread_safe", "--only", "asked", __file__], capture_output=True, text=True)
expect(f"on the command line: {r.stdout}{r.stderr[-200:]}", "asked: thread_safe is proved" in r.stdout)
print("test_threads:", "failed" if failed else "ok")
sys.exit(failed > 0)
