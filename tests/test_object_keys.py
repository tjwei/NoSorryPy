"""Objects with an __eq__ of their own as keys of a dict and items of a set: random programs with and without fastpy.

python tests/test_object_keys.py [SEED]"""
import os
import random
import subprocess
import sys
import tempfile

CLASSES = {
    "R": "@native\n@dataclass(frozen=True)\nclass R:\n    x: int\n    y: int = 0\n",
    "S": "@native\n@dataclass(unsafe_hash=True)\nclass S:\n    x: int\n    y: int = field(default=0, compare=False)\n",
    "T": "@native\n@dataclass(frozen=True)\nclass T:\n    r: int\n    y: float | None = None\n    s: str = 'a'\n    @property\n    def x(self) -> int: return self.r\n".replace("    @property\n    def x(self) -> int: return self.r\n", ""),
    "H": "@native\nclass H:\n    x: int\n    y: int\n    def __init__(self, x: int, y: int = 0):\n        self.x = x; self.y = y\n    def __eq__(self, o: object) -> bool:\n        if not isinstance(o, H): return NotImplemented\n"
         "        return (self.x, self.y) == (o.x, o.y)\n    def __hash__(self) -> int: return hash((self.x, self.y))\n    def __repr__(self): return f'H{self.x, self.y}'\n",
    "C": "@native\nclass C:\n    x: int\n    y: int\n    def __init__(self, x: int, y: int = 0):\n        self.x = x; self.y = y\n    def __eq__(self, o: object) -> bool:\n        return isinstance(o, C) and self.x == o.x\n    def __hash__(self) -> int: return self.x % 3\n"
         "    def __repr__(self): return f'C{self.x}'\n",
    "L": "@native\nclass L:\n    x: int\n    y: int\n    def __init__(self, x: int, y: int = 0):\n        self.x = x; self.y = y\n    def __eq__(self, o: object) -> bool:\n        log.append(('eq', self.x))\n        return isinstance(o, L) and self.x == o.x\n    def __hash__(self) -> int:\n"
         "        log.append(('hash', self.x))\n        return self.x % 3\n    def __repr__(self): return f'L{self.x}'\n",
    "N": "@native\n@dataclass(frozen=True)\nclass N:\n    a: R\n    x: int\n",
    "Z": "@native\n@dataclass(frozen=True)\nclass Z(R):\n    z: int = 1\n",
}
STEPS = ["d[{k}] = {i}", "d[{k}] = d.get({k}, 0) + {i}", "d[{k}] += 1", "if {k} in d: out.append('in')", "if {k} not in s: s.add({k})", "s.add({k})", "s.discard({k})", "out.append(str(d.get({k}, -1)))", "out.append(str(d.pop({k}, 7)))",
         "if {k} in d: del d[{k}]", "out.append(str(d.setdefault({k}, {i})))", "for q in d: out.append(str(q.{f}))", "for q, w in d.items(): out.append(str(q.{f} + w))", "t = {{{k}, {k}}}; out.append(str(len(s | t)) + str(len(s & t)) + str(len(s - t)))",
         "e = {{q: w + 1 for q, w in d.items()}}; out.append(str(len(e)))", "d[{k}] = len(d)", "u[({k}, {i})] = 1; out.append(str(len(u)))", "if ({k}, 1) in u: out.append('pair')", "p = {k}; d[p] = {i}; d[p] += p.{f}", "out.append(str(d[{k}]))",
         "s = set([{k}, {k}]); out.append(str(len(s)))", "o[{k}] = 1; o[None] = 2; out.append(str(len(o)))", "xs.append({k}); out.append(str(xs.index({k})) + str(xs.count({k})))", "if {k} in xs: out.append('list')",
         "d.update({{{k}: 5}})", "out.append(str(sorted(d.values())))", "g = frozenset([{k}]); out.append(str(g == frozenset(s)))"]


def program(r, exact):
    text = f"from __future__ import annotations\nimport warnings\nfrom dataclasses import dataclass, field\nfrom fastpy import native\n__fastpy_exact__ = {exact}\nwarnings.simplefilter('ignore')\nlog = []\n"
    z, changes = r.random() < .3, r.random() < .3
    text += "".join(v for k, v in CLASSES.items() if k != "Z" or z)
    runs = []
    for n in range(10):
        c = r.choice([x for x in CLASSES if x != "Z"])
        f = "r" if c == "T" else "x"

        def key():
            i = r.choice(["i % 5", "i % 3", "2", "n - i", "i"] + ["2**61 + i"] * (c != "C"))
            if c == "N":
                return f"N({r.choice(['R', 'Z'] if z else ['R'])}({i}), {r.choice(['i % 2', '1'])})"
            if c == "T":
                return f"T({i}{r.choice(['', ', 0.5', ', None', ', i * 0.5'])})"
            name = "Z" if c == "R" and z and r.random() < .4 else c
            return f"{name}({i}{r.choice(['', ', 1', ', i % 2'])})"
        text += f"@native\ndef f{n}(n: int, out: list[str]) -> None:\n    d: dict[{c}, int] = {{}}\n    s: set[{c}] = set()\n    u: dict[tuple[{c}, int], int] = {{}}\n    o: dict[{c} | None, int] = {{}}\n    xs: list[{c}] = []\n    for i in range(n):\n"
        for _ in range(r.randrange(2, 7)):
            k = key()
            line = r.choice(STEPS + [f"p = {{k}}; p.x = p.x + {r.choice(['1', 'n', '2**62'])}; d[p] = {{i}}; out.append(str(p in d) + str(p in s)); p.x -= 1; out.append(str(p in d))"] * 4 * (changes and c in "SHCL"))
            while "{k}" in line:                     # often the same key again
                line = line.replace("{k}", k if r.random() < .7 else key(), 1)
            text += "        " + line.replace("{{", "{").replace("}}", "}").replace("{i}", r.choice(["i", "1", "-i"])).replace("{f}", f).replace("; ", "\n        ") + "\n"
        text += f"    out.append(str(len(d)) + str(len(s)) + str([q.{f} for q in d]) + str(list(d.values())) + str([q.{f} for q in s]))\n"
        runs.append(f"f{n}")
    text += f"""
class Below(H):
    def __hash__(self): log.append('below'); return 1
def show(f, n):
    out = []; log.clear()
    try: f(n, out)
    except Exception as e: out.append((type(e).__name__, str(e)))
    print(f.__name__, n, out, log)
for f in {', '.join(runs)}:
    for n in 0, 1, 4, 11, 30: show(f, n)
@native
class Bad:                               # changes the dict while it is asked
    x: int
    def __init__(self, x: int): self.x = x
    def __hash__(self) -> int: return 1
    def __eq__(self, o: object) -> bool:
        if all_[1:]: all_.pop().clear()
        return self.x == o.x
all_ = [0]
@native
def bad(n: int, out: list[str]) -> None:
    d: dict[Bad, int] = {{}}
    for i in range(n): d[Bad(i)] = i
    all_.append(d)
    out.append(str(Bad(1) in d))
    out.append(str(len(d)))
show(bad, 3)
if __import__('sys').argv[1:]:
    from fastpy.core import units
    print({{k: v for k, v in units.why.items() if 'x.py' in v}}, file=__import__('sys').stderr)
    print("compiled", sum(x not in units.why for x in {runs!r}), file=__import__('sys').stderr)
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
                a, b = (subprocess.run([sys.executable, p, *x], capture_output=True, text=True, env={**os.environ, "FASTPY_MODE": m, "FASTPY_NOTES": "off", "PYTHONHASHSEED": str(seed % 1000)}) for m, x in (("off", []), ("native", ["x"])))
                keep = os.path.join(tempfile.gettempdir(), "keys_failed.py")
                if a.stdout != b.stdout or a.returncode or b.returncode:
                    open(keep, "w").write(text)
                assert not a.returncode, a.stderr
                for x, y in zip(a.stdout.splitlines(), b.stdout.splitlines()):
                    assert x == y, f"seed {seed} exact {exact}: {keep}\n  python {x}\n  fastpy {y}\n{b.stderr[-1500:]}"
                assert a.stdout == b.stdout and not b.returncode, f"seed {seed} exact {exact}: {keep}\n{b.stderr[-2500:]}"
                n += int(b.stderr.rsplit("compiled", 1)[1])
    assert n >= count * 20 * .3, f"only {n} of {count * 20} functions are compiled: {b.stderr[-2500:]}"
    print(f"test_object_keys: ok, {n} of {count * 20} functions compiled")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10**6))
