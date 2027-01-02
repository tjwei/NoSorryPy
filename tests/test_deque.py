"""deque as a list and the place where it begins (fastpy/core/queues.py): Python's answers, errors, and the moment when an object goes.
python tests/test_deque.py [SEED [PROGRAMS]]"""
import ast
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_defaultdict as base  # noqa: E402
from fastpy.core import defaults, units  # noqa: E402

base.HEAD += "from collections import deque\n"
FIXED = [  # source, calls, is the variable found?
    ("def f(n: int):\n    q = deque([n]); out = []\n    while q:\n        x = q.popleft(); out.append(x)\n        if x < 400: q.append(x + 1); q.append(x + 7)\n        if len(out) > 900: break\n    return out, len(q)", ["f(1)"], True),
    ("def f(n: int):\n    q: deque[tuple[int, str]] = deque()\n    q.append((n, 'a'))\n    while q:\n        k, s = q.popleft()\n        if k: q.append((k - 1, s + 'b'))\n    return k, s", ["f(3)", "f(0)"], True),
    ("def f(n: int):\n    q = deque([n])\n    q.popleft()\n    q.popleft()", ["f(3)"], True),
    ("def f(n: int):\n    q = deque([n])\n    q.popleft()\n    try: q.pop()\n    except IndexError as e: return str(e), len(q), not q, bool(q)", ["f(3)"], True),
    ("def f(n: int):\n    q = deque([n, 2])\n    try: a, b = q.popleft()\n    except TypeError as e: return str(e), len(q)", ["f(3)"], True),
    ("def f(n: int):\n    q = collections.deque(range(n))\n    for i in range(n * 300): q.append(q.popleft())\n    return list(q), sum(q), 2 in q, [x for x in q]", ["f(5)", "f(0)", "f(1)"], True),
    ("def f(s):\n    q = deque(s); r = []\n    while q and len(r) < 5: r.append(len(q)); x = q.popleft(); r.append(x)\n    return r", ["f('abcd')", "f([])", "f(5)"], True),
    ("def f(n: int):\n    q = deque([n]); q.extend([1, 2]); q.popleft(); q.clear(); q.append(5)\n    return tuple(q), len(q)", ["f(1)"], True),
    ("def f(n: int):\n    for i in range(3):\n        q = deque([i]); q.append(n); q.popleft()\n    return list(q)", ["f(1)"], True),
    ("def f(n: int):\n    if n: q = deque([1])\n    while q: q.popleft()\n    return len(q)", ["f(1)", "f(0)"], True),
    ("def f(n: int):\n    q = deque([1, 2, 3]); q.popleft(); r = 0\n    for x in q: r += x\n    return r, max(q), sorted(q)", ["f(1)"], True),
    ("def f(n: int):\n    q = deque([1, 2, 3], 2)\n    return list(q)", ["f(1)"], False),
    ("def f(n: int):\n    q = deque([1, 2, 3])\n    q.appendleft(n)\n    return list(q)", ["f(1)"], False),
    ("def f(n: int):\n    q = deque([1, 2, 3])\n    return q", ["f(1) == collections.deque([1, 2, 3])"], False),
    ("def f(n: int):\n    q = deque([1, 2, 3])\n    for x in q: q.append(x)", ["f(1)"], False),
    ("def f(n: int):\n    q = deque([1, 2, 3])\n    g = lambda: q.popleft()\n    return g(), len(q)", ["f(1)"], False),
    ("def f(n: int):\n    q = deque([1, 2, 3]); r = q\n    r.popleft()\n    return len(q)", ["f(1)"], False),
    ("def f(n: int):\n    q = deque([1, 2, 3])\n    return q and 5, q[0]", ["f(1)"], False),
    ("def len(x): return 7\ndef f(n: int):\n    q = deque([1, 2, 3])\n    return len(q)", ["f(1)"], False),
    ("def len(x): return 7\ndef f(n: int):\n    q = deque([1, 2, 3])\n    while q: n += q.popleft()\n    return n", ["f(1)"], False),
    ("def f(n: int):\n    q = deque([1, 2, 3])\n    def g(): q.append(4)\n    q.popleft(); g()\n    return len(q)", ["f(1)"], False),
    ("def f(n: int):\n    q = deque([1, 2, 3]); q.popleft()\n    q.extend(list(q)); q.extend([len(q)]); q.append(len(q))\n    return list(q)", ["f(1)"], True),
    ("def f(n: int):\n    q = deque([1, 2, 3]); q.popleft()\n    q.extend(q)\n    return list(q)", ["f(1)"], False),
    ("def deque(x): return [5]\ndef f(n: int):\n    q = deque([1, 2, 3])\n    return q.pop()", ["f(1)"], False),
    # the object goes when it has been taken out
    ("class O:\n    def __init__(self, n): self.n = n\n    def __del__(self): L.append(self.n)\nL = []\ndef f(n):\n    q = deque(); r = []\n    for i in range(n): q.append(O(i))\n    while q:\n        x = q.popleft(); r.append(list(L)); x = None\n        q.popleft(); r.append(list(L))\n    return r", ["f(4)", "f(3)"], True),
    ("def f(n: int):\n    q = deque([n])\n    for i in range(n): q.append(i)\n    while q:\n        yield len(q)\n        yield q.popleft() if False else 1\n        x = q.popleft()\n        yield x", ["list(f(5))"], False),
    ("def f(n: int):\n    q = deque([n])\n    for i in range(n): q.append(i)\n    while q:\n        yield len(q)\n        x = q.popleft()\n        yield x", ["list(f(5))", "list(f(300))"], True),
    ("def f(n: int):\n    q = deque([2 ** 62, n])\n    while len(q) < 5:\n        x = q.popleft(); q.append(x * 3); q.append(x)\n    return list(q)", ["f(1)"], True),
]
ITEMS = {"int": ["x", "y", "len(q)", "x * y"], "tuple[int, int]": ["(x, y)", "(y, len(q))"], "str": ["str(x)", "'a'", "str(len(q))"], "list[int]": ["[x]", "[x, y]"], "float": ["x * 0.5"]}


def program(r):
    out = []
    for n in range(4):
        kind = r.choice(list(ITEMS))
        item = lambda: r.choice(ITEMS[kind])
        pop = lambda *turn: r.choice(["p = q.popleft(); s.append(p)", "p = q.popleft(); s.append(p)", "q.popleft()", "p = q.pop(); s.append(p)", *turn] + ["a, b = q.popleft(); s.append(a - b)"] * 3 * (kind[:5] == "tuple"))
        lines = []
        for _ in range(r.randint(2, 6)):
            lines.append(r.choice([f"q.append({item()})"] * 4 + [f"q.extend([{item()}, {item()}])", f"if q: {pop()}", f"if q: {pop('q.append(q.popleft())')}", f"while len(q) > {r.randint(0, 9)}: {pop()}", "s.append(len(q))", "s.append(list(q))", "if not q: s.append(x)",
                                   f"s.append({item()} in q)", "for z in q: s.append(z)", "s.append([z for z in q])", f"if x == {r.randint(3, 60)}: q.clear()", f"if x == 50: q = deque([{item()}])"] + [pop()] * (r.random() < .15)))
        make = f"q{f': deque[{kind}]' if r.random() < .5 else ''} = deque({r.choice(['', '', f'[{item().replace('len(q)', '3')}]'])})"
        out.append(f"def f{n}(k: int, y: int):\n    s = []; x = 0\n    {make}\n    for x in range(k):\n" + "".join(f"        {l}\n" for l in lines) + f"    {r.choice(['return s', 'return s, len(q)', 'return s, list(q)'])}")
    return "\n".join(out)


def main(seed, count):
    for source, calls, found in FIXED:
        t = ast.parse(base.HEAD + source)
        new, _, used = defaults.simplify(t)
        assert (new is not t) == bool(used) == found, f"found: {not found}\n{source}"
        a, b = base.run(source, calls, False), base.run(source, calls, True)
        assert a == b, f"{source}\nPython {a}\nhere   {b}"
    r, before = random.Random(seed), units.stats["functions"]
    for n in range(count):
        source = program(r)
        calls = [f"f{k}({r.choice([0, 1, 5, 20, 20, 130, 260])}, {r.randint(-1, 3)})" for k in range(4) for _ in range(2)]
        a, b = base.run(source, calls, False), base.run(source, calls, True)
        if a != b:
            k = next(k for k, (x, y) in enumerate(zip(a, b)) if x != y)
            sys.exit(f"program {n} of seed {seed}: {calls[k // 3]}\n{source}\nPython {a[k][:900]}\nhere   {b[k][:900]}")
    native = units.stats["functions"] - before
    assert native > 1.5 * count, f"only {native} functions were compiled"
    print(f"test_deque: {len(FIXED)} cases, {count} random programs, {native} functions compiled, ok")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1, int(sys.argv[2]) if len(sys.argv) > 2 else 40)
