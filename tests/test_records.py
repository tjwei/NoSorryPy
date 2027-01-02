"""@native on @dataclass: the same program with and without fastpy, with random fields, defaults and options.

python tests/test_records.py [SEED]"""
from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import tempfile

TYPES = {"int": ["3", "-7", "0"], "float": ["0.5", "-0.0", "2.0"], "bool": ["True", "False"], "str": ["'a'", "''", "'é'"], "list[int]": None, "dict[str, int]": None, "tuple[int, str]": None}


def make(r, k):
    """A class, the arguments for some objects of it, and what is done with them"""
    frozen = r.random() < .4
    opts = [x for x in (["frozen=True"] if frozen else []) + (["order=True"] if r.random() < .5 else []) + (["eq=False"] if r.random() < .1 else []) + (["slots=True"] if r.random() < .2 else []) + (["unsafe_hash=True"] if r.random() < .1 else [])]
    if "eq=False" in opts and "order=True" in opts:
        opts.remove("order=True")
    fields, default, lines = [], False, []
    for i in range(r.randrange(0, 5)):
        t = r.choice(list(TYPES))
        default = default or r.random() < .4
        d, e = None, ""
        if default:
            if TYPES[t]:
                d = r.choice(TYPES[t])
                e = f" = {d}" if r.random() < .7 else f" = field(default={d}{', compare=False' if r.random() < .5 else ''})"
            elif t == "tuple[int, str]":
                e = " = (1, 'x')"
            else:
                e = f" = field(default_factory={'list' if t[0] == 'l' else 'dict'})" if r.random() < .7 else f" = field(default_factory=lambda: {'[1, 2]' if t[0] == 'l' else '{}'})"
        fields.append((f"f{i}", t, bool(default)))
        lines.append(f"    f{i}: {t}{e}")
    post = not frozen and r.random() < .3
    if post:
        lines += ["    extra: int = field(init=False)", "    def __post_init__(self):", "        log.append('post')", f"        self.extra = {len(fields)}"]
    if r.random() < .3:
        lines.append("    KIND: ClassVar[int] = 4")
    if r.random() < .4:
        lines += ["    def size(self) -> int:", "        return " + (" + ".join(f"len(self.{n})" for n, t, _ in fields if t not in ("int", "float", "bool")) or "7")]
        sized = True
    else:
        sized = False
    name = f"C{k}"
    text = ["@native", f"@dataclass({', '.join(opts)})" if opts else "@dataclass", f"class {name}:", *(lines or ["    pass"])]

    def value(t):
        return r.choice(TYPES[t]) if TYPES[t] else {"l": r.choice(["[]", "[1]", "[1, 2]"]), "d": r.choice(["{}", "{'a': 1}"]), "t": r.choice(["(1, 'x')", "(1, 'y')", "(0, 'x')"])}[t[0]]

    def call():
        have = [f for f in fields if not f[2] or r.random() < .5]
        cut = next((i for i, f in enumerate(fields) if f not in have), len(fields))
        pos = [f for f in have if fields.index(f) < cut and r.random() < .8]
        pos = pos[:next((i for i, f in enumerate(pos) if fields[i] != f), len(pos))]
        rest = [f for f in have if f not in pos]
        r.shuffle(rest)
        return f"{name}({', '.join([value(t) for _, t, _ in pos] + [f'{n}={value(t)}' for n, t, _ in rest])})"
    text += ["@native", f"def work{k}(out: list[str]) -> None:"]
    for j in range(3):
        a, b = call(), call()
        text += [f"    a = {a}", f"    b = {b}", "    out.append(repr(a))", "    if a == b: out.append('eq')", "    if a != b: out.append('ne')", "    if a == a: out.append('same')"]
        if "order=True" in opts:
            text += [f"    if a {op} b: out.append('{op}')" for op in ("<", "<=", ">", ">=")]
        text += [f"    out.append(str(a.{n}))" for n, _, _ in fields] + (["    out.append(str(a.size()))"] if sized else [])
        if not frozen:
            text += [f"    b.{n} = {value(t)}" for n, t, _ in fields if r.random() < .5] + ["    out.append(repr(b))"]
    if fields and not any(t[:4] in ("list", "dict") for _, t, _ in fields) and (frozen and "eq=False" not in opts or "unsafe_hash=True" in opts):
        text += [f"    out.append(str(hash({call()}) == hash({call()})))"]
    text += [f"def more{k}(out):", f"    a = {call()}", f"    b = {call()}", "    out.append((repr(a), a == b, a != b, [(f.name, str(f.type)) for f in fields(a)], a.__match_args__, asdict(a), copy.deepcopy(a) == a, replace(a) == a))",
             f"    try: {name}(1, 2, 3, 4, 5, 6, 7)", "    except TypeError as e: out.append(str(e))", f"    try: {name}(wrong=3)", "    except TypeError as e: out.append(str(e))",
             f"    class Below({name}): pass", "    c = Below(**{f.name: getattr(a, f.name) for f in fields(a) if f.init})", "    out.append((a == c, c == a, c != a, repr(c)))",
             "    try: hash(a); out.append('hash')", "    except TypeError as e: out.append(str(e))"]
    if fields:
        text += [f"    try: a.{fields[0][0]} = b.{fields[0][0]}; out.append(repr(a))", "    except Exception as e: out.append((type(e).__name__, str(e)))"]
    return "\n".join(text) + "\n"


def main(seed, count=14):
    r = random.Random(seed)
    parts = [make(r, k) for k in range(count)]
    for exact in False, True:
        head = f"from __future__ import annotations\nimport copy, json, sys, warnings\nfrom dataclasses import asdict, dataclass, field, fields, replace\nfrom typing import ClassVar\nfrom fastpy import native\n__fastpy_exact__ = {exact}\nwarnings.simplefilter('ignore')\nlog = []\n"
        tail = f"""
for k in range({count}):
    for f in globals()[f"work{{k}}"], globals()[f"more{{k}}"]:
        for _ in range(3):
            out = []
            try: f(out)
            except Exception as e: out.append((type(e).__name__, str(e)))
            print(k, f.__name__, out, len(log))
if "units" in sys.argv:
    from fastpy.core import units
    print({{k: v[:200] for k, v in units.why.items()}}, file=sys.stderr)
    print("compiled", sum(f"work{{k}}" not in units.why for k in range({count})), file=sys.stderr)
"""
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.py")
            open(p, "w").write(head + "".join(parts) + tail)
            runs = [subprocess.run([sys.executable, p, *a], capture_output=True, text=True, env={**os.environ, "FASTPY_MODE": m}) for m, a in (("off", []), ("native", ["units"]))]
            a, b = (re.sub(r"fastpy\.nlist_\w+", "list", re.sub(r"fastpy\.ndict_\w+", "dict", x.stdout)).splitlines() for x in runs)        # (the native list has a type of its own)
            if a != b or runs[0].stderr or runs[1].returncode:
                i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), 0)
                keep = os.path.join(tempfile.gettempdir(), "records_failed.py")
                open(keep, "w").write(head + "".join(parts) + tail)
                raise AssertionError(f"seed {seed} exact {exact}: {keep}\n  python {(a or [''])[i] if i < len(a) else ''}\n  fastpy {b[i] if i < len(b) else ''}\n{runs[0].stderr[-800:]}{runs[1].stderr[-1500:]}")
            n = int(runs[1].stderr.rsplit("compiled", 1)[1])
            assert n >= count * .6, f"only {n} of {count} are compiled: {runs[1].stderr[-3000:]}"
    print(f"test_records: ok, {count} classes")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10**6))
