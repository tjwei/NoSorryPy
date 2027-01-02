"""Functions, lambdas, classes and generators inside of a function (exact mode).

What is inside stays Python's: CPython compiles it, together with its decorators, default values and annotations.  The function around it is compiled here.  A variable that both
use is kept in a cell, as in CPython, so that both see the same one.  All of that is written as a change of the syntax tree, with names that no program can have:

    def f(x, y):                                 def f(x, y):
        def g(a=y):                                  x' = new'(x)
            nonlocal x                               del x
            x += a                     ->            g = make'1(x', y)
        g()                                          g()
        return x                                     return get'(x')

A method of an ordinary class is compiled as a function of the module, see `pulled`.

So the rest (Python taking over in the middle, for one) needs to know nothing about it."""
import __future__
import ast
import builtins
import copy
import functools
import types
import warnings

from . import keys, match
from .resume import Replace, imports

DEFS = ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef
SCOPES = *DEFS, ast.Lambda, ast.GeneratorExp
COMPS = ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp
EATERS = {"sum", "any", "all", "min", "max", "list", "set", "tuple", "sorted", "dict", "frozenset"}         # these go through a generator that is written there without making it


class No(Exception):
    """The function stays as it is"""


def cell(x):
    return x + "'"


def name(x, store=False):
    return ast.Name(x, ast.Store() if store else ast.Load())


def here(body, skip=()):
    """The nodes of a function without those of the scopes in it, but with their first nodes.  skip: ids of generators that are gone through where they are written"""
    todo = list(body)[::-1]
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, SCOPES) or id(n) in skip:
            todo += list(ast.iter_child_nodes(n))[::-1]


def eaten(fn):
    """ids of the generators that the compiler goes through itself"""
    out = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.GeneratorExp) and len(n.args) == 1 and (
                isinstance(n.func, ast.Name) and n.func.id in EATERS or isinstance(n.func, ast.Attribute) and (n.func.attr == "join" or keys.keyed(n))):
            out.add(id(n.args[0]))
        elif isinstance(n, (ast.For, ast.comprehension)) and isinstance(n.iter, ast.GeneratorExp):
            out.add(id(n.iter))
    return out


def targets(fn, skip):
    """(the variables of the function, those of the comprehensions in it)"""
    a, mine, comp, far = fn.args, set(), set(), set()
    mine |= {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg] if x}
    for n in here(fn.body, skip):
        if isinstance(n, ast.comprehension):
            comp |= {x.id for x in ast.walk(n.target) if isinstance(x, ast.Name)}
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            far |= set(n.names)
    inside = {id(x) for n in here(fn.body, skip) if isinstance(n, ast.comprehension) for x in ast.walk(n.target)}
    for n in here(fn.body, skip):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and id(n) not in inside:
            mine.add(n.id)
        elif isinstance(n, DEFS):
            mine.add(n.name)
        elif isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name:
            mine.add(n.name)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            mine.add(n.rest)
        mine |= {x for x, _ in imports(n)}
    return mine - far, comp


def codes(co):
    return [c for c in co.co_consts if isinstance(c, types.CodeType)]


def compiled(e, cells, args, file, flags, share=False):
    """The code of make(args), which evaluates e in a function that has `cells` as variables"""
    if isinstance(e, DEFS):
        body = [ast.Nonlocal([e.name])] * share + [e, ast.Return(name(e.name))]
    else:
        body = [ast.Return(e)]
    takes = lambda xs: ast.arguments([], [ast.arg(x) for x in xs], None, [], [], None, [])
    f = ast.FunctionDef("o'", takes(cells), [ast.FunctionDef("m'", takes(args), body, [])], [])
    m = ast.fix_missing_locations(ast.Module([ast.copy_location(f, e)], []))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return codes(codes(compile(keys.back(m), file, "exec", flags, dont_inherit=True))[0])[0]


def renamed(co, new):
    """Qualified names begin with that of the function around it"""
    old = "o'.<locals>.m'"
    fix = lambda x: x.replace(old, new) if type(x) is str and x.startswith(old) else renamed(x, new) if isinstance(x, types.CodeType) else x
    return co.replace(co_qualname=fix(co.co_qualname), co_consts=tuple(map(fix, co.co_consts)))


def pure(e):
    """Does making it run no other code?"""
    if isinstance(e, ast.Lambda) or isinstance(e, ast.FunctionDef) and not e.decorator_list:
        return not e.args.defaults and not any(e.args.kw_defaults)
    return False


class Cases:
    """`match` with patterns that match.py leaves alone: CPython tries them, the rest is written out.

        match x:                                 s'1 = x
            case [a, 1] if a > n: ...            t'1 = match'1(s'1)                  # tries the cases up to the next guard: (number of the case, a, ...), or (-1,)
            case {"k": v}: ...            ->     k'1 = t'1[0]
                                                 if k'1 == 0:
                                                     a = t'1[1]
                                                     if not a > n: k'1 = -1
                                                 if k'1 < 0: t'1 = match'2(s'1); k'1 = t'1[0]
                                                 if k'1 == 0: ...
                                                 elif k'1 == 1: v = t'1[1]; ..."""

    def __init__(self, fn, file, title, flags, g, mine, make):
        self.file, self.title, self.flags, self.g, self.mine, self.make, self.helpers, self.n = file, title, flags, g, mine, make, {}, 0

    def block(self, body):
        return [x for s in body for x in self.statement(s)]

    def statement(self, s):
        if isinstance(s, DEFS):
            return [s]
        fields = dict(ast.iter_fields(s))
        for k, v in fields.items():
            if isinstance(v, list) and v and isinstance(v[0], ast.stmt):
                fields[k] = self.block(v)
            elif isinstance(v, list) and v and isinstance(v[0], (ast.ExceptHandler, ast.match_case)):
                fields[k] = []
                for h in v:
                    new = type(h)(**{**dict(ast.iter_fields(h)), "body": self.block(h.body)})
                    fields[k].append(ast.copy_location(new, h) if hasattr(h, "lineno") else new)
        new = ast.copy_location(type(s)(**fields), s) if any(fields[k] is not getattr(s, k) for k in fields) else s
        return self.match(new) if isinstance(s, ast.Match) else [new]

    def match(self, s):
        self.n += 1
        what, got, num = (f"{x}'{self.n}" for x in ("s", "t", "k"))
        out, group, binds = [], [], []
        at = lambda x: ast.copy_location(x, s.subject)
        test = lambda op, k: at(ast.Compare(name(num), [op], [ast.Constant(k)]))
        out.append(at(ast.Assign([name(what, True)], s.subject)))
        for k, c in enumerate(s.cases):
            names = sorted({x for p in ast.walk(c.pattern) for x in (getattr(p, "name", None), getattr(p, "rest", None)) if x})
            binds.append([ast.copy_location(ast.Assign([name(x, True)], ast.Subscript(name(got), ast.Constant(i + 1), ast.Load())), c.pattern) for i, x in enumerate(names)])
            group.append((k, c.pattern, names))
            if c.guard is None and k < len(s.cases) - 1:
                continue
            h = f"match'{self.n}'{k}"
            uses = sorted({x.id for _, p, _ in group for x in ast.walk(p) if isinstance(x, ast.Name)} & self.mine)
            self.helpers[h] = self.tries(group, s, uses), False
            group = []
            first = [at(ast.Assign([name(got, True)], at(ast.Call(name(h), [name(what), *map(name, uses)], [])))), at(ast.Assign([name(num, True)], at(ast.Subscript(name(got), ast.Constant(0), ast.Load()))))]
            out += first if len(out) == 1 else [at(ast.If(test(ast.Lt(), 0), first, []))]
            if c.guard is not None:
                no = ast.copy_location(ast.If(ast.copy_location(ast.UnaryOp(ast.Not(), c.guard), c.guard), [at(ast.Assign([name(num, True)], ast.UnaryOp(ast.USub(), ast.Constant(1))))], []), c.guard)
                out.append(at(ast.If(test(ast.Eq(), k), [*binds[k], no], [])))
                binds[k] = []
        last, rest = s.cases[-1], []
        for k, c in reversed(list(enumerate(s.cases))):
            body = [*binds[k], *c.body]
            if c is last and c.guard is None and self.always(c.pattern):
                rest = body
            else:
                rest = [ast.copy_location(ast.If(test(ast.Eq(), k), body, rest), c.pattern)]
        out += rest
        for x in out:
            for n in ast.walk(x):
                if isinstance(n, (ast.expr, ast.stmt)) and not hasattr(n, "lineno"):
                    at(n)
        return out

    def always(self, p):
        return isinstance(p, ast.MatchAs) and (p.pattern is None or self.always(p.pattern)) or isinstance(p, ast.MatchOr) and self.always(p.patterns[-1])

    def tries(self, group, s, uses):
        cases = [ast.match_case(p, None, [ast.Return(ast.Tuple([ast.Constant(k), *map(name, names)], ast.Load()))]) for k, p, names in group]
        body = [ast.Match(name("s'"), cases), ast.Return(ast.Tuple([ast.UnaryOp(ast.USub(), ast.Constant(1))], ast.Load()))]
        f = ast.FunctionDef("m'", ast.arguments([], [ast.arg("s'"), *map(ast.arg, uses)], None, [], [], None, []), body, [])
        m = ast.fix_missing_locations(ast.Module([ast.copy_location(f, s)], []))
        try:
            co = codes(compile(keys.back(m), self.file, "exec", self.flags, dont_inherit=True))[0]
        except SyntaxError:
            raise No
        return functools.partial(self.make, co, self.g, 0)


class Spread:
    """{**a, k: v} -> into'(into'({}, a), {k: v}), and {*a, b} -> into'(into'(None, a), {b})"""
    def __init__(self, skip):
        self.found, self.skip, self.r = False, skip, Replace(self.one)

    def one(self, e):
        if id(e) in self.skip:
            return e
        if isinstance(e, ast.Dict) and None in e.keys:
            return self.dict(e)
        if isinstance(e, ast.Set) and any(isinstance(x, ast.Starred) for x in e.elts):
            return self.set(e)

    def dict(self, e):
        return self.parts(e, ast.Dict([], []), [(v, None) if k is None else (k, v) for k, v in zip(e.keys, e.values)], lambda xs: ast.Dict([k for k, _ in xs], [v for _, v in xs]))

    def set(self, e):
        one = [(x.value, None) if isinstance(x, ast.Starred) else (x, x) for x in e.elts]
        return self.parts(e, ast.Constant(None), one, lambda xs: ast.Set([x for x, _ in xs]))

    def parts(self, e, out, items, make):
        self.found = True
        at = lambda x: ast.copy_location(x, e)
        k, out = 0, at(out)
        while k < len(items):
            if items[k][1] is None:
                x, k = self.r.visit(items[k][0]), k + 1
            else:
                j = k + 1
                while isinstance(e, ast.Dict) and j < len(items) and items[j][1] is not None:
                    j += 1
                x, k = self.r.visit(at(make(items[k:j]))), j
            out = at(ast.Call(at(name("into'")), [out, x], []))
        return out


class Caught:
    """`except X as e` where e is an ordinary variable as well:

        except X as e: ...      ->      except X as e'1:
                                            e = e'1
                                            try: ...
                                            finally: e = None; del e"""

    def __init__(self, names):
        self.names, self.n, self.r = names, 0, Replace(self.one)

    def one(self, h):
        if isinstance(h, SCOPES):
            return h
        if isinstance(h, ast.ExceptHandler) and h.name in self.names:
            self.n += 1
            e = f"{h.name}'{self.n}"
            at = lambda x: ast.fix_missing_locations(ast.copy_location(x, h))
            body = [self.r.visit(s) for s in h.body]
            end = [at(ast.Assign([name(h.name, True)], ast.Constant(None))), at(ast.Delete([ast.Name(h.name, ast.Del())]))]
            t = ast.copy_location(ast.Try(body, [], [], end), h)
            return ast.copy_location(ast.ExceptHandler(h.type and self.r.visit(h.type), e, [at(ast.Assign([name(h.name, True)], name(e))), t]), h)


def shared_names(fn, nodes):
    """The names of `except ... as` that are used outside of it, or by a function in it"""
    out = set()
    hs = [n for n in nodes if isinstance(n, ast.ExceptHandler) and n.name]
    deep = {x.id for n in nodes if isinstance(n, SCOPES) for x in ast.walk(n) if isinstance(x, ast.Name)}
    for n in {h.name for h in hs}:
        inside = {id(x) for h in hs if h.name == n for b in h.body for x in ast.walk(b)}
        if n in deep or any(isinstance(x, ast.Name) and x.id == n and (id(x) not in inside or not isinstance(x.ctx, ast.Load)) or isinstance(x, ast.arg) and x.arg == n
                            or isinstance(x, ast.ExceptHandler) and x.name == n and id(x) in inside or isinstance(x, (ast.Global, ast.Nonlocal)) and n in x.names for x in ast.walk(fn)):
            out.add(n)
    return out


def written_out(fn, file, title, flags, g):
    """fn without `match`, without * and ** in sets and dicts, and with every `except ... as` having a name of its own"""
    from .runtime import runtime
    skip = eaten(fn)
    nodes = list(here(fn.body, skip))
    extra = {}
    names = shared_names(fn, nodes)
    if names:
        r = Caught(names).r
        new = type(fn)(**{**dict(ast.iter_fields(fn)), "body": [r.visit(x) for x in fn.body]})
        new.__dict__.update({k: v for k, v in fn.__dict__.items() if k not in new.__dict__})
        fn, skip = new, eaten(new)
        nodes = list(here(fn.body, skip))
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "globals" and not n.args and not n.keywords for n in nodes) and "globals" not in g and "globals" not in targets(fn, skip)[0]:
        def one(n):
            if isinstance(n, SCOPES) and id(n) not in skip:
                return n
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "globals" and not n.args and not n.keywords:
                return ast.copy_location(name("globals'"), n)
        new = type(fn)(**{**dict(ast.iter_fields(fn)), "body": [Replace(one).visit(x) for x in fn.body]})
        new.__dict__.update({k: v for k, v in fn.__dict__.items() if k not in new.__dict__})
        fn, skip = new, eaten(new)
        nodes = list(here(fn.body, skip))
        extra["globals'"] = g, True
    if any(isinstance(n, ast.Match) for n in nodes):
        c = Cases(fn, file, title, flags, g, targets(fn, skip)[0], runtime().make_inner)
        try:
            body = c.block(fn.body)
        except No:
            pass
        else:
            new = type(fn)(**{**dict(ast.iter_fields(fn)), "body": body})
            new.__dict__.update({k: v for k, v in fn.__dict__.items() if k not in new.__dict__})
            fn, extra = new, {**extra, **c.helpers}
    if any(isinstance(n, ast.Dict) and None in n.keys or isinstance(n, ast.Set) and any(isinstance(x, ast.Starred) for x in n.elts) for n in nodes):
        inside = {id(x) for n in nodes if isinstance(n, SCOPES) and id(n) not in skip for x in ast.walk(n)}        # (CPython compiles these)
        s = Spread(inside)
        new = type(fn)(**{**dict(ast.iter_fields(fn)), "body": [s.r.visit(x) for x in fn.body]})
        new.__dict__.update({k: v for k, v in fn.__dict__.items() if k not in new.__dict__})
        if s.found:
            fn = new
            extra["into'"] = runtime().into, False
    return fn, extra


def changed(fn, file, title, flags, g, typed=()):
    """fn with what is inside of it made by helpers, or fn itself"""
    old = fn
    fn, extra = written_out(fn, file, title, flags, g)
    new = change(fn, file, title, flags, g, typed)
    if extra or fn is not old:
        if new is fn:
            new = fn if fn is not old else copy.copy(fn)
            new.fp_helpers = Helpers()
            new = ast.fix_missing_locations(new)
        for k, v in extra.items():
            new.fp_helpers[k] = v
        new.fp_was = old
    return new


def change(fn, file, title, flags, g, typed):
    from .runtime import runtime
    skip, outside = eaten(fn), getattr(fn, "fp_cells", {})           # outside: {name: cell}, what the function itself uses of one around it
    inner = [n for n in here(fn.body, skip) if isinstance(n, SCOPES) and id(n) not in skip]
    far = {x for n in here(fn.body, skip) if isinstance(n, ast.Global) for x in n.names} - set(typed)           # variables of the module that it changes
    if not inner and not outside and not far:
        return fn
    try:
        mine, comp = targets(fn, skip)
        cells, uses = set(), {}
        for e in inner:
            for n in ast.walk(e):
                x = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else n.arg if isinstance(n, ast.arg) else n.name if isinstance(n, DEFS) else ""
                if x in ("super", "__class__") and not isinstance(n, ast.Attribute) and "." in title and not hasattr(fn, "fp_cells") or x != "__class__" and x[:2] == "__" and x[-2:] != "__":
                    raise No                         # (what these mean depends on the class around it)
            try:
                co = compiled(e, sorted(mine | comp | set(outside)), (), file, flags)
            except SyntaxError:
                raise No
            if co.co_flags & 0x2A0 or set(co.co_varnames) - {getattr(e, "name", None)} - {x.id for n in here([e]) if isinstance(n, ast.comprehension) for x in ast.walk(n.target) if isinstance(x, ast.Name)}:
                raise No                             # yield, await or := in a default value
            deep = {x for c in codes(co) for x in c.co_freevars} & (mine | comp | set(outside))
            cells |= deep
            uses[id(e)] = set(co.co_freevars)
        cells |= set(outside)
        if cells & comp or mine & set(outside):
            raise No                                 # (every round has its own, or it is another variable of the same name)
        new = Change(fn, skip, cells, uses, file, title, flags, g, runtime(), outside, far).function()
    except No:
        return fn
    new.fp_was = fn
    return new


class One(tuple):
    """(function or cell, does it run no other code?)"""
    __hash__ = object.__hash__

    def __eq__(self, other):
        return self is other


class Cells(dict):
    """name -> cell"""
    def __deepcopy__(self, memo):
        return self


class Helpers(dict):
    """name -> One"""
    def __setitem__(self, k, v):
        super().__setitem__(k, One(v))

    def __deepcopy__(self, memo):
        return self


class Change:
    def __init__(self, fn, skip, cells, uses, file, title, flags, g, rt, outside, far):
        self.outside, self.far = outside, far
        self.fn, self.skip, self.cells, self.uses, self.file, self.title, self.flags, self.g, self.rt = fn, skip, cells, uses, file, title, flags, g, rt
        self.stars, self.set = None, cells | far      # what is not kept in a variable of the function
        self.helpers = Helpers()
        for x, f in [("new'", types.CellType), ("get'", rt.cell_value), *((cell(x), c) for x, c in outside.items())]:
            self.helpers[x] = f, True
        if far:
            self.helpers["globals'"] = g, True
        if "__class__" in outside:
            self.helpers["super'"] = super, True
        self.r = Replace(self.one)
        self.odd = {id(x) for n in ast.walk(fn) if isinstance(n, ast.GeneratorExp) for x in ast.walk(n)}           # (super() in a generator is an error)

    def load(self, x, at):
        if x in self.far:
            return ast.copy_location(name(x), at)
        return ast.copy_location(ast.Call(name("get'"), [name(cell(x)), ast.Constant(x)], []), at)

    def place(self, x, at, ctx=None):
        if x in self.far:
            return ast.copy_location(ast.Subscript(name("globals'"), ast.Constant(x), ctx or ast.Store()), at)
        return ast.copy_location(ast.Attribute(name(cell(x)), "cell_contents", ctx or ast.Store()), at)

    def make(self, e):
        used = self.uses[id(e)]
        share = getattr(e, "name", None) in self.cells
        args = sorted(used - self.cells)
        co = compiled(e, sorted(self.cells), args, self.file, self.flags, share)
        k = f"make'{len(self.helpers)}"
        self.helpers[k] = functools.partial(self.rt.make_inner, renamed(co, self.title), self.g, len(co.co_freevars)), pure(e)
        return ast.copy_location(ast.Call(name(k), [*(name(cell(x)) for x in co.co_freevars), *map(name, args)], []), next(iter(getattr(e, "decorator_list", ())), e))          # (the line that a traceback shows)

    def one(self, n):
        """The new expression in the place of n, or None: the same with new parts"""
        if isinstance(n, (ast.Lambda, ast.GeneratorExp)) and id(n) not in self.skip:
            return self.make(n)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "super" and "super'" in self.helpers and not n.keywords:
            a = self.fn.args
            first = [x.arg for x in a.posonlyargs + a.args][:1]
            if not n.args and (not first or id(n) in self.odd):
                raise No
            args = [self.load("__class__", n), self.r.visit(ast.copy_location(name(first[0]), n))] if not n.args else [self.r.visit(x) for x in n.args]
            return ast.copy_location(ast.Call(name("super'"), args, []), n)
        if isinstance(n, ast.Name) and n.id in self.set:
            return self.load(n.id, n) if isinstance(n.ctx, ast.Load) else self.place(n.id, n, n.ctx)
        if isinstance(n, ast.Starred) and isinstance(n.ctx, ast.Store) and isinstance(n.value, ast.Name) and n.value.id in self.set:
            if self.stars is None:
                raise No
            self.stars.append(n.value)
            return ast.copy_location(ast.Starred(name(cell(cell(n.value.id)), True), ast.Store()), n)
        if isinstance(n, ast.NamedExpr) and n.target.id in self.set or isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name in self.set or isinstance(n, ast.MatchMapping) and n.rest in self.set:
            raise No
        if isinstance(n, ast.stmt):                  # (in lists of statements: see `block`)
            raise AssertionError(ast.dump(n))
        return None

    def block(self, body):
        return [x for s in body for x in self.statement(s)]

    def statement(self, s):
        if isinstance(s, DEFS):
            t = self.place(s.name, s) if s.name in self.set else ast.copy_location(name(s.name, True), s)
            v = self.make(s)
            return [ast.copy_location(ast.Assign([t], v), v)]
        before = []
        if isinstance(s, ast.Global):
            xs = [x for x in s.names if x not in self.far]
            return [ast.copy_location(ast.Global(xs), s)] if xs else [ast.copy_location(ast.Pass(), s)]
        if isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name) and s.target.id in self.set:
            before = [s.target.id]                   # (the right exception, if it has no value)
        elif isinstance(s, ast.Delete):
            before = [t.id for t in s.targets if isinstance(t, ast.Name) and t.id in self.set]
        elif isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and s.target.id in self.set:
            return [] if s.value is None else [ast.copy_location(ast.Assign([self.place(s.target.id, s.target)], self.r.visit(s.value)), s)]
        after, self.stars = [], [] if isinstance(s, ast.Assign) else None
        for x, a in imports(s):
            if x in self.set:
                if a.asname is None and "." in a.name:
                    raise No
                t = x + "'i"
                s = ast.copy_location(type(s)(**{**dict(ast.iter_fields(s)), "names": [ast.copy_location(ast.alias(b.name, t), b) if b is a else b for b in s.names]}), s)
                after += [ast.copy_location(ast.Assign([self.place(x, s)], name(t)), s), ast.copy_location(ast.Delete([ast.Name(t, ast.Del())]), s)]
        new = ast.copy_location(type(s)(**{f: self.part(v) for f, v in ast.iter_fields(s)}), s)
        for x in self.stars or ():                   # a, *b = c
            t = cell(cell(x.id))
            after += [ast.copy_location(ast.Assign([self.place(x.id, x)], name(t)), s), ast.copy_location(ast.Delete([ast.Name(t, ast.Del())]), s)]
        self.stars = None
        return [*(ast.copy_location(ast.Expr(self.load(x, s)), s) for x in before), new, *after]

    def part(self, v):
        if isinstance(v, list):
            if v and isinstance(v[0], ast.stmt):
                return self.block(v)
            return [self.part(x) for x in v]
        if isinstance(v, (ast.ExceptHandler, ast.match_case)):
            if getattr(v, "name", None) in self.set:
                raise No
            new = type(v)(**{f: self.part(x) for f, x in ast.iter_fields(v)})
            return ast.copy_location(new, v) if hasattr(v, "lineno") else new
        return self.r.visit(v) if isinstance(v, ast.AST) else v

    def function(self):
        a = self.fn.args
        given = [x.arg for x in [*a.posonlyargs, *a.args, a.vararg, *a.kwonlyargs, a.kwarg] if x]
        body = self.block(self.fn.body)
        first = []
        for x in [*(x for x in given if x in self.cells), *sorted(self.cells - set(given) - set(self.outside))]:
            first.append(ast.Assign([name(cell(x), True)], ast.Call(name("new'"), [name(x)] * (x in given), [])))
            if x in given:
                first.append(ast.Delete([ast.Name(x, ast.Del())]))
        for s in first:
            ast.fix_missing_locations(ast.copy_location(s, self.fn))
            s.end_lineno, s.end_col_offset = s.lineno, s.col_offset
        new = type(self.fn)(**{**dict(ast.iter_fields(self.fn)), "body": first + body})
        new.__dict__.update({k: v for k, v in self.fn.__dict__.items() if k not in new.__dict__})
        new.fp_helpers, new.fp_far = self.helpers, self.far
        return ast.fix_missing_locations(new)


def mangled(fn, c):
    """__x in the class c means _c__x"""
    c = c.lstrip("_")
    odd = lambda x: type(x) is str and x[:2] == "__" and x[-2:] != "__" and "." not in x and c
    if not any(odd(v) or isinstance(v, list) and any(map(odd, v)) for n in ast.walk(fn) if not isinstance(n, ast.Constant) for _, v in ast.iter_fields(n)):
        return fn
    if any(isinstance(n, ast.ClassDef) for n in ast.walk(fn)):
        raise No
    fn = copy.deepcopy(fn)
    new = lambda v: f"_{c}{v}" if odd(v) else v
    for n in ast.walk(fn):
        if not isinstance(n, ast.Constant):
            for k, v in list(ast.iter_fields(n)):
                setattr(n, k, [new(x) for x in v] if isinstance(v, list) else new(v))
    return fn


def declared(fn, first=False):
    """fn where every parameter without a type is an object (first: not the first one, it is `self`)"""
    a, n = fn.args, 0
    ps = [x for k in ("posonlyargs", "args", "kwonlyargs") for x in getattr(a, k)]
    if a.vararg is a.kwarg is None and not a.posonlyargs and all(x.annotation is not None for x in ps[first:]):
        return fn
    a = copy.copy(a)
    for k in ("posonlyargs", "args", "kwonlyargs"):
        out = []
        for x in getattr(a, k):
            out.append(x if x.annotation is not None or first and n == 0 else ast.copy_location(ast.arg(x.arg, ast.copy_location(ast.Name("object", ast.Load()), fn)), x))
            n += 1
        setattr(a, k, out)
    a.args, a.posonlyargs = a.posonlyargs + a.args, []       # (the entry knows which cannot be given by name)
    new = type(fn)(**{**dict(ast.iter_fields(fn)), "args": a})
    new.__dict__.update({k: v for k, v in fn.__dict__.items() if k not in new.__dict__})
    return new


def pulled(fn, key, title, cells):
    """The method fn as a function `key` of the module.  Nobody calls it by that name: Python has the method."""
    a, anything = fn.args, lambda: ast.copy_location(ast.Name("object", ast.Load()), fn)
    fn = mangled(fn, title.split(".")[-2]) if "." in title else fn
    a = copy.copy(fn.args)
    for k in ("posonlyargs", "args", "kwonlyargs"):
        setattr(a, k, [x if x.annotation is not None else ast.copy_location(ast.arg(x.arg, anything()), x) for x in getattr(a, k)])
    ps = a.args = a.posonlyargs + a.args
    a.posonlyargs = []
    a.defaults = [d if isinstance(d, ast.Constant) or ast.unparse(p.annotation) != "object" else ast.copy_location(ast.Constant(None), d) for p, d in zip(ps[len(ps) - len(a.defaults):], a.defaults)]
    a.kw_defaults = [d if d is None or isinstance(d, ast.Constant) or ast.unparse(p.annotation) != "object" else ast.copy_location(ast.Constant(None), d) for p, d in zip(a.kwonlyargs, a.kw_defaults)]
    new = type(fn)(**{**dict(ast.iter_fields(fn)), "name": key, "args": a, "decorator_list": []})
    new.__dict__.update({k: v for k, v in fn.__dict__.items() if k not in new.__dict__})
    new.fp_cells = Cells(cells)
    return new


def transform(tree, file, chosen, g, methods=None):
    """The module with the functions `chosen` ("f", "C.m") changed.  The same functions give the same nodes every time.
    methods: {name for it: (node, qualified name, {name: cell})}, those of ordinary classes"""
    if g is None:
        return tree
    match.simplify(tree)
    done = tree.__dict__.setdefault("fp_inner", {}).setdefault(id(g), {})      # (a file may be loaded twice, and what is changed speaks of its module)
    flags = 0
    for s in tree.body:
        if isinstance(s, ast.ImportFrom) and s.module == "__future__":
            for x in s.names:
                flags |= getattr(__future__, x.name).compiler_flag

    typed = {s.target.id for s in tree.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}

    def new(d, title):
        if not isinstance(d, ast.FunctionDef) or chosen is not None and title not in chosen:
            return d
        if id(d) not in done:
            p = declared(d, "." in title and "staticmethod" not in map(ast.unparse, d.decorator_list))
            done[id(d)] = changed(p, file, title, flags, g, typed)
        return done[id(d)]
    body, other = [], False
    for s in tree.body:
        t = new(s, getattr(s, "name", ""))
        if isinstance(s, ast.ClassDef):
            inside = [new(d, f"{s.name}.{getattr(d, 'name', '')}") for d in s.body]
            if any(x is not y for x, y in zip(inside, s.body)):
                t = done.get(("class", id(s), *map(id, inside)))
                if t is None:
                    t = done["class", id(s), *map(id, inside)] = ast.copy_location(ast.ClassDef(**{**dict(ast.iter_fields(s)), "body": inside}), s)
        other |= t is not s
        body.append(t)
    for key, (d, title, cells) in (methods or {}).items():
        if chosen is None or key in chosen:
            at = "pulled", id(d), key, *((x, id(c)) for x, c in sorted(cells.items()))        # (a function may make a class twice)
            if at not in done:
                try:
                    p = pulled(d, key, title, cells)
                    done[at] = p, changed(p, file, title, flags, g, typed)
                except No:
                    p = pulled(d, key, title, cells) if "__" not in ast.unparse(d) else None
                    done[at] = p, p
            if done[at][1] is not None:
                body.append(done[at][1])
                other = True
    if not other:
        return tree
    k = ("tree", *map(id, body))
    if k not in done:
        done[k] = m = ast.Module(body, tree.type_ignores)
        m.__dict__.update({k: v for k, v in tree.__dict__.items() if k not in ("body", "type_ignores")})
    return done[k]
