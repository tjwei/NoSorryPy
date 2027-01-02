"""Python takes over in the middle of a compiled function.

When a number does not fit in 64 bits after the function has changed something, it cannot start again.  Instead the statement that failed starts again,
in Python: the variables become objects, and the rest of the function runs as an ordinary Python function, made from the same syntax tree.

    for i in range(n):                                  def f($r, $0, xs, i, n):          # $r: still on the way to the statement
        if xs[i]:                                           for $t in ($0 if $r else range(n)):
            g(i)                    x = x * i                   if not $r: i = $t
            x = x * i               fails                       if $r or xs[i]:
        xs[i] = 0                   ------->                        if not $r: g(i)
    return x                                                        $r = False
                                                                    x = x * i
                                                                xs[i] = 0
                                                            return x

A call whose result does not fit cannot be done again either.  Then the statement starts again with that result in the place of the call.

Nobody but the rest of the function may have the objects then: what it lets go goes away at once, as in Python.  So the compiled function gives them all away (`hand_over`), in a list
that is emptied into the dict $d, from which each is taken where it is needed: x = $d.pop("x")."""
import ast
import builtins
import inspect
import itertools
import warnings

from . import keys
from .check import MODULE, imports
from .ir import Const, Instr, OBJ, Temp, is_ref, unnamed


class Point:
    """The start of a simple statement, or of the test of an `if` or `while`"""
    def __init__(self, stmt, loops, again=False):
        self.stmt, self.loops, self.again = stmt, loops, again          # again: a `for`, with the present item once more; loops: [(ast.For, how to get the rest of its items or None)] around it


def parts(s):
    """The expressions of a statement, in the order in which they are evaluated"""
    return [s.value, *(s.targets if isinstance(s, ast.Assign) else [s.target])] if isinstance(s, (ast.Assign, ast.AnnAssign)) else [s.target, s.value] if isinstance(s, ast.AugAssign) \
        else [s.value] if isinstance(s, (ast.Return, ast.Expr)) else [s.test] if isinstance(s, (ast.If, ast.While)) else [s.iter] if isinstance(s, ast.For) else [s.items[0].context_expr] if isinstance(s, ast.With) else [s.test, s.msg] if isinstance(s, ast.Assert) else []


def renewed(s):
    """Does the statement s use a variable and give it another value after that, in an expression: x + (x := 5)?  Then it cannot start again."""
    seen = set()

    def visit(n):
        if isinstance(n, ast.NamedExpr):
            if visit(n.value) or n.target.id in seen:
                return True
        elif isinstance(n, ast.Name):
            seen.add(n.id)
        elif any(map(visit, ast.iter_child_nodes(n))):
            return True
        return False
    ps = [p for p in parts(s) if p is not None]
    return any(isinstance(n, ast.NamedExpr) for p in ps for n in ast.walk(p)) and any(map(visit, ps))


def before(s, k):
    """The expressions that are evaluated in the statement s before its part k, or None if that is not certain"""
    done = []

    def visit(n):
        """Evaluates n; True: k was reached"""
        if n is k:
            return True
        if isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) and any(x is k for x in ast.walk(n)):
            if first(n) is not None and any(x is k for x in ast.walk(first(n))):
                return visit(first(n))
            raise ValueError
        for c in [x for kv in zip(n.keys, n.values) for x in kv if x is not None] if isinstance(n, ast.Dict) else ast.iter_child_nodes(n):
            if visit(c):
                return True
        done.append(n)
        return False

    def first(n):
        """The first thing that a comprehension goes through is found before it starts"""
        return n.generators[0].iter if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) else None
    try:
        return done if any(p is not None and visit(p) for p in parts(s)) else None
    except ValueError:
        return None


def whole(nodes):
    """Those that are not part of others"""
    inner = {id(x) for n in nodes for x in ast.walk(n) if x is not n}
    return [n for n in nodes if id(n) not in inner]


def sides(n):
    """What an operator works on"""
    return [n.left, n.right] if isinstance(n, ast.BinOp) else [n.left, *n.comparators] if isinstance(n, ast.Compare) else []


def wanted(s, dynamic=lambda n: False, operator=lambda n: False):
    """ids of the expressions whose values are needed when a call in the statement s must not be done again: what is evaluated before it.
    dynamic(n): is n something else that can run any code?"""
    calls = [n for p in parts(s) if p is not None for n in ast.walk(p) if isinstance(n, ast.Call) or isinstance(n, ast.expr) and dynamic(n)]
    inner = {id(n) for k in calls for n in ast.walk(k) if n is not k} & set(map(id, calls))          # (also what is an argument of another call)
    return inner | {id(n) for k in calls for n in [*whole(before(s, k) or ()), *(sides(k) if operator(k) else ())] if isinstance(n, ast.expr) and not isinstance(n, (ast.Name, ast.Constant))}


def replaceable(s, calls, simple):
    """Can s start again with values in the place of the calls?  What comes before them is then evaluated a second time: only names, constants and
    arithmetic with numbers.  simple(n): is that so for n, and are its parts, or is it a method of something that is not changed?
    (Some may be in a part of a condition that was not reached.  Python then goes the same way again, and does not ask for them.)"""
    inside = {id(n) for k in calls for n in ast.walk(k)}
    return all(unchanged(s, k, inside, simple) for k in calls)


def unchanged(s, k, inside, simple):
    d = before(s, k)
    return d is not None and all(id(n) in inside or isinstance(n, (ast.Name, ast.Constant, ast.NamedExpr, ast.operator, ast.unaryop, ast.cmpop, ast.boolop, ast.expr_context)) or
                                 isinstance(n, ast.Attribute) and simple(n) or isinstance(n, (ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare)) and all(simple(c, id(c) in inside) for c in ast.iter_child_nodes(n) if isinstance(c, ast.expr)) or
                                 isinstance(n, ast.IfExp) and simple(n.test, id(n.test) in inside) for n in d)


def name(x, store=False):
    return ast.Name(x, ast.Store() if store else ast.Load())


def pop(x):
    """The value that the compiled function gave under this name; nobody has it any more after that"""
    return ast.Call(ast.Attribute(name("$d"), "pop", ast.Load()), [ast.Constant(x)], [])


def no(e):
    return ast.UnaryOp(ast.Not(), e)


class Replace(ast.NodeTransformer):
    """A copy in which some expressions are others: `what` gives the new one, or None"""
    def __init__(self, what):
        self.what = what

    def visit(self, n):
        r = self.what(n)
        if r is not None:
            return r
        new = type(n)(**{f: [self.visit(x) if isinstance(x, ast.AST) else x for x in v] if isinstance(v, list) else self.visit(v) if isinstance(v, ast.AST) else v
                         for f, v in ast.iter_fields(n)})
        return ast.copy_location(new, n) if hasattr(n, "lineno") else new


def rest(body, target, loops, special, again, ways):
    """The statements of `body` such that, as long as $r is true, everything before `target` is skipped.
    ways: {id of a `try`: how the code came to where `target` is, see Lower.s_Try}"""
    k = next(k for k, s in enumerate(body) if any(x is target for x in ast.walk(s)))
    s, out = body[k], [ast.If(name("$r"), [ast.Pass()], body[:k])] if k else []
    if s is target:
        go = ast.Assign([name("$r", True)], ast.Constant(False))
        if again:
            s = ast.copy_location(ast.For(s.target, ast.IfExp(name("$r"), pop(f"${loops.index(id(s))}"), s.iter), [go, *s.body], s.orelse), s)
            return [*out, s, *body[k + 1:]]
        if special is not s and isinstance(s, ast.While):            # the results are for the first test only
            first = ast.BoolOp(ast.And(), [name("$r"), no(ast.NamedExpr(name("$r", True), ast.Constant(False)))])
            return [*out, ast.copy_location(ast.While(ast.IfExp(first, special.test, s.test), s.body, s.orelse), s), *body[k + 1:]]
        out += [go, s] if special is s else [ast.If(name("$r"), [go, special], [s])]
        return out + body[k + 1:]
    inside = lambda b: any(x is target for t in b for x in ast.walk(t))
    if isinstance(s, ast.If):
        if inside(s.body):
            s = ast.If(ast.BoolOp(ast.Or(), [name("$r"), s.test]), rest(s.body, target, loops, special, again, ways), s.orelse)
        else:
            s = ast.If(ast.BoolOp(ast.And(), [no(name("$r")), s.test]), s.body, rest(s.orelse, target, loops, special, again, ways))
    elif isinstance(s, ast.While):
        if inside(s.body):
            s = ast.While(ast.BoolOp(ast.Or(), [name("$r"), s.test]), rest(s.body, target, loops, special, again, ways), s.orelse)
        else:
            s = ast.While(ast.BoolOp(ast.And(), [no(name("$r")), s.test]), s.body, rest(s.orelse, target, loops, special, again, ways))
    elif isinstance(s, ast.Try):
        go = lambda b: rest(b, target, loops, special, again, ways)
        j = next((j for j, h in enumerate(s.handlers) if inside(h.body)), None)
        if inside(s.body):
            s = ast.Try(go(s.body), s.handlers, s.orelse, s.finalbody)
        elif j is not None:                          # the exception is raised once more
            h = s.handlers[j]
            new = ast.copy_location(ast.ExceptHandler(h.type, h.name, go(h.body)), h)
            s = ast.Try([ast.If(name("$r"), [ast.Raise(pop(f"$e{id(s)}"))], s.body)], [*s.handlers[:j], new, *s.handlers[j + 1:]], s.orelse, s.finalbody)
        elif inside(s.orelse):
            s = ast.Try([ast.If(name("$r"), [ast.Pass()], s.body)], s.handlers, go(s.orelse), s.finalbody)
        else:                                        # in `finally`: what it interrupted happens again
            x = pop(f"$e{id(s)}")
            do = {"raise": lambda: ast.Raise(x), "return": lambda: ast.Return(x), "nothing": lambda: ast.Return(None), "break": ast.Break, "continue": ast.Continue, "pass": ast.Pass}[ways[id(s)]]()
            s = ast.Try([ast.If(name("$r"), [do], [ast.Try(s.body, s.handlers, s.orelse, [])] if s.handlers else s.body)], [], [], go(s.finalbody))
    elif isinstance(s, ast.With):                    # what is to be called at the end is known already
        i, t = s.items[0], f"$t{id(s)}"
        s = ast.copy_location(ast.With(s.items[1:], s.body), s) if s.items[1:] else None
        inner = rest([s] if s else body[k].body, target, loops, special, again, ways)
        if i.optional_vars is not None:
            inner = [ast.If(name("$r"), [ast.Pass()], [ast.Assign([i.optional_vars], name(t)), ast.Delete([ast.Name(t, ast.Del())])]), *inner]
        s = ast.With([ast.withitem(ast.IfExp(name("$r"), ast.Call(name("$within"), [pop(f"$e{id(i)}")], []), i.context_expr), i.optional_vars and name(t, True))], inner)
    elif isinstance(s, ast.For):
        at = loops.index(id(s)) if id(s) in loops else None
        items = ast.IfExp(name("$r"), pop(f"${at}") if inside(s.body) else ast.Tuple([], ast.Load()), s.iter)
        if inside(s.body):
            t = f"$t{at}"
            s = ast.For(name(t, True), items, [ast.If(name("$r"), [ast.Pass()], [ast.Assign([s.target], name(t)), ast.Delete([ast.Name(t, ast.Del())])]), *rest(s.body, target, loops, special, again, ways)], s.orelse)
        else:
            s = ast.For(s.target, items, s.body, rest(s.orelse, target, loops, special, again, ways))
    else:
        raise AssertionError(type(s))
    return [*out, ast.copy_location(s, body[k]), *body[k + 1:]]


def list_from(s, k):
    while k < len(s):
        yield s[k]
        k += 1


def list_back(s, k):
    while 0 < k <= len(s):
        k -= 1
        yield s[k]


def dict_from(d, n, done, what):
    if len(d) != n:
        raise RuntimeError("dictionary changed size during iteration")
    yield from itertools.islice(getattr(d, what)(), done, None)


def set_from(s, n, done):
    if len(s) != n:
        raise RuntimeError("Set changed size during iteration")
    yield from itertools.islice(s, done, None)


# the rest of the items of a loop
ITEMS = {"range": lambda i, n, step: range(i, i + n * step, step), "until": lambda i, stop, step: range(i + step, stop, step), "after": lambda i, n, step: range(i + step, i + n * step, step),
         "list": list_from, "back": list_back, "enumerate": lambda k, it: enumerate(it, k), "zip": lambda *its: zip(*its), "iter": lambda it: it, "first": lambda x, it: itertools.chain((x,), it), "dict": dict_from, "set": set_from}


class Within:
    """Stands for a context manager that was entered already"""
    def __init__(self, leave):
        self.leave = leave

    def __enter__(self):
        pass

    def __exit__(self, *e):
        return self.leave(*e)


class Unset:
    def __repr__(self):
        return "<no value>"


UNSET = Unset()                                      # stands for a variable that has no value yet


def thaw(x, memo):
    """x with ordinary lists and dicts, also inside of lists, dicts and tuples; the same one twice stays the same one"""
    from .._build import base
    t = type(x)
    if id(x) in memo:
        return memo[id(x)][0]
    if t in base().nlist_types.values() or t in base().ndict_types.values():
        r = [] if t in base().nlist_types.values() else {}
        memo[id(x)] = r, x
        r.extend(thaw(v, memo) for v in x) if type(r) is list else r.update((k, thaw(v, memo)) for k, v in x.items())
        return r
    if t is tuple:
        ys = tuple(thaw(v, memo) for v in x)
        return ys if any(a is not b for a, b in zip(x, ys)) else x
    if t in (list, dict):
        memo[id(x)] = x, x
        for k, v in list(enumerate(x) if t is list else x.items()):
            w = thaw(v, memo)
            if w is not v:
                x[k] = w
    return x


class Other:
    """a + b or a < b, where the method of a has returned NotImplemented: what Python does then (Objects/abstract.c, binary_op1; Objects/object.c, do_richcompare)"""
    no = NotImplemented
    SIGNS = {"Add": "+", "Sub": "-", "Mult": "*", "MatMult": "@", "Div": "/", "FloorDiv": "//", "Mod": "%", "Pow": "** or pow()", "LShift": "<<", "RShift": ">>", "BitAnd": "&", "BitOr": "|", "BitXor": "^",
             "Lt": "<", "LtE": "<=", "Gt": ">", "GtE": ">=", "Eq": "==", "NotEq": "!="}
    BACK = {"Add": "radd", "Sub": "rsub", "Mult": "rmul", "MatMult": "rmatmul", "Div": "rtruediv", "FloorDiv": "rfloordiv", "Mod": "rmod", "Pow": "rpow", "LShift": "rlshift", "RShift": "rrshift",
            "BitAnd": "rand", "BitOr": "ror", "BitXor": "rxor", "Lt": "gt", "LtE": "ge", "Gt": "lt", "GtE": "le", "Eq": "eq", "NotEq": "ne"}

    def __call__(self, op, a, b):
        op, inplace = op.removeprefix("i"), op[0] == "i"
        compares = op in ("Lt", "LtE", "Gt", "GtE", "Eq", "NotEq")
        f = getattr(type(b), f"__{self.BACK[op]}__", None) if compares or type(a) is not type(b) else None
        r = NotImplemented
        if inplace:                                  # a += b: that was __iadd__
            g = getattr(type(a), f"__{self.BACK[op][1:]}__", None)
            r = NotImplemented if g is None else g(a, b)
        if r is NotImplemented and f is not None:
            r = f(b, a)
        if r is not NotImplemented:
            return r
        if op in ("Eq", "NotEq"):
            return (a is b) == (op == "Eq")
        x, y, eq = type(a).__name__, type(b).__name__, "=" * inplace
        raise TypeError(f"'{self.SIGNS[op]}' not supported between instances of '{x}' and '{y}'" if compares else f"unsupported operand type(s) for {self.SIGNS[op] if not inplace else '**' * (op == 'Pow') or self.SIGNS[op]}{eq}: '{x}' and '{y}'")


OTHER = Other()


class Resume:
    """Callable: the rest of a function.  Arguments: the values of `names` and `maybe` (or UNSET), what `loops` need, and the results of the calls that are not done again."""

    def __init__(self, fn, point, names, maybe, loops, calls, convert, file, cls=None, thaw=False):
        """loops: [(ast.For, recipe)]; a recipe is (kind of ITEMS, parts): a part is a recipe, or None for the next argument.
        convert: {id of an expression: type}, where new lists and dicts have to get native storage"""
        self.maybe = maybe
        self.node, self.point, self.names, self.loops, self.calls, self.convert, self.file, self.fn, self.globals = fn, point, names + [f"$e{id(s)}" for s, _, x, _ in point.caught if x] + maybe, loops, calls, convert, file, None, None
        self.thaw = thaw                             # do lists and dicts with native storage become ordinary ones?
        self.cls = cls                               # name of the class, if it is a method
        self.keep = [n for n in ast.walk(fn)]        # the ids stay valid
        self.methods, self.old = {}, []
        self.early = self.looked_up()
        self.method_of = None                        # id of the last of `calls`, if that is an operator and its value what the method returned

    def looked_up(self):
        """{id of a name: name} for those of the module that Python has looked up already, because they come before the last call that is done: f in f(g()).  Something else may have that name by now."""
        if not self.calls:
            return {}
        own = {n.arg for n in self.keep if isinstance(n, ast.arg)} | {n.id for n in self.keep if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {x for n in self.keep for x, _ in imports(n)}
        inside = {id(n) for c in self.calls for n in ast.walk(c)}
        nodes = [n for c in self.calls for n in before(self.point.stmt, c) or ()]
        self.methods = {id(n): n.attr for n in nodes if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and id(n) not in inside and isinstance(n.value, ast.Name) and n.value.id != MODULE}
        return {id(n): n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in inside and n.id not in own and n.id != MODULE and n.id != "super"}

    def title(self):
        x = self.node.name
        return x.split("-")[-2] if "-" in x else x

    def helpers(self):
        """See inner.py"""
        return {x: f for x, (f, _) in getattr(self.node, "fp_helpers", {}).items()}

    def bind(self, g):
        self.globals = g
        missing = object()
        have = {x: g.get(x, getattr(builtins, x, missing)) for x in self.early.values()}
        self.early = {k: x for k, x in self.early.items() if have[x] is not missing}
        self.old = [have[x] for x in dict.fromkeys(self.early.values())]          # what they are while the code is being loaded
        self.known = {(c, x): inspect.getattr_static(c, x) for x in set(self.methods.values()) for c in list(g.values()) if isinstance(c, type) and "__fp_fields__" in c.__dict__ and hasattr(c, x)}
        return self

    def tree(self):
        s = self.point.stmt
        varying, special, values = set(), s, {id(c): f"$v{k}" for k, c in enumerate(self.calls)}

        def change(n):
            if special is None and id(n) in values and id(n) == self.method_of:             # what its method has returned
                left, right = (n.left, n.right) if isinstance(n, ast.BinOp) else (n.left, n.comparators[0])
                op = type(n.op if isinstance(n, ast.BinOp) else n.ops[0]).__name__
                v = ast.Compare(ast.NamedExpr(name("$t", True), pop(values[id(n)])), [ast.Is()], [ast.Attribute(name("$other"), "no", ast.Load())])
                return ast.copy_location(ast.IfExp(v, ast.Call(name("$other"), [ast.Constant(op), r.visit(left), r.visit(right)], []), no(name("$t")) if op == "NotEq" and n.fp_via == "__eq__" else name("$t")), n)
            if special is None and id(n) in values:
                return pop(values[id(n)])
            if special is None and id(n) in self.early:
                return name(f"$old_{n.id}")
            if special is None and id(n) in self.methods:
                return ast.copy_location(ast.Call(name("$method"), [r.visit(n.value), ast.Constant(n.attr)], []), n)
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == MODULE:
                varying.add(n.attr)
                return ast.copy_location(ast.Name(n.attr, n.ctx), n)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "super" and not n.args:
                return ast.copy_location(ast.Call(n.func, [name(self.cls), name(self.names[0])], []), n)
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], (ast.Tuple, ast.List)):
                star = next((e for e in n.targets[0].elts if isinstance(e, ast.Starred) and id(e) in self.convert), None)
                if star is not None:                 # a, *b = c: b gets native storage
                    s = ast.copy_location(ast.Assign([r.visit(t) for t in n.targets], r.visit(n.value)), n)
                    x = star.value.id
                    return ast.copy_location(ast.If(ast.Constant(True), [s, ast.Assign([name(x, True)], ast.Call(name("$native"), [name(x), ast.Constant(unnamed(self.convert[id(star)]))], []))], []), n)
            t = self.convert.get(id(n))
            if t is not None and not isinstance(n, ast.Starred):
                kids = {f: [r.visit(x) if isinstance(x, ast.AST) else x for x in v] if isinstance(v, list) else r.visit(v) if isinstance(v, ast.AST) else v for f, v in ast.iter_fields(n)}
                return ast.copy_location(ast.Call(name("$native"), [ast.copy_location(type(n)(**kids), n), ast.Constant(unnamed(t))], []), n)
        r = Replace(change)
        if self.calls:
            special = None
            special = r.visit(s)
        body = [r.visit(b) for b in rest(self.node.body, s, [id(l) for l, _ in self.loops], special, self.point.again, {id(s): k for s, k, *_ in self.point.caught})]
        plain = [x for x in self.names if x[0] != "$"]
        body[:0] = [ast.If(ast.Constant(False), [ast.Expr(name(x)) for x in self.order()], [])] * bool(self.names) + [ast.Assign([name(x, True)], pop(x)) for x in plain] + [ast.If(ast.Compare(name(x), [ast.Is()], [name("$unset")]), [ast.Delete([ast.Name(x, ast.Del())])], []) for x in self.maybe]
        if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(self.node)):         # (perhaps none is left)
            body.insert(0, ast.If(ast.Constant(False), [ast.Expr(ast.Yield())], []))
        if varying:
            body.insert(0, ast.Global(sorted(varying)))
        args = ["$native", "$within", "$unset", "$r", "$d", "$method", "$other", *(f"$old_{x}" for x in dict.fromkeys(self.early.values())), *self.helpers()]
        d = ast.FunctionDef(self.title(), ast.arguments([], [ast.arg(a) for a in args], None, [], [], None, []), body, [])
        m = ast.Module([ast.copy_location(d, self.node)], [])
        return ast.fix_missing_locations(m)

    def order(self):
        """The variables as Python numbers them: in this order they go away at the end of the function"""
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                f = compile(keys.back(ast.Module([self.node], [])), self.file, "exec", dont_inherit=True)
            return [x for x in next(c for c in f.co_consts if hasattr(c, "co_code") and c.co_name == self.node.name).co_varnames if x in self.names]
        except (SyntaxError, ValueError, StopIteration):
            return []

    def make(self):
        from . import driver
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            f = compile(keys.back(self.tree()), self.file, "exec", dont_inherit=True)
        co = next(c for c in f.co_consts if hasattr(c, "co_code"))
        self.fn = type(lambda: 0)(co, self.globals, self.title())

        def native(x, t):
            try:
                return driver.to_native(x, t, {})
            except (OverflowError, TypeError):       # with something that no such list can hold: it stays an ordinary one
                return x
        self.native = native

    def start(self, box):
        """(the function that does the rest, what it is called with).  The machine code calls it: no frame of ours is between, where the program counts frames (sys._getframe)"""
        if self.fn is None:
            self.make()
        return self.fn, self.native, Within, UNSET, True, self.unpack(box), self.method, OTHER, *self.old, *self.helpers().values()

    def __call__(self, box):
        f, *args = self.start(box)
        return f(*args)

    def method(self, o, x):
        """o.x as it was before the calls that are done: the method may be another one now"""
        of, c = (None, o) if isinstance(o, type) else (o, type(o))
        f = self.known.get((c, x))
        return f.__get__(of, c) if callable(f) and hasattr(type(f), "__get__") or isinstance(f, (staticmethod, classmethod)) else getattr(o, x)

    def unpack(self, box):
        """{name: value} of what is in the list box, which is empty after that"""
        args = box[:]
        box.clear()
        if self.thaw:
            memo = {}
            args = [thaw(a, memo) for a in args]
        n = len(self.names)
        more = iter(args[n:])

        def items(recipe):
            kind, *parts = recipe
            return ITEMS[kind](*[items(p) if isinstance(p, tuple) else next(more) if p is None else p for p in parts])
        loops = [itertools.chain((None,), items(r)) for _, r in self.loops]
        if self.point.again:
            next(loops[-1])
        return {**{f"${k}": x for k, x in enumerate(loops)}, **dict(zip(self.names, args)), **{f"$v{k}": x for k, x in enumerate(more)}}


def hand_over(f, what, unset):
    """Where Python does the rest of f: the variables are put into a list, and f forgets them.  what: {number of an object of the table: its key}; unset: the number of UNSET"""
    made = {i.dst.n: what.get(i.mode, ("",))[0] == "resume" for b in f.blocks for i in b.ins if i.op == "konst"}
    L = f.lower
    mine = [x for x in getattr(L, "owning", ()) if x in f.locals and is_ref(f.locals[x]) and x not in L.handled] if L is not None else []
    for b in f.blocks:
        k = 0
        while k < len(b.ins):
            i = b.ins[k]
            if i.op == "vrt" and i.mode in ("resume", "call") and isinstance(i.args[0], Temp):
                if made.get(i.args[0].n):
                    used = {a.n for j in [*b.ins[k + 1:], b.term] for x in j.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp)}
                    keep = {j.mode for j in b.ins[:k] if j.op == "load" and j.dst.n in used}
                    box, none, old = f.temp(OBJ), f.temp(OBJ), []
                    new = [Instr("konst", [], none, unset), Instr("vrt", [none, *i.args[1:]], box, "pack", i.err, i.line)]
                    for x in mine:
                        if x not in keep:
                            old.append(f.temp(f.locals[x]))
                            new += [Instr("load", [], old[-1], x, line=i.line), Instr("store", [Const(None, f.locals[x])], mode=x, line=i.line), Instr("release", [old[-1]], line=i.line)]
                    i.args, i.mode = [i.args[0], box], "rest_" + i.mode
                    b.ins[k:k] = new
                    k += len(new)
            k += 1
