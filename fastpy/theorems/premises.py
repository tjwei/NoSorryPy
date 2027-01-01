"""Premises: conditions under which a function is meant to run, `@native(assume="0 <= n <= len(xs) and all(0 <= x < 100 for x in xs)")`, or the asserts that it begins with.

An assumed premise is only there for speed: it is tested when the function is called, and if it does not hold, the function runs as it would without it.
Here is the question whether premises can hold together at all: they contradict each other (a proof), they can (an example), or neither was found.

They are about the int parameters, `len(...)` of the others, and the items of lists of ints: + - *, // and % by a positive constant, comparisons, and, or, not, and
`all(... for x in xs)`."""
from io import open  # (a program may have put something else in builtins)
import ast
import itertools
import math
import os
import random

from .rules import HOME

MIN, MAX, LONG = -2**63, 2**63 - 1, 2**48            # LONG: no list is longer, see passes.LEN
SWAP = {ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE, ast.LtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
SIGN = {ast.Lt: "<", ast.GtE: "≥", ast.Gt: ">", ast.LtE: "≤", ast.Eq: "=", ast.NotEq: "≠"}


class Bad(ValueError):
    """Something that a premise cannot say"""


class Clause:
    """One part of what has to hold: `test` is an expression; over: the list, if it is about all its items, and item: how these are called"""

    def __init__(self, test, line, over=None, item=None):
        self.test, self.line, self.over, self.item = test, line, over, item

    def __str__(self):
        return f"all({ast.unparse(self.test)} for {self.item} in {self.over})" if self.over else ast.unparse(self.test)


def length(e):
    """xs, if e is len(xs)"""
    return e.args[0].id if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "len" and len(e.args) == 1 and not e.keywords and isinstance(e.args[0], ast.Name) else None


def number(e):
    """The value of a constant, or None"""
    if isinstance(e, ast.Constant) and type(e.value) is int:
        return e.value
    if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub) and (v := number(e.operand)) is not None:
        return -v
    if isinstance(e, ast.BinOp) and (a := number(e.left)) is not None and (b := number(e.right)) is not None:
        t = type(e.op)
        if t is ast.Pow and 0 <= b <= 200 and abs(a) <= 1000 or t in (ast.Add, ast.Sub, ast.Mult) or t in (ast.FloorDiv, ast.Mod) and b:
            return {ast.Pow: lambda: a**b, ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.FloorDiv: lambda: a // b, ast.Mod: lambda: a % b}[t]()
    return None


def clauses(e, line, ints, lists):
    """The parts of a premise; ints: names of the int parameters, lists: {name of a parameter with a length: can its items be asked about?}"""
    if isinstance(e, ast.BoolOp) and isinstance(e.op, ast.And):
        return [c for x in e.values for c in clauses(x, line, ints, lists)]
    if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "all" and len(e.args) == 1 and isinstance(e.args[0], (ast.GeneratorExp, ast.ListComp)):
        g = e.args[0].generators
        if len(g) != 1 or g[0].ifs or g[0].is_async or not isinstance(g[0].target, ast.Name) or not isinstance(g[0].iter, ast.Name):
            raise Bad(f"`{ast.unparse(e)}`: only `all(... for x in xs)` can be used")
        xs, x = g[0].iter.id, g[0].target.id
        if not lists.get(xs):
            raise Bad(f"`{xs}` is no parameter of the type list[int]")
        if x in ints or x in lists:
            raise Bad(f"`{x}` is a parameter already")
        parts = e.args[0].elt.values if isinstance(e.args[0].elt, ast.BoolOp) and isinstance(e.args[0].elt.op, ast.And) else [e.args[0].elt]
        for p in parts:
            allowed(p, {*ints, x}, lists)
        return [Clause(p, line, xs, x) for p in parts]
    allowed(e, ints, lists)
    return [Clause(e, line)]


def allowed(e, ints, lists, test=True):
    if test:
        if isinstance(e, ast.BoolOp):
            return [allowed(x, ints, lists) for x in e.values]
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return allowed(e.operand, ints, lists)
        if isinstance(e, ast.Compare) and all(type(o) in SWAP for o in e.ops):
            return [allowed(x, ints, lists, False) for x in [e.left, *e.comparators]]
        raise Bad(f"`{ast.unparse(e)}` is no comparison of ints" + ("; `all(...)` cannot be inside `or` or `not`" if any(isinstance(x, ast.Call) and getattr(x.func, "id", 0) == "all" for x in ast.walk(e)) else ""))
    if number(e) is not None:
        return
    if isinstance(e, ast.Name):
        if e.id not in ints:
            raise Bad(f"`{e.id}` is no int parameter")
        return
    if length(e):
        if length(e) not in lists:
            raise Bad(f"`{length(e)}` is no parameter that has a length")
        return
    if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
        return allowed(e.operand, ints, lists, False)
    if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Sub, ast.Mult)):
        return [allowed(x, ints, lists, False) for x in (e.left, e.right)]
    if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.FloorDiv, ast.Mod)) and (number(e.right) or 0) > 0:
        return allowed(e.left, ints, lists, False)
    raise Bad(f"`{ast.unparse(e)}` cannot be used in a premise")


# ---- can they hold together?
class Case:
    """Sums that have to be <= 0: [({name: factor}, constant)].  Products and quotients are names of their own, about which only a little is known."""

    def __init__(self, rows=(), known=None):
        self.rows, self.known = list(rows), known if known is not None else {}

    def name(self, key, rows):
        if key not in self.known:
            self.known[key] = f"#{len(self.known)}"
            self.rows += rows(self.known[key])
        return self.known[key]


def plus(a, b, k=1):
    r = dict(a)
    for x, f in b.items():
        r[x] = r.get(x, 0) + k * f
    return {x: f for x, f in r.items() if f or x == 1}


def value(e, case, item):
    """The expression as {name: factor, 1: constant}; what it needs is added to the case"""
    n = number(e)
    if n is not None:
        return {1: n}
    if isinstance(e, ast.Name):
        return {item.get(e.id, e.id): 1}
    if length(e):
        return {f"len({length(e)})": 1}
    if isinstance(e, ast.UnaryOp):
        return plus({}, value(e.operand, case, item), -1)
    a = value(e.left, case, item)
    if isinstance(e.op, (ast.FloorDiv, ast.Mod)):    # a = k * q + r, 0 <= r < k
        k = number(e.right)
        q = case.name(("//", tuple(sorted(a.items(), key=str)), k), lambda q: [(plus(a, {q: k}, -1), 1 - k), (plus({q: k}, a, -1), 0)])
        return {q: 1} if isinstance(e.op, ast.FloorDiv) else plus(a, {q: k}, -1)
    b = value(e.right, case, item)
    if isinstance(e.op, (ast.Add, ast.Sub)):
        return plus(a, b, 1 if isinstance(e.op, ast.Add) else -1)
    r = {}
    for (x, f), (y, g) in itertools.product(a.items(), b.items()):
        if x == 1 or y == 1:
            z = y if x == 1 else x
        else:
            x, y = sorted((x, y))
            z = case.name(("*", x, y), lambda z: [({z: -1}, 0)] if x == y or x[:4] == y[:4] == "len(" else [])
        r = plus(r, {z: f * g})
    return r


def ways(e, yes=True):
    """The ways in which the test can be true (or false): lists of comparisons (left, operator, right)"""
    if isinstance(e, ast.UnaryOp):
        return ways(e.operand, not yes)
    if isinstance(e, ast.BoolOp):
        parts = [ways(x, yes) for x in e.values]
        return [sum(c, []) for c in itertools.islice(itertools.product(*parts), 200)] if isinstance(e.op, ast.And) == yes else sum(parts, [])
    parts = [(a, type(o), b) for a, o, b in zip([e.left, *e.comparators], e.ops, e.comparators)]
    split = lambda a, o, b: [[(a, ast.Lt, b)], [(a, ast.Gt, b)]] if o is ast.NotEq else [[(a, o, b)]]
    if yes:
        return [sum(c, []) for c in itertools.product(*(split(*p) for p in parts))]
    return [w for a, o, b in parts for w in split(a, SWAP[o], b)]


def tighten(row, c):
    """sum + c <= 0 for whole numbers"""
    c += row.get(1, 0)
    row = {x: f for x, f in row.items() if f and x != 1}
    g = math.gcd(*row.values()) if row else 1
    return {x: f // g for x, f in row.items()}, -(-c // g)


def solve(rows, limit=3000):
    """-> None: they cannot hold; False: too much work; or [(name, rows that limit it)], in the order in which values can be chosen"""
    rows, order = {(tuple(sorted(r.items())), c) for r, c in (tighten(*x) for x in rows)}, []
    while True:
        if any(not r and c > 0 for r, c in rows):
            return None
        best = {}
        for r, c in rows:                            # of the same sum only the strictest
            if r:
                best[r] = max(c, best.get(r, c))
        rows = [(dict(r), c) for r, c in best.items()]
        names = {x for r, _ in rows for x in r}
        if not names:
            return order[::-1]
        cost = {x: any(abs(r.get(x, 0)) > 1 for r, _ in rows) * 10**6 + sum(r.get(x, 0) > 0 for r, _ in rows) * sum(r.get(x, 0) < 0 for r, _ in rows) for x in names}
        x = min(sorted(names), key=lambda x: (cost[x], x))
        mine = [(r, c) for r, c in rows if x in r]
        order.append((x, mine))
        new = {(tuple(sorted(r.items())), c) for r, c in rows if x not in r}
        for (r, c), (s, d) in itertools.product([m for m in mine if m[0][x] > 0], [m for m in mine if m[0][x] < 0]):
            a, b = -s[x], r[x]
            t, e = tighten({y: a * r.get(y, 0) + b * s.get(y, 0) for y in r.keys() | s.keys()}, a * c + b * d)
            new.add((tuple(sorted(t.items())), e))
        if len(new) > limit:
            return False
        rows = new


def choose(order, good, tries=3000):
    """Values for the names, one after the other -> the first for which good(values) is true"""
    left = [tries]

    def go(k, v):
        left[0] -= 1
        if left[0] < 0:
            return None
        if k == len(order):
            return dict(v) if good(v) else None
        x, rows = order[k]
        lo, hi = MIN, MAX
        for r, c in rows:
            s = c + sum(f * v.get(y, 0) for y, f in r.items() if y != x)
            if r[x] > 0:
                hi = min(hi, -s // r[x])
            else:
                lo = max(lo, -(-s // -r[x]))
        for a in dict.fromkeys(min(max(w, lo), hi) for w in (3, 0, 1, 10, lo, hi, (lo + hi) // 2)) if lo <= hi else ():
            v[x] = a
            r = go(k + 1, v)
            if r is not None:
                return r
        v.pop(x, None)
        return None
    return go(0, {})


class Premises:
    def __init__(self, parts, ints, lists):
        self.parts, self.ints, self.lists = parts, sorted(ints), sorted(lists)
        self._answer = None

    def names(self, parts):
        ns = {x.id for c in parts for x in ast.walk(c.test) if isinstance(x, ast.Name)} | {c.over for c in parts if c.over}
        return [x for x in self.ints if x in ns], [x for x in self.lists if x in ns]

    def cases(self, parts):
        """Every way in which all of them can hold, as Cases.  A list whose items matter is empty, or has the item `xs[]`"""
        ints, lists = self.names(parts)
        some = sorted({c.over for c in parts if c.over})
        for empty in itertools.product((False, True), repeat=len(some)):
            gone = {x for x, e in zip(some, empty) if e}
            for w in itertools.product(*(ways(c.test) for c in parts if c.over not in gone)):
                case = Case()
                for x in ints:
                    case.rows += [({x: 1}, -MAX), ({x: -1}, MIN)]
                for x in lists:
                    case.rows += [({f"len({x})": 1}, 0 if x in gone else -LONG), ({f"len({x})": -1}, 1 if x in some and x not in gone else 0)]
                for x in some:
                    if x not in gone:
                        case.rows += [({x + "[]": 1}, -MAX), ({x + "[]": -1}, MIN)]
                for c, tests in zip([c for c in parts if c.over not in gone], w):
                    item = {c.item: c.over + "[]"} if c.over else {}
                    for a, o, b in tests:
                        d = plus(value(a, case, item), value(b, case, item), -1)
                        k = d.pop(1, 0)
                        minus = {x: -f for x, f in d.items()}
                        case.rows += {ast.Lt: [(d, k + 1)], ast.LtE: [(d, k)], ast.Gt: [(minus, 1 - k)], ast.GtE: [(minus, -k)], ast.Eq: [(d, k), (minus, -k)]}[o]
                yield case

    def holds(self, v, parts=None):
        """Do they hold for the values {n: 3, "len(xs)": 2, "xs[]": 5}?  (every item of xs is a 5)"""
        ints, lists = self.names(self.parts)
        if any(not MIN <= v.get(x, 0) <= MAX for x in ints) or any(not 0 <= v.get(f"len({x})", 0) <= LONG for x in lists):
            return False
        for c in parts or self.parts:
            if c.over and not v.get(f"len({c.over})", 0):
                continue
            env = {x: v.get(x, 0) for x in ints}
            if c.over:
                env[c.item] = v.get(c.over + "[]", 0)
                if not MIN <= env[c.item] <= MAX:
                    return False
            env["len"] = lambda x: v.get(f"len({x})", 0)
            if not eval(compile(ast.fix_missing_locations(ast.Expression(Names().visit(copy_of(c.test)))), "<premise>", "eval"), {"__builtins__": {}}, env):
                return False
        return True

    def impossible(self, parts):
        """Is it shown that these cannot hold together?"""
        n = 0
        for case in self.cases(parts):
            n += 1
            if n > 300 or solve(case.rows) is not None:
                return False
        return True

    def answer(self):
        """("contradictory", the parts that are enough for it), ("consistent", values) or ("unknown", the parts that are too hard)"""
        if self._answer is None:
            self._answer = self.decide()
        return self._answer

    def decide(self):
        if not self.parts:
            return "consistent", {}
        open_ = False
        for k, case in enumerate(self.cases(self.parts)):
            if k > 300:
                open_ = True
                break
            order = solve(case.rows)
            if order is None:
                continue
            open_ = True
            v = order and choose(order, self.holds)
            if v is not None and v is not False:
                return "consistent", self.clean(v)
        if not open_:
            core = list(self.parts)
            for c in list(core):
                less = [x for x in core if x is not c]
                if less and self.impossible(less):
                    core = less
            return "contradictory", core
        v = self.guess()
        if v:
            return "consistent", self.clean(v)
        hard = [c for c in self.parts if any(isinstance(x, ast.BinOp) and isinstance(x.op, ast.Mult) and number(x.left) is None and number(x.right) is None for x in ast.walk(c.test))]
        return "unknown", hard or self.parts

    def clean(self, v):
        ints, lists = self.names(self.parts)
        some = {c.over for c in self.parts if c.over}
        return {**{x: v.get(x, 0) for x in ints}, **{f"len({x})": v.get(f"len({x})", 0) for x in lists}, **{x + "[]": v.get(x + "[]", 0) for x in lists if x in some}}

    def guess(self):
        """Products: tries values that are likely"""
        ints, lists = self.names(self.parts)
        names = [*ints, *(f"len({x})" for x in lists), *(x + "[]" for x in {c.over for c in self.parts if c.over})]
        near = {0, 1, 2, 3, 5, 10, 100}
        for c in self.parts:
            for x in ast.walk(c.test):
                n = number(x) if isinstance(x, ast.expr) else None
                if n is not None:
                    r = math.isqrt(abs(n))
                    near |= {n - 1, n, n + 1, r - 1, r, r + 1, n // 2}
                    if 1 < abs(n) <= 10**12:
                        near |= {y for d in range(2, 1000) if n % d == 0 for y in (d, n // d)}
        near = sorted(near | {-x for x in near})
        r = random.Random(1)
        tries = itertools.product(near, repeat=len(names)) if len(near) ** len(names) <= 30000 else ([r.choice(near) for _ in names] for _ in range(30000))
        return next((v for t in tries if self.holds(v := dict(zip(names, t)))), None)

    # ---- for Lean
    def text(self, label="it"):
        """The answer as a theorem with its proof"""
        what, how = self.answer()
        parts = how if what == "contradictory" else self.parts
        ints, lists = self.names(parts)
        lean = {**{x: f"n{k}" for k, x in enumerate(ints)}, **{x: f"l{k}" for k, x in enumerate(lists)}}
        says = [f"-9223372036854775808 ≤ {lean[x]} ∧ {lean[x]} ≤ 9223372036854775807" for x in ints] + [f"({lean[x]}.length : Int) ≤ {LONG}" for x in lists]
        over = {}
        for c in parts:
            if c.over:
                over.setdefault(c.over, []).append(c)
        tests = lambda x: " ∧ ".join(["(-9223372036854775808 ≤ x ∧ x ≤ 9223372036854775807)", *(show(c.test, {**lean, c.item: "x"}) for c in over[x])])
        says += [show(c.test, lean) for c in parts if not c.over] + [f"∀ x ∈ {lean[x]}, {tests(x)}" for x in over]
        head = f"/- {', '.join(map(str, parts))} -/\ntheorem {label}_holds : "
        bind = "".join(f"({lean[x]} : Int) " for x in ints) + "".join(f"({lean[x]} : List Int) " for x in lists)
        end = f"\n#print axioms {label}_holds\n"
        if what == "contradictory":
            hs = [f"h{k}" for k in range(len(says))]
            at = len(says) - len(over)
            squares = [f"have := Premises.square {lean[x]}" for x in ints if any(isinstance(y, ast.BinOp) and isinstance(y.op, ast.Mult) and number(y.left) is None and number(y.right) is None for c in parts for y in ast.walk(c.test))]
            use = [f"rcases Premises.item _ _ h{at + k} with h{at + k} | ⟨x{k}, h{at + k}⟩" for k in range(len(over))]
            return head + (f"∀ {bind.strip()}, " if bind else "") + " → ".join(f"({x})" for x in says) + " → False := by\n  intro " + " ".join([lean[x] for x in ints + lists] + hs) + "\n  " + " <;> ".join([*use, "(" + "; ".join([*squares, "omega"]) + ")"]) + end
        v = how
        some = " ".join(f"({x} : {'Int' if x[0] == 'n' else 'List Int'})" for x in lean.values())
        values = [f"({v[x]})" for x in ints] + [f"List.replicate {v[f'len({x})']} ({v.get(x + '[]', 0)})" for x in lists]
        one = "(first | omega | (simp only [List.length_replicate]; omega))"
        proofs = [f"by {one}"] * (len(says) - len(over)) + [f"by intro x h; rw [List.eq_of_mem_replicate h]; {one}" if v[f"len({x})"] else "by intro x h; simp at h" for x in over]
        return head + "".join(f"∃ {b}, " for b in some.replace(") (", ")|(").split("|") if b) + " ∧ ".join(f"({x})" for x in says) + " :=\n  " + (f"⟨{', '.join(values + proofs)}⟩" if len(values + proofs) > 1 else proofs[0]) + end

    def example(self):
        """The example in words"""
        what, v = self.answer()
        return ", ".join(f"{x} = {n}" if x[-2:] != "[]" else f"every item of {x[:-2]} = {n}" for x, n in v.items() if x[-2:] != "[]" or v.get(f"len({x[:-2]})"))


class Names(ast.NodeTransformer):
    """len(xs) -> len("xs")"""
    def visit_Call(self, n):
        return ast.Call(n.func, [ast.Constant(n.args[0].id)], [])


def copy_of(e):
    import copy
    return copy.deepcopy(e)


def show(e, lean):
    """An expression in Lean.  (// and % by a positive number are the same as / and % there)"""
    n = number(e)
    if n is not None:
        return f"({n})"
    go = lambda x: show(x, lean)
    if isinstance(e, ast.Name):
        return lean[e.id]
    if length(e):
        return f"({lean[length(e)]}.length : Int)"
    if isinstance(e, ast.BoolOp):
        return "(" + (" ∧ " if isinstance(e.op, ast.And) else " ∨ ").join(map(go, e.values)) + ")"
    if isinstance(e, ast.UnaryOp):
        return f"(¬ {go(e.operand)})" if isinstance(e.op, ast.Not) else f"(-{go(e.operand)})"
    if isinstance(e, ast.BinOp):
        return f"({go(e.left)} {({ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.FloorDiv: '/', ast.Mod: '%'})[type(e.op)]} {go(e.right)})"
    return "(" + " ∧ ".join(f"{go(a)} {SIGN[type(o)]} {go(b)}" for a, o, b in zip([e.left, *e.comparators], e.ops, e.comparators)) + ")"


def library():
    with open(os.path.join(HOME, "premises.lean")) as f:
        return f.read()
