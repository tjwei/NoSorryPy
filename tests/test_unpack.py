"""a, *b, c = x: compared with Python, in both modes, for lists, tuples and objects of any type.   python tests/test_unpack.py [programs] [seed]"""
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEAD = '''from __future__ import annotations
import sys
from fastpy import native
@native
class P:
    n: int
    def __init__(self, n: int) -> None:
        self.n = n
    def __repr__(self) -> str:
        return f"P{self.n}"
class E:
    def __init__(self, n):
        self.n = n
    def __iter__(self):
        for i in range(self.n):
            log.append(i)
            yield i
        if self.n == 3:
            raise KeyError(3)
    def __repr__(self):
        return "E"
log = []
ran = [0, 0]
def mark():
    f = sys._getframe(1)
    ran[f.f_code.co_name[0] == 'f' and bool(f.f_locals)] += 1          # the frame of the function itself: Python runs it (that of machine code has no variables)
def show(x):
    return [show(v) for v in x] if isinstance(x, list) or type(x).__name__[:5] == "nlist" else tuple(map(show, x)) if type(x) is tuple else x
def say(f, *a):
    log.clear()
    try:
        r = show(f(*a))
    except Exception as e:
        r = type(e).__name__, str(e)
    print(f.__name__, r, show(a), log)
'''
ITEM = {"int": lambda r: str(r.choice((0, 1, 2, 7, 2**62, r.randrange(99)))), "float": lambda r: str(r.randrange(9) / 2), "P": lambda r: f"P({r.randrange(9)})", "str": lambda r: repr(r.choice(("", "a", "xyz"))),
        "list[int]": lambda r: str([r.randrange(9) for _ in range(r.randrange(3))])}
OTHER = "5", "None", "'abc'", "{1: 2, 3: 4}", "(1, 2, 3)", "[1, 'x', 2.5, None]", "E(2)", "E(3)", "E(4)", "{7}", "range(4)", "P(1)"


def program(r, many, exact):
    fs, calls = [], []
    for j in range(many):
        t = r.choice(tuple(ITEM))
        kind = r.choice(("list", "list", "tuple", "object"))
        n = r.randint(1, 4)
        k = r.randrange(n)
        if kind == "tuple":
            size = r.randint(n - 1, 5)
            parts = [t if k <= i < size - (n - 1 - k) else r.choice(tuple(ITEM)) for i in range(size)]
            if size == n - 1 or not parts:           # (nothing is left for the list)
                parts, size = parts + [t], size + 1
                parts = [t if k <= i < size - (n - 1 - k) else p for i, p in enumerate(parts)]
            ann = f"tuple[{', '.join(parts)}]"
            args = ["(" + "".join(ITEM[p](r) + ", " for p in parts) + ")" for _ in range(5)]
        elif kind == "list":
            ann = f"list[{t}]"
            args = ["[" + ", ".join(ITEM[t](r) for _ in range(r.randrange(6))) + "]" for _ in range(6)]
            if exact:
                args += [r.choice(OTHER) if r.random() < .5 else "[" + ", ".join(ITEM[r.choice(tuple(ITEM))](r) for _ in range(4)) + "]" for _ in range(3)]
        else:
            ann, args = "object", r.sample(OTHER, 7)
        names = [f"v{i}" for i in range(n)]
        left = ", ".join("*" + x if i == k else x for i, x in enumerate(names)) + "," * (n == 1)
        left = r.choice((left, f"[{left}]", f"({left})"))
        star = names[k]
        body = [f"{left} = a"]
        if t == "int" and kind != "object":
            body.append(r.choice((f"{star}.append(k)", f"for i in range(len({star})): {star}[i] *= k", f"{star} += [k, k + 1]", f"k += sum({star})", "pass")))
        if kind == "list" and r.random() < .4:
            body.append(r.choice(("a.append(a[0])", f"{star}.reverse()", f"{', '.join(['*a'] + ['w'] * (n - 1))}{',' * (n == 1)} = a\n    log.append(len(a))")))
        if r.random() < .3:
            body = [f"for z in range(2):\n        log.append(z)\n        {left} = a"] + body[1:]
        fs.append(f"@native\ndef f{j}(a: {ann}, k: int) -> object:\n    mark()\n    " + "\n    ".join(body) + "\n    " + "\n    ".join(f"log.append(str({x}))" for x in names) + "\n    return k\n")
        calls += [f"say(f{j}, {a}, {r.choice((0, 1, 3, 3, 2**61))})\n" for a in args]
    return "".join(fs) + "".join(calls)


END = '''
from fastpy import engine
from fastpy.core import units
print(len([i for i in engine.Unit.of(globals()).core.values() if i.name[0] == "f"]), *ran, units.why, file=sys.stderr)
'''


def run(d, name, src):
    p = os.path.join(d, name + ".py")
    with open(p, "w") as f:
        f.write(src)
    r = subprocess.run([sys.executable, "-W", "ignore", p], capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONPATH": top, "PYTHONMALLOC": "debug"})
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.splitlines(), r.stderr


# Python does the rest from `k = k * k + 1` on: what b is then goes to a compiled function that changes it
REST = '''@native
class Hold:
    x: list[int]
    def __init__(self, x: list[int]) -> None:
        self.x = x
@native
def more(x: list[int], n: int) -> None:
    x.append(n)
@native
def f0(a: list[int], k: int) -> int:
    log.append(k)
    if a:
        for i in range(a[0]):
            k = k * k + 1
            log.append(i)
    p, *b = a
    more(b, 7)
    more(a, 8)
    c = b
    h = Hold(b)
    b.append(4)
    log.append(len(h.x))
    *b, q = b
    more(c, 9)
    more(b, p)
    log.append(str(a) + str(b) + str(c))
    return k + q
say(f0, [1, 2, 3], 5)
say(f0, [9, 2, 3], 1)
say(f0, [9], 1)
say(f0, [], 1)
'''


# the other places where such a target may stand
PLACES = '''@native
def b1(a: list[tuple[int, int, int]]) -> int:
    t = 0
    for x, *r in a:
        r.append(x)
        t += len(r) * r[0]
    return t
@native
def b2(a: list[list[int]]) -> int:
    t = 0
    for i, (x, *r) in enumerate(a):
        t += i * x + sum(r)
    return t
@native
def b3(a: list[tuple[int, int, int]]) -> list[int]:
    return [x * r[1] for x, *r in a if r[0]]
@native
def b4(a: list[list[int]]) -> dict[int, int]:
    return {k: sum(v) for k, *v in a}
@native
def b5(a: tuple[int, tuple[int, int, int]]) -> int:
    x, (y, *z) = a
    return x + y + z[1]
@native
def b6(a: list[int]) -> int:
    b = x, *r = a
    c = y, *s = r
    b.append(4)
    return x + y + len(r) + len(s) + len(c)
@native
def b7(a: dict[int, list[int]]) -> int:
    t = 0
    for k, (x, *r) in a.items():
        t += k * x + len(r)
    return t
@native
def b8(a: list[list[int]], b: list[int]) -> int:
    t = 0
    for (x, *r), y in zip(a, b):
        t += x * y + len(r)
        r.append(t)
    return t
@native
def b9(a: object) -> object:
    out = []
    for x, *r in a:
        out.append((r, x))
    return out, [r for *r, x in a]
T = [(1, 2, 3), (4, 0, 6), (2**40, 2**40, 5)]
say(b1, T); say(b3, T); say(b1, []); say(b9, T); say(b9, [(1,), ()]); say(b9, ["ab", {1: 2}, 5])
for L in [[1, 2, 3], [4]], [[1], []], [[2**62, 2**62, 2**62]], []:
    say(b2, L); say(b4, L); say(b8, L, [2, 3]); say(b8, L, [5]); say(b7, dict(enumerate(L, 1)))
say(b5, (1, (2, 3, 4))); say(b6, [1, 2, 3]); say(b6, [1]); say(b6, [])
'''
COUNT = '''
import sys
from fastpy.core.resume import Resume
taken = [0]
def call(self, box, old=Resume.start):
    taken[0] += 1
    return old(self, box)
Resume.start = call
'''


def main():
    n, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 10, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    done, native, calls, large = {False: 0, True: 0}, {False: 0, True: 0}, 0, 0
    with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(3) as pool:
        want, _ = run(d, "rest", (HEAD + REST).replace("@native\n", ""))
        got, err = run(d, "restx", "from __future__ import annotations\n__fastpy_exact__ = True\n" + COUNT + HEAD.partition("\n")[2] + REST + "print(taken[0], file=sys.stderr)" + END)
        assert "\n3\n" in "\n" + err, err         # (it did happen; the third time to say what is wrong with an empty list)
        assert want == got and err.splitlines()[-1][0] == "1", [x for x in zip(want, got) if x[0] != x[1]]

        want, _ = run(d, "places", (HEAD + PLACES).replace("@native\n", ""))
        for exact in "", "__fastpy_exact__ = True\n":
            got, err = run(d, "places1" if exact else "places0", "from __future__ import annotations\n" + exact + HEAD.partition("\n")[2] + PLACES + END.replace('"f"', '"b"'))
            bad = [x for x in zip(want, got) if x[0] != x[1] and not (not exact and "ValueError" in x[0] and "ValueError" in x[1])]
            assert len(want) == len(got) and not bad and err.splitlines()[-1].split()[0] == "9", (bad, err)

        def one(a):
            k, exact = a
            src = program(random.Random(seed * 1000 + k), 12, exact)
            want, _ = run(d, f"p{k}{exact}", (HEAD + src).replace("@native\n", ""))
            got, err = run(d, f"x{k}{exact}", ("__fastpy_exact__ = True\n" if exact else "").join(("from __future__ import annotations\n", HEAD.partition("\n")[2])) + src + END)
            assert len(want) == len(got)
            over = 0
            for x, y in zip(want, got):
                if x != y and not exact and ("OverflowError" in y or "ValueError" in x and "ValueError" in y):       # (the default mode; its message has no number)
                    over += 1
                else:
                    assert x == y, (k, exact, x, y, src[src.index(f"def {x.split()[0]}("):][:400])
            return exact, len(want), [*map(int, err.splitlines()[-1].split()[:3])], over
        for exact, c, m, o in pool.map(one, [(k, e) for k in range(n) for e in (False, True)]):
            calls, large = calls + c, large + o
            done[exact] += m[0]
            native[exact] += m[1]
    print(f"test_unpack: {calls} calls equal ({large} with an error of the default mode); of {12 * n} functions compiled: {done[False]}, exact {done[True]}; calls that machine code answered: {native[False]}, exact {native[True]}")
    assert min(done.values()) > 6 * n and min(native.values()) > 25 * n


if __name__ == "__main__":
    main()
