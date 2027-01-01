"""Premises: @native(assume="..."), asserts at the beginning, --assume; contradictory, consistent or unknown.  python tests/test_premises.py"""
import ast
import os
import subprocess
import sys
import textwrap

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from fastpy import NotProved  # noqa: E402
from fastpy.core import driver  # noqa: E402
from fastpy.theorems import claims  # noqa: E402

SCRATCH = os.environ.get("TMPDIR") or "/tmp"
count = 0


def load(text, exact=False, name=[0]):
    name[0] += 1
    path = os.path.join(SCRATCH, f"premises_{os.getpid()}_{name[0]}.py")
    text = "from fastpy import native\n" + ("__fastpy_exact__ = True\n" if exact else "") + textwrap.dedent(text) + "\n@native\ndef own(n: int, k: int) -> list[int]:\n    return [k] * n\n"
    with open(path, "w") as f:
        f.write(text)
    g = {"__name__": f"premises{name[0]}", "__file__": path}
    sys.modules[g["__name__"]] = type(sys)(g["__name__"])
    exec(compile(text, path, "exec"), g)
    return g


def lst(g, *xs):
    r = g["own"](len(xs), 0)
    for k, x in enumerate(xs):
        r[k] = x
    return r


def same(got, want, what=""):
    global count
    count += 1
    assert got == want, f"{what}: {got!r} instead of {want!r}"


def raises(kind, f, *a, has=""):
    global count
    count += 1
    try:
        r = f(*a)
    except kind as e:
        assert has in str(e), f"{e} without {has!r}"
        return
    assert False, f"{r!r} instead of {kind.__name__}"


def checks(text, name):
    """How many tests for overflow and for indices are left in the part where the premise holds, and in the other part?"""
    funcs, diags, _ = driver.build("from fastpy import native\n" + textwrap.dedent(text))
    assert funcs, list(map(str, diags))
    f = funcs[name]
    at = {id(b) for b, _ in f.given}
    good = bad = 0
    for b in f.blocks:
        if b.name.endswith("_f") or id(b) not in f.dom:
            continue
        n = sum(i.op in ("iadd", "isub", "imul") and i.mode == "trap" or i.op == "index" for i in b.ins)
        if at & f.dom[id(b)]:
            good += n
        else:
            bad += n
    return good, bad


def test_the_answer_stays_right():
    for exact in (False, True):
        g = load('''
            @native(assume="n <= 1000 and 0 <= n and -10 <= k <= 10")
            def f(n: int, k: int) -> int:
                """text"""
                s = 0
                for i in range(n):
                    s += i * k
                return s

            @native(assume="n + m <= 60")
            def add(n: int, m: int) -> int:
                return n

            @native(assume="n * m <= 60 and n * n * n < 10 ** 30 and n < 2 ** 70")
            def mul(n: int, m: int) -> int:
                return m
            ''', exact)
        same([g["f"](n, k) for n, k in ((0, 3), (1000, 10), (1001, 11), (-4, 1), (5000, -100))], [0, 4995000, 5505500, 0, -1249750000])
        same(g["f"].__doc__, "text")
        same([g["add"](n, m) for n, m in ((1, 2), (2**62, 2**62), (-2**63, -5), (2**63 - 1, 2**63 - 1))], [1, 2**62, -2**63, 2**63 - 1], "a premise never raises OverflowError")
        same([g["mul"](n, m) for n, m in ((1, 2), (2**62, 4), (-2**63, -5), (2**63 - 1, 2**63 - 1))], [2, 4, -5, 2**63 - 1])


def test_writing_items_changes_no_length():
    text = """
        @native(assume="%s")
        def f(xs: list[int], out: list[int]) -> int:
            for x in xs:
                %s
            return len(xs)
        """
    p = "all(0 <= x < len(out) for x in xs)"
    same(checks(text % (p, "out[x] = 1"), "f")[0], 0, "out is as long as before")
    same(checks(text % (p + " and all(x < 2 * len(xs) for x in xs) and all(x < len(xs) for x in xs)", "out[x] = 1"), "f")[0], 0, "less than two lengths")
    same(checks(text % ("all(0 <= x < len(xs) for x in xs) and " + p, "out[x] = 1"), "f")[0], 0)
    same(checks(text % (p, "out[x] = 1; out.pop()"), "f")[0] > 0, True, "out gets shorter")
    same(checks(text % (p, "out[x] = 1; xs[0] = 5"), "f")[0] > 0, True, "xs has other items")
    for exact in (False, True):
        f = load(text % (p, "out[x] = 7"), exact)
        out = lst(f, 0, 0, 0)
        same((f["f"](lst(f, 2, 0, 2), out), list(out)), (3, [7, 0, 7]))
        raises(IndexError, f["f"], lst(f, 0, 3), out)
        xs = lst(f, 1, 2, 0)
        raises(IndexError, f["f"], xs, xs)           # the same list twice: 1, then 7
        same(list(xs), [1, 7, 0])


def test_tests_that_are_left_out():
    text = '''
        @native(%s)
        def f(xs: list[int], ys: list[int]) -> int:
            %s
            s = 0
            for x in xs:
                s += ys[x]
            return s
        '''
    p = "all(0 <= x < len(ys) for x in xs) and all(-1000 <= y <= 1000 for y in ys) and len(xs) <= 10 ** 9"
    same(checks(text % (f'assume="{p}"', "pass"), "f"), (0, 2))
    same(checks((text % ("", " and ".join(p.split(" and ")))).replace("@native()", "@native").replace("all(0", "assert all(0", 1), "f"), (0, 0))
    same(checks(text % ('assume="all(x < len(ys) for x in xs)"', "pass"), "f")[0], 2, "a negative index still has to be tested")
    same(checks(text % ('assume="all(0 <= x <= len(ys) for x in xs)"', "pass"), "f")[0], 2, "one too many")
    same(checks('''
        @native(assume="0 <= n <= 10 ** 6")
        def f(n: int) -> int:
            s = 0
            for i in range(n):
                s += i * i
            return s
        ''', "f"), (0, 2))


def test_lists_that_change():
    for exact in (False, True):
        g = load('''
            @native
            def put(a: list[int], k: int) -> int:
                a[0] = k
                return 0

            @native(assume="all(0 <= x < len(ys) for x in xs)")
            def call(xs: list[int], ys: list[int]) -> int:
                put(xs, 5000000)
                return ys[xs[0]]

            @native
            def twice(xs: list[int], ys: list[int], zs: list[int]) -> int:
                assert all(0 <= x < len(ys) for x in xs)
                zs[0] = 5000000
                return ys[xs[0]]

            @native(assume="all(0 <= x < len(ys) for x in xs)")
            def twice2(xs: list[int], ys: list[int], zs: list[int]) -> int:
                zs[0] = 5000000
                return ys[xs[0]]

            @native(assume="all(0 <= x < len(ys) for x in xs)")
            def shorter(xs: list[int], ys: list[int], zs: list[int]) -> int:
                zs.clear()
                return ys[xs[0]]

            @native(assume="all(0 <= x < len(ys) for x in xs)")
            def before(n: int, xs: list[int], ys: list[int]) -> int:
                s = 0
                for i in range(len(xs)):
                    s += ys[n]
                    n = xs[i]
                return s

            @native(assume="all(0 <= x < len(ys) for x in xs)")
            def gone(xs: list[int], ys: list[int]) -> int:
                ys.clear()
                return ys[xs[0]]

            @native(assume="all(0 <= x < len(ys) for x in xs)")
            def other(xs: list[int], ys: list[int]) -> int:
                xs = [5000000 + x for x in xs]
                return ys[xs[0]]
            ''', exact)
        L = lambda *x: lst(g, *x)
        raises(IndexError, g["call"], L(1, 2), L(1, 2, 3))
        for f in ("twice", "twice2"):
            xs = L(1, 2)
            raises(IndexError, g[f], xs, L(1, 2, 3), xs)
            same(g[f](L(1, 2), L(1, 2, 3), L(0)), 2)
        ys = L(1, 2, 3)
        raises(IndexError, g["shorter"], L(1, 2), ys, ys)
        same(g["shorter"](L(1, 2), L(1, 2, 3), L(0)), 2)
        raises(IndexError, g["other"], L(1, 2), L(1, 2, 3))
        raises(IndexError, g["gone"], L(1, 2), L(1, 2, 3))
        raises(IndexError, g["before"], 5000000, L(1, 2), L(1, 2, 3))
        same(g["before"](0, L(1, 2), L(1, 2, 3)), 3)


def test_contradictions_are_reported():
    g = load('''
        @native(assume="n > 20")
        def f(n: int) -> int:
            assert n <= 10
            return n
        ''')
    raises(NotProved, g["f"], 3, has="these premises contradict each other: `n > 20`, `n <= 10`")
    raises(NotProved, load('''
        @native(assume="k > 20")
        def f(n: int) -> int:
            return n
        ''')["f"], 3, has="`k` is no int parameter")
    raises(NotProved, load('''
        @native(assume="n * m == 1000003 and n > 1 and m > 1", consistent=True)
        def f(n: int, m: int) -> int:
            return n
        ''')["f"], 3, 4, has="it is not known whether")
    same(load('''
        @native(assume="n * m == 91 and n > 1 and m > 1", consistent=True)
        def f(n: int, m: int) -> int:
            return n
        ''')["f"](3, 4), 3)
    g = load('''
        @native
        def f(n: int) -> int:
            assert n > 3
            assert n < 2
            return n
        ''')
    raises(AssertionError, g["f"], 1)                # what Python does; `check` reports it


PROGRAM = '''
def f(n: int) -> int:
    assert n > 3
    assert n < 2
    return n

def g(n: int, xs: list[int]) -> int:
    assert 0 <= n < len(xs)
    return xs[n]

def h(n: int, m: int) -> int:
    assert n * m == 1000003
    assert n > 1 and m > 1
    return n

def i(n: int) -> int:
    return n

def j(s: str) -> str:
    assert s.isdigit()
    return s
'''


def test_three_answers():
    p = claims.read(PROGRAM)
    a = {f: p.ask("consistent", f) for f in "fghij"}
    same([a[f].verdict for f in "fghij"], ["refuted", "proved", "not proved", "proved", "not proved"])
    same(a["f"].why, [(4, "these premises contradict each other: `n > 3`, `n < 2`")])
    assert "for example n = " in str(a["g"]), a["g"]
    same([line for line, _ in a["h"].why], [12])
    same([line for line, _ in a["j"].why], [20])
    if subprocess.run(["sh", "-c", "command -v lean"], capture_output=True).returncode == 0:
        claims.lean(list(a.values()))
        same([a[f].lean for f in "fgh"], ["accepted", "accepted", None])


def test_command_line():
    path = os.path.join(SCRATCH, f"premises_{os.getpid()}.py")
    with open(path, "w") as f:
        f.write(PROGRAM)

    def run(*a):
        q = subprocess.run([sys.executable, "-m", "fastpy.core", "check", path, *a], capture_output=True, text=True, cwd=ROOT)
        return q.returncode, q.stdout + q.stderr
    code, out = run()
    same(code, 1)
    assert ":4:1: error[contradiction]" in out and ":12:1: warning[premise]" in out, out
    code, out = run("--assume", "i: n > 5 and n < 3")
    assert "error[contradiction]: 'i'" in out, out
    code, out = run("--assume", "zz: n > 5")
    assert code == 2 and "there is no function zz" in out, out
    code, out = run("--mode", "consistent", "--only", "g")
    assert "g: consistent is proved: for example" in out, out
    os.unlink(path)


def test_error_before_a_try():
    """The way out after an exception belongs to no copy of the body, also when only the second one has a `try`"""
    path = os.path.join(SCRATCH, f"premises_{os.getpid()}_t.py")
    with open(path, "w") as f:
        f.write('from fastpy import native\n@native\ndef f(n: int, xs: list[int]) -> int:\n    assert n < 100\n    assert n > 3\n    try:\n        return xs[n]\n    except IndexError:\n        return -1\n'
                'print(f(5, [1]))\ntry:\n    f(1, [1])\nexcept AssertionError as e:\n    import traceback\n    print(traceback.extract_tb(e.__traceback__)[-1].lineno, repr(e))\n')
    q = subprocess.run([sys.executable, path], capture_output=True, text=True, timeout=30, env={**os.environ, "FASTPY_CHECK_RANGES": "1", "PYTHONPATH": os.pathsep.join([ROOT, *filter(None, [os.environ.get("PYTHONPATH")])])})
    same(q.stdout, "-1\n5 AssertionError()\n", q.stderr)
    os.unlink(path)


def test_other_modes():
    path = os.path.join(SCRATCH, f"premises_{os.getpid()}_m.py")
    with open(path, "w") as f:
        f.write('from fastpy import native\n@native(assume="0 <= n < 100", consistent=True)\ndef f(n: int) -> int:\n    s = 0\n    for i in range(n):\n        s += i\n    return s\nprint(f(10), f(1000))\n')
    for more in ({"FASTPY_MODE": "off"}, {"FASTPY_MODE": "native"}, {"FASTPY_ASSUME": "f: n != 3"}, {"FASTPY_CHECK_RANGES": "1"}):
        q = subprocess.run([sys.executable, path], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": os.pathsep.join([ROOT, *filter(None, [os.environ.get("PYTHONPATH")])]), **more})
        same(q.stdout, "45 499500\n", f"{more} {q.stderr}")
    q = subprocess.run([sys.executable, path], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": os.pathsep.join([ROOT, *filter(None, [os.environ.get("PYTHONPATH")])]), "FASTPY_ASSUME": "f: n > 200"})
    assert "NotProved" in q.stderr and "contradict" in q.stderr, q.stderr
    os.unlink(path)


if __name__ == "__main__":
    failed = 0
    for name, f in list(globals().items()):
        if name.startswith("test_") and (not sys.argv[1:] or name in sys.argv[1:]):
            try:
                f()
                print("ok  ", name)
            except Exception as e:
                failed += 1
                import traceback
                traceback.print_exc()
                print("FAIL", name, type(e).__name__)
    for x in os.listdir(SCRATCH):
        if x.startswith(f"premises_{os.getpid()}_"):
            os.unlink(os.path.join(SCRATCH, x))
    print(f"{count} checks, {failed} failed")
    sys.exit(failed > 0)
