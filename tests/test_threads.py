"""`thread_safe`: what is proved, what is not and why, and that Lean accepts the proofs (and no wrong ones).  python tests/test_threads.py [--no-lean]"""
import subprocess
import sys

from fastpy import native
from fastpy.engine import NotProved
from fastpy.theorems import claims, threads

failed = 0


def expect(what, good):
    global failed
    if not good:
        failed += 1
        print("FAILED:", what)


SRC = '''from fastpy import buffer, native
total: int = 0
PAIR: tuple[int, int] = (1, 2)
@native
class Acc:
    n: int
    seen: list[int]
    def __init__(self, n: int) -> None:
        self.n = 0
        self.seen = [0] * n
    def add(self, x: int) -> None:
        self.n += x
        self.seen[x % len(self.seen)] += 1
@native
class Loud:
    n: int
    def __del__(self) -> None:
        print("gone")
@native
class Link:
    n: int
    next: "Link | None"
@native
class Loudly:
    it: "Loud | None"
@native
def maybe_loud(n: int) -> int:
    x = Loudly(Loud(n))
    return 0 if x.it is None else x.it.n
@native
def numbers(n: int) -> int:
    return sum(i * i for i in range(n))
@native
def objects(n: int) -> int:
    a = Acc(8)
    for i in range(n):
        a.add(i)
    return a.n + a.seen[0]
@native
def nested(n: int) -> int:
    m = [[0] * n for _ in range(n)]
    m.append(m[0])
    return len(m)
@native
def recursive(n: int) -> int:
    xs = [n]
    return xs[0] + recursive(n - 1) if n else 0
@native
def takes(xs: list[int]) -> int:
    return len(xs)
@native
def through(n: int) -> int:
    return takes([n] * 3)
@native
def changes(xs: list[int]) -> None:
    xs.append(1)
@native
def row(m: list[list[int]]) -> int:
    r = m[0]
    r[0] = 1
    return 0
@native
def kept(xs: list[int]) -> int:
    a = [[0], [1]]
    a[0] = xs
    for b in a:
        b[0] = 5
    return 0
@native
def first(a: Acc) -> list[int]:
    return a.seen
@native
def looks(a: Acc, k: int) -> int:
    s = 0
    for x in first(a):
        s += x * k
    return s + a.n
@native
def back(a: Acc) -> int:
    first(a)[0] = 1
    return 0
@native
def fill(a: list[int], k: int) -> None:
    for i in range(len(a)):
        a[i] = k
@native
def through_changes(xs: list[int]) -> int:
    fill(xs, 3)
    return 0
@native
def swapped(xs: list[int], n: int) -> int:
    ys = [0] * 5
    for i in range(n):
        xs, ys = ys, xs
        ys[0] = i
    return 0
@native
def table(m: list[list[int]], k: int) -> int:
    out = [0] * k
    for r in m:
        for i in range(k):
            out[i] += r[i]
    return out[0]
@native
def views(xs: buffer[float], n: int) -> float:
    s = 0.0
    for i in range(n):
        s += xs[i]
    return s
@native
def sets(xs: buffer[float]) -> None:
    xs[0] = 1.0
@native
def words(d: dict[str, int]) -> int:
    return len(d)
@native
def tables(n: int, d: dict[int, int], s: set[int]) -> int:
    e: dict[tuple[int, int], float] = {}
    t: set[tuple[int, int]] = set()
    for i in range(n):
        e[i % 3, d.get(i, 0)] = i * 0.5
        if i in s:
            t.add((i, i))
    return len(e) + len(t)
@native
def dict_changes(d: dict[int, int]) -> int:
    d[1] = 2
    return 0
@native
def set_changes(s: set[int]) -> int:
    s.discard(1)
    return 0
@native
def in_dict(xs: list[int]) -> int:
    d = {1: xs, 2: [1]}
    d[2][0] = 5
    return 0
@native
def constant(k: int) -> int:
    xs = [(k, 1)]
    xs.append(PAIR)
    return len(xs)
@native
def text_keys(n: int) -> int:
    d: dict[str, int] = {}
    return len(d)
@native
def gives(n: int) -> list[int]:
    return [n]
@native
def prints(n: int) -> int:
    print(n)
    return n
@native
def module(n: int) -> int:
    global total
    total += n
    return total
@native
def loud(n: int) -> int:
    x = Loud(n)
    return x.n
@native
def link(n: int) -> int:
    return Link(n, None).n
@native
def deep(n: int) -> int:
    return prints(n) + 1
@native
def text(n: int) -> int:
    return len(str(n))
@native
def count(t: str) -> dict[str, int]:
    d: dict[str, int] = {}
    for w in t.lower().split():
        d[w] = d.get(w, 0) + 1
    return d
@native
def shown(x: float, xs: list[str]) -> str:
    return f"{x:>8.2f} {len(xs)}" + ", ".join(sorted(xs))
@native
def gives_back(xs: list[list[int]]) -> list[int]:
    ys = [xs[0], [1]]
    return ys[0]
@native
def coded(t: str) -> int:
    return len(t.encode())
@native
def groups(ws: list[str]) -> dict[str, list[str]]:
    d: dict[str, list[str]] = {}
    for w in ws:
        d.setdefault(w[:1], []).append(w)
    for k, v in d.items():
        v.append(k)
    return d
@native
def group_read(d: dict[str, list[int]], e: dict[str, str]) -> int:
    n = len(set(d)) + len(set(set(d)))
    for k, v in d.items():
        n += sum(v) + len(e.get(k, ""))
    return n
@native
def group_changes(d: dict[str, list[int]]) -> int:
    for v in d.values():
        v.append(1)
    return len(d)
@native
def group_changes_items(d: dict[str, list[int]]) -> int:
    for k, v in d.items():
        v[0] = 1
    return len(d)
@native
def group_changes_one(d: dict[str, list[int]]) -> int:
    x = d.get("a")
    if x is not None:
        x.append(1)
    return len(d)
@native
def group_sets(d: dict[str, str]) -> int:
    d["a"] = "b"
    return len(d)
@native
def group_holds(d: dict[str, list[int]], xs: list[int]) -> int:
    e: dict[str, list[int]] = {}
    e["a"] = xs
    e["a"].append(1)
    return len(d)
@native
def group_key(t: str) -> int:
    e: dict[str, list[int]] = {}
    e[t] = [1]
    e[t].append(2)
    return len(e[t])
@native
def group_any(t: str) -> int:
    d: dict[str, object] = {}
    return len(d)
@native
def in_order(xs: list[tuple[int, int]]) -> int:
    return sorted(xs)[0][0]
@native
def in_order_any(n: int) -> int:
    xs = [[i, n] for i in range(n)]
    xs.sort()
    return xs[0][0]
@native
def several(n: int) -> tuple[int, list[int], str]:
    return n, [i for i in range(n)], "done"
@native
def several_given(xs: list[int]) -> tuple[int, list[int]]:
    return len(xs), xs
@native
def percent(n: int, x: float, s: str) -> str:
    return "%05d|%-8s|%.2f%%" % (n, s, x)
@native
def percent_any(s: str, n: int) -> str:
    return s % n
@native
def percent_repr(s: str) -> str:
    return "%r" % s
@native
def raw(b: bytes, n: int) -> tuple[bytes, int, str, list[bytes]]:
    c = bytes([x ^ 255 for x in b]) + b"!" * n
    return c[1:-1], b.find(b"a") + int(n in b) + int(b < c), b.upper().decode(), sorted(b.split(b","))
@native
def raw_codec(s: str) -> bytes:
    return s.encode("latin-1")
@native
def raw_repr(b: bytes) -> str:
    return repr(b)
@native
def parts_in(n: int) -> list[str]:
    xs = [str(i) for i in range(n)]
    xs[1:3] = ["a", "b", "c"]
    xs[:0] = xs
    del xs[::2]
    return xs
@native
def parts_given(xs: list[int]) -> int:
    xs[1:3] = [1]
    return len(xs)
@native
def parts_any(xs: list[int]) -> list[int]:
    ys = [0] * 9
    ys[2:4] = xs[::-1]
    ys[:2] = ys[3:] + xs[1:]
    return ys
@native
def by_key(words: list[str], k: int) -> tuple[list[str], str, list[tuple[str, int]]]:
    ws = sorted(words, key=len, reverse=True)
    ws.sort(key=lambda w: w[:1])
    ps = [(w, len(w) % k) for w in ws]
    return ws, min(ws, key=lambda w: (-len(w), w)), sorted(ps, key=lambda p: (p[1], p[0]))[:3]


@native
def by_any(xs: list[object]) -> list[object]:
    return sorted(xs, key=lambda x: x)


@native
def none_in(n: int) -> list[tuple[int, str | None]]:
    s: set[int | None] = {None}
    d: dict[tuple[int | None, int], int] = {}
    xs: list[tuple[int, str | None]] = []
    for i in range(n):
        s.add(i % 3)
        d[None if i % 2 else i, 1] = i
        xs.append((len(s) + len(d), None if i % 3 else str(i)))
    return xs
@native
def odd_format(n: int) -> str:
    return f"{n:n}"
@native
def set_both(s: set[int], t: set[int], d: dict[int, int]) -> set[int]:
    u = (s | t) & (s ^ t) - {1}
    u |= s
    u.update(d, [1, 2], t)
    u.intersection_update(s)
    n = u.pop() if u else 0
    return u.union((n, 3)) if s <= t or u.isdisjoint(d) else u.copy()
@native
def set_or_to(s: set[int], t: set[int]) -> int:
    s |= t
    return len(s)
@native
def set_update(s: set[int], t: set[int]) -> int:
    s.difference_update(t)
    return len(s)
@native
def set_pops(s: set[int]) -> int:
    return s.pop()
@native
def set_clears(s: set[int]) -> int:
    t = s
    t.clear()
    return len(s)
@native
def set_maybe(s: set[int], n: int) -> int:
    t = {n}
    if n > 3:
        t = s
    t &= {1, 2}
    return len(t)
@native
def copy_changes(d: dict[str, list[int]]) -> int:
    e = d.copy()
    e["a"].append(1)
    return len(e)
@native
def update_changes(d: dict[str, list[int]]) -> int:
    e: dict[str, list[int]] = {}
    e.update(d)
    for v in e.values():
        v.append(1)
    return len(e)
@native
def copy_own(d: dict[int, int], s: set[int]) -> dict[int, int]:
    e = d.copy()
    e[1] = 2
    t = s.copy()
    t.add(3)
    return e if t else {3: 4}
@native
def set_back(s: set[int]) -> set[int]:
    return s
@native
def set_with(s: set[int], t: str) -> int:
    return len(s.union(x for x in range(3)))
@native
def frozen(s: frozenset[int], t: set[int]) -> int:
    return len(t | s)
@native
def words_change(xs: list[str]) -> int:
    xs.sort()
    return 0
'''
WANT = {"set_both": None, "set_or_to": "it changes 's'", "set_update": "it changes 's'", "set_pops": "it changes 's'", "set_clears": "it changes 's'", "set_maybe": "it changes 's'", "copy_changes": "it changes 'd'", "update_changes": "it changes 'd'", "copy_own": None, "set_back": "it gives back 's'", "set_with": None, "frozen": None,
        "numbers": None, "objects": None, "nested": None, "recursive": None, "through": None, "takes": None, "changes": "it changes 'xs'", "row": "it changes 'm'", "kept": "it changes 'xs'", "looks": None, "back": "it changes 'a'", "through_changes": "it changes 'xs'", "swapped": "it changes 'xs'", "views": None, "sets": "", "table": None,
        "words": None, "tables": None, "dict_changes": "it changes 'd'", "set_changes": "it changes 's'", "in_dict": "it changes 'xs'", "constant": "", "text_keys": None, "gives": None, "prints": "", "module": "variable of the module",
        "loud": "__del__", "link": None, "maybe_loud": "can be None", "deep": "(in 'prints')", "text": None, "count": None, "shown": None,
        "gives_back": "it gives back 'xs'", "none_in": None, "by_key": None, "by_any": "a list", "coded": None, "raw": None, "raw_codec": None, "raw_repr": "it makes a string", "parts_in": None, "parts_given": "it changes 'xs'", "parts_any": None, "groups": None, "group_read": None, "group_key": None, "group_changes": "it changes 'd'", "group_changes_items": "it changes 'd'", "group_changes_one": "it changes 'd'", "group_sets": "it changes 'd'", "group_holds": "it changes 'xs'", "group_any": "a dict", "in_order": None, "in_order_any": "it sorts", "odd_format": "it formats", "several": None, "several_given": "it gives back 'xs'", "percent": None, "percent_any": "%", "percent_repr": "%", "words_change": "it changes 'xs'"}
p = claims.read(SRC, "x.py")
good = []
for f, want in WANT.items():
    a = p.ask("thread_safe", f)
    expect(f"{f}: {a}", a.proved if want is None else not a.proved and any(want in w for _, w in a.why))
    good += [a] if a.proved else []


class Lie(threads.Proof):
    def __init__(self, access, puts):
        self.name, self.access, self.puts, self.why = "lie", access, puts, []


if "--no-lean" not in sys.argv:
    claims.lean(good)
    expect(f"Lean: {[(a.where, a.lean) for a in good]}", all(a.lean == "accepted" for a in good))
    for access, puts in (([(True, "fixed")], []), ([(False, "common")], []), ([(True, "given"), (False, "given")], []), ([(True, "common")], []), ([], [("common", "own")]), ([], [("fixed", "own")])):
        a = claims.Answer("thread_safe", "lie", proof=Lie(access, puts))
        claims.lean([a])
        expect(f"Lean refuses {access} {puts}: {a.lean}", a.lean != "accepted")


# asked for in a program
@native(thread_safe=True)
def asked(n: int) -> int:
    xs = [0] * 4
    for i in range(n):
        xs[i % 4] += i
    return xs[1]


expect("@native(thread_safe=True)", asked(10) == 15)
r = subprocess.run([sys.executable, "-c", "from fastpy import native\n@native(thread_safe=True)\ndef f(xs: list[int]) -> int:\n    xs[0] = 1\n    return len(xs)\nprint(f([1]))\n"], capture_output=True, text=True)
expect(f"refused: {r.stdout} {r.stderr[-200:]}", not r.stdout and "NotProved" in r.stderr and "it changes 'xs'" in r.stderr)
r = subprocess.run([sys.executable, "-m", "fastpy.core", "check", "--mode", "thread_safe", "--only", "asked", __file__], capture_output=True, text=True)
expect(f"on the command line: {r.stdout}{r.stderr[-200:]}", "asked: thread_safe is proved" in r.stdout)
print("test_threads:", "failed" if failed else "ok")
sys.exit(failed > 0)
