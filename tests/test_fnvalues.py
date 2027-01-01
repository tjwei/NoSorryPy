"""Functions as values in compiled code (Callable[[...], ...]), and what infer proposes for them.  python tests/test_fnvalues.py"""
import subprocess
import sys
import tempfile

SRC = '''from __future__ import annotations
import sys
from fastpy import native
@native
def sq(x: int) -> int: return x * x
@native
def neg(x: int) -> int: return -x
@native
def twice(f: Callable[[int], int], x: int) -> int:
    return f(f(x))
@native
def table(f: Callable[[int], int], n: int) -> list[int]:
    return [f(i) for i in range(n)]
@native
def join(f: Callable[[tuple[int, list[str]]], str], xs: list[str]) -> str:
    s = ""
    for i in range(len(xs)): s += f((i, xs))
    return s
@native
def item(p: tuple[int, list[str]]) -> str:
    i, xs = p
    return xs[i] * (i + 1)
@native
def pick(c: bool, n: int) -> int:
    return twice(sq, n) if c else twice(neg, n)
def out(x): return x + 100
def fails(x): return 1 // 0
print(twice(sq, 3), twice(neg, 3), table(sq, 4), pick(True, 3), pick(False, 3), twice(out, 1), twice(lambda x: x * 3, 2), twice(abs, -4))
print(join(item, ["a", "b", "c"]), join(lambda p: p[1][p[0]], ["a", "b"]))
for g in (fails, 5):
    try: print(twice(g, 3))
    except Exception as e: print(type(e).__name__)
r = sys.getrefcount(out), sys.getrefcount(sq)
for _ in range(100): twice(out, 3); pick(True, 2); join(item, ["x"])
print((sys.getrefcount(out), sys.getrefcount(sq)) == r)
setattr(sys.modules[__name__], "sq", lambda x: 0)
print(pick(True, 3))
'''


def run(src, mode="native"):
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write(src)
        f.flush()
        p = subprocess.run([sys.executable, f.name], capture_output=True, text=True, env={**__import__("os").environ, "FASTPY_MODE": mode})
        return p.stdout + "\n".join(p.stderr.splitlines()[-2:])


a, b = run(SRC), run(SRC, "off")
ok = a == b
if not ok:
    print("compiled:\n" + a + "\nPython:\n" + b)
c = run(SRC.split("def out")[0] + "print(pick(True, 2))\nfrom fastpy.core import units\nprint(units.stats['functions'], units.why)")
if c != "16\n7 {}\n":
    ok = False
    print("not all compiled:", c)
from fastpy.core.infer import propose  # noqa: E402

out, r, _ = propose("def a(x):\n    return x + 1\ndef b(x):\n    return x * 2\ndef go(f, n):\n    return f(n)\nprint(go(a, 1), go(b, 5))\n")
if sorted(r["compiled"]) != ["a", "b", "go"] or run(out) != "2 10\n":
    ok = False
    print("infer:", r["why"], run(out))
print("test_fnvalues:", "all passed" if ok else "FAILED")
sys.exit(not ok)
