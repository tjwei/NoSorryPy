"""Random functions that make, share and change objects: where theorems/effects.py says that there is no side effect, everything that existed before the call must
be the same afterwards.      python tests/fuzz_effects.py FIRST COUNT"""
import importlib.util
import os
import random
import sys
import tempfile
import warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastpy.theorems import effects  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)      # (lists that are copied into native ones)
HEAD = """from __future__ import annotations
from fastpy import native, typed
@native
class Node:
    v: int
    xs: list[int]
    next: Node | None
    kids: list[Node]
    def __init__(self, v: int, xs: list[int], next: Node | None) -> None:
        self.v = v
        self.xs = xs
        self.next = next
        self.kids = []
    def grow(self, k: int) -> int:
        self.xs.append(k)
        return len(self.xs)
    def total(self) -> int:
        return self.v + sum(self.xs)
K: list[int] = typed("list[int]", [1, 2, 3])
@native
def shared(a: list[int], b: list[int]) -> dict[int, list[int]]:
    return {1: b, 0: a}
def arguments(k):
    # in native storage: otherwise Python runs the functions that keep a list
    ints = lambda *x: typed("list[int]", list(x))
    p = Node(1, ints(4, 5), None)
    q = Node(k, ints(1, 2, 3), p)
    p.kids, q.kids = [q, p], [p]
    xs = ints(k, 1, 3)
    dl = shared(xs, ints(7, 8))
    return [xs, ints(*[1, 5, 9][k:]), [xs, ints(1), ints(2, 2)], typed("dict[int, int]", {1: 5, k: 6}), dl, {1, 2, k}, {"a", "b"}, q, [q, p], ["b", "a", "c"], frozenset((1, k)), k]
"""
TYPES = {"L": "list[int]", "LL": "list[list[int]]", "D": "dict[int, int]", "DL": "dict[int, list[int]]", "S": "set[int]", "SS": "set[str]", "O": "Node", "LO": "list[Node]", "LS": "list[str]", "F": "frozenset[int]", "T": "tuple[list[int], Node]"}
PARAMS = {"a": "L", "b": "L", "ll": "LL", "d": "D", "dl": "DL", "s": "S", "ss": "SS", "o": "O", "lo": "LO", "ls": "LS", "fs": "F"}
SIG = ", ".join(f"{x}: {TYPES[t]}" for x, t in PARAMS.items()) + ", n: int"
NEW = {"L": ("[n, 2]", "[]", "list({L})", "{L}[1:]", "sorted({L})", "{L} + {L}", "[x + 1 for x in {L}]", "[0] * 3", "sorted({S})", "[p.v for p in {LO}]"), "LL": ("[{L}]", "[[1], [n]]", "[[0] * 2 for i in range(3)]", "list({LL})", "{LL}[:1]", "[{L}, {L}]", "[list(x) for x in {LL}]", "[x for x in {LL}]"),
       "D": ("{{1: n}}", "dict({D})", "{D}.copy()", "{{x: 1 for x in {L}}}"), "DL": ("{{1: {L}}}", "{{0: [n]}}", "{DL}.copy()"), "S": ("{{1, n}}", "set({L})", "{S} | {S}", "{S} - {S}", "{S}.copy()"), "SS": ("{{'a', str(n)}}", "set({LS})", "{SS} & {SS}"),
       "O": ("Node(n, {L}, None)", "Node(1, [], {O})", "Node(2, [n], None)"), "LO": ("[{O}]", "[Node(i, [i], None) for i in range(3)]", "list({LO})", "[p for p in {LO} if p.v > 1]"), "LS": ("['x', str(n)]", "'a b'.split()", "sorted({SS})"), "F": ("frozenset({L})", "{F} | {F}"), "T": ("({L}, {O})",)}
OLD = {"L": ("{LL}[0]", "{O}.xs", "{DL}[1]", "{T}[0]", "{L}", "({L} if n > 1 else {L})", "K"), "LL": ("{LL}",), "D": ("{D}",), "DL": ("{DL}",), "S": ("{S}",), "SS": ("{SS}",), "O": ("{LO}[0]", "{O}", "{O}.kids[0]", "{T}[1]"), "LO": ("{LO}", "{O}.kids"), "LS": ("{LS}",), "F": ("{F}",), "T": ("{T}",)}
CHANGE = {"L": ("{}.append(n)", "{}[0] = 7", "{}.pop()", "{} += {L}", "{}.sort()", "{}.reverse()", "{}.extend({L})", "{}.insert(0, 3)", "del {}[0]", "{}[1:] = {L}", "{}.clear()", "{}[0] += 1", "{} *= 2", "{}.remove(1)"), "LL": ("{}.append({L})", "{}[0] = {L}", "{}[0].append(5)", "{}[0][0] = 9", "{}.pop()", "{} += {LL}"),
          "D": ("{}[n] = 4", "{}[1] += 1", "del {}[1]", "{}.pop(1)", "{}.update({D})", "{}.clear()", "{}.setdefault(8, 9)"), "DL": ("{}[2] = {L}", "{}[1].append(3)", "{}[0] = [1]", "{}.clear()"), "S": ("{}.add(n + 50)", "{} |= {S}", "{} ^= {S}", "{} -= {S}", "{} &= {S}", "{}.discard(1)", "{}.pop()", "{}.update({L})", "{}.intersection_update({L})", "{}.symmetric_difference_update({S})", "{}.clear()"), "SS": ("{}.add('q')", "{} |= {SS}", "{} ^= {SS}", "{}.remove('a')", "{}.pop()"),
          "O": ("{}.v = n", "{}.v += 1", "{}.xs = {L}", "{}.xs.append(6)", "{}.grow(n)", "{}.next = {O}", "{}.kids.append({O})", "{}.kids = {LO}", "{}.xs[0] = 8"), "LO": ("{}[0].v = 5", "{}.append({O})", "{}.pop()", "{}.reverse()", "{}[0] = {O}"), "LS": ("{}.append('z')", "{}[0] = 'y'", "{}.sort()", "{} += {LS}"), "F": ("{} |= {F}", "{} ^= {F}"), "T": ("{}[0].append(1)", "{}[1].v = 3")}
LOOK = ("r += len({L})", "r += {O}.total()", "r += {L}[0]", "r += sum({L})", "r += max({L})", "r += len({LL}[0])", "r += {D}.get(1, 0)", "r += len({S} & {S})", "r += 1 if 'a' in {SS} else 0", "r += len(','.join({LS}))", "r += len(str({O}.v) + 'x')", "r += 1 if n in {F} else 2")


def program(seed):
    r = random.Random(seed)
    out, made = [HEAD], []
    for k in range(14):
        have = {t: [x for x, u in PARAMS.items() if u == t] for t in TYPES}
        mine, count = [], 0
        calm = r.random() < .75                      # changes only what looks new
        body = []

        def fill(text):
            for t in TYPES:
                while "{" + t + "}" in text:
                    text = text.replace("{" + t + "}", r.choice(have[t]) if have[t] else NEW[t][0].replace("{L}", r.choice(have["L"])).replace("{O}", r.choice(have["O"])), 1)
            return text.replace("{{", "{").replace("}}", "}")

        def lines(pad, depth):
            nonlocal count
            for _ in range(r.randrange(2, 6)):
                c = r.random()
                if c < .45:
                    t = r.choice(list(TYPES))
                    new = r.random() < .7
                    count += 1
                    x = f"v{count}"
                    calls = [f for f, u in made if u == t]
                    e = f"{r.choice(calls)}({', '.join(r.choice(have[u]) for u in PARAMS.values())}, n)" if calls and r.random() < .3 else fill(r.choice([e for e in NEW[t] if depth == 0 or e != "[]"] if new else OLD[t]))
                    body.append(f"{pad}{x}: {TYPES[t]} = {e}" if depth == 0 else f"{pad}{x} = {e}")
                    if depth == 0:
                        have[t] = have[t] + [x]
                        if new:
                            mine.append((x, t))
                elif c < .75:
                    x, t = r.choice(mine) if calm and mine else r.choice([(y, t) for t, ys in have.items() for y in ys if not calm or y not in PARAMS] or [(None, None)])
                    if x:
                        body.append(pad + fill(r.choice(CHANGE[t]).replace("{}", x)))
                elif c < .85 and depth < 2:
                    if r.random() < .5:
                        body.append(f"{pad}for i{depth} in range(2):")
                        lines(pad + "    ", depth + 1)
                    else:
                        body.append(f"{pad}try:")
                        lines(pad + "    ", depth + 1)
                        body.append(f"{pad}except (IndexError, KeyError, ValueError):\n{pad}    r += 1")
                elif c < .92:
                    body.append(pad + fill("for p{0} in {LO}: r += p{0}.v".replace("{0}", str(depth))) if r.random() < .5 or calm else pad + fill("for q in {LL}: q.append(1)"))
                else:
                    body.append(pad + fill(r.choice(LOOK)))
            body.append(pad + "r += 1")
        lines("    ", 0)
        t = r.choice(["int", "int", *TYPES])
        out.append(f"@native\ndef f{k}({SIG}) -> {TYPES.get(t, 'int')}:\n    r = 0\n" + "\n".join(body) + f"\n    return {r.choice(have[t]) if have.get(t) else 'r' if t == 'int' else fill(NEW[t][0])}\n")
        if t != "int":
            made.append((f"f{k}", t))
    return "\n".join(out)


def one_by_one():
    """Programs in which every function does one change: to a parameter, or to something new that may hold parameters.  (In a longer function one change hides another.)"""
    of = {"L": "a", "LL": "ll", "D": "d", "DL": "dl", "S": "s", "SS": "ss", "O": "o", "LO": "lo", "LS": "ls", "F": "fs", "T": "t0"}

    def fill(text):
        for t, x in of.items():
            text = text.replace("{" + t + "}", x)
        return text.replace("{{", "{").replace("}}", "}")
    bodies = []
    for t in TYPES:
        for c in CHANGE[t]:
            if t != "T":
                bodies.append(fill(c.replace("{}", of[t])))
            for e in NEW[t] if t in ("LL", "DL", "O", "LO", "T") else ():
                bodies.append(f"v: {TYPES[t]} = {fill(e)}\n    " + fill(c.replace("{}", "v")))
    for k in range(0, len(bodies), 60):
        yield HEAD + "\n".join(f"@native\ndef f{j}({SIG}) -> int:\n    t0: tuple[list[int], Node] = (a, o)\n    {b}\n    return 0" for j, b in enumerate(bodies[k:k + 60])) + "\n"


def seen(x, memo):
    """What can be seen of an object: which it is, and what it holds"""
    if x is None or type(x) in (int, str, float, bool):
        return x
    if id(x) in memo:
        return id(x)
    memo[id(x)] = x
    if isinstance(x, dict) or "ndict" in type(x).__name__:
        return id(x), [(k, seen(v, memo)) for k, v in x.items()]
    if isinstance(x, (set, frozenset)):
        return id(x), sorted(x)
    if isinstance(x, (list, tuple)) or "nlist" in type(x).__name__:
        return id(x), [seen(v, memo) for v in x]
    return id(x), x.v, seen(x.xs, memo), seen(x.next, memo), seen(x.kids, memo)


ERRORS = IndexError, KeyError, ValueError, RecursionError, OverflowError


def load(src, name):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, name + ".py")
        with open(path, "w") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location(name, path)
        m = sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        try:
            m.f0(*m.arguments(0))                   # compiles all of them, while the file is there
        except ERRORS:
            pass
        return m


def changed(seed, src=None):
    """source, {function: does it change anything, when it is run?}"""
    src = src or program(seed)
    m = load(src, f"effects_{seed}")
    out = {}
    for n in [x for x in vars(m) if x[0] == "f" and x[1:].isdigit()]:
        out[n] = False
        for k in range(3):
            args, memo = [m.arguments(k), m.K], {}
            before = seen(args, memo)                # (memo: nothing that was there goes away, so that no address is used again)
            try:
                getattr(m, n)(*args[0])
            except ERRORS:
                pass
            out[n] |= before != seen(args, {})
        m.K[:] = [1, 2, 3]
    return src, out


def main(first, count):
    bad = proved = quiet = total = 0
    for seed in range(first, first + count):
        src, real = changed(seed)
        ps, diags = effects.proofs(src, soft=True)
        if ps is None:
            print(f"seed {seed}:", *(d for d in diags if d.severity == "error"), sep="\n")
            bad += 1
            continue
        for n, ch in real.items():
            total += 1
            quiet += not ch
            proved += not ps[n].why
            if ch and not ps[n].why:
                bad += 1
                print(f"seed {seed}: {n} is said to have no side effect, but it changes something")
    print(f"fuzz_effects: {count} modules, {total} functions, {quiet} change nothing, {proved} of them proved, {bad} wrong")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(int(sys.argv[1]), int(sys.argv[2]))))
