"""Random functions with premises, compared with Python: python tests/fuzz_assume.py FIRST COUNT [exact]

Every function is written with `@native(assume="...")`, or begins with asserts, and is called with arguments for which the premise holds and with others for which it does
not, also with the same list twice.  The answer, the exception and what is in the lists afterwards have to be what Python gives.  In the default mode an OverflowError where
Python has a larger number is right."""
import ast
import copy
import os
import random
import signal
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def program(seed, exact):
    """-> (text for native code, text for Python, kinds)"""
    r = random.Random(seed)
    L = r.choice(["ys", "zs"])
    prem = r.sample([f"all(0 <= x < len({L}) for x in xs)", "all(-1000 <= y <= 1000 for y in ys)", f"0 <= n <= {r.choice(['len(xs)', '50', '2 * len(xs)'])}", "-100 <= m < 100", "len(xs) <= len(ys)", "n + m <= 60",
                     "all(-5 <= z and z < 100000 for z in zs)", "len(ys) <= 1000", "(n > 3 or m < 0)", "not n == 7", "all(x < len(ys) for x in xs) and all(x >= 0 for x in xs)", "n * m <= 5000", "n % 3 != 1", "len(xs) > 0"], r.randint(1, 5))
    names = ["xs", "ys", "zs"]
    e = lambda d=0: r.choice([lambda: "s", lambda: "i", lambda: "v", lambda: "m", lambda: "n", lambda: str(r.choice([0, 1, 2, 3, 7, -1, 1000])),
                              lambda: f"({e(d + 1)} {r.choice('+-*+')} {e(d + 1)})" if d < 2 else "v", lambda: f"{r.choice(names)}[{at()}]", lambda: f"ys[xs[{at()}]]", lambda: f"{L}[v]"])()
    at = lambda: r.choice(["i", "i", "v", "0", "n", "-1", "i - 1", "s % 5"])

    def stmt(d):
        k = r.randrange(16)
        pad = "    " * d
        if k < 5:
            return [f"{pad}s += {e()}"]
        if k == 5:
            return [f"{pad}{r.choice(names)}[{at()}] = {e()}"]
        if k == 6:
            return [f"{pad}{r.choice(names)}[{at()}] += {e()}"]
        if k == 7:
            return [f"{pad}if {e()} {r.choice(['<', '>', '=='])} {e()}:", *stmt(d + 1), *([f"{pad}else:", *stmt(d + 1)] if r.random() < .4 else [])]
        if k == 8:
            return [f"{pad}v = {r.choice(['xs[i % len(xs)]', 'i', 's % 9', 'ys[0]'])}"]
        if k == 9:
            return [f"{pad}{r.choice(names)}.{r.choice(['append(s % 50)', 'pop()', 'append(v)', 'reverse()', 'sort()', 'clear()'])}"]
        if k == 10:
            return [f"{pad}s = s % 1000003"]
        if k == 11:
            return [f"{pad}s += touch({r.choice(names)}, {e()})"]
        if k == 12:
            return [f"{pad}ts = {r.choice(names)}", f"{pad}ts[{at()}] = {e()}"]
        if k == 13:
            return [f"{pad}{r.choice(['xs', 'ys'])} = {r.choice(['zs', '[1, 2, 3]', 'xs', 'ys'])}"]
        if k == 14:
            return [f"{pad}m = {e()}"]
        return [f"{pad}s += len({r.choice(names)}) + look({r.choice(names)})"]
    loop = r.choice(["for i in range(n):", "for i in range(len(xs)):", "for i, v in enumerate(xs):", "for v in xs:", "for v in xs[:n]:", "for i in range(n, -1, -1):"])
    body = ["    s = 0", "    i = 0", "    v = 0", f"    {loop}"] + ([f"        v = {r.choice(['xs[i]', 'i', 'ys[i]'])}"] if "v" not in loop else []) + [x for _ in range(r.randint(1, 3)) for x in stmt(2)] + stmt(1) + ["    return s"]
    if r.random() < .25:
        body = ["    try:", *("    " + x for x in body), "    except IndexError:", "        return -1"]
    if seed % 3:
        prem, body = pointed(r)
    form = r.random()
    gen = seed % 3 == 0 and r.random() < .1
    if gen:
        body = [x.replace("return s", "yield s") if "return s" in x else x for x in body if "return -1" not in x and "except" not in x and "try:" not in x] if body[0] != "    try:" else body
        gen = any("yield" in x for x in body)
        if gen:
            k = next(k for k, x in enumerate(body) if x.lstrip().startswith("for "))
            body.insert(k + 1, "        yield v")
    head = f"def f(n: int, m: int, xs: list[int], ys: list[int], zs: list[int]) -> {'Iterator[int]' if gen else 'int'}:"
    help_ = ["@native", "def touch(a: list[int], k: int) -> int:", "    if a:", "        a[k % len(a)] = k", "    return 1", "", "@native", "def look(a: list[int]) -> int:", "    return a[0] if a else 0", "", "@native", "def own(n: int) -> list[int]:", "    return [0] * n", ""]
    top = ["from fastpy import native", "from typing import Iterator", *(["__fastpy_exact__ = True"] if exact else [])]
    asserts = [f"    assert {p}" for p in prem] if form < .3 else []
    deco = "@native" if asserts else f'@native(assume="{" and ".join(prem)}")'
    return "\n".join([*top, *help_, deco, head, *asserts, *body]) + "\n", "\n".join(["from typing import Iterator", *(x for x in help_ if x != "@native"), head, *asserts, *body]) + "\n", prem, gen


def pointed(r):
    """What is known about the items is used after something that may have changed them -> (premises, body)"""
    index = r.random() < .5                          # an index that needs no test, or a number that cannot overflow
    prem = [r.choice(["all(0 <= x < len(ys) for x in xs)", "all(x < len(ys) for x in xs)", "all(0 <= x <= 5000000 for x in xs)"]) if index else "all(-1000 <= y <= 1000 for y in ys)"]
    prem += r.sample(["len(xs) <= 1000", "len(ys) <= 1000", "0 <= n <= 1000", "-100 <= m <= 100"], r.randint(1, 4) if index else 4)
    big = r.choice(["5000000", "-1", "-7", "2 ** 62", "m", "4611686018427387904 + i"])
    a = r.choice(["xs", "ys", "zs"])
    change = r.choice([[f"if {a}: {a}[-1] = {big}"], [f"{a}.append({big})"], [f"{a}.pop()"], [f"{a}.clear()"], [f"ts = {a}", f"ts.append({big})"], [f"ts = {a} if n > 1 else zs", f"ts.append({big})"], [f"{a}.insert(0, {big})"],
                       [f"ts = {a}", f"if ts: ts[0] = {big}"], [f"s += touch({a}, {big})"], [f"{a} = {r.choice(['xs', 'ys', 'zs'])}"], [f"{a} = [{big}, 1]"], [f"{a} = {a}[1:]"], [f"{a}.extend({r.choice(['xs', 'ys', 'zs'])})"],
                       [f"for k in range(len({a})): {a}[k] = {big}"], [f"{a} += [{big}]"], [f"del {a}[0]"], [f"s += look({a})"], ["m = n"], ["pass"], [f"m = {big}"]])
    use = r.choice(["s += ys[xs[i]]", "s = s % 1000 + ys[xs[i]]", "ys[xs[i]] = i", "ys[xs[i]] += 1", "s ^= ys[xs[i]]"] if index else ["s += ys[i] * ys[i]", "s += ys[i] * 1000", "s += m * ys[i]", "s += ys[i] * n", "s ^= (ys[i] + m) * 1000003"])
    if r.random() < .3:                              # a variable that comes from outside, and changes in the loop
        prem[1:] = ["0 <= n <= 1000", "len(ys) <= 1000"]
        change, use = ["pass"], r.choice(["s ^= m * 3; m = i", "s ^= m + 4611686018427387904; m = 5", "s ^= m * m; m = n"])
    over = "xs" if index else "ys"
    loop = f"for i in range(len({over})):"
    where = r.random()
    out = ["s = 0", "i = 0", *(change if where < .5 else []), loop, "    " + use, *(["    " + x for x in change] if where >= .5 and a not in (over,) else change if where >= .5 else []), *([loop, "    " + use] if r.random() < .5 else []), "return s"]
    return prem, ["    " + x for x in out]


def arguments(r, prem):
    k = r.choice([0, 1, 2, 3, 5, 9, 17])
    j = r.choice([1, 3, 5, 20])
    good = r.random() < .75
    xs = [r.randrange(0, j) if good else r.choice([r.randrange(-3, j + 3), 2**62, -2**63]) for _ in range(k)]
    ys = [r.choice([0, 1, -5, 1000, r.randrange(-1000, 1000)]) if good else r.choice([1, 2**61, 2**63 - 1, -7, 1001]) for _ in range(j)]
    zs = [r.randrange(0, 90) for _ in range(j)]
    a = [r.choice([0, 1, 2, k, k, k - 1, 6, 7, 60, 2**62]) if not good else r.choice([0, 2, 3, k, k]), r.choice([0, 1, -1, 5, 99, -100]) if good else r.choice([0, 2**62, -2**63, 100, 3]), xs, ys, zs]
    how = r.random()
    if how < .08:
        a[3] = a[2]
    elif how < .16:
        a[4] = a[3]
    elif how < .2:
        a[4] = a[2]
    return a


def late(*a):
    raise TimeoutError


def native(own, xs):
    r = own(len(xs))
    for k, x in enumerate(xs):
        r[k] = x
    return r


def outcome(f, a, gen):
    try:
        if gen:
            out = []
            for k, x in enumerate(f(*a)):
                out.append(x)
                if k > 60:
                    break
                if a[2] and k % 3 == 1:              # others change the list while it waits
                    a[2][k % len(a[2])] = 12345
            return out, a[2:]
        return f(*a), a[2:]
    except (IndexError, ZeroDivisionError, AssertionError, OverflowError, ValueError) as e:
        return type(e).__name__, a[2:]


def main(first, count, exact=False):
    signal.signal(signal.SIGALRM, late)
    from fastpy.core import assume, driver, units
    wrong = ran = held = left = raised = 0
    items_, facts = driver.passes.items, []
    driver.passes.items = lambda f, fs: (items_(f, fs), facts.append(len(f.items)))
    for seed in range(first, first + count):
        text, plain, prem, gen = program(seed, exact)
        g, p = {"__name__": f"fa{seed}"}, {}
        path = os.path.join(os.environ.get("TMPDIR") or "/tmp", f"fa_{os.getpid()}_{seed}.py")
        with open(path, "w") as f:
            f.write(text)
        try:
            exec(compile(text, path, "exec"), g)
            exec(plain, p)
            sys.modules[g["__name__"]] = type(sys)(g["__name__"])
            test = eval(f"lambda n, m, xs, ys, zs: {' and '.join(prem)}")
            r = random.Random(seed)
            for _ in range(14):
                a = arguments(r, prem)
                b = copy.deepcopy(a)
                c = copy.deepcopy(a)
                if not exact:                        # (native lists keep their identity)
                    memo = {}
                    b = [memo[id(x)] if id(x) in memo else memo.setdefault(id(x), native(g["own"], x)) if type(x) is list else x for x in b]
                holds = test(*c)
                signal.setitimer(signal.ITIMER_REAL, .3)
                try:
                    x = outcome(p["f"], c, gen)
                except TimeoutError:                 # (it appends to the list that it goes through)
                    left += 1
                    continue
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
                y = outcome(g["f"], b, gen)
                y = y[0], [list(z) for z in y[1]]
                if not exact and (y[0] == "OverflowError" or "OverflowError" in str(x[0])) or not exact and any(not -2**63 <= z < 2**63 for l in x[1] for z in l) or x[0] == "MemoryError":
                    left += 1
                    continue
                ran += 1
                held += holds
                raised += type(x[0]) is str
                if x != y:
                    wrong += 1
                    print(f"WRONG seed {seed}: Python {x}, here {y}, premise {'holds' if holds else 'does not hold'}; {a if wrong else ''}")
                    break
        finally:
            os.unlink(path)
            sys.modules.pop(g["__name__"], None)
    core = {k: v for k, v in units.why.items() if k == "f"}
    print(f"fuzz_assume {'exact' if exact else 'default'}: {count} programs, {ran} calls compared ({held} with the premise true, {raised} exceptions, {left} left out), {sum(map(bool, facts))} functions used what is known about items, {wrong} wrong", core or "")
    return wrong


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2]), "exact" in sys.argv) > 0)
