"""Syntax that the code generator does not know is rewritten here, once per function:

  match, import, async for/with      -> ordinary statements
  yield / await inside expressions   -> statements with temporaries, in the original evaluation order
  nested functions, lambdas,         -> separate functions (FnInfo.children); the variables they use from outside
  generator expressions                 become extra leading parameters

A captured variable is passed by value when nobody can see the difference, otherwise through a cell that
holds it with its own C type.  Nested functions that are only ever called are called directly."""
import ast
import builtins
import copy
import types as pytypes

from . import _match


class Unsupported(Exception):
    pass


class Lifted(ast.expr):
    """Direct call of a nested function."""
    _fields = ("caps", "args", "keywords")


class Closure(ast.expr):
    """A nested function as an object."""
    _fields = ("caps", "defaults", "kwdefaults")


class CellRef(ast.expr):
    """The cell of a shared variable itself, to hand it on."""
    _fields = ()


class Let(ast.expr):
    """Assignment as an expression; unlike a walrus the name is a temporary that nothing else assigns."""
    _fields = ("target", "value")


class Bind(ast.expr):
    """Assign several names; true."""
    _fields = ("targets", "values")


class Fun(ast.expr):
    """Before lifting: a lambda (args is None) or the immediate call of a generated function."""
    _fields = ("node", "args")
    transient = False


FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
COMPS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
CONSUMERS = {sum, any, all, list, tuple, set, frozenset, sorted, dict, min, max}


def all_args(node):
    """Every parameter in the order of the compiled function."""
    a = node.args
    return a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]


def is_const(e):
    return isinstance(e, ast.Constant) or isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub) and isinstance(e.operand, ast.Constant)


def name(n, ctx=None):
    return ast.Name(n, ctx or ast.Load())


def store(n):
    return ast.Name(n, ast.Store())


def const(v):
    return ast.Constant(v)


def call(f, *args):
    return ast.Call(const(f) if callable(f) else f, list(args), [])


def builtin(f, *args):
    return ast.Call(ast.Name(f, ast.Load()), list(args), [])


def at(new, old):
    """Give generated nodes the location of the code they stand for."""
    for x in new if isinstance(new, list) else [new]:
        for n in ast.walk(x):
            if isinstance(n, (ast.expr, ast.stmt, ast.keyword, ast.arg, ast.excepthandler)) and not hasattr(n, "lineno"):
                ast.copy_location(n, old)
    return new


def walk_own(node):
    """Nodes that belong to this function itself. Nested functions and classes are yielded but not entered."""
    todo = list(node.body)[::-1]
    while todo:
        n = todo.pop()
        yield n
        if isinstance(n, FUNCS):
            todo += [d for d in n.args.defaults + [k for k in n.args.kw_defaults if k] + n.decorator_list][::-1]
        elif isinstance(n, ast.ClassDef):
            todo += (n.decorator_list + n.bases + n.keywords)[::-1]
        elif isinstance(n, Fun):
            todo += (n.args if n.args is not None else n.node.args.defaults + [k for k in n.node.args.kw_defaults if k])[::-1]
        elif isinstance(n, ast.Lambda):
            todo += [d for d in n.args.defaults + [k for k in n.args.kw_defaults if k]][::-1]
        else:
            todo += list(ast.iter_child_nodes(n))[::-1]


def inside(code, n):
    """Does the code come from node n? Several lambdas may share a line."""
    lo, hi = (n.lineno, n.col_offset), (n.end_lineno, n.end_col_offset)
    ps = [(l, c) for l, _, c, e in code.co_positions() if l is not None and c is not None and (c, e) != (0, 0)]
    return all(lo <= p <= hi for p in ps)


def find_code(code, nm, line, argnames=None, node=None):
    """Code object of a nested function or class."""
    for c in code.co_consts:
        if isinstance(c, pytypes.CodeType):
            if c.co_name == nm and c.co_firstlineno == line and (argnames is None or c.co_varnames[:len(argnames)] == argnames) and (node is None or inside(c, node)):
                return c
            if c.co_name == "<genexpr>":                     # may have been expanded into the function around it
                r = find_code(c, nm, line, argnames, node)
                if r:
                    return r
    return None


# ---------------------------------------------------------------- statements
class Simplify(ast.NodeTransformer):
    """match, import, async for/with, await."""

    def __init__(self, g):
        self.g, self.n = g, 0

    def tmp(self, k="m"):
        self.n += 1
        return f"{k}__{self.n}"

    def visit_ClassDef(self, n):
        return n

    # ---- match
    def visit_Match(self, n):
        self.generic_visit(n)
        s = self.tmp()
        out = [ast.Assign([store(s)], n.subject)]
        els = []
        for c in reversed(n.cases):
            caps = []
            test = self.pattern(c.pattern, name(s), caps)
            names = [ast.Assign([store(a)], b) for a, b in caps]
            body = c.body
            if c.guard is not None:
                if caps:
                    test = self.both(test, Bind([store(a) for a, _ in caps], [b for _, b in caps]))
                test = self.both(test, c.guard)
            else:
                body = names + body
            els = body if test is None else [ast.If(test, body, els)]
        return at(out + els, n)

    def both(self, a, b):
        return b if a is None else a if b is None else ast.BoolOp(ast.And(), (a.values if isinstance(a, ast.BoolOp) and isinstance(a.op, ast.And) else [a]) + [b])

    def bound(self, caps, nm, e):
        if any(a == nm for a, _ in caps):
            raise Unsupported("multiple assignments to a name in a pattern")
        caps.append((nm, e))

    def sub(self, p, e, caps):
        """Test of a subpattern whose subject has to be fetched first."""
        if isinstance(p, ast.MatchAs) and p.pattern is None and p.name is None:
            return None
        t = self.tmp()
        test = self.pattern(p, name(t), caps)
        return self.both(Bind([store(t)], [e]), test)

    def pattern(self, p, s, caps):
        """Condition for subject s (a name) to match, None if it always does. Captures are appended to caps."""
        k = type(p)
        s = copy.deepcopy(s)
        if k is ast.MatchValue:
            return ast.Compare(s, [ast.Eq()], [p.value])
        if k is ast.MatchSingleton:
            return ast.Compare(s, [ast.Is()], [const(p.value)])
        if k is ast.MatchAs:
            test = self.pattern(p.pattern, s, caps) if p.pattern else None
            if p.name:
                self.bound(caps, p.name, s)
            return test
        if k is ast.MatchOr:
            mine = [[] for _ in p.patterns]
            tests = [self.pattern(q, s, c) for q, c in zip(p.patterns, mine)]
            if mine[0]:                                      # alternatives bind the same names: through common temporaries
                ts = {a: self.tmp() for a, _ in mine[0]}
                tests = [self.both(t, Bind([store(ts[a]) for a, _ in c], [b for _, b in c])) for t, c in zip(tests, mine)]
                for a, t in ts.items():
                    self.bound(caps, a, name(t))
            return ast.BoolOp(ast.Or(), tests) if all(t is not None for t in tests) else None if tests[0] is None else ast.BoolOp(ast.Or(), [t or const(True) for t in tests])
        if k is ast.MatchSequence:
            ps = p.patterns
            star = next((i for i, q in enumerate(ps) if isinstance(q, ast.MatchStar)), None)
            size = builtin("len", copy.deepcopy(s))
            test = call(_match.is_sequence, copy.deepcopy(s))
            if star is None:
                test = self.both(test, ast.Compare(size, [ast.Eq()], [const(len(ps))]))
            elif len(ps) > 1:
                test = self.both(test, ast.Compare(size, [ast.GtE()], [const(len(ps) - 1)]))
            for i, q in enumerate(ps):
                if isinstance(q, ast.MatchStar):
                    if q.name:
                        t = self.tmp()
                        test = self.both(test, Bind([store(t)], [call(_match.middle, copy.deepcopy(s), const(i), const(len(ps) - 1 - i))]))
                        self.bound(caps, q.name, name(t))
                    continue
                j = const(i) if star is None or i < star else ast.UnaryOp(ast.USub(), const(len(ps) - i))
                test = self.both(test, self.sub(q, ast.Subscript(copy.deepcopy(s), j, ast.Load()), caps))
            return test
        if k is ast.MatchMapping:
            test = call(_match.is_mapping, copy.deepcopy(s))
            if p.keys:
                t = self.tmp()
                test = self.both(test, Bind([store(t)], [call(_match.values, copy.deepcopy(s), ast.Tuple(p.keys, ast.Load()))]))
                test = self.both(test, ast.Compare(name(t), [ast.IsNot()], [const(None)]))
                for i, q in enumerate(p.patterns):
                    test = self.both(test, self.sub(q, ast.Subscript(name(t), const(i), ast.Load()), caps))
            if p.rest:
                t = self.tmp()
                test = self.both(test, Bind([store(t)], [call(_match.rest, copy.deepcopy(s), ast.Tuple(copy.deepcopy(p.keys), ast.Load()))]))
                self.bound(caps, p.rest, name(t))
            return test
        if k is ast.MatchClass:
            cls = self.g.get(p.cls.id, getattr(builtins, p.cls.id, None)) if isinstance(p.cls, ast.Name) else None
            fields = getattr(cls, "__fp_fields__", None)
            if fields is not None:
                order = getattr(cls, "__match_args__", ())
                attrs = [order[i] if i < len(order) else None for i in range(len(p.patterns))] + p.kwd_attrs
                if all(a in fields for a in attrs):          # a native class: plain field access
                    test = builtin("isinstance", copy.deepcopy(s), p.cls)
                    if attrs:
                        t = self.tmp()
                        test = self.both(test, Bind([store(t)], [copy.deepcopy(s)]))
                        test.values[-1].cls = cls
                        for a, q in zip(attrs, p.patterns + p.kwd_patterns):
                            test = self.both(test, self.sub(q, ast.Attribute(name(t), a, ast.Load()), caps))
                    return test
            elif cls in (int, float, str, bool, bytes, list, dict, tuple, set) and len(p.patterns) <= 1 and not p.kwd_attrs:
                test = builtin("isinstance", copy.deepcopy(s), p.cls)
                return self.both(test, self.pattern(p.patterns[0], s, caps)) if p.patterns else test
            t = self.tmp()
            test = self.both(Bind([store(t)], [call(_match.attributes, copy.deepcopy(s), p.cls, const(len(p.patterns)), const(tuple(p.kwd_attrs)))]),
                             ast.Compare(name(t), [ast.IsNot()], [const(None)]))
            for i, q in enumerate(p.patterns + p.kwd_patterns):
                test = self.both(test, self.sub(q, ast.Subscript(name(t), const(i), ast.Load()), caps))
            return test
        raise Unsupported(k.__name__)

    # ---- import
    def visit_Import(self, n):
        return at([ast.Assign([store(a.asname or a.name.split(".")[0])], call(_match.import_, const(a.name), const(bool(a.asname)))) for a in n.names], n)

    def visit_ImportFrom(self, n):
        t = self.tmp()
        names = tuple(a.name for a in n.names)
        if "*" in names:
            raise Unsupported("import *")
        return at([ast.Assign([store(t)], call(_match.import_from, const(n.module or ""), const(self.g.get("__package__") or ""), const(n.level), const(names)))]
                  + [ast.Assign([store(a.asname or a.name)], ast.Subscript(name(t), const(i), ast.Load())) for i, a in enumerate(n.names)], n)

    # ---- async
    def visit_Await(self, n):
        self.generic_visit(n)
        y = ast.YieldFrom(n.value)
        y.awaited = True
        return at(y, n)

    def visit_AsyncWith(self, n):
        self.generic_visit(n)
        body = n.body
        for it in reversed(n.items):
            m, v, ok, e = (self.tmp("aw") for _ in range(4))
            src = f"{m} = 0\n{v} = await {m}.__aenter__()\n{ok} = True\ntry:\n    try:\n        pass\n    except BaseException as {e}:\n        {ok} = False\n" \
                  f"        if not await {m}.__aexit__(type({e}), {e}, {e}.__traceback__):\n            raise\nfinally:\n    if {ok}:\n        await {m}.__aexit__(None, None, None)\n"
            b = ast.parse("async def f():\n" + "".join(f"    {x}\n" for x in src.splitlines())).body[0].body
            for x in b:
                for y in ast.walk(x):
                    if hasattr(y, "lineno"):
                        ast.copy_location(y, n)
            b = [y for x in b for y in [self.visit(x)]]
            b[0].value = it.context_expr
            b[3].body[0].body = ([ast.Assign([it.optional_vars], name(v))] if it.optional_vars else []) + body
            body = b
        return at(body, n)

    def visit_AsyncFor(self, n):
        self.generic_visit(n)
        if n.orelse:
            raise Unsupported("async for ... else")
        it, v, e = self.tmp("af"), self.tmp("af"), self.tmp("af")
        nxt = ast.YieldFrom(call(ast.Attribute(name(it), "__anext__", ast.Load())))
        nxt.awaited = True
        end = self.tmp("af")
        return at([ast.Assign([store(it)], call(_match.aiter_, n.iter)),
                   ast.While(const(True), [ast.Assign([store(end)], const(False)),
                                           ast.Try([ast.Assign([store(v)], nxt)], [ast.ExceptHandler(name("StopAsyncIteration"), None, [ast.Assign([store(end)], const(True))])], [], []),
                                           ast.If(name(end), [ast.Break()], []), ast.Assign([n.target], name(v))] + n.body, [])], n)


# ---------------------------------------------------------------- expressions that need a function of their own
def bound_names(node):
    """Names a function binds itself, without looking into nested functions."""
    out, out_of = {a.arg for a in all_args(node)}, set()
    for n in walk_own(node):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            out.add(n.id)
        elif isinstance(n, FUNCS + (ast.ClassDef,)):
            out.add(n.name)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out.add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            out_of |= set(n.names)
        elif isinstance(n, Fun):
            out |= n.node.walrus - out_of
    return out - out_of


def free_names(node):
    """Names a function uses but does not bind."""
    mine, out = bound_names(node), set()
    for n in walk_own(node):
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.Nonlocal):
            out |= set(n.names)
        elif isinstance(n, (Fun, *FUNCS)):
            out |= free_names(n.node if isinstance(n, Fun) else n)
        elif isinstance(n, ast.ClassDef):
            out |= {m.id for m in ast.walk(n) if isinstance(m, ast.Name)}
    return out - mine


class Functions(ast.NodeTransformer):
    """Lambdas and generator expressions become Fun nodes; so do comprehensions with a function inside that uses their variable."""

    def __init__(self, g, locals_):
        self.g, self.locals, self.n = g, locals_, 0

    def is_builtin(self, f):
        return isinstance(f, ast.Name) and f.id not in self.locals and f.id not in self.g and getattr(builtins, f.id, None)

    def visit_ClassDef(self, n):
        n.decorator_list = [self.visit(d) for d in n.decorator_list]
        n.bases = [self.visit(d) for d in n.bases]
        return n

    def visit_FunctionDef(self, n):
        saved, self.locals = self.locals, self.locals | bound_names(n)
        self.generic_visit(n)
        self.locals = saved
        return n

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, n):
        f = self.is_builtin(n.func)
        a = n.args[0] if n.args and isinstance(n.args[0], ast.GeneratorExp) else None
        attr = n.func.attr if isinstance(n.func, ast.Attribute) else None
        if a is not None and (f in CONSUMERS or attr in ("join", "extend", "update") and len(n.args) == 1 or isinstance(n.func, ast.Subscript)):
            if not (len(n.args) == 1 and not n.keywords) and f not in (any, all):
                n.args[0] = at(ast.ListComp(a.elt, a.generators), a)          # consumed completely by the call
            else:
                a.inline = True
        self.generic_visit(n)
        key = [k.value for k in n.keywords if k.arg == "key"] if f in (sorted, min, max) or attr == "sort" else []
        for x in key:
            if isinstance(x, Fun):
                x.transient = True
        return n

    def visit_Lambda(self, n):
        saved, self.locals = self.locals, self.locals | {a.arg for a in all_args(n)}
        self.generic_visit(n)
        self.locals = saved
        d = ast.FunctionDef(name="<lambda>", args=n.args, body=[ast.Return(n.body)], decorator_list=[], returns=None)
        return self.fun(d, None, n)

    def fun(self, d, args, n):
        at(d, n)
        walrus = set()
        if args is not None:                                 # := inside a comprehension assigns a variable of the function around it
            walrus = {m.target.id for m in walk_own(d) if isinstance(m, ast.NamedExpr)}
            if walrus:
                d.body.insert(0, at(ast.Nonlocal(sorted(walrus)), n))
        d.walrus = walrus
        return at(Fun(d, args), n)

    def comp(self, n, kind):
        if any(g.is_async for g in n.generators):
            raise Unsupported("async comprehension")
        self.generic_visit(n)
        targets = {m.id for g in n.generators for m in ast.walk(g.target) if isinstance(m, ast.Name)}
        self.n += 1
        lazy = kind == "gen" and not getattr(n, "inline", False)
        if not lazy:
            inner = [m.node for m in ast.walk(n) if isinstance(m, Fun)]
            if not any(free_names(d) & targets for d in inner):
                self.rename(n, targets)
                return n
        first = n.generators[0]
        it = first.iter
        if isinstance(it, ast.Call) and self.is_builtin(it.func) is range and 1 <= len(it.args) <= 3 and not it.keywords and not any(isinstance(a, ast.Starred) for a in it.args):
            params = [f"it{i}__g" for i in range(len(it.args))]
            args, first.iter = it.args, ast.Call(it.func, [name(p) for p in params], [])
        else:
            params, args, first.iter = ["it0__g"], [it], name("it0__g")
        if kind == "gen":
            step, start, end = ast.Expr(ast.Yield(n.elt)), [], []
        else:
            empty = {"list": ast.List([], ast.Load()), "set": builtin("set"), "dict": ast.Dict([], [])}[kind]
            start, end = [ast.Assign([store("r0__g")], empty)], [ast.Return(name("r0__g"))]
            if kind == "dict":
                step = ast.Assign([ast.Subscript(name("r0__g"), n.key, ast.Store())], n.value)
            else:
                step = ast.Expr(ast.Call(ast.Attribute(name("r0__g"), "append" if kind == "list" else "add", ast.Load()), [n.elt], []))
        body = [step]
        for g in reversed(n.generators):
            for c in reversed(g.ifs):
                body = [ast.If(c, body, [])]
            body = [ast.For(g.target, g.iter, body, [])]
        d = ast.FunctionDef(name="<genexpr>" if kind == "gen" else f"<{kind}comp>", decorator_list=[], returns=None, body=start + body + end,
                            args=ast.arguments(posonlyargs=[], args=[ast.arg(p) for p in params], vararg=None, kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[]))
        return self.fun(d, args, n)

    def rename(self, c, targets):
        """Comprehension variables live in their own scope; the first iterable does not."""
        outer = set(map(id, ast.walk(c.generators[0].iter)))
        todo = [c]
        while todo:
            m = todo.pop()
            if id(m) in outer:
                continue
            if isinstance(m, ast.Name) and m.id in targets:
                m.id = f"{m.id}__c{self.n}"
            if isinstance(m, Fun):
                todo += m.args if m.args is not None else m.node.args.defaults + [k for k in m.node.args.kw_defaults if k]
            else:
                todo += ast.iter_child_nodes(m)

    def visit_ListComp(self, n): return self.comp(n, "list")
    def visit_SetComp(self, n): return self.comp(n, "set")
    def visit_DictComp(self, n): return self.comp(n, "dict")
    def visit_GeneratorExp(self, n): return self.comp(n, "gen")


# ---------------------------------------------------------------- yield inside expressions
def now(n):
    """The parts of a Fun node that are evaluated on the spot."""
    return n.args if n.args is not None else n.node.args.defaults + [k for k in n.node.args.kw_defaults if k]


def has_yield(e):
    todo = [e]
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.Yield, ast.YieldFrom)):
            return True
        if isinstance(n, Fun):
            todo += now(n)
        elif not isinstance(n, FUNCS + (ast.ClassDef, ast.Lambda)):
            todo += ast.iter_child_nodes(n)
    return False


class Hoist:
    """Move yields out of larger expressions; everything evaluated before a yield is saved in a temporary."""

    def __init__(self):
        self.n = 0

    def tmp(self):
        self.n += 1
        return f"y__{self.n}"

    def save(self, e, out):
        if is_const(e) or isinstance(e, ast.Name) and re_tmp(e.id):
            return e
        t = self.tmp()
        out.append(at(ast.Assign([store(t)], e), e))
        return at(name(t), e)

    def seq(self, es, out):
        """Several operands evaluated left to right."""
        last = max((i for i, e in enumerate(es) if e is not None and has_yield(e)), default=-1)
        r = []
        for i, e in enumerate(es):
            if e is None or i > last:
                r.append(e)
                continue
            if isinstance(e, ast.Starred):
                e.value = self.save(self.expr(e.value, out), out)
                r.append(e)
                continue
            e = self.expr(e, out) if has_yield(e) else e
            r.append(self.save(e, out) if i < last else e)
        return r

    def expr(self, e, out):
        """The value of e without yields; the statements it needs first go to out."""
        if e is None or not has_yield(e):
            return e
        k = type(e)
        if k in (ast.Yield, ast.YieldFrom):
            e.value = self.expr(e.value, out)
            t = self.tmp()
            out.append(at(ast.Assign([store(t)], e), e))
            return at(name(t), e)
        if k is ast.BoolOp:
            t = self.tmp()
            out.append(at(ast.Assign([store(t)], self.expr(e.values[0], out)), e))
            rest = e.values[1:]
            more = []
            v = self.expr(at(ast.BoolOp(e.op, rest), e) if len(rest) > 1 else rest[0], more)
            more.append(at(ast.Assign([store(t)], v), e))
            out.append(at(ast.If(name(t) if isinstance(e.op, ast.And) else ast.UnaryOp(ast.Not(), name(t)), more, []), e))
            return at(name(t), e)
        if k is ast.IfExp:
            test = self.expr(e.test, out)
            t, a, b = self.tmp(), [], []
            a.append(at(ast.Assign([store(t)], self.expr(e.body, a)), e))
            b.append(at(ast.Assign([store(t)], self.expr(e.orelse, b)), e))
            out.append(at(ast.If(test, a, b), e))
            return at(name(t), e)
        if k is ast.Compare and len(e.ops) > 1:              # a < b < c: b is evaluated once, c only if a < b
            l, m = self.seq([e.left, e.comparators[0]], out)
            m = self.save(m, out)
            first = at(ast.Compare(l, e.ops[:1], [m]), e)
            return self.expr(at(ast.BoolOp(ast.And(), [first, ast.Compare(copy.deepcopy(m), e.ops[1:], e.comparators[1:])]), e), out)
        if k is ast.NamedExpr:
            v = self.expr(e.value, out)
            out.append(at(ast.Assign([e.target], v), e))
            return at(name(e.target.id), e)
        if k in COMPS or k in (Let, Bind):
            raise Unsupported("yield inside a comprehension or pattern")
        if k is ast.Call:
            f = e.func
            if isinstance(f, ast.Attribute):                 # obj.method(yield): the object is evaluated first
                parts = self.seq([f.value, *e.args, *[w.value for w in e.keywords]], out)
                f.value = parts[0]
            else:
                parts = self.seq([f, *e.args, *[w.value for w in e.keywords]], out)
                e.func = parts[0]
            e.args = parts[1:1 + len(e.args)]
            for w, v in zip(e.keywords, parts[1 + len(e.args):]):
                w.value = v
            return e
        if k is Fun:
            parts = self.seq(now(e), out)
            if e.args is not None:
                e.args = parts
            else:
                a = e.node.args
                a.defaults, rest = parts[:len(a.defaults)], iter(parts[len(a.defaults):])
                a.kw_defaults = [d and next(rest) for d in a.kw_defaults]
            return e
        if k is ast.Dict:
            parts = self.seq([x for kv in zip(e.keys, e.values) for x in kv], out)
            e.keys, e.values = parts[::2], parts[1::2]
            return e
        slots = []                                           # any other node: its operands in order
        for f, v in ast.iter_fields(e):
            if isinstance(v, ast.expr):
                slots.append((f, None, v))
            elif isinstance(v, list):
                slots += [(f, i, x) for i, x in enumerate(v) if isinstance(x, ast.expr)]
        for (f, i, _), v in zip(slots, self.seq([s[2] for s in slots], out)):
            if i is None:
                setattr(e, f, v)
            else:
                getattr(e, f)[i] = v
        return e

    def target(self, t, out):
        """Pin down the object and index of an assignment target."""
        if isinstance(t, ast.Attribute):
            t.value = self.save(self.expr(t.value, out), out)
        elif isinstance(t, ast.Subscript):
            t.value = self.save(self.expr(t.value, out), out)
            t.slice = self.save(self.expr(t.slice, out), out)
        elif has_yield(t):
            raise Unsupported("yield in an assignment target")

    def block(self, ss):
        return [r for s in ss for r in self.stmt(s)]

    def stmt(self, s):
        if isinstance(s, FUNCS):                             # decorators and defaults are evaluated here
            a, out = s.args, []
            n, m = len(s.decorator_list), len(a.defaults)
            parts = self.seq(s.decorator_list + a.defaults + a.kw_defaults, out)
            s.decorator_list, a.defaults, a.kw_defaults = parts[:n], parts[n:n + m], parts[n + m:]
            return out + [s]
        if isinstance(s, ast.ClassDef):
            out = []
            n, m = len(s.decorator_list), len(s.bases)
            parts = self.seq(s.decorator_list + s.bases + [w.value for w in s.keywords], out)
            s.decorator_list, s.bases = parts[:n], parts[n:n + m]
            for w, v in zip(s.keywords, parts[n + m:]):
                w.value = v
            return out + [s]
        for f in ("body", "orelse", "finalbody"):
            if isinstance(getattr(s, f, None), list):
                setattr(s, f, self.block(getattr(s, f)))
        for h in getattr(s, "handlers", ()):
            h.body = self.block(h.body)
        out = []
        if isinstance(s, (ast.Assign, ast.AnnAssign)) and any(map(has_yield, ts := s.targets if isinstance(s, ast.Assign) else [s.target])):
            v = self.save(self.expr(s.value, out), out)
            for t in ts:
                self.target(t, out)
                out.append(at(ast.Assign([t], copy.deepcopy(v)), s))
            return out
        if isinstance(s, (ast.Expr, ast.Assign, ast.AnnAssign)) and isinstance(s.value, (ast.Yield, ast.YieldFrom)):
            s.value.value = self.expr(s.value.value, out)
        elif isinstance(s, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)):
            s.value = self.expr(s.value, out)
        elif isinstance(s, ast.AugAssign) and has_yield(s):
            if isinstance(s.target, ast.Name):
                old = name(s.target.id)
            else:
                self.target(s.target, out)
                old = copy.deepcopy(s.target)
                old.ctx = ast.Load()
            t = self.tmp()
            out.append(at(ast.Assign([store(t)], old), s))
            v = self.expr(s.value, out)
            out.append(at(ast.AugAssign(store(t), s.op, v), s))
            s = at(ast.Assign([s.target], name(t)), s)
        elif isinstance(s, ast.If):
            s.test = self.expr(s.test, out)
        elif isinstance(s, ast.While) and has_yield(s.test):
            if any(isinstance(n, (ast.Break, ast.Continue)) for b in s.orelse for n in ast.walk(b)):
                raise Unsupported("yield in the test of while ... else")
            pre = []
            v = self.expr(s.test, pre)
            s = at(ast.While(const(True), pre + [ast.If(ast.UnaryOp(ast.Not(), v), s.orelse + [ast.Break()], [])] + s.body, []), s)
        elif isinstance(s, ast.For):
            s.iter = self.expr(s.iter, out)
        elif isinstance(s, ast.With) and any(has_yield(i.context_expr) for i in s.items):
            if len(s.items) > 1:
                s = at(ast.With(s.items[:1], self.stmt(at(ast.With(s.items[1:], s.body), s))), s)
            s.items[0].context_expr = self.expr(s.items[0].context_expr, out)
        elif isinstance(s, ast.Raise):
            s.exc, s.cause = self.seq([s.exc, s.cause], out)
        elif isinstance(s, ast.Assert) and has_yield(s):
            test = self.expr(s.test, out)
            more = []
            msg = self.expr(s.msg, more)
            s = at(ast.If(ast.UnaryOp(ast.Not(), test), more + [ast.Assert(const(False), msg)], []), s)
        elif isinstance(s, ast.Delete) and has_yield(s):
            for t in s.targets:
                self.target(t, out)
        return out + [s]


def re_tmp(n):
    return n.startswith(("y__", "m__"))


# ---------------------------------------------------------------- scopes and lifting
class Scope:
    def __init__(self, node, parent, kind):
        self.node, self.parent, self.kind = node, parent, kind         # kind: root, def, closure (lambda), call (generator expression ...), class
        self.kids, self.by_node = [], {}
        self.names = set()
        self.stores, self.loads = {}, {}                               # name -> [(index, loops)]
        self.sure = {}                                                 # name -> index of an assignment that always happens
        self.pos = (0, ())
        self.direct = kind == "call"
        self.need = set()
        self.calls = set()                                             # direct functions it calls
        self.info = self.code = None

    def chain(self):
        s = self
        while s:
            yield s
            s = s.parent


def is_gen(node):
    return isinstance(node, ast.AsyncFunctionDef) or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in walk_own(node))


class Lifter:
    def __init__(self, info, make):
        self.root_info, self.make = info, make
        self.count = 0
        self.deleted = set()

    def run(self, node, code):
        self.root = Scope(node, None, "root")
        self.root.code = code
        self.scopes = [self.root]
        self.collect(self.root)
        if len(self.scopes) == 1:
            return []
        self.unique()
        self.uses()
        self.classify()
        self.closures()
        self.modes()
        return self.rewrite()

    # ---- which scope does every name belong to
    def collect(self, s):
        node = s.node
        s.names = bound_names(node)
        for n in walk_own(node):
            sub = None
            if isinstance(n, FUNCS):
                sub = Scope(n, s, "def")
            elif isinstance(n, Fun):
                sub = Scope(n.node, s, "closure" if n.args is None else "call")
                sub.transient = n.transient
            elif isinstance(n, ast.ClassDef):
                sub = Scope(n, s, "class")
            if sub is None:
                continue
            line = min([d.lineno for d in getattr(n, "decorator_list", ())] + [n.lineno])
            nm = sub.node.name
            sub.code = find_code(s.code, nm, line, None if sub.kind == "class" else tuple(a.arg for a in all_args(sub.node)), n.node.body[0].value if nm == "<lambda>" else None) or (s.code if sub.kind == "call" else None)
            if sub.code is None and sub.kind != "class":     # e.g. in a branch that the bytecode compiler dropped
                a = sub.node.args
                b = ast.arguments(a.posonlyargs, a.args, a.vararg, a.kwonlyargs, [d and const(None) for d in a.kw_defaults], a.kwarg, [const(None) for _ in a.defaults])
                f = at(ast.FunctionDef(name=nm if nm.isidentifier() else "f", args=copy.deepcopy(b), body=[ast.Pass()], decorator_list=[], returns=None), sub.node)
                f.args = copy.deepcopy(b)
                for x in all_args(f):
                    x.annotation = None
                m = compile(ast.fix_missing_locations(ast.Module([f], [])), "<dropped>", "exec")
                sub.code = next(c for c in m.co_consts if isinstance(c, pytypes.CodeType)).replace(co_name=nm)
            if sub.code is None:
                raise Unsupported(f"code of {nm} not found")
            s.kids.append(sub)
            s.by_node[id(n)] = sub
            self.scopes.append(sub)
            if sub.kind != "class":
                self.collect(sub)

    def owner(self, s, nm):
        """The function scope that holds variable nm as seen from s, None for a global."""
        if s.kind != "class" and nm in s.globals:
            return None
        for q in s.chain():
            if q.kind != "class" and nm in q.names:
                return q
        return None

    def unique(self):
        """Give every local variable of the whole function a name of its own."""
        for s in self.scopes:
            s.globals = set() if s.kind == "class" else {x for n in walk_own(s.node) if isinstance(n, ast.Global) for x in n.names}
        taken = set(self.root.names)
        if any(s.globals & q.names for s in self.scopes for q in self.scopes):
            raise Unsupported("a global with the name of a local variable")
        ren = {}
        for s in self.scopes[1:]:
            if s.kind == "class":
                continue
            for nm in sorted(s.names):
                if nm in taken:
                    self.count += 1
                    ren[s, nm] = f"{nm}__l{self.count}"
                taken.add(ren.get((s, nm), nm))
        for s in self.scopes:
            if s.kind == "class":
                free = [x for x in s.code.co_freevars if x != "__class__"]
                s.free = [(x, self.owner(s.parent, x)) for x in free]
                s.free = [ren.get((q, x), x) for x, q in s.free]
        todo = []
        for s in self.scopes:
            if s.kind == "class":
                continue
            new = lambda x: ren.get((self.owner(s, x), x), x)
            for n in walk_own(s.node):
                if isinstance(n, ast.Name):
                    todo.append((n, "id", new(n.id)))
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    todo.append((n, "name", new(n.name)))
                elif isinstance(n, FUNCS + (ast.ClassDef,)):
                    todo.append((n, "var", new(n.name)))
            for a in all_args(s.node):
                if (s, a.arg) in ren:
                    a.fp_name = a.arg
                    todo.append((a, "arg", ren[s, a.arg]))
        for n, f, v in todo:
            setattr(n, f, v)
        for s in self.scopes:
            s.names = {ren.get((s, x), x) for x in s.names}
        self.own = {x: s for s in self.scopes if s.kind != "class" for x in s.names}

    # ---- where is every variable read and written
    def uses(self):
        for s in self.scopes:
            if s.kind == "class":
                s.need = {x for x in s.free}
                continue
            self.idx = 0
            self.scan(s, s.node.body, (), True)
            s.reads = {n.id for n in walk_own(s.node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            for a in all_args(s.node):
                s.sure[a.arg] = 0

    def scan(self, s, body, loops, top):
        for st in body:
            self.idx += 1
            i = self.idx
            blocks = [b for f in ("body", "orelse", "finalbody") if isinstance(b := getattr(st, f, None), list) and not isinstance(st, FUNCS + (ast.ClassDef,))]
            blocks += [h.body for h in getattr(st, "handlers", ())]
            inner = {id(x) for b in blocks for x in b}
            lp = loops + (i,) if isinstance(st, (ast.For, ast.While)) else loops
            todo = [st]
            while todo:
                n = todo.pop()
                if id(n) in s.by_node:
                    k = s.by_node[id(n)]
                    k.pos, k.top = (i, lp), top
                    if isinstance(n, FUNCS + (ast.ClassDef,)):
                        s.stores.setdefault(n.var, []).append((i, lp))
                        if top:
                            s.sure.setdefault(n.var, i)
                        todo += n.decorator_list + (n.bases + n.keywords if isinstance(n, ast.ClassDef) else n.args.defaults + [x for x in n.args.kw_defaults if x])
                    else:
                        todo += n.args if n.args is not None else n.node.args.defaults + [x for x in n.node.args.kw_defaults if x]
                    continue
                if isinstance(n, ast.Name):
                    if isinstance(n.ctx, ast.Load):
                        s.loads.setdefault(n.id, []).append((i, lp))
                    elif not (isinstance(st, ast.AnnAssign) and st.value is None):
                        s.stores.setdefault(n.id, []).append((i, lp))
                        if isinstance(n.ctx, ast.Del):
                            self.deleted.add(n.id)
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    s.stores.setdefault(n.name, []).append((i, lp))
                todo += [c for c in ast.iter_child_nodes(n) if id(c) not in inner]
            if top and isinstance(st, (ast.Assign, ast.AnnAssign)) and st.value is not None:
                for t in st.targets if isinstance(st, ast.Assign) else [st.target]:
                    for e in t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t]:
                        if isinstance(e, ast.Name):
                            s.sure.setdefault(e.id, i)
            for b in blocks:
                self.scan(s, b, lp, top and isinstance(st, ast.With))

    # ---- which nested functions are only ever called
    def classify(self):
        parents = {}
        for s in self.scopes:
            if s.kind != "class":
                for n in walk_own(s.node):
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not any(isinstance(a, ast.Starred) for a in n.args) and all(k.arg for k in n.keywords):
                        parents[id(n.func)] = n
        self.fdef = {}
        for f in self.scopes:
            if f.kind != "def":
                continue
            s, x = f.parent, f.node.var
            a = f.node.args
            if f.node.decorator_list or not f.top or not all(map(is_const, a.defaults + [k for k in a.kw_defaults if k])):
                continue
            if sum(len(q.stores.get(x, ())) for q in self.scopes if q.kind != "class") != 1 or any(q.kind == "class" and x in q.need for q in self.scopes):
                continue
            if any(isinstance(n, ast.Name) and n.id == x and id(n) not in parents for q in self.scopes if q.kind != "class" for n in walk_own(q.node)):
                continue
            if self.first_use(s, x, {f}) <= f.pos[0]:
                continue
            f.direct = True
            self.fdef[x] = f
        for s in self.scopes:
            if s.kind != "class":
                s.calls = {self.fdef[x] for x in s.reads if x in self.fdef} | {k for k in s.kids if k.kind == "call"}

    def first_use(self, s, x, seen):
        """Index in s of the first statement from which code that reads x could run."""
        r = min([i for i, _ in s.loads.get(x, ())], default=10**9)
        for k in s.kids:
            if k in seen or not self.mentions(k, x):
                continue
            if k.kind == "def":
                r = min(r, self.first_use(s, k.node.var, seen | {k}) if not k.node.decorator_list else k.pos[0])
            else:
                r = min(r, k.pos[0])
        return r

    def mentions(self, k, x):
        return x in k.need if k.kind == "class" else x in k.reads or x in k.stores or any(self.mentions(q, x) for q in k.kids)

    # ---- what every function takes from outside
    def closures(self):
        fs = [s for s in self.scopes if s.kind != "class"]
        for s in fs:
            s.used = {x for x in s.reads | set(s.stores) if x in self.own and x not in self.fdef}
        while True:
            changed = False
            for s in fs:
                n = set(s.used)
                for k in s.kids:
                    if not k.direct or k.kind == "call":
                        n |= k.need
                for f in s.calls:
                    n |= f.need
                n -= s.names
                if n != s.need:
                    s.need, changed = n, True
            if not changed:
                break
        self.root.need = set()

    def lazy(self, s):
        """May code of s run after the statement that creates or calls it?"""
        return s.kind == "class" or not (s.direct or getattr(s, "transient", False)) or is_gen(s.node)

    def modes(self):
        """By value, or shared through a cell?"""
        self.cells = {}
        users = {}
        for s in self.scopes[1:]:
            for x in s.need:
                users.setdefault(x, []).append(s)
        for x, us in users.items():
            o = self.own[x]
            written = any(x in q.stores for q in self.scopes if q is not o and q.kind != "class") or x in self.deleted
            lazy = any(map(self.lazy, us))
            mine = [k for k in o.kids if x in k.need]
            sure = o.sure.get(x, 10**9)
            ok = not written
            for k in mine:
                if not ok:
                    break
                if lazy:
                    i, loops = k.pos
                    ok = sure < i and all(j < i and not set(l) & set(loops) for j, l in o.stores.get(x, ()))
                else:
                    ok = sure < (self.first_use(o, k.node.var, {k}) if k.kind == "def" else k.pos[0])
            if not ok:
                if any(q.kind == "class" for q in us):
                    raise Unsupported("a class body that uses a variable assigned later")
                self.cells[x] = "heap" if lazy or is_gen(o.node) or any(getattr(q, "transient", False) for q in us) else "stack"

    # ---- build the lifted functions
    def cap(self, x):
        if x in self.cells:
            r = CellRef()
            r.id = x
            return r
        return name(x)

    def rewrite(self):
        me = self
        infos = []
        for s in self.scopes[1:]:
            if s.kind != "class":
                s.info = self.make(s, sorted(s.need))
                infos.append(s.info)

        class R(ast.NodeTransformer):
            def __init__(self, s):
                self.s = s

            def closure(self, k, a):
                c = Closure([me.cap(x) for x in sorted(k.need)], [self.visit(d) for d in a.defaults],
                            [ast.Tuple([const(getattr(p, "fp_name", p.arg)), self.visit(d)], ast.Load()) for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None])
                c.info = k.info
                k.info.closure = True
                return c

            def visit_FunctionDef(self, n):
                k = self.s.by_node[id(n)]
                if k.direct:
                    return at(ast.Pass(), n)
                e = self.closure(k, n.args)
                for d in reversed(n.decorator_list):
                    e = ast.Call(self.visit(d), [e], [])
                return at(ast.Assign([store(n.var)], e), n)

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_ClassDef(self, n):
                k = self.s.by_node[id(n)]
                e = call(_match.Class(k.code, me.root_info.fn.__globals__), ast.Tuple([name(x) for x in k.free], ast.Load()), *[self.visit(b) for b in n.bases])
                e.keywords = [ast.keyword(w.arg, self.visit(w.value)) for w in n.keywords]
                for d in reversed(n.decorator_list):
                    e = ast.Call(self.visit(d), [e], [])
                return at(ast.Assign([store(n.var)], e), n)

            def visit_Fun(self, n):
                k = self.s.by_node[id(n)]
                if n.args is None:
                    return at(self.closure(k, n.node.args), n)
                r = Lifted([me.cap(x) for x in sorted(k.need)], [self.visit(a) for a in n.args], [])
                r.info = k.info
                return at(r, n)

            def visit_Call(self, n):
                f = me.fdef.get(n.func.id) if isinstance(n.func, ast.Name) else None
                if f is None:
                    return self.generic_visit(n)
                r = Lifted([me.cap(x) for x in sorted(f.need)], [self.visit(a) for a in n.args], [self.visit(k) for k in n.keywords])
                r.info = f.info
                return at(r, n)

            def visit_Nonlocal(self, n):
                return at(ast.Pass(), n)

        for s in self.scopes:
            if s.kind == "class":
                continue
            r = R(s)
            s.node.body = [q for st in s.node.body for v in [r.visit(st)] for q in (v if isinstance(v, list) else [v])]
            info = s.info or self.root_info
            info.cells = {x: "param" if x in s.need else m for x, m in self.cells.items() if x in s.need or x in s.names}
            if s.info:
                a = s.node.args
                caps = [ast.arg(f"{x}__cell" if x in self.cells else x) for x in sorted(s.need)]
                s.node.args = ast.arguments(posonlyargs=at(caps, s.node) + a.posonlyargs, args=a.args, vararg=a.vararg, kwonlyargs=a.kwonlyargs, kw_defaults=a.kw_defaults, kwarg=a.kwarg, defaults=a.defaults)
                info.lazy = is_gen(s.node)
        return infos


def lower(info, node, make):
    """Rewrite `node` in place; returns the FnInfos of the functions lifted out of it."""
    g = info.fn.__globals__
    kinds = {type(n) for n in ast.walk(node)}
    if kinds & {ast.Match, ast.Import, ast.ImportFrom, ast.AsyncFunctionDef}:
        if any(isinstance(f, ast.AsyncFunctionDef) and any(isinstance(n, ast.Yield) for n in walk_own(f)) for f in ast.walk(node)):
            raise Unsupported("async generator")
        t = Simplify(g)
        node.body = [y for x in node.body for v in [t.visit(x)] for y in (v if isinstance(v, list) else [v])]
    if kinds & {ast.Lambda, *COMPS, *FUNCS}:
        f = Functions(g, bound_names(node))
        node.body = [f.visit(x) for x in node.body]
    h = Hoist()
    for f in [node] + [n for n in ast.walk(node) if isinstance(n, FUNCS) and n is not node]:
        if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(f)):
            f.body = h.block(f.body)
    return Lifter(info, make).run(node, info.fn.__code__)
