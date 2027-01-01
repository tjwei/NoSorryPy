"""An annotation says list[P], but something else is in the list (or dict, field, tuple): in exact mode that is no error, but what Python does with it:
an object that has the same fields works, another one raises the error that Python raises, and what the function did before stays done, once."""
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
top = os.path.dirname(here)

HEAD = '''from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
@native
class P:
    n: int
    def __init__(self, n: int) -> None:
        self.n = n
    def get(self) -> int:
        return self.n + 1
    def __getitem__(self, i: int) -> int:
        self.n += 1
        return self.n + i
    def __add__(self, o: P) -> P:
        return P(self.n + o.n)
    def up(self) -> int:
        self.n += 2
        return self.n
    def half(self) -> float | None:
        return None if self.n > 7 else self.n / 2
    def __repr__(self) -> str:
        return "P" + str(self.n)
class Duck:
    def __init__(self, n):
        self.n = n
    def get(self):
        log.append(("get", self.n))
        return self.n
    def up(self):
        self.n *= 2
        return self.n
    def __repr__(self):
        return "D" + str(self.n)
class Q(P):
    def get(self):
        return -self.n
    def __getitem__(self, i):
        self.n += 1
        return i + 0.5 if self.n % 2 else "odd"
    def __add__(self, o):
        log.append("add")
        return Duck(o.n)
    def half(self):
        return 7 if self.n % 2 else "none"
@native
class H:
    p: P
    ps: list[P]
    def __init__(self, p: P, ps: list[P]) -> None:
        self.p = p
        self.ps = ps
    def __repr__(self) -> str:
        return "H"
def cut(a):
    while a:
        del a[-1]
        yield len(a)
X = [lambda: Duck(2), lambda: Duck(2.5), lambda: Duck("s"), lambda: 5, lambda: "txt", lambda: None, lambda: Q(4), lambda: [P(1)], lambda: P(3), lambda: P(8)]
def say(name, f, *a):
    log.clear()
    try:
        r = f(*a)
        print(name, type(r).__name__, r, a[:-1], log)
    except Exception as e:
        print(name, type(e).__name__, e, a[:-1], log)
log = []
'''

PIECES = ["k += a[0].n", "k += a[-1].get()", "for x in a: k += x.n", "for x in a: log.append(x.n)", "for x in a:\n        log.append(k)\n        k += x.get()", "k += a.pop().n", "k += a.pop(0).get()", "x = a.pop()\n    log.append(x.n)",
          "x = a[0]\n    a.append(x)\n    k += x.n", "for i, x in enumerate(a): k += i * x.n", "for x in reversed(a):\n        log.append(1)\n        k += x.n", "for x, y in zip(a, b):\n        log.append(x.n)\n        k += y.n",
          "k += d['a'].n", "for x in d.values(): k += x.n", "for s, x in d.items():\n        log.append(s)\n        k += x.get()", "x = d.pop('a')\n    k += x.n", "x = d.get('a')\n    if x is not None: k += x.n",
          "k += sum(x.n for x in a)", "k += max(x.n for x in a)", "k += len([x.n for x in a])", "c = [x for x in a if x.n > 1]\n    log.append(len(c))", "h = H(a[0], a)\n    log.append(5)\n    k += h.p.n", "k += h0.p.n", "k += h0.ps[0].n",
          "for r in e:\n        log.append(len(r))\n        for x in r: k += x.n", "k += e[0][0].get()", "for i, x in t:\n        log.append(i)\n        k += x.n", "i, x = t[0]\n    k += i + x.n", "log.append(k)", "a.append(P(k))",
          "log.append(a[0].get())", "k += h0.p.get() + a[0].n", "x, *y = a[0], 1\n    k += x.n", "b[0] = a[0]\n    k += b[0].n", "x = a.pop() if len(a) > 1 else a[0]\n    k += x.n", "for s in w:\n        log.append(len(s))", "k += len(w[0]) + ord(w[-1][0])",
          "for x, y in u:\n        log.append(k)\n        k += int(x * 2) + y", "log.append(u[0][0] > 1)", "if u[-1][1]: k += 1", "x, y = u.pop()\n    log.append(not y)\n    k += int(x)", "u.append((0.5, True))\n    k += int(u[0][0])",
          "for x, y in zip(a, b):\n        a[0] = y\n        k += x.n + y.n", "for i, (x, y) in enumerate(zip(a, b)):\n        log.append(i)\n        k += x.n * y.n", "for r, x in zip(e, reversed(b)):\n        log.append(len(r))\n        k += x.n",
          "for x, y in zip(a, cut(a)):\n        log.append(repr(x))\n        k += y", "for i, (p, (x, y)) in zip(w, [(1, q) for q in u]):\n        log.append(i)\n        k += p + y", "for x, (i, y) in zip(b, t):\n        b[0] = x\n        k += i + y.n",
          "for (i, x), y in zip(t, cut(t)):\n        log.append(repr(x))\n        k += i + y", "s = set([a[0]])\n    log.append(len(s))\n    for x in a: s.add(x)\n    k += len(s)",
          "k += len([x.up() for x in a])", "for y in [x.up() for x in a]:\n        k = k * 2 + y", "k += sum(x.up() for x in a if x.n)", "log.append([x.up() + i for i, x in t])", "log.append({s: x.up() for s, x in d.items()})", "log.append({x.up() for x in d.values()})",
          "log.append([x.up() - y.up() for x, y in zip(a, reversed(b))])", "log.append([x.up() for r in e for x in r])", "for x in a:\n        k += x[1]\n        log.append(x)", "k += a[0][2] + a[-1][k]", "p = a[0] + b[0]\n    log.append(p)\n    k += p.n",
          "for x in a:\n        h = x.half()\n        log.append(h is None)\n        if h is not None: k += int(h * 2)", "for x in a:\n        log.append(k)\n        h = o[0]\n        if h is not None and h > 1.0: k += int(h)", "for h in o:\n        log.append(1)\n        k += 0 if h is None else int(h + 1)"]


def program(r, many):
    fs, calls = [], []
    for j in range(many):
        body = [r.choice(PIECES) for _ in range(r.choice((1, 1, 2, 3)))]
        fs.append(f"@native\ndef f{j}(a: list[P], b: list[P], d: dict[str, P], e: list[list[P]], t: list[tuple[int, P]], w: list[str], u: list[tuple[float, bool]], o: list[float | None], h0: H, k: int) -> int:\n    " + "\n    ".join(body) + "\n    return k\n")
        for _ in range(7):
            x = lambda: f"X[{r.choice((8, 9, 8, 9, *range(10)))}]()"
            l = lambda: "[" + ", ".join(x() for _ in range(r.choice((1, 2, 3, 3)))) + "]"
            row = lambda: r.choice((l(), l(), l(), "5", "(P(1), P(2))"))
            w = r.choice(('["ab", "c"]', '["ab", "c"]', '["ab", 5]', '[b"xy"]', '[["a"], "b"]'))
            t = f"[({r.randrange(5)}, {x()}), {r.choice((f'(1, {x()})', f'({x()}, P(1))', '5', '(1, P(2), 3)'))}]"
            o = r.choice(("[1.5, None]", "[None, 2.0]", "[3, 2.5]", "['x', 1.0]", "[2.5, P(1)]", "[4.5]"))
            u = "[" + ", ".join(r.choice(("(2.5, True)", "(1.0, False)", "(1.5, False)", "(0.5, 1)", "('q', True)", "(1.5, None)", "(P(1), False)", "(1.5,)", "7")) for _ in range(r.choice((1, 2, 3)))) + "]"
            calls.append(f"h = H(P(1), [P(2)])\ntry:\n    h.p = {x()}\nexcept TypeError:\n    pass\ntry:\n    h.ps = {l()}\nexcept TypeError:\n    pass\n"
                         f"say('f{j}', f{j}, {l()}, {l()}, {{'a': {x()}, 'b': {x()}}}, [{row()}, {row()}], {t}, {w}, {u}, {o}, h, {r.randrange(9)})\n")
    r.shuffle(calls)
    return "".join(fs) + "".join(calls)


GONE = '''from __future__ import annotations
from fastpy import native
def gen(a, n):
    for i in range(n):
        a.clear()
        yield i
@native
def z(a: list[object], g: object) -> list[str]:
    r: list[str] = []
    for x, y in zip(a, g):
        r.append(str(x) + str(y))
    return r
@native
def y(a: list[list[int]], g: object) -> int:
    k = 0
    for x, y in zip(a, g):
        k += len(x)
    return k
for i in range(3):
    a = [[1, 2] for _ in range(4)]
    b = [str(j) * 40 for j in range(5)]
    print(y(a, gen(a, 3)), z(b, gen(b, 3)))
'''                                                  # what zip has got from a list goes away while it asks the generator


def run(d, name, src):
    p = os.path.join(d, name + ".py")
    with open(p, "w") as f:
        f.write(src)
    r = subprocess.run([sys.executable, "-X", "faulthandler", p], capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONPATH": top, "PYTHONMALLOC": "debug", "PYTHONHASHSEED": "0"})
    return r.returncode, r.stdout, r.stderr


END = '''
import sys
from fastpy import engine
u = engine.Unit.of(globals())
print(sum(i.name[0] == "f" for i in u.core.values()), sum(j.passed for j in u.fns.values() if hasattr(j, "passed")), file=sys.stderr)
'''


def main():
    n, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 10, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    calls = compiled = odd = 0
    with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(3) as pool:
        want = run(d, "gone", GONE.replace("@native", ""))
        assert want[0] == 0
        for k, src in enumerate((GONE, GONE.replace("def gen", "__fastpy_exact__ = True\ndef gen"))):
            got = run(d, f"gone{k}", src)
            assert got[:2] == want[:2], got[2][-1500:]
        def one(k):
            src = HEAD + program(random.Random(seed * 1000 + k), 10)
            # the field check of a native class is part of @native: the same in both
            want = run(d, f"p{k}", src.replace("@native\ndef", "def"))
            got = run(d, f"x{k}", src + END)
            assert want[0] == 0, want[2][-2000:]
            assert want[:2] == got[:2], (k, got[2][-1500:], [x for x in zip(want[1].splitlines(), got[1].splitlines()) if x[0] != x[1]][:3], src if len(sys.argv) > 3 else "")
            return want[1].count("\n"), int(got[2].splitlines()[-1].split()[0]), want[1].count("Error")
        for a, b, c in pool.map(one, range(n)):
            calls, compiled, odd = calls + a, compiled + b, odd + c
    print(f"{n} programs, {calls} calls ({odd} with an error of Python), {compiled} of {10 * n} functions compiled")
    assert compiled > 5 * n


if __name__ == "__main__":
    main()
