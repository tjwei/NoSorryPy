"""class P(NamedTuple): random programs with and without fastpy, in both modes.

python tests/test_named_tuples.py [SEED [COUNT]]"""
import os
import random
import subprocess
import sys
import tempfile

CLASSES = '''
class P(NamedTuple):
    x: int
    y: float = 0.5
    def norm(self) -> float: return self.x * 2 + self.y
class Q(NamedTuple):
    """with everything"""
    s: str
    p: P
    o: int | None = None
    t: tuple[int, str] = (1, "a")
    N = 3
    @property
    def both(self): return self.s, self.o
class Tree(NamedTuple):
    v: int
    left: Tree | None = None
    right: Tree | None = None
class Show(NamedTuple):
    a: int
    b: object = None
    def __repr__(self): log.append(self.a); return f"<{self.a}>"
class Odd(NamedTuple):
    a: int
    def __eq__(self, o): log.append("eq"); return True
    def __hash__(self): return 1
'''
# {p}: a P, {q}: a Q, {i}: an int
LINES = ["p = {p}", "r = p; p = {p}; out.append(str(r) + str(p))", "out.append(str({p}.x))", "out.append(repr(p))", "ps.append({p})", "ps.append(p)", "a, b = p; out.append(str(a + b))",
         "out.append(str(p[0]) + str(p[-1]))", "out.append(str(len(p)))", "out.append(str({p} == {p}) + str({p} < {p}))", "out.append(str(p == (p.x, p.y)))", "out.append(str((p.x, p.y) == p))",
         "d[{p}] = {i}", "d[p] = d.get(p, 0) + 1", "if p in d: out.append('in')", "for e in ps: out.append(str(e.x))", "for x, y in ps: out.append(str(x * y))", "out.append(str(sum([e.y for e in ps], 0.0)))",
         "s.add(p); out.append(str(len(s)) + str({p} in s))", "out.append(str(p.norm()))", "out.append(str(p._replace(x={i})))", "out.append(str(p._asdict()))", "out.append(f'{{p}} {{p.x}} {{p!r}}')",
         "q = {q}; out.append(str(q.p.x) + q.s + str(q.o) + str(q.t[0]))", "q = {q}; out.append(str(q))", "q = {q}; out.append(str(q.N) + str(q.both))", "q = {q}; ps.append(q.p); p = q.p", "p = give({i}, p)",
         "out.append(str(take(p)))", "out.append(str(take({p})))", "p, r = {p}, p; out.append(str(p) + str(r))", "out.append(str(isinstance(p, P)) + str(isinstance(p, tuple)) + type(p).__name__)",
         "o = p if {i} % 2 else None; out.append(str(o)); out.append('none' if o is None else str(o.x))", "ps = sorted(ps); out.append(str(ps))", "if ps: p = ps[{i} % len(ps)]", "if ps: p = ps.pop()",
         "out.append(str(max(ps, default=p)))", "ps.sort(key=lambda e: -e.x); out.append(str(ps))", "ps = [P(e.x + 1, e.y) for e in ps]; out.append(str(ps))", "ps[:] = [e for e in ps if e.x % 2]",
         "out.append(str(Tree({i}, Tree(1), None)))", "t = Tree({i}, Tree(2, None, Tree(3))); out.append(str(t.left.v if t.left else 0))", "w = Show({i}); out.append(str(w.a)); out.append(str(w)); out.append(f'{{w}}')",
         "w = Show({i}, [1]); out.append(str(w.b)); out.append(str([w]))", "z = Odd({i}); out.append(str(z.a) + str(z == 3))", "ps.extend([p, {p}]); out.append(str(ps.count(p)) + str(ps.index(p)))",
         "for k, v in d.items(): out.append(str(k.x + v))", "out.append(str(p + (1,)) + str(p[:1]) + str(type(p[:2]).__name__))", "out.append(str(hash(p) == hash((p.x, p.y))))", "out.append(str(list(p)) + str(tuple(p)))",
         "x = ps; x.append(p); out.append(str(x[-1] is p))", "r = p; out.append(str(r is p))", "h = [p]; out.append(str(h[0] is p))", "anything(p, out)", "out.append(str(kind(p)))", "del p; p = {p}",
         "try: out.append(str(P({i}, 1.5, 2)))\nexcept TypeError as e: out.append(str(e))", "try: out.append(str(P(y=1.5)))\nexcept TypeError as e: out.append(str(e))", "for j, e in enumerate(ps): out.append(str(j + e.x))",
         "u: dict[str, P] = {{}}; u['a'] = p; out.append(str(u['a'].y) + str(u))", "out.append(','.join([str(e) for e in ps]))", "for e, g in zip(ps, ps[1:]): out.append(str(e.x - g.x) + str(e < g))", "p = P(p.x + 1, p.y)",
         "lst = [p] * 2; out.append(str(lst) + str(lst[0] is lst[1]))", "p = back(p); out.append(str(p))", "try: p.x = 3\nexcept AttributeError as e: out.append(type(e).__name__)", "if p: out.append('true')",
         "r = p if {i} % 2 else (1, 2.5); out.append(str(r))", "m = [p, (1, 2.5)]; out.append(str(m))", "m = [(1, 2.5)]; m.append(p); out.append(str(m))", "r = (1, 2.5); r = p; out.append(str(r) + str(r[0]))",
         "ps.append((1, 2.5)) if {i} < 0 else None; out.append(str(ps[-1:]))", "u = {{(1, 2.5): 1}}; out.append(str(u.get(p)) + str(p in u)); u[p] = 2; out.append(str(u))"]
# in exact mode also values that do not fit
WIDE = ["p = P(2**70, 1.5); out.append(str(p.x + 1))", "p = P({i}, 2); out.append(str(p) + str(p.y))", "p = P('a', None); out.append(str(p) + str(p.x))", "p = P({i}, 0.5); p = P(p.x * 2**62, p.y); out.append(str(p))",
        "ps.append(P(2**64)); out.append(str(ps[-1].x))", "p = P(True); out.append(str(p.x))"]


def program(r, exact):
    text = f"from __future__ import annotations\nfrom typing import NamedTuple\nfrom fastpy import native\n__fastpy_exact__ = {exact}\nlog = []\n{CLASSES}"
    text += '''
class Below(P):
    def norm(self): return -1.0
def anything(p, out): out.append((type(p).__name__, p, p.x))
@native
def kind(p: object) -> str: return type(p).__name__
@native
def take(p: P) -> float: return p.x + p.y
@native
def give(i: int, p: P) -> P: return P(i, 2.5) if i % 3 else p
@native
def back(p: P) -> P: return p
'''
    runs = []
    for n in range(12):
        def p():
            return r.choice(["P({i})", "P({i}, 1.5)", "P(x={i})", "P({i}, y=0.25)", "P(y=0.75, x={i})", "P({i} % 3, {i} * 0.5)", "P(*(1, 2.5))"][:7 if exact else 6])

        def q():
            return r.choice(["Q('s', {p})", "Q(str({i}), {p}, {i})", "Q('b', {p}, None, (2, 'z'))", "Q(s='a', p={p}, o={i})"])
        text += f"@native\ndef f{n}(n: int, ps: list[P], out: list[object]) -> None:\n    d: dict[P, int] = {{}}\n    s: set[P] = set()\n    p = P(7)\n    for i in range(n):\n"
        for _ in range(r.randrange(2, 8)):
            line = r.choice(LINES + WIDE * exact)
            for what, by in ("{q}", q), ("{p}", p):
                while what in line:
                    line = line.replace(what, by(), 1)
            while "{i}" in line:
                line = line.replace("{i}", r.choice(["i", "1", "-i", "(n - i)"]), 1)
            for l in line.replace("{{", "{").replace("}}", "}").split("\n"):
                text += "".join("        " + x + "\n" for x in l.split("; ")) if ": " not in l or l.startswith(("out", "u:", "p", "d", "q", "s", "t =", "o =", "w", "l")) else "        " + l + "\n"
        text += "    out.append((str(d), str(sorted(s)), p))\n"
        runs.append(f"f{n}")
    text += f"""
def show(f, n, *more):
    out = []; log.clear(); ps = [P(3, 1.0), P(1, 2.0), *more]
    try: f(n, ps, out)
    except Exception as e: out.append((type(e).__name__, str(e)))
    print(f.__name__, n, out, ps, log)
for f in {', '.join(runs)}:
    for n in 0, 1, 4, 9: show(f, n)
    if {exact}: show(f, 3, Below(4, 1.0)); show(f, 3, P(2**65, 1.0)); show(f, 2, (1, 2.0))
@native
def later(n: int) -> str:
    a = P(n); return str(a) + str(a.x) + str(a == P(n)) + str(P(n))
print(later(1))
if __import__('sys').argv[1:]:
    from fastpy.core import units
    print({{k: v for k, v in units.why.items() if 'x.py' in v}}, file=__import__('sys').stderr)
    print("compiled", sum(x not in units.why for x in {runs!r}), file=__import__('sys').stderr)
what = {r.randrange(5)}                  # the class is changed
if what == 0: P.__eq__ = lambda a, b: False
if what == 1: P.__repr__ = lambda a: "other"
if what == 2: P.x = property(lambda a: 99)
if what == 3: P.__new__ = lambda c, *a: (5,)
if what == 4: globals()['P'] = NamedTuple('P', [('y', int), ('x', object)]); P.__new__.__defaults__ = (4,)
try: print(later(1))
except Exception as e: print(type(e).__name__)
"""
    return text


def main(seed, count=4):
    r, n = random.Random(seed), 0
    for _ in range(count):
        for exact in False, True:
            text = program(r, exact)
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "x.py")
                open(p, "w").write(text)
                a, b = (subprocess.run([sys.executable, "-W", "ignore", p, *x], capture_output=True, text=True,
                                       env={**os.environ, "FASTPY_MODE": m, "FASTPY_NOTES": "off", "PYTHONHASHSEED": str(seed % 1000)}) for m, x in (("off", []), ("native", ["x"])))
                keep = os.path.join(tempfile.gettempdir(), f"named_failed_{seed}.py")
                if a.stdout != b.stdout or a.returncode or b.returncode:
                    open(keep, "w").write(text)
                assert not a.returncode, a.stderr
                for x, y in zip(a.stdout.splitlines(), b.stdout.splitlines()):
                    assert x == y, f"seed {seed} exact {exact}: {keep}\n  python {x}\n  fastpy {y}\n{b.stderr[-1500:]}"
                assert a.stdout == b.stdout and not b.returncode, f"seed {seed} exact {exact}: {keep}\n{b.stderr[-2500:]}"
                n += int(b.stderr.rsplit("compiled", 1)[1])
    print(f"test_named_tuples: ok, {n} of {count * 24} functions compiled")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10**6), *map(int, sys.argv[2:3]))
