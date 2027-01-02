"""defaultdict as an ordinary dict (fastpy/core/defaults.py): Python's answer, also for what is returned, for errors, and for changes from outside.
python tests/test_defaultdict.py [SEED [PROGRAMS]]"""
import ast
import importlib.util
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("FASTPY_STRICT", "1")
import fastpy  # noqa: E402
from fastpy.core import defaults  # noqa: E402

HEAD = "from collections import defaultdict\nimport collections\nfrom fastpy import native\n"
FIXED = [  # source, calls, is the variable found?
    ("def f(ws):\n    d = defaultdict(int)\n    for w in ws: d[w] += 1\n    return d", ["f('abca')", "f([1, 1.0, True])", "f([[]])", "f(3)"], True),
    ("def f(ws: list[str]):\n    d: defaultdict[str, int] = defaultdict(int)\n    for w in ws: d[w] += 1\n    return d, len(d)", ["f(['a', 'b', 'a'])", "f([])"], True),
    ("def f(xs: list[int]):\n    d = collections.defaultdict(list)\n    for x in xs: d[x % 3].append(x)\n    return d", ["f([1, 2, 3, 4])"], True),
    ("def f(n: int):\n    d = defaultdict(list)\n    a = d[n]\n    a.append(1)\n    return d, a is d[n]", ["f(1)"], False),                # (returned beside another use)
    ("def f(n: int):\n    d = defaultdict(list)\n    a = d[n]\n    a.append(1)\n    return len(d), a is d[n], d[n + 1], len(d)", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(int)\n    return d.get(n), n in d, d[n], n in d, d.get(n)", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(lambda: 7)\n    d[n] *= 2\n    return sorted(d.items())", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(lambda: n)\n    d[n] *= 2\n    return d[1]", ["f(1)"], False),
    ("def f(n: int):\n    d = defaultdict(int)\n    d[n] += 'a'\n    return d", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(int)\n    try: d[n] += 1 // 0\n    except ZeroDivisionError: pass\n    return len(d), d[n]", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(int)\n    try: d[n] += 1 // 0\n    except ZeroDivisionError: pass\n    return d", ["f(1)"], False),
    ("def g(d): d[5]; return len(d)\ndef f(n: int):\n    d = defaultdict(int)\n    d[n] += 1\n    return g(d), len(d)", ["f(1)"], False),
    ("def f(n: int):\n    d = defaultdict(int)\n    e = d\n    e[n]\n    return len(d)", ["f(1)"], False),
    ("def f(n: int):\n    d = defaultdict(int)\n    return str(d), d.default_factory", ["f(1)"], False),
    ("def f(n: int):\n    d = defaultdict(int)\n    h = lambda: d[n]\n    return h(), len(d)", ["f(1)"], False),
    ("def f(n: int):\n    d = defaultdict(int)\n    del d[n]\n    return d", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(int)\n    return d.pop(n)", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(int)\n    for i in range(3):\n        d[i]\n        for k in d: d[k + 1]\n    return d", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(int)\n    if n: d = defaultdict(float)\n    return d[1]", ["f(1)", "f(0)"], False),
    ("def f(n: int, d=None):\n    if d is None: d = defaultdict(int)\n    return d[n]", ["f(1)", "f(1, {1: 2})", "f(1, {})"], False),
    ("def f(n: int):\n    if n: d = defaultdict(int)\n    return d[n]", ["f(1)", "f(0)"], True),
    ("def f(n: int):\n    d = defaultdict(list)\n    d[n] += [1]; d[n] += (2,)\n    d[n + 1] += d[n]\n    return d", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(list)\n    return [d[n]] * 2, d[n].append(1), d[n]", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(int)\n    d[n] += len(d)\n    d[len(d)] += d[n + 1] + len(d)\n    return d", ["f(1)"], True),
    ("def k(x):\n    S.append(x); return x\nS = []\ndef f(n: int):\n    d = defaultdict(int)\n    d[k(n)] += k(n + 1)\n    d[k(n)] += k(n + 2)\n    return d, list(S)", ["f(1)", "f(2)"], True),
    ("def int(): return 5\ndef f(n):\n    d = defaultdict(int)\n    return d[n]", ["f(1)"], False),
    ("def defaultdict(x): return {1: 2}\ndef f(n):\n    d = defaultdict(int)\n    return d[n]", ["f(1)", "f(2)"], False),
    ("def len(x): return x\ndef f(n):\n    d = defaultdict(int)\n    return len(d)", ["f(1)"], False),
    ("def f(n: int):\n    d = defaultdict(int)\n    for i in range(n):\n        d[i] += 1\n        yield d[i + 1], len(d)", ["list(f(5))"], True),
    ("class C:\n    def f(self, n: int):\n        d = defaultdict(set)\n        d[n].add(1); d[n].add(2)\n        return d", ["C().f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(int)\n    d[n] += 2 ** 62\n    d[n] += 2 ** 62\n    return d", ["f(1)"], True),
    ("def f(n: int):\n    d: defaultdict[int, int] = defaultdict(int)\n    for i in range(3): d[n] += 2 ** 62\n    return d", ["f(1)"], True),
    ("def f(a, b):\n    d = defaultdict(int)\n    d[a, b] += 1; d[b, a] += 1\n    return d, None", ["f(1, 2)", "f([], 2)"], True),
    ("def f(ws):\n    c = collections.Counter()\n    for w in ws: c[w] += 1\n    return c", ["f('abca')", "f([1, 1.0, True])", "f([[]])", "f(3)"], True),
    ("def f(ws: list[str]):\n    c: collections.Counter[str] = collections.Counter()\n    for w in ws: c[w] += len(w)\n    return c.most_common(2), c['zz'], len(c), c.total(), c", ["f(['a', 'bb', 'a'])", "f([])"], True),
    ("def f(ws):\n    c = collections.Counter(w.upper() for w in ws)\n    return c.most_common(), 'A' in c, c['A'], c['?'], sorted(c)", ["f('abca')", "f('')", "f([1])", "f(3)"], True),
    ("def f(n: int):\n    c = collections.Counter([n, 2, n])\n    c[5]; c[n] -= 1; c[7] += c[n]\n    return c, sorted(c.elements())", ["f(1)", "f(2)"], True),
    ("def f(n: int):\n    c = collections.Counter()\n    try: c[n] += 1 // 0\n    except ZeroDivisionError: pass\n    return len(c), c[n]", ["f(1)"], True),
    ("def f(n: int):\n    c = collections.Counter()\n    c[n] += c.setdefault(n, 5)\n    return c", ["f(1)"], True),
    ("def f(n: int):\n    c = collections.Counter()\n    del c[n]\n    return c", ["f(1)"], False),
    ("def f(n: int):\n    c = collections.Counter([n])\n    return c, c.pop(n)", ["f(1)"], False),
    ("def f(n: int):\n    d = defaultdict(list)\n    d[n].append(1)\n    return d, d.get(n), d.get(5)", ["f(1)"], True),
    ("def f(n: int):\n    d = defaultdict(list)\n    return d, d[n]", ["f(1)"], False),
    ("def f(x):\n    c = collections.Counter(x)\n    return c", ["f('aba')", "f({1: 5})"], False),
    ("def f(x):\n    c = collections.Counter()\n    c.update(x)\n    return c", ["f('aba')", "f({1: 5})"], False),
    ("def f(n: int):\n    c = collections.Counter([1, 2]); d = defaultdict(list)\n    d[n].append(c[1])\n    return d, c", ["f(1)"], True),
    ("def f(n: int):\n    c = collections.Counter([1, n])\n    return c + c", ["f(1)"], False),
    # what Python gets has ordinary lists, also if variables have them too, and the same one twice is the same one
    ("def f(n: int):\n    d: defaultdict[int, list[int]] = defaultdict(list)\n    a = d[n]\n    d[n + 1] = a\n    a.append(1)\n    return d", ["f(1)"], True),
    ("def g(n: int):\n    d: defaultdict[int, list[int]] = defaultdict(list)\n    a = d[n]\n    d[n + 1] = a\n    a.append(1)\n    return d\ndef f(n: int):\n    e = g(n)\n    return e, e[1], len(e)", ["f(1)"], True),
    ("def f(n: int) -> dict[int, list[int]]:\n    d: dict[int, list[int]] = {}\n    a = d.setdefault(n, [])\n    d[n + 1] = a\n    a.append(1)\n    return d", ["f(1)"], False),
    ("def f(n: int) -> list[list[list[float]]]:\n    a = [0.5, n * 1.5]\n    b = [a, a, [2.5]]\n    return [b, [a], b]", ["f(1)"], False),
    ("def f(n: int) -> tuple[list[int], dict[str, list[int]], dict[int, int]]:\n    a = [n]\n    return a, {'a': a, 'b': [1]}, {1: 2}", ["f(1)"], False),
    ("def f(n: int) -> dict[int, dict[int, list[int]]]:\n    a = [n]\n    c = {1: a}\n    return {n: c, 5: {2: a}, 6: c}", ["f(1)"], False),
    ("def f(n: int) -> list[tuple[int, list[int]]]:\n    a = [n]\n    return [(1, a), (2, a), (3, [])]", ["f(1)"], False),
]
MAKERS = {"int": ["1", "x", "d[{k}]", "d.get({k}, 3)", "len(d)"], "float": ["0.5", "x * 0.5", "d[{k}]"], "list": ["[x]", "d[{k}]", "[]"], "set": ["{x}", "d[{k}]"], "lambda: 3": ["x", "d[{k}]"]}


def program(r):
    """Functions with random statements on one or two dicts"""
    out = []
    for n in range(4):
        kind, lines, two = r.choice(list(MAKERS)), [], r.random() < .3
        typed = r.random() < .5
        key = lambda: r.choice(["x", "x % 3", "x + 1", "y", "0"]) if typed or r.random() < .9 else r.choice(["str(x)", "(x, y)", "None"])
        for _ in range(r.randint(1, 5)):
            k, v, d = key(), r.choice(MAKERS[kind]).replace("{k}", key()), "e" if two and r.random() < .5 else "d"
            s = [f"{d}[{k}] = {v}", f"{d}[{k}] {'|' if kind == 'set' else '+'}= {v}", f"{d}[{k}]", f"{d}.pop({k}, None)", f"if {k} in {d}: del {d}[{k}]", f"s.append(len({d}))", f"s.append({d}.get({k}))",
                 f"s.append({d}[{k}])", f"{d}.setdefault({k}, {v})", f"if len({d}) > 4: {d}.clear()", f"s.append(sorted({d}, key=str))", f"if not {d}: s.append(x)", f"del {d}[{k}]"]
            s += [f"{d}[{k}].append({r.choice('xy')})", f"{d}[{k}] += [x, y]"] * 3 if kind == "list" else [f"{d}[{k}].add({r.choice('xy')})"] * 4 if kind == "set" else [f"{d}[{k}] += {v}", f"{d}[{k}] -= {v}"] * 2
            lines.append(r.choice(s[:-1] if r.random() < .9 else s))
        t = {"lambda: 3": "int"}.get(kind, kind) + ("[int]" if kind in ("list", "set") else "")
        if kind == "list" and typed and r.random() < .6:          # a variable has one of the lists as well
            for _ in range(r.randint(1, 3)):
                lines.insert(r.randint(0, len(lines)), r.choice(["a.append(x)", f"a = d[{key()}]", f"d[{key()}] = a", "s.append(len(a))"]))
            lines.insert(0, "if not s: a = d[x]; s.append(0)")
        count = kind == "int" and r.random() < .5
        if count:
            lines = [l for l in lines if "del " not in l] + ["s.append(d.most_common(2))"] * (r.random() < .2)
        make = f"{': defaultdict[int, %s]' % t if typed else ''} = defaultdict({kind})" if not count else f"{': collections.Counter[int]' if typed else ''} = collections.Counter({r.choice(['', '[y, 0]', '(x % 2 for x in xs)'])})"
        end = r.choice(["return d, s", "return d", "return s, len(d)", "return sorted(d.items(), key=str), s", "return list(d.values()), s", "return [(k, v) for k, v in d.items()]"])
        out.append(f"def f{n}(xs: list[int], y: int):\n    s = []\n    d{make}\n" + (f"    e{make}\n" if two else "") + "    for x in xs:\n" + "".join(f"        {l}\n" for l in lines) + f"    {end}")
    return "\n".join(out)


def show(v):
    """With the types, factories and the order, and with which objects are the same"""
    seen = {}

    def go(v):
        if isinstance(v, (list, dict, set)):
            if id(v) in seen:
                return f"#{seen[id(v)]}"
            seen[id(v)] = len(seen)
        t = type(v).__name__
        if isinstance(v, dict):
            f = getattr(v, "default_factory", None)
            return f"{t}<{getattr(f, '__name__', f)} {f() if f else ''}>" + str([(go(k), go(x)) for k, x in v.items()])
        return f"{t}({', '.join(map(go, v))})" if isinstance(v, (list, tuple)) else f"{t}:{sorted(v, key=str) if isinstance(v, set) else v if not callable(v) else v.__name__}"
    return go(v)


def run(source, calls, native, folder=[tempfile.mkdtemp(prefix="fp_dd_"), 0]):
    folder[1] += 1
    name = f"dd{folder[1]}"
    path = os.path.join(folder[0], name + ".py")
    t = ast.parse(source)
    mark = "".join("@native\n" + ast.unparse(s) + "\n" if isinstance(s, ast.FunctionDef) else ast.unparse(s) + "\n" for s in t.body)
    with open(path, "w") as f:
        f.write(HEAD + ("" if native else "native = lambda f: f\n") + ("__fastpy_exact__ = True\n" if native else "") + mark.replace("    def f(self", "    @native\n    def f(self"))
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    out = []
    for c in calls:
        for _ in range(3):
            try:
                out.append(show(eval(c, vars(m))))
            except Exception as e:
                out.append(f"{type(e).__name__}: {e}")
    return out


def main(seed, count):
    ok = 0
    for source, calls, found in FIXED:
        t = ast.parse(HEAD + source)
        new, _, used = defaults.simplify(t)
        assert (new is not t) == bool(used) == found, f"found: {not found}\n{source}"
        a, b = run(source, calls, False), run(source, calls, True)
        assert a == b, f"{source}\nPython {a}\nhere   {b}"
        ok += 1
    r = random.Random(seed)
    for n in range(count):
        source = program(r)
        calls = [f"f{k}({[r.randint(-2, 4) for _ in range(r.randint(0, 9))]}, {r.randint(-1, 3)})" for k in range(4) for _ in range(3)]
        a, b = run(source, calls, False), run(source, calls, True)
        if a != b:
            k = next(k for k, (x, y) in enumerate(zip(a, b)) if x != y)
            sys.exit(f"program {n} of seed {seed}: {calls[k // 3]}\n{source}\nPython {a[k]}\nhere   {b[k]}")
    from fastpy.core import units
    native = units.stats["functions"]
    assert native > 1.5 * count, f"only {native} functions were compiled"
    # the name gets another meaning while the program runs
    source = "def f(n: int):\n    d = defaultdict(int)\n    d[n] += 1\n    return d"
    m = {"__name__": "changed"}
    path = os.path.join(tempfile.mkdtemp(prefix="fp_dd_"), "changed.py")
    with open(path, "w") as f:
        f.write(HEAD + "__fastpy_exact__ = True\n@native\n" + source + "\n@native\n" + source.replace("f(", "h(", 1).replace("defaultdict", "collections.defaultdict"))
    spec = importlib.util.spec_from_file_location("changed", path)
    m = sys.modules["changed"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for _ in range(3):
        assert show(m.f(1)) == "defaultdict<int 0>[('int:1', 'int:1')]", show(m.f(1))
    real, m.defaultdict = m.defaultdict, lambda x: {1: 41}
    assert m.f(1) == {1: 42}, m.f(1)
    m.defaultdict = real
    assert type(m.f(1)) is real
    m.int = lambda: 5
    assert m.f(1) == {1: 6}, m.f(1)
    del m.int
    assert m.f(1) == {1: 1}, m.f(1)
    import collections
    assert m.h(1) == {1: 1}
    try:
        collections.defaultdict = lambda x: {1: 41}
        assert m.h(1) == {1: 42} and m.f(1) == {1: 1}, m.h(1)
    finally:
        collections.defaultdict = real
    assert type(m.h(1)) is real
    print(f"test_defaultdict: {ok} cases, {count} random programs, {native} functions compiled, changes from outside ok")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1, int(sys.argv[2]) if len(sys.argv) > 2 else 60)
