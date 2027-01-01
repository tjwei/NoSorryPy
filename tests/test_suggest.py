"""Premises that the compiler finds by itself (fastpy/core/suggest.py).  python tests/test_suggest.py"""
import ast
import os
import subprocess
import sys
import tempfile
import textwrap

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from fastpy.core import suggest  # noqa: E402

count = 0
ENV = {**os.environ, "PYTHONPATH": os.pathsep.join([os.path.abspath(ROOT), os.environ.get("PYTHONPATH", "")])}


def same(got, want, what=""):
    global count
    count += 1
    assert got == want, f"{what}: {got!r} instead of {want!r}"


def file(d, body, name="prog.py"):
    path = os.path.join(d, name)
    with open(path, "w") as f:
        f.write(textwrap.dedent(body).lstrip())
    return path


def ask(body, *argv, **kw):
    """-> {function: Result}, how the program ended"""
    with tempfile.TemporaryDirectory() as d:
        results, how = suggest.suggest(file(d, body), argv, budget=.3, **kw)
        return {r.name: r for r in results}, how


KERNELS = '''
    from fastpy import native
    EXACT
    M = 1000

    @native
    def total(n: int, k: int) -> int:
        s = 0
        for i in range(n):
            s += i * k
        return s

    @native
    def squares(xs: list[int]) -> int:
        """the sum of the squares"""
        s = 0
        for x in xs:
            s += x * x
        return s

    @native(known_types=True)
    def rounds(xs: list[int], ys: list[int]) -> int:
        s = 0
        for r in range(20):
            for x in xs:
                s += ys[x]
        return s

    @native
    def count(xs: list[int], out: list[int]) -> int:
        for x in xs:
            out[x] += 1
        return len(xs)

    @native
    def easy(x: float, n: int) -> float:
        return x * M

    if __name__ == "__main__":
        import sys
        N = int(sys.argv[1])
        xs = [i * 7919 % M for i in range(N)]
        print(total(N, 3), squares(xs), rounds(xs, [5] * M), count(xs, [0] * M), easy(2.0, 1))
    '''


def test_kernels():
    for exact in ("", "__fastpy_exact__ = True"):
        r, how = ask(KERNELS.replace("EXACT", exact), "5000")
        same(how, "ended")
        same({n for n in r if r[n].premise} >= {"total", "squares"}, True, f"{exact}: {[str(x) for x in r.values()]}")
        assert r["total"].gain > 3 and r["squares"].gain > 1.5, [str(x) for x in r.values()]
        same("k <= " in r["total"].premise and "n <= " in r["total"].premise, True, r["total"].premise)
        same("for" in r["squares"].premise and "x" in r["squares"].premise, True, r["squares"].premise)
        same(r["easy"].premise, None)
        same(r["easy"].why, "no premise that held changes the code")
        for x in r.values():
            if x.premise:
                ast.parse(x.premise)


def test_write():
    with tempfile.TemporaryDirectory() as d:
        path = file(d, KERNELS.replace("EXACT", "# ä: a comment stays"))
        run = lambda *a, **e: subprocess.run([sys.executable, *a], capture_output=True, text=True, env={**ENV, **e})
        before = run(path, "3000")
        old = open(path).read()
        r = run("-m", "fastpy.core", "suggest", "--write", "--only", "total,rounds", path, "5000")
        same(r.returncode, 0, r.stderr)
        new = open(path).read()
        a, b = old.splitlines(), new.splitlines()
        same(len(a), len(b))
        changed = [(x, y) for x, y in zip(a, b) if x != y]
        same(1 <= len(changed) <= 2 and all(x.startswith("@native") and 'assume="' in y for x, y in changed), True, changed)
        if len(changed) == 2:
            same(changed[1][1].startswith('@native(known_types=True, assume="'), True, changed)
        after = run(path, "3000")
        same((after.returncode, after.stdout), (0, before.stdout), after.stderr)
        r = run("-m", "fastpy.core", "check", path, "--mode", "consistent", "--only", "total")
        same("total: consistent is proved" in r.stdout, True, r.stdout + r.stderr)
        r = run("-m", "fastpy.core", "suggest", "--write", "--only", "total", path, "5000")
        same("it has a premise already" in r.stdout, True, r.stdout)
        same(open(path).read(), new, "a second time")


def test_what_is_left_alone():
    r, how = ask('''
        from fastpy import native
        import os
        seen = 0
        table = [3, 4]
        limit = int("7")

        @native
        def prints(n: int) -> int:
            print("called", n)
            return n * n * n

        @native
        def counts(n: int) -> int:
            global seen
            seen += n * n
            return seen

        @native
        def files(n: int) -> int:
            return len(os.listdir(".")) * n * n

        @native
        def late(n: int) -> int:
            return limit * n * n

        @native
        def looks(n: int) -> int:
            return table[n] * n * n

        @native
        def never(n: int) -> int:
            return n * n

        @native
        def nothing() -> int:
            return 1

        @native
        def has(n: int) -> int:
            assert n > 0
            return n

        @native
        class P:
            x: int

            def m(self, n: int) -> int:
                return self.x * n

        @native
        def of(p: P, n: int) -> int:
            return p.x * n * n

        def plain(n: int) -> int:
            return n * n

        @native
        def calls(n: int) -> int:
            return plain(n) * n

        table.append(9)
        counts(3); files(2); late(2); looks(2); has(3); of(P(3), 4); P(3).m(4); calls(3)
        prints(5)
        raise SystemExit(3)
        ''')
    same(how, "ended with 3")
    same([n for n in r if r[n].premise], [])
    for n, why in (("counts", "global seen"), ("files", "from another module"), ("late", "only known when the program runs"), ("looks", "the program changes `table`"), ("never", "was not called"), ("nothing", "no parameter"),
                   ("P.m", "it is a method"), ("of", "objects"), ("prints", "calling it again"), ("calls", "calling it again")):
        same(why in (r[n].why or ""), True, f"{n}: {r[n].why}")
    same("plain" in r, False)


def test_the_program_ends_early():
    body = '''
        from fastpy import native
        @native
        def f(n: int, k: int) -> int:
            s = 0
            for i in range(n):
                s += i * k
            return s
        f(2000, 3)
        %s
        '''
    r, how = ask(body % "while True: pass", seconds=1)
    same((how, r["f"].premise is not None), ("stopped", True), str(r["f"]))
    r, how = ask(body % "import sys; sys.stderr = open('/dev/null', 'w'); f(1, 'x' + 1)")
    same((how, r["f"].premise is not None), ("raised TypeError", True), str(r["f"]))
    r, how = ask(body % "import os; os._exit(1)")
    same((how, r["f"].premise), ("was lost", None))
    r, how = ask(body % "import os; (f(3, 3), os._exit(0)) if os.fork() == 0 else os.wait()")
    same((how, r["f"].premise is not None, r["f"].calls), ("ended", True, 1), "a process that the program starts is not looked at")


def test_luck_is_no_reason():
    """With any premise the machine code lies elsewhere, which can make this loop a quarter faster"""
    r, _ = ask('''
        from fastpy import native
        @native
        def f(xs: list[int], ys: list[int]) -> int:
            s = 0
            for i in range(len(xs)):
                s += ys[xs[i]]
            return s
        f([i * 7919 % 1000 for i in range(20000)], [i * 7919 % 900 for i in range(20000)])
        ''')
    same(r["f"].premise is None or "all(" in r["f"].premise, True, str(r["f"]))
    same(r["f"].gain is None or r["f"].gain < 2, True, str(r["f"]))
    same(suggest.choose(100, 70, 69, 30), (1, 70, 30))
    same(suggest.choose(70, 100, 33, 30), (0, 70, 33), "the more general one, if there is hardly a difference")
    s = suggest.Seen({"n"}, {"xs": True})
    s.calls = 1
    s.look({"n": 3, "xs": []})
    same(suggest.nothing(s), "n != 10**14 + 1")
    part = ast.parse("from fastpy import native\n@native\ndef f(n: int) -> int:\n    return n * n + n\n")
    shape = suggest.Shape(part, "f")
    same(shape.of("n != 10**14 + 1"), shape.of("n <= 2**63 - 1"), "nothing follows from it")
    same(shape.of("n != 10**14 + 1") != shape.of("0 <= n <= 100"), True)


def test_moved_code():
    """FASTPY_SHIFT moves the machine code, and nothing else"""
    from fastpy.core import be_llvm, driver
    src = "from fastpy import native\n@native\ndef f(n: int) -> int:\n    s = 0\n    for i in range(n):\n        s ^= i * n\n    return s\n"
    texts = {}
    for k in (None, "0", "16"):
        be_llvm.SHIFT = k
        texts[k] = be_llvm.text(driver.build(src)[0])
    be_llvm.SHIFT = None
    same(("align 64" in texts[None], texts[None].count("define") == texts["16"].count("define")), (False, True))
    same(' align 64 {' in texts["16"] and '"patchable-function-prefix"="16"' in texts["16"], True)
    same(texts["16"].replace(" align 64 {", " {").replace('"patchable-function-prefix"="16" ', ""), texts[None])
    with tempfile.TemporaryDirectory() as d:
        path = file(d, src + "if __name__ == '__main__':\n    print(f(1234567), f(-1))\n")
        out = {k: subprocess.run([sys.executable, path], capture_output=True, text=True, env={**ENV, "FASTPY_SHIFT": k}).stdout for k in ("", "0", "16", "32", "48")}
        same(len(set(out.values())) == 1 and out[""] != "", True, out)


def test_results_that_are_objects():
    r, _ = ask('''
        from fastpy import native
        @native
        class P:
            x: int
            y: "P | None"
        @native
        def f(n: int, k: int) -> P:
            s = 0
            for i in range(n):
                s += i * k
            return P(s, P(1, None))
        @native
        def d(n: int) -> dict[int, int]:
            return {i: i * i for i in range(n)}
        f(2000, 3)
        d(3)
        ''')
    same(r["f"].premise is not None, True, str(r["f"]))
    same("WRONG" in str(r["d"]), False, str(r["d"]))
    from fastpy import ndict, nlist
    a, b = ndict[int, int](), ndict[int, int]()
    a[1], b[1] = 2, 3
    same(suggest.contents(a) != suggest.contents(b), True)
    same(suggest.contents(nlist[int]([1, 2])) == suggest.contents(nlist[int]([1, 2])) != suggest.contents(nlist[int]([1, 3])), True)


def test_seen():
    s = suggest.Seen({"n", "k"}, {"xs": True, "ys": False})
    for n, k, xs, ys in ((3, 5, [], "abcd"), (2, 2, [1, 3], "abcd"), (0, 9, [], "")):
        s.calls += 1
        s.look({"n": n, "k": k, "xs": xs, "ys": ys})
    same(s.spans["item", "xs"], [1, 3])
    same(s.spans["num", "n"], [0, 3])
    n, k, xs, ys = ("num", "n"), ("num", "k"), ("len", "xs"), ("len", "ys")
    same((n, "<=", k) in s.orders and (n, "<", k) not in s.orders, True)
    same((n, "<=", ys) in s.orders and (k, "<=", ys) not in s.orders, True)
    same((("item", "xs"), "<", ys) in s.orders, True, "nothing is wrong with the items of an empty list")
    same((("item", "xs"), "<=", k) in s.orders, False)
    s.calls += 1
    s.look({"n": 2**70, "k": 1, "xs": [2**70], "ys": 3})
    same(sorted(s.odd), ["n", "xs", "ys"])
    same({b.where[1] for b in suggest.candidates(s)}, {"k"})
    s = suggest.Seen({"n"}, {"xs": True})
    for k in range(200):
        s.calls += 7
        s.look({"n": 2**(k % 60), "xs": [1] * (k % 40)})
    same(sum(n for n, _ in s.sizes.values()), 1400, "every call counts in one of the sizes")
    same(len(s.sizes) <= suggest.KINDS and all(1 <= len(k) <= suggest.KEPT for _, k in s.sizes.values()), True)


def test_a_rare_call_does_not_count_much():
    """What is measured is the time of all calls together"""
    r, _ = ask('''
        from fastpy import native
        @native
        def f(xs: list[int], n: int) -> int:
            s = 0
            for i in range(n):
                s += xs[i] * xs[i]
            return s
        big = [i % 50 for i in range(3000)]
        for k in range(2000):
            f(big, 1)
        ''')
    same("all(" in (r["f"].premise or ""), False, "a pass over 3000 items to read one of them is no gain: " + str(r["f"]))


if __name__ == "__main__":
    only = sys.argv[1:]
    for name, f in list(globals().items()):
        if name.startswith("test_") and (not only or name in only):
            f()
    print(f"test_suggest: {count} checks, 0 failed")
