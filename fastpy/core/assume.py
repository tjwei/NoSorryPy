"""What a function may take for granted: `@native(assume="...")`, and the asserts that it begins with (theorems/premises.py says what they can be).

With an assumed premise P the body is there twice, `if P: body` and `else: body`.  In the first one the intervals of the numbers are known from the test, as after any
other `if`; what is known about the items of a list is passed on to passes.items().  So a premise that does not hold costs a little time and changes nothing else."""
import ast
import copy
import os

from ..theorems import premises
from ..theorems.premises import LONG, MAX, MIN, Bad, Clause, Premises, clauses, length, number, plus, value

FITS = 2**62
NONE = frozenset()


def wishes():
    """FASTPY_ASSUME="f: 0 <= n < 1000; C.g: len(xs) > 0": premises for a program whose text stays as it is"""
    out = {}
    for x in os.environ.get("FASTPY_ASSUME", "").split(";"):
        name, _, text = x.partition(":")
        if text.strip():
            out.setdefault(name.strip(), []).append(text.strip())
    return out


def parameters(n, method):
    """-> (names of the int parameters, {name of one that has a length: is it a list of ints?})"""
    ints, lists = set(), {}
    for k, a in enumerate([*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs]):
        t = a.annotation
        if isinstance(t, ast.Constant) and isinstance(t.value, str):
            try:
                t = ast.parse(t.value, mode="eval").body
            except SyntaxError:
                continue
        if t is None:
            continue
        t = ast.unparse(t)
        if t == "int":
            ints.add(a.arg)
        elif t.partition("[")[0] in ("list", "str", "bytes", "tuple", "dict", "set", "frozenset", "buffer", "array"):
            lists[a.arg] = t == "list[int]"
    return ints, lists


def put(n, texts, method=False):
    """Changes the function n so that it uses the premises; notes in it: fp_premises, and fp_bad = [(line, code, message)]"""
    ints, lists = parameters(n, method)
    doc = [s for s in n.body[:1] if isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str)]
    must, n.fp_bad, n.fp_other = [], [], []
    for s in n.body[len(doc):]:
        if not isinstance(s, ast.Assert):
            break
        try:
            c = clauses(s.test, s.lineno, ints, lists)
        except Bad as e:
            n.fp_other.append((s.lineno, str(e)))    # some other condition
            continue
        must += c
        s.fp_items = items(c)
    given = []
    for text, line in texts:
        try:
            given += clauses(ast.parse(text.strip(), mode="eval").body, line, ints, lists)
        except SyntaxError:
            n.fp_bad.append((line, "premise", f"`{text}` is no expression"))
        except Bad as e:
            n.fp_bad.append((line, "premise", str(e)))
    n.fp_premises = p = Premises(given + must, ints, lists)
    n.fp_must = must
    if not given or n.fp_bad:
        return
    what, how = p.answer()
    if what == "contradictory" and any(c in given for c in how):
        n.fp_bad.append((next(c.line for c in how if c in given), "contradiction", contradiction(how)))
        return
    split(n, doc, given, lists)


def answer(n):
    """What is known about the premises of a function that went through put(): ("none" | "contradictory" | "consistent" | "unknown", [(line, reason)], example)"""
    p = getattr(n, "fp_premises", None)
    if p is None:
        return "none", [], ""
    wrong = [(line, why) for line, code, why in n.fp_bad if code == "premise"]
    what, how = p.answer()
    if what == "contradictory":                      # (whatever the others say)
        return what, [(how[-1].line, contradiction(how))], ""
    if wrong or n.fp_other:
        return "unknown", wrong or [(line, f"it is not known whether this can hold: {why}") for line, why in n.fp_other], ""
    if what == "unknown":
        return what, [(c.line, f"it is not known whether `{c}` can hold together with the other premises") for c in how], ""
    return ("consistent" if p.parts else "none"), [], p.example()


def report(tree):
    """[(function, line, code, severity, message)] for a tree that went through driver.goals()"""
    out = []
    for name, n in functions(tree):
        if getattr(n, "fp_premises", None) is None:
            continue
        out += [(name, line, code, "error", why) for line, code, why in n.fp_bad]
        what, why, _ = answer(n)
        if what == "contradictory" and not any(code == "contradiction" for _, code, _ in n.fp_bad):
            out += [(name, line, "contradiction", "error", f"{w}, so that every call raises AssertionError") for line, w in why]
        elif what == "unknown" and not n.fp_bad and not n.fp_other:
            out += [(name, line, "premise", "warning", w) for line, w in why]
    return out


def functions(tree):
    return [*((n.name, n) for n in tree.body if isinstance(n, ast.FunctionDef)), *((f"{c.name}.{n.name}", n) for c in tree.body if isinstance(c, ast.ClassDef) for n in c.body if isinstance(n, ast.FunctionDef))]


def contradiction(parts):
    return f"the premise can never hold: `{parts[0]}`" if len(parts) == 1 else "these premises contradict each other: " + ", ".join(f"`{c}`" for c in parts)


def items(parts):
    """{list: (least, greatest item, the lists that are longer than every item is great)}; {("len", list): (least, greatest length, nothing)}"""
    out = {}

    def sides(e):
        if isinstance(e, ast.BoolOp) and isinstance(e.op, ast.And):
            return [x for v in e.values for x in sides(v)]
        return [(a, type(o), b) for a, o, b in zip([e.left, *e.comparators], e.ops, e.comparators)] if isinstance(e, ast.Compare) else []
    for c in parts:
        if not c.over:
            for a, o, b in sides(c.test):            # len(xs) against a constant
                if length(b) and number(a) is not None:
                    a, o, b = b, {ast.Lt: ast.Gt, ast.Gt: ast.Lt, ast.LtE: ast.GtE, ast.GtE: ast.LtE}.get(o, o), a
                if length(a) and number(b) is not None:
                    n, (lo, hi, _) = number(b), out.get(("len", length(a)), (0, LONG, NONE))
                    out["len", length(a)] = {ast.Lt: (lo, min(hi, n - 1), NONE), ast.LtE: (lo, min(hi, n), NONE), ast.Gt: (max(lo, n + 1), hi, NONE), ast.GtE: (max(lo, n), hi, NONE),
                                             ast.Eq: (max(lo, n), min(hi, n), NONE)}.get(o, (lo, hi, NONE))
            continue
        lo, hi, longer = out.get(c.over, (MIN, MAX, NONE))
        for a, o, b in sides(c.test):
            case = premises.Case()
            d = plus(value(a, case, {c.item: "[]"}), value(b, case, {c.item: "[]"}), -1)
            k, f = d.pop(1, 0), d.pop("[]", 0)
            if abs(f) != 1 or case.known or o is ast.NotEq:
                continue
            for less in {ast.Lt: [1], ast.LtE: [0], ast.Gt: [-1], ast.GtE: [-0.0], ast.Eq: [0, -0.0]}[o]:
                up = str(less)[0] != "-"             # item * f + d + k <= 0 (or >= 0)
                e = k + (1 if less == 1 else -1 if less == -1 else 0)
                if not d:
                    if (f > 0) == up:
                        hi = min(hi, -e if f > 0 else e)
                    else:
                        lo = max(lo, -e if f > 0 else e)
                elif len(d) == 1 and (f > 0) == up:
                    (x, g), = d.items()
                    if x[:4] == "len(" and g == -f and (e if f > 0 else -e) >= 1:
                        longer, hi = longer | {x[4:-1]}, min(hi, LONG - 1)
        out[c.over] = lo, hi, longer
    return out


def largest(e, b, top):
    """The largest absolute value that some part of e can have, if every number in it is at most b"""
    n = number(e)
    if n is not None:
        return abs(n)
    if isinstance(e, ast.Name):
        return b
    if length(e):
        return min(b, LONG)
    if isinstance(e, ast.UnaryOp):
        return largest(e.operand, b, top)
    x, y = largest(e.left, b, top), largest(e.right, b, top)
    r = x * y if isinstance(e.op, ast.Mult) else x if isinstance(e.op, (ast.FloorDiv, ast.Mod)) else x + y
    top.append(r)
    return max(r, y)


def bounded(e):
    """Tests in front of e, after which nothing in it leaves 64 bits.  They make the premise a little stronger, for numbers near 2**62"""
    sums = [x for x in ast.walk(e) if isinstance(x, ast.BinOp) and number(x) is None]
    if not sums:
        return []
    b = 2**62

    def good(b):
        top = [0]
        for x in sums:
            largest(x, b, top)
        return max(top) <= FITS
    while b > 1 and not good(b):
        b //= 2
    if b <= 1:
        raise Bad(f"`{ast.unparse(e)}` has too large numbers")
    names, out = {}, []
    for s in sums:
        for x in ast.walk(s):
            if isinstance(x, ast.Name) and not any(isinstance(c, ast.Call) and (c.func is x or x in c.args) for c in ast.walk(s)):
                names[x.id] = x
            elif length(x) and b < LONG:
                names[length(x), 0] = x
    for x in names.values():
        out.append(ast.Compare(ast.Constant(-b), [ast.LtE(), ast.LtE()], [copy.deepcopy(x), ast.Constant(b)]))
    return out


def fold(e):
    """Constants that the compiler would have to compute: 10**6, 2**70 (true or false here)"""
    class Fold(ast.NodeTransformer):
        def visit(self, x):
            n = number(x) if isinstance(x, ast.expr) else None
            return ast.Constant(n) if n is not None else self.generic_visit(x)

        def visit_Compare(self, x):
            return x
    e = Fold().visit(copy.deepcopy(e))
    big = lambda x: isinstance(x, ast.Constant) and not MIN <= x.value <= MAX
    OPS = {ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b, ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}

    class Big(ast.NodeTransformer):
        def visit_Compare(self, x):
            parts = []
            for a, o, b in zip([x.left, *x.comparators], x.ops, x.comparators):
                u, v = number(a), number(b)
                if big(a) or big(b) or u is not None and v is not None:         # the other side is a number of 64 bits
                    parts.append(ast.Constant(OPS[type(o)](u if u is not None else 0, v if v is not None else 0)))
                else:
                    parts.append(ast.Compare(a, [o], [b]))
            parts = [p for p in parts if not (isinstance(p, ast.Constant) and p.value is True)]
            return ast.Constant(True) if not parts else parts[0] if len(parts) == 1 else ast.BoolOp(ast.And(), parts)
    for x in ast.walk(e):
        for f, v in ast.iter_fields(x):
            if isinstance(v, ast.expr) and not isinstance(v, ast.Constant) and number(v) is not None:
                setattr(x, f, ast.Constant(number(v)))
            elif isinstance(v, list):
                v[:] = [ast.Constant(number(y)) if isinstance(y, ast.expr) and number(y) is not None else y for y in v]
    return Big().visit(e)


def written(body):
    """Names of variables whose items or length the statements may change.  (Where one is missing here, passes.items() uses less of the premise)"""
    out = set()
    for s in body:
        for x in ast.walk(s):
            if isinstance(x, ast.Subscript) and isinstance(x.ctx, (ast.Store, ast.Del)) and isinstance(x.value, ast.Name):
                out.add(x.value.id)
            elif isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and isinstance(x.func.value, ast.Name):
                out.add(x.func.value.id)
            elif isinstance(x, ast.AugAssign) and isinstance(x.target, ast.Name):
                out.add(x.target.id)
            elif isinstance(x, ast.Assign) and isinstance(x.value, ast.Name):            # (another name for it)
                out.add(x.value.id)
    return out


def split(n, doc, given, lists):
    var, put_ = (lambda x: ast.Name(x, ast.Load())), (lambda x, v: ast.Assign([ast.Name(x, ast.Store())], v))
    try:
        tests = [t for c in given if not c.over for t in [*bounded(c.test), fold(c.test)]]
        loops = {}
        for c in given:
            if c.over:
                class Item(ast.NodeTransformer):
                    def visit_Name(self, x):
                        return var("$x") if x.id == c.item else x
                loops.setdefault(c.over, []).extend(Item().visit(copy.deepcopy(t)) for t in [*bounded(c.test), fold(c.test)])
    except Bad as e:
        n.fp_bad.append((given[0].line, "premise", str(e)))
        return
    facts = items(given)
    body = n.body[len(doc):]
    outer = [x for s in body for x in ast.walk(s) if isinstance(x, ast.Global)]
    if outer:                                        # (once in a function)
        class Gone(ast.NodeTransformer):
            def visit_Global(self, x):
                return ast.Pass()
        body = [Gone().visit(s) for s in body]
        body[:0], doc = [], doc + [ast.Global(sorted({x for g in outer for x in g.names}))]
    changed = written(body)
    types = {a.arg: ast.unparse(a.annotation) for a in [*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs] if a.annotation}
    kept = {x if type(x) is str else x[1] for x in facts} | {y for f in facts.values() for y in f[2]}
    pairs = {tuple(sorted((x, y))) for x in kept for y in changed if y in lists and y != x and types.get(x) == types.get(y)}
    tests += [ast.Compare(var(x), [ast.IsNot()], [var(y)]) for x, y in sorted(pairs)]
    tests = [t for t in tests if not (isinstance(t, ast.Constant) and t.value is True)]
    every = lambda: copy.deepcopy(tests[0]) if len(tests) == 1 else ast.BoolOp(ast.And(), copy.deepcopy(tests))
    out = []
    if loops:
        check = [put_("$bad", ast.Constant(False))]
        for k, (xs, ts) in enumerate(loops.items()):
            check.append(ast.For(ast.Name("$x", ast.Store()), var(xs), [put_("$bad", bad(ts))], []))
        check.append(put_("$ok", ast.UnaryOp(ast.Not(), var("$bad"))))
        out = [put_("$ok", ast.Constant(False)), *([ast.If(every(), check, [])] if tests else check)]
        test = ast.BoolOp(ast.And(), [var("$ok"), *copy.deepcopy(tests)]) if tests else var("$ok")
    else:
        test = every() if tests else ast.Constant(True)
    if isinstance(test, ast.Constant):
        return
    first = ast.If(test, copy.deepcopy(body), body)
    first.fp_items = {**facts, None: frozenset(pairs)} if facts else {}
    n.body = [*doc, *out, first]
    at = body[0]
    for s in [*out, first.test, *doc]:
        for x in ast.walk(s):
            if isinstance(x, (ast.expr, ast.stmt)) and not hasattr(x, "lineno"):
                ast.copy_location(x, at)
    ast.copy_location(first, at)
    for x in ast.walk(first.test):
        if isinstance(x, ast.expr):
            ast.copy_location(x, at)
    for s in out:
        for x in ast.walk(s):
            if isinstance(x, (ast.expr, ast.stmt)):
                ast.copy_location(x, at)


def bad(tests):
    """$bad | (one of the tests is false), without a jump, so that several items can be tested at a time"""
    e = ast.Name("$bad", ast.Load())

    def no(t):
        if isinstance(t, ast.BoolOp):
            r = no(t.values[0])
            for v in t.values[1:]:
                r = ast.BinOp(r, ast.BitOr() if isinstance(t.op, ast.And) else ast.BitAnd(), no(v))
            return r
        if isinstance(t, ast.Compare):
            r = None
            for a, o, b in zip([t.left, *t.comparators], t.ops, t.comparators):
                c = ast.Compare(copy.deepcopy(a), [premises.SWAP[type(o)]()], [copy.deepcopy(b)])
                r = c if r is None else ast.BinOp(r, ast.BitOr(), c)
            return r
        if isinstance(t, ast.UnaryOp):
            return ast.UnaryOp(ast.Not(), no(t.operand))
        return ast.Constant(not t.value)
    for t in tests:
        e = ast.BinOp(e, ast.BitOr(), no(t))
    return e
