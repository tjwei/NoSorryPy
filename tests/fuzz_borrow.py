"""Random functions that walk through lists, fields and variables that lead to objects, while others change them: fastpy/core/borrow.py against plain Python.

python tests/fuzz_borrow.py [first seed] [programs] [exact] [c]

Each program runs twice: as it is, with memory that is overwritten when it is given back; and with FASTPY_CHECK_BORROW, where a borrowed variable keeps its reference and every
use tests that somebody else has one, too."""
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEAD = '''from __future__ import annotations
import sys
from fastpy import native
@native
class T:
    n: int
    row: list[int]
    kids: list[T]
    next: T | None
    def __init__(self, n: int) -> None:
        self.n = n
        self.row = [n, n + 1]
        self.kids = []
        self.next = None
    def meet(self, k: int) -> int:
        return self.n + k
    def total(self) -> int:
        return self.n + len(self.row) + len(self.kids)
    def cut(self) -> None:
        self.next = None
    def swap(self, i: int) -> None:
        if self.kids:
            self.kids[i % len(self.kids)] = T(self.n + 50)
    def fresh(self) -> None:
        self.row = [self.n]
    def grow(self, k: int) -> None:
        self.kids.append(T(k))
@native
class D:
    n: int
    t: T
    def __init__(self, n: int, t: T) -> None:
        self.n = n
        self.t = t
    def meet(self, k: int) -> int:
        return self.n - k
    def __del__(self) -> None:
        gone.append(self.n)
        if self.n % 2:
            self.t.kids.clear()
@native
def lose(ds: list[D]) -> None:
    ds.clear()
@native
def drop(a: list[T]) -> None:
    if a:
        a.pop()
@native
def put(a: list[T], i: int) -> T:
    t = T(i + 70)
    if a:
        a[i % len(a)] = t
    return t
@native
def shrink(a: list[T], i: int) -> int:
    if len(a) > i:
        a[i] = T(80)
        a.pop(i)
    return waste(3)
@native
def pair(t: T, k: int) -> int:
    return t.n + sum(t.row) + k
@native
def three(t: T, k: int, u: T) -> int:
    return t.n + len(t.row) + k + u.n
@native
def pick(a: list[T], i: int) -> T:
    t = a[i % len(a)]
    if t.n > 40:
        a[i % len(a)] = T(81)
    return t
@native
def either(a: list[T], t: T, k: int) -> T:
    return a[0] if a and k % 2 else t.kids[0] if t.kids else t
@native
def both(a: list[T], t: T, k: int) -> T:
    r = a[0] if a and k % 2 else t
    if k % 3:
        r = a[-1] if a else t
    return r
@native
def last(a: list[T]) -> T:
    t = a[-1]
    a.clear()
    return t
@native
def table() -> dict[int, T]:
    return {0: T(20), 1: T(21), 2: T(22)}
@native
def lost(m: dict[int, T], i: int) -> int:
    m[i] = T(23)
    return waste(3)
@native
def waste(k: int) -> int:
    s = 0
    for i in range(k):
        s += T(1000 + i).n
    return s
@native
def look(t: T | None) -> int:
    return -1 if t is None else t.n
@native
def fail(k: int) -> int:
    if k % 3 == 0:
        raise ValueError("no")
    return k
@native
class Crowd:
    crowd: list[object]
    pairs: list[tuple[object, T]]
    def __init__(self) -> None:
        self.crowd = []
        self.pairs = []
ROOT = [None]
class Odd:
    """A class that the compiler does not know, whose method changes the lists that somebody goes through"""
    def __init__(self, n):
        self.n = n
    def __del__(self):
        gone.append(100 + self.n)
    def meet(self, k):
        p = ROOT[0]
        if self.n % 7 == 1: p.crowd.clear(); p.pairs.clear()
        elif self.n % 7 == 2: p.crowd = [T(5), Odd(7)]; p.pairs = [(Odd(14), T(6))]
        elif self.n % 7 == 3: del p.crowd[:1], p.pairs[:1]
        elif self.n % 7 == 4 and self.n < 60: p.crowd.append(Odd(self.n + 10)); p.pairs.append((Odd(self.n + 10), T(8)))
        elif self.n % 7 == 5: raise ValueError("odd")
        log.append(("odd", self.n, len(gone)))
        return self.n
def crowd(p, w, k):
    out = []
    for i in range(4 + w):
        out.append([T(i), D(i * 2, p), Odd(k * 3 + i), T(i + 1), D(i + 1, p)][(i * k + w) % 5])
    return out
def tree(d, w, k=1):
    t = T(k)
    if d:
        for i in range(w):
            t.kids.append(tree(d - 1, w, k * 5 + i))
        for a, b in zip(t.kids, t.kids[1:]):
            a.next = b
    return t
def text(t, d=0):
    return "-" if t is None else "..." if d > 5 else f"{t.n}{list(t.row)}({','.join(text(x, d + 1) for x in t.kids)})>{text(t.next, d + 1)}"
@native
def rows() -> list[list[int]]:
    return [[1, 2, 3], [4], [], [5, 6]]
log = []
gone = []
ran = [0, 0]
def enter():
    f = sys._getframe(1)
    ran[f.f_code.co_name[:2] == "f_" and bool(f.f_locals)] += 1      # (the frame of machine code has no variables)
'''
END = '''
def give(x, t):
    return x
def go():
    for f in FUNCS:
        for d, w in (1, 2), (2, 3), (0, 1), (2, 1):
            r = tree(d, w)
            a = [r, *r.kids]
            g = rows()
            m = table()
            ROOT[0] = z = Crowd()
            z.crowd = crowd(r, w, len(f.__name__) + ord(f.__name__[-1]))
            z.pairs = [(q, T(9)) for q in crowd(r, w + 1, ord(f.__name__[-1]))]
            log.clear()
            gone.clear()
            ds = [D(i, r) for i in range(w + 1)]
            a, g, ds, m = give(a, 'list[T]'), give(g, 'list[list[int]]'), give(ds, 'list[D]'), give(m, 'dict[int, T]')
            try:
                x = f(r, a, g, ds, m, w, z)
            except Exception as e:
                x = type(e).__name__, str(e)
            ROOT[0] = None
            print([getattr(q, "n", q) for q in z.crowd], [(q.n, u.n) for q, u in z.pairs], end=" ")
            print(f.__name__, d, w, x, text(r), [t.n for t in a], [list(q) for q in g], log, gone, [q.n for q in ds], [(q, x.n) for q, x in m.items()])
go()
'''
# In exact mode Python gets ordinary lists, and a function that gets those back cannot go on with native ones if it runs code that might see them: Python runs it.
NATIVE = '''
def give(x, t, types={'list[T]': ('list', ('obj', 'T')), 'list[list[int]]': ('list', ('list', 'int')), 'list[D]': ('list', ('obj', 'D')), 'dict[int, T]': ('dict', 'int', ('obj', 'T'))}):
    from fastpy.core import driver
    return driver.to_native(x, types[t], {})
go()
'''
TAIL = '''
import sys
from fastpy import engine
from fastpy.core import units
u = [i.name for i in engine.Unit.of(globals()).core.values() if i.name[:2] == "f_"]
print(len(u), len(FUNCS), units.why, file=sys.stderr)
print(ran[0], file=sys.stderr)
'''
COUNT = '''
from fastpy.core import borrow
old, n = borrow.borrow, [0, 0]
def counted(*a):
    r = old(*a)
    n[0] = max(n[0], sum(len(v) for k, v in r.items() if k[:2] == "f_"))
    n[1] = max(n[1], sum(a[0][k].locals.get(x) == "obj" and f"$own_{x}" in a[0][k].locals for k, v in r.items() if k[:2] == "f_" for x in v))
    return r
borrow.borrow = counted
'''
BY_C = '''
import ctypes, types
from fastpy.core import driver
code, never = driver.machine_code, ctypes.c_int64(0)
def machine_code(funcs, backend=None, classes=None, **kw):
    addrs, (keep, objs) = code(funcs, "c", classes)
    return addrs, (types.SimpleNamespace(lib=keep, get_global_value_address=lambda name: ctypes.addressof(never)), objs)
driver.machine_code = machine_code
'''


class Make:
    def __init__(self, r, big=False):
        self.r, self.k, self.big = r, 0, big

    def name(self, p):
        self.k += 1
        return f"{p}{self.k}"

    def pick(self, have, t):
        c = [x for x, u in have if u == t]
        return self.r.choice(c) if c else None

    def obj(self, have):
        """An expression for a T, perhaps one that is not there"""
        x, l = self.pick(have, "T"), self.pick(have, "L")
        return self.r.choice([x, x, f"{x}.kids[{self.r.randrange(-1, 2)}]", f"{l}[{self.r.randrange(-1, 2)}]", f"T({self.r.randrange(99)})", f"put({l}, {self.r.randrange(3)})"])

    def lst(self, have):
        return self.r.choice([self.pick(have, "L"), self.pick(have, "T") + ".kids"])

    def seen(self, have):
        """A number that comes from something that is held"""
        x, o = self.pick(have, "T"), self.pick(have, "O")
        row = self.pick(have, "R")
        c = [f"{x}.n", f"len({x}.row)", f"{x}.total()", f"look({x})", f"look({x}.next)", f"len({x}.kids)", f"sum([q.n for q in {self.lst(have)}])", f"sum(1 if 5 in q.row else q.n for q in {self.lst(have)})"]
        if row:
            c += [f"len({row})", f"sum({row})", f"(1 if 5 in {row} else 0)", f"({row}[0] if {row} else 7)"] * 2
        if o:
            c += [f"look({o})", f"({o}.n if {o} is not None else 3)"] * 2
        return self.r.choice(c)

    def change(self, have):
        x, l, g = self.pick(have, "T"), self.lst(have), "g"
        i = self.r.randrange(4)
        return self.r.choice([f"{x}.swap({i})", f"{x}.cut()", f"{x}.fresh()", f"{x}.grow({i})", f"drop({l})", f"put({l}, {i})", f"{l}.append(T({i}))", f"{l}.reverse()", f"{l}[:] = {l}[1:]", f"{x}.next = {self.obj(have)}",
                              f"{x}.row = [{i}]", f"{x}.kids = [T({i}), {x}][:1]", f"if {l}: {l}[{i} % len({l})] = T({i} + 30)", f"if {l}: {l}.pop(0)", f"if {l}: del {l}[-1]", f"{l}.clear()", f"{l}.insert(0, T({i}))",
                              f"{x}.n += 1", f"{x}.row.append({i})", f"{g}[{i}] = [{i}, 5]", f"{g}[{i}].append(5)", f"{x}.row = {g}[{i}]", f"{x} = {self.obj(have)}", f"s += waste({i + 1})", f"s += fail(s)"])

    def trap(self, have):
        """Something is taken from where it is held, then that place gets something else, new objects are made, and then it is looked at"""
        r, x = self.r, self.pick(have, "T")
        i = r.randrange(2)
        k = r.choice(("item", "item", "next", "row", "table", "variable", "loop", "loop", "rows", "chain", "del", "del", "dels", "middle", "middle", "popped", "gives", "dict", "late", "late", "choice", "choice", "crowd", "crowd", "crowd"))
        use = {"T": ["{0}.n", "look({0})", "{0}.total()", "sum({0}.row)", "({0}.n if 1 in {0}.row else 5)"], "O": ["look({0})", "({0}.n if {0} is not None else 2)"], "R": ["len({0})", "sum({0})", "(1 if 5 in {0} else 0)"]}
        look = lambda v, t: [f"s += {r.choice(use[t]).format(v)}" for _ in range(r.randint(1, 2))]
        waste = [f"s += waste({r.randint(1, 4)})"] * (r.random() < .8)
        l = r.choice((f"{x}.kids", "a", self.pick(have, "L")))
        lost = [f"{l}[{i}] = T(60)", f"{l}.pop({i})", f"{l}.clear()", f"del {l}[{i}]", f"drop({l})", f"put({l}, {i})", f"{l}[:] = [T(61)]", f"{l}.insert(0, {l}.pop())", f"{l}.reverse()", "s += 1", f"{l}.append(T(62))"]
        if l == f"{x}.kids":
            lost += [f"{x}.swap({i})", f"{x}.kids = [T(63), T(64)]", f"{x} = T(65)"] * 2
        if k in ("item", "chain"):
            v = self.name("t")
            out = [f"{v} = {l}[{i}]", *look(v, "T")]
            if k == "chain":
                w, t = self.name("r"), "R"
                out += [f"{w} = {v}.row", r.choice(lost + [f"{v}.fresh()", f"{v}.row = [3]", f"{v} = T(66)"] * 3), *waste, *look(w, t)]
                return [f"if len({l}) > {i}:", *("    " + y for y in out)]
            return [f"if len({l}) > {i}:", *("    " + y for y in [*out, r.choice(lost), *waste, *look(v, "T")])]
        if k == "next":
            v = self.name("o")
            return [f"{v} = {x}.next", *look(v, "O"), r.choice((f"{x}.next = None", f"{x}.cut()", f"{x}.next = T(67)", f"{x} = T(68)", "s += 1")), *waste, *look(v, "O")]
        if k == "row":
            v = self.name("r")
            return [f"{v} = {x}.row", *look(v, "R"), r.choice((f"{x}.row = [4]", f"{x}.fresh()", f"{x} = T(69)", f"{x}.row.append(5)", "s += 1")), *waste, *look(v, "R")]
        if k == "table":
            v = self.name("r")
            return [f"{v} = g[{i}]", *look(v, "R"), r.choice((f"g[{i}] = [5, 4]", f"g[{i}] = {x}.row", "g.reverse()", f"g[{i}].append(5)", "s += 1")), *waste, *look(v, "R")]
        if k == "variable":
            v, u = self.name("t"), self.name("t")
            return [f"{u} = T({i} + 40)", f"{v} = {u}", *look(v, "T"), r.choice((f"{u} = T(41)", f"{u} = {x}", "s += 1")), *waste, *look(v, "T"), *look(u, "T")]
        if k == "middle":                            # an argument is there already when the next one takes the object away
            e = r.choice((f"pair({l}[{i}], shrink({l}, {i}))", f"three({l}[{i}], shrink({l}, {i}), T(3))", f"{l}[{i}].n + shrink({l}, {i}) + len({l})", f"pair(m[{i}], lost(m, {i}))",
                          f"three({l}[{i}], shrink({l}, 0), m[{i}])", f"len({l}[{i}].row) + shrink({l}, {i})", f"sum([{l}[{i}].n, shrink({l}, {i}), pair({l}[-1], 1) if {l} else 0])"))
            return [f"if len({l}) > {i}: s += {e}"]
        if k == "popped":
            v = self.name("t")
            return [f"if len({l}) > {i}:", *("    " + y for y in r.choice(([f"s += pair({l}.pop({i}), waste(3))"], [f"{v} = {l}.pop({i})", *waste, *look(v, "T")], [f"{l}.append({l}.pop({i}))", *waste, f"s += {l}[-1].n"],
                                                                          [f"{v} = {l}.pop({i})", f"{l}.append({v})", f"{l}[-1] = T(5)", *waste, *look(v, "T")])))]
        if k == "gives":
            v, u = self.name("t"), self.name("t")
            return [f"if {l}:", *("    " + y for y in [f"{v} = {r.choice((f'pick({l}, {i})', f'last({l})'))}", r.choice((f"{u} = {v}", f"{u} = T(5)")), r.choice(lost), *waste, *look(v, "T"), *look(u, "T")])]
        if k == "dict":
            v = self.name("t")
            return [f"{v} = m[{i}]", *look(v, "T"), r.choice((f"m[{i}] = T(24)", f"lost(m, {i})", f"m[{i}] = {x}", f"s += len(m)", f"{l}.append({v})")), *waste, *look(v, "T")]
        if k == "late":                              # with `exact` Python goes on after the last line, and gives up what it was given
            v = self.name("t")
            big = r.choice(("s = s * 4000000007 * 4000000007 % 1000", "s = (s + 7) * 4000000007 * 4000000007 % 1000")) if self.big else "s = s * 7 % 1000"
            return [f"if len({l}) > {i}:", *("    " + y for y in [f"{v} = {l}[{i}]", *look(v, "T"), r.choice(lost), *waste, big, *(look(v, "T") * (r.random() < .5))])]
        if k == "choice":                            # taken on one of two ways, given away on the common one
            v, w = self.name("t"), self.name("t")
            e = r.choice((f"({l}[{i}] if s % 2 else {x})", f"({l}[{i}] if s % 3 else {l}[0])", f"({x} if s % 2 else {l}[{i}])", f"either({l}, {x}, s)", f"both({l}, {x}, s)", f"({l}[{i}] if s % 2 else T(6))"))
            return [f"if len({l}) > {i}:", *("    " + y for y in r.choice((
                [f"{l}.append({e})", r.choice(lost), *waste, f"if {l}: s += {l}[-1].n"], [f"{x}.next = {e}", r.choice(lost), *waste, f"s += look({x}.next)"],
                [f"{v} = {e}", f"{w} = {v}", r.choice(lost), *waste, *look(w, "T"), *look(v, "T")], [f"{l}[0] = {e}", *waste, f"s += {l}[0].n"], [f"{v} = [{e}, {x}]", r.choice(lost), *waste, f"s += {v}[0].n + {v}[1].n"],
                [f"s += pair({e}, shrink({l}, {i}))"])))]
        if k == "del":                               # what goes away empties the list from which v is
            v, d, n = self.name("t"), self.name("d"), r.randrange(4)
            return [f"if p.kids:", f"    {v} = p.kids[0]", *("    " + y for y in [*look(v, "T"), r.choice((f"{d} = D({n}, p)", f"{d} = D({n}, p)", f"ds.append(D({n}, p))")), f"s += {n}",
                    r.choice((f"{d} = D(8, p)", "ds.clear()", "lose(ds)", "if ds: ds.pop()", "if ds: ds[0] = D(10, p)")), *waste, *look(v, "T")])]
        if k == "dels":
            v = self.name("d")
            return [f"for {v} in ds:", "    c += 1", "    if c > 60: break", *("    " + y for y in [f"s += {v}.n", r.choice(("if ds: ds.pop()", "lose(ds)", "s += 1", "if ds: ds[0] = D(10, p)")), "log.append(len(gone))", f"s += {v}.n + {v}.t.n"])]
        if k == "crowd":                             # some of these are of a class that nobody knows
            v, u, n, m, j = self.name("o"), self.name("t"), self.name("n"), self.name("n"), self.name("j")
            two = r.random() < .5
            l = "z.pairs" if two else "z.crowd"
            new = f"({v if r.random() < .5 else 'D(2, p)'}, T(7))" if two else r.choice((v, "D(4, p)", "T(7)"))
            fresh = "(D(2, p), T(7))" if two else r.choice(("D(4, p)", "T(7)"))
            some = [f"{j} += 1", f"{n}: int = {v}.meet(s % 5)", f"s += {n}", r.choice((f"if {n} % 4 == 1: {l}.pop(0)", f"if {n} % 3 == 1: {l}.clear()", f"if {n} % 3 == 1 and c < 20: {l}.append({new})", f"if {n} % 3 == 2: {l} = []", f"if {n} % 5 == 1: break",
                    f"if {n} % 5 == 1: continue", f"if {n} % 3 == 0 and {l}: {l}[0] = {new}", *[f"if {n} % {r.randint(1, 3)} == 0 and {j} <= len({l}): {l}[{j} - 1] = {fresh}"] * 5, "s += waste(2)", "s += 1", "s += 1", "s += 1")), *(["log.append(len(gone))"] * (r.random() < .4)), *([f"{m}: int = {v}.meet(1)", f"s += {m}"] * (r.random() < .4)), *([f"s += {u}.n"] * two)]
            pairs, rest = [], some[2:]
            while rest:                              # (what gives a variable its value stays before its use)
                k = 1 + (rest[0].startswith(f"{m}: int"))
                pairs.append(rest[:k])
                rest = rest[k:]
            r.shuffle(pairs)
            some = some[:2] + [y for p in pairs for y in p]
            loop = [f"for {v}, {u} in {l}:" if two else f"for {v} in {l}:", "    c += 1", "    if c > 60: break", *("    " + y for y in some)]
            if r.random() < .3:
                loop = [f"for {self.name('i')} in range(2):", *("    " + y for y in loop)]
            return [f"{v}: object = None", f"{j} = 0", *loop, "log.append(len(gone))", *r.choice(([], [f"{v} = None", "log.append(len(gone))"], ["s += waste(2)", f"if {v} is not None:", f"    {m}: int = {v}.meet(2)", f"    s += {m}"]))]
        if k == "rows":
            v = self.name("r")
            return [f"for {v} in g:", "    c += 1", "    if c > 60: break", *("    " + y for y in [*look(v, "R"), r.choice((f"g[{i}] = [5, 4]", "g[c % 4] = [5]", f"{v}.append(5)", "s += 1")), *waste, *look(v, "R")])]
        v = self.name("t")
        return [f"for {v} in {l}:", "    c += 1", "    if c > 60: break", *("    " + y for y in [*look(v, "T"), f"if s % {r.randint(1, 3)} == 0 and len({l}) > {i}:", "    " + r.choice(lost), *waste, *look(v, "T")])]

    def body(self, have, depth, loop):
        r, out, have = self.r, [], list(have)
        for _ in range(r.randint(1, 4)):
            c = r.random()
            if c > .72:
                out += self.trap(have)
            elif c < .22:
                out.append(f"s += {self.seen(have)}")
            elif c < .27:
                out.append(f"log.append({self.seen(have)})")
            elif c < .45:
                out.append(self.change(have))
            elif c < .6:
                k = r.choice("TTORL")
                v = self.name({"T": "t", "O": "o", "R": "r", "L": "l"}[k])
                x = self.pick(have, "T")
                out.append(f"{v} = " + {"T": lambda: self.obj(have), "O": lambda: f"{x}.next", "R": lambda: r.choice((f"{x}.row", f"g[{r.randrange(4)}]")), "L": lambda: r.choice((f"{x}.kids", "a"))}[k]())
                have.append((v, k))
            elif c < .66 and loop:
                out.append(f"if s % 5 == {r.randrange(5)}: {r.choice(('break', 'continue'))}")
            elif c < .69 and self.big:                # Python has to go on from here
                out.append(r.choice(("s = s * s + 3", "s = s * s * s + 3", "s = s * 4000000007 + 1")))
            elif c < .7:
                out.append("if s > 9000: return s")
            elif depth and r.random() < .7:
                k = r.choice(("for", "for", "for", "row", "walk", "if", "try", "index"))
                if k == "for":
                    v = self.name("t")
                    e = self.lst(have)
                    h = r.choice((f"for {v} in {e}[:9]:", f"for {v} in {e}:", f"for {self.name('i')}, {v} in enumerate({e}):", f"for {v} in reversed({e}):"))
                    out += [h, "    c += 1", "    if c > 60: break", *("    " + y for y in self.body(have + [(v, "T")], depth - 1, True))]
                    if r.random() < .3:
                        out.append(f"if {e} and c > 1: s += c")
                elif k == "row":
                    v = self.name("r")
                    out += [f"for {v} in g:", "    c += 1", "    if c > 60: break", *("    " + y for y in self.body(have + [(v, "R")], depth - 1, True))]
                elif k == "walk":
                    v = self.name("o")
                    x = self.pick(have, "T")
                    out += [f"{v} = {x}.next", f"while {v} is not None:", "    c += 1", "    if c > 60: break", *("    " + y for y in self.body(have + [(v, "O")], depth - 1, False)), f"    if {v} is not None: {v} = {v}.next"]
                elif k == "index":
                    v, e = self.name("t"), self.lst(have)
                    i = self.name("i")
                    out += [f"for {i} in range(len({e})):", f"    if {i} >= len({e}): break", f"    {v} = {e}[{i}]", *("    " + y for y in self.body(have + [(v, "T")], depth - 1, True))]
                elif k == "if":
                    out += [f"if {self.seen(have)} % 2:", *("    " + y for y in self.body(have, depth - 1, loop)), "else:", *("    " + y for y in self.body(have, depth - 1, loop))]
                else:
                    out += ["try:", *("    " + y for y in self.body(have, depth - 1, loop)), f"except {r.choice(('ValueError', 'IndexError', 'Exception'))}:", *("    " + y for y in self.body(have, 0, loop))]
            else:
                out.append(f"s = s * 3 + {self.seen(have)}" if r.random() < .5 else f"s += {self.seen(have)}")
        return out

    def program(self, n):
        out = []
        for k in range(n):
            self.k = 0
            b = self.body([("p", "T"), ("a", "L")], 2, False)
            out += ["@native", f"def f_{k}(p: T, a: list[T], g: list[list[int]], ds: list[D], m: dict[int, T], w: int, z: Crowd) -> int:", "    enter()", "    s = w", "    c = 0", *("    " + x for x in b), "    return s"]
        return "\n".join(out) + f"\nFUNCS = [{', '.join(f'f_{k}' for k in range(n))}]\n"


def run(path, src, **env):
    with open(path, "w") as f:
        f.write(src)
    try:
        r = subprocess.run([sys.executable, "-W", "ignore", path], capture_output=True, text=True, timeout=240, env={**os.environ, "PYTHONPATH": top, **env})
    except subprocess.TimeoutExpired:
        return ["too slow"], "", 1
    return r.stdout.splitlines(), r.stderr, r.returncode


def one(a):
    d, seed, exact, c = a
    n = 8
    src = Make(random.Random(seed), exact).program(n)
    plain = "import sys\n" + (HEAD + src + END).split("\n", 1)[1].replace("from fastpy import native", "native = lambda x: x")
    want, err, code = run(f"{d}/p{seed}.py", "from __future__ import annotations\n" + plain)
    if code:
        return seed, "plain Python: " + err[-300:], 0, 0, 0, 0, 0
    head = "from __future__ import annotations\n" + ("__fastpy_exact__ = True\n" if exact else "") + COUNT + (BY_C if c else "") + HEAD.split("\n", 1)[1]
    got = borrowed = inside = 0
    for k, env in enumerate(({"PYTHONMALLOC": "debug"}, {"FASTPY_CHECK_BORROW": str(seed)}, {"FASTPY_CHECK_BORROW": str(seed + 1)})):
        have, err, code = run(f"{d}/n{seed}_{k}.py", head + src + (END.replace("\ngo()\n", NATIVE) if exact else END) + TAIL + "print(*n, file=sys.stderr)\n", **env)
        bad = next(((x, y) for x, y in zip(want, have) if x != y and not (not exact and "OverflowError" in y)), None)
        if code or len(have) != len(want) or bad:
            keep = os.path.join(tempfile.gettempdir(), f"borrow_{seed}{'e' if exact else ''}.py")
            with open(keep, "w") as f:
                f.write(head + src + END)
            return seed, f"{env}: {bad or err[-600:]}\n  {keep}", 0, 0, 0, 0, 0
        if not k:
            lines = err.splitlines()
            got, inside = int(lines[-3].split()[0]), int(lines[-2])
            borrowed, unknown = map(int, lines[-1].split())
    return seed, None, len(want), got, borrowed, inside, unknown


def main():
    a = sys.argv[1:]
    first, count = int(a[0]) if a else 1, int(a[1]) if len(a) > 1 else 10
    calls = got = borrowed = bad = inside = unknown = 0
    with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(3) as pool:
        for seed, wrong, c, g, b, i, u in pool.map(one, [(d, s, "exact" in a, "c" in a) for s in range(first, first + count)]):
            if wrong:
                bad += 1
                print(f"seed {seed}: {wrong}")
            calls, got, borrowed, inside = calls + c, got + g, borrowed + b, inside + i
            unknown += u
    print(f"fuzz_borrow: {count} programs, {calls} calls ({inside} answered by machine code), {got} of {8 * count} functions compiled, {borrowed} variables borrowed ({unknown} of an unknown class), {bad} wrong")
    sys.exit(bad > 0 or not borrowed or not inside)


if __name__ == "__main__":
    main()
