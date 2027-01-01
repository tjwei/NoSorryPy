"""Random code over str, bytes, tuple, list, dict, set and a class, compared with CPython; also looks for leaks.

python tests/fuzz_containers.py [first seed] [modules]"""
import gc
import importlib.util
import os
import random
import re
import signal
import sys
import tempfile
import warnings

HEAD = """from __future__ import annotations
from fastpy import native
@native
class Box:
    n: int
    name: str
    items: list[int]
    def __init__(self, n: int, name: str):
        self.n = n
        self.name = name
        self.items = [n, n + 1]
    def bump(self, k: int) -> int:
        self.n += k
        self.items.append(k)
        return self.n
    def __eq__(self, o: Box) -> bool:
        return self.n == o.n
@native
class Sub(Box):
    def bump(self, k: int) -> int:
        self.n -= k
        return self.n * 2
"""
SIG = "def f{}(k: int, s: str, t: tuple[int, str], xs: list[int], ws: list[str], d: dict[str, int], e: dict[int, str], u: set[int], b: Box, y: bytes) -> tuple[int, str]:"


def program(r):
    depth = [0]

    def num(d=0):
        c = ["k", "n", "t[0]", "len(s)", "len(d)", "len(u)", "len(xs)", "b.n", "len(b.items)", "len(y)", str(r.randrange(-3, 9))]
        if d < 2:
            c += [f"({num(d + 1)} {r.choice('+-*')} {num(d + 1)}) % 1009", f"xs[{num(d + 1)} % 4]", f"d.get({text(d + 1)}, {num(d + 1)})", f"d[{text(d + 1)}]", f"b.bump({num(d + 1)} % 5)",
                  f"ord({text(d + 1)}[0])", f"y[{num(d + 1)} % 3]", f"sum(xs)", f"max(xs)", f"{text(d + 1)}.find({text(d + 1)})", f"len({text(d + 1)})", f"int({cond(d + 1)})", f"xs.count({num(d + 1)})",
                  f"len({{*xs}})" if r.random() < .3 else "min(xs)", f"sum([i for i in xs if i > {num(d + 1)}])", f"len(sorted(u))"]
        return r.choice(c)

    def text(d=0):
        c = ["s", "t[1]", "w", "b.name", *map(repr, ["", "a", "ab", "é", "日本", "xyz a"])]
        if d < 2:
            c += [f"({text(d + 1)} + {text(d + 1)})[:12]", f"{text(d + 1)}[{num(d + 1)} % 5:]", f"str({num(d + 1)})", f"ws[{num(d + 1)} % 3]", f"{text(d + 1)}.upper()", f"'-'.join(ws)[:15]",
                  f"e.get({num(d + 1)}, {text(d + 1)})", f"{text(d + 1)}[::-1]", f"f'{{{num(d + 1)}}}:{{{text(d + 1)}}}'[:14]", f"{text(d + 1)}.replace('a', {text(d + 1)})[:12]", f"({text(d + 1)} if {cond(d + 1)} else {text(d + 1)})", f"{text(d + 1)}.strip()"]
        return r.choice(c)

    def cond(d=0):
        return r.choice([f"{num(2)} < {num(2)}", f"{num(2)} == {num(2)}", f"{text(2)} == {text(2)}", f"{text(2)} < {text(2)}", f"{text(2)} in d", f"{num(2)} in u", f"{num(2)} in xs", f"{text(2)} in {text(2)}", f"{num(2)} in e",
                         "not ws", "bool(u)", f"({num(2)}, {text(2)}) < t", f"b == Box({num(2)}, s)", "isinstance(b, Sub)", f"{text(2)} not in ws"])

    def block(pad, count):
        return [x for _ in range(count) for x in stmt(pad)]

    def stmt(pad):
        k = r.random()
        if k < .3:
            return [pad + r.choice([f"n = {num()}", f"w = {text()}", f"n += {num()}", f"t = ({num()}, {text()})", f"n, w = {num()}, {text()}", "n, w = t"])]
        if k < .65:
            return [pad + r.choice([f"xs.append({num()})", f"xs[{num()} % 5] = {num()}", f"ws.append({text()})", f"d[{text()}] = {num()}", f"d[{text()}] = d.get({text()}, 0) + 1", f"e[{num()}] = {text()}", f"u.add({num()})", f"u.discard({num()})",
                                    f"b.n = {num()}", f"b.name = {text()}", f"b = Box({num()}, {text()})", f"b = Sub({num()}, {text()})", f"xs = [i + {num(2)} for i in xs][:9]", f"n = d.pop({text()}, {num()})", f"ws = [*ws, {text()}][-6:]",
                                    f"u = {{i % 7 for i in xs}}", f"n = xs.pop()", f"xs.sort()", f"d[{text()}] += 1", f"del xs[{num()} % 3]", f"u |= {{{num()}, 3}}", f"xs = b.items", "b.items = xs[:4]"])]
        if k < .8 and depth[0] < 2:
            depth[0] += 1
            out = [f"{pad}if {cond()}:", *block(pad + "    ", r.randrange(1, 3))]
            if r.random() < .5:
                out += [f"{pad}else:", *block(pad + "    ", 1)]
            depth[0] -= 1
            return out
        if depth[0] < 2:
            depth[0] += 1
            v, it = r.choice([("i", "list(xs)"), ("i", "range(3)"), ("i", "sorted(u)"), ("j, i", "enumerate(xs[:5])"), ("j, i", "zip(xs[:4], y)"), ("w, i", "[(w, len(w)) for w in ws[:4]]"), ("w", "ws[:4]"), ("w", "s"), ("w", "sorted(d)")])
            out = [f"{pad}for {v} in {it}:", *block(pad + "    ", r.randrange(1, 3))]
            depth[0] -= 1
            return out
        return [f"{pad}n += 1"]
    return "\n".join([SIG, "    n = 0", "    w = s", *block("    ", r.randrange(3, 8)), "    return n, w"])


def arguments(m, r):
    words = ["", "a", "ab", "é", "日本", "xyz a", "b"]
    box = r.choice([m.Box, m.Sub])(r.randrange(5), r.choice(words))
    return [r.randrange(-3, 9), r.choice(words), (r.randrange(9), r.choice(words)), [r.randrange(-5, 99) for _ in range(r.randrange(6))], [r.choice(words) for _ in range(r.randrange(4))],
            {w: r.randrange(9) for w in words if r.random() < .5}, {i: r.choice(words) for i in range(6) if r.random() < .5}, {r.randrange(9) for _ in range(r.randrange(5))}, box, r.randbytes(r.randrange(5))]


def outcome(m, k, seed):
    a = arguments(m, random.Random(seed))
    try:
        v = getattr(m, f"f{k}")(*a)
    except (IndexError, KeyError, ValueError, OverflowError) as x:
        v = type(x).__name__, str(x).replace("list assignment index", "list index")
    b = a[8]
    return repr((v, a[1:8], (type(b).__name__, b.n, b.name, list(b.items)), a[9]))


def load(name, src, folder):
    path = os.path.join(folder, name + ".py")
    with open(path, "w") as out:
        out.write(src)
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


class Endless(BaseException):
    pass


def endless(*_):
    raise Endless


def main(first=0, count=6, size=12):
    warnings.simplefilter("ignore", RuntimeWarning)     # a list of ints stored in a field is copied into native storage
    from fastpy import engine
    calls = bad = errors = skipped = 0
    old = []
    with tempfile.TemporaryDirectory() as folder:
        for seed in range(first, first + count):
            r = random.Random(seed)
            src = HEAD + "\n".join("@native\n" + program(r).replace("f{}", f"f{k}") for k in range(size))
            want = load(f"plain{seed}", re.sub("(?m)^@native$", "", src), folder)
            signal.signal(signal.SIGALRM, endless)
            signal.setitimer(signal.ITIMER_REAL, 8)
            try:
                for k in range(size):
                    for s in range(25):
                        outcome(want, k, s)
            except Endless:                          # a list that grows while the program goes through it
                skipped += 1
                continue
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            got = load(f"native{seed}", src, folder)
            for k in range(size):
                for s in range(25):
                    x, y = outcome(want, k, s), outcome(got, k, s)
                    calls += 1
                    errors += "Error'" in x
                    if x != y:
                        bad += 1
                        if bad < 4:
                            print(f"seed {seed} f{k} arguments {s}\n  CPython {x}\n  fastpy  {y}\n" + src.split("@native\n")[k + 3])
                        break
            unit = engine.Unit.of(vars(got))
            old += [f"{seed}:{i.name}" for f, i in unit.fns.items() if f not in unit.core]

            def blocks():
                for k in range(size):
                    for s in range(8):
                        outcome(got, k, s)
                gc.collect()
                return sys.getallocatedblocks()
            for _ in range(50):                      # free lists and caches fill up slowly, also in plain Python
                blocks()
            grown = []
            for _ in range(3):                       # a leak in only one of the calls would add 41 every time
                a = blocks()
                for _ in range(40):
                    blocks()
                grown.append(blocks() - a)
            if min(grown) >= 41:
                bad += 1
                print(f"seed {seed}: leak, 41 rounds of {size * 8} calls lose {grown} blocks")
    print(f"fuzz_containers {first}-{first + count - 1}: {calls} calls, {errors} errors raised, {bad} bad, {skipped} modules that do not end; not in fastpy/core: {len(old)} {old[:8]}")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(*map(int, sys.argv[1:]))))
