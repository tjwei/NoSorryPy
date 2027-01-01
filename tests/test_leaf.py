"""x[f(i)] where f changes nothing: compiled code holds no reference to x meanwhile (Lower.over).  Here f is replaced while the program runs, by functions that
throw x away and use its memory again: the answers have to be Python's.

python tests/test_leaf.py"""
import ast
import os
import subprocess
import sys
import tempfile
import types
import warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.simplefilter("ignore", RuntimeWarning)    # (lists that Python code gives to native fields are copied)
SRC = '''
class A:
    data: list[int]
    names: list[str]
    table: dict[int, str]
    n: int
    def __init__(self, n: int) -> None:
        self.data = [i * 7 for i in range(n)]
        self.names = ["n" + str(i) for i in range(n)]
        self.table = {i: "t" + str(i) for i in range(n)}
        self.n = n
    def at(self, i: int) -> int:
        if 0 <= i < self.n:
            return self.n - 1 - i
        raise IndexError(i)
    def total(self, i: int) -> int:
        s = 0
        for k in range(i % 5):
            s += k
        return s % self.n
    def writes(self, i: int) -> int:
        self.data = [i, i + 1, i + 2, i + 3]
        return i % 4
    def get(self, i: int) -> int:
        return self.data[self.at(i)] + self.data[self.total(i)]
    def name(self, i: int) -> str:
        return self.names[self.at(i)] + self.table[self.at(i)]
    def put(self, i: int, v: int) -> None:
        self.data[self.at(i)] = v
        self.names[self.at(i)] = str(v)
    def odd(self, i: int) -> int:
        return self.data[self.writes(i)]

def place(i: int) -> int:
    return i // 2

def run(a: A, k: int, m: int) -> list[object]:
    out: list[object] = []
    for i in range(m):
        if i == k:
            change(a)
        out.append(a.get(i))
        out.append(a.name(i))
        a.put(i, i * 100)
        out.append(a.data[place(i)])
        out.append(a.names[place(i)])
        out.append(a.data[place(i) + a.at(i) - a.at(i)])
        out.append([look(a, i == k + 1), a.data[a.at(i)], a.data[place(i)], a.data[a.total(i)] + a.data[a.at(i)]])
        out.append((look(a, i == k + 2), a.names[a.at(i)], a.table[a.at(i)] + a.names[place(i)]))
    return out

def inside(a: A, m: int) -> list[object]:
    """In the middle of a comprehension Python cannot take over"""
    out: list[object] = []
    out.append([look(a, i == 1) + a.data[a.at(i)] for i in range(m)])
    out.append([a.data[a.at(i)] + a.data[place(i)] + a.data[a.total(i)] for i in range(m)])
    return out

def texts(a: A, m: int) -> list[str]:
    return [str(look(a, i == 1)) + a.names[a.at(i)] + a.table[a.at(i)] + a.names[place(i)] for i in range(m)]

def last(a: A, m: int) -> int:
    s = 0
    for i in range(m):
        s = s * 31 % 1000003 + a.odd(i) + a.data[a.writes(i)]
    return s
'''


LAST = '''
HOOK = []
def change(a):
    HOOK[0](a)
def look(a, now):
    if now:
        HOOK[0](a)
    return 0
'''


def drop(a, log):
    """What a holds goes away, and other lists come to where it was"""
    log.append(1)
    a.data, a.names, a.table = [5] * 9, ["new"] * 9, {i: "new" for i in range(9)}
    return [[-1] * 9 for _ in range(30)], [["bad"] * 9 for _ in range(30)]


def one(way, what, name):
    """In a process of its own: once a method was replaced, less is taken for granted about all with that name"""
    from fastpy.core import driver
    build, places, log, now = driver.build, [0], [], []

    def watched(*a, **kw):
        r = build(*a, **kw)
        places[0] = max(places[0], sum(x.startswith("$kept") for f in (r[0] or {}).values() for x in f.locals))
        return r
    driver.build = watched
    with tempfile.TemporaryDirectory() as d:
        m = sys.modules["l"] = types.ModuleType("l")
        m.__file__ = os.path.join(d, "l.py")
        src = f"from __future__ import annotations\nfrom fastpy import native\n__fastpy_exact__ = {way == 'exact'}\n" + (SRC if way == "python" else SRC.replace("\ndef ", "\n@native\ndef ").replace("\nclass ", "\n@native\nclass ")) + LAST
        with open(m.__file__, "w") as f:
            f.write(src)
        exec(compile(src, m.__file__, "exec"), m.__dict__)
        A = m.A

        def change(a):
            if what in ("at", "both"):
                A.at = lambda self, i: (drop(self, log), i % 4)[1]
            if what in ("total", "both"):
                A.total = lambda self, i: (drop(self, log), 1)[1]
            if what == "place":
                m.place = lambda i: (drop(now[0], log), i // 3)[1]
        m.HOOK[:] = [change]
        now[:] = [A(9)]
        out = [m.last(A(9), 20), getattr(m, name[0])(now[0], *name[1:], 8), now[0].data, now[0].names]
        print(repr((repr(out), len(log), places[0])))


def main():
    from concurrent.futures import ThreadPoolExecutor
    jobs = [(way, what, name) for what in ("at", "total", "place", "both", "nothing") for name in (("inside",), ("texts",), ("run", 3), ("run", -1), ("run", -2)) for way in ("python", "default", "exact")]

    def run(j):
        p = subprocess.run([sys.executable, __file__, repr(j)], capture_output=True, text=True, env={**os.environ, "PYTHONMALLOC": "debug"})      # memory that was given back is overwritten
        return ast.literal_eval(p.stdout) if not p.returncode else (f"it ended with {p.returncode}: {p.stderr[-300:]}", 0, 0)
    with ThreadPoolExecutor(4) as pool:
        got = dict(zip(jobs, pool.map(run, jobs)))
    bad = ran = 0
    for (way, what, name), (r, n, _) in got.items():
        ran += n
        if (r, n) != got["python", what, name][:2]:
            bad += 1
            print(f"FAILED {way} {what} {name}\n  python {got['python', what, name][0][:400]}\n  here   {r[:400]}")
    places = {way: max(p for (w, _, _), (_, _, p) in got.items() if w == way) for way in ("default", "exact")}
    if places["default"] < 4:                        # (in exact mode Python takes over instead)
        bad += 1
        print("FAILED: what is tested here is hardly used")
    print(f"test_leaf: {'FAILED' if bad else 'all passed'} ({ran} calls of the other functions, places without a reference: {places})")
    return bad


if __name__ == "__main__":
    sys.exit(bool(one(*ast.literal_eval(sys.argv[1])) if sys.argv[1:] else main()))
